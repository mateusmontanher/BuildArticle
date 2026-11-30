from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

from buildarticle.longitudinal.contracts import BudgetExceeded, UsageRecord
from buildarticle.longitudinal.ledger_v2 import SQLiteBudgetLedger, read_budget_summary


def test_configuration_binding_survives_reopen_and_rejects_changes(tmp_path: Path) -> None:
    path = tmp_path / "ledger.sqlite"
    first = SQLiteBudgetLedger(path, {"QWEN": 1.0}, global_cap_usd=1.0)
    digest = first.bind_run_configuration({"options": {"attribution_version": "target-only-v2"}})
    second = SQLiteBudgetLedger(path, {"QWEN": 1.0}, global_cap_usd=1.0)
    assert (
        second.bind_run_configuration({"options": {"attribution_version": "target-only-v2"}})
        == digest
    )
    with pytest.raises(ValueError, match="configuration differs"):
        second.bind_run_configuration({"options": {"attribution_version": "lp1"}})


def test_read_only_summary_includes_outstanding_commitments(tmp_path: Path) -> None:
    path = tmp_path / "ledger.sqlite"
    ledger = SQLiteBudgetLedger(path, {"QWEN": 1.0}, global_cap_usd=1.0)
    ledger.reserve("QWEN", 0.3, key="inflight")
    report = read_budget_summary(path)
    assert report["global_committed_usd"] == 0.3
    assert report["global_remaining_usd"] == 0.7
    assert report["groups"][0]["status"] == "reserved"


def test_process_reservations_and_crash_recovery(tmp_path: Path) -> None:
    path = tmp_path / "budget.sqlite"
    SQLiteBudgetLedger(path, {"QWEN": 1.0}, global_cap_usd=1.0)
    code = """import sys
from pathlib import Path
from buildarticle.longitudinal.ledger_v2 import SQLiteBudgetLedger
from buildarticle.longitudinal.contracts import BudgetExceeded
ledger = SQLiteBudgetLedger(Path(sys.argv[1]), {'QWEN': 1.0}, global_cap_usd=1.0)
try:
    ledger.reserve('QWEN', 0.3, key=sys.argv[2])
except BudgetExceeded:
    sys.exit(2)
"""
    workers = [subprocess.Popen([sys.executable, "-c", code, str(path), str(i)]) for i in range(8)]
    codes = [p.wait(timeout=30) for p in workers]
    assert codes.count(0) == 3
    assert codes.count(2) == 5
    ledger = SQLiteBudgetLedger(path, {"QWEN": 1.0}, global_cap_usd=1.0)
    assert ledger.remaining_usd("QWEN") == pytest.approx(0.1)
    with pytest.raises(BudgetExceeded):
        ledger.reserve("QWEN", 0.11, key="later")
    with pytest.raises(ValueError):
        SQLiteBudgetLedger(path, {"QWEN": 2.0}, global_cap_usd=2.0)


def test_same_attempt_key_allows_only_one_process(tmp_path: Path) -> None:
    path = tmp_path / "budget.sqlite"
    SQLiteBudgetLedger(path, {"QWEN": 1.0}, global_cap_usd=1.0)
    code = """import sys
from pathlib import Path
from buildarticle.longitudinal.ledger_v2 import SQLiteBudgetLedger
ledger = SQLiteBudgetLedger(Path(sys.argv[1]), {'QWEN': 1.0}, global_cap_usd=1.0)
try:
    ledger.reserve('QWEN', 0.2, key='same-attempt')
except ValueError:
    sys.exit(2)
"""
    workers = [subprocess.Popen([sys.executable, "-c", code, str(path)]) for _ in range(6)]
    codes = [worker.wait(timeout=30) for worker in workers]
    assert codes.count(0) == 1
    assert codes.count(2) == 5


def test_reservation_key_exclusivity_and_release(tmp_path: Path) -> None:
    ledger = SQLiteBudgetLedger(tmp_path / "budget.db", {"QWEN": 1.0}, global_cap_usd=1.0)
    ledger.reserve("QWEN", 0.6, key="one")
    with pytest.raises(ValueError, match="already used"):
        ledger.reserve("QWEN", 0.6, key="one")
    with pytest.raises(ValueError):
        ledger.reserve("QWEN", 0.5, key="one")
    ledger.release("one")
    ledger.release("one")
    assert ledger.remaining_usd("QWEN") == 1.0
    with pytest.raises(ValueError):
        ledger.reserve("QWEN", 0.6, key="one")


def test_unknown_billing_retains_reservation(tmp_path: Path) -> None:
    ledger = SQLiteBudgetLedger(tmp_path / "budget.db", {"QWEN": 1.0}, global_cap_usd=1.0)
    ledger.reserve("QWEN", 0.6, key="one")
    usage = UsageRecord(component="QWEN", category="COMPETITOR")
    ledger.settle("one", usage)
    ledger.settle("one", usage)
    assert ledger.remaining_usd("QWEN") == pytest.approx(0.4)


def test_overrun_halts_further_reservations(tmp_path: Path) -> None:
    ledger = SQLiteBudgetLedger(tmp_path / "budget.db", {"QWEN": 2.0}, global_cap_usd=2.0)
    ledger.reserve("QWEN", 0.3, key="one")
    ledger.settle(
        "one", UsageRecord(component="QWEN", category="COMPETITOR", cost_usd_observed=0.4)
    )
    with pytest.raises(BudgetExceeded):
        ledger.reserve("QWEN", 0.1, key="two")
