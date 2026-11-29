"""V0 contract: names, pinned inputs, frozen train-derived parameters and statuses (no I/O).

V0 prepares the reserved PROJECT_VALIDATION population (Policy B, 519 students) for the later
training and scientific evaluation of P. It reuses the frozen G6.6/G6.7 attribution policy, the
G7 P30 mask, the C1 contract and the C2 causal state engine; nothing here is fitted on validation
records. Three logically and physically separate layers share one snapshot identity:

* observation store  - validation event ledger and student x subject histories (restricted);
* input store        - immutable pre-response input snapshots (factual + numeric), the only
                       layer a future prediction adapter may read;
* evaluation store   - H=1 anchor targets, future outcome references and horizon status,
                       readable only by the evaluation harness.
"""

from __future__ import annotations

import hashlib
from enum import StrEnum
from fractions import Fraction
from typing import Final

from buildarticle.data.c1.contract import CONTRACT_VERSION as C1_CONTRACT_VERSION
from buildarticle.data.c1.contract import P_FEATURES

V0_VERSION: Final = "v0-validation-snapshots-v1"
SNAPSHOT_CONTRACT_VERSION: Final = "v0-snapshot-contract-v1"
EVALUATION_INDEX_VERSION: Final = "v0-evaluation-index-v1"
FEATURE_CONTRACT_VERSION: Final = C1_CONTRACT_VERSION
MODEL_FEATURES: Final[tuple[str, ...]] = P_FEATURES

PROJECT_VALIDATION: Final = "PROJECT_VALIDATION"
SPLIT_NAME: Final = "validation"
TRACK: Final = "en_es"
ACCESS_REGIME: Final = "RESTRICTED_LOCAL_EXPERIMENTAL"
TRAINING_AUTHORIZATION: Final = "NOT_AUTHORIZED_SEPARATE_GATE"

# --------------------------------------------------------------------------- locations
OUTPUT_ROOT: Final = "data/processed/m2_validation/restricted"
OBSERVATIONS_DB: Final = "observations.sqlite3"
INPUTS_DB: Final = "inputs.sqlite3"
EVALUATION_DB: Final = "evaluation.sqlite3"
AUTHORIZATION: Final = "data/manifests/v0_validation_authorization_v1.json"
V0_MANIFEST: Final = "data/manifests/v0_validation_manifest_v1.json"
G1_VALIDATION_EVENTS: Final = (
    "data/processed/m1_1_c064_g1/slam/events/slam_events_validation.csv.gz"
)
G1_TEST_EVENTS: Final = "data/processed/m1_1_c064_g1/slam/events/slam_events_test.csv.gz"
C2_STORE: Final = "data/processed/m1_1_c2/restricted/v1/c2_features.sqlite3"
G67_STORE: Final = "data/processed/m1_1_c064_g6/restricted/g67/v1/observations.sqlite3"
A1_STORE: Final = "data/processed/m1_1_c064_scale/production/production_store.sqlite"
PROVIDER_FILES: Final[dict[str, tuple[str, str | None]]] = {
    "train": ("datasets/en_es.slam.20190204.train", None),
    "dev": ("datasets/en_es.slam.20190204.dev", "datasets/en_es.slam.20190204.dev.key"),
    "test": ("datasets/en_es.slam.20190204.test", "datasets/en_es.slam.20190204.test.key"),
}

# Inputs pinned by physical SHA-256 (repository-relative POSIX paths). The provider files are
# the G1 audited checksums; the validation event index is the G1 manifest checksum.
PINNED_INPUTS: Final[dict[str, str]] = {
    "data/manifests/split-v1.csv": (
        "6f86705cbd1c97854d1f5a402d9a0bbb83640f0186d4f41343f4bc87757491db"
    ),
    "data/manifests/c064_g52r_partition_protocol_v1.json": (
        "5ef81adb89638a534374d568fe6b7796fad3a3566464dd2fa4c4357ae95ca056"
    ),
    "data/manifests/c064_g7_mask_train_primary_v1.json": (
        "6f1bbec588312bddf9f874a127439c90911db2b1d36eb3c2abab909f5e0c66cb"
    ),
    "data/manifests/c064_g7_mask_evaluation_candidate_v1.json": (
        "de4ca0e1426407c1097dc880294eed70279a502719c7faf8ce010b60899ec92a"
    ),
    "data/manifests/c064_g7_eligibility_policy_v1.json": (
        "f15ebe779dc01fa360ca6a8511a46d5cb3201a7e61e62d596d6d724508d7432e"
    ),
    "data/manifests/c064_g66_closure_manifest.json": (
        "7a838e08e231748507e55f05c86f544d8945235ad8fff1731a28cc36875597db"
    ),
    "data/manifests/c1_contract_v1.json": (
        "b3e39852b0c634ade97d558dfb4259d3f0458a0eea1f4a3b5fed03ceeb217647"
    ),
    "data/manifests/c2_dataset_manifest_v1.json": (
        "e1efb86deb7081b7ac0fb9b123f30081978ead3329ec888bf9e4a11562bf59bb"
    ),
    "data/manifests/c2_residual_decisions_v1.json": (
        "893c81b2b0192070708879b17484fdc7d28128c4c299f0d9424b4d99f8082637"
    ),
    G1_VALIDATION_EVENTS: "a73f97da0b246b9bf614d1072f4b468c7c58265f0154168b845792c79f5132dd",
    G67_STORE: "ed4b562ebd75868ba2079da9239b8885cd78ae1b759afeb3a08e59f9770a45df",
    A1_STORE: "c9af18ea61b90636ade58c65c527ffdf222f2586ba052b2b9848a405cf044303",
    "datasets/en_es.slam.20190204.train": (
        "5580c5a15e878e58dd80f855087ddb35a1b8e0a38184b752a6643394643c8bee"
    ),
    "datasets/en_es.slam.20190204.dev": (
        "43a8e76ed42f75e1abd693a324c84f4161887e2846ccb497ecb0ba97f07ef1f4"
    ),
    "datasets/en_es.slam.20190204.dev.key": (
        "b8873e1eafe619b5b7d19a955df5bfd3977ff5e5799f68024ff7ab8f98d48b37"
    ),
    "datasets/en_es.slam.20190204.test": (
        "803c465cad0a85fda9b7a70a642cf6469a8c39d0d44fa26a8a824078d169931e"
    ),
    "datasets/en_es.slam.20190204.test.key": (
        "cc7c2555c7bf678a8d4bdd07f551b2ca40bd4685224177170bba92d5a6b6c4f6"
    ),
}
SPLIT_SHA256: Final = PINNED_INPUTS["data/manifests/split-v1.csv"]
G67_LOGICAL_SHA256: Final = "114c2f98b2b43ae6a82b24028e740ccfb4c780fabbfa73e9cbdf6c781bea8cdc"
P30_POLICY_FINGERPRINT: Final = "ab383e9385aae27a19e27840598b3b355329324d3ed6cd2624185c94c53c6457"
C1_CONTRACT_FINGERPRINT: Final = "60473810d307bc07b8a4f70e70c7c378cf3ffb64e3a35aec77d4f3ac2f20c462"
C2_LOGICAL: Final[dict[str, str]] = {
    "logical_sha256": "7c0aedef67999a7b46184060111139d61dc5447e285b213b18ea1e410add7d97",
    "factual_logical_sha256": "0da3d70a08477eeab64ff4469b74d5b84034d16a2ef1f486690727e37bda1316",
    "model_logical_sha256": "c916bd399f98e7c003178e434c8f954aa3b4ad6bc8d2994f9c1a2956a82d3397",
}
C2_COMMIT: Final = "ed5a718"

# Frozen validation population (Policy B, split-v1, en_es; G1 manifest aggregates).
EXPECTED: Final[dict[str, int]] = {
    "students": 519,
    "events": 147_804,
    "provider_train": 115_925,
    "provider_dev": 15_880,
    "provider_test": 15_999,
    "train_students": 1815,
    "test_students": 259,
    "p30_subjects": 22,
}

# --------------------------------------------------------------------------- frozen parameters
# All values are recovered from the C2 manifest and the frozen C2 store (PROJECT_TRAIN only);
# the exact rational forms are kept so validation never re-estimates any of them.
PI_TRAIN_ERRORS: Final = 110_244
PI_TRAIN_OUTCOMES: Final = 1_291_189
PI_TRAIN: Final = float(Fraction(PI_TRAIN_ERRORS, PI_TRAIN_OUTCOMES))
T_FILL: Final = 13.706002400960383
"""TRAIN_MEDIAN_OF_AVAILABLE t_raw (n = 1,234,008 PROJECT_TRAIN rows)."""
V_FILL: Final = 0.14190901230831393
"""TRAIN_MEAN_OF_AVAILABLE v_raw (n = 1,161,100 PROJECT_TRAIN rows)."""
DURATION_SUM_SECONDS: Final = 14_340_321
DURATION_VALID_DENOMINATOR: Final = 522_827
NEGATIVE_DURATION_FILL: Final = float(Fraction(DURATION_SUM_SECONDS, DURATION_VALID_DENOMINATOR))
"""C1.1 approved PROJECT_TRAIN mean duration applied to negative validation source durations."""
DEFAULT_M: Final = 5.0
DEFAULT_H: Final = 7.0
AUTHORIZED_M: Final[tuple[float, ...]] = (2.0, 5.0, 10.0)
AUTHORIZED_H: Final[tuple[float, ...]] = (1.0, 7.0, 30.0)

# --------------------------------------------------------------------------- horizons
FIXED_HORIZONS: Final[tuple[int, ...]] = (1, 3, 5, 10)
ADAPTIVE_RANGE: Final[tuple[int, int]] = (5, 10)
INDEXED_HORIZONS: Final[tuple[int, ...]] = tuple(range(1, 11))
MAX_HORIZON: Final = 10
HORIZON_RULE: Final = "SESSION_INDEX_PARTIAL_ORDER_V1"
"""Primary green-window rule (decision D2): exact days, then verified session exercise index."""
HORIZON_RULE_SENSITIVITY: Final = "ANCHOR_INCLUSIVE_SUBSEQUENT_BATCHES_V1"
"""Conservative control: no order inside an exact-time batch."""
HORIZON_RULES: Final[tuple[str, ...]] = (HORIZON_RULE, HORIZON_RULE_SENSITIVITY)
HORIZON_RULE_STATUS: Final = "APPROVED_D2_FROZEN_AFTER_INDEPENDENT_QA"


class AttributionOrigin(StrEnum):
    """Where the subject-level outcome of a validation observation comes from."""

    CACHE_G66_SEMANTIC = "CACHE_G66_SEMANTIC"
    """Exact G6.6 pattern hit: frozen Haiku/ABSTAIN attribution of an identical payload."""
    DETERMINISTIC_CORRECT = "DETERMINISTIC_CORRECT"
    """Fully correct event: approved optimistic deterministic y = 0 (computed, no call)."""
    PENDING_SEMANTIC_ATTRIBUTION = "PENDING_SEMANTIC_ATTRIBUTION"
    """Erroneous event whose exact pattern has no frozen attribution (external call needed)."""
    V0_SEMANTIC_ATTRIBUTION = "V0_SEMANTIC_ATTRIBUTION"
    """Validation-only pattern attributed under decision D1 with the frozen G6.6 protocol."""
    ATTRIBUTION_QUARANTINED = "ATTRIBUTION_QUARANTINED"
    """Frozen protocol exhausted its retries without a valid output: outcome unavailable."""


class EventRoute(StrEnum):
    FULLY_CORRECT_DETERMINISTIC = "FULLY_CORRECT_DETERMINISTIC"
    ERROR_SEMANTIC = "ERROR_SEMANTIC"
    NO_CANDIDATES = "NO_CANDIDATES"
    INHERITED_STRUCTURAL_QUARANTINE = "INHERITED_STRUCTURAL_QUARANTINE"
    PENDING_SOURCE_ANNOTATION = "PENDING_SOURCE_ANNOTATION"
    """Prompt without a validated A1 source-only annotation (A1 cache miss)."""
    A1_SOURCE_QUARANTINED = "A1_SOURCE_QUARANTINED"
    """Validation-only prompt whose A1 annotation was quarantined by the frozen protocol."""


class TargetStatus(StrEnum):
    """H = 1 eligibility of an input snapshot (evaluation store only)."""

    ELIGIBLE = "H1_ELIGIBLE"
    NO_PRIMARY_OUTCOME = "NO_PRIMARY_OUTCOME"
    ATTRIBUTION_PENDING = "ATTRIBUTION_PENDING"


class HorizonStatus(StrEnum):
    COMPLETE = "COMPLETE"
    INCOMPLETE_HORIZON = "INCOMPLETE_HORIZON"
    """Fewer than H admissible outcomes exist after (and including) the anchor."""
    ORDER_AMBIGUOUS = "ORDER_AMBIGUOUS"
    """The H boundary cuts an exact-time batch holding several outcomes of the subject."""
    ATTRIBUTION_PENDING = "ATTRIBUTION_PENDING"
    """An outcome needed to decide membership is still pending attribution."""
    NOT_ELIGIBLE_ANCHOR = "NOT_ELIGIBLE_ANCHOR"


class MemberRole(StrEnum):
    ANCHOR = "ANCHOR"
    ANCHOR_BATCH_TIE = "ANCHOR_BATCH_TIE"
    """Same-subject outcome in the anchor's batch WITHOUT established precedence: excluded."""
    ANCHOR_BATCH_PREDECESSOR = "ANCHOR_BATCH_PREDECESSOR"
    """Same-batch outcome verified to PRECEDE the anchor (same session, lower index): excluded."""
    ANCHOR_BATCH_SUCCESSOR = "ANCHOR_BATCH_SUCCESSOR"
    """Same-batch outcome verified to FOLLOW the anchor (same session, higher index)."""
    SUBSEQUENT = "SUBSEQUENT"
    SUBSEQUENT_PENDING = "SUBSEQUENT_PENDING"
    """Subsequent exposure whose outcome is pending attribution (membership undecided)."""


def snapshot_id(student_id: str, event_id: str, subject_id: str) -> str:
    """Stable identifier of the input snapshot of one (student, event, subject) observation."""
    text = "|".join((SNAPSHOT_CONTRACT_VERSION, student_id, event_id, subject_id))
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:32]


def adaptive_horizon(p: float) -> int:
    """``H(P) = 5 + round(5 (2P - 1)^2)`` (documented protocol; used only after inference)."""
    if not 0.0 <= p <= 1.0:
        raise ValueError("probability outside [0, 1]")
    value = 5 + round(5 * (2 * p - 1) ** 2)
    return min(max(value, ADAPTIVE_RANGE[0]), ADAPTIVE_RANGE[1])
