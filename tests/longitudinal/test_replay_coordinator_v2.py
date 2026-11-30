import json
from dataclasses import replace
from pathlib import Path

import pytest

from buildarticle.longitudinal.adapters.jev_adapter import MockJevTransport, default_subject_ids
from buildarticle.longitudinal.calendar_v2 import LessonTime
from buildarticle.longitudinal.contracts import (
    HistoricalEvent,
    HistorySnapshot,
    PredictionRecord,
    UsageRecord,
)
from buildarticle.longitudinal.ledger_v2 import SQLiteBudgetLedger
from buildarticle.longitudinal.ledger_v2_adapters import mock_jev_with_v2_ledger
from buildarticle.longitudinal.replay_coordinator_v2 import replay_lesson
from buildarticle.longitudinal.trajectory_manifest_v2 import seal_trajectory


class MockPredictor:
    model_key = "JEV"
    model_id = "mock"
    model_version = "1"

    def __init__(self) -> None:
        self.prefixes: list[tuple[str, ...]] = []

    def config_fingerprint(self) -> str:
        return "mock"

    def predict(self, snapshot: HistorySnapshot) -> PredictionRecord:
        self.prefixes.append(tuple(e.event_id for e in snapshot.events))
        return PredictionRecord(
            snapshot_id=snapshot.snapshot_id,
            trajectory_id=snapshot.trajectory_id,
            day=snapshot.as_of_day,
            model_key="JEV",
            model_id="mock",
            model_version="1",
            eligible_subject_ids=snapshot.eligible_subject_ids,
            status="OK",
            ordered_subject_ids=("a", "b"),
            score_semantics="ORDINAL",
            risk_by_subject=None,
            raw_scores={"a": 0.8, "b": 0.2},
            usage=UsageRecord("JEV", "COMPETITOR"),
            latency_ms=0,
        )


def event(
    event_id: str, day: int, timestamp: int, target: str, y: int, position: int
) -> HistoricalEvent:
    return HistoricalEvent(
        event_id=event_id,
        trajectory_id="t",
        lesson_id=f"l{day}",
        day=day,
        position=position,
        t_seconds=timestamp,
        target_subject=target,
        all_tags=("a", "b"),
        exercise_id="x",
        y=y,
        outcome_status="INCORRECT" if y else "CORRECT",
        duration_s=1,
    )


def test_replay_common_targets_and_no_future_access(tmp_path: Path) -> None:
    old = event("old", 1, 100, "a", 1, 1)
    old2 = event("old2", 1, 101, "b", 0, 2)
    recent = event("recent", 2, 8 * 86400 + 100, "b", 0, 1)
    recent2 = event("recent2", 2, 8 * 86400 + 101, "a", 0, 2)
    anchor = LessonTime(3, 10, 9 * 86400 + 100)
    prefix = HistorySnapshot(
        "t", 3, anchor.timestamp_seconds, ("a", "b"), (old, old2, recent, recent2)
    )
    targets = [
        event("new-a", 3, anchor.timestamp_seconds + 1, "a", 1, 1),
        event("new-b", 3, anchor.timestamp_seconds + 2, "b", 0, 2),
    ]
    predictor = MockPredictor()
    manifest = tmp_path / "trajectory.json"
    digest = seal_trajectory(
        manifest,
        trajectory_id="t",
        lessons=[LessonTime(1, 1, 100), LessonTime(2, 9, 8 * 86400 + 100), anchor],
        eligible_subjects=("a", "b"),
        events=[old, old2, recent, recent2, *targets],
        expected_lessons=3,
        expected_events_per_lesson=2,
    )
    destination = tmp_path / "run"
    replay_lesson(
        destination=destination,
        trajectory_manifest=manifest,
        trajectory_manifest_sha256=digest,
        prefix=prefix,
        anchor=anchor,
        target_events=targets,
        windows=[5, None],
        adapters=[predictor],
        prior=0.1,
        frequency_strength=2,
        expected_per_subject=1,
    )
    assert predictor.prefixes == [("recent", "recent2"), ("old", "old2", "recent", "recent2")]
    assert json.loads((destination / "days_5" / "outcomes.json").read_text()) == {
        "a": [1],
        "b": [0],
    }
    assert (destination / "manifest.json").is_file()
    with pytest.raises(FileExistsError):
        replay_lesson(
            destination=destination,
            trajectory_manifest=manifest,
            trajectory_manifest_sha256=digest,
            prefix=prefix,
            anchor=anchor,
            target_events=targets,
            windows=[None],
            adapters=[predictor],
            prior=0.1,
            frequency_strength=2,
            expected_per_subject=1,
        )
    with pytest.raises(ValueError, match="does not match"):
        replay_lesson(
            destination=tmp_path / "invalid",
            trajectory_manifest=manifest,
            trajectory_manifest_sha256=digest,
            prefix=prefix,
            anchor=anchor,
            target_events=[replace(targets[0], event_id="old"), targets[1]],
            windows=[5],
            adapters=[predictor],
            prior=0.1,
            frequency_strength=2,
            expected_per_subject=1,
        )
    assert not (tmp_path / "invalid").exists()
    with pytest.raises(ValueError, match="does not match"):
        replay_lesson(
            destination=tmp_path / "truncated",
            trajectory_manifest=manifest,
            trajectory_manifest_sha256=digest,
            prefix=replace(prefix, events=(recent, recent2), snapshot_id=""),
            anchor=anchor,
            target_events=targets,
            windows=[5],
            adapters=[predictor],
            prior=0.1,
            frequency_strength=2,
            expected_per_subject=1,
        )
    with pytest.raises(ValueError, match="hash mismatch"):
        replay_lesson(
            destination=tmp_path / "tampered",
            trajectory_manifest=manifest,
            trajectory_manifest_sha256="0" * 64,
            prefix=prefix,
            anchor=anchor,
            target_events=targets,
            windows=[5],
            adapters=[predictor],
            prior=0.1,
            frequency_strength=2,
            expected_per_subject=1,
        )


def test_existing_jev_adapter_mock_end_to_end(tmp_path: Path) -> None:
    subjects = tuple(sorted(default_subject_ids(2)))
    anchor = LessonTime(1, 1, 32400)
    prefix = HistorySnapshot("t", 1, 32400, subjects, ())
    attempts = [
        replace(event("a", 1, 32401, "a", 1, 1), target_subject=subjects[0], all_tags=subjects),
        replace(event("b", 1, 32402, "b", 0, 2), target_subject=subjects[1], all_tags=subjects),
    ]
    ledger = SQLiteBudgetLedger(tmp_path / "budget.db", {"JEV": 1}, global_cap_usd=1)
    adapter = mock_jev_with_v2_ledger(ledger, transport=MockJevTransport())
    manifest = tmp_path / "trajectory.json"
    digest = seal_trajectory(
        manifest,
        trajectory_id="t",
        lessons=[anchor],
        eligible_subjects=subjects,
        events=attempts,
        expected_lessons=1,
        expected_events_per_lesson=2,
    )
    replay_lesson(
        destination=tmp_path / "run",
        trajectory_manifest=manifest,
        trajectory_manifest_sha256=digest,
        prefix=prefix,
        anchor=anchor,
        target_events=attempts,
        windows=[None],
        adapters=[adapter],
        prior=0.1,
        frequency_strength=2,
        expected_per_subject=1,
    )
    metrics = json.loads((tmp_path / "run" / "full" / "metrics.json").read_text())
    assert metrics["models"]["JEV"]["outcomes"] == 2
    assert metrics["models"]["JEV"]["log_loss"] is None
