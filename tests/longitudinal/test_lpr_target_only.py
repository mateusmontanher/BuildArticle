"""Target-only runtime state must not inherit LP1 co-tag updates."""

from dataclasses import replace
from pathlib import Path

import pytest

from buildarticle.longitudinal import wiring
from buildarticle.longitudinal.adapters.p_adapter import (
    exposures_from_history,
    prediction_instant_states,
)
from buildarticle.longitudinal.contracts import (
    CorrectionResult,
    HistoricalEvent,
    HistorySnapshot,
    LessonSimulationRequest,
    event_id,
    lesson_id,
    lesson_start_seconds,
)
from buildarticle.longitudinal.engine import WiringContext
from buildarticle.longitudinal.simulator.lesson import (
    SimulatorRequestError,
    check_attribution_version,
    finish_lesson,
    prepare_lesson,
)
from buildarticle.longitudinal.simulator.profiles import load_profiles
from buildarticle.longitudinal.simulator.state import initial_state
from buildarticle.longitudinal.simulator.synthetic import SyntheticBank, synthetic_plans


@pytest.mark.parametrize("outcome", ["CORRECT", "INCORRECT", "NOT_ASSESSABLE"])
def test_simulator_target_only(outcome: str) -> None:
    profiles = load_profiles()
    bank = SyntheticBank()
    tid = "target-only-test"
    plan = synthetic_plans(bank, tid, 5, 1)[0]
    slot = plan.slots[0]
    secondary = next(s for s in bank.eligible_subjects() if s != slot.target_subject)
    slot = replace(slot, all_tags=tuple(sorted((slot.target_subject, secondary))))
    plan = replace(plan, slots=(slot,))
    initial = initial_state(
        profiles.profile("A"),
        trajectory_id=tid,
        seed=5,
        subject_ids=bank.eligible_subjects(),
        profile_fingerprint=profiles.fingerprint,
    ).to_mapping()
    initial["attribution_version"] = "target-only-v2"
    request = LessonSimulationRequest(
        tid, "A", 1, plan, (bank.item(slot.exercise_id),), initial, ()
    )
    plans = prepare_lesson(profiles, request)
    correction = CorrectionResult(slot.exercise_id, "x", outcome, None, "test", "test")  # type: ignore[arg-type]
    state, _ = finish_lesson(
        profiles, request, plans, {slot.position: correction}, attribution_version="target-only-v2"
    )
    assert state["subjects"][secondary] == initial["subjects"][secondary]
    target = state["subjects"][slot.target_subject]
    assert target["attempts"] == (0 if outcome == "NOT_ASSESSABLE" else 1)
    assert state["attribution_version"] == "target-only-v2"
    with pytest.raises(SimulatorRequestError, match="version mismatch"):
        check_attribution_version(replace(request, private_state=state), "lp1")


def test_p_co_tags_and_missing_outcome_are_never_exposures() -> None:
    tid = "target-only-test"
    lid = lesson_id(tid, 1)

    def event(position: int, y: int | None) -> HistoricalEvent:
        return HistoricalEvent(
            event_id(lid, position),
            tid,
            lid,
            1,
            position,
            lesson_start_seconds(1) + position,
            "A",
            ("A", "B"),
            "exercise",
            y,
            "NOT_ASSESSABLE" if y is None else "INCORRECT",
            10.0,
        )

    snap = HistorySnapshot(
        tid, 2, lesson_start_seconds(2), ("A", "B"), (event(0, 1), event(1, None))
    )
    exposures = exposures_from_history(snap, attribution_version="target-only-v2")
    assert [(x.subject_id, x.y) for x in exposures] == [("A", 1)]
    states = prediction_instant_states(snap, attribution_version="target-only-v2")
    assert states["A"].n_outcomes == 1
    assert states["B"].n_exposures == 0
    assert len(exposures_from_history(snap)) == 4  # preserved LP1 mapping


def test_wiring_selects_one_version_for_simulators_and_state(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    ctx = WiringContext(
        tmp_path,
        {"attribution_version": "target-only-v2"},
        SyntheticBank(),
        profile_id="A",
        trajectory_id="trajectory",
    )
    assert wiring.build_mock_simulator(ctx).attribution_version == "target-only-v2"
    assert wiring.build_external_simulator(ctx).attribution_version == "target-only-v2"
    assert wiring.build_initial_state(ctx)["attribution_version"] == "target-only-v2"
    received: dict[str, object] = {}

    def fake_p_adapter(**kwargs: object) -> object:
        received.update(kwargs)
        return object()

    monkeypatch.setattr(wiring, "PAdapter", fake_p_adapter)
    wiring.build_p_adapter(ctx)
    assert received["attribution_version"] == "target-only-v2"
    legacy = replace(ctx, options={})
    assert wiring.build_mock_simulator(legacy).attribution_version == "lp1"
    assert "attribution_version" not in wiring.build_initial_state(legacy)
    with pytest.raises(ValueError, match="unknown attribution"):
        wiring.build_mock_simulator(replace(ctx, options={"attribution_version": "bad"}))
