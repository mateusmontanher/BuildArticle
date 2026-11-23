"""C0.6.2 executor: ceiling, idempotency and stop-on-failure with a fake transport (test only)."""

import json
import sqlite3
from pathlib import Path
from typing import Any

import pytest

from buildarticle.data import jev_adapter as jev
from buildarticle.data.c052 import commands as c052cmd
from buildarticle.data.c052 import executor as ex52
from buildarticle.data.c062 import execute as ex
from buildarticle.data.identity.canonicalization import sha256

ROOT = Path(__file__).resolve().parents[1]
PAYLOAD = json.dumps(
    {
        "prompt_normalized": "the cat eats",
        "reference_material_normalized": ["el", "gato", "come"],
        "exercise_type": "reverse_tap",
        "reference_kind": "ordered_reference_tokens",
        "source_language": "en",
        "target_language": "es",
    },
    sort_keys=True,
)


def fake_reply(request: bytes, noul: float = 0.1) -> jev.Reply:
    questions = json.loads(request)["questions"]
    answers: dict[str, Any] = {}
    for qid, spec in questions.items():
        if spec["type"] == "noul":
            answers[qid] = {"type": "noul", "noul": noul}
        else:
            opts = list(spec["criteria"])
            probs = {o: 1 / len(opts) for o in opts}
            answers[qid] = {
                "type": "choice",
                "choice": opts[0],
                "confidence": 0.5,
                "probabilities": probs,
            }
    body = {
        "model": "jev-1.14.0",
        "answers": answers,
        "usage": {"input_tokens": max(1, len(request) // 4), "output_tokens": 5},
    }
    return jev.Reply(json.dumps(body).encode(), "req-test")


@pytest.fixture
def tax() -> Any:
    return c052cmd.load_catalogues(ROOT / "data")[0]


@pytest.fixture
def db(tmp_path: Path) -> sqlite3.Connection:
    return ex.connect_ledger(tmp_path / "ledger.sqlite3")


def item() -> ex.Item:
    return ex.Item(1, "ck", sha256(PAYLOAD), PAYLOAD, "slam", 10**9)


def test_budget_above_authorization_rejected(db: sqlite3.Connection) -> None:
    with pytest.raises(ValueError):
        ex.Runner(db, fake_reply, ex.AUTHORIZED_LIMIT_NANO_USD + 1)


def test_ceiling_blocks_request_before_sending(db: sqlite3.Connection, tax: Any) -> None:
    sent: list[bytes] = []

    def send(b: bytes) -> jev.Reply:
        sent.append(b)
        return fake_reply(b)

    runner = ex.Runner(db, send, budget_nano_usd=1000)
    with pytest.raises(ex52.BudgetExhausted):
        ex.run_item(runner, item(), tax)
    assert sent == []
    assert ex.totals(db)["requests_total"] == 0


def test_idempotent_replay_never_resends(db: sqlite3.Connection, tax: Any) -> None:
    sent: list[bytes] = []

    def send(b: bytes) -> jev.Reply:
        sent.append(b)
        return fake_reply(b)

    runner = ex.Runner(db, send)
    ex.run_item(runner, item(), tax)
    n_sent, spent = len(sent), ex.totals(db)["metered_nano_usd"]
    assert n_sent >= 1 and spent > 0
    # a fresh runner over the same ledger: result cached, zero new calls, zero new spend
    runner2 = ex.Runner(db, send)
    ex.run_item(runner2, item(), tax)
    assert len(sent) == n_sent and ex.totals(db)["metered_nano_usd"] == spent
    # even with the result row removed, the request ledger replays instead of re-billing
    db.execute("DELETE FROM c062_results")
    runner3 = ex.Runner(db, send)
    ex.run_item(runner3, item(), tax)
    assert len(sent) == n_sent and runner3.replayed >= 1


def test_failure_stops_and_blocks_retry(db: sqlite3.Connection, tax: Any) -> None:
    def boom(b: bytes) -> jev.Reply:
        raise jev.ProviderFailure("http_500", "abc", "rid")

    runner = ex.Runner(db, boom)
    with pytest.raises(ex52.RunStopped):
        ex.run_item(runner, item(), tax)
    t = ex.totals(db)
    assert t["failed_requests"] == 1 and t["metered_nano_usd"] == 0
    # the failed request is never silently retried
    with pytest.raises(ex52.RunStopped):
        ex.run_item(ex.Runner(db, fake_reply), item(), tax)


def test_request_limit(db: sqlite3.Connection, tax: Any) -> None:
    runner = ex.Runner(db, fake_reply, limit=0)
    with pytest.raises(ex52.RunStopped):
        ex.run_item(runner, item(), tax)


def test_ledger_scope_binds_one_plan(db: sqlite3.Connection) -> None:
    rec = {"x": 1}
    ex.bind_scope(db, rec)
    ex.bind_scope(db, rec)  # idempotent
    db.execute("UPDATE c062_scope SET fingerprint='other'")
    with pytest.raises(ValueError):
        ex.bind_scope(db, rec)
