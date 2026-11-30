import pytest

from buildarticle.longitudinal.evaluation_flow_v2 import evaluate_anchor


def test_anchor_evaluates_ties_and_probability_semantics() -> None:
    result = evaluate_anchor(
        history=[],
        subjects=["a", "b"],
        outcomes={"a": [1, 1], "b": [0, 0]},
        scores={"ordinal": {"a": 0.5, "b": 0.5}, "prob": {"a": 0.8, "b": 0.2}},
        probabilities={"prob": {"a": 0.8, "b": 0.2}},
        trajectory_id="t",
        prediction_t_seconds=100,
        prediction_lesson_index=1,
        prior=0.1,
        frequency_strength=2,
    )
    assert result.models["ordinal"]["concordance"] == 0.5
    assert result.models["ordinal"]["log_loss"] is None
    assert result.models["ordinal"]["outcomes"] == 4
    assert result.models["ordinal"]["probability_outcomes"] == 0
    assert result.models["null"]["outcomes"] == 4
    assert result.models["prob"]["probability_outcomes"] == 4
    assert result.models["prob"]["concordance"] == 1
    assert result.models["prob"]["brier"] == pytest.approx(0.04)
    assert result.models["prevalence"]["concordance"] == 0.5


def test_anchor_rejects_incomplete_prediction() -> None:
    with pytest.raises(ValueError):
        evaluate_anchor(
            history=[],
            subjects=["a", "b"],
            outcomes={"a": [1], "b": [0]},
            scores={"m": {"a": 1}},
            probabilities={},
            trajectory_id="t",
            prediction_t_seconds=100,
            prediction_lesson_index=1,
            prior=0.1,
            frequency_strength=2,
        )
