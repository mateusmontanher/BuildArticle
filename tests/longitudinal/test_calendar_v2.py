"""Calendar coordinates and causal practice intervals are independent."""

import pytest

from buildarticle.longitudinal.calendar_v2 import (
    LessonTime,
    TargetObservation,
    pre_lesson_gaps,
    validate_calendar,
)

DAY = 86_400


def lesson(index: int, day: int) -> LessonTime:
    return LessonTime(index, day, (day - 1) * DAY + 9 * 3600)


def observation(index: int, day: int, subject: str, y: int | None) -> TargetObservation:
    return TargetObservation(index, day, (day - 1) * DAY + 10 * 3600, subject, y)


def test_irregular_calendar_usage_and_target_gaps() -> None:
    times = [lesson(1, 1), lesson(2, 2), lesson(3, 6), lesson(4, 12)]
    validate_calendar(times)
    events = [
        observation(1, 1, "A", 0),
        observation(1, 1, "A", 1),
        observation(2, 2, "B", 1),
        observation(3, 6, "A", None),
    ]
    usage, gaps = pre_lesson_gaps(times[3], times[2], events, ["A", "B", "C"])
    assert usage == 6
    assert gaps == {"A": 11, "B": 10, "C": None}
    # Duplicate targets in a lesson share the same earlier gap; a new clock is
    # only visible to the following lesson.
    assert pre_lesson_gaps(times[1], times[0], events[:2], ["A"])[1] == {"A": 1}


def test_first_exposure_and_calendar_validation() -> None:
    assert pre_lesson_gaps(lesson(1, 1), None, [], ["A"]) == (None, {"A": None})
    validate_calendar([lesson(1, 1), lesson(2, 2), lesson(3, 3)])
    with pytest.raises(ValueError):
        validate_calendar([lesson(1, 1), lesson(3, 3)])
    with pytest.raises(ValueError):
        validate_calendar([lesson(1, 2), lesson(2, 2)])
    with pytest.raises(ValueError):
        LessonTime(1, 2, 0)


def test_reject_future_invalid_and_inconsistent_observations() -> None:
    with pytest.raises(ValueError):
        pre_lesson_gaps(lesson(2, 6), lesson(1, 1), [observation(2, 6, "A", 1)], ["A"])
    with pytest.raises(ValueError):
        pre_lesson_gaps(lesson(2, 6), lesson(1, 1), [observation(1, 2, "A", 1)], ["A"])
    with pytest.raises(ValueError):
        observation(1, 1, "A", 2)
    with pytest.raises(ValueError):
        observation(1, 1, "A", True)
