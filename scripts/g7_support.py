"""Compute G7 subject-level support from frozen training-only aggregates."""

import csv
import hashlib
import io
import json
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
REPORTS = ROOT / "data/reports"
MANIFESTS = ROOT / "data/manifests"
BASELINE_SHA256 = "428c451e9eb3315038e784316e0d3bcc105d7f70259f04271876a866ff5832e7"
THRESHOLDS = (10, 20, 30, 50, 100)
MEASURES = (
    "correct_patterns",
    "error_patterns",
    "correct_events",
    "error_events",
    "students_error",
    "students_with_primary_on_two_or_more_days",
)
CANDIDATES = ("CANDIDATE_SHARED", "CANDIDATE_SLAM_ONLY")
Cell = str | int | float


def below_threshold(metrics: Mapping[str, Cell], k: int) -> list[str]:
    return [f"{key}={metrics[key]}" for key in MEASURES if int(metrics[key]) < k]


def read_json(path: Path) -> dict[str, Any]:
    value: dict[str, Any] = json.loads(path.read_bytes())
    return value


def verify_sha256(path: Path, expected: str) -> None:
    with path.open("rb") as handle:
        actual = hashlib.file_digest(handle, "sha256").hexdigest()
    if actual != expected:
        raise ValueError(f"Fingerprint mismatch: {path}")


def historical_support() -> dict[str, dict[str, str]]:
    manifest = read_json(MANIFESTS / "c064_g52r_partition_and_eligibility_manifest.json")
    path = ROOT / manifest["bundle"]["path"]
    verify_sha256(path, manifest["bundle"]["sha256"])
    with ZipFile(path) as archive:
        grid = archive.read("phase5/sanitized/subject_support_grid.csv").decode("utf-8")
        matrix = archive.read("phase5/sanitized/preliminary_eligibility_matrix.csv").decode("utf-8")
    counts = {row["subject_id"]: row for row in csv.DictReader(io.StringIO(grid))}
    evidence = {row["subject_id"]: row for row in csv.DictReader(io.StringIO(matrix))}
    if len(counts) != 38 or counts.keys() != evidence.keys():
        raise ValueError("Incomplete historical support evidence")
    for sid, row in evidence.items():
        if counts[sid]["students_n_ge_5_days_ge_3"] != row["students_ge5_exposures_and_ge3_days"]:
            raise ValueError(f"Historical support disagrees: {sid}")
    return evidence


def support_row(
    sid: str,
    baseline: Mapping[str, Any],
    support: Mapping[str, Any],
    old: Mapping[str, str],
    np5: bool,
) -> dict[str, Cell]:
    metrics = {key: int(baseline["metrics"][key]) for key in MEASURES}
    category = baseline["preliminary"]["category"]
    if old["category"] != category or (
        np5 and (metrics["correct_events"] or metrics["error_events"])
    ):
        raise ValueError(f"Frozen disposition or NP5 mismatch: {sid}")
    failed = below_threshold(metrics, 30)
    e30 = not failed and not np5
    p30 = category in CANDIDATES and e30
    failure = "NP5" if np5 else "SUPPORT_LT_30: " + ", ".join(failed)
    e30_reason = ("MEETS_ALL_SIX" if p30 else "EXPANSION_REVIEW_ONLY") if e30 else failure
    if p30:
        p30_reason = "G52R_CANDIDATE_AND_MEETS_ALL_SIX"
    elif category in CANDIDATES or np5:
        p30_reason = failure
    else:
        p30_reason = f"G52R_{category}" + (f"; {failure}" if failed else "")
    return {
        "subject_id": sid,
        "preliminary_category": category,
        "np5": int(np5),
        **metrics,
        "students_correct": int(support["students_correct"]),
        "students_both": int(support["students_both"]),
        "students_supervised": int(support["students_supervised"]),
        "primary_observations": metrics["correct_events"] + metrics["error_events"],
        "p30": int(p30),
        "e30": int(e30),
        "p30_reason": p30_reason,
        "e30_reason": e30_reason,
        "g52r_students_ge5_exposures_on_ge3_days": int(old["students_ge5_exposures_and_ge3_days"]),
        "g52r_staple_exercises": int(old["staple_items"]),
        "g52r_rationale": old["rationale"],
    }


def sensitivity_rows(rows: Sequence[dict[str, Cell]], denominator: int) -> list[dict[str, Cell]]:
    summary: list[dict[str, Cell]] = []
    for k in THRESHOLDS:
        passing = [row for row in rows if not row["np5"] and not below_threshold(row, k)]
        for family in ("P", "E"):
            kept = [
                row for row in passing if family == "E" or row["preliminary_category"] in CANDIDATES
            ]
            correct = sum(int(row["correct_events"]) for row in kept)
            error = sum(int(row["error_events"]) for row in kept)
            summary.append(
                {
                    "scenario_family": family,
                    "k": k,
                    "subjects": len(kept),
                    "preliminary_shared": sum(
                        row["preliminary_category"] == "CANDIDATE_SHARED" for row in kept
                    ),
                    "preliminary_slam_only": sum(
                        row["preliminary_category"] == "CANDIDATE_SLAM_ONLY" for row in kept
                    ),
                    "expansion_only": sum(
                        row["preliminary_category"] not in CANDIDATES for row in kept
                    ),
                    "correct_events": correct,
                    "error_events": error,
                    "primary_observations": correct + error,
                    "primary_observations_denominator": denominator,
                    "retained_percent": round(100 * (correct + error) / denominator, 6),
                    "subject_ids": "|".join(str(row["subject_id"]) for row in kept),
                }
            )
    return summary


def write_csv(path: Path, rows: Sequence[dict[str, Cell]]) -> None:
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def main() -> None:
    baseline_path = REPORTS / "c064_g7_canonical_baseline.json"
    verify_sha256(baseline_path, BASELINE_SHA256)
    baseline = read_json(baseline_path)["subjects"]
    closure = read_json(MANIFESTS / "c064_g68_closure_manifest.json")
    for name in ("c064_g68_subject_support.json", "c064_g68_population.json"):
        verify_sha256(REPORTS / name, closure["audit_artifacts_sha256"][f"data/reports/{name}"])
    protocol_path = MANIFESTS / "c064_g66_tranche1_execution_protocol.json"
    verify_sha256(protocol_path, closure["protected_input_fingerprints"]["tranche1_protocol"])
    policy = read_json(protocol_path)["protocol"]["policy"]
    np5 = set(policy["not_preserved_subjects_excluded_from_primary_outcomes"])
    support = read_json(REPORTS / "c064_g68_subject_support.json")
    historical = historical_support()
    if (
        len(baseline) != 38
        or baseline.keys() != historical.keys()
        or baseline.keys() != support.keys()
    ):
        raise ValueError("Subject census mismatch")
    if len(np5) != 5 or not np5.issubset(baseline):
        raise ValueError("Frozen NP5 census mismatch")
    rows = [
        support_row(sid, baseline[sid], support[sid], historical[sid], sid in np5)
        for sid in sorted(baseline)
    ]
    denominator = sum(int(row["primary_observations"]) for row in rows)
    expected = read_json(REPORTS / "c064_g68_population.json")["counts"]
    if denominator != expected["primary"]:
        raise ValueError("Primary observation census mismatch")
    write_csv(REPORTS / "c064_g7_support_matrix.csv", rows)
    write_csv(REPORTS / "c064_g7_support_sensitivity.csv", sensitivity_rows(rows, denominator))


if __name__ == "__main__":
    main()
