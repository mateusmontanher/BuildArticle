"""B1.3: content-keyed cache and budget-gated runner for paid FSE requests (fake transport only)."""

from __future__ import annotations

import dataclasses
import hashlib
import json
import os
from collections.abc import Mapping
from pathlib import Path
from typing import Any

import pytest

from buildarticle.fse.adapters import cache as ca
from buildarticle.fse.adapters import payload as pl
from buildarticle.fse.adapters import requests as rq
from buildarticle.fse.adapters.replies import DeepSeekReplyPolicy, JevReplyPolicy
from buildarticle.longitudinal.adapters import jev_adapter as jev

from .test_b1_fixtures import REPO_ROOT, build_snapshot, taxonomy_subject_ids

REAL_IDS = taxonomy_subject_ids(21)
PROVIDERS = REPO_ROOT / "configs" / "fse" / "providers_v1.json"


class Log:
    """One ordered log shared by the ledger and the transport (the order is what is tested)."""

    def __init__(self) -> None:
        self.events: list[str] = []


class FakeLedger:
    def __init__(
        self,
        log: Log,
        *,
        authorize_error: BaseException | None = None,
        reserve_error: BaseException | None = None,
        reserve_grants: bool = True,
    ) -> None:
        self._log = log
        self._authorize_error = authorize_error
        self._reserve_error = reserve_error
        self._grants = reserve_grants
        self.reserved: list[tuple[str, str]] = []
        self.settled: list[tuple[object, ca.Usage | None]] = []

    def authorize(self, route: str, key: str) -> None:
        self._log.events.append("authorize")
        if self._authorize_error is not None:
            raise self._authorize_error

    def reserve(self, route: str, key: str) -> object | None:
        self._log.events.append("reserve")
        if self._reserve_error is not None:
            raise self._reserve_error
        if not self._grants:
            return None
        self.reserved.append((route, key))
        return ("token", len(self.reserved))

    def settle(self, token: object, usage: ca.Usage | None) -> None:
        self._log.events.append("settle")
        self.settled.append((token, usage))


class MockTransport:
    """Records every byte string it receives. Never opens a socket."""

    def __init__(self, log: Log, replies: list[object] | None = None) -> None:
        self._log = log
        self._replies = list(replies or [])
        self.received: list[bytes] = []
        self.urls: list[str] = []
        self.headers: list[Mapping[str, str]] = []

    @property
    def calls(self) -> int:
        return len(self.received)

    def post(self, url: str, body: bytes, headers: Mapping[str, str]) -> ca.TransportReply:
        self._log.events.append("transport")
        self.received.append(bytes(body))
        self.urls.append(url)
        self.headers.append(dict(headers))
        if not self._replies:
            raise AssertionError("unexpected transport call")
        item = self._replies.pop(0)
        if isinstance(item, BaseException):
            raise item
        assert isinstance(item, ca.TransportReply)
        return item


def _deepseek_content(subjects: tuple[str, ...]) -> str:
    return json.dumps(
        {
            "predictions": [
                {"subject_id": sid, "error_probability": 0.25 + 0.01 * i}
                for i, sid in enumerate(subjects)
            ]
        }
    )


def _deepseek_reply(
    subjects: tuple[str, ...],
    *,
    model: str = "deepseek/deepseek-v4.1-flash-1017",
    provider: str | None = "DeepInfra",
    usage: object = None,
    include_usage: bool = True,
) -> bytes:
    doc: dict[str, Any] = {
        "id": "gen-1",
        "model": model,
        "choices": [
            {
                "finish_reason": "stop",
                "message": {"role": "assistant", "content": _deepseek_content(subjects)},
            }
        ],
    }
    if provider is not None:
        doc["provider"] = provider
    if include_usage:
        doc["usage"] = (
            {"prompt_tokens": 1200, "completion_tokens": 90, "cost": 0.00042}
            if usage is None
            else usage
        )
    return json.dumps(doc).encode("utf-8")


def _jev_reply(subjects: tuple[str, ...], *, model: str = "jev-1.14.0") -> bytes:
    answers = {
        f"error_next__{sid}": {"type": "noul", "noul": 0.1 + 0.02 * i}
        for i, sid in enumerate(subjects)
    }
    return json.dumps(
        {
            "model": model,
            "answers": answers,
            "usage": {"input_tokens": 3100, "output_tokens": 40},
        }
    ).encode("utf-8")


def _deepseek_request(snapshot_completed: int = 6) -> rq.PreparedRequest:
    cfg = rq.load_deepseek_route(PROVIDERS)
    glossary = dict(jev.subject_glossary(REAL_IDS))
    payload = pl.build_payload(build_snapshot(REAL_IDS, snapshot_completed))
    return rq.build_deepseek_request(cfg, payload, glossary)


def _deepseek_policy() -> DeepSeekReplyPolicy:
    return DeepSeekReplyPolicy(
        expected_model="deepseek/deepseek-v4.1-flash-1017",
        expected_provider="DeepInfra",
        subject_ids=tuple(sorted(REAL_IDS)),
    )


def _runner(
    tmp_path: Path,
    transport: MockTransport,
    ledger: FakeLedger,
    *,
    replace: Any = None,
) -> tuple[ca.PaidCallRunner, ca.ResponseStore]:
    store = (
        ca.ResponseStore(tmp_path / "store", replace=replace)
        if replace is not None
        else ca.ResponseStore(tmp_path / "store")
    )
    runner = ca.PaidCallRunner(
        store=store,
        transport=transport,
        authorize=ledger.authorize,
        reserve=ledger.reserve,
        settle=ledger.settle,
    )
    return runner, store


def _ok_transport(log: Log, *, times: int = 1) -> MockTransport:
    subjects = tuple(sorted(REAL_IDS))
    return MockTransport(log, [ca.TransportReply(200, _deepseek_reply(subjects))] * times)


def test_second_identical_request_does_not_call_the_transport(tmp_path: Path) -> None:
    log = Log()
    transport = _ok_transport(log)
    ledger = FakeLedger(log)
    runner, _ = _runner(tmp_path, transport, ledger)
    req = _deepseek_request()
    first = runner.call(req, _deepseek_policy())
    second = runner.call(req, _deepseek_policy())
    assert transport.calls == 1
    assert first.from_cache is False
    assert second.from_cache is True
    assert second.value == first.value
    assert len(ledger.reserved) == 1 and len(ledger.settled) == 1


def test_a_different_body_calls_the_transport(tmp_path: Path) -> None:
    log = Log()
    subjects = tuple(sorted(REAL_IDS))
    transport = MockTransport(
        log,
        [
            ca.TransportReply(200, _deepseek_reply(subjects)),
            ca.TransportReply(200, _deepseek_reply(subjects)),
        ],
    )
    runner, _ = _runner(tmp_path, transport, FakeLedger(log))
    runner.call(_deepseek_request(6), _deepseek_policy())
    runner.call(_deepseek_request(7), _deepseek_policy())
    assert transport.calls == 2


def test_posted_bytes_equal_the_hashed_and_stored_bytes(tmp_path: Path) -> None:
    log = Log()
    subjects = tuple(sorted(REAL_IDS))
    reply_bytes = _deepseek_reply(subjects)
    transport = MockTransport(log, [ca.TransportReply(200, reply_bytes)])
    runner, store = _runner(tmp_path, transport, FakeLedger(log))
    req = _deepseek_request()
    outcome = runner.call(req, _deepseek_policy())
    posted = transport.received[0]
    assert posted == req.body
    assert hashlib.sha256(posted).hexdigest() == req.body_sha256
    stored_request = (tmp_path / "store" / "requests" / f"{req.body_sha256}.bin").read_bytes()
    assert stored_request == req.body == posted
    assert transport.urls == [req.url]
    assert transport.headers == [req.headers]
    assert "Authorization" not in transport.headers[0]
    assert outcome.body == reply_bytes
    reply_sha = hashlib.sha256(reply_bytes).hexdigest()
    assert (tmp_path / "store" / "replies" / f"{reply_sha}.bin").read_bytes() == reply_bytes
    assert (
        rq.request_key(
            route=req.route, model=req.model, configuration=req.configuration, body=posted
        )
        == req.request_key
    )
    assert store.load_record(req.request_key) is not None


def test_authorization_and_reservation_happen_before_the_send(tmp_path: Path) -> None:
    log = Log()
    transport = _ok_transport(log)
    runner, _ = _runner(tmp_path, transport, FakeLedger(log))
    runner.call(_deepseek_request(), _deepseek_policy())
    assert log.events == ["authorize", "reserve", "transport", "settle"]


def test_missing_reservation_raises_and_sends_nothing(tmp_path: Path) -> None:
    log = Log()
    transport = _ok_transport(log)
    ledger = FakeLedger(log, reserve_grants=False)
    runner, store = _runner(tmp_path, transport, ledger)
    req = _deepseek_request()
    with pytest.raises(ca.ReservationRequired):
        runner.call(req, _deepseek_policy())
    assert transport.calls == 0
    assert log.events == ["authorize", "reserve"]
    assert store.load_record(req.request_key) is None  # nothing sent, so a later retry is possible


def test_budget_refusal_propagates_and_sends_nothing(tmp_path: Path) -> None:
    log = Log()
    transport = _ok_transport(log)
    ledger = FakeLedger(log, reserve_error=RuntimeError("budget refused"))
    runner, _ = _runner(tmp_path, transport, ledger)
    with pytest.raises(RuntimeError, match="budget refused"):
        runner.call(_deepseek_request(), _deepseek_policy())
    assert transport.calls == 0


def test_authorization_refusal_runs_before_any_reservation(tmp_path: Path) -> None:
    log = Log()
    transport = _ok_transport(log)
    ledger = FakeLedger(log, authorize_error=PermissionError("no approval record"))
    runner, _ = _runner(tmp_path, transport, ledger)
    with pytest.raises(PermissionError):
        runner.call(_deepseek_request(), _deepseek_policy())
    assert transport.calls == 0
    assert log.events == ["authorize"]


def test_non_paid_route_is_refused(tmp_path: Path) -> None:
    log = Log()
    transport = _ok_transport(log)
    runner, _ = _runner(tmp_path, transport, FakeLedger(log))
    req = dataclasses.replace(_deepseek_request(), route="haiku_subagent_subscription")
    with pytest.raises(ca.CacheError, match="paid competitor"):
        runner.call(req, _deepseek_policy())
    assert transport.calls == 0


def test_tampered_request_bytes_are_refused(tmp_path: Path) -> None:
    log = Log()
    transport = _ok_transport(log)
    runner, _ = _runner(tmp_path, transport, FakeLedger(log))
    req = _deepseek_request()
    tampered = dataclasses.replace(req, body=req.body.replace(b" ", b"", 1) + b"\n")
    with pytest.raises(ca.CacheError, match="differ from body_sha256"):
        runner.call(tampered, _deepseek_policy())
    assert transport.calls == 0


def test_wrong_model_is_rejected_recorded_and_not_resent(tmp_path: Path) -> None:
    log = Log()
    subjects = tuple(sorted(REAL_IDS))
    wrong = _deepseek_reply(subjects, model="deepseek/other-model")
    transport = MockTransport(log, [ca.TransportReply(200, wrong)])
    ledger = FakeLedger(log)
    runner, store = _runner(tmp_path, transport, ledger)
    req = _deepseek_request()
    with pytest.raises(ca.ReplyRejected, match="MODEL_MISMATCH:deepseek/other-model"):
        runner.call(req, _deepseek_policy())
    record = store.load_record(req.request_key)
    assert record is not None
    assert record["validation"] == {
        "verdict": "REJECTED",
        "reason": "MODEL_MISMATCH:deepseek/other-model",
    }
    assert len(ledger.settled) == 1  # the paid reply is still settled
    with pytest.raises(ca.ReplyRejected, match="MODEL_MISMATCH"):
        runner.call(req, _deepseek_policy())
    assert transport.calls == 1


@pytest.mark.parametrize(
    ("provider", "reason"),
    [
        ("Novita", "PROVIDER_MISMATCH:Novita"),
        ("<script>", "PROVIDER_MISMATCH:<unsafe>"),
        (None, "PROVIDER_MISSING"),
    ],
)
def test_wrong_or_missing_provider_is_rejected_and_recorded(
    tmp_path: Path, provider: str | None, reason: str
) -> None:
    log = Log()
    subjects = tuple(sorted(REAL_IDS))
    transport = MockTransport(
        log, [ca.TransportReply(200, _deepseek_reply(subjects, provider=provider))]
    )
    runner, store = _runner(tmp_path, transport, FakeLedger(log))
    req = _deepseek_request()
    with pytest.raises(ca.ReplyRejected) as info:
        runner.call(req, _deepseek_policy())
    assert info.value.reason == reason
    record = store.load_record(req.request_key)
    assert record is not None and record["validation"]["reason"] == reason


def test_unknown_usage_is_stored_as_none_never_zero(tmp_path: Path) -> None:
    log = Log()
    subjects = tuple(sorted(REAL_IDS))
    transport = MockTransport(
        log, [ca.TransportReply(200, _deepseek_reply(subjects, include_usage=False))]
    )
    ledger = FakeLedger(log)
    runner, store = _runner(tmp_path, transport, ledger)
    req = _deepseek_request()
    outcome = runner.call(req, _deepseek_policy())
    assert outcome.usage is None
    assert ledger.settled[0][1] is None
    record = store.load_record(req.request_key)
    assert record is not None and record["usage"] is None


def test_partially_known_usage_keeps_unknown_fields_as_none(tmp_path: Path) -> None:
    log = Log()
    subjects = tuple(sorted(REAL_IDS))
    partial = {"prompt_tokens": 1200}
    transport = MockTransport(
        log, [ca.TransportReply(200, _deepseek_reply(subjects, usage=partial))]
    )
    ledger = FakeLedger(log)
    runner, _ = _runner(tmp_path, transport, ledger)
    outcome = runner.call(_deepseek_request(), _deepseek_policy())
    assert outcome.usage == ca.Usage(input_tokens=1200, output_tokens=None, cost_usd=None)
    assert ledger.settled[0][1] == outcome.usage


def test_known_usage_is_settled_with_the_reported_values(tmp_path: Path) -> None:
    log = Log()
    transport = _ok_transport(log)
    ledger = FakeLedger(log)
    runner, _ = _runner(tmp_path, transport, ledger)
    outcome = runner.call(_deepseek_request(), _deepseek_policy())
    assert outcome.usage == ca.Usage(input_tokens=1200, output_tokens=90, cost_usd=0.00042)
    assert ledger.settled[0][1] == outcome.usage


def test_transport_failure_settles_unknown_and_blocks_a_resend(tmp_path: Path) -> None:
    log = Log()
    transport = MockTransport(log, [ConnectionError("reset by peer")])
    ledger = FakeLedger(log)
    runner, store = _runner(tmp_path, transport, ledger)
    req = _deepseek_request()
    with pytest.raises(ca.TransportFailure, match="ConnectionError"):
        runner.call(req, _deepseek_policy())
    assert ledger.settled == [(("token", 1), None)]  # billing unknown is stored as None
    record = store.load_record(req.request_key)
    assert record is not None and record["state"] == "TRANSPORT_FAILED"
    with pytest.raises(ca.AttemptBlocked):
        runner.call(req, _deepseek_policy())
    assert transport.calls == 1


def test_an_open_attempt_left_by_a_crash_blocks_a_resend(tmp_path: Path) -> None:
    log = Log()
    transport = _ok_transport(log)
    runner, store = _runner(tmp_path, transport, FakeLedger(log))
    req = _deepseek_request()
    store.write_request(req.body_sha256, req.body)
    store.open_attempt(
        req.request_key,
        {
            "schema": ca.RECORD_SCHEMA,
            "request_key": req.request_key,
            "route": req.route,
            "model": req.model,
            "state": "OPEN",
            "body_sha256": req.body_sha256,
            "configuration_sha256": req.configuration_sha256,
            "http_status": None,
            "reply_sha256": None,
            "usage": None,
            "error_class": None,
            "validation": None,
        },
    )
    with pytest.raises(ca.AttemptBlocked):
        runner.call(req, _deepseek_policy())
    assert transport.calls == 0


def test_a_failed_record_write_after_the_send_still_settles_and_blocks(tmp_path: Path) -> None:
    log = Log()
    transport = _ok_transport(log)
    ledger = FakeLedger(log)
    req = _deepseek_request()
    record_name = f"{req.request_key}.json"

    def replace_fails_on_the_responded_record(src: str, dst: str) -> None:
        # Fail only the write that would store the RESPONDED state (the new content is in src).
        is_record = os.path.basename(dst) == record_name
        if is_record and json.loads(Path(src).read_bytes())["state"] == "RESPONDED":
            raise OSError("disk full")
        os.replace(src, dst)

    runner, store = _runner(
        tmp_path, transport, ledger, replace=replace_fails_on_the_responded_record
    )
    with pytest.raises(OSError, match="disk full"):
        runner.call(req, _deepseek_policy())
    assert len(ledger.settled) == 1 and ledger.settled[0][1] is not None  # money was recorded
    record = store.load_record(req.request_key)
    assert record is not None and record["state"] == "OPEN"
    with pytest.raises(ca.AttemptBlocked):
        runner.call(req, _deepseek_policy())
    assert transport.calls == 1


def test_no_temporary_files_remain_after_a_successful_call(tmp_path: Path) -> None:
    log = Log()
    transport = _ok_transport(log)
    runner, _ = _runner(tmp_path, transport, FakeLedger(log))
    runner.call(_deepseek_request(), _deepseek_policy())
    leftovers = [p for p in (tmp_path / "store").rglob("*") if p.name.startswith(".tmp-")]
    assert leftovers == []


def test_jev_round_trip_validates_scores_and_records_tokens(tmp_path: Path) -> None:
    log = Log()
    cfg = rq.fse_jev_route()
    glossary = dict(jev.subject_glossary(REAL_IDS))
    payload = pl.build_payload(build_snapshot(REAL_IDS, 6))
    req = rq.build_jev_request(cfg, payload, glossary)
    subjects = tuple(sorted(REAL_IDS))
    transport = MockTransport(log, [ca.TransportReply(200, _jev_reply(subjects))])
    ledger = FakeLedger(log)
    runner, _ = _runner(tmp_path, transport, ledger)
    policy = JevReplyPolicy(expected_model="jev-1.14.0", subject_ids=subjects)
    outcome = runner.call(req, policy)
    assert set(outcome.value.scores) == set(subjects)
    assert outcome.usage == ca.Usage(input_tokens=3100, output_tokens=40, cost_usd=None)
    assert transport.urls == ["https://api.typesafe.ai/v1/systemone"]
    assert transport.received[0] == req.body


def test_jev_model_mismatch_is_recorded(tmp_path: Path) -> None:
    log = Log()
    cfg = rq.fse_jev_route()
    glossary = dict(jev.subject_glossary(REAL_IDS))
    req = rq.build_jev_request(cfg, pl.build_payload(build_snapshot(REAL_IDS, 6)), glossary)
    subjects = tuple(sorted(REAL_IDS))
    transport = MockTransport(
        log, [ca.TransportReply(200, _jev_reply(subjects, model="jev-latest"))]
    )
    runner, store = _runner(tmp_path, transport, FakeLedger(log))
    policy = JevReplyPolicy(expected_model="jev-1.14.0", subject_ids=subjects)
    with pytest.raises(ca.ReplyRejected, match="MODEL_MISMATCH:jev-latest"):
        runner.call(req, policy)
    record = store.load_record(req.request_key)
    assert record is not None and record["validation"]["verdict"] == "REJECTED"
