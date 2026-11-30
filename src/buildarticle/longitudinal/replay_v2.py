"""Causal, two-phase replay for a single sealed public anchor.

Predictors receive only a truncated public snapshot. Evaluation is a separate
operation and must be invoked after predictions are sealed. This module does not
load trajectories, call providers itself, or persist artifacts.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass
from math import isfinite

from buildarticle.longitudinal.calendar_v2 import LessonTime
from buildarticle.longitudinal.contracts import (
    HistorySnapshot,
    PredictionRecord,
    PredictorAdapter,
    fingerprint,
)
from buildarticle.longitudinal.evaluation_flow_v2 import AnchorEvaluation, evaluate_anchor
from buildarticle.longitudinal.history_windows import window_at_lesson


@dataclass(frozen=True, slots=True)
class SealedReplay:
    snapshot: HistorySnapshot
    window_days: int | None
    window_id: str
    member_event_ids: tuple[str, ...]
    predictions: tuple[PredictionRecord, ...]
    seal: str


def _seal(
    snapshot: HistorySnapshot, window_id: str, predictions: Sequence[PredictionRecord]
) -> str:
    return fingerprint(
        {
            "snapshot": snapshot.snapshot_id,
            "window": window_id,
            "predictions": [asdict(p) for p in predictions],
        }
    )


def predict_anchor(
    prefix: HistorySnapshot,
    anchor: LessonTime,
    *,
    days: int | None,
    adapters: Sequence[PredictorAdapter],
    parallel: bool = False,
) -> SealedReplay:
    """Run independent adapters on the same bounded, causally validated prefix."""
    window = window_at_lesson(prefix, anchor=anchor, days=days)
    if not adapters or len({adapter.model_key for adapter in adapters}) != len(adapters):
        raise ValueError("adapters must have distinct model keys")
    if parallel:
        with ThreadPoolExecutor(max_workers=len(adapters)) as executor:
            records = list(executor.map(lambda adapter: adapter.predict(window.snapshot), adapters))
    else:
        records = [adapter.predict(window.snapshot) for adapter in adapters]
    for adapter, record in zip(adapters, records, strict=True):
        if (
            record.model_key != adapter.model_key
            or record.snapshot_id != window.snapshot.snapshot_id
            or record.trajectory_id != prefix.trajectory_id
            or record.day != anchor.lesson_index
            or record.eligible_subject_ids != prefix.eligible_subject_ids
        ):
            raise ValueError("prediction does not match its adapter and anchor")
    predictions = tuple(records)
    return SealedReplay(
        window.snapshot,
        days,
        window.window_id,
        window.member_event_ids,
        predictions,
        _seal(window.snapshot, window.window_id, predictions),
    )


def evaluate_sealed(
    replay: SealedReplay,
    outcomes: Mapping[str, Sequence[int | None]],
    *,
    prior: float,
    frequency_strength: float,
) -> AnchorEvaluation:
    """Evaluate a sealed prediction set; fail closed on missing or changed predictions."""
    if replay.seal != _seal(replay.snapshot, replay.window_id, replay.predictions):
        raise ValueError("prediction seal mismatch")
    scores: dict[str, Mapping[str, float]] = {}
    probabilities: dict[str, Mapping[str, float]] = {}
    for record in replay.predictions:
        if record.status != "OK":
            raise ValueError("failed predictions cannot be evaluated as complete coverage")
        if record.score_semantics == "NONE":
            raise ValueError("ranking origin cannot be verified by this contract")
        elif record.raw_scores is not None:
            if set(record.raw_scores) != set(record.eligible_subject_ids) or not all(
                isfinite(v) for v in record.raw_scores.values()
            ):
                raise ValueError("raw scores must cover all eligible subjects and be finite")
            scores[record.model_key] = record.raw_scores
        else:
            raise ValueError("ordinal or probabilistic predictions require raw scores")
        if record.score_semantics == "PROBABILITY":
            if record.risk_by_subject is None:
                raise ValueError("probability prediction missing probabilities")
            if set(record.risk_by_subject) != set(record.eligible_subject_ids):
                raise ValueError("probabilities must cover all eligible subjects")
            probabilities[record.model_key] = record.risk_by_subject
    return evaluate_anchor(
        history=replay.snapshot.events,
        subjects=replay.snapshot.eligible_subject_ids,
        outcomes=outcomes,
        scores=scores,
        probabilities=probabilities,
        trajectory_id=replay.snapshot.trajectory_id,
        prediction_t_seconds=replay.snapshot.prediction_t_seconds,
        prediction_lesson_index=replay.snapshot.as_of_day,
        prior=prior,
        frequency_strength=frequency_strength,
    )
