from __future__ import annotations

from collections.abc import Mapping
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Event
from typing import Any

import pytest

from buildarticle.longitudinal.adapters.jev_adapter import (
    JevConfig,
    MockJevTransport,
    default_subject_ids,
    synthetic_snapshot,
)
from buildarticle.longitudinal.adapters.qwen_adapter import (
    MockTransport,
    QwenInferenceConfig,
    TransportResponse,
    build_request_payload,
    deterministic_mock_reply,
    prompt_tokens_upper,
)
from buildarticle.longitudinal.contracts import HistorySnapshot, lesson_start_seconds
from buildarticle.longitudinal.ledger_v2 import SQLiteBudgetLedger
from buildarticle.longitudinal.ledger_v2_adapters import (
    mock_jev_with_v2_ledger,
    mock_qwen_with_v2_ledger,
)


def test_mock_adapters_respect_shared_inflight_reservations(tmp_path: Path) -> None:
    snapshot = HistorySnapshot(
        trajectory_id="synthetic",
        as_of_day=1,
        prediction_t_seconds=lesson_start_seconds(1),
        eligible_subject_ids=("s.alpha", "s.beta"),
        events=(),
    )
    glossary = {"s.alpha": "Alpha", "s.beta": "Beta"}
    config = QwenInferenceConfig()
    payload = build_request_payload(config, snapshot, glossary)
    upper = prompt_tokens_upper(payload, config.per_message_overhead_tokens)
    reservation = config.worst_case_usd(upper)
    cap = reservation * 1.5
    path = tmp_path / "budget.sqlite"
    first_ledger = SQLiteBudgetLedger(path, {"QWEN": cap}, global_cap_usd=cap)
    second_ledger = SQLiteBudgetLedger(path, {"QWEN": cap}, global_cap_usd=cap)
    entered = Event()
    proceed = Event()

    def blocked_response(body: Mapping[str, Any]) -> TransportResponse:
        entered.set()
        if not proceed.wait(10):
            raise RuntimeError("test transport timed out")
        return deterministic_mock_reply(body)

    first = mock_qwen_with_v2_ledger(
        first_ledger,
        transport=MockTransport(default=blocked_response),
        raw_dir=tmp_path / "first",
        glossary=lambda _: glossary,
    )
    second_transport = MockTransport()
    second = mock_qwen_with_v2_ledger(
        second_ledger,
        transport=second_transport,
        raw_dir=tmp_path / "second",
        glossary=lambda _: glossary,
    )
    with ThreadPoolExecutor(max_workers=2) as pool:
        future = pool.submit(first.predict, snapshot)
        assert entered.wait(10)
        try:
            refused = pool.submit(second.predict, snapshot).result(timeout=10)
            assert refused.status == "BUDGET_EXCEEDED"
            assert not second_transport.requests
        finally:
            proceed.set()
        assert future.result(timeout=10).status == "OK"


def test_jev_rejects_probability_semantics(tmp_path: Path) -> None:
    ledger = SQLiteBudgetLedger(tmp_path / "budget.db", {"JEV": 1}, global_cap_usd=1)
    with pytest.raises(ValueError, match="ordinal"):
        mock_jev_with_v2_ledger(
            ledger, transport=MockJevTransport(), config=JevConfig(score_semantics="PROBABILITY")
        )


def test_jev_mock_records_settlement(tmp_path: Path) -> None:
    ledger = SQLiteBudgetLedger(tmp_path / "budget.db", {"JEV": 1}, global_cap_usd=1)
    adapter = mock_jev_with_v2_ledger(ledger, transport=MockJevTransport())
    record = adapter.predict(synthetic_snapshot(0, default_subject_ids(3)))
    assert record.status == "OK"
    assert record.score_semantics == "ORDINAL"
    assert ledger.remaining_usd("JEV") < 1
