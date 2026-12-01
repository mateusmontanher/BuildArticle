"""Regression tests for the shared FSE contracts (single writer: integrator)."""

from __future__ import annotations

import pytest

from buildarticle.fse import contracts as c


def test_eighteen_unique_trajectory_ids_for_three_replicas() -> None:
    ids = [
        c.trajectory_id(p, cal, r) for p in c.PROFILES for cal in c.CALENDARS for r in c.REPLICAS
    ]
    assert len(ids) == 18
    assert len(set(ids)) == 18
    assert c.trajectory_id("A", "daily", 1) == "A1-R1"
    assert c.trajectory_id("E", "irregular", 3) == "E2-R3"


def test_cell_mapping_matches_specification() -> None:
    mapping = {(p, cal): c.cell_of(p, cal) for p in c.PROFILES for cal in c.CALENDARS}
    assert mapping == {
        ("A", "daily"): "A1",
        ("A", "irregular"): "A2",
        ("D", "daily"): "D1",
        ("D", "irregular"): "D2",
        ("E", "daily"): "E1",
        ("E", "irregular"): "E2",
    }


def test_outcome_counts_match_specification() -> None:
    assert c.N_LESSONS * c.OUTCOMES_PER_LESSON == 1600
    assert 18 * c.N_LESSONS == 3600
    assert 18 * c.N_LESSONS * c.OUTCOMES_PER_LESSON == 28800
    assert 18 * c.N_LESSONS * 3 == 10800  # P, Jev and DeepSeek main operations


def test_agenda_and_calendar_seeds_are_shared_within_a_replica_only() -> None:
    agenda_r1 = c.derive_seed("agenda", replica=1)
    assert agenda_r1 == c.derive_seed("agenda", replica=1)
    assert agenda_r1 != c.derive_seed("agenda", replica=2)
    assert agenda_r1 != c.derive_seed("calendar_irregular", replica=1)


def test_outcome_seeds_separate_profiles_and_calendars() -> None:
    seeds = {
        c.derive_seed("outcome_draw", replica=1, profile=p, calendar=cal)
        for p in c.PROFILES
        for cal in c.CALENDARS
    }
    assert len(seeds) == 6


def test_seed_purpose_key_mismatch_is_rejected() -> None:
    with pytest.raises(ValueError):
        c.derive_seed("agenda", replica=1, profile="A")
    with pytest.raises(ValueError):
        c.derive_seed("outcome_draw", replica=1, profile="A")
    with pytest.raises(ValueError):
        c.derive_seed("unknown", replica=1)
    with pytest.raises(ValueError):
        c.derive_seed("agenda", replica=4)


def test_bootstrap_seed_is_separate_from_simulation_seeds() -> None:
    boot = c.derive_seed("bootstrap", replica=1)
    assert boot != c.derive_seed("agenda", replica=1)
    assert boot != c.derive_seed("calendar_irregular", replica=1)
    assert boot == c.derive_seed("bootstrap", replica=1)


def test_seed_depends_on_master_seed() -> None:
    assert c.derive_seed("agenda", replica=1) != c.derive_seed("agenda", replica=1, master_seed=1)


def test_timestamp_is_monotone_and_uses_elapsed_day_only() -> None:
    stamps = [c.timestamp_s(d) for d in (1, 2, 5, 40)]
    assert stamps == sorted(stamps)
    assert c.timestamp_s(3) - c.timestamp_s(2) == c.DAY_S
    with pytest.raises(ValueError):
        c.timestamp_s(0)


def test_daily_calendar_validation() -> None:
    c.validate_elapsed_days(list(range(1, 201)), "daily")
    with pytest.raises(ValueError):
        c.validate_elapsed_days(list(range(1, 200)), "daily")
    with pytest.raises(ValueError):
        c.validate_elapsed_days([2] + list(range(3, 202)), "daily")


def test_irregular_calendar_rejects_nonpositive_gaps_and_overlong_spans() -> None:
    days = [1]
    for _ in range(199):
        days.append(days[-1] + 2)
    c.validate_elapsed_days(days, "irregular")
    bad = days.copy()
    bad[10] = bad[9]
    with pytest.raises(ValueError):
        c.validate_elapsed_days(bad, "irregular")
    too_long = [1 + 4 * k for k in range(200)]  # span 797 > 730
    with pytest.raises(ValueError):
        c.validate_elapsed_days(too_long, "irregular")


def test_gap_law_is_a_proper_distribution_with_pauses() -> None:
    assert sum(c.IRREGULAR_GAP_WEIGHTS.values()) == c.GAP_WEIGHT_TOTAL
    mean_gap = sum(g * w for g, w in c.IRREGULAR_GAP_WEIGHTS.items()) / c.GAP_WEIGHT_TOTAL
    assert 2.0 < mean_gap < 2.2
    short = sum(w for g, w in c.IRREGULAR_GAP_WEIGHTS.items() if g <= c.C4_SHORT_GAP_MAX_DAYS)
    long_ = sum(w for g, w in c.IRREGULAR_GAP_WEIGHTS.items() if g >= c.C4_LONG_GAP_MIN_DAYS)
    assert short > 0 and long_ > 0
    expected_span = (c.N_LESSONS - 1) * mean_gap
    assert expected_span < 0.6 * c.IRREGULAR_MAX_SPAN_DAYS  # cap is far from binding in expectation


def test_cumulative_and_block_membership() -> None:
    lessons = list(range(1, 201))
    assert c.cumulative_members(lessons, 50) == list(range(50))
    assert len(c.cumulative_members(lessons, 200)) == 200
    assert c.block_members(lessons, (51, 100)) == list(range(50, 100))
    blocks = [set(c.block_members(lessons, b)) for b in c.BLOCKS]
    assert sum(len(b) for b in blocks) == 200
    assert set().union(*blocks) == set(range(200))


def test_irregular_axis_can_have_fewer_lessons_at_a_day_milestone() -> None:
    days = [1]
    for k in range(199):
        days.append(days[-1] + (1 if k % 2 == 0 else 3))
    members = c.cumulative_members(days, 50)
    assert len(members) < 50
    assert all(days[i] <= 50 for i in members)


def test_legend_maps_zero_correct_and_one_incorrect() -> None:
    assert c.legend_text(0) == "CORRECT"
    assert c.legend_text(1) == "INCORRECT"
    with pytest.raises(ValueError):
        c.legend_text(2)


def test_paid_routes_are_exactly_the_two_api_competitors() -> None:
    assert set(c.PAID_ROUTES) == {"typesafe_jev", "openrouter_deepseek"}
    assert c.ROUTES["haiku_subagent_subscription"]["charge"] == "subscription_no_api_charge"
