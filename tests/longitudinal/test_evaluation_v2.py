"""Independent examples for LP-R evaluation primitives."""

from dataclasses import replace
from typing import Literal, TypedDict

import pytest

from buildarticle.longitudinal.contracts import HistoricalEvent
from buildarticle.longitudinal.evaluation_v2 import (
    TrajectoryConcordance,
    aggregate_concordance,
    concordance,
    emitted_ranking_scores,
    prequential_baselines,
)


def event(subject: str, y: int | None, day: int = 1) -> HistoricalEvent:
    status: Literal["CORRECT", "INCORRECT", "NOT_ASSESSABLE"] = (
        "CORRECT" if y == 0 else "INCORRECT" if y == 1 else "NOT_ASSESSABLE"
    )
    return HistoricalEvent(
        event_id=f"{subject}-{day}",
        trajectory_id="t",
        lesson_id=f"l{day}",
        day=day,
        position=1,
        t_seconds=day * 100,
        target_subject=subject,
        all_tags=(subject, "co"),
        exercise_id="x",
        y=y,
        outcome_status=status,
        duration_s=10.0,
    )


def test_ties_observed_missing_and_prediction() -> None:
    result = concordance(
        {"a": [1, 1], "b": [0, 0], "c": [0, 0], "d": [None]}, {"a": 0.5, "b": 0.5, "c": 0.8}
    )
    assert (result.credit, result.pairs, result.prediction_ties, result.observed_ties) == (
        0.5,
        2,
        1,
        1,
    )
    assert result.value == 0.25
    assert concordance({"a": [1], "b": [1]}, {"a": 1, "b": 0}).value is None
    with pytest.raises(ValueError):
        concordance({"a": [1]}, {"a": float("nan")})
    assert emitted_ranking_scores(["b", "a"], ["a", "b"]) == {"b": 0, "a": -1}
    with pytest.raises(ValueError):
        emitted_ranking_scores(["a", "a"], ["a", "b"])


class BaselineKwargs(TypedDict):
    trajectory_id: str
    prediction_t_seconds: int
    prediction_lesson_index: int
    prior: float
    frequency_strength: float


def test_baselines_are_target_only_and_reject_future() -> None:
    history = [
        event("a", 1),
        replace(event("a", 0), event_id="a-1-second", t_seconds=101),
        event("b", None),
    ]
    kw: BaselineKwargs = dict(
        trajectory_id="t",
        prediction_t_seconds=200,
        prediction_lesson_index=2,
        prior=0.1,
        frequency_strength=2.0,
    )
    result = prequential_baselines(history, ["a", "b", "co"], **kw)
    assert result.null == {"a": 0, "b": 0, "co": 0}
    assert result.prevalence["a"] == 0.5
    assert result.frequency["a"] == 0.5
    assert result.frequency["co"] == 0.5
    assert result.alpha["a"] == pytest.approx(2 / 12)
    assert result.alpha["co"] == pytest.approx(0.1)
    assert prequential_baselines([], ["a"], **kw).prevalence["a"] == 0.5
    with pytest.raises(ValueError):
        prequential_baselines([replace(history[0], day=2)], ["a"], **kw)
    with pytest.raises(ValueError):
        prequential_baselines([replace(history[0], t_seconds=200)], ["a"], **kw)
    with pytest.raises(ValueError, match="duplicate"):
        prequential_baselines([history[0], history[0]], ["a"], **kw)


def test_individual_macro_and_micro_with_unequal_support() -> None:
    rows = [
        TrajectoryConcordance("A", "a1", 1, 2),
        TrajectoryConcordance("A", "a2", 1, 1),
        TrajectoryConcordance("D", "d1", 0, 7),
        TrajectoryConcordance("E", "e1", 0, 0),
    ]
    result = aggregate_concordance(rows)
    assert result["profile_macro"] == {"A": 0.75, "D": 0.0, "E": None}
    assert result["macro"] == 0.375
    assert result["micro"] == 0.2
    assert result["unsupported_profiles"] == ["E"]
    with pytest.raises(ValueError):
        aggregate_concordance([rows[0], rows[0]])
