"""Offline FSE prediction primitives; no provider traffic and no evaluation.

The caller MUST verify the prospective freeze and the sealed trajectory before constructing
its complete public prefix. This kernel does not establish either condition. In particular,
it must not be used to authorize actual experiment execution. It never receives target outcomes.
"""

from __future__ import annotations

import hashlib
import json
import math
import os
import re
from collections.abc import Mapping
from dataclasses import asdict
from pathlib import Path
from typing import Any

from buildarticle.data.v0.contract import PI_TRAIN
from buildarticle.fse.adapters.p_pin import build_fse_p_adapter, require_fse_p_attribution
from buildarticle.fse.context.window import parse_policy, window_membership
from buildarticle.fse.contracts import DAY_S, OUTCOMES_PER_LESSON
from buildarticle.longitudinal.contracts import HistorySnapshot
from buildarticle.longitudinal.evaluation_v2 import prequential_baselines

FORMAT = "fse-local-prediction-commit-v1"


def _canonical(value: object) -> str:
    return json.dumps(
        value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False
    )


def _digest(value: object) -> str:
    return hashlib.sha256(_canonical(value).encode("utf-8")).hexdigest()


def window_snapshot(full: HistorySnapshot, policy: object) -> HistorySnapshot:
    """Apply a causal window identically to P and baselines; reject incomplete prefixes."""
    if not full.eligible_subject_ids or full.as_of_day < 1 or full.prediction_t_seconds < 0:
        raise ValueError("invalid anchor or subject list")
    days: dict[int, int] = {}
    counts: dict[int, int] = {}
    positions: dict[int, list[int]] = {}
    ids: set[str] = set()
    previous_t = -1
    for event in full.events:
        if (
            event.event_id in ids
            or not event.event_id
            or event.trajectory_id != full.trajectory_id
            or event.day < 1
            or event.day >= full.as_of_day
            or event.t_seconds <= previous_t
            or event.t_seconds >= full.prediction_t_seconds
            or event.target_subject not in full.eligible_subject_ids
            or not event.all_tags
            or event.target_subject not in event.all_tags
            or len(set(event.all_tags)) != len(event.all_tags)
            or not math.isfinite(event.duration_s)
            or event.duration_s <= 0
        ):
            raise ValueError("malformed, incomplete, or noncausal event")
        ids.add(event.event_id)
        previous_t = event.t_seconds
        elapsed = event.t_seconds // DAY_S + 1
        if days.setdefault(event.day, elapsed) != elapsed:
            raise ValueError("lesson spans elapsed days")
        counts[event.day] = counts.get(event.day, 0) + 1
        positions.setdefault(event.day, []).append(event.position)
    if sorted(days) != list(range(1, full.as_of_day)):
        raise ValueError("full prefix must include each completed lesson")
    if any(
        counts[k] != OUTCOMES_PER_LESSON or positions[k] != list(range(OUTCOMES_PER_LESSON))
        for k in days
    ):
        raise ValueError("each completed lesson must contain all eight ordered events")
    ordered_days = [days[k] for k in range(1, full.as_of_day)]
    prediction_day = full.prediction_t_seconds // DAY_S + 1
    chosen = window_membership(
        prediction_day, ordered_days, policy, prediction_lesson_index=full.as_of_day
    )
    allowed = {i + 1 for i in chosen}
    return HistorySnapshot(
        trajectory_id=full.trajectory_id,
        as_of_day=full.as_of_day,
        prediction_t_seconds=full.prediction_t_seconds,
        eligible_subject_ids=full.eligible_subject_ids,
        events=tuple(e for e in full.events if e.day in allowed),
    )


def prepare_predictions(full: HistorySnapshot, policy: object) -> dict[str, Any]:
    """Compute P and B0–B3 from the same public window, without persisting or evaluating."""
    kind, value = parse_policy(policy)
    snapshot = window_snapshot(full, policy)
    adapter = build_fse_p_adapter(measure_memory=False)
    require_fse_p_attribution(adapter)
    p = adapter.predict(snapshot)
    if (
        p.status != "OK"
        or p.model_key != "P"
        or p.snapshot_id != snapshot.snapshot_id
        or p.trajectory_id != full.trajectory_id
        or p.day != full.as_of_day
        or p.eligible_subject_ids != full.eligible_subject_ids
        or p.score_semantics != "PROBABILITY"
        or p.risk_by_subject is None
        or set(p.risk_by_subject) != set(full.eligible_subject_ids)
    ):
        raise ValueError("P returned an invalid or mismatched prediction")
    baseline = prequential_baselines(
        snapshot.events,
        snapshot.eligible_subject_ids,
        trajectory_id=snapshot.trajectory_id,
        prediction_t_seconds=snapshot.prediction_t_seconds,
        prediction_lesson_index=snapshot.as_of_day,
        prior=PI_TRAIN,
        frequency_strength=5.0,
        alpha_strength=10.0,
    )
    return {
        "format": FORMAT,
        "trajectory_id": full.trajectory_id,
        "prediction_lesson_index": full.as_of_day,
        "prediction_timestamp_seconds": full.prediction_t_seconds,
        "full_snapshot_id": full.snapshot_id,
        "window_snapshot_id": snapshot.snapshot_id,
        "window": {"kind": kind, "value": value},
        "window_member_event_ids": [e.event_id for e in snapshot.events],
        "baseline_configuration": {
            "prior": PI_TRAIN,
            "frequency_strength": 5.0,
            "alpha_strength": 10.0,
        },
        "predictions": {
            "P": asdict(p),
            "B0": dict(baseline.null),
            "B1": dict(baseline.prevalence),
            "B2": dict(baseline.frequency),
            "B3": dict(baseline.alpha),
        },
    }


def read_commit(path: Path) -> dict[str, Any]:
    """Validate the exact persisted prediction document before any separate evaluation."""
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
        body, checksum = doc["body"], doc["sha256"]
    except (OSError, ValueError, TypeError, KeyError) as exc:
        raise ValueError("unreadable or incomplete prediction commit") from exc
    if (
        not isinstance(body, dict)
        or body.get("format") != FORMAT
        or not isinstance(checksum, str)
        or not re.fullmatch(r"[0-9a-f]{64}", checksum)
        or checksum != _digest(body)
    ):
        raise ValueError("prediction commit checksum or format mismatch")
    return body


def commit_predictions(path: Path, body: Mapping[str, Any]) -> str:
    """Create one immutable commit; existing files must match exactly. Partial files fail closed.

    The commit must be durable and subsequently verified with read_commit before target data is
    loaded. Crash-partial files are not overwritten or silently repaired.
    """
    if body.get("format") != FORMAT:
        raise ValueError("invalid prediction body")
    checksum = _digest(body)
    payload = (_canonical({"body": body, "sha256": checksum}) + "\n").encode("utf-8")
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    except FileExistsError:
        if path.read_bytes() != payload or _canonical(read_commit(path)) != _canonical(body):
            raise ValueError("prediction commit already exists with different content") from None
        return checksum
    with os.fdopen(fd, "wb") as handle:
        handle.write(payload)
        handle.flush()
        os.fsync(handle.fileno())
    if _canonical(read_commit(path)) != _canonical(body):
        raise ValueError("prediction commit verification failed")
    return checksum
