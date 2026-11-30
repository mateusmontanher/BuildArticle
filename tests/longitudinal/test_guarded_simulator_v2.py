import sqlite3
from pathlib import Path

import pytest

from buildarticle.longitudinal.contracts import BudgetExceeded, UsageRecord
from buildarticle.longitudinal.ledger_v2 import SQLiteBudgetLedger, read_budget_summary
from buildarticle.longitudinal.simulator.guarded_transport_v2 import (
    TransportResponse,
    guarded_attempt,
)


def test_guarded_transport_reserves_before_call_and_logs(tmp_path: Path) -> None:
    ledger = SQLiteBudgetLedger(tmp_path / "budget.db", {"SIMULATOR": 1.0}, global_cap_usd=1.0)

    def transport(prompt: str) -> TransportResponse:
        assert ledger.remaining_usd("SIMULATOR") == pytest.approx(0.7)
        return TransportResponse(
            prompt, UsageRecord(component="SIMULATOR", category="SHARED", cost_usd_observed=0.1)
        )

    result = guarded_attempt(
        ledger, key="one", reservation_usd=0.3, request_text="text", transport=transport
    )
    assert result.text == "text"
    assert read_budget_summary(ledger.path)["global_committed_usd"] == pytest.approx(0.1)
    with sqlite3.connect(ledger.path) as db:
        events = [row[0] for row in db.execute("SELECT kind FROM events ORDER BY id")]
    assert events == ["reserve", "simulator_started", "settle", "simulator_transport_succeeded"]
    with pytest.raises(ValueError, match="already used"):
        guarded_attempt(
            ledger, key="one", reservation_usd=0.3, request_text="text", transport=transport
        )


def test_failed_call_retains_unknown_charge_and_denied_call_never_runs(tmp_path: Path) -> None:
    ledger = SQLiteBudgetLedger(tmp_path / "budget.db", {"SIMULATOR": 0.3}, global_cap_usd=0.3)

    def fail(_: str) -> TransportResponse:
        raise RuntimeError("failure")

    with pytest.raises(RuntimeError):
        guarded_attempt(
            ledger, key="failed", reservation_usd=0.3, request_text="text", transport=fail
        )
    assert ledger.remaining_usd("SIMULATOR") == 0
    with pytest.raises(BudgetExceeded):
        guarded_attempt(
            ledger, key="denied", reservation_usd=0.1, request_text="text", transport=fail
        )


def test_start_event_and_reservation_are_atomic(tmp_path: Path) -> None:
    ledger = SQLiteBudgetLedger(tmp_path / "budget.db", {"SIMULATOR": 1.0}, global_cap_usd=1.0)
    with sqlite3.connect(ledger.path) as db:
        db.execute(
            "CREATE TRIGGER reject_start BEFORE INSERT ON events "
            "WHEN NEW.kind='simulator_started' BEGIN SELECT RAISE(ABORT, 'test failure'); END"
        )
    calls = []

    def transport(text: str) -> TransportResponse:
        calls.append(text)
        raise AssertionError("transport must not run")

    with pytest.raises(sqlite3.IntegrityError):
        guarded_attempt(
            ledger, key="fail-start", reservation_usd=0.3, request_text="x", transport=transport
        )
    assert calls == []
    assert read_budget_summary(ledger.path)["global_committed_usd"] == 0
