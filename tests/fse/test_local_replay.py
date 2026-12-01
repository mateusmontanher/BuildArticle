"""Offline FSE local replay tests, synthetic histories only."""

from __future__ import annotations

import dataclasses
import json
from pathlib import Path

import pytest

from buildarticle.fse.replay.local import (
    commit_predictions,
    prepare_predictions,
    read_commit,
    window_snapshot,
)
from tests.fse.test_b1_fixtures import build_snapshot, rebuild, taxonomy_subject_ids

SUBJECTS = taxonomy_subject_ids()


def test_local_models_share_window_and_prequential_prediction_commit(tmp_path: Path) -> None:
    snap = build_snapshot(SUBJECTS, 25, calendar="daily")
    policy = {"kind": "days", "value": 5}
    view = window_snapshot(snap, policy)
    assert sorted({e.day for e in view.events}) == [21, 22, 23, 24, 25]
    body = prepare_predictions(snap, policy)
    assert set(body["predictions"]) == {"P", "B0", "B1", "B2", "B3"}
    assert body["predictions"]["P"]["snapshot_id"] == view.snapshot_id
    assert body["window_member_event_ids"] == [e.event_id for e in view.events]
    assert all(set(body["predictions"][key]) == set(SUBJECTS) for key in ("B0", "B1", "B2", "B3"))
    path = tmp_path / "prediction.json"
    digest = commit_predictions(path, body)
    assert commit_predictions(path, body) == digest
    assert read_commit(path)["window_snapshot_id"] == view.snapshot_id
    tampered = json.loads(path.read_text(encoding="utf-8"))
    tampered["body"]["predictions"]["B2"][SUBJECTS[0]] = 0.99
    path.write_text(json.dumps(tampered), encoding="utf-8")
    with pytest.raises(ValueError, match="checksum"):
        read_commit(path)
    with pytest.raises(ValueError):
        commit_predictions(path, body)


def test_refuses_missing_events_and_noncausal_timestamp() -> None:
    snap = build_snapshot(SUBJECTS, 3, calendar="daily")
    with pytest.raises(ValueError, match="eight"):
        window_snapshot(rebuild(snap, events=snap.events[:-1]), "FULL")
    with pytest.raises(ValueError, match="prefix"):
        window_snapshot(rebuild(snap, events=tuple(e for e in snap.events if e.day != 2)), "FULL")
    late = dataclasses.replace(snap.events[-1], t_seconds=snap.prediction_t_seconds)
    with pytest.raises(ValueError, match="noncausal"):
        window_snapshot(rebuild(snap, events=(*snap.events[:-1], late)), "FULL")


def test_irregular_days_and_lessons_have_different_windows() -> None:
    snap = build_snapshot(SUBJECTS, 12, calendar="irregular")
    by_day = window_snapshot(snap, {"kind": "days", "value": 5})
    by_lesson = window_snapshot(snap, {"kind": "lessons", "value": 5})
    assert {e.day for e in by_day.events} < {e.day for e in by_lesson.events}
    assert len({e.day for e in by_lesson.events}) == 5


def test_empty_prefix_is_supported() -> None:
    snap = build_snapshot(SUBJECTS, 0, calendar="daily")
    body = prepare_predictions(snap, "FULL")
    assert not body["window_member_event_ids"]
