"""W2: profile configuration and private-state dynamics."""

from __future__ import annotations

import copy
import json
from dataclasses import fields
from typing import Any

import pytest

from buildarticle.longitudinal.contracts import (
    HistoricalEvent,
    HistorySnapshot,
    LessonSimulationRequest,
    serialize_history,
)
from buildarticle.longitudinal.simulator.profiles import (
    DEFAULT_PROFILES_PATH,
    ProfileConfigError,
    load_profiles,
    parse_profiles,
)
from buildarticle.longitudinal.simulator.state import (
    Attempt,
    LearnerState,
    PrivateStateLeak,
    SubjectState,
    assert_public_safe,
    initial_state,
    keyed_normal,
    keyed_uniform,
    recall,
    retention_factor,
    update_subject,
)

PROFILES = load_profiles()


def _doc() -> dict[str, Any]:
    raw = json.loads(DEFAULT_PROFILES_PATH.read_bytes().decode("utf-8"))
    assert isinstance(raw, dict)
    return raw


def test_profiles_load_two_proposed_profiles() -> None:
    assert PROFILES.status == "PROPOSED_NOT_FROZEN"
    assert sorted(PROFILES.profiles) == ["A", "D"]
    assert PROFILES.profile("A").label == "regular learner"
    assert PROFILES.profile("D").label == "high-forgetting learner"
    assert PROFILES.fingerprint == load_profiles().fingerprint
    assert len(PROFILES.fingerprint) == 64


def test_profile_d_is_parameterised_as_forgetting_and_fast_learning() -> None:
    a, d = PROFILES.profile("A"), PROFILES.profile("D")
    assert d.retention.initial_half_life_days < a.retention.initial_half_life_days
    assert d.retention.max_half_life_days < a.retention.max_half_life_days
    assert d.learning.gain_correct > a.learning.gain_correct
    assert d.learning.consolidation_rate < a.learning.consolidation_rate
    assert d.volatility.day_sd_logit > a.volatility.day_sd_logit


@pytest.mark.parametrize(
    "mutate",
    [
        lambda d: d.__setitem__("status", "FROZEN"),
        lambda d: d["profiles"]["A"].__setitem__("unexpected", 1),
        lambda d: d["profiles"]["A"]["learning"].__setitem__("gain_correct", 1.5),
        lambda d: d["profiles"]["D"]["retention"].pop("lapse_factor_on_error"),
        lambda d: d["shared"].__setitem__("steering_mode", "FREE"),
        lambda d: d["profiles"].__setitem__("B", copy.deepcopy(d["profiles"]["A"])),
        lambda d: d["shared"]["descriptor_bands"].__setitem__("partial", 0.9),
        lambda d: d["profiles"]["A"]["initial_mastery"].__setitem__("mean", True),
    ],
)
def test_profile_validation_is_strict(mutate: Any) -> None:
    doc = _doc()
    mutate(doc)
    with pytest.raises(ProfileConfigError):
        parse_profiles(doc)


def test_initial_state_is_deterministic_and_order_independent() -> None:
    a = PROFILES.profile("A")
    s1 = initial_state(
        a,
        trajectory_id="lp1-A-r1",
        seed=11,
        subject_ids=["x", "y", "z"],
        profile_fingerprint=PROFILES.fingerprint,
    )
    s2 = initial_state(
        a,
        trajectory_id="lp1-A-r1",
        seed=11,
        subject_ids=["z", "x", "y"],
        profile_fingerprint=PROFILES.fingerprint,
    )
    s3 = initial_state(
        a,
        trajectory_id="lp1-A-r1",
        seed=12,
        subject_ids=["x", "y", "z"],
        profile_fingerprint=PROFILES.fingerprint,
    )
    assert s1.to_mapping() == s2.to_mapping()
    assert s1.to_mapping() != s3.to_mapping()
    assert LearnerState.from_mapping(s1.to_mapping()) == s1
    # lazily initialised subjects equal eagerly initialised ones
    assert s1.subject(a, "x") == s1.subjects["x"]
    assert keyed_uniform(1, "a") == keyed_uniform(1, "a") != keyed_uniform(1, "b")
    assert 0.0 < keyed_uniform("k") < 1.0
    assert keyed_normal("k") == keyed_normal("k")


def test_per_subject_heterogeneity() -> None:
    a = PROFILES.profile("A")
    s = initial_state(
        a,
        trajectory_id="lp1-A-r1",
        seed=3,
        subject_ids=[f"s{i}" for i in range(40)],
        profile_fingerprint=PROFILES.fingerprint,
    )
    masteries = [x.mastery for x in s.subjects.values()]
    assert max(masteries) - min(masteries) > 0.2
    assert all(a.initial_mastery.min <= m <= a.initial_mastery.max for m in masteries)


def test_forgetting_is_monotonic_in_gap() -> None:
    subject = SubjectState(mastery=0.9, floor=0.5, half_life_days=4.0, last_day=3)
    values = [recall(subject, 3 + gap) for gap in range(0, 40)]
    assert values[0] == pytest.approx(0.9)
    assert all(x >= y for x, y in zip(values, values[1:], strict=False))
    assert values[-1] >= subject.floor
    assert retention_factor(4.0, 4.0) == pytest.approx(0.5)
    assert retention_factor(4.0, 0.0) == 1.0


def _after_one_good_lesson(profile_id: str) -> SubjectState:
    profile = PROFILES.profile(profile_id)
    start = SubjectState(
        mastery=0.6, floor=0.6, half_life_days=profile.retention.initial_half_life_days, last_day=0
    )
    return update_subject(
        start,
        profile,
        1,
        [Attempt(1.0, "CORRECT"), Attempt(1.0, "CORRECT")],
        feedback_on_error=True,
    )


def test_profile_d_forgets_faster_than_a() -> None:
    a, d = _after_one_good_lesson("A"), _after_one_good_lesson("D")
    # D learns faster within the lesson ...
    assert d.mastery > a.mastery
    # ... but retains a smaller share of the fresh gain after any gap
    for gap in (2, 4, 7, 14):
        keep_a = (recall(a, 1 + gap) - 0.6) / (a.mastery - 0.6)
        keep_d = (recall(d, 1 + gap) - 0.6) / (d.mastery - 0.6)
        assert keep_d < keep_a
    # and after a long gap D is no better off than A
    assert recall(d, 15) < recall(a, 15)


def test_update_uses_outcomes_and_feedback() -> None:
    profile = PROFILES.profile("A")
    start = SubjectState(mastery=0.6, floor=0.6, half_life_days=8.0, last_day=0)
    ok = update_subject(start, profile, 1, [Attempt(1.0, "CORRECT")], feedback_on_error=True)
    err_fb = update_subject(start, profile, 1, [Attempt(1.0, "INCORRECT")], feedback_on_error=True)
    err_no = update_subject(start, profile, 1, [Attempt(1.0, "INCORRECT")], feedback_on_error=False)
    na = update_subject(start, profile, 1, [Attempt(1.0, "NOT_ASSESSABLE")], feedback_on_error=True)
    assert ok.mastery > err_fb.mastery > err_no.mastery >= start.mastery
    assert ok.half_life_days > start.half_life_days > err_fb.half_life_days
    assert ok.floor > start.floor and err_fb.floor == start.floor
    assert na.half_life_days == start.half_life_days and na.correct == na.errors == 0
    assert (ok.attempts, ok.correct, ok.errors) == (1, 1, 0)
    with pytest.raises(ValueError):
        update_subject(ok, profile, 1, [Attempt(1.0, "CORRECT")], feedback_on_error=True)


def test_spacing_gives_larger_stability_growth() -> None:
    profile = PROFILES.profile("A")
    base = SubjectState(mastery=0.9, floor=0.6, half_life_days=6.0, last_day=1)
    massed = update_subject(base, profile, 2, [Attempt(1.0, "CORRECT")], feedback_on_error=True)
    spaced = update_subject(base, profile, 12, [Attempt(1.0, "CORRECT")], feedback_on_error=True)
    assert spaced.half_life_days > massed.half_life_days


def test_private_state_never_public() -> None:
    state = initial_state(
        PROFILES.profile("A"),
        trajectory_id="lp1-A-r1",
        seed=1,
        subject_ids=["s"],
        profile_fingerprint=PROFILES.fingerprint,
    )
    with pytest.raises(PrivateStateLeak):
        assert_public_safe({"x": [state.to_mapping()]})
    with pytest.raises(PrivateStateLeak):
        assert_public_safe(state)
    event = HistoricalEvent(
        event_id="lp1-A-r1/d01/p00",
        trajectory_id="lp1-A-r1",
        lesson_id="lp1-A-r1/d01",
        day=1,
        position=0,
        t_seconds=32400,
        target_subject="s",
        all_tags=("s",),
        exercise_id="e",
        y=0,
        outcome_status="CORRECT",
        duration_s=12.0,
    )
    snap = HistorySnapshot("lp1-A-r1", 2, 86400 + 32400, ("s",), (event,))
    assert_public_safe(event)
    assert_public_safe(serialize_history(snap))
    private_keys = (set(state.to_mapping()) - {"trajectory_id", "format"}) | {
        "mastery",
        "floor",
        "half_life_days",
        "p_correct",
        "recall_target",
        "intended_correct",
    }
    assert private_keys.isdisjoint(f.name for f in fields(HistoricalEvent))


def test_request_contract_has_no_predictor_fields() -> None:
    names = {f.name for f in fields(LessonSimulationRequest)}
    banned = ("predict", "rank", "risk", "model", "snapshot", "score", "metric")
    assert not [n for n in names if any(b in n for b in banned)]
