"""C0.5 CLI. Paid calls are opt-in and scoped to a frozen, fully priced dry run."""

import argparse
import csv
import hashlib
import json
import os
import sqlite3
import subprocess
import time
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

from buildarticle.data import jev_adapter as jev
from buildarticle.data.cli import Registry, Subcommand
from buildarticle.data.identity.canonicalization import IDENTITY_VERSION, canonical_json, sha256
from buildarticle.data.identity.mapping import read_json, verify
from buildarticle.data.label_cache import connect, lookup
from buildarticle.data.micro_pilot_sample import freeze

EVENT_FIELDS = (
    "student_alias",
    "track",
    "day_relative",
    "sequence_index",
    "session_index",
    "event_id_alias",
    "source_exercise_id_alias",
    "canonical_item_hash",
    "evidence_hash",
    "exercise_type",
    "evidence_excerpt",
    "all_tags",
    "offline_training_subject",
    "y_exercise",
    "response_time",
    "classification_status",
    "label_source",
    "taxonomy_version",
    "annotation_protocol_version",
)
ITEM_FIELDS = (
    "canonical_item_hash",
    "evidence_hash",
    "evidence",
    "exercise_type",
    "track",
    "all_tags",
    "offline_training_subject",
    "classification_status",
    "classification_id",
    "label_source",
    "provider_model_id",
    "provider_request_id",
    "taxonomy_version",
    "annotation_protocol_version",
    "occurrences",
    "reason",
    "noul_scores",
)


def write_json(path: Path, data: object) -> None:
    temp = path.with_suffix(".tmp")
    temp.write_text(canonical_json(data) + "\n", encoding="utf-8")
    temp.replace(path)


def records(
    db: sqlite3.Connection, sample: dict[str, Any]
) -> dict[str, tuple[str, list[dict[str, Any]]]]:
    groups: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in sample["events"]:
        groups[row["evidence_hash"]].append(row)
    result = {}
    for key, group in groups.items():
        row = db.execute("SELECT payload FROM canonical_items WHERE item_hash=?", (key,)).fetchone()
        if row is None or sha256(row[0]) != key:
            raise ValueError("source evidence disagrees with the C0 cache")
        result[key] = row[0], group
    return result


def build_plan(
    db: sqlite3.Connection,
    groups: dict[str, tuple[str, list[dict[str, Any]]]],
    taxonomy: jev.Taxonomy,
) -> list[dict[str, Any]]:
    plan = []
    for evidence_hash, (payload, events) in groups.items():
        if any(event["canonical_item_hash"] == evidence_hash for event in events):
            wire = jev.request_body(payload, taxonomy)
            row = lookup(db, payload, evidence_hash, jev.VERSIONS)
            plan.append(
                {
                    "item_hash": evidence_hash,
                    "key": jev.VERSIONS.key(evidence_hash),
                    "request_sha256": hashlib.sha256(wire).hexdigest(),
                    "bytes": len(wire),
                    "prior_cache_status": row["status"] if row else "miss",
                }
            )
    return sorted(plan, key=lambda x: (x["bytes"], x["key"]))


def write_csv(
    path: Path,
    fields: tuple[str, ...],
    records: list[dict[str, Any]],
) -> None:
    temp = path.with_suffix(".tmp")
    with temp.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(records)
    temp.replace(path)


def export(
    db: sqlite3.Connection,
    groups: dict[str, tuple[str, list[dict[str, Any]]]],
    taxonomy: jev.Taxonomy,
    reports: Path,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    items = []
    events = []
    for key, (payload, occurrences) in sorted(groups.items()):
        canonical = key if any(e["canonical_item_hash"] == key for e in occurrences) else None
        row = lookup(db, payload, key, jev.VERSIONS) if canonical else None
        ledger = (
            db.execute(
                "SELECT * FROM c05_usage WHERE classification_key=?", (jev.VERSIONS.key(key),)
            ).fetchone()
            if row
            else None
        )
        status = (
            row["status"] if row else ("pending" if canonical else occurrences[0]["mapping_status"])
        )
        scores = (
            json.loads(ledger["validated_answers"])
            if ledger and ledger["validated_answers"]
            else {}
        )
        tags = tuple(json.loads(row["all_tags"])) if row and row["all_tags"] else ()
        if tags and (set(tags) - taxonomy.ids or set(tags) - scores.keys()):
            raise ValueError("cache tags disagree with the frozen taxonomy or audit")
        subject = jev.operational_subject(tags, scores) if status == "classified" else None
        item = {
            "canonical_item_hash": canonical,
            "evidence_hash": key,
            "evidence": payload,
            "exercise_type": occurrences[0]["exercise_type"],
            "track": occurrences[0]["track"],
            "all_tags": canonical_json(tags),
            "offline_training_subject": subject,
            "classification_status": status,
            "classification_id": row["classification_id"] if row else None,
            "label_source": row["label_source"] if row else None,
            "provider_model_id": row["provider_model_id"] if row else None,
            "provider_request_id": row["request_id"] if row else None,
            "taxonomy_version": jev.TAXONOMY,
            "annotation_protocol_version": jev.PROTOCOL,
            "occurrences": len(occurrences),
            "reason": row["error_code"]
            if row
            else ("missing_prompt_or_reference" if status == "insufficient_evidence" else None),
            "noul_scores": canonical_json(scores) if scores else None,
        }
        items.append(item)
        for event in occurrences:
            evidence = json.loads(payload)
            excerpt = evidence["prompt_normalized"] or " ".join(
                evidence["reference_material_normalized"] or []
            )
            enriched = {**item, **event, "evidence_excerpt": excerpt}
            if not event["canonical_item_hash"]:
                enriched.update(
                    classification_status=event["mapping_status"],
                    all_tags="[]",
                    offline_training_subject=None,
                    label_source=None,
                )
            events.append(enriched)
    events.sort(key=lambda e: (e["student_alias"], e["day_relative"], e["sequence_index"]))
    write_csv(reports / "m1_1_micro_pilot_events.csv", EVENT_FIELDS, events)
    write_csv(reports / "m1_1_micro_pilot_items.csv", ITEM_FIELDS, items)
    return events, items


def configure(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--data", type=Path, default=Path("data"))
    parser.add_argument("--live", action="store_true")
    parser.add_argument("--limit", type=int)


def register_commands(registry: Registry) -> None:
    registry.add(
        Subcommand("c0-5-pilot", "Dry-run or execute the frozen C0.5 Jev sample", configure, run)
    )


def run(args: argparse.Namespace) -> int:
    data: Path = args.data
    output = data / "processed/m1_1_c0_5"
    output.mkdir(parents=True, exist_ok=True)
    catalog_path = data / "taxonomy/pedagogical-c0_5-provisional-v1.json"
    taxonomy = jev.Taxonomy.read(catalog_path)
    sample_path = output / "frozen-sample.json"
    dry_path = output / "dry-run.json"
    cache_path = data / "processed/m1_1_c0/identity-v1.sqlite3"
    with connect(cache_path) as db:
        if not sample_path.exists():
            if args.live:
                raise ValueError("complete the offline dry run before live execution")
            write_json(sample_path, freeze(data, db))
        sample = read_json(sample_path)
        verify(data / "manifests/split-v1.csv", sample["split_sha256"])
        groups = records(db, sample)
        plan = build_plan(db, groups, taxonomy)
        stable_plan = [
            {k: v for k, v in entry.items() if k != "prior_cache_status"} for entry in plan
        ]
        fingerprint = sha256(
            canonical_json(
                [sample, stable_plan, hashlib.sha256(catalog_path.read_bytes()).hexdigest()]
            )
        )
        if args.live and (
            not dry_path.exists() or read_json(dry_path)["fingerprint"] != fingerprint
        ):
            raise ValueError("live execution requires the matching dry run")
        jev.bind_scope(db, fingerprint, {entry["key"] for entry in plan})
        before = jev.totals(db)
        pending = [entry for entry in plan if entry["prior_cache_status"] in {"miss", "pending"}]
        bound = before["accounted_nano_usd"] + len(pending) * jev.REQUEST_RESERVE
        if bound > jev.TASK_BUDGET:
            raise ValueError("full plan exceeds the authorized task budget")
        if not dry_path.exists():
            write_json(
                dry_path,
                {
                    "fingerprint": fingerprint,
                    "entries": plan,
                    "cost_upper_nano_usd": bound,
                    "requests": [
                        json.loads(jev.request_body(groups[e["item_hash"]][0], taxonomy))
                        for e in plan
                    ],
                },
            )
        fail = None
        calls = 0
        print(
            f"C0.5: items={len(plan)}, pending={len(pending)}, upper_usd={bound / 1e9:.6f}",
            flush=True,
        )
        if args.live and pending:
            key = os.environ.get("JEV_API_KEY", "")
            if not key or any(ch.isspace() for ch in key):
                raise ValueError("JEV_API_KEY must be loaded via uv --env-file .env")
            if before["uncertain_calls"] or before["failed_calls"]:
                raise ValueError("reconcile prior failure or uncertain billing before continuing")
            limit = len(pending) if args.limit is None else args.limit
            if limit < 1 or (not before["successful_calls"] and limit != 1):
                raise ValueError("the initial live run is restricted to one schema probe")
            for entry in pending[:limit]:
                item_hash = entry["item_hash"]
                try:
                    calls += jev.classify(db, item_hash, groups[item_hash][0], taxonomy)
                except jev.ProviderFailure as error:
                    fail = error.code
                    print(f"Jev stopped: {fail}", flush=True)
                    break
                time.sleep(0.2)
        events, items = export(db, groups, taxonomy, data / "reports")
        after = jev.totals(db)
    write_json(
        output / "manifest.json",
        {
            "git_commit": subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip(),
            "sample_seed": sample["sample_seed"],
            "student_selection_policy": sample["student_selection_policy"],
            "split_sha256": sample["split_sha256"],
            "selection_sha256": sample["selection_sha256"],
            "dry_run_fingerprint": fingerprint,
            "identity_schema_version": IDENTITY_VERSION,
            "taxonomy_version": jev.TAXONOMY,
            "annotation_protocol_version": jev.PROTOCOL,
            "model": jev.MODEL,
            "cost_ceiling_usd": 1,
            "retries": 0,
            "usage": after,
            "pending_before": len(pending),
            "cache_hits_before": sum(e["prior_cache_status"] == "classified" for e in plan),
            "events": len(events),
            "canonical_items": len(plan),
            "item_statuses": dict(Counter(e["classification_status"] for e in items)),
            "event_statuses": dict(Counter(e["classification_status"] for e in events)),
            "calls_completed_this_run": calls,
            "failure": fail,
        },
    )
    return int(fail is not None)
