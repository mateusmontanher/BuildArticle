"""PredictionSnapshot: no outcome fields, temporal rules, future-information guard."""

from typing import Any

import pytest
from pydantic import ValidationError

from buildarticle.schemas import (
    FutureInformationError,
    HistoryIntegrityError,
    PredictionSnapshot,
    assert_no_future_information,
)
from tests.fixtures.factories import at, make_event, make_snapshot

OUTCOME_LIKE_FIELDS = [
    "response",
    "y",
    "y_true",
    "outcome",
    "label",
    "error",
    "correct",
    "future_events",
    "future_outcomes",
    "observed_response",
    "observed_y",
    "observed_events",
    "history",
    "events",
    "duration_seconds",
    "features",
]


def test_valid_snapshot() -> None:
    snapshot = make_snapshot()
    assert snapshot.branch_id == "main"
    assert snapshot.inference.valid_output is True
    assert snapshot.history_cutoff is not None and snapshot.history_cutoff < snapshot.issued_at


@pytest.mark.parametrize("name", OUTCOME_LIKE_FIELDS)
def test_outcome_like_fields_cannot_be_smuggled_in(name: str) -> None:
    with pytest.raises(ValidationError, match="Extra inputs"):
        make_snapshot(**{name: 1})


def test_snapshot_declares_no_outcome_like_field() -> None:
    assert not set(PredictionSnapshot.model_fields) & set(OUTCOME_LIKE_FIELDS)


def test_snapshot_is_frozen() -> None:
    with pytest.raises(ValidationError):
        make_snapshot().score = 0.9  # type: ignore[misc]


def test_snapshot_is_bound_to_one_model_run() -> None:
    assert make_snapshot(model_run_id="run-a").model_run_id == "run-a"
    with pytest.raises(ValidationError):
        make_snapshot(model_run_id=None)
    with pytest.raises(ValidationError):
        make_snapshot(model_run_id=("a", "b"))


@pytest.mark.parametrize("score", [0, 0.0, 0.5, 1, 1.0])
def test_valid_scores(score: float) -> None:
    assert make_snapshot(score=score).score == score


@pytest.mark.parametrize(
    "score", [-0.001, 1.001, float("nan"), float("inf"), float("-inf"), True, "0.5", None]
)
def test_invalid_scores(score: Any) -> None:
    with pytest.raises(ValidationError):
        make_snapshot(score=score)


def test_cutoff_must_be_strictly_before_issue_time() -> None:
    with pytest.raises(ValidationError, match="strictly earlier"):
        make_snapshot(history_cutoff=at(60))  # equal to issued_at
    with pytest.raises(ValidationError, match="strictly earlier"):
        make_snapshot(history_cutoff=at(61))
    assert make_snapshot(history_cutoff=at(59.999)).history_cutoff == at(59.999)


def test_cutoff_none_iff_no_prior_history() -> None:
    empty = make_snapshot(history_cutoff=None, n_prior_observations=0, n_prior_total_student=0)
    assert empty.history_cutoff is None
    with pytest.raises(ValidationError, match="history_cutoff"):
        make_snapshot(history_cutoff=None)  # has prior history
    with pytest.raises(ValidationError, match="history_cutoff"):
        make_snapshot(n_prior_observations=0, n_prior_total_student=0)  # cutoff but no history


def test_student_with_history_on_other_subjects_only() -> None:
    snapshot = make_snapshot(n_prior_observations=0, n_prior_total_student=7)
    assert snapshot.history_cutoff is not None


def test_prior_counts() -> None:
    with pytest.raises(ValidationError, match="n_prior_total_student"):
        make_snapshot(n_prior_observations=6, n_prior_total_student=5)
    for bad in (-1, 1.5, True):
        with pytest.raises(ValidationError):
            make_snapshot(n_prior_observations=bad)


def test_subject_must_be_eligible() -> None:
    with pytest.raises(ValidationError, match="eligible_subjects"):
        make_snapshot(subject="Z")
    with pytest.raises(ValidationError):
        make_snapshot(eligible_subjects=())
    with pytest.raises(ValidationError):
        make_snapshot(eligible_subjects=("A", "A"))


def test_snapshot_timestamps_must_be_aware() -> None:
    with pytest.raises(ValidationError):
        make_snapshot(issued_at="2026-01-05T13:00:00")
    with pytest.raises(ValidationError):
        make_snapshot(history_cutoff="2026-01-05T12:30:00")


def test_inference_metadata() -> None:
    snapshot = make_snapshot(
        inference={"latency_ms": 12.5, "input_tokens": 100, "valid_output": False}
    )
    assert snapshot.inference.valid_output is False
    for bad in ({"latency_ms": -1}, {"input_tokens": -1}, {"unknown": 1}):
        with pytest.raises(ValidationError):
            make_snapshot(inference=bad)


# --- assert_no_future_information -------------------------------------------


def past(event_id: str, minute: float, **kw: Any) -> Any:
    kw.setdefault("lesson_id", f"l-{event_id}")
    kw.setdefault("exercise_id", f"x-{event_id}")
    return make_event(event_id=event_id, timestamp=at(minute), **kw)


def test_clean_history_passes() -> None:
    assert_no_future_information(make_snapshot(), [past("a", 0), past("b", 30)])


def test_empty_history_passes_for_empty_snapshot() -> None:
    snapshot = make_snapshot(history_cutoff=None, n_prior_observations=0, n_prior_total_student=0)
    assert_no_future_information(snapshot, [])


def test_events_with_no_cutoff_rejected() -> None:
    snapshot = make_snapshot(history_cutoff=None, n_prior_observations=0, n_prior_total_student=0)
    with pytest.raises(FutureInformationError):
        assert_no_future_information(snapshot, [past("a", 0)])


def test_event_after_cutoff_rejected() -> None:
    with pytest.raises(FutureInformationError, match="history_cutoff"):
        assert_no_future_information(make_snapshot(), [past("a", 0), past("b", 31)])


def test_event_after_issue_time_rejected() -> None:
    with pytest.raises(FutureInformationError):
        assert_no_future_information(make_snapshot(), [past("a", 0), past("b", 90)])


def test_event_exactly_at_issue_time_rejected_by_the_strict_issue_time_check() -> None:
    snapshot = make_snapshot()  # cutoff T0+30 < issued_at T0+60
    assert snapshot.history_cutoff is not None and snapshot.history_cutoff < snapshot.issued_at
    # The message identifies which rule fired: the strict issued_at check, not the cutoff check.
    with pytest.raises(FutureInformationError, match="strictly earlier than issued_at"):
        assert_no_future_information(snapshot, [past("a", 60)])
    # Just before the issue time is rejected by the cutoff check instead (cutoff is earlier).
    with pytest.raises(FutureInformationError, match="later than history_cutoff"):
        assert_no_future_information(snapshot, [past("b", 59.999)])


def test_event_from_another_student_or_branch_rejected() -> None:
    with pytest.raises(FutureInformationError, match="another history"):
        assert_no_future_information(make_snapshot(), [past("a", 0, student_id="s2")])
    with pytest.raises(FutureInformationError, match="another history"):
        assert_no_future_information(make_snapshot(), [past("a", 0, branch_id="fork-1")])


def test_own_target_attempt_rejected() -> None:
    own = past("a", 10, lesson_id="l1", exercise_id="x9")
    with pytest.raises(FutureInformationError, match="own target"):
        assert_no_future_information(make_snapshot(), [own])


def test_same_exercise_in_an_earlier_lesson_is_allowed() -> None:
    earlier = past("a", 10, lesson_id="l0", exercise_id="x9")
    assert_no_future_information(make_snapshot(), [earlier])


def test_pre_response_event_rejected_as_history() -> None:
    pending = past("a", 10, response=None, duration_seconds=None)
    with pytest.raises(HistoryIntegrityError):
        assert_no_future_information(make_snapshot(), [pending])


def test_mixed_or_unordered_history_rejected() -> None:
    with pytest.raises(HistoryIntegrityError):
        assert_no_future_information(make_snapshot(), [past("a", 20), past("b", 10)])
