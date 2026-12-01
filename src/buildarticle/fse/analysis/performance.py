"""Analysis A: anchor validity, coverage, the common intersection and per-model metrics.

Anchor = (trajectory, lesson). The population of every metric is the lesson's four target subjects
(the subjects with outcomes); predictions for other eligible subjects are not scored.

A model's anchor is VALID only when every target subject has a finite score and, for a
probabilistic model, a valid probability in [0, 1]. Otherwise the anchor is a failure with the
first applicable reason (MISSING, INCOMPLETE, INVALID_SCORE, INVALID_PROBABILITY). Expected anchors
without committed outcomes are NO_OUTCOMES and can never be scored.

Coverage = valid anchors / expected anchors (design lesson counts). Primary comparisons use the
common intersection of anchors valid for EVERY model present, so no model is rewarded for a
missing prediction; per-model values on its own valid anchors are reported beside them, labelled
``own_coverage``.
"""

from __future__ import annotations

import math
from collections import Counter, defaultdict
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Final

from buildarticle.fse import contracts as c
from buildarticle.fse.analysis.inputs import PROBABILISTIC_MODELS, Exposure, PredRow
from buildarticle.fse.stats import aggregate, metrics, reduced
from buildarticle.fse.stats.records import OutcomeRecord, PredictionRecord
from buildarticle.longitudinal import scientific_v2 as s2

VALID: Final = "VALID"
MISSING: Final = "MISSING"
INCOMPLETE: Final = "INCOMPLETE"
INVALID_SCORE: Final = "INVALID_SCORE"
INVALID_PROBABILITY: Final = "INVALID_PROBABILITY"
NO_OUTCOMES: Final = "NO_OUTCOMES"

Anchor = tuple[str, int]


@dataclass(frozen=True, slots=True)
class AnchorPrediction:
    status: str
    scores: Mapping[str, float]
    probabilities: Mapping[str, float] | None


def outcome_records(
    exposures: Sequence[Exposure], *, source: str = "observed"
) -> dict[tuple[str, int, str], OutcomeRecord]:
    """One OutcomeRecord per subject-lesson from the observed (default) or intended outcomes."""
    groups: dict[tuple[str, int, str], list[Exposure]] = defaultdict(list)
    for e in exposures:
        groups[(e.trajectory_id, e.lesson_index, e.subject_id)].append(e)
    out: dict[tuple[str, int, str], OutcomeRecord] = {}
    for key, members in sorted(groups.items()):
        if source == "observed":
            ys = [e.observed_y for e in members if e.observed_y is not None]
        elif source == "intended":
            ys = [e.intended_y for e in members]
        else:
            raise ValueError(f"unknown outcome source {source!r}")
        out[key] = OutcomeRecord(
            trajectory_id=key[0],
            lesson_index=key[1],
            elapsed_day=members[0].elapsed_day,
            subject_id=key[2],
            errors=sum(ys),
            count=len(ys),
        )
    return out


def index_predictions(
    rows: Sequence[PredRow],
    *,
    targets: Mapping[Anchor, tuple[str, ...]],
    lesson_days: Mapping[Anchor, int],
    expected: Mapping[Anchor, bool],
    models: Sequence[str],
) -> tuple[dict[str, dict[Anchor, AnchorPrediction]], dict[str, Any]]:
    """Validity of every expected anchor for every model; raises on contradictory inputs."""
    grouped: dict[tuple[str, str, int], dict[str, PredRow]] = defaultdict(dict)
    qa: dict[str, Any] = {
        "rows_for_unknown_anchors": 0,
        "rows_for_non_target_subjects": 0,
        "score_probability_mismatches": 0,
        "probability_ignored_non_probabilistic": Counter(),
    }
    for r in rows:
        if r.model not in models:
            continue
        anchor = (r.trajectory_id, r.lesson_index)
        if anchor not in lesson_days:
            qa["rows_for_unknown_anchors"] += 1
            continue
        if r.elapsed_day is not None and r.elapsed_day != lesson_days[anchor]:
            raise ValueError(
                f"{r.model} {anchor}: elapsed_day {r.elapsed_day} differs from the lesson record"
            )
        slot = grouped[(r.model, *anchor)]
        if r.subject_id in slot:
            raise ValueError(f"duplicate prediction {r.model} {anchor} {r.subject_id}")
        slot[r.subject_id] = r
    index: dict[str, dict[Anchor, AnchorPrediction]] = {}
    for model in models:
        per: dict[Anchor, AnchorPrediction] = {}
        for anchor in sorted(expected):
            if anchor not in targets:
                per[anchor] = AnchorPrediction(NO_OUTCOMES, {}, None)
                continue
            slot = grouped.get((model, *anchor), {})
            qa["rows_for_non_target_subjects"] += sum(1 for s in slot if s not in targets[anchor])
            per[anchor] = _validate_anchor(model, targets[anchor], slot, qa)
        index[model] = per
    qa["probability_ignored_non_probabilistic"] = dict(
        sorted(qa["probability_ignored_non_probabilistic"].items())
    )
    return index, qa


def _validate_anchor(
    model: str, subjects: Sequence[str], slot: Mapping[str, PredRow], qa: dict[str, Any]
) -> AnchorPrediction:
    if not slot:
        return AnchorPrediction(MISSING, {}, None)
    if any(s not in slot for s in subjects):
        return AnchorPrediction(INCOMPLETE, {}, None)
    scores: dict[str, float] = {}
    for s in subjects:
        score = slot[s].score
        if score is None or not math.isfinite(score):
            return AnchorPrediction(INVALID_SCORE, {}, None)
        scores[s] = score
    if model not in PROBABILISTIC_MODELS:
        if any(slot[s].probability is not None or slot[s].probability_valid for s in subjects):
            qa["probability_ignored_non_probabilistic"][model] += 1
        return AnchorPrediction(VALID, scores, None)
    probs: dict[str, float] = {}
    for s in subjects:
        p = slot[s].probability
        if not slot[s].probability_valid or p is None or not math.isfinite(p) or not 0 <= p <= 1:
            return AnchorPrediction(INVALID_PROBABILITY, {}, None)
        if p != scores[s]:
            qa["score_probability_mismatches"] += 1
        probs[s] = p
    return AnchorPrediction(VALID, scores, probs)


def valid_anchors(index: Mapping[Anchor, AnchorPrediction]) -> list[Anchor]:
    return sorted(a for a, p in index.items() if p.status == VALID)


def common_intersection(
    index: Mapping[str, Mapping[Anchor, AnchorPrediction]], models: Sequence[str]
) -> list[Anchor]:
    if not models:
        return []
    sets = [set(valid_anchors(index[m])) for m in models]
    return sorted(set.intersection(*sets))


def build_records(
    model: str,
    anchors: Sequence[Anchor],
    index: Mapping[Anchor, AnchorPrediction],
    outcomes: Mapping[tuple[str, int, str], OutcomeRecord],
    targets: Mapping[Anchor, tuple[str, ...]],
) -> tuple[list[PredictionRecord], list[OutcomeRecord]]:
    """Frozen-schema records of one model restricted to ``anchors`` (all must be VALID)."""
    preds: list[PredictionRecord] = []
    outs: list[OutcomeRecord] = []
    for anchor in anchors:
        ap = index[anchor]
        if ap.status != VALID:
            raise ValueError(f"{model} {anchor} is not a valid anchor")
        for s in targets[anchor]:
            o = outcomes[(anchor[0], anchor[1], s)]
            outs.append(o)
            preds.append(
                PredictionRecord(
                    trajectory_id=anchor[0],
                    lesson_index=anchor[1],
                    elapsed_day=o.elapsed_day,
                    subject_id=s,
                    model_key=model,
                    score=float(ap.scores[s]),
                    probability=None if ap.probabilities is None else ap.probabilities[s],
                    cost=None,
                    cost_basis="NOT_APPLICABLE",
                    latency_s=None,
                )
            )
    return preds, outs


def macro_micro(
    days: Sequence[s2.DayConcordance], spec: Any, trajectories: Sequence[str], complete: bool
) -> tuple[dict[str, aggregate.TrajectoryAggregate], aggregate.MacroMicro]:
    """Trajectory aggregates and the active macro/micro (reduced wrapper when the design is
    complete; otherwise the generic aggregation over the active cells, flagged incomplete)."""
    aggs = aggregate.trajectory_aggregates(days, spec, trajectories)
    if complete:
        return aggs, reduced.macro_micro(aggs)
    return aggs, aggregate.macro_micro(aggs, cells=c.ACTIVE_CELLS)


def model_summary(
    model: str,
    population: str,
    anchors: Sequence[Anchor],
    index: Mapping[Anchor, AnchorPrediction],
    outcomes: Mapping[tuple[str, int, str], OutcomeRecord],
    targets: Mapping[Anchor, tuple[str, ...]],
    *,
    trajectories: Sequence[str],
    complete: bool,
    n_expected: int,
) -> tuple[dict[str, Any], list[s2.DayConcordance], dict[str, Any] | None]:
    """One row of the performance table, the lesson concordances, and the probabilistic block."""
    statuses = Counter(index[a].status for a in index)
    n_valid = statuses.get(VALID, 0)
    row: dict[str, Any] = {
        "model": model,
        "population": population,
        "expected_anchors": n_expected,
        "valid_anchors_model": n_valid,
        "anchors_evaluated": len(anchors),
        "coverage_model": n_valid / n_expected if n_expected else None,
        "coverage_evaluated": len(anchors) / n_expected if n_expected else None,
        "failures_missing": statuses.get(MISSING, 0),
        "failures_incomplete": statuses.get(INCOMPLETE, 0),
        "failures_invalid_score": statuses.get(INVALID_SCORE, 0),
        "failures_invalid_probability": statuses.get(INVALID_PROBABILITY, 0),
        "no_outcomes": statuses.get(NO_OUTCOMES, 0),
        "probabilistic_model": model in PROBABILISTIC_MODELS,
    }
    if not anchors:
        row["status"] = "NO_ANCHORS"
        return row, [], None
    preds, outs = build_records(model, anchors, index, outcomes, targets)
    days = metrics.day_concordances(preds, outs, model_key=model)
    rows = metrics.expand_to_scored_rows(preds, outs, model_key=model)
    sec = metrics.secondary_metrics(rows)
    _, mm = macro_micro(days, reduced.primary_milestone(), trajectories, complete)
    prob = sec["probabilistic"]
    rc = sec["rank_correlations"]
    at_k = sec["precision_recall_at_k"]
    auc = sec["within_day_auc"]
    row.update(
        {
            "status": "EVALUATED",
            "macro_day100": mm.macro,
            "micro_day100": mm.micro,
            "design_complete": mm.complete,
            "comparable_pairs": sum(d.pairs for d in days),
            "credit": math.fsum(d.credit for d in days),
            "prediction_ties": sum(d.prediction_ties for d in days),
            "observed_ties": sum(d.observed_ties for d in days),
            "lessons_without_pairs": sum(1 for d in days if d.pairs == 0),
            "auc_within_day": auc["value"],
            "auc_pairs": auc["pairs"],
            "kendall_tau_b_mean": rc["kendall_tau_b_mean"],
            "spearman_rho_mean": rc["spearman_rho_mean"],
            "rank_corr_days_used": rc["n_days_used"],
            "precision_at_k_mean": at_k["precision_mean"],
            "recall_at_k_mean": at_k["recall_mean"],
            "at_k_k": at_k["k"],
            "at_k_days_used": at_k["n_days_used"],
            "probabilistic_status": prob["status"],
            "log_loss": prob.get("log_loss"),
            "brier": prob.get("brier"),
            "ece": prob.get("ece"),
            "n_probabilistic_outcomes": prob.get("n"),
            "log_loss_epsilon": prob.get("log_loss_epsilon"),
        }
    )
    if model not in PROBABILISTIC_MODELS and prob["status"] != s2.NOT_APPLICABLE:
        raise AssertionError(f"{model} must never receive probabilistic metrics")
    return row, days, (prob if prob["status"] == s2.EVALUABLE else None)
