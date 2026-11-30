"""Independent boundary fixtures for elapsed-calendar ablation."""

from dataclasses import replace

import pytest

from buildarticle.longitudinal.adapters.p_adapter import prediction_instant_states
from buildarticle.longitudinal.calendar_v2 import LessonTime
from buildarticle.longitudinal.contracts import HistoricalEvent, HistorySnapshot
from buildarticle.longitudinal.history_windows import calendar_window, window_at_lesson


def event(lesson: int, elapsed_day: int, *, y: int = 1) -> HistoricalEvent:
    return HistoricalEvent(
        event_id=f"e{lesson}",
        trajectory_id="t",
        lesson_id=f"l{lesson}",
        day=lesson,
        position=0,
        t_seconds=(elapsed_day - 1) * 86400 + 3600,
        target_subject="A",
        all_tags=("A", "B"),
        exercise_id="x",
        y=y,
        outcome_status="INCORRECT" if y else "CORRECT",
        duration_s=10.0,
    )


def prefix(events: tuple[HistoricalEvent, ...]) -> HistorySnapshot:
    return HistorySnapshot(
        trajectory_id="t",
        as_of_day=5,
        prediction_t_seconds=14 * 86400 + 3600,
        eligible_subject_ids=("A", "B"),
        events=events,
    )


def test_irregular_calendar_boundaries_and_full_prefix() -> None:
    # Four lessons on days 1, 5, 10, 14; prediction lesson on day 15.
    history = prefix(tuple(event(i, d) for i, d in enumerate((1, 5, 10, 14), 1)))
    five = calendar_window(history, elapsed_day=15, days=5)
    ten = calendar_window(history, elapsed_day=15, days=10)
    complete = calendar_window(history, elapsed_day=15, days=None)
    assert five.member_event_ids == ("e3", "e4")  # day 10 is inclusive
    assert ten.member_event_ids == ("e2", "e3", "e4")
    assert complete.member_event_ids == ("e1", "e2", "e3", "e4")
    assert calendar_window(history, elapsed_day=15, days=5) == five
    assert len({five.window_id, ten.window_id, complete.window_id}) == 3


def test_outside_information_does_not_change_window_input() -> None:
    history = prefix((event(1, 1), event(2, 14)))
    altered = prefix((event(1, 1, y=0), event(2, 14)))
    a = calendar_window(history, elapsed_day=15, days=5)
    b = calendar_window(altered, elapsed_day=15, days=5)
    assert a.snapshot == b.snapshot
    assert a.window_id == b.window_id
    assert calendar_window(history, elapsed_day=15, days=None).snapshot != (
        calendar_window(altered, elapsed_day=15, days=None).snapshot
    )


def test_rejects_clock_and_causal_violations() -> None:
    history = prefix((event(1, 1), event(2, 14)))
    with pytest.raises(ValueError, match="elapsed_day"):
        calendar_window(history, elapsed_day=14, days=5)
    with pytest.raises(ValueError, match="positive"):
        calendar_window(history, elapsed_day=15, days=0)
    with pytest.raises(ValueError, match="current-day"):
        calendar_window(prefix((event(1, 15),)), elapsed_day=15, days=None)
    with pytest.raises(ValueError, match="strictly increasing"):
        calendar_window(prefix((event(1, 14), event(2, 1))), elapsed_day=15, days=5)
    duplicate = replace(event(2, 14), event_id="e1")
    with pytest.raises(ValueError, match="duplicate"):
        calendar_window(prefix((event(1, 1), duplicate)), elapsed_day=15, days=5)


def test_v2_clock_bridge_and_frozen_p_recency_use_elapsed_time() -> None:
    history = prefix((event(1, 1), event(2, 5), event(3, 10), event(4, 14)))
    anchor = LessonTime(5, 15, 14 * 86400 + 3600)
    window = window_at_lesson(history, anchor=anchor, days=5)
    states = prediction_instant_states(window.snapshot, attribution_version="target-only-v2")
    a = states["A"]
    b = states["B"]
    assert window.member_event_ids == ("e3", "e4")
    assert a.n_outcomes == 2 and a.delta_days == 1.0
    assert a.features(prior=0.1, m=10, h=1).e_star == pytest.approx(0.5)
    assert b.n_exposures == 0  # B is only a secondary tag, not effective practice.

    # No new lesson between calendar days 15 and 20: only recency changes.
    later = replace(history, prediction_t_seconds=19 * 86400 + 3600, snapshot_id="")
    later_window = window_at_lesson(later, anchor=LessonTime(5, 20, 19 * 86400 + 3600), days=None)
    full_window = window_at_lesson(history, anchor=anchor, days=None)
    early = prediction_instant_states(full_window.snapshot, attribution_version="target-only-v2")[
        "A"
    ]
    late = prediction_instant_states(later_window.snapshot, attribution_version="target-only-v2")[
        "A"
    ]
    early_features = early.features(prior=0.1, m=10, h=1)
    late_features = late.features(prior=0.1, m=10, h=1)
    assert early.delta_days == 1.0 and late.delta_days == 6.0
    assert late_features.e_star == pytest.approx(1 - 2**-6)
    assert (early_features.alpha, early_features.v, early_features.t) == (
        late_features.alpha,
        late_features.v,
        late_features.t,
    )


def test_v2_bridge_rejects_mismatched_or_inconsistent_clocks() -> None:
    history = prefix((event(1, 1), event(2, 14)))
    with pytest.raises(ValueError, match="lesson index"):
        window_at_lesson(history, anchor=LessonTime(4, 15, 14 * 86400 + 3600), days=5)
    with pytest.raises(ValueError, match="prediction timestamp"):
        window_at_lesson(history, anchor=LessonTime(5, 15, 14 * 86400 + 7200), days=5)
    invalid = prefix((event(1, 10), event(2, 10)))
    with pytest.raises(ValueError, match="elapsed days"):
        window_at_lesson(invalid, anchor=LessonTime(5, 15, 14 * 86400 + 3600), days=5)
