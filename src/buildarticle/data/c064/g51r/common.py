"""Paths, frozen reference values and the pre-registered remediation protocol for G5.1-R.

Restricted (row level: prompt keys, marker tokens, reviewer evidence) outputs go to ``data/processed/m1_1_c064_g51r``
(git-ignored). Only ``sanitized/`` is bundled. G5.1-R reads the same permitted inputs as G5 (training-student event
projection, STAPLE bank item map, effective annotations, prompt text for candidates only) and never opens an outcome,
answer, reference translation, reserved history or phase-B unit.
"""

from typing import Any

from buildarticle.data.c064.g5 import common as g5c

ROOT = g5c.ROOT
STORE = g5c.STORE
OUT = ROOT / "data/processed/m1_1_c064_g51r"
RESTRICTED = OUT / "restricted"
SANITIZED = OUT / "sanitized"
REVIEW_RUNS = OUT / "review_runs"
# Store copies must live under the scale tree: ProductionStore refuses any other processed-data location (G4 kept its
# pre-G4 snapshot there too).
DRYRUN = g5c.SCALE_OUT / "g51r" / "dryrun"
SNAPSHOT = OUT / "baseline" / "production_store_pre_g51r.sqlite"
REPORTS = g5c.REPORTS
BUNDLE = REPORTS / "m1_1_c064_G51R_SEMANTIC_REMEDIATION_BUNDLE.zip"
MANIFEST = ROOT / "data/manifests/c064_g51r_semantic_remediation_manifest.json"
G5_RESTRICTED = g5c.RESTRICTED
G5_SANITIZED = g5c.SANITIZED

# ------------------------------------------------------------------------------------- frozen reference values
TAXONOMY_VERSION = g5c.TAXONOMY_VERSION
TAXONOMY_SHA256 = g5c.TAXONOMY_SHA256
G5_BUNDLE = REPORTS / "m1_1_c064_G5_SUBJECT_ELIGIBILITY_REVIEW_BUNDLE.zip"
G5_BUNDLE_SHA256 = "caa25ee0b234ac8d5b421dad230f528f6a58cbf22d10a9763ebd079dec2ed94f"
G5_CODE_COMMIT = "54c0f7f"
G5_MANIFEST_COMMIT = "6bf0336"
G5_STORE_SHA256 = "4b996cbb0023aa309f8983a01620523d58fa4a924bddf7b390cf927392ec132d"
EXPECTED = g5c.EXPECTED
LANG = g5c.LANG
CORPUS = g5c.CORPUS

PROTOCOL_VERSION = "c064-g51r-remediation-protocol-v1"
SEED = "20261125-g51r"

PNA = "verb_forms.person_number_agreement"
FIA = "pronouns.formal_informal_address"
DEFECTS: dict[str, dict[str, Any]] = {
    "D1": {
        "phase": "A2",
        "corpus": "STAPLE",
        "language": "en",
        "subject": PNA,
        "direction": "omission",
        "g5_pattern": "STAPLE_person_number_agreement_auxiliary_omission",
        "g5_reported_candidates": 108,
        "g5_confirmed_cases": 7,
    },
    "D2": {
        "phase": "A1",
        "corpus": "SLAM",
        "language": "es",
        "subject": FIA,
        "direction": "omission",
        "g5_pattern": "SLAM_formal_informal_address_tu_form_omission",
        "g5_reported_candidates": 26,
        "g5_confirmed_cases": 4,
    },
}

# Decision states (G5.1-R convention; G5's ADJUDICATION_CATEGORIES are mapped onto them in ``adjudicate``).
DECISIONS = (
    "CONFIRMED_OMISSION",
    "CONFIRMED_INCORRECT_INCLUSION",
    "ALREADY_CORRECT",
    "INSUFFICIENT_EVIDENCE",
    "AMBIGUOUS",
)
CORRECTABLE = {"CONFIRMED_OMISSION": "add", "CONFIRMED_INCORRECT_INCLUSION": "remove"}

REVIEW_BUDGET: dict[str, Any] = {
    "controls_per_defect": {"positive": 5, "negative": 5},
    "max_retries_per_primary": 1,
    "batch_size": 20,
    "paid_api_usd": 0.0,
}

canonical = g5c.canonical
sha256_text = g5c.sha256_text
sha256_file = g5c.sha256_file
sha256_lf_file = g5c.sha256_lf_file
h = g5c.h
utc_now = g5c.utc_now
write_text = g5c.write_text
write_json = g5c.write_json
read_json = g5c.read_json
write_csv = g5c.write_csv
write_jsonl = g5c.write_jsonl
read_jsonl = g5c.read_jsonl
ratio = g5c.ratio


def fp(obj: Any) -> str:
    return sha256_text(canonical(obj))


def opaque(prompt_key: str) -> str:
    """Stable opaque prompt identifier for sanitized outputs (not reversible without the restricted inventory)."""
    return "g51r-" + h("c064-g51r-opaque", prompt_key)[:16]
