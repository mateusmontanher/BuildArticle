"""Exercise the real ledger/cache integration with a fake transport only."""

import pytest

from buildarticle.fse.adapters import cache, payload, requests
from buildarticle.fse.adapters.replies import JevReplyPolicy
from buildarticle.fse.ledger.authorization import AuthorizationError
from buildarticle.fse.replay.paid_ledger import ledger_backed_runner
from buildarticle.longitudinal.adapters.jev_adapter import subject_glossary
from tests.fse.test_b1_cache import REAL_IDS, Log, MockTransport, _jev_reply
from tests.fse.test_b1_fixtures import build_snapshot
from tests.fse.test_b2_ledger import _authorization, _ledger


def test_real_ledger_is_reserved_settled_and_cache_is_reused(tmp_path):
    authorization = _authorization(tmp_path)
    ledger = _ledger(tmp_path / "budget.db", authorization)
    log = Log()
    transport = MockTransport(log, [cache.TransportReply(200, _jev_reply(REAL_IDS))])
    runner = ledger_backed_runner(
        store_path=tmp_path / "cache",
        transport=transport,
        ledger=ledger,
        authorization=authorization,
        reservation_usd={"typesafe_jev": "0.01"},
    )
    request = requests.build_jev_request(
        requests.fse_jev_route(),
        payload.build_payload(build_snapshot(REAL_IDS, 1)),
        dict(subject_glossary(REAL_IDS)),
    )
    policy = JevReplyPolicy(expected_model="jev-1.14.0", subject_ids=REAL_IDS)
    first = runner.call(request, policy)
    second = runner.call(request, policy)
    assert not first.from_cache and second.from_cache and transport.calls == 1
    assert ledger.lookup(request.request_key)["status"] == "UNKNOWN_COST"
    assert ledger.committed_usd() == "0.010000000"
    assert ledger.verify_chain().ok


def test_route_without_authorization_is_refused_before_transport(tmp_path):
    authorization = _authorization(tmp_path, jev=None, deepseek="1")
    ledger = _ledger(tmp_path / "budget.db", authorization)
    transport = MockTransport(Log())
    with pytest.raises(AuthorizationError):
        ledger_backed_runner(
            store_path=tmp_path / "cache",
            transport=transport,
            ledger=ledger,
            authorization=authorization,
            reservation_usd={"typesafe_jev": "0.01"},
        )
    assert transport.calls == 0
