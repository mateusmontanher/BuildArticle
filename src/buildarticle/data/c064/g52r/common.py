"""Paths, write ownership and frozen reference values for G5.2-R.

Write ownership (enforced by convention and by the orchestrator's shared manifest):

* ``phase0/``  Agent A (baseline and lineage audit)
* ``phase1/``  Agent B (partition contract investigation and policy comparison)
* ``phase2/``  Agent C (partition implementation; candidate manifests only before Researcher Gate 1)
* ``phase3/``  Agent D (statistical recomputation; only after an approved, materialised partition)
* ``phase5/``  Agent E (preliminary eligibility)
* ``qa/``      Agent F (independent verification)
* ``orchestration_manifest.json`` is written only by the orchestrator.

Restricted outputs (student identifiers, prompt keys) stay under ``restricted/`` of each phase directory, which is
git-ignored with the whole ``data/processed`` tree. Only ``sanitized/`` content may enter a bundle. Nothing in G5.2-R
opens an outcome, a token label, an answer, a reference translation or population B.
"""

from buildarticle.data.c064.g51r1 import common as g51r1

ROOT = g51r1.ROOT
STORE = g51r1.STORE
G1_OUT = ROOT / "data/processed/m1_1_c064_g1"
G5_OUT = ROOT / "data/processed/m1_1_c064_g5"
OUT = ROOT / "data/processed/m1_1_c064_g52r"
PHASE_DIRS = {
    "phase0": OUT / "phase0",
    "phase1": OUT / "phase1",
    "phase2": OUT / "phase2",
    "phase3": OUT / "phase3",
    "phase5": OUT / "phase5",
    "qa": OUT / "qa",
}
ORCHESTRATION_MANIFEST = OUT / "orchestration_manifest.json"
G1_MANIFEST = ROOT / "data/manifests/c064_g1_selection_manifest.json"
G51R1_MANIFEST = g51r1.MANIFEST
SPLIT_V1_JSON = ROOT / "data/manifests/split-v1.json"
SPLIT_V1_CSV = ROOT / "data/manifests/split-v1.csv"
BUNDLE = ROOT / "data/reports/m1_1_c064_G52R_PARTITION_AND_ELIGIBILITY_BUNDLE.zip"

TAXONOMY_VERSION = g51r1.TAXONOMY_VERSION
TAXONOMY_SHA256 = g51r1.TAXONOMY_SHA256
CORPUS = g51r1.CORPUS
LANG = g51r1.LANG

# Reported (not yet verified) baseline expectations from the G5.2-R specification.
EXPECTED_BASELINE = {
    "slam_prompts": 5098,
    "staple_prompts": 5000,
    "total_prompts": 10098,
    "slam_canonical_items": 9581,
    "slam_training_events": 535638,
    "slam_training_students": 1815,
    "record_revisions": 145,
    "cumulative_remediated_omissions": 144,
    "stale_register_rows": 55,
    "stale_register_stale": 41,
    "staple_person_number_agreement_prompts": 2350,
    "slam_formal_informal_address": {"prompts": 597, "items": 1091, "events": 37267, "students": 1814},
    "provider_partition_of_training_events": {"train": 420950, "dev": 58134, "test": 56554},
}

canonical = g51r1.canonical
sha256_text = g51r1.sha256_text
sha256_file = g51r1.sha256_file
h = g51r1.h
utc_now = g51r1.utc_now
write_text = g51r1.write_text
write_json = g51r1.write_json
read_json = g51r1.read_json
write_csv = g51r1.write_csv
write_jsonl = g51r1.write_jsonl
read_jsonl = g51r1.read_jsonl
freeze_json = g51r1.freeze_json
