"""Private latent learner state of the student simulator (W2).

SIMULATOR-PRIVATE. Nothing in this module may reach a predictor, the public history or any
competitor input. The mapping produced by ``LearnerState.to_mapping`` carries the marker
``visibility = SIMULATOR_PRIVATE_NEVER_PUBLIC`` and ``assert_public_safe`` lets any consumer
(history store, engine, QA) refuse objects that contain it.

State model (``lp-simulator-state-v1``), per subject ``s``:

* ``mastery`` ``m_s`` in [0, 1]: recall strength immediately after the last practice.
* ``floor`` ``b_s`` <= ``m_s``: consolidated knowledge that does not decay. It starts at the
  initial mastery (prior knowledge is treated as consolidated) and grows only through
  successful retrievals (``consolidation_rate``).
* ``half_life_days`` ``h_s``: retention half-life of the labile part ``m_s - b_s``.
* ``last_day``: last simulated day with practice (0 = before the course).

Pre-lesson recall on day ``d`` (pure, monotone non-increasing in the gap):

    R = 2 ** (-(d - last_day) / h_s)
    recall_s(d) = b_s + (m_s - b_s) * R

Post-lesson update from the CORRECTED outcomes (never the simulator's own claim), applied to
the attempts of each subject in position order with weight ``w`` (1 for the target subject,
``co_tag_update_weight`` for co-tags); ``R_now`` is the pre-lesson ``R`` for the first attempt
of the lesson and 1 afterwards (massed repetition):

* CORRECT: ``r += w * gain_correct * (1 - r)``;
  ``h *= 1 + w * (G - 1) * (share + (1 - share) * (1 - R_now))`` (spacing effect, capped);
  ``b += w * consolidation_rate * (r - b)``.
* INCORRECT: ``r += w * gain_error_{with,without}_feedback * (1 - r)``;
  ``h *= 1 - w * (1 - lapse_factor_on_error)`` (floored).
* NOT_ASSESSABLE: exposure only, ``r += w * gain_not_assessable * (1 - r)``.

Then ``m_s = r`` and ``last_day = d``. All randomness is keyed SHA-256 (order-independent and
reproducible across platforms), never global RNG state.
"""

from __future__ import annotations

import hashlib
import math
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, replace
from statistics import NormalDist
from typing import Any

from buildarticle.longitudinal.contracts import OutcomeStatus, canonical_json
from buildarticle.longitudinal.simulator.profiles import Profile

STATE_FORMAT = "lp-simulator-state-v1"
PRIVATE_VISIBILITY = "SIMULATOR_PRIVATE_NEVER_PUBLIC"

__all__ = [
    "PRIVATE_VISIBILITY",
    "STATE_FORMAT",
    "Attempt",
    "LearnerState",
    "PrivateStateLeak",
    "SubjectState",
    "assert_public_safe",
    "initial_state",
    "initial_subject_state",
    "keyed_normal",
    "keyed_uniform",
    "logit",
    "recall",
    "retention_factor",
    "sigmoid",
    "update_after_lesson",
    "update_subject",
]

_STD_NORMAL = NormalDist()


class PrivateStateLeak(RuntimeError):
    """A simulator-private object was about to enter a public artifact."""


# --------------------------------------------------------------------------------------------
# Keyed randomness and link functions
# --------------------------------------------------------------------------------------------


def keyed_uniform(*parts: object) -> float:
    """Deterministic U(0, 1) draw identified by ``parts`` (open interval, 53-bit resolution)."""
    digest = hashlib.sha256(canonical_json([str(p) for p in parts]).encode("utf-8")).digest()
    n = int.from_bytes(digest[:8], "big") >> 11
    return (n + 0.5) / float(1 << 53)


def keyed_normal(*parts: object) -> float:
    """Deterministic N(0, 1) draw by inverse CDF of ``keyed_uniform``."""
    return _STD_NORMAL.inv_cdf(keyed_uniform(*parts))


def logit(p: float) -> float:
    q = min(max(p, 1e-9), 1.0 - 1e-9)
    return math.log(q / (1.0 - q))


def sigmoid(x: float) -> float:
    if x >= 0:
        return 1.0 / (1.0 + math.exp(-x))
    e = math.exp(x)
    return e / (1.0 + e)


# --------------------------------------------------------------------------------------------
# State objects
# --------------------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class SubjectState:
    mastery: float
    floor: float
    half_life_days: float
    last_day: int
    attempts: int = 0
    correct: int = 0
    errors: int = 0

    def __post_init__(self) -> None:
        for name in ("mastery", "floor"):
            v = getattr(self, name)
            if not (math.isfinite(v) and 0.0 <= v <= 1.0):
                raise ValueError(f"{name} outside [0, 1]")
        if self.floor > self.mastery + 1e-12:
            raise ValueError("floor above mastery")
        if not (math.isfinite(self.half_life_days) and self.half_life_days > 0):
            raise ValueError("half-life must be positive")
        if self.last_day < 0 or min(self.attempts, self.correct, self.errors) < 0:
            raise ValueError("negative counters")


@dataclass(frozen=True, slots=True)
class LearnerState:
    """Whole private state of one simulated learner (one trajectory)."""

    trajectory_id: str
    profile_id: str
    profile_fingerprint: str
    seed: int
    day_completed: int
    subjects: Mapping[str, SubjectState]

    def subject(self, profile: Profile, subject_id: str) -> SubjectState:
        """State of ``subject_id``; unseen subjects get their keyed initial state."""
        found = self.subjects.get(subject_id)
        if found is not None:
            return found
        return initial_subject_state(profile, self.seed, self.trajectory_id, subject_id)

    def to_mapping(self) -> dict[str, Any]:
        return {
            "format": STATE_FORMAT,
            "visibility": PRIVATE_VISIBILITY,
            "trajectory_id": self.trajectory_id,
            "profile_id": self.profile_id,
            "profile_fingerprint": self.profile_fingerprint,
            "seed": self.seed,
            "day_completed": self.day_completed,
            "subjects": {
                sid: {
                    "mastery": s.mastery,
                    "floor": s.floor,
                    "half_life_days": s.half_life_days,
                    "last_day": s.last_day,
                    "attempts": s.attempts,
                    "correct": s.correct,
                    "errors": s.errors,
                }
                for sid, s in sorted(self.subjects.items())
            },
        }

    @classmethod
    def from_mapping(cls, mapping: Mapping[str, Any]) -> LearnerState:
        keys = {
            "format",
            "visibility",
            "trajectory_id",
            "profile_id",
            "profile_fingerprint",
            "seed",
            "day_completed",
            "subjects",
        }
        extra = set(mapping) - keys - {"last_lesson_trace", "attribution_version"}
        if extra or not keys <= set(mapping):
            raise ValueError(f"invalid private state keys (extra {sorted(extra)})")
        if mapping["format"] != STATE_FORMAT or mapping["visibility"] != PRIVATE_VISIBILITY:
            raise ValueError("not a simulator private state")
        subjects: dict[str, SubjectState] = {}
        raw_subjects = mapping["subjects"]
        if not isinstance(raw_subjects, Mapping):
            raise ValueError("subjects must be a mapping")
        for sid, raw in raw_subjects.items():
            subjects[str(sid)] = SubjectState(
                mastery=float(raw["mastery"]),
                floor=float(raw["floor"]),
                half_life_days=float(raw["half_life_days"]),
                last_day=int(raw["last_day"]),
                attempts=int(raw["attempts"]),
                correct=int(raw["correct"]),
                errors=int(raw["errors"]),
            )
        return cls(
            trajectory_id=str(mapping["trajectory_id"]),
            profile_id=str(mapping["profile_id"]),
            profile_fingerprint=str(mapping["profile_fingerprint"]),
            seed=int(mapping["seed"]),
            day_completed=int(mapping["day_completed"]),
            subjects=subjects,
        )


@dataclass(frozen=True, slots=True)
class Attempt:
    """One corrected attempt touching a subject (``weight`` 1 target, < 1 co-tag)."""

    weight: float
    outcome: OutcomeStatus


# --------------------------------------------------------------------------------------------
# Pure dynamics
# --------------------------------------------------------------------------------------------


def initial_subject_state(
    profile: Profile, seed: int, trajectory_id: str, subject_id: str
) -> SubjectState:
    """Keyed, order-independent initial state of one subject (per-subject heterogeneity)."""
    im = profile.initial_mastery
    z_m = keyed_normal("lp-sim", seed, trajectory_id, "init-mastery", subject_id)
    m0 = sigmoid(logit(im.mean) + im.subject_sd_logit * z_m)
    m0 = min(max(m0, im.min), im.max)
    rt = profile.retention
    z_h = keyed_normal("lp-sim", seed, trajectory_id, "init-half-life", subject_id)
    h0 = rt.initial_half_life_days * math.exp(rt.subject_sd_log_half_life * z_h)
    h0 = min(max(h0, rt.min_half_life_days), rt.max_half_life_days)
    return SubjectState(mastery=m0, floor=m0, half_life_days=h0, last_day=0)


def initial_state(
    profile: Profile,
    *,
    trajectory_id: str,
    seed: int,
    subject_ids: Iterable[str],
    profile_fingerprint: str,
) -> LearnerState:
    subjects = {
        s: initial_subject_state(profile, seed, trajectory_id, s) for s in sorted(set(subject_ids))
    }
    return LearnerState(
        trajectory_id=trajectory_id,
        profile_id=profile.profile_id,
        profile_fingerprint=profile_fingerprint,
        seed=seed,
        day_completed=0,
        subjects=subjects,
    )


def retention_factor(half_life_days: float, gap_days: float) -> float:
    """``2 ** (-gap / half_life)``; 1 for a non-positive gap."""
    if gap_days <= 0:
        return 1.0
    return float(2.0 ** (-gap_days / half_life_days))


def recall(subject: SubjectState, day: int) -> float:
    """Pre-lesson recall on ``day`` after forgetting since ``last_day``."""
    r = retention_factor(subject.half_life_days, day - subject.last_day)
    return subject.floor + (subject.mastery - subject.floor) * r


def update_subject(
    subject: SubjectState,
    profile: Profile,
    day: int,
    attempts: Sequence[Attempt],
    *,
    feedback_on_error: bool,
) -> SubjectState:
    """Apply one lesson's corrected attempts (in position order) to one subject."""
    if not attempts:
        return subject
    if day <= subject.last_day:
        raise ValueError("lesson day must be after the subject's last practice day")
    lr, rt = profile.learning, profile.retention
    r_pre = retention_factor(subject.half_life_days, day - subject.last_day)
    r = subject.floor + (subject.mastery - subject.floor) * r_pre
    b, h = subject.floor, subject.half_life_days
    correct = errors = 0
    for i, att in enumerate(attempts):
        w = att.weight
        if not 0.0 < w <= 1.0:
            raise ValueError("attempt weight outside (0, 1]")
        r_now = r_pre if i == 0 else 1.0
        if att.outcome == "CORRECT":
            correct += 1
            r += w * lr.gain_correct * (1.0 - r)
            share = rt.massed_growth_share
            growth = 1.0 + w * (rt.stability_growth_on_success - 1.0) * (
                share + (1.0 - share) * (1.0 - r_now)
            )
            h = min(rt.max_half_life_days, h * growth)
            b += w * lr.consolidation_rate * (r - b)
        elif att.outcome == "INCORRECT":
            errors += 1
            gain = (
                lr.gain_error_with_feedback if feedback_on_error else lr.gain_error_without_feedback
            )
            r += w * gain * (1.0 - r)
            h = max(rt.min_half_life_days, h * (1.0 - w * (1.0 - rt.lapse_factor_on_error)))
        else:
            r += w * lr.gain_not_assessable * (1.0 - r)
    r = min(max(r, 0.0), 1.0)
    b = min(b, r)
    return replace(
        subject,
        mastery=r,
        floor=b,
        half_life_days=h,
        last_day=day,
        attempts=subject.attempts + len(attempts),
        correct=subject.correct + correct,
        errors=subject.errors + errors,
    )


def update_after_lesson(
    state: LearnerState,
    profile: Profile,
    day: int,
    attempts_by_subject: Mapping[str, Sequence[Attempt]],
    *,
    feedback_on_error: bool,
    elapsed_day: int | None = None,
) -> LearnerState:
    """New state after the lesson of ``day``; subjects without attempts are unchanged.

    ``day`` is the lesson index (consecutive). ``elapsed_day`` (default: ``day``) is the
    calendar day stored as each practised subject's ``last_day``; days without a lesson
    create no attempt and no update - forgetting simply continues in calendar time.
    """
    if day != state.day_completed + 1:
        raise ValueError(f"expected lesson day {state.day_completed + 1}, got {day}")
    t_day = day if elapsed_day is None else elapsed_day
    if t_day < day:
        raise ValueError("elapsed day cannot precede the lesson index")
    subjects = dict(state.subjects)
    for sid in sorted(attempts_by_subject):
        attempts = attempts_by_subject[sid]
        if attempts:
            subjects[sid] = update_subject(
                state.subject(profile, sid),
                profile,
                t_day,
                attempts,
                feedback_on_error=feedback_on_error,
            )
    return replace(state, day_completed=day, subjects=subjects)


# --------------------------------------------------------------------------------------------
# Isolation guard
# --------------------------------------------------------------------------------------------


def assert_public_safe(value: object) -> None:
    """Raise ``PrivateStateLeak`` if ``value`` (any nesting) holds simulator-private state."""
    stack: list[object] = [value]
    while stack:
        item = stack.pop()
        if isinstance(item, LearnerState | SubjectState):
            raise PrivateStateLeak("simulator state object in a public artifact")
        if isinstance(item, str):
            if PRIVATE_VISIBILITY in item or STATE_FORMAT in item:
                raise PrivateStateLeak("simulator private marker in a public artifact")
        elif isinstance(item, Mapping):
            stack.extend(item.keys())
            stack.extend(item.values())
        elif isinstance(item, list | tuple | set | frozenset):
            stack.extend(item)
        elif hasattr(item, "__dataclass_fields__"):
            stack.extend(getattr(item, f) for f in item.__dataclass_fields__)
