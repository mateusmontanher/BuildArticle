"""Descriptive, offline target-gap diagnostics; no C4 success decision is encoded.

This module is independent of the LP1 trace format. Inputs must be corrected target
outcomes, not secondary tags. All attempts of a target in a lesson use the same
pre-lesson gap and practice depth. No state is updated for a missing outcome.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass
from math import isfinite
from typing import Literal

Gap = Literal["first", "1", "2-3", "4-7", "8+"]


@dataclass(frozen=True, slots=True)
class TargetAttempt:
    trajectory: str
    profile: str
    lesson_index: int
    elapsed_day: int
    target: str
    outcome: int | None
    expected_error: float | None = None
    intended_error: bool | None = None

    def __post_init__(self) -> None:
        if not self.trajectory or not self.profile or not self.target:
            raise ValueError("trajectory, profile and target are required")
        if self.lesson_index < 1 or self.elapsed_day < 1:
            raise ValueError("lesson_index and elapsed_day must be positive")
        if self.outcome is not None and (
            type(self.outcome) is not int or self.outcome not in (0, 1)
        ):
            raise ValueError("outcome must be 0, 1 or None")
        if self.expected_error is not None and (
            not isfinite(self.expected_error) or not 0 <= self.expected_error <= 1
        ):
            raise ValueError("expected_error must be a finite probability")
        if self.intended_error is not None and type(self.intended_error) is not bool:
            raise ValueError("intended_error must be bool or None")


@dataclass(frozen=True, slots=True)
class GapAttempt:
    attempt: TargetAttempt
    target_gap: int | None
    usage_gap: int | None
    previous_exposures: int

    @property
    def gap_bin(self) -> Gap:
        if self.target_gap is None:
            return "first"
        if self.target_gap == 1:
            return "1"
        if self.target_gap <= 3:
            return "2-3"
        if self.target_gap <= 7:
            return "4-7"
        return "8+"


def annotate_gaps(attempts: Sequence[TargetAttempt]) -> list[GapAttempt]:
    """Calculate pre-lesson gaps from target-only assessable practice, in calendar days.

    Returned rows retain input order. An invalid calendar or inconsistent trajectory
    profile fails closed rather than silently producing a misleading diagnostic.
    """
    lessons: dict[tuple[str, int], list[tuple[int, TargetAttempt]]] = defaultdict(list)
    profiles: dict[str, str] = {}
    for i, attempt in enumerate(attempts):
        existing = profiles.setdefault(attempt.trajectory, attempt.profile)
        if existing != attempt.profile:
            raise ValueError("trajectory has multiple profiles")
        lessons[(attempt.trajectory, attempt.lesson_index)].append((i, attempt))
    result: list[GapAttempt | None] = [None] * len(attempts)
    last_lesson: dict[str, tuple[int, int]] = {}
    last_target: dict[tuple[str, str], int] = {}
    depths: dict[tuple[str, str], int] = defaultdict(int)
    for (trajectory, index), rows in sorted(lessons.items()):
        days = {row.elapsed_day for _, row in rows}
        if len(days) != 1:
            raise ValueError("one lesson has multiple elapsed days")
        day = days.pop()
        previous = last_lesson.get(trajectory)
        if previous is not None and (index != previous[0] + 1 or day <= previous[1]):
            raise ValueError("lesson indices must be consecutive and elapsed days increasing")
        if previous is None and index != 1:
            raise ValueError("trajectory must start at lesson 1")
        usage_gap = None if previous is None else day - previous[1]
        for i, row in rows:
            key = (trajectory, row.target)
            old_day = last_target.get(key)
            result[i] = GapAttempt(
                row, None if old_day is None else day - old_day, usage_gap, depths[key]
            )
        # State changes occur only after all rows in the lesson have been annotated.
        for _, row in rows:
            if row.outcome is not None:
                key = (trajectory, row.target)
                last_target[key] = day
                depths[key] += 1
        last_lesson[trajectory] = (index, day)
    return [row for row in result if row is not None]


def _summary(rows: Sequence[GapAttempt]) -> dict[str, object]:
    observed = [r.attempt.outcome for r in rows if r.attempt.outcome is not None]
    expected = [r.attempt.expected_error for r in rows if r.attempt.expected_error is not None]
    intended = [r.attempt.intended_error for r in rows if r.attempt.intended_error is not None]
    disagreements = sum(
        int(r.attempt.outcome != int(r.attempt.intended_error))
        for r in rows
        if r.attempt.outcome is not None and r.attempt.intended_error is not None
    )
    return {
        "attempts": len(rows),
        "assessable": len(observed),
        "missing": len(rows) - len(observed),
        "subjects": len({r.attempt.target for r in rows}),
        "errors": sum(observed),
        "observed_error_rate": sum(observed) / len(observed) if observed else None,
        "expected_error_rate": sum(expected) / len(expected) if expected else None,
        "expected_count": len(expected),
        "intended_error_rate": sum(intended) / len(intended) if intended else None,
        "intended_count": len(intended),
        "intended_observed_disagreements": disagreements,
        "paired_intended_observed": sum(
            r.attempt.outcome is not None and r.attempt.intended_error is not None for r in rows
        ),
    }


def c4_report(attempts: Sequence[TargetAttempt]) -> dict[str, object]:
    """Return support, descriptive F and interaction; never issue a C4 verdict.

    Counts include both exercises, with within-lesson and trajectory dependence left
    visible. Profiles with multiple trajectories are pooled here, not population estimates.
    """
    rows = annotate_gaps(attempts)
    profiles: dict[str, object] = {}
    penalties: dict[str, float | None] = {}
    for profile in sorted({r.attempt.profile for r in rows}):
        subset = [r for r in rows if r.attempt.profile == profile]
        bins = {
            b: _summary([r for r in subset if r.gap_bin == b])
            for b in ("first", "1", "2-3", "4-7", "8+")
        }
        short = _summary([r for r in subset if r.target_gap is not None and 1 <= r.target_gap <= 3])
        long = _summary([r for r in subset if r.target_gap is not None and r.target_gap >= 4])
        short_rate = short["observed_error_rate"]
        long_rate = long["observed_error_rate"]
        penalty = (
            (float(long_rate) - float(short_rate))
            if isinstance(short_rate, float) and isinstance(long_rate, float)
            else None
        )
        penalties[profile] = penalty
        profiles[profile] = {
            "overall": _summary(subset),
            "gap_bins": bins,
            "short": short,
            "long": long,
            "F": penalty,
            "by_subject": {
                s: _summary([r for r in subset if r.attempt.target == s])
                for s in sorted({r.attempt.target for r in subset})
            },
            "by_previous_exposures": {
                str(n): _summary([r for r in subset if r.previous_exposures == n])
                for n in sorted({r.previous_exposures for r in subset})
            },
            "by_lesson_index": {
                str(n): _summary([r for r in subset if r.attempt.lesson_index == n])
                for n in sorted({r.attempt.lesson_index for r in subset})
            },
        }
    a, d = penalties.get("A"), penalties.get("D")
    return {
        "profiles": profiles,
        "I_forgetting": d - a if a is not None and d is not None else None,
        "verdict": "NOT_ASSESSED",
        "thresholds": "NOT_FROZEN",
    }
