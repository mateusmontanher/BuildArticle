"""B2.1: the paid-call authorization gate. Fixtures are temporary files, never the real record."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from buildarticle.fse.ledger.authorization import (
    DEFAULT_AUTHORIZATION_PATH,
    AuthorizationError,
    AuthorizationRecord,
    RouteAuthorization,
    compute_fingerprint,
    load_authorization,
    require_route,
)

GOVERNANCE = "Retention disabled as declared by the researcher; not independently verified."
BLK = "BLK-1 decision recorded by the researcher (test fixture)."


def _document(
    *,
    status: str = "AUTHORIZED",
    ceiling: Any = "5.00",
    routes: dict[str, Any] | None = None,
    blk: str = BLK,
) -> dict[str, Any]:
    if routes is None:
        routes = {"typesafe_jev": {"ceiling_usd": ceiling, "data_governance": GOVERNANCE}}
    document: dict[str, Any] = {
        "status": status,
        "researcher": "test-researcher",
        "approved_at_utc": "2026-11-30T00:00:00Z",
        "routes": routes,
        "blk_1_decision": blk,
    }
    document["fingerprint"] = compute_fingerprint(document)
    return document


def _write(path: Path, document: dict[str, Any]) -> Path:
    path.write_text(json.dumps(document, ensure_ascii=False), encoding="utf-8")
    return path


def _gate(path: Path, route: str = "typesafe_jev") -> RouteAuthorization:
    """The whole paid-call gate as a caller uses it: load the file, then require the route."""
    return require_route(route, load_authorization(path))


def test_default_path_is_the_declared_authorization_location() -> None:
    assert DEFAULT_AUTHORIZATION_PATH.parts[-3:] == ("configs", "fse", "budget_authorization.json")


def test_missing_file_is_absent_and_refuses_every_paid_call(tmp_path: Path) -> None:
    missing = tmp_path / "budget_authorization.json"
    assert load_authorization(missing) is None
    with pytest.raises(AuthorizationError, match="no budget authorization record"):
        require_route("typesafe_jev", None)
    with pytest.raises(AuthorizationError):
        _gate(missing)


def test_wrong_fingerprint_refuses(tmp_path: Path) -> None:
    document = _document()
    document["researcher"] = "someone-else"  # content changed, fingerprint left as signed
    path = _write(tmp_path / "auth.json", document)
    with pytest.raises(AuthorizationError, match="fingerprint"):
        load_authorization(path)
    with pytest.raises(AuthorizationError):
        _gate(path)


def test_route_missing_refuses(tmp_path: Path) -> None:
    routes = {"openrouter_deepseek": {"ceiling_usd": "5.00", "data_governance": GOVERNANCE}}
    path = _write(tmp_path / "auth.json", _document(routes=routes))
    with pytest.raises(AuthorizationError, match="not listed"):
        _gate(path, "typesafe_jev")
    assert _gate(path, "openrouter_deepseek").ceiling_usd == "5.00"


@pytest.mark.parametrize("ceiling", ["0", "0.000", "-1.00", "0E-9"])
def test_zero_or_negative_ceiling_refuses(tmp_path: Path, ceiling: str) -> None:
    path = _write(tmp_path / "auth.json", _document(ceiling=ceiling))
    with pytest.raises(AuthorizationError, match="zero or negative"):
        _gate(path)


def test_missing_ceiling_refuses(tmp_path: Path) -> None:
    routes = {"typesafe_jev": {"data_governance": GOVERNANCE}}
    path = _write(tmp_path / "auth.json", _document(routes=routes))
    with pytest.raises(AuthorizationError):
        _gate(path)


@pytest.mark.parametrize("ceiling", [5.0, 5, "5 ", "five", "1.0000000001", "NaN", "Infinity"])
def test_non_decimal_or_float_ceiling_refuses(tmp_path: Path, ceiling: Any) -> None:
    path = _write(tmp_path / "auth.json", _document(ceiling=ceiling))
    with pytest.raises(AuthorizationError):
        load_authorization(path)


def test_correct_fingerprint_with_authorized_status_accepts(tmp_path: Path) -> None:
    path = _write(tmp_path / "auth.json", _document(ceiling="5.00"))
    record = load_authorization(path)
    assert isinstance(record, AuthorizationRecord)
    assert record.status == "AUTHORIZED"
    assert require_route("typesafe_jev", record) == RouteAuthorization(
        ceiling_usd="5.00", data_governance=GOVERNANCE
    )


@pytest.mark.parametrize("status", ["PENDING_RESEARCHER", "authorized", "REVOKED", ""])
def test_status_other_than_authorized_refuses(tmp_path: Path, status: str) -> None:
    path = _write(tmp_path / "auth.json", _document(status=status))
    with pytest.raises(AuthorizationError, match="not AUTHORIZED"):
        _gate(path)


def test_empty_blk_decision_or_governance_refuses(tmp_path: Path) -> None:
    no_blk = _write(tmp_path / "blk.json", _document(blk="   "))
    with pytest.raises(AuthorizationError, match="BLK-1"):
        _gate(no_blk)
    routes = {"typesafe_jev": {"ceiling_usd": "5.00", "data_governance": " "}}
    no_governance = _write(tmp_path / "gov.json", _document(routes=routes))
    with pytest.raises(AuthorizationError, match="data-governance"):
        _gate(no_governance)


def test_subscription_route_is_not_a_paid_route(tmp_path: Path) -> None:
    path = _write(tmp_path / "auth.json", _document())
    with pytest.raises(AuthorizationError, match="not a paid route"):
        _gate(path, "haiku_subagent_subscription")


def test_unknown_route_key_refuses_at_load(tmp_path: Path) -> None:
    routes = {"qwen": {"ceiling_usd": "5.00", "data_governance": GOVERNANCE}}
    path = _write(tmp_path / "auth.json", _document(routes=routes))
    with pytest.raises(AuthorizationError, match="not a paid route"):
        load_authorization(path)


def test_duplicate_key_in_signed_file_refuses(tmp_path: Path) -> None:
    text = json.dumps(_document(), ensure_ascii=False)
    tampered = text.replace(
        '"status": "AUTHORIZED"', '"status": "AUTHORIZED", "status": "AUTHORIZED"'
    )
    path = tmp_path / "auth.json"
    path.write_text(tampered, encoding="utf-8")
    with pytest.raises(AuthorizationError, match="duplicate key"):
        load_authorization(path)


def test_non_finite_json_constant_refuses(tmp_path: Path) -> None:
    text = json.dumps(_document(), ensure_ascii=False)
    path = tmp_path / "auth.json"
    path.write_text(
        text.replace('"researcher": "test-researcher"', '"researcher": NaN'), encoding="utf-8"
    )
    with pytest.raises(AuthorizationError):
        load_authorization(path)


def test_unreadable_path_refuses(tmp_path: Path) -> None:
    directory = tmp_path / "budget_authorization.json"
    directory.mkdir()
    with pytest.raises(AuthorizationError, match="unreadable"):
        load_authorization(directory)


def test_in_memory_record_with_tampered_status_refuses(tmp_path: Path) -> None:
    record = load_authorization(_write(tmp_path / "auth.json", _document()))
    assert record is not None
    tampered = AuthorizationRecord(
        status="AUTHORIZED",
        researcher="someone-else",
        approved_at_utc=record.approved_at_utc,
        routes=record.routes,
        blk_1_decision=record.blk_1_decision,
        fingerprint=record.fingerprint,
        source=record.source,
    )
    with pytest.raises(AuthorizationError, match="fingerprint"):
        require_route("typesafe_jev", tampered)
