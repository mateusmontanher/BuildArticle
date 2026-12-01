"""Integrated replay uses only synthetic trajectories and performs no paid calls."""

import hashlib
import http.client
import json
from pathlib import Path

import pytest

from buildarticle.fse.adapters.cache import TransportReply
from buildarticle.fse.replay.sealed import ReplayAnchorError
from buildarticle.fse.replay.transport import LedgerBoundHttpsTransport
from buildarticle.fse.replay.workflow import (
    REPO_ROOT,
    REQUIRED_ARTIFACTS,
    REQUIRED_PAID_ARTIFACTS,
    commit_local,
    commit_primary,
    evaluate_local,
    evaluate_primary,
)
from tests.fse.test_b1_cache import Log, MockTransport, _deepseek_reply, _jev_reply
from tests.fse.test_b2_ledger import _authorization, _ledger
from tests.fse.test_replay_sealed import _fixture
from tests.fse.test_replay_transport import FakeConnection, FakeResponse


def test_local_replay_freeze_policy_and_prequential_commit(tmp_path: Path) -> None:
    layout, manifest, _, seal_hash = _fixture(tmp_path)
    doc = json.loads(manifest.read_text(encoding="utf-8"))
    doc["replay_contract"] = {
        "primary_window": {"kind": "days", "value": 5},
        "anchor_lessons": {layout.trajectory_id: [1, 2, 3]},
        "artifact_sha256": {
            name: hashlib.sha256((REPO_ROOT / name).read_bytes()).hexdigest()
            for name in REQUIRED_ARTIFACTS
        },
    }
    manifest.write_text(json.dumps(doc), encoding="utf-8")
    freeze_hash = hashlib.sha256(manifest.read_bytes()).hexdigest()
    path = tmp_path / "predictions.json"
    kwargs = dict(
        layout=layout,
        lesson_index=2,
        freeze_manifest=manifest,
        freeze_sha256=freeze_hash,
        seal_sha256=seal_hash,
    )
    digest = commit_local(**kwargs, destination=path)
    result = evaluate_local(**kwargs, prediction_path=path, prediction_sha256=digest)
    assert set(result["concordance"]) == {"P", "B0", "B1", "B2", "B3"}
    assert sum(map(len, result["outcomes"].values())) == 8
    with pytest.raises(ReplayAnchorError, match="retained hash"):
        evaluate_local(**kwargs, prediction_path=path, prediction_sha256="0" * 64)
    with pytest.raises(ReplayAnchorError, match="approved primary anchor"):
        commit_local(**{**kwargs, "lesson_index": 4}, destination=tmp_path / "other.json")


def test_replay_refuses_unbound_code_and_policy(tmp_path: Path) -> None:
    layout, manifest, freeze_hash, seal_hash = _fixture(tmp_path)
    with pytest.raises(ReplayAnchorError, match="replay contract"):
        commit_local(
            layout,
            lesson_index=1,
            freeze_manifest=manifest,
            freeze_sha256=freeze_hash,
            seal_sha256=seal_hash,
            destination=tmp_path / "no.json",
        )


@pytest.mark.parametrize("use_bound_http", [False, True])
def test_seven_model_commit_precedes_evaluation_with_mock_paid_transports(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, use_bound_http: bool
) -> None:
    layout, manifest, _, seal_hash = _fixture(tmp_path)
    authorization = _authorization(tmp_path, jev="2", deepseek="2")
    ledger = _ledger(tmp_path / "budget.db", authorization)
    spec = json.loads(layout.spec_path.read_bytes())
    subjects = tuple(spec["eligible_subjects"])
    monkeypatch.setattr(
        "buildarticle.fse.replay.workflow.subject_glossary",
        lambda ids: {sid: f"{sid}: synthetic" for sid in ids},
    )
    if use_bound_http:

        class FakeProviderConnection(FakeConnection):
            def getresponse(self):
                return FakeResponse(
                    _jev_reply(subjects)
                    if self.host == "api.typesafe.ai"
                    else _deepseek_reply(subjects)
                )

        FakeConnection.instances.clear()
        monkeypatch.setattr(http.client, "HTTPSConnection", FakeProviderConnection)
        monkeypatch.setenv("JEV_API_KEY", "fake-jev-key")
        monkeypatch.setenv("OPENROUTER_API_KEY", "fake-deepseek-key")
        transport = LedgerBoundHttpsTransport(ledger)
    else:
        transport = MockTransport(
            Log(),
            [
                TransportReply(200, _jev_reply(subjects)),
                TransportReply(200, _deepseek_reply(subjects)),
            ],
        )

    def calls():
        return len(FakeConnection.instances) if use_bound_http else transport.calls

    doc = json.loads(manifest.read_text(encoding="utf-8"))
    doc["replay_contract"] = {
        "primary_window": {"kind": "days", "value": 5},
        "anchor_lessons": {layout.trajectory_id: [2]},
        "artifact_sha256": {
            name: hashlib.sha256((REPO_ROOT / name).read_bytes()).hexdigest()
            for name in (*REQUIRED_ARTIFACTS, *REQUIRED_PAID_ARTIFACTS)
        },
        "paid": {
            "authorization_fingerprint": authorization.fingerprint,
            "ledger_config_sha256": hashlib.sha256(ledger._config_text.encode()).hexdigest(),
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
    doc["replay_contract"]["paid"]["reservation_usd"]["openrouter_deepseek"] = "0.01"
    manifest.write_text(json.dumps(doc), encoding="utf-8")
    underfunded_hash = hashlib.sha256(manifest.read_bytes()).hexdigest()
    with pytest.raises(ReplayAnchorError, match="reservation below"):
        commit_primary(
            layout,
            lesson_index=2,
            freeze_manifest=manifest,
            freeze_sha256=underfunded_hash,
            seal_sha256=seal_hash,
            destination=tmp_path / "underfunded.json",
            cache_path=tmp_path / "cache",
            authorization=authorization,
            ledger=ledger,
            transport=transport,
        )
    assert calls() == 0
    doc["replay_contract"]["paid"]["reservation_usd"]["openrouter_deepseek"] = "0.213"
    manifest.write_text(json.dumps(doc), encoding="utf-8")
    freeze_hash = hashlib.sha256(manifest.read_bytes()).hexdigest()
    kwargs = dict(
        layout=layout,
        lesson_index=2,
        freeze_manifest=manifest,
        freeze_sha256=freeze_hash,
        seal_sha256=seal_hash,
    )
    dest = tmp_path / "primary.json"
    digest = commit_primary(
        **kwargs,
        destination=dest,
        cache_path=tmp_path / "cache",
        authorization=authorization,
        ledger=ledger,
        transport=transport,
    )
    result = evaluate_primary(**kwargs, prediction_path=dest, prediction_sha256=digest)
    assert set(result["concordance"]) == {
        "P_FULL",
        "B0",
        "B1",
        "B2",
        "B3",
        "JEV_V2_1",
        "DEEPSEEK_PROB",
    }
    assert calls() == 2
    assert ledger.verify_chain().ok
    assert (
        commit_primary(
            **kwargs,
            destination=dest,
            cache_path=tmp_path / "cache",
            authorization=authorization,
            ledger=ledger,
            transport=transport,
        )
        == digest
    )
    assert calls() == 2
