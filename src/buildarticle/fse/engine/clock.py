"""Elapsed-day clock of the FSE engine (T2.1).

Lesson index k is 1-based (1..N). The elapsed day d_k comes from the calendar. The lesson clock is
``contracts.timestamp_s(d_k)``, identical to the frozen ``lesson_start_seconds``. Inside a lesson,
exposures sit at the offsets the frozen engine uses (SIMULATED durations plus ``ATTEMPT_GAP_S``),
so exposure timestamps are strictly increasing and stay inside their day.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from typing import Final

from buildarticle.fse import contracts as fse

ATTEMPT_GAP_S: Final = 5
"""Gap between consecutive exposures of one lesson (same constant as the frozen engine)."""

LESSON_WINDOW_S: Final = fse.DAY_S - fse.LESSON_TIME_OFFSET_S
"""Seconds from a lesson start to the next midnight."""


def round_half_up(value: float) -> int:
    """Same rounding rule as ``buildarticle.longitudinal.engine.round_half_up``."""
    return int(value + 0.5) if value >= 0 else -int(-value + 0.5)


def validate_elapsed_days(days: Sequence[int], calendar: str, n_lessons: int) -> None:
    """Raise ``ValueError`` unless ``days`` is a legal calendar of ``n_lessons`` lessons.

    Generalises ``contracts.validate_elapsed_days`` (fixed at 200 lessons) so smoke runs can use
    fewer lessons. Production runs pass ``contracts.N_LESSONS``. No day limit is applied.
    """
    if calendar not in fse.CALENDARS:
        raise ValueError(f"unknown calendar {calendar!r}")
    if n_lessons < 1:
        raise ValueError("n_lessons must be >= 1")
    if len(days) != n_lessons:
        raise ValueError(f"expected {n_lessons} lessons, got {len(days)}")
    if any(not isinstance(d, int) or isinstance(d, bool) for d in days):
        raise ValueError("elapsed days must be integers")
    if days[0] != 1:
        raise ValueError("d_1 must equal 1")
    if calendar == "daily":
        if list(days) != list(range(1, n_lessons + 1)):
            raise ValueError("daily calendar must be d_k = k")
        return
    for previous, current in zip(days, days[1:], strict=False):
        if current - previous < 1:
            raise ValueError("irregular calendar gaps must be >= 1 day")
    if days[-1] > fse.IRREGULAR_MAX_SPAN_DAYS:
        raise ValueError(f"irregular calendar exceeds the {fse.IRREGULAR_MAX_SPAN_DAYS}-day cap")


def lesson_timestamp_s(elapsed_day: int) -> int:
    """Lesson clock: identical to the frozen ``lesson_start_seconds`` for the same day."""
    return fse.timestamp_s(elapsed_day)


def within_lesson_offsets(durations_s: Sequence[float]) -> tuple[int, ...]:
    """Offsets in seconds from the lesson start of each exposure of one lesson."""
    offsets: list[int] = []
    elapsed = 0
    for duration in durations_s:
        if not (math.isfinite(duration) and duration > 0):
            raise ValueError("simulated durations must be positive and finite")
        offsets.append(elapsed)
        elapsed += round_half_up(duration) + ATTEMPT_GAP_S
    if elapsed > LESSON_WINDOW_S:
        raise ValueError("lesson exposures would cross into the next day")
    return tuple(offsets)
