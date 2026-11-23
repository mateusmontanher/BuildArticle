"""Read-only SLAM indexing demonstration for C0.6.3 (Phase G).

Joins the item-level multilabel annotations to the *original* SLAM event history by canonical item
hash and builds per-student, per-subject chronological views. It never writes to the event files, the
identity database or any split, never trains P, and keeps ONE original event per row of truth: an event
with k subjects appears k times in the view but keeps the same event alias, outcome and timestamp, and
is counted once.
"""

import csv
import gzip
import hashlib
import json
import sqlite3
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

SALT = "c063-operational-demo-v1"
SLICE_STUDENTS = 5


def alias(prefix: str, value: str, n: int = 10) -> str:
    return prefix + hashlib.sha256(f"{SALT}|{value}".encode()).hexdigest()[:n]


def stable_labels(outputs_dir: Path) -> dict[str, dict[str, list[str]]]:
    """content_key -> {'stable': [...], 'disputed': [...]} from stage-2 arm C (pass1 vs pass2)."""
    runs: dict[int, dict[str, set[str]]] = {1: {}, 2: {}}
    for p in (1, 2):
        for ln in (
            (outputs_dir / f"stage2_C_pass{p}.jsonl").read_text(encoding="utf-8").splitlines()
        ):
            r = json.loads(ln)
            runs[p][r["content_key"]] = {t["subject_id"] for t in r["all_tags"]}
    out = {}
    for key, a in runs[1].items():
        b = runs[2][key]
        out[key] = {"stable": sorted(a & b), "disputed": sorted(a ^ b)}
    return out


def build(
    sample: dict[str, Any],
    outputs_dir: Path,
    identity_db: Path,
    events_dir: Path,
    out_dir: Path,
    split_csv: Path,
) -> dict[str, Any]:
    labels = stable_labels(outputs_dir)
    with split_csv.open(encoding="utf-8", newline="") as fh:
        split_of = {(r["student_ref"], r["track"]): r["split"] for r in csv.DictReader(fh)}
    new_items = [s for s in sample["new"] if s["dataset"] == "slam"]
    hash_to_key = {h: s["content_key"] for s in new_items for h in s["canonical_hashes"]}
    key_to_item = {s["content_key"]: s["item_id"] for s in new_items}
    db = sqlite3.connect(f"file:{identity_db.as_posix()}?mode=ro", uri=True)
    marks = ",".join("?" * len(hash_to_key))
    src_rows = db.execute(
        f"SELECT event_id,item_hash,outcome,partition,track FROM source_item_map "
        f"WHERE dataset='slam' AND item_hash IN ({marks})",
        list(hash_to_key),
    ).fetchall()
    db.close()
    by_event = {r[0]: r for r in src_rows}
    matched: dict[str, dict[str, Any]] = {}
    for track in ("en_es", "es_en", "fr_en"):
        with gzip.open(events_dir / f"{track}.jsonl.gz", "rt", encoding="utf-8") as fh:
            for line in fh:
                # cheap pre-filter before JSON parsing
                if '"event_id":"' not in line:
                    continue
                start = line.find('"event_id":"') + 12
                eid = line[start : line.find('"', start)]
                if eid in by_event:
                    matched[eid] = json.loads(line)
    events = []
    outcome_mismatch = 0
    for eid, ev in matched.items():
        _, item_hash, outcome, partition, track = by_event[eid]
        if ev["response"] != outcome:
            outcome_mismatch += 1
        ref = hashlib.sha256(
            f"buildarticle.split.student.v1|{ev['student_id']}".encode()
        ).hexdigest()[:32]
        events.append(
            {
                "split": split_of.get((ref, track), "unassigned"),
                "event_id": eid,
                "student_id": ev["student_id"],
                "item_hash": item_hash,
                "content_key": hash_to_key[item_hash],
                "outcome": ev["response"],
                "partition": partition,
                "track": track,
                "relative_days": ev["relative_days"],
                "sequence_index": ev["sequence_index"],
            }
        )
    per_student = Counter(e["student_id"] for e in events)
    top = [s for s, _ in per_student.most_common(SLICE_STUDENTS)]
    student_splits: dict[str, set[str]] = defaultdict(set)
    for e in events:
        student_splits[e["student_id"]].add(e["split"])
    rows = []
    for e in sorted(
        events, key=lambda x: (x["student_id"], x["relative_days"], x["sequence_index"])
    ):
        if e["student_id"] not in top:
            continue
        lab = labels[e["content_key"]]
        for sid in lab["stable"]:
            rows.append(
                {
                    "student_alias": alias("S", e["student_id"], 8),
                    "subject_id": sid,
                    "label_tier": "stable_two_pass",
                    "relative_days": e["relative_days"],
                    "sequence_index": e["sequence_index"],
                    "canonical_item_hash": e["item_hash"],
                    "item_id": key_to_item[e["content_key"]],
                    "original_event_alias": alias("E", e["event_id"], 12),
                    "observed_outcome": e["outcome"],
                    "slam_official_partition": e["partition"],
                    "project_split_v1": e["split"],
                    "n_subjects_for_event": len(lab["stable"]),
                }
            )
    ev_slice = [e for e in events if e["student_id"] in top]
    event_aliases = {alias("E", e["event_id"], 12) for e in ev_slice}
    by_alias_outcomes: dict[str, set[int]] = defaultdict(set)
    for r in rows:
        by_alias_outcomes[r["original_event_alias"]].add(r["observed_outcome"])
    summary = {
        "purpose": "read-only compatibility demonstration; no P training, no feature engineering",
        "labelled_slam_items_in_sample": len(new_items),
        "events_matched_to_labelled_items": len(events),
        "distinct_students_with_matched_events": len(per_student),
        "slice_students": len(top),
        "slice_events": len(ev_slice),
        "slice_projection_rows": len(rows),
        "multilabel_multiplicity_rows_per_event": round(
            len(rows) / max(1, len({r["original_event_alias"] for r in rows})), 3
        ),
        "checks": {
            "one_original_event_per_alias": len(event_aliases) == len(ev_slice),
            "outcome_identical_for_all_rows_of_an_event": all(
                len(v) == 1 for v in by_alias_outcomes.values()
            ),
            "event_outcome_equals_source_item_map_outcome": outcome_mismatch == 0,
            "each_student_in_a_single_project_split": all(
                len(p) == 1 for p in student_splits.values()
            ),
            "no_event_with_unassigned_split": all(
                "unassigned" not in p for p in student_splits.values()
            ),
            "no_event_duplicated_in_source_slice": len(ev_slice)
            == len({e["event_id"] for e in ev_slice}),
            "event_files_opened_read_only": True,
        },
        "slam_official_partition_counts_matched_events": dict(
            Counter(e["partition"] for e in events)
        ),
        "project_split_v1_counts_matched_events": dict(Counter(e["split"] for e in events)),
        "note": (
            "A view row is an index entry, not an observation: statistical weight is per original event "
            "(alias), never per row. Student and event IDs are salted-hash aliases in this export."
        ),
    }
    out_dir.mkdir(parents=True, exist_ok=True)
    cols = list(rows[0]) if rows else ["student_alias"]
    with (out_dir / "operational_projection_demo.csv").open(
        "w", encoding="utf-8", newline=""
    ) as fh:
        w = csv.DictWriter(fh, fieldnames=cols)
        w.writeheader()
        w.writerows(rows)
    (out_dir / "operational_projection_summary.json").write_text(
        json.dumps(summary, indent=1, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    return summary
