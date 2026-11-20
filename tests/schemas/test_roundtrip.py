"""JSON round trip, immutability and naive-datetime rejection for every contract."""

import json
from collections.abc import Callable
from typing import Any

import pytest
from pydantic import BaseModel, ValidationError

from tests.fixtures.factories import (
    at,
    make_attempt,
    make_branch,
    make_event,
    make_fork_point,
    make_lesson,
    make_model_run,
    make_offline_event,
    make_question,
    make_snapshot,
)

FACTORIES: dict[str, Callable[..., BaseModel]] = {
    "event": make_event,
    "offline_event": make_offline_event,
    "question": make_question,
    "attempt": make_attempt,
    "lesson": make_lesson,
    "snapshot": make_snapshot,
    "model_run": make_model_run,
    "branch": make_branch,
    "fork_point": make_fork_point,
}

# (factory name, override that makes one timestamp naive)
NAIVE_CASES: list[tuple[Callable[..., BaseModel], str]] = [
    (make_event, "timestamp"),
    (make_offline_event, "timestamp"),
    (make_lesson, "started_at"),
    (make_snapshot, "issued_at"),
    (make_model_run, "created_at"),
    (make_branch, "created_at"),
]


@pytest.mark.parametrize("name", FACTORIES)
def test_json_round_trip(name: str) -> None:
    model = FACTORIES[name]()
    data = model.model_dump(mode="json")
    text = json.dumps(data)  # must be plain JSON
    restored = type(model).model_validate(json.loads(text))
    assert restored == model
    assert restored.model_dump(mode="json") == data
    assert type(model).model_validate_json(model.model_dump_json()) == model


@pytest.mark.parametrize("name", FACTORIES)
def test_models_are_immutable(name: str) -> None:
    model = FACTORIES[name]()
    field = next(iter(type(model).model_fields))
    with pytest.raises(ValidationError):
        setattr(model, field, getattr(model, field))


@pytest.mark.parametrize("name", FACTORIES)
def test_unknown_fields_rejected_everywhere(name: str) -> None:
    model = FACTORIES[name]()
    with pytest.raises(ValidationError, match="Extra inputs"):
        type(model).model_validate({**model.model_dump(), "surprise": 1})


@pytest.mark.parametrize(("factory", "field"), NAIVE_CASES)
def test_naive_datetime_rejected_for_every_model(
    factory: Callable[..., BaseModel], field: str
) -> None:
    factory(**{field: at(120)})  # aware: fine (later than the snapshot cutoff)
    with pytest.raises(ValidationError):
        factory(**{field: at(120).replace(tzinfo=None)})
    with pytest.raises(ValidationError):
        factory(**{field: "2026-01-05T12:00:00"})


def test_timestamps_serialise_with_offset() -> None:
    data: dict[str, Any] = make_event().model_dump(mode="json")
    assert data["timestamp"].endswith(("Z", "+00:00"))


def test_enums_serialise_as_plain_strings() -> None:
    data = make_event(slot_type="review").model_dump(mode="json")
    assert data["source_actor"] == "human"
    assert data["slot_type"] == "review"
