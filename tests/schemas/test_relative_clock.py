"""Relative-time clock kind and ``sequence_index`` (ADR-0010 and ADR-0011, additive in M1)."""

from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from pydantic import ValidationError

from buildarticle.schemas import (
    ChronologyError,
    DuplicateEventError,
    StudentEvent,
    event_sort_key,
    sort_events,
    validate_event_chronology,
)
from tests.fixtures.factories import make_event, make_offline_event

ANCHOR = datetime(1970, 1, 1, tzinfo=UTC)


def rel(event_id: str, days: float, seq: int | None, **kw: Any) -> StudentEvent:
    fields: dict[str, Any] = {
        "event_id": event_id,
        "exercise_id": f"x-{event_id}",
        "timestamp": ANCHOR + timedelta(days=days),
        "clock_kind": "relative_synthetic_anchor",
        "relative_days": days,
        "sequence_index": seq,
    }
    fields.update(kw)
    return make_offline_event(**fields)


def test_relative_clock_kind_requires_relative_days() -> None:
    with pytest.raises(ValidationError, match="relative_days"):
        make_offline_event(clock_kind="relative_synthetic_anchor")
    event = rel("a", 1.5, 0)
    assert event.relative_days == 1.5
    assert event.clock_kind == "relative_synthetic_anchor"


@pytest.mark.parametrize("kind", ["virtual", "real", None])
def test_relative_days_forbidden_for_other_clock_kinds(kind: str | None) -> None:
    with pytest.raises(ValidationError, match="relative_days"):
        make_offline_event(clock_kind=kind, relative_days=1.0)


@pytest.mark.parametrize("days", [-0.001, float("nan"), float("inf"), True, "1"])
def test_relative_days_must_be_finite_non_negative_float(days: Any) -> None:
    with pytest.raises(ValidationError):
        make_offline_event(clock_kind="relative_synthetic_anchor", relative_days=days)


def test_existing_clock_kinds_still_work() -> None:
    assert make_event(clock_kind="virtual").relative_days is None
    assert make_event(clock_kind="real").clock_kind == "real"
    with pytest.raises(ValidationError):
        make_event(clock_kind="wall")


@pytest.mark.parametrize("value", [-1, 1.5, True, "1"])
def test_sequence_index_must_be_non_negative_int(value: Any) -> None:
    with pytest.raises(ValidationError):
        make_offline_event(sequence_index=value)


def test_sequence_index_zero_is_valid_and_optional() -> None:
    assert make_offline_event(sequence_index=0).sequence_index == 0
    assert make_offline_event().sequence_index is None


def test_ties_in_timestamp_are_ordered_by_sequence_index_not_by_ids() -> None:
    # same timestamp; the ids sort the other way round (x1 < x9, e1 < e9) from the source order
    first = rel("e9", 2.0, 0, exercise_id="x9")
    second = rel("e1", 2.0, 1, exercise_id="x1")
    validate_event_chronology([first, second])
    with pytest.raises(ChronologyError):
        validate_event_chronology([second, first])
    assert [e.event_id for e in sort_events([second, first])] == ["e9", "e1"]


def test_sequence_index_sorts_before_session_index() -> None:
    a = rel("a", 2.0, 0, session_index=2)
    b = rel("b", 2.0, 1, session_index=1)
    validate_event_chronology([a, b])
    assert event_sort_key(a) < event_sort_key(b)


def test_missing_sequence_index_sorts_before_present_one() -> None:
    none = rel("a", 2.0, None)
    zero = rel("b", 2.0, 0)
    validate_event_chronology([none, zero])
    with pytest.raises(ChronologyError):
        validate_event_chronology([zero, none])


def test_timestamp_still_decides_before_sequence_index() -> None:
    with pytest.raises(ChronologyError):
        validate_event_chronology([rel("a", 3.0, 0), rel("b", 2.0, 1)])


def test_duplicate_sequence_index_rejected() -> None:
    with pytest.raises(DuplicateEventError, match="sequence_index"):
        validate_event_chronology([rel("a", 1.0, 5), rel("b", 2.0, 5)])


def test_relative_event_json_round_trip() -> None:
    event = rel("a", 12.395, 3)
    again = StudentEvent.model_validate_json(event.model_dump_json())
    assert again == event
    assert again.timestamp == ANCHOR + timedelta(days=12.395)
