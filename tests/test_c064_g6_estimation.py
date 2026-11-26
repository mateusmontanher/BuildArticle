"""Synthetic checks for G6 pilot design-based estimators; no real student data."""

from __future__ import annotations

from collections.abc import Sequence

import pytest

from buildarticle.data.c064.g6.estimation import (
    DirectedSampleError,
    PairedValue,
    PatternValue,
    agreement_report,
    clopper_pearson_interval,
    cluster_bootstrap,
    cohen_kappa,
    descriptive_summary,
    exact_agreement_indicators,
    mcnemar_exact,
    paired_comparison,
    repeated_inference_consistency,
    stratified_proportion,
    wilson_interval,
)
from buildarticle.data.c064.g6.pilot import SampledPattern
from buildarticle.data.c064.g6.policies import State

E, C, A, U = (State.ERROR_SUPPORTED, State.CORRECT_SUPPORTED, State.AMBIGUOUS, State.UNOBSERVED)


def pattern(pid: str, stratum: str, n: int, big_n: int, split: str = "audit") -> SampledPattern:
    return SampledPattern(pid, split, stratum, "probability", n, big_n)


def directed(pid: str) -> SampledPattern:
    return SampledPattern(pid, "audit", "rare_subject", "directed", None, None)


def stratum_values(stratum: str, ys: Sequence[int], big_n: int,
                   multiplicities: Sequence[int] | None = None) -> list[PatternValue]:
    ms = multiplicities or [1] * len(ys)
    return [
        PatternValue(pattern(f"{stratum}{i}", stratum, len(ys), big_n), y, m)
        for i, (y, m) in enumerate(zip(ys, ms, strict=True))
    ]


def test_stratified_estimator_matches_hand_computation() -> None:
    values = stratum_values("a", [1, 1, 0, 0, 0], 100) + stratum_values("b", [1, 1, 1, 1, 0], 50)
    result = stratified_proportion(values)
    # W_a = 2/3, W_b = 1/3; s_a^2 = 0.3, s_b^2 = 0.2; fpc 0.95 and 0.9.
    assert result.estimate == pytest.approx(8 / 15)
    expected_var = (4 / 9) * 0.95 * 0.3 / 5 + (1 / 9) * 0.9 * 0.2 / 5
    assert result.variance == pytest.approx(expected_var)
    assert result.population_patterns == 150 and result.sample_patterns == 10
    assert {s.variance_method for s in result.strata} == {"stratified"}
    assert result.ci_lower < result.estimate < result.ci_upper


def test_tiny_or_degenerate_strata_use_fallback_and_census_has_no_variance() -> None:
    values = stratum_values("tiny", [1, 0], 40) + stratum_values("zero", [0] * 6, 60)
    methods = {s.stratum: s for s in stratified_proportion(values).strata}
    assert methods["tiny"].variance_method == "wilson_fallback" and methods["tiny"].small_stratum
    assert methods["zero"].variance_method == "wilson_fallback"
    assert methods["zero"].variance_contribution > 0
    census = stratified_proportion(stratum_values("all", [1, 0, 1], 3))
    assert census.variance == 0 and census.strata[0].variance_method == "census"


def test_event_weighting_differs_from_pattern_weighting() -> None:
    values = stratum_values("a", [1, 0, 0, 0, 0], 10, [16, 1, 1, 1, 1])
    assert stratified_proportion(values, "pattern").estimate == pytest.approx(0.2)
    event = stratified_proportion(values, "event")
    assert event.estimate == pytest.approx(0.8)
    assert event.strata[0].variance_method == "linearized" and event.variance > 0


def test_directed_samples_rejected_and_only_described() -> None:
    probability = stratum_values("a", [1, 0, 0, 0, 0], 10)
    mixed = [*probability, PatternValue(directed("d1"), 1)]
    with pytest.raises(DirectedSampleError):
        stratified_proportion(mixed)
    with pytest.raises(DirectedSampleError):
        paired_comparison([PairedValue(directed("d1"), 1, 0)])
    summary = descriptive_summary(mixed)
    assert summary["status"] == "DESCRIPTIVE_ONLY_NO_INFERENCE"
    assert summary["by_selection"] == {
        "directed": {"patterns": 1, "positives": 1, "events": 1, "raw_pattern_share": 1.0},
        "probability": {"patterns": 5, "positives": 1, "events": 5, "raw_pattern_share": 0.2},
    }


def test_incomplete_or_inconsistent_strata_rejected() -> None:
    with pytest.raises(ValueError, match="incomplete"):
        stratified_proportion(stratum_values("a", [1, 0, 0, 0, 0], 10)[:4])
    bad = [PatternValue(pattern("x", "a", 2, 10), 1), PatternValue(pattern("y", "a", 2, 11), 0)]
    with pytest.raises(ValueError, match="inconsistent"):
        stratified_proportion(bad)
    duplicated = [PatternValue(pattern("x", "a", 2, 10), 1)] * 2
    with pytest.raises(ValueError, match="duplicate"):
        stratified_proportion(duplicated)


def test_binomial_intervals_known_values() -> None:
    low, high = wilson_interval(5, 10)
    assert low == pytest.approx(0.2366, abs=1e-4) and high == pytest.approx(0.7634, abs=1e-4)
    low, high = clopper_pearson_interval(0, 10)
    assert low == 0 and high == pytest.approx(1 - 0.025 ** 0.1, abs=1e-9)
    low, high = clopper_pearson_interval(10, 10)
    assert high == 1 and low == pytest.approx(0.025 ** 0.1, abs=1e-9)


Unit = tuple[str, str, float]


def _mean(units: Sequence[Unit]) -> float | None:
    return sum(u[2] for u in units) / len(units) if units else None


def test_cluster_bootstrap_reproducible_with_seed() -> None:
    units: list[Unit] = [
        (f"c{i}", "s1" if i < 6 else "s2", float(v))
        for i, v in enumerate([1, 0, 1, 1, 0, 0, 1, 1, 0, 1, 1, 0])
        for _ in range(1 + i % 3)
    ]

    def run(seed: int) -> tuple[float, float, float]:
        result = cluster_bootstrap(
            units, cluster=lambda u: u[0], stratum=lambda u: u[1], statistic=_mean,
            seed=seed, replicates=200,
        )
        assert result.clusters == 12 and result.strata == 2
        return result.estimate, result.lower, result.upper

    assert run(7) == run(7)
    assert run(7) != run(8)
    with pytest.raises(ValueError, match="nested"):
        cluster_bootstrap(
            [("c", "s1", 1.0), ("c", "s2", 0.0)], cluster=lambda u: u[0],
            stratum=lambda u: u[1], statistic=_mean, seed=1,
        )


def test_empty_set_convention_and_jointly_empty_reporting() -> None:
    first = {"p1": {"x": C, "y": U}, "p2": {"x": E, "y": A}, "p3": {"x": E, "y": C}, "p4": {"x": C}}
    second = {"p1": {"x": C, "y": A}, "p2": {"x": E, "y": E}, "p3": {"x": E, "y": C}}
    report = agreement_report(first, second)
    assert report.matched_patterns == 3 and report.unmatched_first == 1
    assert report.error_set_exact_agreement == pytest.approx(2 / 3)
    assert report.error_set_mean_jaccard == pytest.approx((1 + 0.5 + 1) / 3)
    assert report.jointly_empty_pairs == 1
    assert report.jointly_empty_frequency == pytest.approx(1 / 3)
    assert report.error_set_exact_agreement_excluding_jointly_empty == pytest.approx(0.5)
    assert report.error_set_mean_jaccard_excluding_jointly_empty == pytest.approx(0.75)
    assert exact_agreement_indicators(first, second) == {"p1": 1, "p2": 0, "p3": 1}
    assert report.state_pairs == 6 and report.state_observed_agreement == pytest.approx(4 / 6)
    assert report.confusion["UNOBSERVED"]["AMBIGUOUS"] == 1
    assert report.per_subject["x"].agreement == 1.0
    with pytest.raises(ValueError, match="candidate"):
        agreement_report({"p": {"x": E}}, {"p": {"y": E}})
    only_empty = agreement_report({"p": {"x": C}}, {"p": {"x": C}})
    assert only_empty.error_set_exact_agreement == 1.0
    assert only_empty.error_set_exact_agreement_excluding_jointly_empty is None


def test_kappa_known_table_and_repeated_inference() -> None:
    table = {"a": {"a": 20, "b": 5}, "b": {"a": 10, "b": 15}}
    assert cohen_kappa(table) == pytest.approx(0.4)
    assert cohen_kappa({"a": {"a": 3}}) is None
    run0 = {f"p{i}": {"x": E} for i in range(20)} | {f"q{i}": {"x": C} for i in range(25)}
    run1 = dict(run0)
    for i in range(5):
        run1[f"p{i}"] = {"x": C}
    for i in range(10):
        run1[f"q{i}"] = {"x": E}
    # run0 E rows 20 (15 E/E, 5 E/C); run0 C rows 25 (10 C/E, 15 C/C)
    report = repeated_inference_consistency(run0, run1)
    assert report.label == "repeated_inference_consistency"
    expected_po = 30 / 45
    expected_pe = (20 * 25 + 25 * 20) / 45**2
    assert report.state_kappa == pytest.approx((expected_po - expected_pe) / (1 - expected_pe))


def test_mcnemar_known_table_and_stratified_paired_difference() -> None:
    assert mcnemar_exact(1, 6) == pytest.approx(0.125)
    assert mcnemar_exact(0, 0) == 1.0
    assert mcnemar_exact(5, 5) == 1.0
    pairs = [(1, 0), (1, 0), (0, 0), (1, 1), (0, 0)]
    values = [PairedValue(pattern(f"a{i}", "a", 5, 50), *p) for i, p in enumerate(pairs)]
    values += [PairedValue(pattern(f"b{i}", "b", 5, 50), *p)
               for i, p in enumerate([(0, 1), (0, 0), (0, 0), (0, 0), (0, 0)])]
    result = paired_comparison(values)
    assert (result.first_only, result.second_only, result.both_positive) == (2, 1, 1)
    assert result.mcnemar_exact_p_unweighted == pytest.approx(1.0)
    # d_a mean 0.4 (s^2 = 0.3), d_b mean -0.2 (s^2 = 0.2); equal weights 1/2, fpc 0.9.
    assert result.difference == pytest.approx(0.1)
    assert result.variance == pytest.approx(0.25 * 0.9 * 0.3 / 5 + 0.25 * 0.9 * 0.2 / 5)
