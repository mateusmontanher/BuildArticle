"""Causal, calendar-day truncation of an already-authorized public prefix.

This module does not load a trajectory or compute cached subject features.  Callers
must rebuild all features from ``snapshot.events`` and frozen priors only.
Calendar day 1 starts at second 0; a window of N days at day D includes days
D-N through D-1.  The current lesson/day is never included.
"""

from __future__ import annotations

from dataclasses import dataclass

from buildarticle.longitudinal.calendar_v2 import LessonTime
from buildarticle.longitudinal.contracts import (
    SECONDS_PER_DAY,
    HistorySnapshot,
    fingerprint,
)

WINDOW_VERSION = "lp-r-calendar-window-v1"


@dataclass(frozen=True, slots=True)
class HistoricalWindow:
    """The bounded input and its reproducible membership metadata.

    The snapshot ID identifies the actual model input; window_id additionally
    distinguishes requested windows that happen to have identical membership.
    """

    snapshot: HistorySnapshot
    elapsed_day: int
    days: int | None
    member_event_ids: tuple[str, ...]
    window_id: str


def window_at_lesson(
    prefix: HistorySnapshot, *, anchor: LessonTime, days: int | None
) -> HistoricalWindow:
    """Apply a calendar window after validating LP1-compatible V2 coordinates.

    In this bridge ``event.day`` and ``as_of_day`` are lesson indices, while
    timestamps supply the separate elapsed calendar day. The caller must still
    select target-only attribution and rebuild model features from the returned
    snapshot; this function does not execute a predictor.
    """
    if prefix.as_of_day != anchor.lesson_index:
        raise ValueError("snapshot lesson index does not match anchor")
    if prefix.prediction_t_seconds != anchor.timestamp_seconds:
        raise ValueError("snapshot prediction timestamp does not match anchor")
    lesson_days: dict[int, int] = {}
    for event in prefix.events:
        event_day = event.t_seconds // SECONDS_PER_DAY + 1
        if event.day < 1 or event.day > event_day:
            raise ValueError("invalid event lesson or elapsed day")
        if event.day in lesson_days and lesson_days[event.day] != event_day:
            raise ValueError("events in one lesson have different elapsed days")
        lesson_days[event.day] = event_day
    ordered = sorted(lesson_days.items())
    if any(left[1] >= right[1] for left, right in zip(ordered, ordered[1:], strict=False)):
        raise ValueError("elapsed days do not advance with lesson index")
    return calendar_window(prefix, elapsed_day=anchor.elapsed_day, days=days)


def calendar_window(
    prefix: HistorySnapshot, *, elapsed_day: int, days: int | None
) -> HistoricalWindow:
    """Restrict a public pre-lesson prefix to prior calendar days.

    ``days=None`` retains the complete prefix. ``elapsed_day`` is independent
    of the lesson index in ``prefix.as_of_day``. Reject inconsistent clocks,
    same-day events, duplicate IDs and nonchronological inputs instead of
    silently accepting potentially noncausal history.
    """
    if elapsed_day < 1 or (days is not None and days < 1):
        raise ValueError("elapsed_day and window size must be positive")
    if prefix.prediction_t_seconds < 0:
        raise ValueError("negative prediction timestamp")
    if prefix.prediction_t_seconds // SECONDS_PER_DAY + 1 != elapsed_day:
        raise ValueError("elapsed_day does not match prediction timestamp")

    seen: set[str] = set()
    previous_t = -1
    selected = []
    for event in prefix.events:
        event_day = event.t_seconds // SECONDS_PER_DAY + 1
        if event.t_seconds < 0 or event.t_seconds <= previous_t:
            raise ValueError("events must have strictly increasing timestamps")
        if event.event_id in seen:
            raise ValueError("duplicate event ID")
        if event_day >= elapsed_day or event.t_seconds >= prefix.prediction_t_seconds:
            raise ValueError("prefix contains current-day or future event")
        seen.add(event.event_id)
        previous_t = event.t_seconds
        if days is None or event_day >= elapsed_day - days:
            selected.append(event)

    snapshot = HistorySnapshot(
        trajectory_id=prefix.trajectory_id,
        as_of_day=prefix.as_of_day,
        prediction_t_seconds=prefix.prediction_t_seconds,
        eligible_subject_ids=prefix.eligible_subject_ids,
        events=tuple(selected),
    )
    members = tuple(event.event_id for event in selected)
    window_id = fingerprint(
        {
            "version": WINDOW_VERSION,
            "elapsed_day": elapsed_day,
            "days": days,
            "snapshot_id": snapshot.snapshot_id,
            "member_event_ids": members,
        }
    )
    return HistoricalWindow(snapshot, elapsed_day, days, members, window_id)


def lesson_window(prefix: HistorySnapshot, *, lessons: int | None) -> HistoricalWindow:
    """Keep the events of the last ``lessons`` completed lessons before the anchor (L6 support).

    On an irregular calendar this differs from ``calendar_window``: N lessons may span many
    more than N calendar days. ``None`` keeps the complete prefix. The current lesson is never
    in the prefix (``event.day < prefix.as_of_day`` is enforced).
    """
    if lessons is not None and lessons < 1:
        raise ValueError("lesson window must be positive")
    seen: set[str] = set()
    previous_t = -1
    for event in prefix.events:
        if event.event_id in seen or event.t_seconds <= previous_t:
            raise ValueError("events must be unique with strictly increasing timestamps")
        if event.day >= prefix.as_of_day or event.t_seconds >= prefix.prediction_t_seconds:
            raise ValueError("prefix contains current-lesson or future event")
        seen.add(event.event_id)
        previous_t = event.t_seconds
    completed = sorted({e.day for e in prefix.events})
    keep = set(completed if lessons is None else completed[-lessons:])
    selected = tuple(e for e in prefix.events if e.day in keep)
    snapshot = HistorySnapshot(
        trajectory_id=prefix.trajectory_id,
        as_of_day=prefix.as_of_day,
        prediction_t_seconds=prefix.prediction_t_seconds,
        eligible_subject_ids=prefix.eligible_subject_ids,
        events=selected,
    )
    members = tuple(e.event_id for e in selected)
    elapsed_day = prefix.prediction_t_seconds // SECONDS_PER_DAY + 1
    window_id = fingerprint(
        {
            "version": WINDOW_VERSION + "+lessons",
            "lessons": lessons,
            "snapshot_id": snapshot.snapshot_id,
            "member_event_ids": members,
        }
    )
    return HistoricalWindow(snapshot, elapsed_day, lessons, members, window_id)
