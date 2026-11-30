"""LP-R W2 scientific metrics: hand-computed fixtures (synthetic data only)."""

from __future__ import annotations

import math

import pytest

from buildarticle.longitudinal.contracts import HistoricalEvent, OutcomeStatus
from buildarticle.longitudinal.scientific_v2 import (
    NOT_APPLICABLE,
    ModelDayScores,
    ScoredOutcome,
    aggregate_day_concordances,
    aggregate_probabilistic,
    calibration_table,
    day_concordances,
    depth_bucket,
    evaluate_model,
    expected_top_k_inclusion,
    kendall_tau_b,
    longitudinal_series,
    precision_recall_at_k,
    probabilistic_metrics,
    rank_correlations,
    score_diagnostics,
    spearman_rho,
    target_depths_from_events,
    value_share,
    within_day_auc,
)


def row(
    subject: str,
    score: float,
    y: int | None,
    *,
    lesson: int = 1,
    traj: str = "t1",
    profile: str = "A",
    model: str = "M",
    p: float | None = None,
) -> ScoredOutcome:
    return ScoredOutcome(traj, profile, model, lesson, lesson, subject, score, p, y)


# ---------------------------------------------------------------- concordance


def test_prediction_ties_credit_half() -> None:
    # rates a=1, b=0, c=0.5; pairs (a>b) tie 0.5, (a>c) wrong 0, (c>b) right 1 -> 1.5/3
    rows = [
        row("a", 0.5, 1), row("a", 0.5, 1),
        row("b", 0.5, 0), row("b", 0.5, 0),
        row("c", 0.9, 1), row("c", 0.9, 0),
    ]  # fmt: skip
    (day,) = day_concordances(rows)
    assert (day.credit, day.pairs, day.prediction_ties, day.observed_ties) == (1.5, 3, 1, 0)
    assert day.value == 0.5


def test_tie_credit_is_independent_of_subject_ids() -> None:
    a = [row("a", 0.5, 1), row("z", 0.5, 0)]
    b = [row("z", 0.5, 1), row("a", 0.5, 0)]
    assert day_concordances(a)[0].credit == day_concordances(b)[0].credit == 0.5


def test_observed_ties_excluded_and_not_assessable_ignored() -> None:
    rows = [
        row("a", 0.9, 1), row("b", 0.1, 1), row("c", 0.5, 0),
        row("d", 0.0, None),  # NOT_ASSESSABLE only: excluded, never treated as correct
    ]  # fmt: skip
    (day,) = day_concordances(rows)
    assert (day.credit, day.pairs, day.observed_ties, day.n_observed_subjects) == (1.0, 2, 1, 3)


def test_day_without_pairs_is_kept() -> None:
    rows = [row("a", 0.9, 1), row("b", 0.1, 1)]
    (day,) = day_concordances(rows)
    assert day.pairs == 0 and day.value is None
    agg = aggregate_day_concordances([day])
    assert agg["trajectory_days_without_pairs"] == 1 and agg["micro"] is None


def test_inconsistent_prediction_for_one_subject_fails() -> None:
    with pytest.raises(ValueError, match="inconsistent"):
        day_concordances([row("a", 0.9, 1), row("a", 0.8, 0)])


def test_mixing_models_fails() -> None:
    with pytest.raises(ValueError):
        day_concordances([row("a", 0.9, 1), row("b", 0.1, 0, model="X")])


# ---------------------------------------------------------------- aggregation


def test_micro_differs_from_mean_of_profiles() -> None:
    # Profile A: 1 pair, credit 1 -> 1.0. Profile D: 3 pairs, credit 0 -> 0.0.
    a = [row("a", 0.9, 1, traj="tA"), row("b", 0.1, 0, traj="tA")]
    d = [
        row("a", 0.1, 1, traj="tD", profile="D"), row("a", 0.1, 1, traj="tD", profile="D"),
        row("b", 0.5, 1, traj="tD", profile="D"), row("b", 0.5, 0, traj="tD", profile="D"),
        row("c", 0.9, 0, traj="tD", profile="D"), row("c", 0.9, 0, traj="tD", profile="D"),
    ]  # fmt: skip
    agg = aggregate_day_concordances(day_concordances(a + d))
    assert agg["micro"] == pytest.approx(0.25)
    assert agg["macro"] == pytest.approx(0.5)
    assert agg["micro"] != agg["macro"]
    assert agg["pairs"] == 4
    assert agg["profile_contributions"]["A"]["share_of_micro_pairs"] == pytest.approx(0.25)
    assert agg["profile_contributions"]["D"]["share_of_micro_pairs"] == pytest.approx(0.75)
    assert agg["individual"] == {"tA": 1.0, "tD": 0.0}


def test_probabilistic_aggregation_micro_vs_macro() -> None:
    rows = [
        row("a", 0.5, 1, traj="tA", p=0.5),
        row("a", 0.0, 0, traj="tD", profile="D", p=0.0),
        row("b", 0.0, 0, traj="tD", profile="D", p=0.0),
        row("c", 0.0, 0, traj="tD", profile="D", p=0.0),
    ]
    agg = aggregate_probabilistic(rows)
    assert agg["micro"]["brier"] == pytest.approx(0.25 / 4)
    assert agg["macro"]["brier"] == pytest.approx((0.25 + 0.0) / 2)
    assert agg["profile_contributions"]["D"]["share_of_micro_outcomes"] == 0.75


# ---------------------------------------------------------------- AUC


def test_auc_within_day_avoids_cross_day_mixing() -> None:
    rows = [
        row("a", 0.9, 1, lesson=1), row("b", 0.5, 0, lesson=1),
        row("a", 0.4, 1, lesson=2), row("b", 0.1, 0, lesson=2),
    ]  # fmt: skip
    auc = within_day_auc(rows)
    # Pooling across days would give 3/4 (0.4 < 0.5); within-day pairs are all correct.
    assert auc["value"] == 1.0 and auc["pairs"] == 2 and auc["days_with_pairs"] == 2


def test_auc_same_subject_pairs_are_ties() -> None:
    rows = [row("a", 0.7, 1), row("a", 0.7, 0), row("b", 0.2, 0), row("c", 0.1, None)]
    auc = within_day_auc(rows)
    # errors {a}; corrects {a, b}: (a,a) tie 0.5, (a,b) 1 -> 1.5/2
    assert auc["value"] == 0.75
    assert (auc["tied_pairs"], auc["same_subject_pairs"]) == (1, 1)


# ---------------------------------------------------------------- rank correlations


def test_kendall_and_spearman_hand_values() -> None:
    assert kendall_tau_b([1, 2, 3], [1, 3, 2]) == pytest.approx(1 / 3)
    assert spearman_rho([1, 2, 3], [1, 3, 2]) == pytest.approx(0.5)
    assert kendall_tau_b([1, 1, 2], [1, 2, 3]) == pytest.approx(2 / math.sqrt(6))
    assert kendall_tau_b([1, 1, 1], [1, 2, 3]) is None


def test_rank_correlations_population_and_constant_scores() -> None:
    good = [row("a", 3, 1, lesson=1), row("b", 2, 0, lesson=1), row("c", 1, 0, lesson=1)]
    flat = [row("a", 1, 1, lesson=2), row("b", 1, 0, lesson=2), row("c", 1, 0, lesson=2)]
    few = [row("a", 1, 1, lesson=3), row("b", 0, 0, lesson=3)]
    const = [row("a", 3, 1, lesson=4), row("b", 2, 1, lesson=4), row("c", 1, 1, lesson=4)]
    rc = rank_correlations(good + flat + few + const)
    # good: tau-b = 2/sqrt(3*2); flat scores contribute 0.0
    assert rc["n_days_used"] == 2 and rc["constant_score_days"] == 1
    assert rc["kendall_tau_b_mean"] == pytest.approx((2 / math.sqrt(6)) / 2)
    assert rc["days_excluded_too_few_subjects"] == 1
    assert rc["days_excluded_constant_rates"] == 1


# ---------------------------------------------------------------- P@K


def test_expected_top_k_inclusion_fractional() -> None:
    inc = expected_top_k_inclusion({"a": 0.9, "b": 0.5, "c": 0.5, "d": 0.1}, 2)
    assert inc == {"a": 1.0, "b": 0.5, "c": 0.5, "d": 0.0}
    assert sum(expected_top_k_inclusion({"a": 1, "b": 1, "c": 1}, 2).values()) == pytest.approx(2)


def test_precision_recall_at_k_tie_is_fractional_not_id_order() -> None:
    rows = [row("a", 0.9, 1), row("b", 0.5, 1), row("c", 0.5, 0), row("d", 0.1, 0)]
    swapped = [row("a", 0.9, 1), row("c", 0.5, 1), row("b", 0.5, 0), row("d", 0.1, 0)]
    for fixture in (rows, swapped):
        r = precision_recall_at_k(fixture, k=2)
        # hits = 1 (a) + 0.5 (tied relevant subject) = 1.5; relevant = 2
        assert r["precision_mean"] == pytest.approx(0.75)
        assert r["recall_mean"] == pytest.approx(0.75)
        assert r["n_days_used"] == 1


def test_precision_at_k_excludes_one_class_days() -> None:
    rows = [row("a", 0.9, 1), row("b", 0.5, 1), row("c", 0.1, 1)]
    r = precision_recall_at_k(rows, k=2)
    assert r["n_days_used"] == 0 and r["days_excluded_one_class"] == 1
    assert r["precision_mean"] is None


# ---------------------------------------------------------------- probabilistic


def test_log_loss_clipping_keeps_raw_probability_for_brier() -> None:
    rows = [row("a", 0.0, 1, p=0.0), row("b", 0.5, 0, p=0.5)]
    m = probabilistic_metrics(rows)
    assert m["log_loss"] == pytest.approx((-math.log(1e-6) - math.log(0.5)) / 2)
    assert m["brier"] == pytest.approx((1.0 + 0.25) / 2)
    assert m["n_clipped"] == 1
    assert m["mean_predicted_probability"] == 0.25 and m["observed_prevalence"] == 0.5


def test_not_applicable_for_ordinal_model() -> None:
    m = probabilistic_metrics([row("a", 3.0, 1), row("b", 1.0, 0)])
    assert m["status"] == NOT_APPLICABLE and "no probabilities" in m["reason"]
    assert aggregate_probabilistic([row("a", 3.0, 1)])["status"] == NOT_APPLICABLE


def test_mixed_probability_semantics_fail() -> None:
    with pytest.raises(ValueError):
        probabilistic_metrics([row("a", 0.3, 1, p=0.3), row("b", 0.1, 0)])


def test_calibration_and_ece() -> None:
    table = calibration_table([(0.05, 0), (0.05, 1), (1.0, 1)])
    assert len(table) == 10 and table[0]["count"] == 2 and table[9]["count"] == 1
    assert table[0]["observed_rate"] == 0.5 and table[5]["count"] == 0
    rows = [row("a", 0.05, 0, p=0.05), row("b", 0.05, 1, p=0.05), row("c", 0.95, 1, p=0.95)]
    ece = probabilistic_metrics(rows)["ece"]
    assert ece == pytest.approx(2 / 3 * 0.45 + 1 / 3 * 0.05)


# ---------------------------------------------------------------- diagnostics


def test_score_diagnostics_degeneracy() -> None:
    rows = [row("a", 0.5, 1), row("b", 0.5, 0), row("c", 0.9, 0)]
    scores = [
        ModelDayScores("t1", "A", "M", 1, {"a": 0.5, "b": 0.5, "c": 0.9, "d": 0.5}),
        ModelDayScores("t1", "A", "M", 2, {"a": 0.5, "b": 0.5, "c": 0.5, "d": 0.5}),
    ]
    d = score_diagnostics(rows, scores)
    assert (d["comparable_pairs"], d["tied_comparable_pairs"]) == (2, 1)
    assert d["tied_pair_fraction"] == 0.5
    assert d["all_subject_degenerate_model_days"] == 1
    assert d["all_subject_degenerate_days"] == ["t1/02"]
    assert d["distinct_scores_per_model_day"]["max"] == 2
    assert d["mode_score"] == 0.5 and d["mode_score_share"] == pytest.approx(7 / 8)
    assert value_share(scores, 0.5) == pytest.approx(7 / 8)


# ---------------------------------------------------------------- longitudinal


def event(day: int, pos: int, subject: str, y: int | None) -> HistoricalEvent:
    statuses: dict[int | None, OutcomeStatus] = {
        0: "CORRECT",
        1: "INCORRECT",
        None: "NOT_ASSESSABLE",
    }
    status = statuses[y]
    return HistoricalEvent(
        event_id=f"t1/d{day}/p{pos}", trajectory_id="t1", lesson_id=f"t1/d{day}",
        day=day, position=pos, t_seconds=day * 1000 + pos, target_subject=subject,
        all_tags=(subject, "cotag"), exercise_id=f"e{day}{pos}", y=y,
        outcome_status=status, duration_s=1.0,
    )  # fmt: skip


def test_target_depths_count_only_assessable_prior_targets() -> None:
    events = [
        event(1, 0, "a", 1), event(1, 1, "b", None),
        event(2, 0, "a", 0), event(2, 1, "b", 1),
        event(3, 0, "a", 1), event(3, 1, "b", 0), event(3, 2, "cotag", 0),
    ]  # fmt: skip
    depths = target_depths_from_events(events)
    assert depths[("t1", 1, "a")] == 0 and depths[("t1", 2, "a")] == 1
    assert depths[("t1", 2, "b")] == 0  # NOT_ASSESSABLE never counts
    assert depths[("t1", 3, "a")] == 2 and depths[("t1", 3, "b")] == 1
    assert depths[("t1", 3, "cotag")] == 0  # co-tag exposures never count
    assert [depth_bucket(n) for n in (0, 1, 2, 3, 5, 6, 40)] == [
        "0", "1-2", "1-2", "3-5", "3-5", "6+", "6+",
    ]  # fmt: skip


def test_longitudinal_series_daily_cumulative_periods_depth() -> None:
    rows = [
        row("a", 0.9, 1, lesson=1, p=0.9), row("b", 0.1, 0, lesson=1, p=0.1),
        row("a", 0.1, 1, lesson=2, p=0.1), row("b", 0.9, 0, lesson=2, p=0.9),
    ]  # fmt: skip
    depths = {("t1", 1, "a"): 0, ("t1", 1, "b"): 0, ("t1", 2, "a"): 1, ("t1", 2, "b"): 4}
    s = longitudinal_series(rows, depths=depths, split_after=1)
    d1, d2 = s["daily"]
    assert d1["daily"]["concordance"] == 1.0 and d2["daily"]["concordance"] == 0.0
    assert d2["cumulative"]["concordance"] == 0.5 and d2["cumulative"]["pairs"] == 2
    assert d1["daily"]["brier"] == pytest.approx(0.01)
    assert s["periods"]["lessons_1_1"]["concordance"] == 1.0
    assert s["periods"]["lessons_gt_1"]["concordance"] == 0.0
    hd = s["historical_depth"]
    # lesson-1 pair: both depth 0 -> bucket "0" gets weight 1, credit 1
    assert (hd["0"]["pair_weight"], hd["0"]["concordance"]) == (1.0, 1.0)
    # lesson-2 pair (credit 0) split half to "1-2" (a) and half to "3-5" (b)
    assert hd["1-2"]["pair_weight"] == 0.5 and hd["3-5"]["concordance"] == 0.0
    assert hd["6+"]["concordance"] is None and hd["6+"]["n"] == 0
    assert s["per_subject"]["a"]["pairs"] == 1.0
    assert s["per_subject"]["a"]["share_of_pairs"] == 0.5
    with pytest.raises(ValueError, match="depth"):
        longitudinal_series(rows, depths={})


def test_evaluate_model_bundles_every_section() -> None:
    rows = [row("a", 2.0, 1), row("b", 1.0, 0), row("c", 0.0, 0)]
    out = evaluate_model(rows, depths={("t1", 1, s): 0 for s in "abc"})
    assert out["concordance"]["micro"] == 1.0
    assert out["probabilistic"]["status"] == NOT_APPLICABLE
    assert out["longitudinal"]["periods"]["lessons_1_20"]["pairs"] == 2


def test_record_validation() -> None:
    with pytest.raises(ValueError):
        row("a", math.nan, 1)
    with pytest.raises(ValueError):
        row("a", 0.1, 2)
    with pytest.raises(ValueError):
        row("a", 0.1, 1, p=1.5)
