# ruff: noqa: E501
"""CLI for Gate C0.5.3.

``c053-prepare``  offline: spaCy analysis of every eligible item, frozen paired sample, dry-run plan.
``c053-run``      PAID and disabled unless ``--approved-plan <fingerprint>`` equals the frozen plan
                  fingerprint (financial authorization) and ``JEV_API_KEY`` is in the environment.
``c053-bundle``   writes and validates ``data/reports/m1_1_c053_REVIEW_BUNDLE.zip`` (offline replay).
"""

import argparse
import json
import os
import subprocess
from contextlib import ExitStack
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from buildarticle.data import jev_adapter as jev
from buildarticle.data.c052 import commands as c052
from buildarticle.data.c052 import protocol as p
from buildarticle.data.c052 import retrieval as rt
from buildarticle.data.c052 import sampling as sm
from buildarticle.data.c052.executor import BudgetExhausted, RunStopped
from buildarticle.data.c052.taxonomy import Taxonomy
from buildarticle.data.c053 import bundle as bd
from buildarticle.data.c053 import corpus as co
from buildarticle.data.c053 import diagnostics as dg
from buildarticle.data.c053 import executor as ex
from buildarticle.data.c053 import export as xp
from buildarticle.data.c053 import linguistics as lg
from buildarticle.data.c053 import plan as pl
from buildarticle.data.c053 import report as rp
from buildarticle.data.c053 import state as st
from buildarticle.data.cli import Registry, Subcommand
from buildarticle.data.identity.canonicalization import canonical_json, sha256
from buildarticle.data.identity.mapping import read_json
from buildarticle.data.label_cache import connect
from buildarticle.data.micro_pilot_commands import write_json

BUNDLE_NAME = "m1_1_c053_REVIEW_BUNDLE.zip"
BASELINE_BUNDLE = "m1_1_c052_REVIEW_BUNDLE.zip"


@dataclass
class Frozen:
    data: Path
    local: Path
    base: c052.Context
    tax: Taxonomy
    pipes: lg.Pipelines
    items: dict[str, co.ItemRec]
    universe: dict[str, Any]
    analyses: dict[str, dict[str, dict[str, Any]]]
    stats: dict[str, Any]
    v3: dict[str, dict[str, Any]]
    skipped: dict[str, int]
    sample: dict[str, Any]
    states: dict[str, dict[str, Any]]
    plan: dict[str, Any]
    digests: dict[str, str]
    fingerprint: str


def load_frozen(data: Path, *, create: bool) -> Frozen:
    base = c052.context(data, create=False)  # re-verifies the frozen C0.5.2 plan and samples
    local = data / "processed/m1_1_c053"
    local.mkdir(parents=True, exist_ok=True)
    pipes = lg.Pipelines.load()
    items, universe = co.load_universe(
        base.payloads, base.staple, base.anchors, base.cohort["events"]
    )
    with ExitStack() as stack:
        db = (
            stack.enter_context(connect(data / c052.IDENTITY_DB)) if create else c052.readonly(data)
        )
        if not create:
            stack.callback(db.close)
        if create:
            ex.setup(db)
        analyses, stats = co.analysis_pass(db, pipes, items, allow_compute=create)
        v3 = co.v3_baseline(db)
        cands, skipped = co.candidates(items, analyses, v3)
        sample = co.select_paired(cands)
        sample_path, plan_path = local / "paired-sample.json", local / "plan.json"
        if sample_path.exists():
            if read_json(sample_path)["selection_sha256"] != sample["selection_sha256"]:
                raise ValueError("frozen paired sample changed: refusing to reselect")
        elif create:
            write_json(sample_path, sample)
        else:
            raise FileNotFoundError("run c053-prepare first")
        fp_pipes = pipes.fingerprint()
        keys = [r["item_hash"] for r in sample["items"]]
        states = {
            k: st.build_state(items[k].payload, items[k].dataset, analyses[k], fp_pipes)
            for k in keys
        }
        digests = {
            "taxonomy_lf_sha256": pl.lf_sha256(data / "taxonomy" / c052.TAXONOMY_FILE),
            "crosswalk_lf_sha256": pl.lf_sha256(data / "taxonomy" / c052.CROSSWALK_FILE),
            "paired_sample_sha256": sample["selection_sha256"],
            "spacy_pipeline_fingerprint": fp_pipes,
            "spacy_analyses_sha256": sha256(
                canonical_json(
                    {
                        k: [analyses[k][r]["analysis_sha256"] for r in sorted(analyses[k])]
                        for k in sorted(keys)
                    }
                )
            ),
            "v3_baseline_sha256": pl.baseline_digest(v3, keys),
            "c052_plan_fingerprint": base.fingerprint,
        }
        if plan_path.exists():
            sealed = read_json(plan_path)
            plan = sealed["plan"]
            fp = pl.fingerprint(plan, digests)
            if fp != sealed["fingerprint"]:
                raise ValueError("frozen C0.5.3 plan, sample, taxonomy or analysis changed")
        elif create:
            usage = pl.v3_actual_usage(db)
            cached = {k for k in keys if ex.result_row(db, k, fp_pipes) is not None}
            payloads = {k: items[k].payload for k in keys}
            plan = pl.build_plan(sample, payloads, states, base.tax, usage, cached_v4=cached)
            fp = pl.fingerprint(plan, digests)
            write_json(plan_path, {"fingerprint": fp, "digests": digests, "plan": plan})
        else:
            raise FileNotFoundError("run c053-prepare first")
    return Frozen(
        data,
        local,
        base,
        base.tax,
        pipes,
        items,
        universe,
        analyses,
        stats,
        v3,
        skipped,
        sample,
        states,
        plan,
        digests,
        fp,
    )


# -------------------------------------------------------------------------------------- prepare


def prepare(args: argparse.Namespace) -> int:
    f = load_frozen(args.data, create=True)
    s = f.stats
    print(
        f"spacy {f.pipes.manifest()['spacy_version']} languages={sorted(f.pipes.loaded)} failures={f.pipes.failures}"
    )
    print(
        f"items={len(f.items)} segments={s['segments_total']} cache_hits={s['cache_hits']} computed={s['computed']}"
    )
    print(
        f"v3_items={len(f.v3)} skipped={f.skipped} paired_sample={f.sample['selected']}/{f.sample['population']}"
    )
    plan = f.plan
    print(
        f"plan blocks={plan['blocks_selected']} max_requests={plan['max_requests']} "
        f"pessimistic_usd={plan['pessimistic_total_nano_usd'] / 1e9:.4f} "
        f"expected_usd={plan['expected_nano_usd'] / 1e9:.4f} proposed_ceiling_usd={plan['proposed_ceiling_nano_usd'] / 1e9:.2f}"
    )
    print(f"fingerprint {f.fingerprint}  paid_calls_enabled={plan['paid_calls_enabled']}")
    return 0


# ------------------------------------------------------------------------------------------ run


def run(args: argparse.Namespace) -> int:
    f = load_frozen(args.data, create=False)
    if args.approved_plan != f.fingerprint:
        raise ValueError(
            "--approved-plan must equal the frozen plan fingerprint (financial approval)"
        )
    key = os.environ.get("JEV_API_KEY", "")
    if not key or any(ch.isspace() for ch in key):
        raise ValueError("load JEV_API_KEY through uv --env-file .env")
    ceiling = f.plan["proposed_ceiling_nano_usd"]
    failure: str | None = None
    with connect(f.data / c052.IDENTITY_DB) as db:
        ex.setup(db)
        ex.bind_scope(db, f.fingerprint, ceiling)
        before = ex.totals(db)
        if before["failed_requests"] or before["uncertain_requests"]:
            raise ValueError("reconcile failed or uncertain requests before continuing")
        runner = ex.Runner(db, jev.post, ceiling, paid_calls_enabled=True, limit=args.max_requests)
        fp_pipes = f.digests["spacy_pipeline_fingerprint"]
        try:
            for block in f.plan["blocks"]:
                k = block["item_hash"]
                ex.run_item(runner, ex.Item(k, f.items[k].payload, f.states[k]), f.tax, fp_pipes)
        except (RunStopped, BudgetExhausted) as error:
            failure = str(error)
        usage = ex.totals(db)
    summary = {"failure": failure, "sent": runner.sent, "replayed": runner.replayed, "usage": usage}
    write_json(f.local / "run-summary.json", summary)
    print(json.dumps(summary))
    return int(failure is not None and failure != "request limit reached")


# ----------------------------------------------------------------------------------------- bundle


def git(*args: str) -> str:
    return subprocess.run(
        ["git", *args], capture_output=True, text=True, check=False
    ).stdout.strip()


def retrieval_check(tax: Taxonomy, staple_rows: list[dict[str, Any]], field: str) -> dict[str, Any]:
    tags = {
        r["exercise_id"]: json.loads(r[field] or "[]")
        for r in staple_rows
        if r[field] not in (None, "")
    }
    if not tags:
        return {"status": "no tags available for this protocol"}
    index = rt.QuestionIndex(tax, tags)
    applicable_missing = sorted(
        s.subject_id
        for s in tax.subdomains
        if s.subject_id not in index.by_subdomain and "pt" in s.applicable_languages
    )
    multi = [e for e, s in index.by_exercise.items() if len(s) > 1]
    lesson: dict[str, Any] = {"multilabel_questions": len(multi), "duplicates_in_lesson": 0}
    if multi:
        targets = list(index.by_exercise[multi[0]])
        _, used = index.lesson(targets, 5)
        lesson.update(
            lesson_targets=targets,
            exercise_ids_used=len(used),
            duplicates_in_lesson=len(used) - len(set(used)),
        )
    return {
        "questions_with_tags": len(tags),
        "subdomains_retrievable": len(index.by_subdomain),
        "pt_applicable_subdomains_without_items": applicable_missing,
        "missing_subdomain_handling": index.lookup(applicable_missing[0], 3).availability
        if applicable_missing
        else None,
        "explicit_parent_fallback_example": index.lookup(
            applicable_missing[0], 3, allow_parent_fallback=True
        ).availability
        if applicable_missing
        else None,
        "lesson_duplicate_check": lesson,
    }


def integrity(f: Frozen, built: dict[str, Any], staple: list[dict[str, Any]]) -> dict[str, Any]:
    events = f.base.cohort["events"]
    expected_events = len(read_json(f.data / "processed/m1_1_c052/cohort.json")["events"])
    per_student: dict[str, int] = {}
    for e in events:
        per_student[e["student_alias"]] = per_student.get(e["student_alias"], 0) + 1
    staple_ok = all(
        r["accepted_translation_count"]
        == len(
            json.loads(f.items[r["canonical_item_hash"]].payload)["reference_material_normalized"]
        )
        and r["accepted_translations_sha256"]
        == sha256(
            canonical_json(
                json.loads(f.items[r["canonical_item_hash"]].payload)[
                    "reference_material_normalized"
                ]
            )
        )
        for r in staple
    )
    return {
        "slam_events": len(events),
        "slam_events_equal_c052_cohort": len(events) == expected_events,
        "slam_events_chronology_ok": sm.chronology_ok(events),
        "slam_students": len(per_student),
        "slam_events_without_canonical_item_hash_insufficient_source_evidence": f.universe[
            "slam_events_without_canonical_item_hash"
        ],
        "slam_event_outcomes_sent_to_spacy_or_jev": False,
        "slam_events_reclassified_per_occurrence": False,
        "item_level_labels_shared_by_all_occurrences": True,
        "multilabel_preserved_as_all_tags": True,
        "offline_training_subject_produced_in_c053": False,
        "target_content_reconstructed": False,
        "staple_items": len(staple),
        "staple_partition": sorted({r["partition"] for r in staple}),
        "staple_accepted_translations_unchanged": staple_ok,
        "staple_accepted_translations_individually_analysed": False,
        "staple_designated_reference_rule": lg.DESIGNATION_RULE,
        "staple_student_histories_invented": False,
        "staple_retrieval_v3_tags": retrieval_check(f.tax, staple, "v3_subdomains"),
        "staple_retrieval_v4_tags": retrieval_check(f.tax, staple, "v4_subdomains"),
        "label_conventions": "UI correct=1; P Y_error=1 means error; explicit conversions in c053.response; nonmatch = not_in_known_set",
        "v1_v2_v3_cache_rows_modified_by_c053": 0,
    }


def bundle(args: argparse.Namespace) -> int:
    f = load_frozen(args.data, create=False)
    db = c052.readonly(f.data)
    try:
        executed = bool(
            xp.has_v4_ledger(db)
            and db.execute("SELECT 1 FROM c053_requests WHERE status='success'").fetchone()
        )
        built = xp.build_rows(
            db,
            items=f.items,
            analyses=f.analyses,
            v3=f.v3,
            sample=f.sample,
            staple=f.base.staple,
            anchors=f.base.anchors,
            cohort=f.base.cohort,
            fingerprint=f.digests["spacy_pipeline_fingerprint"],
            old_tax=f.base.old_tax,
            payloads=f.base.payloads,
            executed=executed,
        )
        blind = xp.blind_rows(built, f.items)
        staple = xp.staple_rows(built, f.base.payloads)
        spacy_manifest = f.pipes.manifest()
        usage = (
            ex.totals(db)
            if xp.has_v4_ledger(db)
            else {
                "requests_total": 0,
                "successful_requests": 0,
                "metered_nano_usd": 0,
                "accounted_nano_usd": 0,
            }
        )
        live = bd.live_records(db, f.states, built["aliases"], f.tax) if executed else []
        ledger = (
            dg.ledger_report(
                db,
                f.plan["proposed_ceiling_nano_usd"],
                f.sample["selected"],
                f.plan["max_requests"],
            )
            if executed
            else None
        )
        ledger_rows = (
            [
                {
                    "item_alias": built["aliases"][r["item_hash"]],
                    "protocol": r["protocol"],
                    "stage": r["stage"],
                    "request_sha256": r["request_sha256"],
                    "request_bytes": r["request_bytes"],
                    "status": r["status"],
                    "input_tokens": r["input_tokens"],
                    "output_tokens": r["output_tokens"],
                    "billed_usd": (r["billed_nano_usd"] or 0) / 1e9,
                    "provider_request_id": r["provider_request_id"],
                    "error_code": r["error_code"],
                }
                for r in db.execute("SELECT * FROM c053_requests ORDER BY created_at, request_key")
            ]
            if executed
            else []
        )
    finally:
        db.close()
    aliases = built["aliases"]
    metrics: dict[str, Any] = {
        "execution_status": "executed" if executed else "PENDING",
        "spacy": xp.spacy_metrics(f.items, f.analyses, f.stats, spacy_manifest),
        "paired_v3_v4": xp.paired_metrics(built["detail"], f.sample, executed),
        "open_set_structural": xp.discovery_section(built["detail"], f.items),
        "integrity": integrity(f, built, staple),
        "sample": {
            k: f.sample[k]
            for k in (
                "sample_version",
                "seed",
                "policy",
                "population",
                "selected",
                "cells",
                "coverage",
                "selection_sha256",
                "representativeness",
            )
        },
        "v3_baseline": {
            "items_with_cached_v3": len(f.v3),
            "status": {
                s: sum(r["decision"]["status"] == s for r in f.v3.values())
                for s in ("classified", "ambiguous_requires_review", "out_of_taxonomy")
            },
            "candidates_skipped": f.skipped,
            "note": "descriptive observations from C0.5.2, not accuracy",
        },
        "universe": f.universe,
        "cost": {
            **usage,
            "paid_calls_enabled": False,
            "plan_summary": {k: v for k, v in f.plan.items() if k != "blocks"},
        },
    }
    metrics["spacy"]["pass_statistics"]["spacy_version"] = spacy_manifest["spacy_version"]
    samples_md = ""
    if executed:
        detail = built["detail"]
        chosen, selection_report = dg.select_samples(detail)
        samples_md = "\n\n".join(dg.render_sample(i, e) for i, e in enumerate(chosen, 1)) + "\n"
        metrics["cost"]["paid_calls_enabled"] = True
        metrics["stage_b"] = {
            "transition_matrix": dg.transition_matrix(detail),
            "tag_set_changes": dg.tag_set_changes(detail),
            "language": dg.language_tables(detail),
            "classified_regressions": dg.classified_regressions(detail),
            "open_set_v4_overlay": dg.open_set_overlay(detail, metrics["open_set_structural"]),
            "diagnostic_sample_selection": selection_report,
            "ledger": ledger,
            "staple_retrieval_v3_vs_v4": {
                "v3": metrics["integrity"]["staple_retrieval_v3_tags"],
                "v4": metrics["integrity"]["staple_retrieval_v4_tags"],
            },
        }
    findings = f.data.parent / "docs" / "m1_1_c053_stage_b_findings.md"
    conclusions = findings.read_text(encoding="utf-8") if executed and findings.exists() else ""
    manifest: dict[str, Any] = {
        "experiment": "M1.1 Gate C0.5.3 (V4 spaCy + Jev)",
        "execution_status": metrics["execution_status"],
        "taxonomy_version": f.tax.taxonomy_version,
        "annotation_protocol_v3_baseline": p.PROTOCOL_V3,
        "annotation_protocol_v4": st.PROTOCOL_V4,
        "analysis_schema_version": lg.SCHEMA_VERSION,
        "model": p.MODEL,
        "api_contract": "System One request = {model, state, questions} only; no context field; state is not memory",
        "thresholds": {
            "positive": p.POSITIVE,
            "negative": p.NEGATIVE,
            "choice_candidate": p.CHOICE_CANDIDATE,
            "max_candidates": p.MAX_CANDIDATES,
        },
        "spacy_version": spacy_manifest["spacy_version"],
        "spacy_packages": {
            k: f"{v['package']} {v.get('package_version')}"
            for k, v in spacy_manifest["languages"].items()
        },
        "seeds": {"c053_paired_sample": sm.SEED},
        "digests": f.digests,
        "plan_fingerprint": f.fingerprint,
        "paid_calls_enabled": executed,
        "authorization_status": (
            "AUTHORIZED by the researcher for Stage B only: ceiling US$ 0.15, frozen plan fingerprint, "
            "201 items, max 402 requests, model jev-1.14.0"
            if executed
            else f.plan["authorization_status"]
        ),
        "dataset_provenance": {
            "slam": "frozen C0.5.2 cohort (10 train students, pseudonymised) + C0.5/C0.5.1 anchors; no re-selection",
            "staple": "en_pt train gold file via the C0.5.2 sample (dev/test never read); blind/gold provenance preserved",
            "c052_bundle_sha256": sha256_file(f.data / "reports" / BASELINE_BUNDLE),
        },
        "counts": {
            "items": len(built["master"]),
            "slam_items": sum(r["dataset"] == "SLAM" for r in built["master"]),
            "staple_items": sum(r["dataset"] == "STAPLE" for r in built["master"]),
            "slam_events": len(f.base.cohort["events"]),
            "paired_sample_items": f.sample["selected"],
            "v3_items": len(f.v3),
            "blind_review_items": len(blind),
            "analysis_records": 2 * len(f.analyses),
            "live_requests": usage["requests_total"],
        },
        "usage": usage,
        "git_head_at_build": git("rev-parse", "HEAD"),
        "git_working_tree_dirty": bool(git("status", "--porcelain", "--untracked-files=no")),
        "retries": 0,
    }
    examples = bd.payload_examples(f.sample, f.states, f.items, aliases, f.tax)
    files: dict[str, bytes] = {
        "master_item_comparison.csv": bd.csv_bytes(built["master"]),
        "slam_events.csv": bd.csv_bytes(xp.slam_event_rows(built, f.base.cohort)),
        "staple_items.csv": bd.csv_bytes(staple),
        "blind_human_review.csv": bd.csv_bytes(blind, xp.BLIND_COLUMNS),
        "taxonomy_hierarchy.json": bd.json_bytes(f.tax.export()),
        "spacy_model_manifest.json": bd.json_bytes(spacy_manifest),
        "spacy_analysis_items.jsonl": bd.jsonl_bytes(bd.analysis_records(f.analyses, aliases)),
        "state_payload_examples.jsonl": bd.jsonl_bytes(examples),
        "discovery_candidates.csv": bd.csv_bytes(
            xp.discovery_rows(metrics["open_set_structural"]),
            (
                "pool",
                "item_alias",
                "structural_cluster",
                "review_status",
                "cluster_size",
                "cluster_stability",
                "target_pos_patterns",
                "existing_construction_hints",
                "apparent_topic_only",
                "structural_cohesion",
                "definition",
                "lexical_baseline_cluster",
            ),
        ),
        "jev_request_response_sanitized.jsonl": bd.jsonl_bytes(live),
        "metrics.json": bd.json_bytes(metrics),
    }
    files["budget_report.md"] = rp.budget_report(f.plan, manifest, ledger).encode("utf-8")
    files["README_FIRST.md"] = rp.readme(manifest, metrics).encode("utf-8")
    files["report.md"] = rp.report(manifest, metrics, f.plan, f.sample, conclusions).encode("utf-8")
    if executed:
        files["diagnostic_samples.md"] = (
            "# Amostras diagnósticas (resultados reais V3×V4; não são referência humana)\n\n"
            + samples_md
        ).encode("utf-8")
        files["financial_ledger.csv"] = bd.csv_bytes(ledger_rows)
        files["scientific_conclusions.md"] = conclusions.encode("utf-8")
        audit_file = f.local / "audit-results.json"
        if audit_file.exists():
            files["audit_results.json"] = audit_file.read_bytes()
    manifest["files_sha256"] = bd.manifest_hashes({**files, "experiment_manifest.json": b""})
    files["experiment_manifest.json"] = bd.json_bytes(manifest)
    target = f.data / "reports" / BUNDLE_NAME
    digest = bd.assemble(files, target)
    secrets = [os.environ.get("JEV_API_KEY", "")]
    envfile = Path(".env")
    if envfile.exists():
        for line in envfile.read_text(encoding="utf-8").splitlines():
            if "=" in line and not line.lstrip().startswith("#"):
                value = line.split("=", 1)[1].strip().strip("'\"")
                if len(value) >= 12:
                    secrets.append(value)
    verdict = bd.validate(target, secrets, f.tax)
    (f.data / "reports" / "m1_1_c053_report.md").write_text(
        files["report.md"].decode("utf-8"), encoding="utf-8"
    )
    (f.data / "reports" / "m1_1_c053_budget_report.md").write_text(
        files["budget_report.md"].decode("utf-8"), encoding="utf-8"
    )
    result = {
        "zip": str(target.resolve()),
        "bytes": target.stat().st_size,
        "sha256": digest,
        "validation": verdict,
    }
    print(json.dumps(result, indent=2, ensure_ascii=False))
    return 0 if verdict["ok"] else 1


def sha256_file(path: Path) -> str | None:
    import hashlib

    return hashlib.sha256(path.read_bytes()).hexdigest() if path.exists() else None


def configure(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--data", type=Path, default=Path("data"))


def configure_run(parser: argparse.ArgumentParser) -> None:
    configure(parser)
    parser.add_argument(
        "--approved-plan", required=True, help="Fingerprint approved by the researcher"
    )
    parser.add_argument("--max-requests", type=int, default=None)


def register_commands(registry: Registry) -> None:
    registry.add(
        Subcommand(
            "c053-prepare",
            "Offline C0.5.3: spaCy analysis, frozen paired sample, dry-run plan",
            configure,
            prepare,
        )
    )
    registry.add(
        Subcommand(
            "c053-run",
            "PAID C0.5.3 V4 run; refuses without the approved plan fingerprint",
            configure_run,
            run,
        )
    )
    registry.add(
        Subcommand(
            "c053-bundle",
            "Write and validate the single C0.5.3 review ZIP (offline)",
            configure,
            bundle,
        )
    )
