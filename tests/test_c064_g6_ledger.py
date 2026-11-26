"""G6.3 restricted inference ledger on synthetic cache keys (temporary sqlite only)."""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from pathlib import Path

import pytest

from buildarticle.data.c064.g6 import ledger as lg

KEYS = {"k1", "k2", "k3"}
BUDGET = 10_000


@pytest.fixture()
def db(tmp_path: Path) -> Iterator[sqlite3.Connection]:
    connection = lg.open_ledger(tmp_path / "ledger.sqlite")
    lg.bind_protocol(connection, "protocol-fp", KEYS)
    yield connection
    connection.close()


def reserve(
    db: sqlite3.Connection,
    key: str,
    *,
    reserve_nano_usd: int = 1_000,
    budget: int = BUDGET,
    billing: lg.Billing = "metered",
) -> int:
    return lg.reserve_attempt(
        db,
        cache_key=key,
        payload_fp="fp-" + key,
        provider="typesafe" if billing == "metered" else "anthropic-via-claude-code-agent-tool",
        model="jev-1.14.0" if billing == "metered" else "haiku",
        prompt_version="synthetic-prompt-v0",
        repeat_index=0,
        billing=billing,
        reserve_nano_usd=reserve_nano_usd,
        budget_nano_usd=budget,
    )


def refusal(db: sqlite3.Connection, key: str, *, budget: int = BUDGET) -> str:
    with pytest.raises(lg.LedgerRefusal) as error:
        reserve(db, key, budget=budget)
    return error.value.code


def succeed(db: sqlite3.Connection, attempt_id: int, cost: int = 420) -> None:
    lg.record_success(db, attempt_id, raw_response=b'{"ok":true}', input_tokens=10,
                      output_tokens=0, cost_nano_usd=cost, latency_ms=5)


def test_idempotency_and_success_read_path(db: sqlite3.Connection) -> None:
    attempt = reserve(db, "k1")
    assert lg.successful_response(db, "k1") is None
    succeed(db, attempt)
    assert refusal(db, "k1") == "already_succeeded"
    assert lg.successful_response(db, "k1") == b'{"ok":true}'
    with pytest.raises(lg.LedgerRefusal) as error:
        succeed(db, attempt)
    assert error.value.code == "attempt_not_reserved"


def test_scope_and_protocol_binding_refusals(db: sqlite3.Connection) -> None:
    assert refusal(db, "k-outside") == "outside_scope"
    with pytest.raises(lg.LedgerRefusal) as error:
        lg.bind_protocol(db, "other-fp", KEYS)
    assert error.value.code == "protocol_mismatch"
    with pytest.raises(lg.LedgerRefusal) as error:
        lg.bind_protocol(db, "protocol-fp", KEYS | {"k4"})
    assert error.value.code == "scope_mismatch"
    lg.bind_protocol(db, "protocol-fp", KEYS)  # re-binding the identical scope is a no-op
    assert lg.totals(db)["scope_keys"] == 3


def test_retry_limit_then_quarantine(db: sqlite3.Connection) -> None:
    first = reserve(db, "k2")
    assert refusal(db, "k2") == "in_flight"
    lg.record_failure(db, first, kind="technical_failure", error_code="http_503")
    with pytest.raises(lg.LedgerRefusal) as error:
        lg.quarantine(db, "k2")
    assert error.value.code == "attempts_not_exhausted"
    second = reserve(db, "k2")
    lg.record_failure(db, second, kind="invalid_output", error_code="invalid_schema",
                      input_tokens=12, output_tokens=3, cost_nano_usd=504,
                      raw_response=b"not json")
    assert refusal(db, "k2") == "max_attempts"
    plan = lg.resume_plan(db)
    assert plan.awaiting_quarantine == ("k2",)
    lg.quarantine(db, "k2")
    assert refusal(db, "k2") == "quarantined"
    assert lg.successful_response(db, "k2") is None
    plan = lg.resume_plan(db)
    assert plan.quarantined == ("k2",) and "k2" not in {p.cache_key for p in plan.pending}
    totals = lg.totals(db)
    assert (totals["requests"], totals["invalid_outputs"], totals["technical_failures"],
            totals["quarantined"], totals["retries"]) == (2, 1, 1, 1, 1)


def test_technical_failures_never_store_raw_responses(db: sqlite3.Connection) -> None:
    attempt = reserve(db, "k1")
    with pytest.raises(ValueError):
        lg.record_failure(db, attempt, kind="technical_failure", error_code="oversize",
                          raw_response=b"<html>")
    lg.record_failure(db, attempt, kind="technical_failure", error_code="oversize",
                      response_sha256="ab" * 32)
    row = db.execute("SELECT raw_response, status FROM g6_attempts").fetchone()
    assert row == (None, "technical_failure")
    assert lg.successful_response(db, "k1") is None


def test_budget_enforcement(db: sqlite3.Connection) -> None:
    a1 = reserve(db, "k1", budget=2_500)
    reserve(db, "k2", budget=2_500)
    assert refusal(db, "k3", budget=2_500) == "budget_exceeded"  # 2000 + 1000 > 2500
    assert lg.totals(db)["requests"] == 2  # refusal wrote nothing
    succeed(db, a1, cost=100)  # billed cost replaces the reserve: 100 + 1000 accounted
    reserve(db, "k3", budget=2_500)
    totals = lg.totals(db)
    assert totals["accounted_nano_usd"] == 2_100 and totals["metered_nano_usd"] == 100


def test_subscription_provider_counts_requests_at_zero_cost(db: sqlite3.Connection) -> None:
    with pytest.raises(ValueError):
        reserve(db, "k1", billing="subscription")
    attempt = reserve(db, "k1", billing="subscription", reserve_nano_usd=0)
    with pytest.raises(ValueError):
        succeed(db, attempt, cost=5)
    succeed(db, attempt, cost=0)
    totals = lg.totals(db)
    assert totals["requests"] == 1 and totals["input_tokens"] == 10
    assert totals["accounted_nano_usd"] == 0 and totals["metered_nano_usd"] == 0


def test_checkpoint_recovery_counts_open_reservation_conservatively(tmp_path: Path) -> None:
    path = tmp_path / "ledger.sqlite"
    first = lg.open_ledger(path)
    lg.bind_protocol(first, "protocol-fp", KEYS)
    done = reserve(first, "k3")
    succeed(first, done, cost=200)
    orphan = reserve(first, "k1")  # process dies before any reply is recorded
    first.close()

    db = lg.open_ledger(path)
    lg.bind_protocol(db, "protocol-fp", KEYS)
    plan = lg.resume_plan(db)
    assert plan.completed == ("k3",)
    pending = {p.cache_key: p for p in plan.pending}
    assert set(pending) == {"k1", "k2"}
    assert pending["k1"].attempts_used == 1 and pending["k1"].in_flight_attempt_ids == (orphan,)
    assert lg.totals(db)["accounted_nano_usd"] == 200 + 1_000
    assert refusal(db, "k1") == "in_flight"
    lg.mark_interrupted(db, orphan)
    pending = {p.cache_key: p for p in lg.resume_plan(db).pending}
    assert pending["k1"].attempts_used == 1 and pending["k1"].attempts_remaining == 1
    assert pending["k1"].in_flight_attempt_ids == ()
    totals = lg.totals(db)
    assert totals["uncertain_billing"] == 1 and totals["accounted_nano_usd"] == 1_200
    retry = reserve(db, "k1")
    assert db.execute("SELECT attempt_no FROM g6_attempts WHERE attempt_id = ?",
                      (retry,)).fetchone()[0] == 2
    succeed(db, retry)
    plan = lg.resume_plan(db)
    assert set(plan.completed) == {"k1", "k3"}
    assert [p.cache_key for p in plan.pending] == ["k2"]
    db.close()


def test_totals_reconcile_with_rows(db: sqlite3.Connection) -> None:
    a = reserve(db, "k1")
    lg.record_failure(db, a, kind="invalid_output", error_code="no_json", input_tokens=7,
                      output_tokens=2, cost_nano_usd=294, raw_response=b"prose")
    succeed(db, reserve(db, "k1"), cost=420)
    lg.record_failure(db, reserve(db, "k2"), kind="technical_failure", error_code="timeout")
    reserve(db, "k3")
    rows = db.execute(
        "SELECT status, failure_kind, attempt_no, input_tokens, output_tokens, cost_nano_usd, "
        "reserved_nano_usd FROM g6_attempts"
    ).fetchall()
    totals = lg.totals(db)
    assert totals["requests"] == len(rows) == 4
    assert totals["successes"] == sum(r[0] == "success" for r in rows)
    assert totals["invalid_outputs"] == sum(r[1] == "invalid_output" for r in rows)
    assert totals["technical_failures"] == sum(r[1] == "technical_failure" for r in rows)
    assert totals["in_flight"] == sum(r[0] == "reserved" for r in rows)
    assert totals["retries"] == sum(r[2] > 1 for r in rows)
    assert totals["input_tokens"] == sum(r[3] or 0 for r in rows)
    assert totals["output_tokens"] == sum(r[4] or 0 for r in rows)
    assert totals["metered_nano_usd"] == sum(r[5] or 0 for r in rows) == 714
    assert totals["accounted_nano_usd"] == sum(
        r[5] if r[5] is not None else r[6] for r in rows
    ) == 714 + 1_000 + 1_000
    assert (totals["successes"] + totals["invalid_outputs"] + totals["technical_failures"]
            + totals["in_flight"]) == totals["requests"]


def test_halt_conditions() -> None:
    condition = lg.HaltCondition(max_schema_violation_rate=0.1,
                                 max_technical_failure_rate=0.2, min_sample=10)
    base = {"successes": 3, "invalid_outputs": 3, "technical_failures": 0}
    assert lg.halt_reason(base, condition) is None  # below minimum sample
    many_invalid = {"successes": 8, "invalid_outputs": 2, "technical_failures": 0}
    reason = lg.halt_reason(many_invalid, condition)
    assert reason is not None and reason.startswith("schema_violation_rate")
    many_technical = {"successes": 7, "invalid_outputs": 0, "technical_failures": 3}
    reason = lg.halt_reason(many_technical, condition)
    assert reason is not None and reason.startswith("technical_failure_rate")
    healthy = {"successes": 19, "invalid_outputs": 1, "technical_failures": 0}
    assert lg.halt_reason(healthy, condition) is None
    with pytest.raises(ValueError):
        lg.HaltCondition(max_schema_violation_rate=1.5, max_technical_failure_rate=0.1,
                         min_sample=1)
