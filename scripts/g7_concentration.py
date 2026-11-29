"""Extend frozen G6.8 concentration diagnostics using the project-train store."""

import csv
import json
import sqlite3
from collections import defaultdict
from collections.abc import Iterable, Mapping
from contextlib import closing
from pathlib import Path
from typing import Any

from g6_g68_statistics import concentration, distribution

from buildarticle.data.c064.g6 import g67_inputs as frozen

BASELINE = frozen.REPORTS / "c064_g7_canonical_baseline.json"
BASELINE_SHA256 = "428c451e9eb3315038e784316e0d3bcc105d7f70259f04271876a866ff5832e7"
OUTPUT = frozen.REPORTS / "c064_g7_concentration_diagnostics.csv"
VARIANTS = {
    "primary": "primary_y_masked",
    "hybrid_partial": "hybrid_partial_masked",
    "abstain": "abstain_y_masked",
    "abstain_partial": "abstain_partial_y_masked",
}
TARGET_DATABASE = "data/processed/m1_1_c064_g6/restricted/g67/v1/observations.sqlite3"


def flag_reasons(metrics: Mapping[str, Mapping[str, float | None]]) -> list[str]:
    flags = []
    for group in ("errors_by_pattern", "errors_by_student"):
        values = metrics[group]
        effective = values["effective_units_inverse_simpson"]
        top_1 = values["top_1_share"]
        if effective is not None and effective < 20:
            flags.append(f"{group}:neff_lt_20")
        if top_1 is not None and top_1 > 0.25:
            flags.append(f"{group}:top_1_gt_25pct")
    return flags


def correct_counts(db: sqlite3.Connection, grouping: str) -> dict[str, list[int]]:
    if grouping == "student":
        dimension = "e.student_ref"
    elif grouping == "pattern":
        dimension = "e.pattern_fp"
    else:
        raise ValueError("Unexpected concentration grouping")
    result: dict[str, list[int]] = defaultdict(list)
    for subject, count in db.execute(f"""
        SELECT s.subject_id, count(*)
        FROM pattern_subjects s JOIN events e USING (pattern_fp)
        WHERE s.primary_y = 0 GROUP BY s.subject_id, {dimension}
    """):
        result[subject].append(count)
    return result


def day_depths(db: sqlite3.Connection) -> dict[str, tuple[list[int], list[int], list[int]]]:
    """Return depth samples without retaining or exporting any student or day key."""
    result: dict[str, tuple[list[int], list[int], list[int]]] = defaultdict(lambda: ([], [], []))
    for subject, correct, error in db.execute("""
        SELECT s.subject_id, sum(s.primary_y = 0), sum(s.primary_y = 1)
        FROM pattern_subjects s JOIN events e USING (pattern_fp)
        GROUP BY s.subject_id, e.student_ref, e.days
    """):
        correct, error = correct or 0, error or 0
        correct_days, error_days, primary_days = result[subject]
        correct_days.append(correct)
        error_days.append(error)
        primary_days.append(correct + error)
    return result


def encode_distribution(values: Iterable[int], population: int) -> str:
    summary = distribution(values, population)
    return json.dumps(
        {
            "units": population,
            "depth_intervals": summary["depth_intervals"],
            "quantiles_nearest_rank": summary["quantiles_nearest_rank"],
        },
        separators=(",", ":"),
        sort_keys=True,
    )


def rows() -> list[dict[str, Any]]:
    if frozen.sha(BASELINE) != BASELINE_SHA256:
        raise ValueError("Canonical G7 baseline fingerprint differs")
    baseline = frozen.read(BASELINE)["subjects"]
    closure = frozen.read(frozen.MANIFESTS / "c064_g68_closure_manifest.json")
    materialized = frozen.read(frozen.MANIFESTS / "c064_g67_manifest.json")
    db_path = frozen.ROOT / TARGET_DATABASE
    if (
        materialized["restricted_dataset"] != TARGET_DATABASE
        or materialized["logical_sha256"] != closure["restricted_dataset_logical_sha256"]
        or db_path.stat().st_size != materialized["database_bytes"]
    ):
        raise ValueError("Unexpected frozen observation store")
    reports = {}
    for name in ("longitudinal", "sensitivity", "subject_support", "population"):
        path = frozen.REPORTS / f"c064_g68_{name}.json"
        if (
            frozen.sha(path)
            != closure["audit_artifacts_sha256"][path.relative_to(frozen.ROOT).as_posix()]
        ):
            raise ValueError(f"Frozen report fingerprint differs: {name}")
        reports[name] = frozen.read(path)
    with closing(frozen.ro(db_path)) as db:
        db.execute("PRAGMA query_only = ON")
        metadata = dict(db.execute("SELECT key, value FROM metadata"))
        if metadata["logical_sha256"] != materialized["logical_sha256"]:
            raise ValueError("Observation store fingerprint metadata differs")
        correct_students = correct_counts(db, "student")
        correct_patterns = correct_counts(db, "pattern")
        days = day_depths(db)
    population = reports["population"]["counts"]["students"]
    subject_support = reports["subject_support"]
    longitudinal = reports["longitudinal"]
    sensitivity = reports["sensitivity"]["by_subject"]
    output = []
    for subject, base in sorted(baseline.items()):
        support = subject_support[subject]
        history = longitudinal[subject]
        counts_correct = correct_students.get(subject, [])
        counts_patterns = correct_patterns.get(subject, [])
        days_correct, days_error, days_primary = days.get(subject, ([], [], []))
        if (
            sum(counts_correct) != sum(counts_patterns)
            or sum(days_correct) != support["correct_events"]
            or sum(counts_patterns) != support["correct_events"]
            or sum(days_error) != support["error_events"]
            or len(counts_patterns) != support["correct_patterns"]
            or len(counts_correct) != support["students_correct"]
        ):
            raise ValueError(f"Supplementary diagnostics do not reconcile for {subject}")
        metrics = {
            **history["concentration"],
            "correct_by_student": concentration(counts_correct),
            "correct_by_pattern": concentration(counts_patterns),
        }
        reasons = flag_reasons(metrics)
        e30 = min(base["metrics"].values()) >= 30
        row: dict[str, Any] = {
            "subject_id": subject,
            "p30": int(e30 and base["preliminary"]["training"] == "CANDIDATE"),
            "e30": int(e30),
            "error_concentration_flag": int(bool(reasons)),
            "error_concentration_reasons": ";".join(reasons),
            "students_exposed": support["students_exposed"],
            "students_supervised": support["students_supervised"],
            "students_correct": support["students_correct"],
            "students_error": support["students_error"],
            "students_both": support["students_both"],
            "students_with_primary_on_two_or_more_days": history[
                "students_with_primary_on_two_or_more_days"
            ],
        }
        for prefix, variant in VARIANTS.items():
            row.update(
                {f"{prefix}_{key}": val for key, val in sensitivity[subject][variant].items()}
            )
        for group, values in metrics.items():
            row.update({f"{group}_{key}": val for key, val in values.items()})
        row.update(
            {
                f"{name}_by_student_distribution": json.dumps(
                    value, separators=(",", ":"), sort_keys=True
                )
                for name, value in history["student_support"].items()
            }
        )
        row["correct_by_student_distribution"] = encode_distribution(counts_correct, population)
        for name, values in (
            ("correct", days_correct),
            ("errors", days_error),
            ("primary", days_primary),
        ):
            row[f"{name}_by_exposed_student_day_distribution"] = encode_distribution(
                values, len(days_primary)
            )
        output.append(row)
    return output


def write_csv(target: Path) -> None:
    result = rows()
    with target.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(result[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(result)


if __name__ == "__main__":
    write_csv(OUTPUT)
