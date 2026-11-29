"""C2 implementation contract: names, enumerations and pinned inputs (no computation, no I/O).

The mathematical rules come from the frozen C1 contract (:mod:`buildarticle.data.c1.contract`,
``c1-p-contract-v1``); this module only fixes the C2 vocabulary that the engine, the
materializer and the independent QA share. Residual C2 decisions (first supervised
observation, prior variant, numeric projection of unavailable T/V, exposure predicate) are
recorded in :data:`RESIDUAL_DECISIONS` with their approval status.
"""

from __future__ import annotations

from enum import StrEnum
from typing import Final

from buildarticle.data.c1.contract import CONTRACT_VERSION as C1_CONTRACT_VERSION
from buildarticle.data.c1.contract import P_FEATURES

C2_VERSION: Final = "c2-features-v1"
FEATURE_CONTRACT_VERSION: Final = C1_CONTRACT_VERSION
C1_CONTRACT_FINGERPRINT: Final = "60473810d307bc07b8a4f70e70c7c378cf3ffb64e3a35aec77d4f3ac2f20c462"

MODEL_FEATURES: Final[tuple[str, ...]] = P_FEATURES
"""Columns of the model-ready matrix X, in the frozen C1 order (the ABI of P)."""

TARGET: Final = "y"
"""Supervised target: 1 = error, 0 = correct. Never a feature."""


class VStatus(StrEnum):
    AVAILABLE = "AVAILABLE"
    COLD_START_N_LT_2 = "COLD_START_N_LT_2"
    """n < 2 historical outcomes: V = 0 by the C1 convention (support exposed)."""
    UNAVAILABLE_NO_TRANSITION = "V_UNAVAILABLE_NO_IDENTIFIABLE_TRANSITION"
    """n >= 2 but no identifiable transition (all boundaries touch a tied group)."""


class TStatus(StrEnum):
    AVAILABLE = "AVAILABLE"
    UNAVAILABLE_NO_PRIOR_DURATION = "T_UNAVAILABLE_NO_PRIOR_DURATION"


class EStatus(StrEnum):
    PRIOR_EXPOSURE = "PRIOR_EXPOSURE"
    FIRST_EXPOSURE = "FIRST_EXPOSURE"
    """No confirmed prior exposure: E* = 0 by convention (distinct from dt = 0)."""


class AlphaStatus(StrEnum):
    HISTORY = "HISTORY"
    COLD_START_PRIOR = "COLD_START_PRIOR"
    """No prior primary outcome: alpha equals the prior."""


class DurationStatus(StrEnum):
    VALID = "VALID"
    IMPUTED_NEGATIVE = "IMPUTED_NEGATIVE_C1_1"
    MISSING_ORIGINAL = "MISSING_ORIGINAL"


class TemporalStatus(StrEnum):
    PLACED = "PLACED"
    UNPLACED = "TEMPORALLY_UNPLACED"


# Inputs pinned by physical SHA-256 (repository-relative POSIX paths).
G67_DB: Final = "data/processed/m1_1_c064_g6/restricted/g67/v1/observations.sqlite3"
PINNED_INPUTS: Final[dict[str, str]] = {
    "data/manifests/split-v1.csv": (
        "6f86705cbd1c97854d1f5a402d9a0bbb83640f0186d4f41343f4bc87757491db"
    ),
    "data/manifests/c064_g7_mask_train_primary_v1.json": (
        "6f1bbec588312bddf9f874a127439c90911db2b1d36eb3c2abab909f5e0c66cb"
    ),
    "data/manifests/c064_g7_eligibility_policy_v1.json": (
        "f15ebe779dc01fa360ca6a8511a46d5cb3201a7e61e62d596d6d724508d7432e"
    ),
    "data/manifests/c064_g68_closure_manifest.json": (
        "1eadd66a73cb6821d9dda0a5fd1a9f590f8df43a4a8b6be82479c9dbd4a12b45"
    ),
    "data/manifests/c1_contract_v1.json": (
        "b3e39852b0c634ade97d558dfb4259d3f0458a0eea1f4a3b5fed03ceeb217647"
    ),
    G67_DB: "ed4b562ebd75868ba2079da9239b8885cd78ae1b759afeb3a08e59f9770a45df",
    "data/processed/m1_1_c1_1/restricted/manifest.json": (
        "1458e3d240418cec115c08dd18103b2fdedf872893755d8ebe7700f9ecb38ae1"
    ),
    "data/processed/m1_1_c1_1/restricted/negative_duration_overlay.csv": (
        "7e630705548089422cf14cb472b366b89854b7eae534c66407007523ab7af7a6"
    ),
}
G67_LOGICAL_SHA256: Final = "114c2f98b2b43ae6a82b24028e740ccfb4c780fabbfa73e9cbdf6c781bea8cdc"
P30_POLICY_FINGERPRINT: Final = "ab383e9385aae27a19e27840598b3b355329324d3ed6cd2624185c94c53c6457"
SPLIT_SHA256: Final = PINNED_INPUTS["data/manifests/split-v1.csv"]

# C1.1 duration overlay: approved train mean for negative source durations.
DURATION_SUM_SECONDS: Final = 14_340_321
DURATION_VALID_DENOMINATOR: Final = 522_827

# Frozen baselines that the materialization must reproduce (G6.8 / G7 / C1).
BASELINE: Final[dict[str, int]] = {
    "students": 1815,
    "attempts": 535_638,
    "p30_subjects": 22,
    "observations": 1_635_321,
    "primary_observations": 1_302_828,
    "p30_primary": 1_291_189,
    "p30_primary_correct": 1_180_945,
    "p30_primary_error": 110_244,
    "primary_outside_p30": 11_639,
    "observations_without_primary": 332_493,
    "events_without_candidates": 33_646,
    "events_quarantined": 12_904,
    "p30_exposures": 1_354_121,
    "durations_valid": 522_827,
    "durations_negative": 15,
    "durations_missing": 12_796,
    "student_day_batches": 203_570,
}

OUTPUT_DIR: Final = "data/processed/m1_1_c2/restricted/v1"
OUTPUT_DB: Final = OUTPUT_DIR + "/c2_features.sqlite3"
ACCESS_REGIME: Final = "RESTRICTED_LOCAL_EXPERIMENTAL"
TRAINING_AUTHORIZATION: Final = "NOT_AUTHORIZED_SEPARATE_GATE"
