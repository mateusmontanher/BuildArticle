"""W7 unit tests: hand-computed fixtures for every metric primitive (synthetic data)."""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence

import pytest

from buildarticle.longitudinal.evaluation import (
    CONSTANT_RATES,
    EVALUABLE,
    LOG_LOSS_EPSILON,
    MODEL_NOT_OK,
    NO_ASSESSABLE_OUTCOMES,
    NO_PAIR_WITH_DIFFERENT_RATES,
    ONE_CLASS_ONLY,
    TOO_FEW_SUBJECTS,
    Observation,
    ScoredPoint,
    SubjectDay,
    average_ranks,
    brier_term,
    day_block_bootstrap,
    day_ranking,
    expected_calibration_error,
    log_loss_term,
    mann_whitney_auc,
    pairwise_concordance,
    pool_rankings,
    precision_recall_at_k,
    probabilistic_metrics,
    quantile,
    reliability_bin_index,
    reliability_bins,
    spearman,
)

# ------------------------------------------------------------------ probabilistic


def test_log_loss_terms_and_clipping() -> None:
    assert log_loss_term(0.8, 1) == pytest.approx(-math.log(0.8))
    assert log_loss_term(0.3, 0) == pytest.approx(-math.log(0.7))
    # p = 0 with an error is clipped to eps inside the metric only.
    assert LOG_LOSS_EPSILON == 1e-6
    assert log_loss_term(0.0, 1) == pytest.approx(-math.log(1e-6))
    assert log_loss_term(1.0, 0) == pytest.approx(-math.log(1e-6), rel=1e-6)
    assert math.isfinite(log_loss_term(1.0, 0))
    with pytest.raises(ValueError):
        log_loss_term(0.5, 2)


def test_brier_uses_unclipped_probability() -> None:
    assert brier_term(0.0, 1) == 1.0
    assert brier_term(0.25, 0) == 0.0625


def test_reliability_bin_edges() -> None:
    assert reliability_bin_index(0.0) == 0
    assert reliability_bin_index(0.0999) == 0
    assert reliability_bin_index(0.1) == 1
    assert reliability_bin_index(0.95) == 9
    assert reliability_bin_index(1.0) == 9  # last bin closed
    with pytest.raises(ValueError):
        reliability_bin_index(1.01)


def test_ece_hand_computed() -> None:
    pts = [(0.05, 0), (0.15, 0), (0.15, 1), (0.95, 1)]
    # bins: 0 -> gap .05 (n=1); 1 -> mean .15 vs .5 (n=2); 9 -> .95 vs 1 (n=1)
    assert expected_calibration_error(pts) == pytest.approx(0.25 * 0.05 + 0.5 * 0.35 + 0.25 * 0.05)
    bins = reliability_bins(pts)
    assert [b["n"] for b in bins] == [1, 2, 0, 0, 0, 0, 0, 0, 0, 1]
    assert bins[1]["mean_predicted"] == pytest.approx(0.15)
    assert bins[1]["observed_rate"] == 0.5
    assert bins[2]["mean_predicted"] is None  # empty bins kept and reported as None
    assert expected_calibration_error([]) is None


def test_probabilistic_metrics_micro_macro() -> None:
    pts = [
        ScoredPoint(0.8, 1, "t|a", "t|a|d01"),
        ScoredPoint(0.4, 0, "t|a", "t|a|d02"),
        ScoredPoint(0.0, 1, "t|b", "t|b|d01"),
    ]
    t1, t2, t3 = -math.log(0.8), -math.log(0.6), -math.log(1e-6)
    m = probabilistic_metrics(pts)
    assert m["n"] == 3
    assert m["micro_log_loss"] == pytest.approx((t1 + t2 + t3) / 3)
    assert m["macro_log_loss_by_subject"] == pytest.approx(((t1 + t2) / 2 + t3) / 2)
    assert m["macro_log_loss_by_subject_day"] == pytest.approx((t1 + t2 + t3) / 3)
    assert m["n_subject_day_units"] == 3
    assert m["brier"] == pytest.approx((0.04 + 0.16 + 1.0) / 3)
    assert m["mean_predicted_probability"] == pytest.approx(1.2 / 3)
    assert m["observed_prevalence"] == pytest.approx(2 / 3)
    assert m["low_support"] is True
    assert len(m["reliability"]) == 10
    assert probabilistic_metrics([])["status"] == "NO_SCORED_OBSERVATIONS"


# ------------------------------------------------------------------ ranking primitives


def _sd(sid: str, rank: int, rate: float, score: float | None = None) -> SubjectDay:
    return SubjectDay(sid, rank, rate, 2, round(rate * 2), score)


def test_concordance_with_rank_tie() -> None:
    subjects = [_sd("A", 1, 1.0), _sd("B", 3, 0.5), _sd("C", 2, 0.0), _sd("D", 2, 0.5)]
    # pairs with different rates: AB 1, AC 1, AD 1, BC 0, DC 0.5 (equal rank); BD skipped
    credit, pairs, tied = pairwise_concordance(subjects)
    assert (credit, pairs, tied) == (3.5, 5, 0)


def test_concordance_reports_score_ties_decided_by_tiebreak() -> None:
    subjects = [_sd("A", 1, 0.0, 0.5), _sd("B", 2, 1.0, 0.5)]
    assert pairwise_concordance(subjects) == (0.0, 1, 1)


def test_auc_mann_whitney_with_ties() -> None:
    assert mann_whitney_auc([3, 2, 2, 1], [1, 1, 0, 0]) == pytest.approx(3.5 / 4)
    assert mann_whitney_auc([1, 2], [0, 1]) == 1.0
    assert mann_whitney_auc([1, 2], [1, 1]) is None
    assert average_ranks([2, 1, 2]) == [2.5, 1.0, 2.5]


def test_precision_recall_at_k() -> None:
    subjects = [_sd("s1", 1, 0.0), _sd("s2", 2, 0.5), _sd("s3", 3, 1.0), _sd("s4", 4, 0.0)]
    assert precision_recall_at_k(subjects, 1) == (0.0, 0.0, EVALUABLE)
    assert precision_recall_at_k(subjects, 2) == (0.5, 0.5, EVALUABLE)
    zeros = [_sd("s1", 1, 0.0), _sd("s2", 2, 0.0), _sd("s3", 3, 0.0)]
    assert precision_recall_at_k(zeros, 1) == (None, None, ONE_CLASS_ONLY)
    assert precision_recall_at_k(subjects[:2], 2) == (None, None, TOO_FEW_SUBJECTS)


def test_spearman_hand_computed() -> None:
    rho = spearman([-1.0, -2.0, -3.0, -4.0], [0.0, 0.5, 1.0, 0.0])
    assert rho == pytest.approx(-0.5 / math.sqrt(22.5))
    assert spearman([1.0, 1.0, 1.0], [0.0, 1.0, 0.5]) is None


def _obs(
    sid: str, pos: int, y: int | None, rank: int | None, status: str = "OK", day: int = 1
) -> Observation:
    return Observation("lp1-A-r1", "A", day, f"e{day}-{pos}", sid, y, "P", status, None, None, rank)


def test_day_ranking_full_and_unevaluable_days() -> None:
    obs = [
        _obs("s1", 0, 1, 1), _obs("s1", 1, 1, 1),
        _obs("s2", 2, 1, 2), _obs("s2", 3, 0, 2),
        _obs("s3", 4, 0, 3), _obs("s3", 5, 0, 3),
        _obs("s4", 6, 0, 4), _obs("s4", 7, None, 4),
    ]  # fmt: skip
    dr = day_ranking(obs)
    assert dr.concordance_status == EVALUABLE
    assert (dr.concordance_credit, dr.concordance_pairs) == (5.0, 5)
    assert dr.n_observable_subjects == 4
    assert len(dr.auc_points) == 7  # the not-assessable exercise is excluded
    assert dr.at_k[1] == (1.0, 0.5, EVALUABLE)
    assert dr.at_k[2] == (1.0, 1.0, EVALUABLE)
    assert dr.spearman_status == EVALUABLE

    flat = [_obs("s1", 0, 0, 1), _obs("s2", 1, 0, 2), _obs("s3", 2, 0, 3)]
    d2 = day_ranking(flat)
    assert d2.concordance_status == NO_PAIR_WITH_DIFFERENT_RATES
    assert d2.spearman_status == CONSTANT_RATES
    assert d2.at_k[1][2] == ONE_CLASS_ONLY

    failed = [_obs("s1", 0, 1, None, "FAILED"), _obs("s2", 1, 0, None, "FAILED")]
    assert day_ranking(failed).concordance_status == MODEL_NOT_OK

    na = [_obs("s1", 0, None, 1), _obs("s2", 1, None, 2)]
    assert day_ranking(na).concordance_status == NO_ASSESSABLE_OUTCOMES

    pooled = pool_rankings([dr, d2, day_ranking(failed)])
    assert pooled["concordance_pooled"] == 1.0
    assert pooled["concordance_days_evaluable"] == 1
    assert pooled["concordance_days_unevaluable"] == {
        MODEL_NOT_OK: 1,
        NO_PAIR_WITH_DIFFERENT_RATES: 1,
    }
    assert pooled["n_days_model_ok"] == 2
    # AUC pooled over the trajectory: positives ranked 1,1,2 vs negatives 2,3,3,4 (+ 3 flat)
    assert pooled["auc"] is not None


def test_day_ranking_rejects_mixed_days() -> None:
    with pytest.raises(ValueError):
        day_ranking([_obs("s1", 0, 1, 1), _obs("s1", 0, 1, 1, day=2)])


def test_quantile_and_bootstrap_are_deterministic_and_labelled() -> None:
    assert quantile([0.0, 1.0, 2.0, 3.0], 0.5) == 1.5
    rows = [{"a": float(i % 3), "n": 1.0} for i in range(10)]

    def stat(rs: Sequence[Mapping[str, float]]) -> float | None:
        return sum(x["a"] for x in rs) / sum(x["n"] for x in rs)

    b1 = day_block_bootstrap(rows, stat, key="k", replicates=200)
    b2 = day_block_bootstrap(rows, stat, key="k", replicates=200)
    assert b1 == b2
    assert b1["interval_kind"] == "DESCRIPTIVE_WITHIN_TRAJECTORY"
    assert b1["inferential"] is False
    assert b1["lower"] <= b1["point"] <= b1["upper"]
    assert day_block_bootstrap(rows[:1], stat, key="k")["status"] == "NOT_COMPUTED_TOO_FEW_DAYS"
