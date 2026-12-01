"""FSE-2 replay driver on one synthetic sealed trajectory; mock transports only, no network."""

from __future__ import annotations

import csv
import hashlib
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pytest

from buildarticle.fse.adapters.cache import TransportReply
from buildarticle.fse.replay import runner
from buildarticle.fse.replay.workflow import REPO_ROOT, REQUIRED_ARTIFACTS, REQUIRED_PAID_ARTIFACTS
from tests.fse.test_b1_cache import Log, MockTransport, _deepseek_reply, _jev_reply
from tests.fse.test_b2_ledger import _authorization, _ledger
from tests.fse.test_replay_sealed import _fixture

RUN_ID = "fse-test-run"


@dataclass
class Env:
    tmp: Path
    tid: str
    run_dir: Path
    subjects: tuple[str, ...]
    manifest: Path
    freeze_sha: str
    handoff: Path
    auth_path: Path
    ledger_path: Path
    out: Path

    def args(self, command: str, *extra: str) -> list[str]:
        return [
            command,
            "--freeze-manifest",
            str(self.manifest),
            "--freeze-sha256",
            self.freeze_sha,
            "--handoff",
            str(self.handoff),
            "--run-dir",
            str(self.run_dir),
            "--out",
            str(self.out),
            "--authorization",
            str(self.auth_path),
            "--ledger",
            str(self.ledger_path),
            *extra,
        ]

    def plan(self) -> runner.ReplayPlan:
        return runner.build_plan(
            freeze_manifest=self.manifest,
            freeze_sha256=self.freeze_sha,
            run_dir=self.run_dir,
            out_dir=self.out,
            handoff=self.handoff,
            trajectories=None,
            require_seals=True,
        )

    def ledger(self):
        auth = runner.load_authorization(self.auth_path)
        return auth, runner.open_ledger(self.ledger_path, auth, RUN_ID)


def _make_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, *, jev_cap: str = "2") -> Env:
    layout, manifest, _, seal_hash = _fixture(tmp_path)
    monkeypatch.setattr(
        "buildarticle.fse.replay.workflow.subject_glossary",
        lambda ids: {sid: f"{sid}: synthetic" for sid in ids},
    )
    authorization = _authorization(tmp_path, jev=jev_cap, deepseek="2")
    ledger_path = tmp_path / "budget.db"
    config_text = _ledger(ledger_path, authorization, run_id=RUN_ID)._config_text
    spec = json.loads(layout.spec_path.read_bytes())
    doc = json.loads(manifest.read_text(encoding="utf-8"))
    doc["run_id"] = RUN_ID
    doc["replay_contract"] = {
        "primary_window": {"kind": "days", "value": 10},
        "anchor_lessons": {layout.trajectory_id: [1, 2, 3]},
        "artifact_sha256": {
            name: hashlib.sha256((REPO_ROOT / name).read_bytes()).hexdigest()
            for name in (*REQUIRED_ARTIFACTS, *REQUIRED_PAID_ARTIFACTS)
        },
        "paid": {
            "authorization_fingerprint": authorization.fingerprint,
            "ledger_config_sha256": hashlib.sha256(config_text.encode()).hexdigest(),
            "reservation_usd": {"typesafe_jev": "0.003", "openrouter_deepseek": "0.213"},
            "billing_upper_bounds": {
                "typesafe_jev": {
                    "verified": True,
                    "evidence": "synthetic fixture only",
                    "input_tokens_max": 64000,
                    "output_tokens_max": 0,
                    "input_usd_per_million": "0.042",
                    "output_usd_per_million": "0",
                    "fees_upper_usd": "0",
                },
                "openrouter_deepseek": {
                    "verified": True,
                    "evidence": "synthetic fixture only",
                    "input_tokens_max": 1048576,
                    "output_tokens_max": 4096,
                    "input_usd_per_million": "0.20",
                    "output_usd_per_million": "0.60",
                    "fees_upper_usd": "0",
                },
            },
        },
    }
    manifest.write_text(json.dumps(doc), encoding="utf-8")
    handoff = tmp_path / "HANDOFF_FSE1.json"
    handoff.write_text(
        json.dumps(
            {
                "run_directory": str(layout.run_dir),
                "trajectories": {
                    layout.trajectory_id: {
                        "status": "SEALED",
                        "seal_file_sha256": seal_hash,
                        "spec_sha256": spec["spec_sha256"],
                    }
                },
            }
        ),
        encoding="utf-8",
    )
    return Env(
        tmp=tmp_path,
        tid=layout.trajectory_id,
        run_dir=layout.run_dir,
        subjects=tuple(spec["eligible_subjects"]),
        manifest=manifest,
        freeze_sha=hashlib.sha256(manifest.read_bytes()).hexdigest(),
        handoff=handoff,
        auth_path=tmp_path / "auth.json",
        ledger_path=ledger_path,
        out=tmp_path / "fse2",
    )


class Factory:
    """Per-unit mock transports; ``fail`` maps lesson -> exception raised on the Jev post."""

    def __init__(
        self, subjects: tuple[str, ...], *, fail: dict[int, BaseException] | None = None
    ) -> None:
        self.subjects = subjects
        self.fail = fail or {}
        self.transports: list[MockTransport] = []

    def __call__(self, ledger: Any, unit: runner.ReplayUnit) -> MockTransport:
        first: object = self.fail.get(unit.lesson_index) or TransportReply(
            200, _jev_reply(self.subjects)
        )
        transport = MockTransport(
            Log(), [first, TransportReply(200, _deepseek_reply(self.subjects))]
        )
        self.transports.append(transport)
        return transport

    @property
    def calls(self) -> int:
        return sum(t.calls for t in self.transports)


def _commit(env: Env, factory: Factory, **kwargs: Any) -> runner.CommitSummary:
    auth, ledger = env.ledger()
    return runner.commit_units(
        env.plan(),
        authorization=auth,
        ledger=ledger,
        transport_factory=factory,
        workers=kwargs.pop("workers", 2),
        backoff_s=0,
        sleep=lambda _s: None,
        log=lambda _m: None,
        **kwargs,
    )


def test_dry_run_plans_units_and_makes_no_calls(tmp_path, monkeypatch, capsys) -> None:
    env = _make_env(tmp_path, monkeypatch)
    events_before = env.ledger()[1].verify_chain().events_checked
    assert runner.main(env.args("commit", "--dry-run", "--transport", "mock")) == 0
    report = json.loads(capsys.readouterr().out)
    assert report["planned_units"] == 3
    projection = report["budget_projection"]
    assert projection["pending_units"] == 3
    assert projection["conservative_reservation_total_usd"] == "0.648"
    assert projection["jev_unknown_cost_hold_usd"] == "0.009"
    assert projection["jev_budget_feasible"] is True
    assert not env.out.exists()
    assert env.ledger()[1].verify_chain().events_checked == events_before


def test_commit_is_idempotent_and_resume_makes_no_transport_calls(tmp_path, monkeypatch) -> None:
    env = _make_env(tmp_path, monkeypatch)
    first = Factory(env.subjects)
    summary = _commit(env, first)
    assert (summary.committed_new, summary.failed, summary.reused) == (3, 0, 0)
    assert first.calls == 6
    rows = runner.read_jsonl(env.plan().commit_index)
    assert [r["status"] for r in rows] == ["COMMITTED"] * 3
    for row in rows:
        path = Path(row["destination"])
        assert row["destination_file_sha256"] == hashlib.sha256(path.read_bytes()).hexdigest()
        assert json.loads(path.read_bytes())["sha256"] == row["commit_sha256"]
        assert row["routes"]["JEV_V2_1"]["from_cache"] is False
        assert row["routes"]["DEEPSEEK_PROB"]["usage"]["cost_usd"] == pytest.approx(0.00042)
    second = Factory(env.subjects)
    resumed = _commit(env, second)
    assert (resumed.committed_new, resumed.reused, resumed.failed) == (0, 3, 0)
    assert second.calls == 0
    rows = runner.read_jsonl(env.plan().commit_index)
    assert len(rows) == 6 and all(r["commit_reused"] for r in rows[3:])


def test_failed_unit_is_recorded_others_continue_and_evaluate_refuses(
    tmp_path, monkeypatch, capsys
) -> None:
    env = _make_env(tmp_path, monkeypatch)
    factory = Factory(env.subjects, fail={2: ConnectionError("simulated outage")})
    summary = _commit(env, factory)
    assert (summary.committed_new, summary.failed, summary.stopped) == (2, 1, False)
    failed = [r for r in runner.read_jsonl(env.plan().commit_index) if r["status"] == "FAILED"]
    assert len(failed) == 1 and failed[0]["lesson_index"] == 2
    assert failed[0]["error"].startswith("TransportFailure")
    assert failed[0]["attempts"] == 1  # a sent-but-failed paid call is never re-sent
    assert not env.plan().prediction_path(env.tid, 2).exists()
    # Every Jev reservation, including the failed send, stays at risk as UNKNOWN_COST.
    _, ledger = env.ledger()
    assert ledger.open_reservations() == []
    assert ledger.committed_usd("JEV") == "0.009000000"
    # Evaluation is refused while any anchor lacks a commit, and nothing is written.
    assert runner.main(env.args("evaluate")) == 1
    report = json.loads(capsys.readouterr().out)
    assert env.tid in report["refused"]
    assert not (env.out / "evaluations" / env.tid).exists()
    # Retrying does not resend the identical failed request.
    retry = Factory(env.subjects)
    again = _commit(env, retry)
    assert again.failed == 1 and retry.calls == 0
    status = runner.status_report(env.plan(), ledger=ledger)
    assert status["trajectories"][env.tid] == {
        "expected": 3,
        "committed": 2,
        "evaluated": 0,
        "failed": 1,
    }
    jev = status["ledger"]["routes"]["typesafe_jev"]
    assert jev["replay_calls_by_status"]["UNKNOWN_COST"]["calls"] == 2


def test_transient_error_is_retried_within_the_bound(tmp_path, monkeypatch) -> None:
    env = _make_env(tmp_path, monkeypatch)
    inner = Factory(env.subjects)
    raised: list[int] = []

    def flaky(ledger: Any, unit: runner.ReplayUnit) -> MockTransport:
        if unit.lesson_index == 3 and not raised:
            raised.append(1)
            raise OSError("transient file lock")
        return inner(ledger, unit)

    summary = _commit(env, flaky, max_retries=2)
    assert (summary.committed_new, summary.failed) == (3, 0)
    row = next(r for r in runner.read_jsonl(env.plan().commit_index) if r["lesson_index"] == 3)
    assert row["attempts"] == 2 and row["attempt_errors"][0].startswith("OSError")


def test_budget_refusal_stops_new_units(tmp_path, monkeypatch) -> None:
    env = _make_env(tmp_path, monkeypatch, jev_cap="0.004")
    factory = Factory(env.subjects)
    summary = _commit(env, factory, workers=1)
    assert summary.stopped and "COMPONENT_CAP" in (summary.stop_reason or "")
    assert (summary.committed_new, summary.failed, summary.not_started) == (1, 1, 1)
    assert factory.calls == 2  # only lesson 1 reached the transport


def test_seal_digest_mismatch_fails_closed(tmp_path, monkeypatch, capsys) -> None:
    env = _make_env(tmp_path, monkeypatch)
    doc = json.loads(env.handoff.read_text(encoding="utf-8"))
    doc["trajectories"][env.tid]["seal_file_sha256"] = "0" * 64
    env.handoff.write_text(json.dumps(doc), encoding="utf-8")
    for extra in (("--dry-run",), ()):
        assert runner.main(env.args("commit", "--transport", "mock", *extra)) == 2
        assert "seal" in json.loads(capsys.readouterr().out)["error"]
    assert not env.out.exists()
    with pytest.raises(runner.DriverError, match="freeze-sha256"):
        runner.load_freeze(env.manifest, "f" * 64)


def test_mock_transport_is_refused_for_non_test_manifest(tmp_path, monkeypatch, capsys) -> None:
    env = _make_env(tmp_path, monkeypatch)
    doc = json.loads(env.manifest.read_text(encoding="utf-8"))
    doc.pop("test_only")
    env.manifest.write_text(json.dumps(doc), encoding="utf-8")
    env.freeze_sha = hashlib.sha256(env.manifest.read_bytes()).hexdigest()
    assert runner.main(env.args("commit", "--transport", "mock")) == 2
    assert "test_only" in json.loads(capsys.readouterr().out)["error"]


def test_cli_commit_evaluate_status_export(tmp_path, monkeypatch, capsys) -> None:
    env = _make_env(tmp_path, monkeypatch)
    assert runner.main(env.args("commit", "--transport", "mock", "--workers", "3")) == 0
    assert json.loads(capsys.readouterr().out)["committed_new"] == 3
    assert runner.main(env.args("evaluate")) == 0
    capsys.readouterr()
    evaluation = env.plan().evaluation_path(env.tid, 2)
    original = evaluation.read_bytes()
    assert runner.main(env.args("evaluate")) == 0  # idempotent: same bytes, no new index rows
    capsys.readouterr()
    assert evaluation.read_bytes() == original
    assert len(runner.read_jsonl(env.plan().evaluation_index)) == 3
    evaluation.write_bytes(original.replace(b'"lesson_index":2', b'"lesson_index":9'))
    assert runner.main(env.args("evaluate")) == 2  # never overwritten with different content
    capsys.readouterr()
    evaluation.write_bytes(original)

    assert runner.main(env.args("status")) == 0
    status = json.loads(capsys.readouterr().out)
    assert status["trajectories"][env.tid] == {
        "expected": 3,
        "committed": 3,
        "evaluated": 3,
        "failed": 0,
    }
    assert status["ledger"]["chain_ok"] is True

    assert runner.main(env.args("export")) == 0
    exported = json.loads(capsys.readouterr().out)
    n_subjects = len(env.subjects)
    assert exported["prediction_rows"] == 3 * 7 * n_subjects
    assert exported["paid_call_rows"] == 6
    tables = env.out / "tables"
    with (tables / "predictions_long.csv").open(encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        assert tuple(reader.fieldnames or ()) == runner.PREDICTION_COLUMNS
        rows = list(reader)
    by_model: dict[str, list[dict[str, str]]] = {}
    for row in rows:
        by_model.setdefault(row["model"], []).append(row)
    assert set(by_model) == set(runner.MODELS)
    for row in by_model["JEV_V2_1"]:
        assert row["is_probability_valid"] == "False" and row["probability_or_null"] == ""
        assert row["score_semantics"] == "ORDINAL"
    assert all(r["is_probability_valid"] == "False" for r in by_model["B0"])
    assert all(r["rank_within_anchor"] == "1" for r in by_model["B0"])  # full tie, no id order
    for model in ("P_FULL", "B1", "B2", "B3", "DEEPSEEK_PROB"):
        assert all(
            r["is_probability_valid"] == "True" and r["probability_or_null"] == r["score"]
            for r in by_model[model]
        )
    first = rows[0]
    assert first["cell"] and first["profile"] and first["calendar"] and first["replicate"]
    with (tables / "paid_calls.csv").open(encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        assert tuple(reader.fieldnames or ()) == runner.PAID_CALL_COLUMNS
        paid = list(reader)
    jev_rows = [r for r in paid if r["route"] == "typesafe_jev"]
    assert len(jev_rows) == 3 and all(r["cost_usd_reported"] == "" for r in jev_rows)
    assert all(r["from_cache"] == "False" and r["http_status"] == "200" for r in paid)
    assert (tables / "predictions_long.jsonl").exists() and (tables / "paid_calls.jsonl").exists()
