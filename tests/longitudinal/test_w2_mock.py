"""W2: MOCK simulator determinism and 50-day A vs D trajectories on a synthetic bank."""

from __future__ import annotations

from typing import Any

import pytest

from buildarticle.longitudinal.contracts import (
    HistorySnapshot,
    canonical_json,
    lesson_start_seconds,
    serialize_history,
)
from buildarticle.longitudinal.simulator.diagnostics import (
    duration_summary,
    error_prevalence,
    learning_progression,
    profile_contrast,
    retention_after_gaps,
    summarize_trajectory,
)
from buildarticle.longitudinal.simulator.lesson import TraceRecord
from buildarticle.longitudinal.simulator.mock import (
    MockCorrector,
    corrupt_answer,
    normalize_answer,
)
from buildarticle.longitudinal.simulator.profiles import load_profiles
from buildarticle.longitudinal.simulator.state import assert_public_safe
from buildarticle.longitudinal.simulator.synthetic import (
    MockTrajectory,
    SyntheticBank,
    run_mock_trajectory,
)

PROFILES = load_profiles()
BANK = SyntheticBank()
REPLICAS = 4


@pytest.fixture(scope="module")
def trajectories() -> dict[str, list[MockTrajectory]]:
    return {
        pid: [
            run_mock_trajectory(PROFILES, pid, replica=r, seed=900 + r, bank=BANK)
            for r in range(1, REPLICAS + 1)
        ]
        for pid in ("A", "D")
    }


def _trace(trajs: list[MockTrajectory]) -> list[TraceRecord]:
    return [t for traj in trajs for t in traj.trace]


def test_mock_is_deterministic() -> None:
    one = run_mock_trajectory(PROFILES, "A", replica=1, seed=3, bank=BANK, n_days=8)
    two = run_mock_trajectory(PROFILES, "A", replica=1, seed=3, bank=BANK, n_days=8)
    other = run_mock_trajectory(PROFILES, "A", replica=1, seed=4, bank=BANK, n_days=8)

    def dump(t: MockTrajectory) -> str:
        return canonical_json(
            [
                [r.private_state_after, [(x.response_text, x.duration_s) for x in r.responses]]
                for r in t.results
            ]
        )

    assert dump(one) == dump(two)
    assert dump(one) != dump(other)


def test_corrupted_answers_never_match_accepted() -> None:
    corrector = MockCorrector()
    for i, item in enumerate(list(BANK._items.values())[:200]):
        bad = corrupt_answer(item.reference_answer, item.accepted_answers, i)
        assert corrector.correct(item, bad).outcome_status == "INCORRECT"
        assert corrector.correct(item, item.reference_answer).outcome_status == "CORRECT"
    assert normalize_answer("  Não,  É!") == "nao e"


def test_trajectory_shape_and_public_history(trajectories: dict[str, list[MockTrajectory]]) -> None:
    traj = trajectories["A"][0]
    assert len(traj.results) == 50
    assert len(traj.events) == 50 * 8
    for day in range(1, 51):
        evs = [e for e in traj.events if e.day == day]
        assert evs[0].t_seconds == lesson_start_seconds(day)
        assert [e.t_seconds for e in evs] == sorted(e.t_seconds for e in evs)
        assert len({e.target_subject for e in evs}) == 4
    for e in traj.events:
        assert e.duration_kind == "SIMULATED" and e.duration_s > 0
    snap = HistorySnapshot(
        traj.trajectory_id,
        51,
        lesson_start_seconds(50) + 86400,
        BANK.eligible_subjects(),
        traj.events,
    )
    assert_public_safe(traj.events)
    assert_public_safe(serialize_history(snap))
    # trace and public history agree on every outcome
    assert [t.y for t in traj.trace] == [e.y for e in traj.events]


def test_profiles_produce_distinct_intended_behaviour(
    trajectories: dict[str, list[MockTrajectory]],
) -> None:
    summaries = {pid: summarize_trajectory(_trace(t)) for pid, t in trajectories.items()}
    checks: dict[str, Any] = profile_contrast(summaries)
    assert checks["regular_improves"]["ok"] is True
    assert checks["forgetting_worse_overall"]["ok"] is True
    assert checks["forgetting_gap_penalty_larger"]["ok"] is True
    a_prev = summaries["A"]["prevalence"]["observed_error_rate"]
    d_prev = summaries["D"]["prevalence"]["observed_error_rate"]
    assert 0.12 <= a_prev <= 0.32
    assert 0.18 <= d_prev <= 0.40
    # A improves substantially from the first to the last ten days
    a_prog = summaries["A"]["progression"]
    assert a_prog[0]["observed_error_rate"] - a_prog[-1]["observed_error_rate"] > 0.08
    # D: recall after one-day gaps is higher than after gaps of 4+ days
    d_gaps = {r["gap"]: r for r in summaries["D"]["retention_after_gaps"]}
    assert d_gaps["1"]["mean_recall"] > d_gaps["4-7"]["mean_recall"]
    # mock rendering is perfect: intended == observed
    assert summaries["A"]["prevalence"]["intended_observed_agreement"] == 1.0


def test_diagnostic_helpers(trajectories: dict[str, list[MockTrajectory]]) -> None:
    trace = _trace(trajectories["D"])
    prev = error_prevalence(trace)
    assert prev["n"] == len(trace) == prev["n_assessable"] + prev["not_assessable"]
    assert prev["intended_error_rendered_correct"] == prev["intended_correct_rendered_error"] == 0
    prog = learning_progression(trace, window_days=25)
    assert [r["days"] for r in prog] == ["1-25", "26-50"]
    gaps = retention_after_gaps(trace)
    assert gaps[0]["gap"] == "first_exposure"
    assert sum(r["n"] for r in gaps) == len(trace)
    dur = duration_summary(trace)
    assert dur["duration_kind"] == "SIMULATED"
    assert 2.0 <= dur["min"] <= dur["p25"] <= dur["median"] <= dur["p75"] <= dur["p95"] <= 300.0
    assert 8.0 <= dur["median"] <= 40.0
    by = dur["median_by_descriptor"]
    assert by["mostly-forgotten"] > by["solid"]
    with pytest.raises(ValueError):
        learning_progression(trace, window_days=0)
