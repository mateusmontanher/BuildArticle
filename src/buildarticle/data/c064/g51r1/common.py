"""Paths, frozen reference values and the pre-registered G5.1-R.1 protocol.

G5.1-R.1 reuses G5.1-R's inputs, review contract and versioned-revision mechanism. Restricted outputs (prompt keys,
prompt text, reviewer evidence) go to ``data/processed/m1_1_c064_g51r1`` (git-ignored); only ``sanitized/`` is
bundled or committed in summary form. Store copies live under the scale tree (``ProductionStore`` refuses others).
"""

from typing import Any

from buildarticle.data.c064.g51r import common as g51r

ROOT = g51r.ROOT
STORE = g51r.STORE
OUT = ROOT / "data/processed/m1_1_c064_g51r1"
RESTRICTED = OUT / "restricted"
SANITIZED = OUT / "sanitized"
REVIEW_RUNS = OUT / "review_runs"
SNAPSHOT = OUT / "baseline" / "production_store_pre_g51r1.sqlite"
DRYRUN = g51r.DRYRUN.parent.parent / "g51r1" / "dryrun"
MANIFEST = ROOT / "data/manifests/c064_g51r1_residual_validation_manifest.json"

G51R_SNAPSHOT = g51r.SNAPSHOT
G51R_RESTRICTED = g51r.RESTRICTED
G51R_SANITIZED = g51r.SANITIZED
# Frozen G5.1-R reference values (from its committed sanitized artefacts, commit ad09f3c).
G51R_CORRECTION_MANIFEST_FP = "72f322ba35eedd19e6646513773b067a30176b4a97e39b2068c6fe81747177e4"
G51R_DIFF_FP = "d14f2522f487bdff5e6ae318683cc4fc752526104efbde9c21144804261727ea"
G51R_POST_STATE: dict[str, dict[str, Any]] = {
    "A1": {"prompts": 5098, "record_fingerprint": "4c0e2df221f866f7c0a08a8e8c9e6777149ff40ef86e20b08c863aef4e4672aa",
           "subject_set_fingerprint": "da8a07c0ecd9b39ccad4b80221ad562422f657c08318111cafa82b4e8142dabe"},
    "A2": {"prompts": 5000, "record_fingerprint": "e3f50461359186d2e99ceccecc46b0d6a34437a47882464628b044703c87cf14",
           "subject_set_fingerprint": "7b9620b5e8301cc1bd01ff9e62c011e063c675cfb3185bbc876e09ec4089da73"},
}  # fmt: skip
G51R_RECORD_REVISIONS = 137
# Scope-extension key hashes recorded by G5.1-R discovery (computed on the pre-G5.1-R annotation state).
G51R_SCOPE_KEY_HASH = {
    "D1": "cc94260b73fa1b8c31f6ef0f04f65e08c48bdb73c2b5cdb2eee2ba5a6eb80a03",
    "D2": "fa9ce12037a29b3564fabb68c90dd629205ca7f8b6ac2b50e408aa6be0f897e2",
}
G51R_REPORTED_RESIDUAL = {"D1": 3, "D2": 17}
# Whole-file SQLite hashes reported by G5.1-R (full values, from promotion_report.json / post_remediation_audit.json).
STORE_SHA_PRE_G51R = "4b996cbb0023aa309f8983a01620523d58fa4a924bddf7b390cf927392ec132d"
STORE_SHA_PROMOTION_TIME = "b65a32a108c133cbf6b9d497275f15c43b6d6af2c2e9bad72e8e0c76c5639f4c"
STORE_SHA_POST_AUDIT = "69b1de2b7c5b95c6b7ccc97a18165e5bfc1062915f289e2d891d6cff9dfb38c6"

TAXONOMY_VERSION = g51r.TAXONOMY_VERSION
TAXONOMY_SHA256 = g51r.TAXONOMY_SHA256
CORPUS = g51r.CORPUS
LANG = g51r.LANG
PNA = g51r.PNA
FIA = g51r.FIA
DEFECTS = g51r.DEFECTS

PROTOCOL_VERSION = "c064-g51r1-residual-protocol-v1"
SEED = 20261125
GROUP_B_PER_CORPUS = 15
MAX_UNIQUE_CASES = 70
MAX_RETRIES_PER_CASE = 1
BATCHES_PER_LANGUAGE = 2
REVISION_REASON_PREFIX = "G5.1-R.1"

canonical = g51r.canonical
sha256_text = g51r.sha256_text
sha256_file = g51r.sha256_file
h = g51r.h
utc_now = g51r.utc_now
write_text = g51r.write_text
write_json = g51r.write_json
read_json = g51r.read_json
write_csv = g51r.write_csv
write_jsonl = g51r.write_jsonl
read_jsonl = g51r.read_jsonl
fp = g51r.fp
opaque = g51r.opaque


def freeze_json(path: Any, doc: dict[str, Any], key: str) -> str:
    """Write once; identical content is a no-op, a different fingerprint is refused."""
    if path.exists():
        if read_json(path)[key] != doc[key]:
            raise FileExistsError(f"{path.name} is frozen with a different {key}; refusing replacement")
        return "already_frozen"
    write_json(path, doc)
    return "frozen"
