"""Status checkpoints must fail closed and never create or disclose learner responses."""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[2]
MODULE_PATH = ROOT / "scripts/fse_handoff_status.py"
spec = importlib.util.spec_from_file_location("handoff_status_test_module", MODULE_PATH)
assert spec is not None and spec.loader is not None
status = importlib.util.module_from_spec(spec)
spec.loader.exec_module(status)


def fixture_snapshot(monkeypatch, tmp_path):
    run = tmp_path / "fse1" / "trajectories"
    design = {"totals": {"trajectories": 8, "lessons": 594, "outcomes": 4752}}
    manifest = {
        "run_dir": str(run.resolve()),
        "run_id": "run",
        "freeze_id": "freeze",
        "commit": "a" * 40,
    }
    monkeypatch.setattr(
        status, "verify_freeze", lambda *_: {"manifest": manifest, "design": design}
    )
    monkeypatch.setattr(status, "verify_spec", lambda *_: None)
    monkeypatch.setattr(status, "read_json_object", lambda p: {"spec_sha256": "b" * 64})
    monkeypatch.setattr(status, "spec_from_document", lambda d: SimpleNamespace(n_lessons=100))
    monkeypatch.setattr(
        status, "verify_trajectory", lambda *_: {"committed_lessons": 0, "sealed": False}
    )
    return run, manifest


def test_draft_has_all_trajectories_and_no_invented_cost(monkeypatch, tmp_path):
    run, _ = fixture_snapshot(monkeypatch, tmp_path)
    doc = status.snapshot(run, tmp_path / "freeze", "c" * 64, tmp_path / "design")
    assert doc["status"] == "PARTIAL" and doc["committed_lessons"] == 0
    assert len(doc["trajectories"]) == 8
    assert all(t["status"] == "NOT_STARTED" for t in doc["trajectories"].values())
    assert doc["cost"]["claude_code_actual"] is None
    assert not run.exists()


def test_rejects_missing_freeze_identity(monkeypatch, tmp_path):
    run, manifest = fixture_snapshot(monkeypatch, tmp_path)
    manifest["commit"] = ""
    with pytest.raises(status.FseIntegrityError, match="commit SHA"):
        status.snapshot(run, tmp_path / "freeze", "c" * 64, tmp_path / "design")


def test_refuses_torn_attempt_ledger(monkeypatch, tmp_path):
    run, _ = fixture_snapshot(monkeypatch, tmp_path)
    ledger = run / "generation" / "A1-R1" / "attempts.jsonl"
    ledger.parent.mkdir(parents=True)
    ledger.write_bytes(b'{"seq":0}')
    with pytest.raises(status.FseIntegrityError, match="torn"):
        status.snapshot(run, tmp_path / "freeze", "c" * 64, tmp_path / "design")


def test_atomic_json_replaces_prior_checkpoint(tmp_path):
    output = tmp_path / "HANDOFF_FSE1.json"
    status.write_atomic(output, {"status": "PARTIAL"})
    status.write_atomic(output, {"status": "COMPLETE"})
    assert json.loads(output.read_text(encoding="utf-8")) == {"status": "COMPLETE"}
    assert list(tmp_path.iterdir()) == [output]


def test_reports_open_render_and_response_without_reading_answer(monkeypatch, tmp_path):
    run, _ = fixture_snapshot(monkeypatch, tmp_path)
    core = {
        "format": "fse-simulator-request-v1",
        "lesson_index": 1,
        "steering_mode": "INTENDED_OUTCOME",
        "prompt_version": "test",
        "prompt_sha256": "x",
        "system_prompt": "x",
        "lesson_instruction": "x",
        "expected": [],
    }
    response_path = run / "generation" / "A1-R1" / "responses" / "d001_response.json"
    request = {
        **core,
        "attempt": 1,
        "response_path": str(response_path),
        "request_core_sha256": status.c.sha256_of_json(core),
        "prompt_file_sha256": status.prompt_file_sha256(status.PROMPT_FILE),
        "worker_instructions": status.WORKER_INSTRUCTIONS,
    }
    event = {
        "event": "request_written",
        "lesson_index": 1,
        "attempt": 1,
        "content_sha256": request["request_core_sha256"],
    }
    monkeypatch.setattr(
        status,
        "read_json_object",
        lambda p: request if "requests" in p.parts else {"spec_sha256": "b" * 64},
    )

    class FakeLedger:
        def __init__(self, path, tid):
            self.tid = tid

        def rows(self):
            return [event] if self.tid == "A1-R1" else []

        def head_sha256(self):
            return "c" * 64

    monkeypatch.setattr(status, "AttemptLedger", FakeLedger)
    doc = status.snapshot(run, tmp_path / "freeze", "c" * 64, tmp_path / "design")
    assert doc["trajectories"]["A1-R1"]["status"] == "WAITING_FOR_RENDER"
    response = Path(doc["trajectories"]["A1-R1"]["response_path"])
    response.parent.mkdir(parents=True)
    response.write_text("unexamined private response", encoding="utf-8")
    doc = status.snapshot(run, tmp_path / "freeze", "c" * 64, tmp_path / "design")
    assert doc["trajectories"]["A1-R1"]["status"] == "RESPONSE_PENDING_INGEST"
    assert "unexamined private response" not in json.dumps(doc)
    request["lesson_instruction"] = "tampered"
    with pytest.raises(status.FseIntegrityError, match="pending request"):
        status.snapshot(run, tmp_path / "freeze", "c" * 64, tmp_path / "design")
