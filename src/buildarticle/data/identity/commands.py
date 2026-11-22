"""Corpus-wide C0 runner. Outputs a local SQLite manifest and deterministic dry run."""

import argparse
import json
import sqlite3
from collections import Counter
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import Any

from buildarticle.data.cli import Registry, Subcommand
from buildarticle.data.identity.canonicalization import (
    IDENTITY_VERSION,
    NORMALIZER_VERSION,
    canonical_json,
    sha256,
)
from buildarticle.data.identity.costing import Pricing, estimate
from buildarticle.data.identity.mapping import (
    INSERT_MAPPING,
    quarantine_conflicts,
    read_json,
    slam_rows,
    staple_rows,
    verify,
)
from buildarticle.data.label_cache import PAID_CALLS_ENABLED, Versions, connect, lookup, plan_status
from buildarticle.data.taxonomy.staple import sha256_of


def configure(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--data", type=Path, default=Path("data"))
    parser.add_argument("--sources", type=Path, default=Path("datasets"))
    parser.add_argument("--output", type=Path, default=Path("data/processed/m1_1_c0"))
    parser.add_argument("--taxonomy-version", default="pedagogical-unfrozen-c0")
    parser.add_argument("--protocol-version", default="subject-dry-run-v1")
    parser.add_argument("--pricing", type=Path)


def register_commands(registry: Registry) -> None:
    registry.add(
        Subcommand("c0-build", "Build the offline C0 map, cache and dry run", configure, run)
    )


def verify_sources(root: Path, inventory: dict[str, Any]) -> None:
    observed = {path.relative_to(root).as_posix() for path in root.rglob("*") if path.is_file()}
    expected = {row["path"] for row in inventory["files"]}
    if observed != expected:
        raise ValueError("source inventory differs from current tree")
    for row in inventory["files"]:
        verify(root / row["path"], row["sha256"])


def build(db: sqlite3.Connection, root: Path, data: Path) -> dict[str, Any]:
    inventory = read_json(data / "manifests/source-inventory.json")
    canonical_path = data / "manifests/canonical-sources.json"
    canonical = read_json(canonical_path)
    base = data / "interim/slam"
    slam = read_json(base / "manifest.json")
    if slam["limit_users"] is not None:
        raise ValueError("C0 requires the full M1 corpus")
    if (
        slam["source_tree_sha256"] != inventory["source_tree_sha256"]
        or canonical["source_tree_sha256"] != inventory["source_tree_sha256"]
        or slam["canonical_sources_sha256"] != sha256_of(canonical_path)
    ):
        raise ValueError("M1 manifests disagree about the source tree")
    indexed = {f["path"]: f["sha256"] for f in inventory["files"]}
    for row in canonical["entries"]:
        if row["status"] != "MISSING_REQUIRED" and indexed.get(row["path"]) != row["sha256"]:
            raise ValueError("canonical source digest differs from inventory")
    verify_sources(root, inventory)
    fingerprint = sha256(canonical_json([IDENTITY_VERSION, NORMALIZER_VERSION, slam, canonical]))
    with db:
        db.execute("BEGIN IMMEDIATE")
        prior = db.execute("SELECT fingerprint FROM corpus").fetchone()
        if prior is not None and prior[0] != fingerprint:
            raise ValueError("corpus snapshot differs. Choose a different output path")
        for track, facts in sorted(slam["tracks"].items()):
            if prior is None:
                print(f"Indexing SLAM {track}", flush=True)
                db.executemany(INSERT_MAPPING, slam_rows(db, base, track, facts))
            else:
                for output in facts["outputs"].values():
                    verify(base / output["path"], output["sha256"])
        if prior is None:
            print("Indexing STAPLE gold and blind prompts", flush=True)
            db.executemany(INSERT_MAPPING, staple_rows(db, root, canonical["entries"]))
            quarantine_conflicts(db)
            db.execute("INSERT INTO corpus VALUES (?)", (fingerprint,))
    split = read_json(data / "manifests/split-v1.json")
    verify(data / "manifests" / split["csv_file"], split["csv_sha256"])
    verify(base / slam["students"]["path"], slam["students"]["sha256"])
    assembly = read_json(data / "processed/slam/assembly-manifest.json")
    for track, stats in assembly["tracks"].items():
        if stats["exercises"] != slam["tracks"][track]["outputs"]["exercises"]["rows"]:
            raise ValueError(f"{track}: M1 assembly totals disagree")
        for kind in ("events", "unannotated"):
            verify(data / f"processed/slam/{kind}/{track}.jsonl.gz", stats[f"{kind}_sha256"])
    return {
        "corpus_fingerprint": fingerprint,
        "source_tree_sha256": inventory["source_tree_sha256"],
        "source_files": len(inventory["files"]),
        "source_duplicate_groups": len(inventory["duplicate_groups"]),
        "students_m1": slam["students"]["rows"],
        "prepared_events_m1": {track: r["events"] for track, r in assembly["tracks"].items()},
        "split_sha256": split["csv_sha256"],
    }


def request(item_hash: str, payload: str, versions: Versions) -> dict[str, Any]:
    return {
        "classification_key": versions.key(item_hash),
        "taxonomy_version": versions.taxonomy,
        "annotation_protocol_version": versions.protocol,
        "item": json.loads(payload),
    }


def plan_classification(
    db: sqlite3.Connection, versions: Versions, pricing: Pricing
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    metrics: dict[str, Any] = {}
    research_sizes: list[int] = []
    other_sizes: list[int] = []
    samples: list[dict[str, Any]] = []
    groups = db.execute("SELECT DISTINCT dataset,track FROM source_item_map ORDER BY 1,2")
    for dataset, track in groups:
        scope = (dataset, track)
        # Blind copies verified against gold are extra provenance, not extra source items.
        stats = db.execute(
            """
            SELECT count(*) AS source_record_count, count(event_id) AS observed_event_count,
              count(*) FILTER(WHERE evidence_used <> 'blind_prompt+verified_gold'
                OR mapping_status <> 'classifiable') AS source_item_count,
              count(DISTINCT item_hash) AS unique_canonical_item_count,
              count(DISTINCT legacy_item) AS m1_token_signature_count,
              count(event_id) FILTER(WHERE mapping_status='classifiable') AS covered_events
            FROM source_item_map WHERE dataset=? AND track=?
        """,
            scope,
        ).fetchone()
        group = dict(stats)
        group["classifiable_item_count"] = group["unique_canonical_item_count"]
        by_status = db.execute(
            """
            SELECT mapping_status, count(*) FROM source_item_map
            WHERE dataset=? AND track=? GROUP BY mapping_status
        """,
            scope,
        )
        group["mapping_statuses"] = dict(by_status)
        for status in ("insufficient_evidence", "ambiguous_identity", "needs_review"):
            group[f"{status}_count"] = group["mapping_statuses"].get(status, 0)
        baseline = group["mapping_statuses"].get("classifiable", 0)
        if dataset == "staple":
            baseline -= db.execute(
                """
                SELECT count(*) FROM source_item_map WHERE dataset=? AND track=?
                AND evidence_used='blind_prompt+verified_gold' AND mapping_status='classifiable'
            """,
                scope,
            ).fetchone()[0]
        group["classifiable_source_item_count"] = baseline
        group["deduplication_ratio"] = (
            1 - group["classifiable_item_count"] / baseline if baseline else None
        )
        group["event_coverage"] = (
            group["covered_events"] / group["observed_event_count"]
            if group["observed_event_count"]
            else None
        )
        group["outcome_counts"] = [
            dict(row)
            for row in db.execute(
                """
            SELECT mapping_status, outcome, count(*) AS events FROM source_item_map
            WHERE dataset=? AND track=? AND event_id IS NOT NULL
            GROUP BY mapping_status,outcome ORDER BY mapping_status,outcome
        """,
                scope,
            )
        ]
        group["cross_dataset_reuse_count"] = db.execute(
            """
            SELECT count(*) FROM (
                SELECT DISTINCT dataset,item_hash FROM source_item_map
                WHERE dataset=? AND track=? AND item_hash IS NOT NULL
            ) AS m WHERE EXISTS (
                SELECT 1 FROM source_item_map AS other
                WHERE other.item_hash=m.item_hash AND other.dataset<>m.dataset
            )
        """,
            scope,
        ).fetchone()[0]
        statuses: Counter[str] = Counter()
        sample_count: Counter[str] = Counter()
        pending_sizes: list[int] = []
        for item_hash, payload in db.execute(
            """
            SELECT item_hash,payload FROM canonical_items JOIN (
                SELECT DISTINCT item_hash FROM source_item_map WHERE dataset=? AND track=?
            ) USING (item_hash) ORDER BY item_hash
        """,
            scope,
        ):
            row = lookup(db, payload, item_hash, versions)
            status = plan_status(row)
            statuses[status] += 1
            if status == "pending":
                preview = request(item_hash, payload, versions)
                pending_sizes.append(len(canonical_json(preview).encode("utf-8")))
                mode = preview["item"]["exercise_type"]
                if sample_count[mode] < 2:
                    samples.append(preview)
                    sample_count[mode] += 1
        group["cache_statuses"] = dict(statuses)
        group["cache_hit_count"] = statuses["cache_hit"]
        group["cache_miss_count"] = statuses["pending"]
        group["protocol_eligible_for_execution"] = False
        group["pending_payload_utf8_bytes"] = sum(pending_sizes)
        group["max_pending_payload_utf8_bytes"] = max(pending_sizes, default=0)
        metrics[f"{dataset}/{track}"] = group
        (research_sizes if dataset == "slam" or track == "en_pt" else other_sizes).extend(
            pending_sizes
        )
    return {
        "metrics": metrics,
        "research_scope_estimate": estimate(research_sizes, pricing),
        "additional_staple_tracks_estimate": estimate(other_sizes, pricing),
    }, samples


def run(args: argparse.Namespace) -> int:
    versions = Versions(args.taxonomy_version, args.protocol_version)
    pricing = Pricing(**read_json(args.pricing)) if args.pricing else Pricing()
    if args.output.resolve().is_relative_to(args.sources.resolve()):
        raise ValueError("output may not be inside the immutable source directory")
    args.output.mkdir(parents=True, exist_ok=True)
    with connect(args.output / "identity-v1.sqlite3") as db:
        manifest = build(db, args.sources, args.data)
        with db:
            db.execute("BEGIN")
            plan, samples = plan_classification(db, versions, pricing)
    manifest.update(plan)
    manifest.update(
        {
            "taxonomy_version": versions.taxonomy,
            "annotation_protocol_version": versions.protocol,
            "paid_calls_enabled": PAID_CALLS_ENABLED,
            "authorized_budget_usd": 0,
            "provider_calls": 0,
        }
    )
    for name, value in (("metrics-v1.json", manifest), ("dry-run-v1.json", samples)):
        target = args.output / name
        with NamedTemporaryFile(
            mode="w", encoding="utf-8", newline="\n", dir=target.parent, delete=False
        ) as stream:
            temporary = Path(stream.name)
            json.dump(value, stream, sort_keys=True, ensure_ascii=False, indent=2)
            stream.write("\n")
        try:
            temporary.replace(target)
        finally:
            temporary.unlink(missing_ok=True)
    print(f"C0 output: {args.output}")
    return 0
