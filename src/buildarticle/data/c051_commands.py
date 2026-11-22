"""Offline-first, paired C0.5.1 experiment with explicit plan approval."""

import argparse
import csv
import json
import os
import sqlite3
import subprocess
import time
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

from buildarticle.data import c051_protocol as v2
from buildarticle.data import jev_adapter as jev
from buildarticle.data.cli import Registry, Subcommand
from buildarticle.data.identity.canonicalization import IDENTITY_VERSION, canonical_json, sha256
from buildarticle.data.identity.mapping import read_json, verify
from buildarticle.data.label_cache import Versions, connect, lookup
from buildarticle.data.micro_pilot_commands import EVENT_FIELDS, records, write_csv, write_json
from buildarticle.data.micro_pilot_sample import freeze
from buildarticle.data.taxonomy.staple import sha256_of

CATALOG = "pedagogical-c0_5-provisional-v1.json"
TERMINAL = {"classified", "abstained", "needs_review"}
VERSION = {"v1": jev.VERSIONS, "v2": v2.V2}
BUILD = {"v1": jev.request_body, "v2": v2.request_body}
PREFIX = "m1_1_c051_"


def read_csv(path: Path) -> list[dict[str, str]]:
    with path.open(encoding="utf-8", newline="") as stream:
        return list(csv.DictReader(stream))


def label(db: sqlite3.Connection, key: str, payload: str, versions: Versions) -> dict[str, Any]:
    row = lookup(db, payload, key, versions)
    if row is None:
        return {
            "status": "pending",
            "tags": (),
            "scores": None,
            "subject": None,
            "request_id": None,
        }
    status = row["status"]
    tags = tuple(json.loads(row["all_tags"] or "[]"))
    scores = None
    if status in TERMINAL:
        prefix = row["provenance"].split(":")[0]
        if prefix not in {"c05_usage", "c051_usage"} or row["provider_model_id"] != jev.MODEL:
            raise ValueError("incompatible cached provenance")
        usage = db.execute(
            f"SELECT validated_answers FROM {prefix} "
            "WHERE classification_key=? AND status='success'",
            (versions.key(key),),
        ).fetchone()
        if usage is None:
            raise ValueError("missing validated provider scores")
        scores = json.loads(usage[0])
        expected = (
            v2.decision(scores)
            if versions == v2.V2
            else (
                "classified"
                if scores[jev.EVIDENCE] >= jev.POSITIVE
                and any(p >= jev.POSITIVE for k, p in scores.items() if k != jev.EVIDENCE)
                else "abstained",
                tuple(
                    sorted(k for k, p in scores.items() if p >= jev.POSITIVE and k != jev.EVIDENCE)
                )
                if scores[jev.EVIDENCE] >= jev.POSITIVE
                else (),
                row["error_code"],
            )
        )
        if (status, tags, row["error_code"]) != expected:
            raise ValueError("cached decision differs from scores")
    subject = None
    if status == "classified" and scores is not None:
        subject = (
            v2.operational(tags, scores)
            if versions == v2.V2
            else jev.operational_subject(tags, scores)
        )
    return {
        "status": status,
        "tags": tags,
        "scores": scores,
        "subject": subject,
        "request_id": row["request_id"],
        "reason": row["error_code"],
        "label_source": row["label_source"],
        "model": row["provider_model_id"],
        "operational_status": "ambiguous_requires_review" if tags and not subject else status,
    }


def v1_snapshot(
    db: sqlite3.Connection,
    old: dict[str, tuple[str, list[dict[str, Any]]]],
    baseline: dict[str, dict[str, str]],
) -> dict[str, Any]:
    if len(baseline) != 297:
        raise ValueError("original C0.5 baseline must contain 297 canonical items")
    result = {}
    for key, item in sorted(baseline.items()):
        value = label(db, key, old[key][0], jev.VERSIONS)
        if (
            value["status"],
            list(value["tags"]),
            value["scores"],
            value["subject"] or "",
            value.get("reason") or "",
        ) != (
            item["classification_status"],
            json.loads(item["all_tags"]),
            json.loads(item["noul_scores"]),
            item["offline_training_subject"],
            item["reason"],
        ):
            raise ValueError("original C0.5 CSV and cached decision disagree")
        result[key] = value
    return result


def make_plan(
    db: sqlite3.Connection,
    old: dict[str, str],
    new_items: dict[str, tuple[str, list[dict[str, Any]]]],
    items: dict[str, tuple[str, list[dict[str, Any]]]],
    taxonomy: jev.Taxonomy,
) -> dict[str, Any]:
    calls: dict[str, dict[str, Any]] = {}

    def add(key: str, version: str) -> int:
        namespace = VERSION[version]
        classification_key = namespace.key(key)
        if classification_key in calls:
            return 0
        row = label(db, key, items[key][0], namespace)
        if row["status"] not in TERMINAL | {"pending"}:
            raise ValueError("pending cache recovery requires explicit reconciliation")
        wire = BUILD[version](items[key][0], taxonomy)
        calls[classification_key] = {
            "classification_key": classification_key,
            "item_hash": key,
            "version": version,
            "request_sha256": sha256(wire.decode()),
            "request_bytes": len(wire),
            "initial_cache_status": row["status"],
        }
        return int(row["status"] == "pending")

    misses = sum(add(key, version) for key in old for version in VERSION)
    pools: dict[str, list[str]] = defaultdict(list)
    for key, (payload, events) in new_items.items():
        if any(e["canonical_item_hash"] == key for e in events):
            first = events[0]
            pools[f"{first['track']}:{first['exercise_type']}:{v2.short(payload)}"].append(key)
    new = []
    for key in v2.stratum_order(pools, "new")[:35]:
        additional = sum(
            VERSION[version].key(key) not in calls
            and label(db, key, items[key][0], VERSION[version])["status"] == "pending"
            for version in VERSION
        )
        if (misses + additional) * jev.REQUEST_RESERVE > jev.C051_BUDGET:
            break
        new.append(key)
        misses += sum(add(key, version) for version in VERSION)
    if misses * jev.REQUEST_RESERVE > jev.C051_BUDGET or not new:
        raise ValueError("unable to fit a paired sample under the proposed cap")
    return {
        "old": old,
        "new": new,
        "calls": list(calls.values()),
        "misses": misses,
        "upper_nano_usd": misses * jev.REQUEST_RESERVE,
    }


def prefixed(value: dict[str, Any], prefix: str) -> dict[str, Any]:
    return {
        f"{prefix}_{k}": canonical_json(v) if isinstance(v, (tuple, dict)) else v
        for k, v in value.items()
    }


def agreement(a: dict[str, Any], b: dict[str, Any]) -> str:
    if not {a["status"], b["status"]} <= TERMINAL:
        return "pending_pair"
    if a["status"] == b["status"] == "classified":
        if a["tags"] == b["tags"]:
            return "exact_tags"
        return "partial_tags" if set(a["tags"]) & set(b["tags"]) else "disjoint_tags"
    if a["status"] == "classified":
        return "classification_to_abstention"
    if b["status"] == "classified":
        return "abstention_to_classification"
    return "both_without_tags"


def export(
    db: sqlite3.Connection,
    reports: Path,
    plan: dict[str, Any],
    old: dict[str, tuple[str, list[dict[str, Any]]]],
    new: dict[str, tuple[str, list[dict[str, Any]]]],
) -> dict[str, Any]:
    pairs = []
    histories: list[dict[str, Any]] = []
    new_rows = []
    labels: dict[str, tuple[dict[str, Any], dict[str, Any]]] = {}
    blind = []
    seen = set()
    old_order = v2.stratum_order(
        {
            s: [k for k, value in plan["old"].items() if value == s]
            for s in set(plan["old"].values())
        },
        "blind-old",
    )
    blind_keys = set(old_order[:25])
    blind_keys.update(v2.ordered((k for k in plan["new"] if k not in blind_keys), "blind-new")[:25])
    aliases = {
        key: f"item-{i:03d}"
        for i, key in enumerate(v2.ordered(set(plan["old"]) | set(new), "public-alias"), 1)
    }
    for cohort, group in (("old", old), ("new", new)):
        for key, (payload, events) in sorted(group.items()):
            if cohort == "old" and key not in plan["old"]:
                continue
            pair = key in (plan["old"] if cohort == "old" else plan["new"])
            state = json.loads(payload)
            source_ok = any(e["canonical_item_hash"] == key for e in events)
            if source_ok:
                a = label(db, key, payload, jev.VERSIONS)
                b = label(db, key, payload, v2.V2)
                if not pair and b["status"] == "pending":
                    b["status"] = "not_sampled"
            else:
                a = b = {
                    "status": "insufficient_source_evidence",
                    "subject": None,
                    "tags": (),
                    "scores": None,
                    "reason": "missing_source_evidence",
                }
            labels[key] = (a, b)
            outcome = agreement(a, b)
            decision_status = b["status"]
            if decision_status in {"abstained", "needs_review"}:
                decision_status = b["reason"] or decision_status
            row = {
                "item_alias": aliases[key],
                "canonical_item_hash": key if source_ok else None,
                "evidence_hash": key,
                "dataset": "slam",
                "track": events[0]["track"],
                "exercise_type": state["exercise_type"],
                "evidence_excerpt": state["prompt_normalized"],
                "comparison_group": cohort,
                "selection_stratum": plan["old"].get(key) if cohort == "old" else None,
                "v1_protocol_version": jev.PROTOCOL,
                "v2_protocol_version": v2.V2.protocol,
                "occurrences": len(events),
                "short_prompt": v2.short(payload),
                "agreement_type": outcome,
                "classification_changed": (
                    None
                    if outcome == "pending_pair"
                    else (a["status"], a["tags"]) != (b["status"], b["tags"])
                ),
                "abstention_transition": (
                    outcome
                    if outcome in {"classification_to_abstention", "abstention_to_classification"}
                    else None
                ),
                "v2_decision_status": decision_status,
                "human_review_status": "pending" if key in blind_keys else "",
                **prefixed(a, "v1"),
                **prefixed(b, "v2"),
            }
            if pair:
                pairs.append(row)
            if key in blind_keys and key not in seen:
                seen.add(key)
                blind.append(
                    {
                        "item_alias": aliases[key],
                        "source_language": state["source_language"],
                        "target_language": state["target_language"],
                        "exercise_type": state["exercise_type"],
                        "prompt": state["prompt_normalized"],
                        "reference": canonical_json(state["reference_material_normalized"]),
                        "human_subject_ids": "",
                        "human_uncertainty_or_abstention": "",
                        "reviewer_comments": "",
                    }
                )
            if cohort == "new":
                new_rows.append({**row, "evidence": payload})
                histories.extend(
                    {
                        **e,
                        "evidence_excerpt": row["evidence_excerpt"],
                        "classification_status": decision_status,
                        "all_tags": canonical_json(b["tags"]),
                        "offline_training_subject": b["subject"],
                        "taxonomy_version": jev.TAXONOMY,
                        "annotation_protocol_version": v2.V2.protocol,
                        "label_source": b.get("label_source"),
                        "operational_status": b.get("operational_status", b["status"]),
                    }
                    for e in events
                )
    histories.sort(key=lambda e: (e["student_alias"], e["day_relative"], e["sequence_index"]))
    blind.sort(key=lambda row: v2.ordered([row["item_alias"]], "blind-order")[0])
    for name, data in (("protocol_comparison", pairs), ("new_items", new_rows)):
        fields = tuple(dict.fromkeys(k for row in data for k in row))
        write_csv(reports / f"{PREFIX}{name}.csv", fields, data)
    write_csv(
        reports / f"{PREFIX}new_students_events.csv",
        (*EVENT_FIELDS, "operational_status"),
        histories,
    )
    blind_path = reports / f"{PREFIX}blind_human_review.csv"
    if not blind_path.exists():
        write_csv(blind_path, tuple(blind[0]), blind)

    metrics: dict[str, Any] = {}
    for cohort, group in (("old", old), ("new", new)):
        for track in ("en_es", "fr_en", "all"):
            subset = [
                r
                for r in pairs
                if r["comparison_group"] == cohort and (track == "all" or r["track"] == track)
            ]
            complete = [r for r in subset if r["agreement_type"] != "pending_pair"]
            complete_keys = {r["canonical_item_hash"] for r in complete}
            modality = [p for p in v2.modality_groups(group) if set(p) <= complete_keys]
            m: dict[str, Any] = {
                "planned_pairs": len(subset),
                "complete_pairs": len(complete),
                "paired_events": sum(r["occurrences"] for r in complete),
                "agreement": dict(Counter(r["agreement_type"] for r in complete)),
                "modality_pairs": len(modality),
            }
            for index, version in enumerate(VERSION):
                m[version] = {
                    "classified": sum(r[f"{version}_status"] == "classified" for r in complete),
                    "classified_events": sum(
                        r["occurrences"] for r in complete if r[f"{version}_status"] == "classified"
                    ),
                    "operational_items": sum(bool(r[f"{version}_subject"]) for r in complete),
                    "operational_events": sum(
                        r["occurrences"] for r in complete if r[f"{version}_subject"]
                    ),
                    "short_total": sum(r["short_prompt"] for r in complete),
                    "short_classified": sum(
                        r["short_prompt"] and r[f"{version}_status"] == "classified"
                        for r in complete
                    ),
                    "multilabel": sum(len(json.loads(r[f"{version}_tags"])) > 1 for r in complete),
                    "reasons": dict(
                        Counter(
                            r.get(f"{version}_reason") or r[f"{version}_status"] for r in complete
                        )
                    ),
                    "subjects": dict(
                        Counter(t for r in complete for t in json.loads(r[f"{version}_tags"]))
                    ),
                    "modality_exact": sum(
                        labels[a][index]["tags"] == labels[b][index]["tags"] for a, b in modality
                    ),
                }
                side = m[version]
                side["reason_pct"] = (
                    {
                        k: round(100 * count / len(complete), 4)
                        for k, count in side["reasons"].items()
                    }
                    if complete
                    else {}
                )
                for rate, numerator, denominator in (
                    ("item_coverage_pct", side["classified"], len(complete)),
                    ("event_tag_coverage_pct", side["classified_events"], m["paired_events"]),
                    ("item_operational_coverage_pct", side["operational_items"], len(complete)),
                    ("event_coverage_pct", side["operational_events"], m["paired_events"]),
                    ("short_coverage_pct", side["short_classified"], side["short_total"]),
                    ("multilabel_pct", side["multilabel"], len(complete)),
                    ("modality_agreement_pct", side["modality_exact"], len(modality)),
                ):
                    side[rate] = round(100 * numerator / denominator, 4) if denominator else None
            metrics[f"{cohort}/{track}"] = m
    metrics["blind_items"] = len(blind)
    metrics["new_statuses"] = dict(Counter(e["classification_status"] for e in histories))
    return metrics


def configure(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--data", type=Path, default=Path("data"))
    parser.add_argument("--approved-plan", help="Fingerprint explicitly approved by the researcher")


def register_commands(registry: Registry) -> None:
    registry.add(
        Subcommand("c051-pilot", "Prepare or execute the approved paired Jev plan", configure, run)
    )


def run(args: argparse.Namespace) -> int:
    data: Path = args.data
    local = data / "processed/m1_1_c051"
    report = data / "reports"
    local.mkdir(parents=True, exist_ok=True)
    previous = data / "processed/m1_1_c0_5/frozen-sample.json"
    baseline_paths = (
        previous,
        report / "m1_1_micro_pilot_events.csv",
        report / "m1_1_micro_pilot_items.csv",
        data / "taxonomy" / CATALOG,
    )
    digests = {p.name: sha256_of(p) for p in baseline_paths}
    baseline = {
        r["canonical_item_hash"]: r for r in read_csv(baseline_paths[2]) if r["canonical_item_hash"]
    }
    taxonomy = jev.Taxonomy.read(baseline_paths[3])
    old_cohort = read_json(previous)
    with connect(data / "processed/m1_1_c0/identity-v1.sqlite3") as db:
        new_path = local / "cohort.json"
        dry = local / "dry-run.json"
        if not new_path.exists():
            if args.approved_plan:
                raise ValueError("prepare the offline cohort before approval")
            write_json(new_path, freeze(data, db, baseline=old_cohort, seed=v2.SEED))
        cohort = read_json(new_path)
        verify(data / "manifests/split-v1.csv", cohort["split_sha256"])
        old, new = records(db, old_cohort), records(db, cohort)
        first = v1_snapshot(db, old, baseline)
        combined = {**old, **new}
        if dry.exists():
            sealed = read_json(dry)
            plan = sealed["plan"]
        else:
            if args.approved_plan:
                raise ValueError("prepare the offline dry run before approval")
            plan = make_plan(db, v2.old_sample(old, baseline), new, combined, taxonomy)
        fingerprint = sha256(canonical_json([plan, digests, cohort, first]))
        if dry.exists() and sealed["fingerprint"] != fingerprint:
            raise ValueError("frozen plan or original C0.5 baseline changed")
        for call in plan["calls"]:
            wire = BUILD[call["version"]](combined[call["item_hash"]][0], taxonomy)
            if sha256(wire.decode()) != call["request_sha256"]:
                raise ValueError("request differs from the frozen dry run")
        if not dry.exists():
            write_json(dry, {"fingerprint": fingerprint, "plan": plan, "baseline_digests": digests})
        jev.bind_scope(db, fingerprint, {x["classification_key"] for x in plan["calls"]}, "c051")
        print(
            fingerprint,
            len(plan["old"]),
            len(plan["new"]),
            plan["misses"],
            plan["upper_nano_usd"],
            flush=True,
        )
        failure = None
        if args.approved_plan:
            if args.approved_plan != fingerprint:
                raise ValueError("approval fingerprint does not match")
            if jev.totals(db, "c051")["uncertain_calls"]:
                raise ValueError("reconcile uncertain billing before continuing")
            key_env = os.environ.get("JEV_API_KEY", "")
            if not key_env or any(ch.isspace() for ch in key_env):
                raise ValueError("load JEV_API_KEY through uv --env-file .env")
            for entry in plan["calls"]:
                key = entry["item_hash"]
                version = entry["version"]
                try:
                    if jev.classify(
                        db,
                        key,
                        combined[key][0],
                        taxonomy,
                        scope="c051",
                        versions=VERSION[version],
                        build=BUILD[version],
                        decide=v2.decision if version == "v2" else None,
                    ):
                        time.sleep(0.2)
                except jev.ProviderFailure as error:
                    failure = error.code
                    break
        if first != v1_snapshot(db, old, baseline):
            raise ValueError("original V1 records changed")
        for path in baseline_paths:
            verify(path, digests[path.name])
        metrics = export(db, report, plan, old, new)
        usage = jev.totals(db, "c051")
        unique_processed = db.execute("""
            SELECT count(DISTINCT c.item_hash) FROM c051_usage u
            JOIN label_cache c USING (classification_key) WHERE u.status='success'
        """).fetchone()[0]
    slam = read_json(data / "interim/slam/manifest.json")
    write_json(
        local / "manifest.json",
        {
            "git_commit": subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip(),
            "student_selection_seed": cohort["sample_seed"],
            "selection_sha256": cohort["selection_sha256"],
            "selected_student_aliases": sorted({e["student_alias"] for e in cohort["events"]}),
            "source_digests": {
                t: slam["tracks"][t]["partitions"]["train"]["sha256"] for t in ("en_es", "fr_en")
            },
            "split_sha256": cohort["split_sha256"],
            "canonical_identity_version": IDENTITY_VERSION,
            "taxonomy_version": jev.TAXONOMY,
            "v1_protocol_version": jev.PROTOCOL,
            "v2_protocol_version": v2.V2.protocol,
            "jev_model_id": jev.MODEL,
            "sampling_strategy": cohort["student_selection_policy"],
            "fingerprint": fingerprint,
            "paired_item_count": len(set(plan["old"]) | set(plan["new"])),
            "human_review_item_count": metrics["blind_items"],
            "budget_cap": 0.25,
            "approved_plan_supplied": bool(args.approved_plan or usage["reserved_calls"]),
            "planned_request_count": plan["misses"],
            "planned_upper_usd": plan["upper_nano_usd"] / 1e9,
            "calculated_spend": usage["metered_nano_usd"] / 1e9,
            "processed_unique_items": unique_processed,
            "calculated_spend_per_processed_item_usd": (
                usage["metered_nano_usd"] / 1e9 / unique_processed if unique_processed else None
            ),
            "usage": usage,
            "metrics": metrics,
            "new_events": len(cohort["events"]),
            "new_canonical_items": sum(
                any(e["canonical_item_hash"] == k for e in events) for k, (_, events) in new.items()
            ),
            "overlap_with_v1": len(set(new) & set(baseline)),
            "failure": failure,
            "retries": 0,
        },
    )
    return int(failure is not None)
