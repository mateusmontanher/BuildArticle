"""LP-R temporal coordinates and causal target-practice gaps.

The clock uses seconds from the start of calendar day one. This is a standalone
V2 contract: it is not wired into the LP1 engine or its frozen artifacts.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from buildarticle.longitudinal.contracts import SECONDS_PER_DAY


@dataclass(frozen=True, slots=True)
class LessonTime:
    """Prediction instant before one lesson, with a separate lesson and calendar clock."""

    lesson_index: int
    elapsed_day: int
    timestamp_seconds: int

    def __post_init__(self) -> None:
        if any(
            type(value) is not int
            for value in (self.lesson_index, self.elapsed_day, self.timestamp_seconds)
        ):
            raise ValueError("time coordinates must be integers")
        if self.lesson_index < 1 or self.elapsed_day < 1 or self.timestamp_seconds < 0:
            raise ValueError("lesson, elapsed day and timestamp must be positive coordinates")
        if self.timestamp_seconds // SECONDS_PER_DAY + 1 != self.elapsed_day:
            raise ValueError("timestamp does not match elapsed day")


@dataclass(frozen=True, slots=True)
class TargetObservation:
    """Effective target observation; secondary tags carry no practice information."""

    lesson_index: int
    elapsed_day: int
    timestamp_seconds: int
    target_subject: str
    y: int | None

    def __post_init__(self) -> None:
        LessonTime(self.lesson_index, self.elapsed_day, self.timestamp_seconds)
        if not self.target_subject:
            raise ValueError("target subject must not be empty")
        if self.y is not None and (type(self.y) is not int or self.y not in (0, 1)):
            raise ValueError("outcome must be 0, 1 or None")


def validate_calendar(lessons: Sequence[LessonTime]) -> None:
    """Check lesson order without filling days on which no lesson occurred."""
    previous: LessonTime | None = None
    for index, lesson in enumerate(lessons, start=1):
        if lesson.lesson_index != index:
            raise ValueError("lesson indices must be consecutive starting at one")
        if previous is not None and (
            lesson.elapsed_day <= previous.elapsed_day
            or lesson.timestamp_seconds <= previous.timestamp_seconds
        ):
            raise ValueError("lessons must advance in elapsed days and timestamps")
        previous = lesson


def pre_lesson_gaps(
    anchor: LessonTime,
    previous_lesson: LessonTime | None,
    observations: Sequence[TargetObservation],
    subjects: Sequence[str],
) -> tuple[int | None, dict[str, int | None]]:
    """Return usage gap and target gaps using only admissible pre-lesson observations.

    Missing/non-assessable outcomes do not reset a target's effective-practice
    clock. Multiple attempts in one lesson share the same pre-lesson gap.
    """
    if len(set(subjects)) != len(subjects) or any(not subject for subject in subjects):
        raise ValueError("subjects must be nonempty and unique")
    if previous_lesson is None:
        if anchor.lesson_index != 1:
            raise ValueError("previous lesson is required after lesson one")
        usage_gap = None
    else:
        if (
            previous_lesson.lesson_index != anchor.lesson_index - 1
            or previous_lesson.elapsed_day >= anchor.elapsed_day
            or previous_lesson.timestamp_seconds >= anchor.timestamp_seconds
        ):
            raise ValueError("previous lesson is not before the anchor")
        usage_gap = anchor.elapsed_day - previous_lesson.elapsed_day

    latest: dict[str, int] = {}
    lesson_days: dict[int, int] = {}
    for obs in observations:
        if (
            obs.lesson_index >= anchor.lesson_index
            or obs.elapsed_day >= anchor.elapsed_day
            or obs.timestamp_seconds >= anchor.timestamp_seconds
        ):
            raise ValueError("observation is not in the pre-lesson prefix")
        if previous_lesson is None or obs.lesson_index > previous_lesson.lesson_index:
            raise ValueError("observation is beyond the previous lesson")
        if obs.elapsed_day > previous_lesson.elapsed_day:
            raise ValueError("observation occurs after the previous lesson")
        if (
            obs.lesson_index == previous_lesson.lesson_index
            and obs.elapsed_day != previous_lesson.elapsed_day
        ):
            raise ValueError("observation day differs from its lesson")
        if obs.lesson_index == previous_lesson.lesson_index:
            if obs.timestamp_seconds < previous_lesson.timestamp_seconds:
                raise ValueError("observation precedes its lesson")
        elif obs.elapsed_day >= previous_lesson.elapsed_day:
            raise ValueError("earlier lesson does not precede the previous lesson day")
        if obs.lesson_index in lesson_days and lesson_days[obs.lesson_index] != obs.elapsed_day:
            raise ValueError("one lesson cannot span different elapsed days")
        lesson_days[obs.lesson_index] = obs.elapsed_day
        if obs.y is not None:
            latest[obs.target_subject] = max(latest.get(obs.target_subject, 0), obs.elapsed_day)
    if any(
        a_day >= b_day
        for (_, a_day), (_, b_day) in zip(
            sorted(lesson_days.items()), sorted(lesson_days.items())[1:], strict=False
        )
    ):
        raise ValueError("observation lesson days are not strictly increasing")
    return usage_gap, {
        subject: anchor.elapsed_day - latest[subject] if subject in latest else None
        for subject in subjects
    }
