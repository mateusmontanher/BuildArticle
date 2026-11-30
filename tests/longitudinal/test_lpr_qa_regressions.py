"""Regression tests for defects found by the independent pre-freeze QA (WQA)."""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

import pytest

from buildarticle.longitudinal.adapters.jev_adapter import JevAdapter, JevConfig, MockJevTransport
from buildarticle.longitudinal.contracts import HistoricalEvent, HistorySnapshot
from buildarticle.longitudinal.ledger_v2 import SQLiteBudgetLedger

ROOT = Path(__file__).resolve().parents[2]


def _gen_step():  # type: ignore[no-untyped-def]
    spec = importlib.util.spec_from_file_location(
        "lp2_gen_step", ROOT / "scripts" / "lp2_gen_step.py"
    )
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    sys.modules["lp2_gen_step"] = mod
    spec.loader.exec_module(mod)
    return mod


REQUEST = {"expected": [{"position": 0, "exercise_id": "e0"}, {"position": 1, "exercise_id": "e1"}]}


def _resp(rows: list[dict[str, object]]) -> str:
    return json.dumps({"responses": rows}, ensure_ascii=False)


@pytest.mark.parametrize(
    "text",
    [
        _resp(
            [
                {"position": False, "exercise_id": "e0", "response_text": "a"},
                {"position": 1, "exercise_id": "e1", "response_text": "b"},
            ]
        ),
        _resp(
            [
                {"position": 0.0, "exercise_id": "e0", "response_text": "a"},
                {"position": 1, "exercise_id": "e1", "response_text": "b"},
            ]
        ),
        '{"responses":[{"position":0,"exercise_id":"e0","response_text":"a","response_text":"b"},'
        '{"position":1,"exercise_id":"e1","response_text":"c"}]}',
        _resp(
            [
                {"position": 0, "exercise_id": "e0", "response_text": "a" * 601},
                {"position": 1, "exercise_id": "e1", "response_text": "b"},
            ]
        ),
        "﻿"
        + _resp(
            [
                {"position": 0, "exercise_id": "e0", "response_text": "a"},
                {"position": 1, "exercise_id": "e1", "response_text": "b"},
            ]
        ),
    ],
)
def test_gen_step_rejects_what_the_simulator_rejects(text: str) -> None:
    assert _gen_step().validate_response(text, REQUEST) is not None


def test_gen_step_accepts_valid_response() -> None:
    ok = _resp(
        [
            {"position": 0, "exercise_id": "e0", "response_text": "Eu como pão."},
            {"position": 1, "exercise_id": "e1", "response_text": "b"},
        ]
    )
    assert _gen_step().validate_response(ok, REQUEST) is None


def _event(i: int, day: int, subject: str, y: int | None) -> HistoricalEvent:
    t = (day - 1) * 86400 + 32400 + i * 40
    return HistoricalEvent(
        f"t/d{day:02d}/p{i:02d}",
        "t",
        f"t/d{day:02d}",
        day,
        i,
        t,
        subject,
        (subject,),
        f"x{day}{i}",
        y,
        "NOT_ASSESSABLE" if y is None else ("INCORRECT" if y else "CORRECT"),
        10.0,
    )


def test_mock_jev_calendar_v2_never_raises_or_leaks(tmp_path: Path) -> None:
    from buildarticle.longitudinal.adapters.jev_adapter import default_subject_ids

    subjects = default_subject_ids()
    events = tuple(_event(i, d, subjects[i % 3], (i + d) % 2) for d in (1, 2) for i in range(4))
    snap = HistorySnapshot("t", 3, 2 * 86400 + 32400, tuple(subjects), events)
    ledger = SQLiteBudgetLedger(tmp_path / "b.sqlite3", {"JEV": 1.0}, global_cap_usd=1.0)
    rec = JevAdapter(MockJevTransport(), ledger, JevConfig(calendar_serialization_v2=True)).predict(
        snap
    )
    assert rec.status == "OK"
    assert rec.score_semantics == "ORDINAL" and rec.risk_by_subject is None
    import sqlite3

    open_res = (
        sqlite3.connect(tmp_path / "b.sqlite3")
        .execute("SELECT COUNT(*) FROM reservations WHERE status='reserved'")
        .fetchone()[0]
    )
    assert open_res == 0


class _Boom(MockJevTransport):
    def send(self, body: bytes):  # type: ignore[no-untyped-def]
        raise KeyError("unexpected")


def test_unexpected_transport_error_becomes_failed_record(tmp_path: Path) -> None:
    from buildarticle.longitudinal.adapters.jev_adapter import default_subject_ids

    subjects = default_subject_ids()
    snap = HistorySnapshot("t", 2, 86400 + 32400, tuple(subjects), (_event(0, 1, subjects[0], 1),))
    ledger = SQLiteBudgetLedger(tmp_path / "b.sqlite3", {"JEV": 1.0}, global_cap_usd=1.0)
    rec = JevAdapter(_Boom(), ledger, JevConfig(calendar_serialization_v2=True)).predict(snap)
    assert rec.status == "FAILED"


def test_jev_calendar_v2_1_legend_states_outcome_encoding() -> None:
    import json as _json

    from buildarticle.longitudinal.adapters.jev_adapter import (
        build_requests,
        default_subject_ids,
        subject_glossary,
    )

    subjects = default_subject_ids()
    snap = HistorySnapshot("t", 2, 86400 + 32400, tuple(subjects), (_event(0, 1, subjects[0], 1),))
    glossary = subject_glossary(tuple(subjects))
    v2 = _json.loads(
        build_requests(snap, JevConfig(calendar_serialization_v2=True), glossary)[0][1]
    )
    v21 = _json.loads(
        build_requests(
            snap, JevConfig(calendar_serialization_v2=True, calendar_legend_v2_1=True), glossary
        )[0][1]
    )
    assert "legend" not in v2["state"]["history"]  # the frozen V2 defect is preserved as-is
    assert "1 = ERROR" in v21["state"]["history"]["legend"]["outcome"]
    assert all("outcome of 1 is an ERROR" in q["instructions"] for q in v21["questions"].values())
