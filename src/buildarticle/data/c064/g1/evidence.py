"""Aggregated, outcome-free evidence tables derived from the written G1 artifacts.

These tables let the review bundle recompute every principal summary offline. They hold hashed
exercise/prompt identifiers and counts only: no raw student id, no prompt text, no outcome.
"""

from __future__ import annotations

from collections import Counter
from pathlib import Path
from typing import Any

from buildarticle.data.c064.g1 import contract as k
from buildarticle.data.c064.g1 import identity as ident
from buildarticle.data.c064.g1.run import write_plain_csv


def build_evidence(out: Path, dest: Path) -> dict[str, Any]:
    events = {s: ident.read_csv_gz(out / k.ARTIFACTS[f"slam_events_{s}"]) for s in k.PROJECT_SPLITS}
    catalog = {
        r["canonical_item_hash"]: r
        for r in ident.read_csv_gz(out / k.ARTIFACTS["slam_exercise_catalog"])
    }
    # (1) per canonical exercise: split membership (counts) -> offline union / overlap recomputation
    per_item: dict[str, Counter[str]] = {}
    for split, rows in events.items():
        for r in rows:
            per_item.setdefault(r["canonical_item_hash"], Counter())[split] += 1
    membership = [
        {
            "canonical_item_hash": h,
            "content_key": catalog[h]["content_key"],
            "prompt_key": catalog[h]["prompt_key"],
            "modality": catalog[h]["modality"],
            **{f"events_{s}": per_item[h].get(s, 0) for s in k.PROJECT_SPLITS},
        }
        for h in sorted(per_item)
    ]
    write_plain_csv(dest / "analysis/item_split_membership.csv", membership)
    # (2) events cross-tab
    cross: Counter[tuple[str, str, str, str]] = Counter()
    for split, rows in events.items():
        for r in rows:
            cross[(split, r["original_split"], r["modality"], r["session_type"])] += 1
    write_plain_csv(
        dest / "analysis/events_cross_tab.csv",
        [
            {
                "frozen_split": s,
                "provider_partition": p,
                "modality": m,
                "session_type": x,
                "events": n,
            }
            for (s, p, m, x), n in sorted(cross.items())
        ],
    )
    # (3) events-per-student distribution (no student identifier)
    dist_rows: list[dict[str, Any]] = []
    for split, rows in events.items():
        per_student = Counter(r["student_id"] for r in rows)
        for n_events, n_students in sorted(Counter(per_student.values()).items()):
            dist_rows.append(
                {"frozen_split": split, "events_per_student": n_events, "students": n_students}
            )
    write_plain_csv(dest / "analysis/student_event_count_distribution.csv", dist_rows)
    # (4) training outcomes: aggregate only (frozen-train students; never held-out)
    outcomes = ident.read_csv_gz(out / k.ARTIFACTS["slam_train_outcomes"])
    y = Counter(r["Y_error"] for r in outcomes)
    write_plain_csv(
        dest / "analysis/train_outcome_summary.csv",
        [
            {
                "scope": "frozen_train_students_only",
                "supervised_training_examples": len(outcomes),
                "Y_error_0": y.get("0", 0),
                "Y_error_1": y.get("1", 0),
                "Y_error_1_share": round(y.get("1", 0) / len(outcomes), 6) if outcomes else "",
                "validation_test_outcomes": "not accessed, not derived, not exported",
            }
        ],
    )
    return {"items": len(membership), "cross_tab_cells": len(cross)}
