import hashlib
import json
from dataclasses import replace
from pathlib import Path

import pytest

from buildarticle.longitudinal.calendar_v2 import LessonTime
from buildarticle.longitudinal.contracts import (
    HistoricalEvent,
    HistorySnapshot,
    PredictionRecord,
    UsageRecord,
)
from buildarticle.longitudinal.replay_evidence_v2 import write_evidence
from buildarticle.longitudinal.replay_v2 import evaluate_sealed, predict_anchor


class Predictor:
    model_key = "JEV"
    model_id = "mock"
    model_version = "1"

    def __init__(self) -> None:
        self.inputs: list[HistorySnapshot] = []

    def config_fingerprint(self) -> str:
        return "mock"

    def predict(self, snapshot: HistorySnapshot) -> PredictionRecord:
        self.inputs.append(snapshot)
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
            raw_scores={"a": 0.5, "b": 0.5},
            usage=UsageRecord("JEV", "COMPETITOR"),
            latency_ms=0,
        )


def test_replay_hides_excluded_history_and_separates_evaluation() -> None:
    event = HistoricalEvent(
        event_id="e",
        trajectory_id="t",
        lesson_id="l1",
        day=1,
        position=1,
        t_seconds=100,
        target_subject="a",
        all_tags=("a", "b"),
        exercise_id="x",
        y=1,
        outcome_status="INCORRECT",
        duration_s=1,
    )
    prefix = HistorySnapshot("t", 2, 9 * 86400 + 100, ("a", "b"), (event,))
    model = Predictor()
    replay = predict_anchor(
        prefix, LessonTime(2, 10, prefix.prediction_t_seconds), days=5, adapters=[model]
    )
    assert model.inputs[0].events == ()
    assert replay.member_event_ids == ()
    results = evaluate_sealed(replay, {"a": [1], "b": [0]}, prior=0.1, frequency_strength=2)
    assert results.models["JEV"]["concordance"] == 0.5
    assert results.models["JEV"]["log_loss"] is None
    assert results.baselines["alpha"]["a"] == 0.1
    with pytest.raises(ValueError, match="seal"):
        evaluate_sealed(
            replace(replay, seal="invalid"), {"a": [1]}, prior=0.1, frequency_strength=2
        )
    assert model.inputs == [replay.snapshot]


def test_duplicate_adapter_rejected() -> None:
    prefix = HistorySnapshot("t", 1, 100, ("a", "b"), ())
    with pytest.raises(ValueError, match="distinct"):
        predict_anchor(
            prefix, LessonTime(1, 1, 100), days=None, adapters=[Predictor(), Predictor()]
        )


class PredictorP(Predictor):
    model_key = "P"

    def predict(self, snapshot: HistorySnapshot) -> PredictionRecord:
        return replace(super().predict(snapshot), model_key="P")


def test_parallel_equivalence_and_separate_evidence(tmp_path: Path) -> None:
    prefix = HistorySnapshot("t", 1, 100, ("a", "b"), ())
    anchor = LessonTime(1, 1, 100)
    serial = predict_anchor(prefix, anchor, days=None, adapters=[Predictor(), PredictorP()])
    parallel = predict_anchor(
        prefix, anchor, days=None, adapters=[Predictor(), PredictorP()], parallel=True
    )
    assert serial == parallel
    out = tmp_path / "anchor"
    write_evidence(
        out,
        serial,
        {"a": [1], "b": [0]},
        outcome_event_ids={"a": ["e1"], "b": ["e2"]},
        prior=0.1,
        frequency_strength=2,
    )
    manifest = json.loads((out / "manifest.json").read_text())
    for name, digest in manifest["sha256"].items():
        assert hashlib.sha256((out / name).read_bytes()).hexdigest() == digest
    assert json.loads((out / "outcomes.json").read_text()) == {"a": [1], "b": [0]}
    pairs = json.loads((out / "pairs.json").read_text())
    assert next(p for p in pairs if p["model"] == "JEV")["credit"] == 0.5
    associations = json.loads((out / "associations.json").read_text())
    assert len([a for a in associations if a["model"] == "JEV"]) == 2
    with pytest.raises(FileExistsError):
        write_evidence(
            out,
            serial,
            {"a": [1]},
            outcome_event_ids={"a": ["e1"]},
            prior=0.1,
            frequency_strength=2,
        )
    with pytest.raises(ValueError, match="unique"):
        write_evidence(
            tmp_path / "bad",
            serial,
            {"a": [1], "b": [0]},
            outcome_event_ids={"a": ["e1"], "b": ["e1"]},
            prior=0.1,
            frequency_strength=2,
        )


class UnknownRanking(Predictor):
    def predict(self, snapshot: HistorySnapshot) -> PredictionRecord:
        return replace(super().predict(snapshot), score_semantics="NONE", raw_scores=None)


def test_unknown_ranking_origin_is_rejected() -> None:
    prefix = HistorySnapshot("t", 1, 100, ("a", "b"), ())
    replay = predict_anchor(prefix, LessonTime(1, 1, 100), days=None, adapters=[UnknownRanking()])
    with pytest.raises(ValueError, match="origin"):
        evaluate_sealed(replay, {"a": [1]}, prior=0.1, frequency_strength=2)


def test_sync_failure_leaves_no_completion_manifest(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    prefix = HistorySnapshot("t", 1, 100, ("a", "b"), ())
    replay = predict_anchor(prefix, LessonTime(1, 1, 100), days=None, adapters=[Predictor()])

    def fail_sync(_fd: int) -> None:
        raise OSError("simulated fsync failure")

    monkeypatch.setattr("buildarticle.longitudinal.durability_v2.os.fsync", fail_sync)
    destination = tmp_path / "failed"
    with pytest.raises(OSError, match="fsync"):
        write_evidence(
            destination,
            replay,
            {"a": [1]},
            outcome_event_ids={"a": ["e1"]},
            prior=0.1,
            frequency_strength=2,
        )
    assert not (destination / "manifest.json").exists()


def test_completion_sync_failure_does_not_publish_marker(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from buildarticle.longitudinal import durability_v2

    def fail_write(_path: Path, _payload: bytes) -> None:
        raise OSError("pending sync failed")

    monkeypatch.setattr(durability_v2, "write_new", fail_write)
    marker = tmp_path / "manifest.json"
    with pytest.raises(OSError, match="sync failed"):
        durability_v2.write_completion(marker, b"{}")
    assert not marker.exists()
