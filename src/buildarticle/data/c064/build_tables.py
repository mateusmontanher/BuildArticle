"""Run the G0 SLAM census end to end and write the SLAM / provenance / longitudinal tables.

    python -m buildarticle.data.c064.build_tables --root . --out data/processed/m1_1_c064

Zero network, zero model calls. The historical identity database is opened read-only (immutable)
only to reconcile counts; no historical file is written.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import sqlite3
import time
from collections import Counter
from pathlib import Path
from typing import Any

from buildarticle.data.c064 import analysis as an
from buildarticle.data.c064 import slam_census as sc
from buildarticle.data.slam.ids import attempt_id


def write_csv(path: Path, rows: list[dict[str, Any]], fields: list[str] | None = None) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if fields is None:
        fields = list(rows[0]) if rows else []
        for r in rows:
            for k in r:
                if k not in fields:
                    fields.append(k)
    with path.open("w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=fields, lineterminator="\n")
        w.writeheader()
        for r in rows:
            w.writerow({k: r.get(k, "") for k in fields})


def write_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
        newline="\n",
    )


def file_digest(path: Path) -> str:
    return sc.sha256_file(path)


def snapshot(paths: list[Path]) -> dict[str, tuple[int, int]]:
    return {str(p): (p.stat().st_size, p.stat().st_mtime_ns) for p in paths if p.exists()}


def reconcile_identity_db(
    db_path: Path, c: sc.Census, d: sc.Derived, evs: list[an.Ev]
) -> dict[str, Any]:
    """Compare against the historical C0 identity map (read-only, immutable URI)."""
    uri = f"file:{db_path.as_posix()}?mode=ro&immutable=1"
    db = sqlite3.connect(uri, uri=True)
    out: dict[str, Any] = {"db": str(db_path.name)}
    hist_events: Counter[tuple[str, str, str]] = Counter()
    for track, part, status, n in db.execute(
        "SELECT track, partition, mapping_status, count(*) FROM source_item_map "
        "WHERE dataset='slam' GROUP BY 1,2,3"
    ):
        hist_events[(track, part, status)] = n
    mine: Counter[tuple[str, str, str]] = Counter()
    for v in evs:
        status = "classifiable" if v.canonical_status == "classifiable" else v.canonical_status
        mine[(v.e.track, v.e.official_partition, status)] += 1
    out["historical_event_counts"] = {f"{k[0]}.{k[1]}.{k[2]}": n for k, n in sorted(hist_events.items())}
    out["recomputed_event_counts"] = {f"{k[0]}.{k[1]}.{k[2]}": n for k, n in sorted(mine.items())}
    out["event_counts_equal"] = dict(hist_events) == dict(mine)
    hist_hashes = {
        r[0]
        for r in db.execute(
            "SELECT DISTINCT item_hash FROM source_item_map "
            "WHERE dataset='slam' AND mapping_status='classifiable'"
        )
    }
    my_hashes = {v.chash for v in evs if v.canonical_status == "classifiable"}
    out["historical_slam_classifiable_hashes"] = len(hist_hashes)
    out["recomputed_slam_classifiable_hashes"] = len(my_hashes)
    out["hash_sets_equal"] = hist_hashes == my_hashes
    # event-by-event item hash agreement for the classifiable events
    mine_by_event: dict[str, str] = {}
    for v in evs:
        if v.canonical_status == "classifiable":
            mine_by_event[attempt_id(v.e.track, v.e.native_id)] = v.chash
    mismatched = missing = 0
    seen = 0
    for ev_id, h in db.execute(
        "SELECT event_id, item_hash FROM source_item_map "
        "WHERE dataset='slam' AND mapping_status='classifiable'"
    ):
        seen += 1
        got = mine_by_event.get(ev_id)
        if got is None:
            missing += 1
        elif got != h:
            mismatched += 1
    out["event_hash_compare"] = {
        "historical_classifiable_events": seen,
        "recomputed_classifiable_events": len(mine_by_event),
        "historical_events_missing_in_recomputation": missing,
        "item_hash_mismatches": mismatched,
    }
    db.close()
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", type=Path, default=Path("."))
    ap.add_argument("--out", type=Path, default=Path("data/processed/m1_1_c064"))
    args = ap.parse_args()
    root: Path = args.root.resolve()
    out: Path = (root / args.out).resolve() if not args.out.is_absolute() else args.out
    t0 = time.time()
    watch = [
        root / "data/processed/m1_1_c0/identity-v1.sqlite3",
        root / "data/processed/m1_1_c0_final/identity-v1.sqlite3",
        root / "data/manifests/split-v1.csv",
        root / "data/processed/slam/assembly-manifest.json",
        root / "data/interim/slam/manifest.json",
        root / "data/processed/taxonomy/annotations.jsonl.gz",
        root / "data/processed/m1_1_c06/c06-queue.sqlite3",
        root / "data/processed/m1_1_c062/c062-ledger.sqlite3",
        root / "data/processed/staple/en_pt/questions.jsonl.gz",
    ] + sorted((root / "data/processed/m1_1_c063").glob("*.sqlite3"))
    before = snapshot(watch)

    checksum_files = sorted(
        p for p in (root / "datasets").glob("*") if p.is_file() and not p.name.startswith("._")
    ) + [
        root / "data/manifests/split-v1.csv",
        root / "data/manifests/split-v1.json",
        root / "data/interim/slam/manifest.json",
        root / "data/processed/slam/assembly-manifest.json",
    ]
    write_json(
        out / "audit/input_checksums.json",
        {
            "algorithm": "sha256",
            "files": {
                str(p.relative_to(root)).replace("\\", "/"): {
                    "size_bytes": p.stat().st_size,
                    "sha256": file_digest(p),
                }
                for p in checksum_files
            },
            "note": "STAPLE file checksums are in staple/staple_inventory.csv (agent A4).",
        },
    )
    split_map = sc.load_split_map(root / "data/manifests/split-v1.csv")
    c = sc.run_census(root / "datasets", split_map)
    d = sc.derive(c)
    lang_rows = sc.verify_languages(c)
    verified = an.stratum_verification(lang_rows)
    for row in lang_rows:
        row["direction_verified"] = verified[(str(row["track"]), str(row["format"]))]
    evs = an.evaluate(c, d, verified)
    write_csv(out / "provenance/language_evidence.csv", lang_rows)
    tables = an.census_tables(evs)
    tables.update(an.funnel_tables(evs))
    track_direction = {t: sc.direction_id(*sc.direction_of(t, "reverse_translate")) for t in sc.TRACKS}
    aggs = an.student_aggregates(c, evs)
    tables.update(an.history_tables(aggs, track_direction))
    tables["prompt_provenance_by_direction"] = an.provenance_table(evs)
    tables["prompt_deduplication_audit"] = an.dedup_table(c, d, evs)
    tables["track_population_comparison"] = an.population_comparison(c, evs)
    tables["direction_contradiction_events"] = an.contradiction_rows(c, evs)
    staple_summary_path = out / "staple/staple_direction_summary.csv"
    if staple_summary_path.is_file():
        from buildarticle.data.c064 import bank

        staple_texts = bank.staple_prompt_texts(root / "datasets")
        overlap = bank.prompt_overlap(evs, c, staple_texts)
        tables["slam_staple_compatibility"] = bank.compatibility_rows(
            bank.read_staple_summary(staple_summary_path), tables["direction_census"], overlap
        )
        tables["alternative_bank_feasibility"] = bank.alternative_bank_rows(c, evs)
    dest = {
        "slam_staple_compatibility": "staple",
        "alternative_bank_feasibility": "staple",
        "direction_census": "slam",
        "direction_track_modality_split": "slam",
        "direction_track_modality_project_split": "slam",
        "eligibility_funnel": "slam",
        "exclusion_reasons": "slam",
        "prompt_provenance_by_direction": "slam",
        "prompt_deduplication_audit": "slam",
        "student_history_summary": "longitudinal",
        "history_distributions": "longitudinal",
        "minimum_history_scenarios": "longitudinal",
        "track_population_comparison": "longitudinal",
        "direction_contradiction_events": "provenance",
    }
    for name, rows in tables.items():
        write_csv(out / dest[name] / f"{name}.csv", rows)

    with (root / "data/manifests/split-v1.csv").open(encoding="utf-8", newline="") as fh:
        split_rows = list(csv.DictReader(fh))
    write_json(out / "longitudinal/split_integrity.json", an.split_integrity(c, evs, aggs, split_rows))
    recon = reconcile_identity_db(root / "data/processed/m1_1_c0/identity-v1.sqlite3", c, d, evs)
    after = snapshot(watch)

    # supplementary exact counts used by the report and by A5
    per_track: dict[str, Any] = {}
    for track in sc.TRACKS:
        tv = [v for v in evs if v.e.track == track]
        uniq = [v for v in tv if not v.e.duplicate_event]
        el = [v for v in uniq if v.eligible]
        per_track[track] = {
            "raw_blocks": len(tv),
            "raw_token_lines": sum(v.e.n_tokens for v in tv),
            "unique_events": len(uniq),
            "duplicate_events": len(tv) - len(uniq),
            "identical_record_signature_repeats": sum(v.e.identical_signature for v in tv),
            "events_by_format": dict(Counter(v.e.fmt for v in uniq)),
            "eligible_events": len(el),
            "eligible_students": len({v.e.user for v in el}),
            "unique_students": len({v.e.user for v in uniq}),
            "eligible_events_by_project_split": dict(Counter(v.split for v in el)),
            "eligible_students_by_project_split": {
                s: len({v.e.user for v in el if v.split == s}) for s in sc.PROJECT_SPLITS
            },
            "eligible_events_by_official_partition": dict(Counter(v.e.official_partition for v in el)),
            "eligible_unique_prompt_keys": len({v.pkey for v in el}),
            "eligible_classifiable_canonical_hashes": len(
                {v.canon for v in el if v.canonical_status == "classifiable"}
            ),
            "eligible_content_keys": len({v.ckey for v in el if v.ckey}),
            "n_tokens_distribution": {
                str(k): n for k, n in sorted(Counter(v.e.n_tokens for v in uniq).items())
            },
            "eligible_n_tokens_distribution": {
                str(k): n for k, n in sorted(Counter(v.e.n_tokens for v in el).items())
            },
            "chronology_violations": sum(not v.e.chronology_ok for v in uniq),
            "outcome_structurally_invalid": sum(not v.e.outcome_ok for v in uniq),
            "informational_lexicon_direction_flags_all_false_positives": sum(
                v.contradicted for v in uniq
            ),
            "students_without_split": sum(1 for u in c.user_split[track] if u is None),
            "outcome_policy_events": dict(Counter(v.e.outcome_policy for v in uniq)),
        }
    pk_by_dir: dict[str, set[str]] = {}
    for v in evs:
        if v.eligible and v.pkey is not None:
            pk_by_dir.setdefault(v.direction, set()).add(v.pkey)
    en_es_keys, en_fr_keys = pk_by_dir.get("en>es", set()), pk_by_dir.get("en>fr", set())
    summary = {
        "prompt_key_overlap_between_directions": {
            "en>es_and_en>fr_shared_english_prompt_keys": len(en_es_keys & en_fr_keys),
            "union_of_all_eligible_prompt_keys": len(set().union(*pk_by_dir.values())),
            "sum_of_per_direction_prompt_keys": sum(len(s) for s in pk_by_dir.values()),
        },
        "generated_by": "buildarticle.data.c064.build_tables",
        "runtime_seconds": round(time.time() - t0, 1),
        "per_track": per_track,
        "file_facts": c.file_facts,
        "key_file_alignment": c.key_facts,
        "parser_anomalies": dict(c.anomalies),
        "distinct_prompt_texts": len(c.prompts),
        "distinct_item_keys": len(c.items),
        "items_with_multiple_prompt_variants": sum(1 for x in d.item_prompt_variants if x > 1),
        "reconciliation_with_historical_identity": recon,
        "historical_files_mutated": before != after,
        "historical_file_snapshots": {k: list(v) for k, v in after.items()},
        "eligibility_gates": list(an.GATES),
    }
    write_json(out / "analysis/slam_census_summary.json", summary)
    digest = hashlib.sha256(json.dumps(summary["per_track"], sort_keys=True).encode()).hexdigest()
    print(json.dumps({"per_track_digest": digest, "mutated": summary["historical_files_mutated"],
                      "recon_events_equal": recon["event_counts_equal"],
                      "recon_hashes_equal": recon["hash_sets_equal"],
                      "event_hash_compare": recon["event_hash_compare"]}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
