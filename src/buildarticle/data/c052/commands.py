# ruff: noqa: E501
"""CLI for Gate C0.5.2: offline preparation, approved paid run, review bundle.

``c052-prepare``  offline, read-only against the identity cache; freezes cohort, STAPLE sample, plan.
``c052-run``      paid; requires ``--approved-plan <fingerprint>`` and ``JEV_API_KEY`` in the env.
``c052-bundle``   writes and validates ``data/reports/m1_1_c052_REVIEW_BUNDLE.zip``.
"""

import argparse
import json
import os
import sqlite3
import subprocess
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from buildarticle.data import jev_adapter as jev
from buildarticle.data.c052 import bundle as bd
from buildarticle.data.c052 import executor as ex
from buildarticle.data.c052 import export as xp
from buildarticle.data.c052 import plan as pl
from buildarticle.data.c052 import protocol as p
from buildarticle.data.c052 import report as rp
from buildarticle.data.c052 import sampling as sm
from buildarticle.data.c052.taxonomy import (
    Crosswalk,
    Taxonomy,
    file_sha256,
)
from buildarticle.data.cli import Registry, Subcommand
from buildarticle.data.identity.canonicalization import IDENTITY_VERSION, canonical_json, sha256
from buildarticle.data.identity.mapping import read_json
from buildarticle.data.label_cache import connect
from buildarticle.data.micro_pilot_commands import write_json

TAXONOMY_FILE = "pedagogical-hierarchical-c0.5.2-v1.json"
CROSSWALK_FILE = "pedagogical-crosswalk-c0.5-to-c0.5.2-v1.json"
OLD_TAXONOMY_FILE = "pedagogical-c0_5-provisional-v1.json"
IDENTITY_DB = "processed/m1_1_c0/identity-v1.sqlite3"
BUNDLE_NAME = "m1_1_c052_REVIEW_BUNDLE.zip"


@dataclass
class Context:
    data: Path
    local: Path
    tax: Taxonomy
    crosswalk: Crosswalk
    old_tax: jev.Taxonomy
    cohort: dict[str, Any]
    staple: list[dict[str, Any]]
    anchors: dict[str, str]
    payloads: dict[str, str]
    plan: dict[str, Any]
    digests: dict[str, str]
    fingerprint: str


def readonly(data: Path) -> sqlite3.Connection:
    uri = f"file:{(data / IDENTITY_DB).resolve().as_posix()}?mode=ro"
    db = sqlite3.connect(uri, uri=True, timeout=60)
    db.row_factory = sqlite3.Row
    return db


def load_catalogues(data: Path) -> tuple[Taxonomy, Crosswalk, jev.Taxonomy]:
    tax = Taxonomy.read(data / "taxonomy" / TAXONOMY_FILE)
    old = jev.Taxonomy.read(data / "taxonomy" / OLD_TAXONOMY_FILE)
    cross = Crosswalk.read(data / "taxonomy" / CROSSWALK_FILE)
    cross.validate_against(tax, old.ids)
    return tax, cross, old


def context(data: Path, *, create: bool) -> Context:
    local = data / "processed/m1_1_c052"
    local.mkdir(parents=True, exist_ok=True)
    tax, cross, old = load_catalogues(data)
    db = readonly(data)
    try:
        c05 = read_json(data / "processed/m1_1_c0_5/frozen-sample.json")
        c051 = read_json(data / "processed/m1_1_c051/cohort.json")
        cohort_path, staple_path, plan_path = (
            local / "cohort.json",
            local / "staple-sample.json",
            local / "plan.json",
        )
        if not cohort_path.exists():
            if not create:
                raise FileNotFoundError("run c052-prepare first")
            write_json(cohort_path, sm.select_cohort(data, db, earlier=[c05, c051], reference=c051))
        cohort = read_json(cohort_path)
        if not staple_path.exists():
            if not create:
                raise FileNotFoundError("run c052-prepare first")
            write_json(
                staple_path,
                {"policy": sm.STAPLE_POLICY, "seed": sm.SEED, "items": sm.select_staple(db, data)},
            )
        staple = read_json(staple_path)["items"]
        anchor_plan = read_json(data / "processed/m1_1_c051/dry-run.json")["plan"]
        anchor_keys = list(anchor_plan["old"]) + list(anchor_plan["new"])
        payloads: dict[str, str] = {}
        for key in anchor_keys + [
            e["canonical_item_hash"] for e in cohort["events"] if e["canonical_item_hash"]
        ]:
            row = db.execute(
                "SELECT payload FROM canonical_items WHERE item_hash=?", (key,)
            ).fetchone()
            payloads[key] = row[0]
        for x in staple:
            payloads[x["canonical_item_hash"]] = x["payload"]
        anchors = {k: payloads[k] for k in dict.fromkeys(anchor_keys)}
        items = {
            e["canonical_item_hash"]: payloads[e["canonical_item_hash"]]
            for e in cohort["events"]
            if e["canonical_item_hash"]
        }
        tracks = {
            e["canonical_item_hash"]: e["track"]
            for e in cohort["events"]
            if e["canonical_item_hash"]
        }
        digests = {
            "taxonomy_sha256": file_sha256(data / "taxonomy" / TAXONOMY_FILE),
            "crosswalk_sha256": file_sha256(data / "taxonomy" / CROSSWALK_FILE),
            "flat_taxonomy_sha256": file_sha256(data / "taxonomy" / OLD_TAXONOMY_FILE),
            "cohort_selection_sha256": cohort["selection_sha256"],
            "staple_selection_sha256": sha256(
                canonical_json([x["canonical_item_hash"] for x in staple])
            ),
            "split_sha256": cohort["split_sha256"],
            "identity_version": IDENTITY_VERSION,
        }
        if plan_path.exists():
            sealed = read_json(plan_path)
            plan = sealed["plan"]
            fp = pl.fingerprint(plan, digests)
            if fp != sealed["fingerprint"]:
                raise ValueError("frozen plan, taxonomy or samples changed since the dry run")
        else:
            if not create:
                raise FileNotFoundError("run c052-prepare first")
            plan = pl.build_plan(
                db,
                tax,
                old,
                staple=staple,
                anchors=anchors,
                cohort_items=items,
                cohort_tracks=tracks,
            )
            fp = pl.fingerprint(plan, digests)
            write_json(plan_path, {"fingerprint": fp, "digests": digests, "plan": plan})
    finally:
        db.close()
    return Context(
        data, local, tax, cross, old, cohort, staple, anchors, payloads, plan, digests, fp
    )


# -------------------------------------------------------------------------------------- prepare


def prepare(args: argparse.Namespace) -> int:
    ctx = context(args.data, create=True)
    plan = ctx.plan
    print(f"taxonomy sha256 {ctx.digests['taxonomy_sha256'][:16]}  fingerprint {ctx.fingerprint}")
    print(
        f"students={len({e['student_alias'] for e in ctx.cohort['events']})} "
        f"events={len(ctx.cohort['events'])} staple={len(ctx.staple)} blocks={len(plan['blocks'])}"
    )
    print(
        f"tiers={plan['tiers']} max_requests={plan['max_requests']} "
        f"pessimistic_usd={plan['pessimistic_total_nano_usd'] / 1e9:.6f} "
        f"expected_usd={plan['expected_nano_usd'] / 1e9:.6f} ceiling_usd={plan['ceiling_nano_usd'] / 1e9:.2f}"
    )
    return 0


# ------------------------------------------------------------------------------------------ run


def run(args: argparse.Namespace) -> int:
    ctx = context(args.data, create=False)
    if args.approved_plan != ctx.fingerprint:
        raise ValueError(
            "--approved-plan must equal the frozen plan fingerprint (financial approval)"
        )
    key = os.environ.get("JEV_API_KEY", "")
    if not key or any(ch.isspace() for ch in key):
        raise ValueError("load JEV_API_KEY through uv --env-file .env")
    failure: str | None = None
    with connect(ctx.data / IDENTITY_DB) as db:
        ex.setup(db, ctx.fingerprint, ctx.plan["ceiling_nano_usd"])
        before = ex.totals(db)
        if before["failed_requests"] or before["uncertain_requests"]:
            raise ValueError("reconcile failed or uncertain requests before continuing")
        runner = ex.Runner(db, jev.post, ctx.plan["ceiling_nano_usd"], args.max_requests)
        try:
            for block in ctx.plan["blocks"]:
                item = ex.Item(
                    block["item_hash"], ctx.payloads[block["item_hash"]], block["dataset"]
                )
                protocols = ["v3"] + (["flat"] if block["flat"] else [])
                for protocol in protocols:
                    ex.run_item(runner, item, protocol, ctx.tax, ctx.old_tax)  # type: ignore[arg-type]
                    if runner.sent:
                        time.sleep(0.2)
        except (ex.RunStopped, ex.BudgetExhausted) as error:
            failure = str(error)
        usage = ex.totals(db)
    summary = {"failure": failure, "sent": runner.sent, "replayed": runner.replayed, "usage": usage}
    write_json(ctx.local / "run-summary.json", summary)
    print(json.dumps(summary))
    return int(failure is not None and failure != "request limit reached")


# ----------------------------------------------------------------------------------------- bundle


def git(*args: str) -> str:
    return subprocess.run(
        ["git", *args], capture_output=True, text=True, check=False
    ).stdout.strip()


def bundle(args: argparse.Namespace) -> int:
    ctx = context(args.data, create=False)
    db = readonly(ctx.data)
    try:
        executed = bool(
            xp.has_ledger(db)
            and db.execute("SELECT 1 FROM c052_requests WHERE status='success'").fetchone()
        )
        built = xp.build_rows(
            db,
            ctx.tax,
            ctx.crosswalk,
            cohort=ctx.cohort,
            staple=ctx.staple,
            anchors=ctx.anchors,
            payloads=ctx.payloads,
            plan=ctx.plan,
            executed=executed,
        )
        blind = xp.blind_sample(built["master"])
        summary = sm.cohort_summary(ctx.cohort, db)
        metrics = xp.metrics_for(
            db, ctx.tax, ctx.crosswalk, built, ctx.cohort, ctx.plan, executed, summary, ctx.staple
        )
        records = bd.request_records(
            db, ctx.tax, ctx.old_tax, built, ctx.payloads, executed, ctx.plan
        )
        usage = (
            ex.totals(db)
            if xp.has_ledger(db)
            else {"requests_total": 0, "metered_nano_usd": 0, "accounted_nano_usd": 0}
        )
    finally:
        db.close()
    metrics["cost"] = usage
    manifest: dict[str, Any] = {
        "experiment": "M1.1 Gate C0.5.2",
        "execution_status": metrics["execution_status"],
        "taxonomy_version": p.TAXONOMY_VERSION
        if hasattr(p, "TAXONOMY_VERSION")
        else ctx.tax.taxonomy_version,
        "annotation_protocols": {
            "v1": jev.PROTOCOL,
            "v2": "c0.5.1-jev-noul-v2",
            "v3": p.PROTOCOL_V3,
            "flat_ablation": p.PROTOCOL_FLAT,
        },
        "model": p.MODEL,
        "price_nano_usd_per_input_token": p.PRICE_NANO_USD_PER_INPUT_TOKEN,
        "thresholds": {
            "positive": p.POSITIVE,
            "negative": p.NEGATIVE,
            "choice_candidate": p.CHOICE_CANDIDATE,
            "max_candidates": p.MAX_CANDIDATES,
        },
        "seeds": {"c052": sm.SEED},
        "digests": ctx.digests,
        "plan_fingerprint": ctx.fingerprint,
        "plan_summary": {k: v for k, v in ctx.plan.items() if k != "blocks"},
        "cohort": {
            "students": len({e["student_alias"] for e in ctx.cohort["events"]}),
            "events": len(ctx.cohort["events"]),
            "selection_policy": ctx.cohort["student_selection_policy"],
        },
        "staple_sample_policy": sm.STAPLE_POLICY,
        "api_contract": "System One request = {model, state, questions} only; no context field; state is not memory",
        "usage": usage,
        "git_head_at_build": git("rev-parse", "HEAD"),
        "git_working_tree_dirty": bool(git("status", "--porcelain", "--untracked-files=no")),
        "retries": 0,
    }
    files: dict[str, bytes] = {
        "master_item_comparison.csv": bd.csv_bytes(built["master"]),
        "slam_events.csv": bd.csv_bytes(bd.slam_event_rows(built, ctx.cohort)),
        "staple_items.csv": bd.csv_bytes(bd.staple_rows(built, ctx.staple)),
        "blind_human_review.csv": bd.csv_bytes(blind, bd.BLIND_COLUMNS),
        "taxonomy_hierarchy.json": bd.json_bytes(ctx.tax.export()),
        "taxonomy_crosswalk.json": bd.json_bytes(ctx.crosswalk.model_dump(mode="json")),
        "discovery_candidates.csv": bd.csv_bytes(
            bd.discovery_rows(metrics),
            (
                "item_alias",
                "dataset",
                "track",
                "language_direction",
                "prompt",
                "parent_domain_hint",
                "cluster_assignment",
                "review_status",
                "proposed_parent_domain",
                "candidate_definition",
                "cluster_stability",
                "topical_cluster_risk",
                "source_datasets",
            ),
        ),
        "jev_request_response_sanitized.jsonl": (
            "\n".join(json.dumps(r, ensure_ascii=False, sort_keys=True) for r in records) + "\n"
        ).encode("utf-8"),
    }
    public_metrics = {k: v for k, v in metrics.items() if not k.startswith("_")}
    files["metrics.json"] = bd.json_bytes(public_metrics)
    files["README_FIRST.md"] = rp.readme(manifest, public_metrics).encode("utf-8")
    files["report.md"] = rp.report(
        manifest, {**public_metrics, "_": 0}, ctx.tax, ctx.crosswalk, ctx.plan
    ).encode("utf-8")
    manifest["files_sha256"] = bd.manifest_hashes({**files, "experiment_manifest.json": b""})
    files["experiment_manifest.json"] = bd.json_bytes(manifest)
    # metrics.json must reconcile with the manifest hash list; manifest excludes itself
    target = ctx.data / "reports" / BUNDLE_NAME
    digest = bd.assemble(files, target)
    secrets = [os.environ.get("JEV_API_KEY", "")]
    envfile = Path(".env")
    if envfile.exists():
        for line in envfile.read_text(encoding="utf-8").splitlines():
            if "=" in line and not line.lstrip().startswith("#"):
                value = line.split("=", 1)[1].strip().strip("'\"")
                if len(value) >= 12:
                    secrets.append(value)
    verdict = bd.validate(target, secrets, ctx.tax)
    (ctx.data / "reports" / "m1_1_c052_report.md").write_text(
        files["report.md"].decode("utf-8"), encoding="utf-8"
    )
    result = {
        "zip": str(target.resolve()),
        "bytes": target.stat().st_size,
        "sha256": digest,
        "validation": verdict,
    }
    print(json.dumps(result, indent=2, ensure_ascii=False))
    return 0 if verdict["ok"] else 1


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
            "c052-prepare",
            "Freeze the C0.5.2 cohort, STAPLE sample and dry-run plan (offline)",
            configure,
            prepare,
        )
    )
    registry.add(
        Subcommand(
            "c052-run", "Execute the approved C0.5.2 paid plan (budget-guarded)", configure_run, run
        )
    )
    registry.add(
        Subcommand(
            "c052-bundle", "Write and validate the single C0.5.2 review ZIP", configure, bundle
        )
    )
