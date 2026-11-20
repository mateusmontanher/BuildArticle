"""Identifier charset, label polarity and timestamp awareness."""

from datetime import datetime
from typing import Any

import pytest
from pydantic import ValidationError

from buildarticle.schemas import DEFAULT_BRANCH_ID, StudentEvent
from tests.fixtures.factories import make_event

VALID_IDS = ["s1", "A", "student-1", "a.b_c:d", "0abc", "x" * 128]
INVALID_IDS = ["", " s1", "s1 ", "s1\n", "-s1", "_s1", "a b", "é", "a/b", "x" * 129, 5, None]


@pytest.mark.parametrize("value", VALID_IDS)
def test_valid_ids_accepted(value: str) -> None:
    assert make_event(student_id=value).student_id == value


@pytest.mark.parametrize("value", INVALID_IDS)
def test_invalid_ids_rejected(value: Any) -> None:
    with pytest.raises(ValidationError):
        make_event(student_id=value)


@pytest.mark.parametrize(
    "field", ["student_id", "branch_id", "event_id", "lesson_id", "exercise_id"]
)
def test_every_id_field_is_validated(field: str) -> None:
    with pytest.raises(ValidationError):
        make_event(**{field: "bad id"})


def test_default_branch_is_main_and_defined_once() -> None:
    assert DEFAULT_BRANCH_ID == "main"
    assert make_event().branch_id == DEFAULT_BRANCH_ID


@pytest.mark.parametrize("value", [0, 1])
def test_labels_zero_and_one_accepted(value: int) -> None:
    assert make_event(response=value).response == value


@pytest.mark.parametrize("value", [2, -1, True, False, 1.0, 0.0, "1", "0", "yes", ""])
def test_labels_outside_int_zero_one_rejected(value: Any) -> None:
    with pytest.raises(ValidationError):
        make_event(response=value)


@pytest.mark.parametrize("value", ["2026-01-05T12:00:00", datetime(2026, 1, 5, 12, 0)])
def test_naive_timestamps_rejected(value: Any) -> None:
    with pytest.raises(ValidationError):
        make_event(timestamp=value)


@pytest.mark.parametrize("value", [1_700_000_000, 1_700_000_000.5, True])
def test_numeric_timestamps_rejected(value: Any) -> None:
    with pytest.raises(ValidationError):
        make_event(timestamp=value)


def test_offset_is_preserved_and_compared_as_instant() -> None:
    event = make_event(timestamp="2026-01-05T15:00:00+03:00")
    assert event.timestamp.utcoffset() is not None
    assert event.timestamp.utcoffset().total_seconds() == 3 * 3600  # type: ignore[union-attr]
    same_instant = make_event(event_id="e2", timestamp="2026-01-05T12:00:00+00:00")
    assert event.timestamp == same_instant.timestamp


def test_models_are_frozen() -> None:
    event = make_event()
    with pytest.raises(ValidationError):
        event.response = 0  # type: ignore[misc]


def test_unknown_event_field_rejected() -> None:
    with pytest.raises(ValidationError):
        StudentEvent(**{**make_event().model_dump(), "surprise": 1})
