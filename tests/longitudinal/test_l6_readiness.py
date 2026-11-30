"""L6 READINESS (NOT EXECUTED): irregular-calendar fixtures for the V2 temporal components.

Synthetic bank only (no restricted data, no inference). Paired daily (A1/D1) and irregular
(A2/D2) conditions share the exogenous schedule; outcomes are generated separately per
calendar; lesson index and elapsed day stay distinct throughout.
"""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path

import pytest

from buildarticle.longitudinal.adapters.p_adapter import PAdapter
from buildarticle.longitudinal.agenda_v2 import paired_exercise_agenda
from buildarticle.longitudinal.calendar_v2 import LessonTime, TargetObservation, pre_lesson_gaps
from buildarticle.longitudinal.contracts import (
    SECONDS_PER_DAY,
    HistoricalEvent,
    HistorySnapshot,
    LessonPlan,
    LessonSimulationRequest,
)
from buildarticle.longitudinal.correction import AcceptedAnswerCorrector
from buildarticle.longitudinal.history_windows import calendar_window, lesson_window
from buildarticle.longitudinal.simulator.lesson import ItemPlan, finish_lesson, prepare_lesson
from buildarticle.longitudinal.simulator.mock import corrupt_answer
from buildarticle.longitudinal.simulator.profiles import load_profiles
from buildarticle.longitudinal.simulator.state import initial_state
from buildarticle.longitudinal.simulator.synthetic import SyntheticBank

PROFILES = Path(__file__).resolve().parents[2] / "configs" / "longitudinal" / "profiles_v2.json"
N = 12
DAILY = list(range(1, N + 1))
IRREGULAR = [1, 2, 6, 7, 12, 13, 14, 20, 21, 22, 30, 31]
START = 9 * 3600


@pytest.fixture(scope="module")
def bank() -> SyntheticBank:
    return SyntheticBank(n_subjects=16, items_per_subject=40)


def simulate(
    bank: SyntheticBank, profile_id: str, plans: Sequence[LessonPlan], calendar: Sequence[int]
) -> tuple[list[HistoricalEvent], list[ItemPlan]]:
    events, plans_out, _ = simulate_with_state(bank, profile_id, plans, calendar)
    return events, plans_out


def simulate_with_state(
    bank: SyntheticBank, profile_id: str, plans: Sequence[LessonPlan], calendar: Sequence[int]
) -> tuple[list[HistoricalEvent], list[ItemPlan], dict[str, object]]:
    profiles = load_profiles(PROFILES)
    tid = f"l6-{profile_id}-{'daily' if list(calendar) == DAILY else 'irregular'}"
    state = dict(
        initial_state(
            profiles.profile(profile_id),
            trajectory_id=tid,
            seed=5,
            subject_ids=bank.eligible_subjects(),
            profile_fingerprint=profiles.fingerprint,
        ).to_mapping()
    )
    state["attribution_version"] = "target-only-v2"
    corrector = AcceptedAnswerCorrector()
    events: list[HistoricalEvent] = []
    item_plans: list[ItemPlan] = []
    for plan, elapsed in zip(plans[:N], calendar, strict=True):
        day = plan.day
        lp = LessonPlan(tid, day, f"{tid}/d{day:02d}", plan.sampled_subjects, plan.slots)
        items = tuple(bank.item(s.exercise_id) for s in lp.slots)
        req = LessonSimulationRequest(tid, profile_id, day, lp, items, state, (), elapsed)
        ips = prepare_lesson(profiles, req)
        by_id = {it.exercise_id: it for it in items}
        corrections = {}
        for ip in ips:
            it = by_id[ip.exercise_id]
            text = (
                it.reference_answer
                if ip.intended_correct
                else corrupt_answer(
                    it.reference_answer, it.accepted_answers, 5, tid, day, ip.position
                )
            )
            corrections[ip.position] = corrector.correct(it, text)
        after, trace = finish_lesson(
            profiles, req, ips, corrections, attribution_version="target-only-v2"
        )
        t = (elapsed - 1) * SECONDS_PER_DAY + START
        for ip, tr in zip(ips, trace, strict=True):
            events.append(
                HistoricalEvent(
                    event_id=f"{tid}/d{day:02d}/p{ip.position:02d}",
                    trajectory_id=tid,
                    lesson_id=lp.lesson_id,
                    day=day,
                    position=ip.position,
                    t_seconds=t,
                    target_subject=ip.target_subject,
                    all_tags=ip.all_tags,
                    exercise_id=ip.exercise_id,
                    y=tr.y,
                    outcome_status=tr.outcome_status,
                    duration_s=ip.duration_s,
                )
            )
            t += 30
        item_plans.extend(ips)
        state = dict(after)
        state.pop("last_lesson_trace")
    return events, item_plans, state


def test_paired_conditions_share_schedule_but_not_outcomes(bank: SyntheticBank) -> None:
    pa = paired_exercise_agenda(bank, seed=3)
    assert [p.slots for p in pa.plans_a] == [p.slots for p in pa.plans_d]
    daily, dplans = simulate(bank, "D", pa.plans_d, DAILY)
    irregular, iplans = simulate(bank, "D", pa.plans_d, IRREGULAR)
    assert [e.exercise_id for e in daily] == [e.exercise_id for e in irregular]
    # outcomes are generated separately under each calendar (probabilities differ after pauses)
    assert [p.p_correct for p in dplans] != [p.p_correct for p in iplans]


def test_no_events_on_days_without_lessons(bank: SyntheticBank) -> None:
    pa = paired_exercise_agenda(bank, seed=3)
    events, _ = simulate(bank, "A", pa.plans_a, IRREGULAR)
    days = {e.t_seconds // SECONDS_PER_DAY + 1 for e in events}
    assert days == set(IRREGULAR)
    assert {e.day for e in events} == set(range(1, N + 1))


def test_retention_decays_with_elapsed_time_not_lesson_index(bank: SyntheticBank) -> None:
    pa = paired_exercise_agenda(bank, seed=3)
    _, _, state = simulate_with_state(bank, "D", pa.plans_d, DAILY)
    profiles = load_profiles(PROFILES)
    plan = pa.plans_d[N]
    tid = "l6-D-daily"
    lp = LessonPlan(tid, N + 1, f"{tid}/d{N + 1:02d}", plan.sampled_subjects, plan.slots)
    items = tuple(bank.item(s.exercise_id) for s in lp.slots)
    soon = prepare_lesson(
        profiles, LessonSimulationRequest(tid, "D", N + 1, lp, items, state, (), N + 1)
    )
    late = prepare_lesson(
        profiles, LessonSimulationRequest(tid, "D", N + 1, lp, items, state, (), N + 8)
    )
    # same lesson index and state; only elapsed time differs -> gaps grow, recall never rises
    assert all(b.gap_days == a.gap_days + 7 for a, b in zip(soon, late, strict=True))
    assert all(b.recall_target <= a.recall_target + 1e-12 for a, b in zip(soon, late, strict=True))
    assert any(
        b.recall_target < a.recall_target - 1e-6
        for a, b in zip(soon, late, strict=True)
        if not a.first_exposure
    )


def test_usage_gap_and_target_gap_are_distinct() -> None:
    lessons = [
        LessonTime(i, d, (d - 1) * SECONDS_PER_DAY + START)
        for i, d in enumerate([1, 2, 6, 7, 12], 1)
    ]
    obs = [
        TargetObservation(1, 1, lessons[0].timestamp_seconds, "s1", 0),
        TargetObservation(2, 2, lessons[1].timestamp_seconds, "s2", 1),
        TargetObservation(3, 6, lessons[2].timestamp_seconds, "s2", 0),
        TargetObservation(4, 7, lessons[3].timestamp_seconds, "s3", None),
    ]
    usage, gaps = pre_lesson_gaps(lessons[4], lessons[3], obs, ["s1", "s2", "s3", "s4"])
    assert usage == 5  # elapsed day 12 - 7
    assert gaps == {"s1": 11, "s2": 6, "s3": None, "s4": None}  # s3 not assessable: no practice


def _snapshot(
    events: Sequence[HistoricalEvent], lesson: int, elapsed: int, subjects: Sequence[str]
) -> HistorySnapshot:
    return HistorySnapshot(
        trajectory_id=events[0].trajectory_id,
        as_of_day=lesson,
        prediction_t_seconds=(elapsed - 1) * SECONDS_PER_DAY + START,
        eligible_subject_ids=tuple(subjects),
        events=tuple(e for e in events if e.day < lesson),
    )


def test_e_star_uses_elapsed_time_alpha_does_not(bank: SyntheticBank) -> None:
    pa = paired_exercise_agenda(bank, seed=3)
    events, _ = simulate(bank, "A", pa.plans_a, DAILY)
    shifted = [
        HistoricalEvent(
            e.event_id,
            e.trajectory_id,
            e.lesson_id,
            e.day,
            e.position,
            e.t_seconds + (IRREGULAR[e.day - 1] - e.day) * SECONDS_PER_DAY,
            e.target_subject,
            e.all_tags,
            e.exercise_id,
            e.y,
            e.outcome_status,
            e.duration_s,
        )
        for e in events
    ]
    subjects = bank.eligible_subjects()
    p = PAdapter(attribution_version="target-only-v2")
    daily = {s.subject_id: s for s in p.trace(_snapshot(events, N, N, subjects)).subjects}
    irregular = {
        s.subject_id: s for s in p.trace(_snapshot(shifted, N, IRREGULAR[-1], subjects)).subjects
    }
    seen = [s for s in subjects if daily[s].n_outcomes]
    assert seen
    for s in seen:
        assert daily[s].raw_x[0] == irregular[s].raw_x[0]  # alpha: counts only
        assert daily[s].n_outcomes == irregular[s].n_outcomes
    assert any(daily[s].raw_x[1] != irregular[s].raw_x[1] for s in seen)  # E*: elapsed time


def test_calendar_and_lesson_windows_are_different_conditions(bank: SyntheticBank) -> None:
    pa = paired_exercise_agenda(bank, seed=3)
    events, _ = simulate(bank, "A", pa.plans_a, IRREGULAR)
    subjects = bank.eligible_subjects()
    snap = _snapshot(events, N, IRREGULAR[-1], subjects)
    cal = calendar_window(snap, elapsed_day=IRREGULAR[-1], days=5)
    les = lesson_window(snap, lessons=5)
    cal_days = {e.t_seconds // SECONDS_PER_DAY + 1 for e in cal.snapshot.events}
    assert cal_days <= set(range(IRREGULAR[-1] - 5, IRREGULAR[-1]))
    assert {e.day for e in les.snapshot.events} == set(range(N - 5, N))
    assert set(cal.member_event_ids) != set(les.member_event_ids)
    full = lesson_window(snap, lessons=None)
    assert len(full.member_event_ids) == len(snap.events)


def test_lesson_window_rejects_current_lesson_events(bank: SyntheticBank) -> None:
    pa = paired_exercise_agenda(bank, seed=3)
    events, _ = simulate(bank, "A", pa.plans_a, IRREGULAR)
    # the snapshot contract itself refuses current/future lessons before any window applies
    with pytest.raises(ValueError):
        HistorySnapshot(
            events[0].trajectory_id, 3, 10**9, tuple(bank.eligible_subjects()), tuple(events)
        )
