"""HTTPS transport contract with fake connections only; no provider traffic."""

import dataclasses
import http.client

import pytest

from buildarticle.fse.adapters import payload, requests
from buildarticle.fse.adapters.replies import DeepSeekReplyPolicy, JevReplyPolicy
from buildarticle.fse.replay.paid_ledger import ledger_backed_runner
from buildarticle.fse.replay.transport import HttpTransportError, LedgerBoundHttpsTransport
from buildarticle.longitudinal.adapters.jev_adapter import subject_glossary
from tests.fse.test_b1_cache import (
    REAL_IDS,
    _deepseek_reply,
    _deepseek_request,
    _jev_reply,
)
from tests.fse.test_b1_fixtures import build_snapshot
from tests.fse.test_b2_ledger import _authorization, _ledger


class FakeResponse:
    status = 200

    def __init__(self, body: bytes) -> None:
        self.body = body

    def read(self, limit: int) -> bytes:
        return self.body[:limit]


class FakeConnection:
    instances = []
    response_body = b""

    def __init__(self, host: str, timeout: float) -> None:
        self.host, self.timeout, self.sent, self.closed = host, timeout, None, False
        self.instances.append(self)

    def request(self, method, path, body, headers):
        self.sent = method, path, body, headers

    def getresponse(self):
        return FakeResponse(self.response_body)

    def close(self):
        self.closed = True


@pytest.mark.parametrize("route", ["typesafe_jev", "openrouter_deepseek"])
def test_bound_http_transport_is_ledger_gated_and_cached(tmp_path, monkeypatch, route):
    auth = _authorization(tmp_path, jev="2", deepseek="2")
    ledger = _ledger(tmp_path / "budget.db", auth)
    monkeypatch.setattr(http.client, "HTTPSConnection", FakeConnection)
    monkeypatch.setenv("JEV_API_KEY", "test-key-jev")
    monkeypatch.setenv("OPENROUTER_API_KEY", "test-key-deep")
    FakeConnection.instances.clear()
    if route == "typesafe_jev":
        request = requests.build_jev_request(
            requests.fse_jev_route(),
            payload.build_payload(build_snapshot(REAL_IDS, 1)),
            dict(subject_glossary(REAL_IDS)),
        )
        policy = JevReplyPolicy("jev-1.14.0", REAL_IDS)
        FakeConnection.response_body = _jev_reply(REAL_IDS)
        expected_host, expected_path, key = "api.typesafe.ai", "/v1/systemone", "test-key-jev"
    else:
        request = _deepseek_request(1)
        policy = DeepSeekReplyPolicy("deepseek/deepseek-v4.1-flash-1017", "DeepInfra", REAL_IDS)
        FakeConnection.response_body = _deepseek_reply(REAL_IDS)
        expected_host, expected_path, key = (
            "openrouter.ai",
            "/api/v1/chat/completions",
            "test-key-deep",
        )
    transport = LedgerBoundHttpsTransport(ledger, timeout_s=17)
    transport.bind(request)
    with pytest.raises(HttpTransportError, match="reservation"):
        transport.post(request.url, request.body, request.headers)
    assert not FakeConnection.instances
    runner = ledger_backed_runner(
        store_path=tmp_path / "cache",
        transport=transport,
        ledger=ledger,
        authorization=auth,
        reservation_usd={route: "0.5"},
    )
    first = runner.call(request, policy)
    assert runner.call(request, policy).from_cache and not first.from_cache
    assert len(FakeConnection.instances) == 1
    connection = FakeConnection.instances[0]
    assert (connection.host, connection.timeout, connection.closed) == (expected_host, 17, True)
    assert connection.sent[0:3] == ("POST", expected_path, request.body)
    assert connection.sent[3]["Authorization"] == f"Bearer {key}"
    assert transport.observations[request.request_key]["http_status"] == 200
    assert transport.observations[request.request_key]["wall_seconds"] >= 0
    assert ledger.verify_chain().ok


def test_refuses_unbound_destination_and_missing_key_without_network(tmp_path, monkeypatch):
    auth = _authorization(tmp_path)
    ledger = _ledger(tmp_path / "budget.db", auth)
    transport = LedgerBoundHttpsTransport(ledger)
    monkeypatch.setattr(http.client, "HTTPSConnection", FakeConnection)
    FakeConnection.instances.clear()
    with pytest.raises(HttpTransportError, match="bound"):
        transport.post("https://example.com", b"{}", {})
    assert not FakeConnection.instances
    for value in (0, -1, 301, float("inf")):
        with pytest.raises(ValueError):
            LedgerBoundHttpsTransport(ledger, timeout_s=value)


def test_rejects_wrong_endpoint_and_missing_key_before_connecting(tmp_path, monkeypatch):
    auth = _authorization(tmp_path)
    ledger = _ledger(tmp_path / "budget.db", auth)
    request = requests.build_jev_request(
        requests.fse_jev_route(),
        payload.build_payload(build_snapshot(REAL_IDS, 1)),
        dict(subject_glossary(REAL_IDS)),
    )
    transport = LedgerBoundHttpsTransport(ledger)
    monkeypatch.setattr(http.client, "HTTPSConnection", FakeConnection)
    monkeypatch.delenv("JEV_API_KEY", raising=False)
    FakeConnection.instances.clear()
    with pytest.raises(HttpTransportError, match="not allowed"):
        transport.bind(dataclasses.replace(request, url="https://example.com/steal"))
    transport.bind(request)
    ledger.reserve("typesafe_jev", request_key=request.request_key, usd="0.1")
    with pytest.raises(HttpTransportError, match="missing or malformed"):
        transport.post(request.url, request.body, request.headers)
    assert not FakeConnection.instances


def test_echoed_secret_is_rejected_without_including_it_in_error(tmp_path, monkeypatch):
    auth = _authorization(tmp_path)
    ledger = _ledger(tmp_path / "budget.db", auth)
    request = requests.build_jev_request(
        requests.fse_jev_route(),
        payload.build_payload(build_snapshot(REAL_IDS, 1)),
        dict(subject_glossary(REAL_IDS)),
    )
    transport = LedgerBoundHttpsTransport(ledger)
    monkeypatch.setattr(http.client, "HTTPSConnection", FakeConnection)
    monkeypatch.setenv("JEV_API_KEY", "secret-test-material")
    FakeConnection.response_body = b"oops secret-test-material"
    transport.bind(request)
    ledger.reserve("typesafe_jev", request_key=request.request_key, usd="0.1")
    with pytest.raises(HttpTransportError, match="credential material") as error:
        transport.post(request.url, request.body, request.headers)
    assert "secret-test-material" not in str(error.value)
