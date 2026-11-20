"""StudentEvent: attribution, incomplete events, tags, metadata."""

from typing import Any

import pytest
from pydantic import ValidationError

from buildarticle.schemas import AttributionKind, SlotType, SourceActor
from tests.fixtures.factories import make_event, make_offline_event


def test_runtime_event_basics() -> None:
    event = make_event()
    assert event.attribution_kind is AttributionKind.RUNTIME_TARGET
    assert event.attributed_subject == "A"
    assert event.is_observed
    assert event.history_key == ("s1", "main")
    assert event.idempotency_key == ("main", "l1", "x1")
    assert event.source_actor is SourceActor.HUMAN


def test_offline_event_basics() -> None:
    event = make_offline_event()
    assert event.attribution_kind is AttributionKind.OFFLINE_TRAINING
    assert event.attributed_subject == "B"
    assert event.target_content is None
    assert event.offline_low_confidence is False
    assert event.lesson_id is None


# --- exactly one attribution -------------------------------------------------


def test_both_attributions_rejected() -> None:
    with pytest.raises(ValidationError, match="exactly one"):
        make_event(offline_training_subject="B", offline_low_confidence=False)


def test_no_attribution_rejected() -> None:
    with pytest.raises(ValidationError, match="exactly one"):
        make_event(target_content=None)


def test_target_content_must_be_in_all_tags() -> None:
    with pytest.raises(ValidationError, match="not in all_tags"):
        make_event(target_content="Z")


def test_offline_subject_must_be_in_all_tags() -> None:
    with pytest.raises(ValidationError, match="not in all_tags"):
        make_offline_event(offline_training_subject="Z")


def test_low_confidence_flag_required_only_for_offline() -> None:
    with pytest.raises(ValidationError, match="offline_low_confidence"):
        make_offline_event(offline_low_confidence=None)
    with pytest.raises(ValidationError, match="offline_low_confidence"):
        make_event(offline_low_confidence=True)
    assert make_offline_event(offline_low_confidence=True).offline_low_confidence is True


def test_offline_actor_and_provenance_rules() -> None:
    with pytest.raises(ValidationError, match="dataset"):
        make_offline_event(source_actor="human")
    with pytest.raises(ValidationError, match="dataset"):
        make_event(source_actor="dataset")
    with pytest.raises(ValidationError, match="provenance"):
        make_offline_event(provenance=None)


@pytest.mark.parametrize(
    "extra",
    [
        {"model_id": "classical_p_q"},
        {"model_id": "classical_p_q", "model_version": "1.0"},
        {"selection_policy_version": "v1"},
        {"prediction_snapshot_id": "snap1"},
        {"score_when_selected": 0.5},
        {"slot_type": "review"},
        {"day_index": 3},
    ],
)
def test_offline_record_cannot_carry_runtime_only_fields(extra: dict[str, Any]) -> None:
    with pytest.raises(ValidationError, match="runtime-only fields"):
        make_offline_event(**extra)


@pytest.mark.parametrize(
    "extra",
    [{"lesson_id": "l1"}, {"session_index": 2}, {"curriculum_version": "cur-1"}],
)
def test_offline_record_may_carry_data_derived_context(extra: dict[str, Any]) -> None:
    assert make_offline_event(**extra).is_observed


def test_runtime_event_requires_lesson_id() -> None:
    with pytest.raises(ValidationError, match="require lesson_id"):
        make_event(lesson_id=None)
    assert make_offline_event().lesson_id is None  # offline: optional


def test_offline_record_requires_response() -> None:
    with pytest.raises(ValidationError, match="response is required"):
        make_offline_event(response=None)


# --- tags --------------------------------------------------------------------


def test_multi_tag_order_preserved() -> None:
    event = make_event(all_tags=("C", "A", "B"), target_content="B")
    assert event.all_tags == ("C", "A", "B")


@pytest.mark.parametrize("tags", [(), ("A", "A"), ("A", "B", "A")])
def test_all_tags_non_empty_and_unique(tags: tuple[str, ...]) -> None:
    with pytest.raises(ValidationError):
        make_event(all_tags=tags)


def test_tags_must_be_valid_ids() -> None:
    with pytest.raises(ValidationError):
        make_event(all_tags=("A", "not valid"))


# --- incomplete (pre-response) events ----------------------------------------


def test_pre_response_event_is_allowed_and_not_observed() -> None:
    event = make_event(response=None, duration_seconds=None)
    assert not event.is_observed
    assert event.response is None
    assert event.duration_seconds is None


def test_pre_response_defaults_are_none_not_invented() -> None:
    event = make_event(response=None, duration_seconds=None)
    assert event.model_dump()["response"] is None


def test_incomplete_event_cannot_carry_duration() -> None:
    with pytest.raises(ValidationError, match="incomplete"):
        make_event(response=None, duration_seconds=2.0)


def test_observed_event_may_omit_duration() -> None:
    assert make_event(duration_seconds=None).is_observed


@pytest.mark.parametrize("value", [-0.1, float("nan"), float("inf"), True, "3"])
def test_duration_must_be_finite_non_negative_number(value: Any) -> None:
    with pytest.raises(ValidationError):
        make_event(duration_seconds=value)


def test_zero_duration_allowed() -> None:
    assert make_event(duration_seconds=0).duration_seconds == 0


# --- optional log metadata ---------------------------------------------------


def test_optional_metadata_round_trips() -> None:
    event = make_event(
        day_index=3,
        session_index=2,
        slot_type="introduction",
        model_id="classical_p_q",
        model_version="0.0.0-unversioned",
        curriculum_version="cur-1",
        selection_policy_version="q-1",
        prediction_snapshot_id="snap1",
        score_when_selected=0.25,
        rng_seed=7,
        taxonomy_version="tax-0",
        clock_kind="virtual",
    )
    assert event.slot_type is SlotType.INTRODUCTION
    assert event.clock_kind == "virtual"
    assert event.score_when_selected == 0.25


@pytest.mark.parametrize(
    "overrides",
    [
        {"day_index": 0},
        {"session_index": 0},
        {"rng_seed": -1},
        {"score_when_selected": 1.5},
        {"score_when_selected": float("nan")},
        {"score_when_selected": True},
        {"slot_type": "diagnostic"},
        {"clock_kind": "wall"},
        {"model_version": "1.0"},  # model_version requires model_id
    ],
)
def test_invalid_metadata_rejected(overrides: dict[str, Any]) -> None:
    with pytest.raises(ValidationError):
        make_event(**overrides)


def test_provenance_requires_dataset_name() -> None:
    with pytest.raises(ValidationError):
        make_offline_event(provenance={"dataset": "  "})
