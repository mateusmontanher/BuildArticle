"""Paths, frozen reference values, analysis configuration and small I/O helpers for G5.

Restricted (row-level, may contain corpus text or student identifiers) outputs go to ``data/processed/m1_1_c064_g5``
(git-ignored). Sanitized aggregates go to ``data/processed/m1_1_c064_g5/sanitized`` and are the only tree that is
bundled. Nothing here opens an outcome, answer, reference translation or reserved (validation/test) history.
"""

import csv
import datetime as dt
import hashlib
import json
from pathlib import Path
from typing import Any

from buildarticle.data.c064.g31 import common as c31

ROOT = c31.ROOT
G1_OUT = ROOT / "data/processed/m1_1_c064_g1"
SCALE_OUT = ROOT / "data/processed/m1_1_c064_scale"
STORE = SCALE_OUT / "production/production_store.sqlite"
OUT = ROOT / "data/processed/m1_1_c064_g5"
RESTRICTED = OUT / "restricted"
SANITIZED = OUT / "sanitized"
REVIEW_RUNS = OUT / "review_runs"
REPORTS = ROOT / "data/reports"
BUNDLE = REPORTS / "m1_1_c064_G5_SUBJECT_ELIGIBILITY_REVIEW_BUNDLE.zip"

SLAM_TRAIN_EVENTS = "slam/events/slam_events_train.csv.gz"
STAPLE_BANK = "staple/staple_en_pt_exercise_bank.jsonl.gz"

# ------------------------------------------------------------------------------------- frozen reference values
TAXONOMY_VERSION = "c064-shared-es-en-v2.1"
TAXONOMY_SHA256 = "0f33b8ecf8e385d322f4f469fcb976bbadc72d6e71467b211e93b5b61b195081"
PRODUCTION_PROTOCOL_FP = "253a64848842fd2e156dfc3a75673bdd5043838b903cf32a3b43af8b6443c4a7"
PRODUCTION_MANIFEST_SHA256 = "217a0c55c4b803b873f65c9337f80c5849590fb8c745cf00994506278fd32a40"
G4_BUNDLE_SHA256 = "eaf84c661aaa4b68b393a495911066751fa801f9c9ec940e0e864826689cb02c"
G4_BUNDLE = REPORTS / "m1_1_c064_G4_ANNOTATION_CLOSURE_BUNDLE.zip"
G4_MANIFEST_COMMIT = "0fce439"
G4_CODE_COMMIT = "ac73eb4"

EXPECTED = {
    "A1": {
        "validated_prompts": 5098,
        "canonical_exercises": 9581,
        "training_events": 535638,
        "training_students": 1815,
        "valid_none": 55,
        "quarantined": 0,
    },
    "A2": {"validated_prompts": 5000, "canonical_exercises": 5000, "valid_none": 13, "quarantined": 0},
    "taxonomy": {
        "subjects_total": 38,
        "conceptually_shared": 33,
        "provisional_shared_candidates": 32,
        "candidates_observed_in_both": 31,
        "language_specific": 5,
    },
}
LANG = {"A1": "es", "A2": "en"}
CORPUS = {"A1": "SLAM", "A2": "STAPLE"}

# ------------------------------------------------------------------------------------- analysis configuration
CONFIG: dict[str, Any] = {
    "schema": "c064-g5-analysis-config-v1",
    "seed": 20261125,
    "sampling": {
        "probabilistic_per_corpus": 100,
        "targeted_max_per_corpus": 60,
        "algorithm": "rank prompt keys by SHA-256('<seed>|<stratum>|<prompt_key>') ascending and take the first n "
        "(uniform without replacement; stable ordering independent of input order)",
        "risk_subjects": [
            "lexical_phraseology.formulaic_expressions",
            "tense_aspect.present_progressive",
            "pronouns.formal_informal_address",
            "noun_phrase.gender_number_agreement",
            "clause_structure.passive_voice",
        ],
    },
    "review_budget": {
        "probabilistic_primary": 200,
        "targeted_primary": 120,
        "known_case_primary": 18,
        "max_primary": 338,
        "max_technical_retries": 338,
        "absolute_ceiling": 676,
        "max_retries_per_primary": 1,
        "paid_api_usd": 0.0,
    },
    "review_batch_size": 20,
    "bootstrap_replicates": 2000,
    "exposure_thresholds": [1, 2, 3, 5, 10, 20],
    "active_day_thresholds": [2, 3, 5],
    "horizons": [1, 5, 10],
    "redundancy_flags": {"jaccard": [0.8, 0.9], "containment": [0.9, 0.95]},
    "sensitivity_grid": {
        "min_students": [25, 50, 100, 200],
        "min_exposures_per_student": [2, 5, 10],
        "min_active_days": [2, 3, 5],
        "min_staple_exercises": [10, 25, 50, 100],
    },
    "day_boundary": "floor(days) of the provider's 'days' field (fractional days since the learner's first event); "
    "the provider gives no calendar date or time zone",
    "policy_status": "PROPOSED_NOT_FROZEN",
}


def config_fingerprint() -> str:
    return sha256_text(canonical(CONFIG))


# ------------------------------------------------------------------------------------- helpers
def canonical(obj: Any) -> str:
    return json.dumps(obj, sort_keys=True, ensure_ascii=False, separators=(",", ":"))


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def sha256_file(path: Path) -> str:
    d = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            d.update(chunk)
    return d.hexdigest()


sha256_lf_file = c31.sha256_lf_file


def h(*parts: str) -> str:
    return hashlib.sha256("|".join(parts).encode("utf-8")).hexdigest()


def utc_now() -> str:
    return dt.datetime.now(dt.UTC).isoformat(timespec="seconds")


def write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8", newline="\n")


def write_json(path: Path, obj: Any) -> None:
    write_text(path, json.dumps(obj, indent=1, ensure_ascii=False, sort_keys=True) + "\n")


def read_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def cell(v: Any) -> Any:
    if v is None:
        return "NA"
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, float):
        if v != v:  # NaN never produced on purpose; render as NA
            return "NA"
        return f"{v:.6f}"
    if isinstance(v, list | dict):
        return json.dumps(v, ensure_ascii=False, sort_keys=True)
    return v


def write_csv(path: Path, rows: list[dict[str, Any]], columns: list[str] | None = None) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    cols: list[str] = list(columns or [])
    for r in rows:
        cols += [k for k in r if k not in cols]
    with path.open("w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=cols, lineterminator="\n")
        w.writeheader()
        for r in rows:
            w.writerow({k: cell(r.get(k)) for k in cols})


def write_jsonl(path: Path, rows: list[dict[str, Any]]) -> None:
    write_text(path, "".join(json.dumps(r, ensure_ascii=False, sort_keys=True) + "\n" for r in rows))


def read_jsonl(path: Path) -> list[dict[str, Any]]:
    return [json.loads(x) for x in path.read_text(encoding="utf-8").splitlines() if x.strip()]


def ratio(num: float, den: float) -> float | None:
    """num/den, or None (reported as NA) when the denominator is zero. Never replaces undefined with 0."""
    return None if den == 0 else num / den
