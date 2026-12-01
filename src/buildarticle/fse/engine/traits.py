"""Seeds of an FSE trajectory (T2.1) and the validation of its initial private state.

The initial private state (subject traits for profiles A, D and E) is produced by T1 in
``buildarticle.fse.profiles.initial_state_fse``, which keys the draws by profile and replica
(``subject_draw_seed``), so daily and irregular calendars of one profile share their learners.
T2 does not re-derive it. This module only derives the outcome seed (the per-trajectory draw of
intended correctness and durations) and checks that a supplied initial state is the one the spec
names.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any, Final

from buildarticle.fse import contracts as fse
from buildarticle.fse.engine.constants import ATTRIBUTION_VERSION
from buildarticle.fse.engine.errors import TrajectorySpecError
from buildarticle.longitudinal.simulator.profiles import ProfileSet

STATE_FORMAT: Final = "lp-simulator-state-v1"


def outcome_seed(replica: int, profile_key: str, calendar: str) -> int:
    return fse.derive_seed("outcome_draw", replica=replica, profile=profile_key, calendar=calendar)


def validate_initial_state(
    initial_state: Mapping[str, Any],
    *,
    profiles: ProfileSet,
    trajectory_id: str,
    profile_key: str,
    outcome_seed_value: int,
    subjects: tuple[str, ...],
) -> None:
    """Raise ``TrajectorySpecError`` unless ``initial_state`` is the state the spec names."""
    checks: dict[str, Any] = {
        "format": STATE_FORMAT,
        "trajectory_id": trajectory_id,
        "profile_id": profile_key,
        "profile_fingerprint": profiles.fingerprint,
        "seed": outcome_seed_value,
        "day_completed": 0,
        "attribution_version": ATTRIBUTION_VERSION,
    }
    for key, expected in checks.items():
        if initial_state.get(key) != expected:
            raise TrajectorySpecError(f"initial state field {key!r} differs from the spec")
    subject_states = initial_state.get("subjects")
    if not isinstance(subject_states, Mapping) or tuple(sorted(subject_states)) != subjects:
        raise TrajectorySpecError("initial state must cover every eligible subject exactly")
