"""Thin wrappers around the frozen ``scientific_v2`` metrics that accept FSE records.

No metric is re-implemented here. The wrappers only (a) join predictions and outcomes exactly, and
(b) expand each subject-lesson into the exercise rows that ``scientific_v2`` consumes.

Join rule: for one model, every (trajectory, lesson, subject) key must appear exactly once in the
predictions and exactly once in the outcomes. Missing or extra rows raise ``ValueError``, so
coverage
gaps can never be absorbed silently.

Expansion rule: a subject-lesson with ``count`` assessable exercises and ``errors`` errors becomes
``errors`` rows with y = 1 and ``count - errors`` rows with y = 0 (the mean of the rows is the
observed
rate). A subject-lesson with ``count == 0`` becomes one row with y = None (not observed on that
lesson).

Tie rule and population are those of ``scientific_v2``: observed ties are excluded, prediction ties
earn 0.5, and the population of each lesson is the set of subjects observed on it. Top-K ties
receive
the expected credit under uniform tie-breaking. Subject IDs never break ties.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from buildarticle.fse.stats.milestones import MilestoneSpec, axis_value
from buildarticle.fse.stats.records import PROFILE_OF_CELL, OutcomeRecord, PredictionRecord
from buildarticle.longitudinal import scientific_v2 as s2


def _join(
    predictions: Sequence[PredictionRecord], outcomes: Sequence[OutcomeRecord], model_key: str
) -> list[tuple[PredictionRecord, OutcomeRecord]]:
    preds: dict[tuple[str, int, str], PredictionRecord] = {}
    for p in predictions:
        if p.model_key != model_key:
            continue
        if p.key in preds:
            raise ValueError(f"duplicate prediction for {model_key} at {p.key}")
        preds[p.key] = p
    outs: dict[tuple[str, int, str], OutcomeRecord] = {}
    for o in outcomes:
        if o.key in outs:
            raise ValueError(f"duplicate outcome at {o.key}")
        outs[o.key] = o
    if preds.keys() != outs.keys():
        only_pred = sorted(preds.keys() - outs.keys())[:3]
        only_out = sorted(outs.keys() - preds.keys())[:3]
        raise ValueError(
            f"prediction/outcome keys differ for {model_key}: "
            f"only predictions {only_pred}, only outcomes {only_out}"
        )
    joined: list[tuple[PredictionRecord, OutcomeRecord]] = []
    for key in sorted(outs):
        p, o = preds[key], outs[key]
        if p.elapsed_day != o.elapsed_day:
            raise ValueError(f"elapsed_day differs between prediction and outcome at {key}")
        joined.append((p, o))
    return joined


def expand_to_scored_rows(
    predictions: Sequence[PredictionRecord], outcomes: Sequence[OutcomeRecord], *, model_key: str
) -> list[s2.ScoredOutcome]:
    """Exercise-level ``ScoredOutcome`` rows of one model, as consumed by ``scientific_v2``."""
    rows: list[s2.ScoredOutcome] = []
    for p, o in _join(predictions, outcomes, model_key):
        ys: list[int | None] = (
            [None] if o.count == 0 else [*([1] * o.errors), *([0] * (o.count - o.errors))]
        )
        profile = PROFILE_OF_CELL[p.cell]
        for y in ys:
            rows.append(
                s2.ScoredOutcome(
                    trajectory_id=p.trajectory_id,
                    profile_id=profile,
                    model_key=model_key,
                    lesson_index=p.lesson_index,
                    elapsed_day=p.elapsed_day,
                    subject_id=p.subject_id,
                    score=p.score,
                    probability=p.probability,
                    y=y,
                )
            )
    return rows


def day_concordances(
    predictions: Sequence[PredictionRecord], outcomes: Sequence[OutcomeRecord], *, model_key: str
) -> list[s2.DayConcordance]:
    """Tie-aware subject-day concordance per trajectory-lesson
    (``scientific_v2.day_concordances``)."""
    return s2.day_concordances(expand_to_scored_rows(predictions, outcomes, model_key=model_key))


def filter_day_concordances(
    days: Sequence[s2.DayConcordance], spec: MilestoneSpec
) -> list[s2.DayConcordance]:
    """Keep the trajectory-lessons that belong to the milestone on its axis."""
    return [
        d
        for d in days
        if spec.contains(
            axis_value(spec.axis, lesson_index=d.lesson_index, elapsed_day=d.elapsed_day)
        )
    ]


def filter_rows(rows: Sequence[s2.ScoredOutcome], spec: MilestoneSpec) -> list[s2.ScoredOutcome]:
    """Keep the exercise rows that belong to the milestone on its axis."""
    return [
        r
        for r in rows
        if spec.contains(
            axis_value(spec.axis, lesson_index=r.lesson_index, elapsed_day=r.elapsed_day)
        )
    ]


def secondary_metrics(rows: Sequence[s2.ScoredOutcome], *, k: int = s2.DEFAULT_K) -> dict[str, Any]:
    """Secondary metrics of ``scientific_v2`` on one model's exercise rows.

    Returns within-day AUC, day-averaged Kendall tau-b and Spearman rho, Precision@K and Recall@K,
    and the probabilistic block (log loss, Brier, calibration, ECE). The probabilistic block is
    ``NOT_APPLICABLE`` for models without probabilities, as ``scientific_v2`` reports it.
    """
    return {
        "within_day_auc": s2.within_day_auc(list(rows)),
        "rank_correlations": s2.rank_correlations(list(rows)),
        "precision_recall_at_k": s2.precision_recall_at_k(list(rows), k=k),
        "probabilistic": s2.probabilistic_metrics(list(rows)),
    }
