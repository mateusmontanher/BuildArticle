"""Coordinate a causal, multi-window replay of one sealed lesson.

This module receives a public prefix and separate corrected target events. It
never loads private state or the future trajectory. An incomplete directory is
left in place on failure; a completion manifest is written only at the end.
"""

from __future__ import annotations

import hashlib
from collections import defaultdict
from collections.abc import Sequence
from pathlib import Path

from buildarticle.longitudinal.calendar_v2 import LessonTime
from buildarticle.longitudinal.contracts import (
    SECONDS_PER_DAY,
    HistoricalEvent,
    HistorySnapshot,
    PredictorAdapter,
    canonical_json,
)
from buildarticle.longitudinal.durability_v2 import sync_directory, write_completion
from buildarticle.longitudinal.replay_evidence_v2 import write_evidence
from buildarticle.longitudinal.replay_v2 import predict_anchor
from buildarticle.longitudinal.trajectory_manifest_v2 import verify_prefix


def replay_lesson(
    *,
    destination: Path,
    trajectory_manifest: Path,
    trajectory_manifest_sha256: str,
    prefix: HistorySnapshot,
    anchor: LessonTime,
    target_events: Sequence[HistoricalEvent],
    windows: Sequence[int | None],
    adapters: Sequence[PredictorAdapter],
    prior: float,
    frequency_strength: float,
    expected_per_subject: int,
    parallel_adapters: bool = False,
) -> None:
    """Predict all windows before evaluating, then persist each on common targets.

    ``prefix`` must match the complete pre-lesson snapshot pinned in a manifest
    whose byte hash was independently retained after trajectory sealing.
    The destination must be new, and incomplete output must not be reused.
    """
    verify_prefix(trajectory_manifest, trajectory_manifest_sha256, prefix, anchor, target_events)
    if not windows or len(set(windows)) != len(windows):
        raise ValueError("windows must be nonempty and unique")
    if any(window is not None and window < 1 for window in windows):
        raise ValueError("window sizes must be positive")
    if expected_per_subject < 1 or not target_events:
        raise ValueError("target events and positive expected support are required")
    ids: set[str] = set()
    history_ids = {event.event_id for event in prefix.events}
    outcomes: dict[str, list[int | None]] = defaultdict(list)
    outcome_ids: dict[str, list[str]] = defaultdict(list)
    lesson_ids: set[str] = set()
    positions: set[int] = set()
    for event in target_events:
        if (
            not event.event_id
            or event.event_id in ids
            or event.event_id in history_ids
            or event.trajectory_id != prefix.trajectory_id
            or event.day != anchor.lesson_index
            or event.t_seconds < anchor.timestamp_seconds
            or event.t_seconds // SECONDS_PER_DAY + 1 != anchor.elapsed_day
            or event.target_subject not in prefix.eligible_subject_ids
            or event.position in positions
        ):
            raise ValueError("invalid or overlapping target event")
        ids.add(event.event_id)
        positions.add(event.position)
        lesson_ids.add(event.lesson_id)
        outcomes[event.target_subject].append(event.y)
        outcome_ids[event.target_subject].append(event.event_id)
    if len(lesson_ids) != 1 or any(
        len(values) != expected_per_subject for values in outcomes.values()
    ):
        raise ValueError("target events have inconsistent lesson or per-subject support")

    destination.mkdir(parents=True, exist_ok=False)
    sync_directory(destination.parent)
    sealed = [
        predict_anchor(prefix, anchor, days=window, adapters=adapters, parallel=parallel_adapters)
        for window in windows
    ]
    manifests: dict[str, str] = {}
    for window, replay in zip(windows, sealed, strict=True):
        name = "full" if window is None else f"days_{window}"
        folder = destination / name
        write_evidence(
            folder,
            replay,
            outcomes,
            outcome_event_ids=outcome_ids,
            prior=prior,
            frequency_strength=frequency_strength,
        )
        manifests[name] = hashlib.sha256((folder / "manifest.json").read_bytes()).hexdigest()
    manifest = {
        "format": "lp-r-replay-lesson-v1",
        "trajectory_id": prefix.trajectory_id,
        "lesson_index": anchor.lesson_index,
        "elapsed_day": anchor.elapsed_day,
        "trajectory_manifest_sha256": trajectory_manifest_sha256,
        "full_prefix_snapshot_id": prefix.snapshot_id,
        "window_manifests_sha256": manifests,
    }
    write_completion(
        destination / "manifest.json", (canonical_json(manifest) + "\n").encode("utf-8")
    )
