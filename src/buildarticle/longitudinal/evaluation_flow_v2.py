"""In-memory prequential evaluation; never reads or overwrites an LP1 run.

Call once per sealed prediction anchor. Callers must persist the returned evidence
and freeze baseline strengths and the evaluation population before a pilot.
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from buildarticle.longitudinal.contracts import HistoricalEvent
from buildarticle.longitudinal.evaluation_v2 import concordance, prequential_baselines


@dataclass(frozen=True, slots=True)
class AnchorEvaluation:
    models: Mapping[str, Mapping[str, float | int | None]]
    baselines: Mapping[str, Mapping[str, float]]


def evaluate_anchor(
    *,
    history: Sequence[HistoricalEvent],
    subjects: Sequence[str],
    outcomes: Mapping[str, Sequence[int | None]],
    scores: Mapping[str, Mapping[str, float]],
    probabilities: Mapping[str, Mapping[str, float]],
    trajectory_id: str,
    prediction_t_seconds: int,
    prediction_lesson_index: int,
    prior: float,
    frequency_strength: float,
) -> AnchorEvaluation:
    """Evaluate comparable subjects only; missing scores fail rather than hide coverage.

    ``probabilities`` contains only models whose scores have probability semantics.
    Evaluation outcomes are separate from the historical prefix and are never used
    to construct baselines. Probability clipping for log loss is fixed at 1e-6.
    """
    if not set(outcomes) <= set(subjects):
        raise ValueError("outcome subject outside eligible population")
    if not set(probabilities) <= set(scores):
        raise ValueError("probability model missing ranking scores")
    baseline = prequential_baselines(
        history,
        subjects,
        trajectory_id=trajectory_id,
        prediction_t_seconds=prediction_t_seconds,
        prediction_lesson_index=prediction_lesson_index,
        prior=prior,
        frequency_strength=frequency_strength,
    )
    base = {
        "null": baseline.null,
        "prevalence": baseline.prevalence,
        "frequency": baseline.frequency,
        "alpha": baseline.alpha,
    }
    all_scores = dict(scores)
    if set(all_scores) & set(base):
        raise ValueError("model name collides with baseline")
    all_scores.update(base)
    all_probabilities = dict(probabilities)
    all_probabilities.update({k: v for k, v in base.items() if k != "null"})
    results: dict[str, Mapping[str, float | int | None]] = {}
    for name, prediction in all_scores.items():
        c = concordance(outcomes, prediction)
        losses: list[float] = []
        briers: list[float] = []
        if name in all_probabilities:
            probs = all_probabilities[name]
            for subject, values in outcomes.items():
                valid = [y for y in values if y is not None]
                if not valid:
                    continue
                p = probs.get(subject)
                if p is None or not math.isfinite(p) or not 0 <= p <= 1:
                    raise ValueError("missing or invalid probability")
                clipped = min(1 - 1e-6, max(1e-6, p))
                for y in valid:
                    losses.append(-math.log(clipped if y else 1 - clipped))
                    briers.append((p - y) ** 2)
        results[name] = {
            "credit": c.credit,
            "pairs": c.pairs,
            "concordance": c.value,
            "prediction_ties": c.prediction_ties,
            "observed_ties": c.observed_ties,
            "outcomes": sum(y is not None for values in outcomes.values() for y in values),
            "probability_outcomes": len(losses),
            "log_loss": math.fsum(losses) / len(losses) if losses else None,
            "brier": math.fsum(briers) / len(briers) if briers else None,
        }
    return AnchorEvaluation(results, base)
