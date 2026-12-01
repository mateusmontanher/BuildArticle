"""Shared synthetic fixtures for the B1 tests. No network, no model call, no paid call."""

from __future__ import annotations

import dataclasses
import json
from collections.abc import Sequence
from pathlib import Path

from buildarticle.longitudinal.contracts import HistoricalEvent, HistorySnapshot, OutcomeStatus

REPO_ROOT: Path = Path(__file__).resolve().parents[2]
TAXONOMY_PATH: Path = (
    REPO_ROOT / "data" / "taxonomy" / "c064-shared-es-en-v2.1" / "shared_taxonomy.json"
)

POOL_21: tuple[str, ...] = tuple(f"fse-subj-{i:02d}" for i in range(1, 22))
"""Synthetic eligible subject ids (the FSE pool has 21 subjects)."""


def taxonomy_subject_ids(count: int = 21) -> tuple[str, ...]:
    """The first ``count`` subject ids of the frozen shared taxonomy (read-only), sorted."""
    data = json.loads(TAXONOMY_PATH.read_bytes())
    ids = sorted(s["subject_id"] for d in data["domains"] for s in d["subjects"])
    return tuple(ids[:count])


_GAPS: tuple[int, ...] = (1, 2, 1, 1, 3, 1, 2, 4, 1, 1)


def irregular_days(count: int) -> list[int]:
    """Elapsed days d_1..d_count with d_1 = 1 and integer gaps >= 1 (pauses included)."""
    days = [1]
    for k in range(1, count):
        days.append(days[-1] + _GAPS[(k - 1) % len(_GAPS)])
    return days


def _status(k: int, pos: int) -> tuple[OutcomeStatus, int | None]:
    if (k * 31 + pos * 17) % 11 == 3:
        return "NOT_ASSESSABLE", None
    if (k * 31 + pos * 17) % 5 == 0:
        return "INCORRECT", 1
    return "CORRECT", 0


def build_snapshot(
    subject_ids: Sequence[str],
    completed: int,
    *,
    calendar: str = "irregular",
    trajectory_id: str = "A1-R1",
) -> HistorySnapshot:
    """A causal prefix of ``completed`` lessons (8 outcomes each) and a prediction for the next one.

    ``HistoricalEvent.day`` carries the 1-based lesson index k, as in the FSE inputs.
    """
    eligible = tuple(sorted(set(subject_ids)))
    n = len(eligible)
    if calendar == "daily":
        days = list(range(1, completed + 2))
    elif calendar == "irregular":
        days = irregular_days(completed + 1)
    else:
        raise ValueError(calendar)
    events: list[HistoricalEvent] = []
    for k in range(1, completed + 1):
        day = days[k - 1]
        for pos in range(8):
            target = eligible[(k * 7 + pos * 3) % n]
            tags = {target}
            if pos % 2 == 0:
                tags.add(eligible[(k * 5 + pos + 1) % n])
            status, y = _status(k, pos)
            events.append(
                HistoricalEvent(
                    event_id=f"{trajectory_id}/k{k:03d}/p{pos}",
                    trajectory_id=trajectory_id,
                    lesson_id=f"{trajectory_id}/k{k:03d}",
                    day=k,
                    position=pos,
                    t_seconds=(day - 1) * 86_400 + 32_400 + pos * 60,
                    target_subject=target,
                    all_tags=tuple(sorted(tags)),
                    exercise_id=f"hash-ex-{k:03d}-{pos}",
                    y=y,
                    outcome_status=status,
                    duration_s=round(4.0 + ((k + 3 * pos) % 9) * 1.75, 2),
                )
            )
    prediction_day = days[completed]
    return HistorySnapshot(
        trajectory_id=trajectory_id,
        as_of_day=completed + 1,
        prediction_t_seconds=(prediction_day - 1) * 86_400 + 32_400,
        eligible_subject_ids=eligible,
        events=tuple(events),
    )


def rebuild(
    snapshot: HistorySnapshot,
    *,
    as_of_day: int | None = None,
    prediction_t_seconds: int | None = None,
    eligible_subject_ids: tuple[str, ...] | None = None,
    events: tuple[HistoricalEvent, ...] | None = None,
) -> HistorySnapshot:
    """A new snapshot with some fields changed. ``snapshot_id`` is recomputed, never copied."""
    return HistorySnapshot(
        trajectory_id=snapshot.trajectory_id,
        as_of_day=snapshot.as_of_day if as_of_day is None else as_of_day,
        prediction_t_seconds=(
            snapshot.prediction_t_seconds if prediction_t_seconds is None else prediction_t_seconds
        ),
        eligible_subject_ids=(
            snapshot.eligible_subject_ids if eligible_subject_ids is None else eligible_subject_ids
        ),
        events=snapshot.events if events is None else events,
    )


def flip_outcome(event: HistoricalEvent) -> HistoricalEvent:
    """CORRECT <-> INCORRECT, with ``y`` flipped. NOT_ASSESSABLE is returned unchanged."""
    if event.outcome_status == "CORRECT":
        return dataclasses.replace(event, y=1, outcome_status="INCORRECT")
    if event.outcome_status == "INCORRECT":
        return dataclasses.replace(event, y=0, outcome_status="CORRECT")
    return event
