"""Create and verify hashes of sealed public trajectory prefixes."""

from __future__ import annotations

import hashlib
import json
from collections import Counter
from collections.abc import Sequence
from dataclasses import asdict
from pathlib import Path

from buildarticle.longitudinal.calendar_v2 import LessonTime, validate_calendar
from buildarticle.longitudinal.contracts import (
    SECONDS_PER_DAY,
    HistoricalEvent,
    HistorySnapshot,
    canonical_json,
    fingerprint,
)
from buildarticle.longitudinal.durability_v2 import write_completion


def seal_trajectory(
    path: Path,
    *,
    trajectory_id: str,
    lessons: Sequence[LessonTime],
    eligible_subjects: tuple[str, ...],
    events: Sequence[HistoricalEvent],
    expected_lessons: int,
    expected_events_per_lesson: int,
) -> str:
    """Seal an ordered complete public trajectory; return the manifest byte SHA-256.

    Counts must originate in an independently frozen protocol. No private state,
    response text, or raw exercises are written to the manifest.
    """
    validate_calendar(lessons)
    if (
        not trajectory_id
        or expected_lessons < 1
        or len(lessons) != expected_lessons
        or expected_events_per_lesson < 1
    ):
        raise ValueError("trajectory does not match expected lesson count")
    if tuple(sorted(set(eligible_subjects))) != eligible_subjects or not eligible_subjects:
        raise ValueError("eligible subjects must be sorted, unique and nonempty")
    event_ids: set[str] = set()
    per_lesson: Counter[int] = Counter()
    positions: set[tuple[int, int]] = set()
    lesson_ids: dict[int, str] = {}
    last_timestamp = -1
    for event in events:
        if not 1 <= event.day <= len(lessons):
            raise ValueError("event outside sealed calendar")
        lesson = lessons[event.day - 1]
        if (
            event.trajectory_id != trajectory_id
            or not event.event_id
            or not event.lesson_id
            or event.event_id in event_ids
            or (event.day, event.position) in positions
            or event.target_subject not in eligible_subjects
            or event.t_seconds < lesson.timestamp_seconds
            or event.t_seconds // SECONDS_PER_DAY + 1 != lesson.elapsed_day
            or event.t_seconds <= last_timestamp
        ):
            raise ValueError("invalid trajectory event or timestamp")
        event_ids.add(event.event_id)
        positions.add((event.day, event.position))
        if event.day in lesson_ids and lesson_ids[event.day] != event.lesson_id:
            raise ValueError("one lesson has multiple identities")
        lesson_ids[event.day] = event.lesson_id
        last_timestamp = event.t_seconds
        per_lesson[event.day] += 1
    if any(
        per_lesson[lesson.lesson_index] != expected_events_per_lesson for lesson in lessons
    ) or len(set(lesson_ids.values())) != len(lessons):
        raise ValueError("trajectory has incomplete lesson events")
    anchors: dict[str, str] = {}
    for lesson in lessons:
        prefix = HistorySnapshot(
            trajectory_id,
            lesson.lesson_index,
            lesson.timestamp_seconds,
            eligible_subjects,
            tuple(event for event in events if event.day < lesson.lesson_index),
        )
        anchors[str(lesson.lesson_index)] = prefix.snapshot_id
    document = {
        "format": "lp-r-sealed-trajectory-v1",
        "trajectory_id": trajectory_id,
        "calendar": [asdict(lesson) for lesson in lessons],
        "expected_events_per_lesson": expected_events_per_lesson,
        "events_sha256": fingerprint([asdict(event) for event in events]),
        "eligible_subject_ids": eligible_subjects,
        "prefix_snapshots": anchors,
        "lesson_events": {
            str(lesson.lesson_index): fingerprint(
                [asdict(event) for event in events if event.day == lesson.lesson_index]
            )
            for lesson in lessons
        },
    }
    payload = (canonical_json(document) + "\n").encode("utf-8")
    write_completion(path, payload)
    return hashlib.sha256(payload).hexdigest()


def verify_prefix(
    path: Path,
    expected_sha256: str,
    prefix: HistorySnapshot,
    anchor: LessonTime,
    target_events: Sequence[HistoricalEvent],
) -> None:
    """Verify manifest bytes and the complete anchor prefix against the pinned digest."""
    payload = path.read_bytes()
    if hashlib.sha256(payload).hexdigest() != expected_sha256:
        raise ValueError("trajectory manifest hash mismatch")
    document = json.loads(payload)
    if (
        document.get("format") != "lp-r-sealed-trajectory-v1"
        or document.get("trajectory_id") != prefix.trajectory_id
        or document.get("eligible_subject_ids") != list(prefix.eligible_subject_ids)
        or document.get("prefix_snapshots", {}).get(str(anchor.lesson_index)) != prefix.snapshot_id
        or document.get("lesson_events", {}).get(str(anchor.lesson_index))
        != fingerprint([asdict(event) for event in target_events])
        or anchor.lesson_index > len(document.get("calendar", []))
        or document["calendar"][anchor.lesson_index - 1] != asdict(anchor)
    ):
        raise ValueError("prefix or anchor does not match sealed trajectory")
