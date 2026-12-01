"""T1.3 and T1.4 tests: profiles A, D and E, the state adapter and offline diagnostics."""

from __future__ import annotations

import json
import math
import statistics
from collections import Counter
from pathlib import Path
from typing import cast

import pytest

from buildarticle.fse import agenda as ag
from buildarticle.fse import contracts as c
from buildarticle.fse import diagnostics_e as D
from buildarticle.fse import profiles as P
from buildarticle.fse.calendars import daily_elapsed_days
from buildarticle.longitudinal.simulator.profiles import Profile, ProfileSet, parse_profiles
from buildarticle.longitudinal.simulator.state import initial_subject_state
from buildarticle.longitudinal.staple import StapleExerciseBank

REPLICAS = c.REPLICAS
TARGET = 0.70


@pytest.fixture(scope="module")
def fse() -> dict[str, object]:
    return P.load_fse_profiles()


@pytest.fixture(scope="module")
def profile_set(fse: dict[str, object]) -> ProfileSet:
    return cast(ProfileSet, fse["profile_set"])


@pytest.fixture(scope="module")
def subjects(fse: dict[str, object]) -> tuple[str, ...]:
    return cast(tuple[str, ...], fse["subjects"])


@pytest.fixture(scope="module")
def bank() -> StapleExerciseBank:
    return ag.load_bank_and_check_hash()


# --------------------------------------------------------------------------------------------
# T1.3: provenance, A and D, E rule
# --------------------------------------------------------------------------------------------


def test_source_sha256_is_recorded_and_matches_the_frozen_file() -> None:
    config = P.load_fse_config()
    assert config["source"]["sha256"] == P.sha256_file(P.LONGITUDINAL_PROFILES_PATH)
    assert len(config["source"]["sha256"]) == 64


def test_copied_a_and_d_equal_the_frozen_profiles(
    fse: dict[str, object], profile_set: ProfileSet
) -> None:
    frozen = parse_profiles(json.loads(P.LONGITUDINAL_PROFILES_PATH.read_text(encoding="utf-8")))
    assert fse["A"] == frozen.profiles["A"]
    assert fse["D"] == frozen.profiles["D"]
    assert profile_set.shared == frozen.shared


def test_group_sizes_are_seven_seven_seven(subjects: tuple[str, ...]) -> None:
    for replica in REPLICAS:
        groups = P.e_group_assignment(replica, subjects=subjects)
        assert set(groups) == set(subjects)
        assert Counter(groups.values()) == Counter({"strong": 7, "intermediate": 7, "weak": 7})


def test_group_assignment_is_deterministic_and_differs_across_replicas(
    subjects: tuple[str, ...],
) -> None:
    first = {r: P.e_group_assignment(r, subjects=subjects) for r in REPLICAS}
    again = {r: P.e_group_assignment(r, subjects=subjects) for r in REPLICAS}
    assert first == again
    assert len({tuple(sorted(first[r].items())) for r in REPLICAS}) == 3


def test_e_initial_mean_equals_target_within_five_thousandths(subjects: tuple[str, ...]) -> None:
    for replica in REPLICAS:
        mean = statistics.fmean(P.e_initial_mastery(replica, subjects=subjects).values())
        assert abs(mean - TARGET) <= 0.005
        assert abs(mean - TARGET) <= 1e-9  # the per-population solver is exact


def test_e_initial_probabilities_respect_the_clip(subjects: tuple[str, ...]) -> None:
    for replica in REPLICAS:
        values = P.e_initial_mastery(replica, subjects=subjects).values()
        assert all(0.2 <= v <= 0.95 for v in values)


def test_e_learning_retention_volatility_and_duration_equal_a(fse: dict[str, object]) -> None:
    a = cast(Profile, fse["A"])
    e = cast(Profile, fse["E"])
    assert e.learning == a.learning
    assert e.retention == a.retention
    assert e.volatility == a.volatility
    assert e.duration == a.duration
    assert e.persona_text == a.persona_text


def test_e_groups_are_ordered_by_initial_mastery(subjects: tuple[str, ...]) -> None:
    for replica in REPLICAS:
        groups = P.e_group_assignment(replica, subjects=subjects)
        mastery = P.e_initial_mastery(replica, subjects=subjects)
        by_group: dict[str, list[float]] = {"strong": [], "intermediate": [], "weak": []}
        for subject, group in groups.items():
            by_group[group].append(mastery[subject])
        assert statistics.fmean(by_group["strong"]) > statistics.fmean(by_group["intermediate"])
        assert statistics.fmean(by_group["intermediate"]) > statistics.fmean(by_group["weak"])


def test_solved_base_logits_match_the_recorded_calibration(subjects: tuple[str, ...]) -> None:
    config = P.load_fse_config()
    recorded = config["calibration"]["population_solution"]["base_logit_by_replica"]
    params = P.EParams.from_document(config)
    for replica in REPLICAS:
        base, residual = P.e_base_logit(replica, params=params, subjects=subjects)
        assert base == pytest.approx(recorded[str(replica)], abs=1e-12)
        assert abs(residual) <= 1e-9


def test_e_half_lives_equal_a_draws_for_the_same_replica(
    profile_set: ProfileSet, subjects: tuple[str, ...]
) -> None:
    a_profile = profile_set.profile("A")
    for replica in REPLICAS:
        e_state = P.initial_state_fse(
            profile_set, "E", replica=replica, calendar="daily", subjects=subjects
        )
        a_seed = P.subject_draw_seed("A", replica)
        for subject in subjects:
            expected = initial_subject_state(a_profile, a_seed, f"A-R{replica}", subject)
            assert e_state.subjects[subject].half_life_days == expected.half_life_days


def test_initial_states_do_not_depend_on_the_calendar(
    profile_set: ProfileSet, subjects: tuple[str, ...]
) -> None:
    for profile in c.PROFILES:
        for replica in REPLICAS:
            daily = P.initial_state_fse(
                profile_set, profile, replica=replica, calendar="daily", subjects=subjects
            )
            irregular = P.initial_state_fse(
                profile_set, profile, replica=replica, calendar="irregular", subjects=subjects
            )
            assert daily.subjects == irregular.subjects
            assert daily.seed != irregular.seed  # outcome seeds are per cell
            assert daily.trajectory_id == c.trajectory_id(profile, "daily", replica)


def test_e_state_is_heterogeneous_and_starts_consolidated(
    profile_set: ProfileSet, subjects: tuple[str, ...]
) -> None:
    state = P.initial_state_fse(profile_set, "E", replica=1, calendar="daily", subjects=subjects)
    logits = [
        math.log(state.subjects[s].mastery / (1.0 - state.subjects[s].mastery)) for s in subjects
    ]
    assert 0.5 <= statistics.stdev(logits) <= 1.5
    assert all(state.subjects[s].floor == state.subjects[s].mastery for s in subjects)


def test_load_fse_profiles_rejects_a_mismatched_source_hash(tmp_path: Path) -> None:
    """A configuration whose recorded source hash differs from the frozen file is rejected."""
    config = P.load_fse_config()
    config["source"]["sha256"] = "0" * 64
    path = tmp_path / "profiles_fse_tampered.json"
    path.write_text(json.dumps(config), encoding="utf-8")
    with pytest.raises(P.ProfileConfigMismatch):
        P.load_fse_profiles(path)


def test_config_e_rule_is_the_final_choice_recorded_by_diagnostics() -> None:
    """The FSE configuration holds the E rule of the run recorded as final (see T1.4)."""
    report_path = P.REPO_ROOT / "runs" / "fse-v1" / "diagnostics" / "e_profile_offline.json"
    if not report_path.exists():
        pytest.skip("offline diagnostics not yet generated")
    report = json.loads(report_path.read_text(encoding="utf-8"))
    final = report["decision"]["final_run"]
    params = {run["label"]: run["params"] for run in report["runs"]}[final]
    rule = P.load_fse_config()["profiles"]["E"]["initial_mastery_rule"]
    assert rule["group_logit_offsets"] == params["group_logit_offsets"]
    assert rule["subject_noise_sd_logit"] == params["subject_noise_sd_logit"]
    assert rule["clip"] == params["clip"]
    assert rule["target_mean"] == params["target_mean"]


# --------------------------------------------------------------------------------------------
# T1.4: offline diagnostics helpers and the mock path
# --------------------------------------------------------------------------------------------


def test_spearman_matches_known_values() -> None:
    assert D.spearman([1, 2, 3, 4], [1, 2, 3, 4]) == pytest.approx(1.0)
    assert D.spearman([1, 2, 3, 4], [4, 3, 2, 1]) == pytest.approx(-1.0)
    assert D.spearman([1, 1, 2, 3], [1, 2, 3, 4]) == pytest.approx(0.9486832980505138)
    with pytest.raises(ValueError):
        D.spearman([1, 1, 1], [1, 2, 3])


def test_gap_bins_follow_the_specified_edges() -> None:
    assert D.gap_bin(True, None) == "first"
    assert D.gap_bin(False, 1) == "1"
    assert D.gap_bin(False, 3) == "2-3"
    assert D.gap_bin(False, 7) == "4-7"
    assert D.gap_bin(False, 8) == "8+"
    with pytest.raises(ValueError):
        D.gap_bin(False, 0)


def test_decision_keeps_run_one_unless_a_later_run_passes_everything() -> None:
    def run(label: str, passes: bool) -> tuple[str, dict[str, object]]:
        criteria = {
            "a": {"pass": True, "used_in_decision": True},
            "b": {"pass": passes, "used_in_decision": True},
            "c": {"pass": False, "used_in_decision": False},  # reported, never decisive
        }
        return label, {"criteria": criteria}

    assert D.decide([run("r1", True), run("r2", False)])["final_run"] == "r1"
    assert D.decide([run("r1", True), run("r2", True)])["changed_after_first_run"] is False
    changed = D.decide([run("r1", False), run("r2", True)])
    assert changed["final_run"] == "r2"
    assert changed["changed_after_first_run"] is True
    kept = D.decide([run("r1", False), run("r2", False)])
    assert kept["final_run"] == "r1"
    assert kept["changed_after_first_run"] is False


def test_mock_renderer_matches_intended_outcomes_and_is_deterministic(
    profile_set: ProfileSet, bank: StapleExerciseBank
) -> None:
    agenda = ag.build_agenda(1, bank=bank)
    days = daily_elapsed_days()
    rows_a: list[list[object]] = []
    rows_b: list[list[object]] = []
    first = D.simulate_trajectory(
        profile_set,
        bank,
        agenda,
        run="test",
        profile="E",
        calendar="daily",
        replica=1,
        master_seed=c.MASTER_SEED,
        elapsed_days=days,
        e_params=D.FIRST_RUN_E_PARAMS,
        writer=rows_a.append,
    )
    D.simulate_trajectory(
        profile_set,
        bank,
        agenda,
        run="test",
        profile="E",
        calendar="daily",
        replica=1,
        master_seed=c.MASTER_SEED,
        elapsed_days=days,
        e_params=D.FIRST_RUN_E_PARAMS,
        writer=rows_b.append,
    )
    assert first.disagreements == 0
    assert first.outcomes == c.N_LESSONS * c.OUTCOMES_PER_LESSON
    assert 0.0 < first.errors / first.outcomes < 0.5
    assert rows_a == rows_b
    assert len(rows_a) == c.N_LESSONS * c.OUTCOMES_PER_LESSON
