"""T1.1 tests: daily and irregular elapsed-day calendars (FSE)."""

from __future__ import annotations

import itertools
import math
from collections import Counter

import pytest

from buildarticle.fse import calendars as cal
from buildarticle.fse import contracts as c


def test_daily_calendar_is_one_to_two_hundred() -> None:
    days = cal.daily_elapsed_days()
    assert days == list(range(1, 201))
    for replica in c.REPLICAS:
        assert cal.calendar_for("daily", replica) == days
    c.validate_elapsed_days(days, "daily")


def test_irregular_calendar_is_deterministic_and_replica_specific() -> None:
    first = {r: cal.irregular_elapsed_days(r) for r in c.REPLICAS}
    again = {r: cal.irregular_elapsed_days(r) for r in c.REPLICAS}
    assert first == again
    assert len({c.sha256_of_json(first[r]) for r in c.REPLICAS}) == 3
    assert cal.calendar_for("irregular", 2) == first[2]


def test_irregular_calendars_pass_contract_validation() -> None:
    for replica in c.REPLICAS:
        days = cal.irregular_elapsed_days(replica)
        c.validate_elapsed_days(days, "irregular")
        assert days[0] == 1
        assert days[-1] <= c.IRREGULAR_MAX_SPAN_DAYS
        assert all(later - earlier >= 1 for earlier, later in zip(days, days[1:], strict=False))


def test_validation_and_lookup_reject_bad_inputs() -> None:
    bad = cal.irregular_elapsed_days(1).copy()
    bad[5] = bad[4]  # zero gap
    with pytest.raises(ValueError):
        c.validate_elapsed_days(bad, "irregular")
    with pytest.raises(ValueError):
        cal.calendar_for("weekly", 1)
    with pytest.raises(ValueError):
        cal.calendar_for("daily", 4)


def test_span_cap_is_respected_over_many_seeds() -> None:
    for seed in range(1, 1501):
        days = cal.irregular_days_for_seed(seed)
        assert len(days) == c.N_LESSONS
        assert days[-1] <= c.IRREGULAR_MAX_SPAN_DAYS
        c.validate_elapsed_days(days, "irregular")


def test_span_cap_violation_raises_and_is_never_redrawn() -> None:
    # A 50-day cap is far below the expected span, so the generator must raise at once.
    with pytest.raises(cal.CalendarCapExceeded):
        cal.irregular_days_for_seed(1, cap=50)


def test_gap_histogram_matches_weights_within_five_standard_errors() -> None:
    counts: Counter[int] = Counter()
    total = 0
    for seed in range(10_000, 12_000):  # 2000 calendars x 199 gaps
        days = cal.irregular_days_for_seed(seed)
        gaps = [later - earlier for earlier, later in zip(days, days[1:], strict=False)]
        counts.update(gaps)
        total += len(gaps)
    assert total == 2000 * (c.N_LESSONS - 1)
    assert set(counts) <= set(c.IRREGULAR_GAP_WEIGHTS)
    for gap, weight in c.IRREGULAR_GAP_WEIGHTS.items():
        p = weight / c.GAP_WEIGHT_TOTAL
        standard_error = math.sqrt(p * (1.0 - p) / total)
        observed = counts[gap] / total
        assert abs(observed - p) <= 5.0 * standard_error, (gap, observed, p)


def test_pauses_and_long_gaps_exist_in_every_replica() -> None:
    for replica in c.REPLICAS:
        days = cal.irregular_elapsed_days(replica)
        summary = cal.calendar_summary(days)
        assert summary["sequence_sha256"] == c.sha256_of_json(days)
        assert 60 <= summary["pauses_gap_ge_2"] <= 140
        assert summary["long_gaps_gap_ge_4"] >= 5
        assert cal.calendar_summary(cal.daily_elapsed_days())["pauses_gap_ge_2"] == 0


def test_irregular_milestones_hold_fewer_lessons_than_days() -> None:
    days = cal.irregular_elapsed_days(1)
    summary = cal.calendar_summary(days)
    assert summary["lessons_with_elapsed_day_le"]["200"] < 200
    assert summary["lessons_with_elapsed_day_le"]["50"] < 50


def test_gap_law_is_a_proper_distribution() -> None:
    assert sum(c.IRREGULAR_GAP_WEIGHTS.values()) == c.GAP_WEIGHT_TOTAL
    law = cal.gap_law_summary()
    assert law["mean_gap_days"] == pytest.approx(2.09)
    assert law["pause_share_gap_ge_2"] == pytest.approx(0.5)
    assert law["long_gap_share_gap_ge_4"] == pytest.approx(0.1)


def test_exact_dynamic_programme_matches_brute_force() -> None:
    weights = dict(c.IRREGULAR_GAP_WEIGHTS)
    for n_gaps, max_sum in ((3, 6), (4, 9), (4, 20)):
        brute = 0
        for sequence in itertools.product(weights, repeat=n_gaps):
            if sum(sequence) > max_sum:
                weight = 1
                for gap in sequence:
                    weight *= weights[gap]
                brute += weight
        assert cal.exceed_weight_exact(n_gaps, max_sum) == brute


def test_cap_exceedance_probability_is_exact_and_negligible() -> None:
    report = cal.cap_exceedance_probability()
    assert report["n_gaps"] == c.N_LESSONS - 1
    assert report["max_allowed_gap_sum"] == c.IRREGULAR_MAX_SPAN_DAYS - 1
    assert 0.0 < report["probability"] < 1e-15


def test_monte_carlo_cross_check_finds_no_exceedance() -> None:
    result = cal.monte_carlo_cap_check(draws=5_000, seed=c.MASTER_SEED)
    assert result["exceeded"] == 0
    assert result["max_final_elapsed_day"] < c.IRREGULAR_MAX_SPAN_DAYS


def test_timestamps_follow_the_contract_for_both_calendars() -> None:
    for days in (cal.daily_elapsed_days(), cal.irregular_elapsed_days(1)):
        stamps = [c.timestamp_s(d) for d in days]
        assert stamps == sorted(set(stamps))
        assert stamps[0] == 9 * 3600
        assert stamps[1] - stamps[0] == (days[1] - days[0]) * c.DAY_S
