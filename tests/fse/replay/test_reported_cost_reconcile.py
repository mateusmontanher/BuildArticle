"""D-36: provider-reported costs with >9 decimals are settled (rounded up), never fabricated."""

from __future__ import annotations

import json
from typing import Any

import pytest

from buildarticle.fse.replay.runner import reconcile_reported_cost


class FakeLedger:
    def __init__(self, rows: dict[str, dict[str, Any]]) -> None:
        self.rows = rows
        self.calls: list[tuple[str, str, str]] = []

    def lookup(self, key: str) -> dict[str, Any] | None:
        return self.rows.get(key)

    def reconcile_unknown_observed(self, key: str, *, observed_usd: str, evidence: str) -> None:
        if self.rows[key]["status"] != "UNKNOWN_COST":
            raise ValueError("only UNKNOWN_COST may be reconciled with a provider charge")
        self.calls.append((key, observed_usd, evidence))
        self.rows[key]["status"] = "SETTLED"


def _row(status: str, cost: float | None) -> dict[str, Any]:
    usage = {"cost_usd": cost, "input_tokens": 4035, "output_tokens": 499}
    return {"status": status, "usage_json": json.dumps(usage)}


def test_ten_decimal_cost_is_rounded_up_to_nano() -> None:
    ledger = FakeLedger({"k": _row("UNKNOWN_COST", 0.0003596208)})
    assert reconcile_reported_cost(ledger, "k") == "0.000359621"  # type: ignore[arg-type]
    key, amount, evidence = ledger.calls[0]
    assert key == "k" and amount == "0.000359621"
    assert "0.0003596208" in evidence and "not an invoice" in evidence


def test_exact_nano_cost_is_unchanged() -> None:
    ledger = FakeLedger({"k": _row("UNKNOWN_COST", 0.000363384)})
    assert reconcile_reported_cost(ledger, "k") == "0.000363384"  # type: ignore[arg-type]


@pytest.mark.parametrize(
    "row",
    [_row("UNKNOWN_COST", None), _row("SETTLED", 0.0001), None],
)
def test_no_reported_cost_or_not_unknown_is_left_alone(row: dict[str, Any] | None) -> None:
    ledger = FakeLedger({} if row is None else {"k": row})
    assert reconcile_reported_cost(ledger, "k") is None  # type: ignore[arg-type]
    assert ledger.calls == []


def test_second_call_is_idempotent() -> None:
    ledger = FakeLedger({"k": _row("UNKNOWN_COST", 0.0005139708)})
    assert reconcile_reported_cost(ledger, "k") == "0.000513971"  # type: ignore[arg-type]
    assert reconcile_reported_cost(ledger, "k") is None  # type: ignore[arg-type]
    assert len(ledger.calls) == 1
