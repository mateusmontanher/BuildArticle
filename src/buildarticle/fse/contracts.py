"""Shared contracts for the FSE (Final Scientific Experiment).

Single writer: the integrator (orchestrator). Other FSE modules import these names and must not
redefine them. Every frozen value here is a coordinator decision recorded in
``docs/fse/DECISION_LOG.md``; changing one after any FSE output exists is a protocol violation.

Conventions:
- ``lesson_index`` k is 1-based (1..200). ``elapsed_day`` d_k is a positive integer, d_1 = 1.
- Daily calendar: d_k = k. Irregular calendar: d_k = d_{k-1} + g_k with integer g_k >= 1.
- ``timestamp_s`` is integer seconds from the trajectory origin: (d_k - 1) * 86400 + 09:00.
- Outcome legend: y = 0 means CORRECT, y = 1 means INCORRECT (error indicator).
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping, Sequence
from typing import Any, Final

CONTRACT_VERSION: Final = "fse-contracts-v1"

# Active prospective revision. Legacy constants below retain the 200-lesson sampler used to
# reproduce the already recorded deterministic agendas; they are not the current run scope.
ACTIVE_DESIGN_VERSION: Final = "fse-100day-v1"
ACTIVE_PROFILES: Final = ("A", "D")
ACTIVE_CELLS: Final = ("A1", "A2", "D1", "D2")
ACTIVE_REPLICAS: Final = (1, 2)
ACTIVE_MILESTONES: Final = (50, 100)
ACTIVE_HORIZON_DAYS: Final = 100

# Coordinator choice, fixed before any FSE output exists (pending researcher ratification).
MASTER_SEED: Final = 20261130

PROFILES: Final[tuple[str, ...]] = ("A", "D", "E")
CALENDARS: Final[tuple[str, ...]] = ("daily", "irregular")
CELL_OF: Final[Mapping[tuple[str, str], str]] = {
    ("A", "daily"): "A1",
    ("A", "irregular"): "A2",
    ("D", "daily"): "D1",
    ("D", "irregular"): "D2",
    ("E", "daily"): "E1",
    ("E", "irregular"): "E2",
}
CELLS: Final[tuple[str, ...]] = ("A1", "A2", "D1", "D2", "E1", "E2")
REPLICAS: Final[tuple[int, ...]] = (1, 2, 3)  # r=3 preferred; r=2 uses (1, 2) only

N_LESSONS: Final = 200
SUBJECT_POOL_SIZE: Final = 21
SUBJECTS_PER_LESSON: Final = 4
EXERCISES_PER_SUBJECT: Final = 2
OUTCOMES_PER_LESSON: Final = SUBJECTS_PER_LESSON * EXERCISES_PER_SUBJECT  # 8

MILESTONES: Final[tuple[int, ...]] = (50, 100, 150, 200)
BLOCKS: Final[tuple[tuple[int, int], ...]] = ((1, 50), (51, 100), (101, 150), (151, 200))

DAY_S: Final = 86400
LESSON_TIME_OFFSET_S: Final = 9 * 3600

# Irregular calendar gap law: integer weights out of GAP_WEIGHT_TOTAL (frozen, see DECISION_LOG).
IRREGULAR_GAP_WEIGHTS: Final[Mapping[int, int]] = {
    1: 500,
    2: 250,
    3: 150,
    4: 20,
    5: 20,
    6: 20,
    7: 20,
    8: 4,
    9: 4,
    10: 4,
    11: 4,
    12: 4,
}
GAP_WEIGHT_TOTAL: Final = 1000
IRREGULAR_MAX_SPAN_DAYS: Final = 730  # hard safety cap; expected to be non-binding (see tests)

Y_LEGEND: Final[Mapping[int, str]] = {0: "CORRECT", 1: "INCORRECT"}
LOG_CLIP: Final = 1e-6

C4_SHORT_GAP_MAX_DAYS: Final = 3
C4_LONG_GAP_MIN_DAYS: Final = 4
C4_MIN_OUTCOMES_PER_GAP_CELL: Final = 60
C4_MET_MIN_I: Final = 0.05
C4_MET_MIN_F_D: Final = 0.03

ROUTES: Final[Mapping[str, Mapping[str, str]]] = {
    "haiku_subagent_subscription": {
        "role": "simulator_renderer",
        "charge": "subscription_no_api_charge",
        "model_identity": "self_declared_claude-haiku-5-5",
    },
    "typesafe_jev": {"role": "competitor", "charge": "paid_api", "model_id": "jev-1.14.0"},
    "openrouter_deepseek": {
        "role": "competitor",
        "charge": "paid_api",
        "model_id": "deepseek/deepseek-v4.1-flash-1017",
    },
}
PAID_ROUTES: Final[tuple[str, ...]] = ("typesafe_jev", "openrouter_deepseek")

_SEED_PURPOSES: Final[Mapping[str, tuple[bool, bool]]] = {
    # purpose -> (needs profile, needs calendar)
    "agenda": (False, False),
    "calendar_irregular": (False, False),
    "profile_subject_draw": (True, False),
    "outcome_draw": (True, True),
    # Bootstrap resampling of trajectories (uncertainty); never used for simulation draws.
    "bootstrap": (False, False),
}


def canonical_json(obj: Any) -> str:
    """Deterministic JSON text (sorted keys, no whitespace, UTF-8 characters kept)."""
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def sha256_of_json(obj: Any) -> str:
    return hashlib.sha256(canonical_json(obj).encode("utf-8")).hexdigest()


def cell_of(profile: str, calendar: str) -> str:
    try:
        return CELL_OF[(profile, calendar)]
    except KeyError as exc:
        raise ValueError(f"unknown profile/calendar pair: {profile!r}/{calendar!r}") from exc


def trajectory_id(profile: str, calendar: str, replica: int) -> str:
    if replica not in REPLICAS:
        raise ValueError(f"replica must be one of {REPLICAS}, got {replica!r}")
    return f"{cell_of(profile, calendar)}-R{replica}"


def derive_seed(
    purpose: str,
    *,
    replica: int,
    profile: str | None = None,
    calendar: str | None = None,
    master_seed: int = MASTER_SEED,
) -> int:
    """Purpose-separated 64-bit seed.

    Shared within a replica block (pairing): ``agenda`` and ``calendar_irregular`` take no profile
    or calendar. Per trajectory: ``profile_subject_draw`` takes a profile; ``outcome_draw`` takes a
    profile and a calendar. Passing the wrong keys raises, so a seed cannot be reused by mistake.
    """
    if purpose not in _SEED_PURPOSES:
        raise ValueError(f"unknown seed purpose {purpose!r}")
    if replica not in REPLICAS:
        raise ValueError(f"replica must be one of {REPLICAS}, got {replica!r}")
    needs_profile, needs_calendar = _SEED_PURPOSES[purpose]
    if needs_profile != (profile is not None):
        raise ValueError(f"purpose {purpose!r} profile argument mismatch")
    if needs_calendar != (calendar is not None):
        raise ValueError(f"purpose {purpose!r} calendar argument mismatch")
    if calendar is not None and calendar not in CALENDARS:
        raise ValueError(f"unknown calendar {calendar!r}")
    if profile is not None and profile not in PROFILES:
        raise ValueError(f"unknown profile {profile!r}")
    payload = canonical_json([CONTRACT_VERSION, master_seed, purpose, replica, profile, calendar])
    return int.from_bytes(hashlib.sha256(payload.encode("utf-8")).digest()[:8], "big")


def timestamp_s(elapsed_day: int) -> int:
    """Integer seconds from the trajectory origin for a lesson on ``elapsed_day``."""
    if elapsed_day < 1:
        raise ValueError("elapsed_day must be >= 1")
    return (elapsed_day - 1) * DAY_S + LESSON_TIME_OFFSET_S


def validate_elapsed_days(days: Sequence[int], calendar: str) -> None:
    """Raise ``ValueError`` unless ``days`` is a legal calendar for ``calendar``."""
    if calendar not in CALENDARS:
        raise ValueError(f"unknown calendar {calendar!r}")
    if len(days) != N_LESSONS:
        raise ValueError(f"expected {N_LESSONS} lessons, got {len(days)}")
    if days[0] != 1:
        raise ValueError("d_1 must equal 1")
    if any(not isinstance(d, int) or isinstance(d, bool) for d in days):
        raise ValueError("elapsed days must be integers")
    if calendar == "daily":
        if list(days) != list(range(1, N_LESSONS + 1)):
            raise ValueError("daily calendar must be d_k = k")
        return
    for previous, current in zip(days, days[1:], strict=False):
        if current - previous < 1:
            raise ValueError("irregular calendar gaps must be >= 1 day")
    if days[-1] > IRREGULAR_MAX_SPAN_DAYS:
        raise ValueError(f"irregular calendar exceeds the {IRREGULAR_MAX_SPAN_DAYS}-day cap")


def cumulative_members(axis_values: Sequence[int], milestone: int) -> list[int]:
    """Indices whose axis value is <= milestone (cumulative, right-closed, no forced lessons)."""
    return [i for i, value in enumerate(axis_values) if value <= milestone]


def block_members(axis_values: Sequence[int], block: tuple[int, int]) -> list[int]:
    """Indices whose axis value lies in the closed integer block [lo, hi] (disjoint blocks)."""
    low, high = block
    return [i for i, value in enumerate(axis_values) if low <= value <= high]


def legend_text(y: int) -> str:
    if y not in Y_LEGEND:
        raise ValueError(f"outcome must be 0 or 1, got {y!r}")
    return Y_LEGEND[y]
