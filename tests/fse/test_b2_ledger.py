"""B2.2: FSE budget ledger. Temporary files only; no network, no paid call."""

from __future__ import annotations

import hashlib
import json
import sqlite3
import subprocess
import sys
from contextlib import closing
from pathlib import Path
from typing import Any

import pytest

from buildarticle.fse.ledger.authorization import (
    AuthorizationRecord,
    compute_fingerprint,
    load_authorization,
)
from buildarticle.fse.ledger.ledger import (
    DEFAULT_POLICY_PATH,
    BudgetRefused,
    DuplicateRequestKey,
    FseBudgetLedger,
    LedgerConfigurationError,
    load_budget_policy,
    make_request_key,
)

GOVERNANCE = "Retention disabled as declared by the researcher; not independently verified."
BLK = "BLK-1 decision recorded by the researcher (test fixture)."


def _key(label: str) -> str:
    return hashlib.sha256(label.encode("utf-8")).hexdigest()


def _authorization(
    tmp_path: Path,
    *,
    jev: str | None = "1.00",
    deepseek: str | None = None,
    name: str = "auth.json",
) -> AuthorizationRecord | None:
    routes: dict[str, Any] = {}
    if jev is not None:
        routes["typesafe_jev"] = {"ceiling_usd": jev, "data_governance": GOVERNANCE}
    if deepseek is not None:
        routes["openrouter_deepseek"] = {"ceiling_usd": deepseek, "data_governance": GOVERNANCE}
    document: dict[str, Any] = {
        "status": "AUTHORIZED",
        "researcher": "test-researcher",
        "approved_at_utc": "2026-11-30T00:00:00Z",
        "routes": routes,
        "blk_1_decision": BLK,
    }
    document["fingerprint"] = compute_fingerprint(document)
    path = tmp_path / name
    path.write_text(json.dumps(document, ensure_ascii=False), encoding="utf-8")
    return load_authorization(path)


def _ledger(
    path: Path, record: AuthorizationRecord | None, run_id: str = "run-1"
) -> FseBudgetLedger:
    return FseBudgetLedger(path, policy=load_budget_policy(), authorization=record, run_id=run_id)


def _events(path: Path, kind: str | None = None) -> list[dict[str, Any]]:
    with closing(sqlite3.connect(path)) as db:
        cursor = db.execute(
            "SELECT id, kind, route, component, request_key, status, reserved_usd, settled_usd, "
            "detail FROM events ORDER BY id"
        )
        names = [column[0] for column in cursor.description]
        rows = [dict(zip(names, found, strict=True)) for found in cursor.fetchall()]
    for row in rows:
        row["detail"] = json.loads(row["detail"])
    return [row for row in rows if kind is None or row["kind"] == kind]


def test_policy_file_is_zero_and_maps_each_paid_route_to_its_own_component() -> None:
    policy = load_budget_policy()
    assert dict(policy.route_components) == {
        "typesafe_jev": "JEV",
        "openrouter_deepseek": "DEEPSEEK",
    }
    assert set(policy.components) == {"JEV", "DEEPSEEK", "SUBSCRIPTION_HAIKU"}
    assert len(policy.fingerprint) == 64


def test_policy_refuses_a_non_zero_ceiling(tmp_path: Path) -> None:
    document = json.loads(DEFAULT_POLICY_PATH.read_text(encoding="utf-8"))
    document["components"]["JEV"]["ceiling_usd"] = "1"
    path = tmp_path / "policy.json"
    path.write_text(json.dumps(document), encoding="utf-8")
    with pytest.raises(LedgerConfigurationError, match="must stay zero"):
        load_budget_policy(path)


def test_reserve_without_authorization_record_is_refused_and_logged(tmp_path: Path) -> None:
    path = tmp_path / "ledger.sqlite"
    ledger = _ledger(path, None)
    with pytest.raises(BudgetRefused) as info:
        ledger.reserve("typesafe_jev", request_key=_key("a"), usd="0.1")
    assert info.value.reason == "NO_AUTHORIZATION"
    assert ledger.open_reservations() == []
    assert ledger.lookup(_key("a")) is None
    refused = _events(path, "refused")
    assert [row["detail"]["reason"] for row in refused] == ["NO_AUTHORIZATION"]
    assert ledger.verify_chain().ok


def test_reserve_refuses_when_component_cap_would_be_exceeded(tmp_path: Path) -> None:
    ledger = _ledger(tmp_path / "ledger.sqlite", _authorization(tmp_path, jev="1.00"))
    ledger.reserve("typesafe_jev", request_key=_key("1"), usd="0.6")
    with pytest.raises(BudgetRefused) as info:
        ledger.reserve("typesafe_jev", request_key=_key("2"), usd="0.5")
    assert info.value.reason == "COMPONENT_CAP"
    assert ledger.committed_usd("JEV") == "0.600000000"
    assert ledger.remaining_usd("JEV") == "0.400000000"
    assert ledger.lookup(_key("2")) is None


def test_authorized_ceilings_bound_each_component_and_the_total(tmp_path: Path) -> None:
    record = _authorization(tmp_path, jev="1.00", deepseek="0.50")
    ledger = _ledger(tmp_path / "ledger.sqlite", record)
    ledger.reserve("typesafe_jev", request_key=_key("1"), usd="0.9")
    ledger.reserve("openrouter_deepseek", request_key=_key("2"), usd="0.5")
    with pytest.raises(BudgetRefused) as info:
        ledger.reserve("openrouter_deepseek", request_key=_key("3"), usd="0.01")
    assert info.value.reason == "COMPONENT_CAP"
    assert ledger.committed_usd() == "1.400000000"
    assert ledger.remaining_usd("DEEPSEEK") == "0.000000000"
    assert ledger.remaining_usd("JEV") == "0.100000000"


def test_unknown_cost_is_stored_as_unknown_and_never_as_zero(tmp_path: Path) -> None:
    path = tmp_path / "ledger.sqlite"
    ledger = _ledger(path, _authorization(tmp_path, jev="1.00"))
    ledger.reserve("typesafe_jev", request_key=_key("u"), usd="0.5")
    status = ledger.settle(_key("u"), observed_usd=None, usage={"input_tokens": 100})
    assert status == "UNKNOWN_COST"
    row = ledger.lookup(_key("u"))
    assert row is not None
    assert row["status"] == "UNKNOWN_COST"
    assert row["settled_usd"] is None
    assert row["settled_nano"] is None
    assert ledger.committed_usd("JEV") == "0.500000000"
    assert ledger.remaining_usd("JEV") == "0.500000000"
    settle_event = _events(path, "settle")[0]
    assert settle_event["status"] == "UNKNOWN_COST"
    assert settle_event["settled_usd"] is None


def test_observed_cost_is_stored_and_frees_the_rest_of_the_reservation(tmp_path: Path) -> None:
    ledger = _ledger(tmp_path / "ledger.sqlite", _authorization(tmp_path, jev="1.00"))
    ledger.reserve("typesafe_jev", request_key=_key("o"), usd="0.5")
    assert ledger.settle(_key("o"), observed_usd="0.2") == "SETTLED"
    row = ledger.lookup(_key("o"))
    assert row is not None
    assert row["settled_usd"] == "0.200000000"
    assert ledger.committed_usd("JEV") == "0.200000000"
    assert ledger.remaining_usd("JEV") == "0.800000000"


def test_deepseek_component_is_separate_from_jev(tmp_path: Path) -> None:
    record = _authorization(tmp_path, jev="1.00", deepseek="1.00")
    ledger = _ledger(tmp_path / "ledger.sqlite", record)
    ledger.reserve("openrouter_deepseek", request_key=_key("d"), usd="0.9")
    assert ledger.committed_usd("JEV") == "0.000000000"
    assert ledger.committed_usd("DEEPSEEK") == "0.900000000"
    assert ledger.remaining_usd("JEV") == "1.000000000"
    assert ledger.remaining_usd("DEEPSEEK") == "0.100000000"
    ledger.reserve("typesafe_jev", request_key=_key("j"), usd="1.0")
    deepseek_row = ledger.lookup(_key("d"))
    jev_row = ledger.lookup(_key("j"))
    assert deepseek_row is not None and deepseek_row["component"] == "DEEPSEEK"
    assert jev_row is not None and jev_row["component"] == "JEV"
    with pytest.raises(ValueError, match="not a paid route"):
        ledger.reserve("qwen", request_key=_key("q"), usd="0.1")


def test_open_reservation_from_an_earlier_run_blocks_its_route_until_reconciled(
    tmp_path: Path,
) -> None:
    path = tmp_path / "ledger.sqlite"
    record = _authorization(tmp_path, jev="1.00", deepseek="1.00")
    first = _ledger(path, record, run_id="run-1")
    first.reserve("typesafe_jev", request_key=_key("crash"), usd="0.3")  # left open, as by a crash
    second = _ledger(path, record, run_id="run-2")
    open_rows = second.open_reservations()
    assert [row["request_key"] for row in open_rows] == [_key("crash")]
    with pytest.raises(BudgetRefused) as info:
        second.reserve("typesafe_jev", request_key=_key("next"), usd="0.1")
    assert info.value.reason == "ORPHANED_OPEN_RESERVATION"
    second.reserve("openrouter_deepseek", request_key=_key("other"), usd="0.1")
    status = second.reconcile(
        _key("crash"),
        "SETTLE_UNKNOWN",
        evidence="crash log shows the request was written; provider cost not observed",
    )
    assert status == "UNKNOWN_COST"
    assert [row["request_key"] for row in second.open_reservations()] == [_key("other")]
    second.reserve("typesafe_jev", request_key=_key("next"), usd="0.1")
    assert second.remaining_usd("JEV") == "0.600000000"


def test_open_reservations_of_the_same_run_do_not_block_concurrent_reserves(
    tmp_path: Path,
) -> None:
    ledger = _ledger(tmp_path / "ledger.sqlite", _authorization(tmp_path, jev="1.00"))
    ledger.reserve("typesafe_jev", request_key=_key("a"), usd="0.3")
    ledger.reserve("typesafe_jev", request_key=_key("b"), usd="0.3")
    assert len(ledger.open_reservations()) == 2
    assert ledger.committed_usd("JEV") == "0.600000000"


def test_reconcile_requires_a_matching_decision_and_evidence(tmp_path: Path) -> None:
    path = tmp_path / "ledger.sqlite"
    record = _authorization(tmp_path, jev="1.00")
    _ledger(path, record, run_id="run-1").reserve("typesafe_jev", request_key=_key("r"), usd="0.3")
    ledger = _ledger(path, record, run_id="run-2")
    with pytest.raises(ValueError, match="observed_usd is required"):
        ledger.reconcile(_key("r"), "SETTLE_OBSERVED", evidence="provider log")
    with pytest.raises(ValueError, match="observed_usd is required"):
        ledger.reconcile(_key("r"), "SETTLE_UNKNOWN", observed_usd="0.1", evidence="x")
    with pytest.raises(ValueError, match="evidence"):
        ledger.reconcile(_key("r"), "RELEASE_NO_CHARGE", evidence="  ")
    assert ledger.reconcile(_key("r"), "SETTLE_OBSERVED", observed_usd="0.1", evidence="log") == (
        "SETTLED"
    )


def test_release_requires_evidence_and_frees_the_budget(tmp_path: Path) -> None:
    ledger = _ledger(tmp_path / "ledger.sqlite", _authorization(tmp_path, jev="1.00"))
    ledger.reserve("typesafe_jev", request_key=_key("x"), usd="0.6")
    with pytest.raises(ValueError, match="evidence"):
        ledger.release(_key("x"), evidence="")
    assert ledger.release(_key("x"), evidence="connection refused before the body was written")
    assert ledger.remaining_usd("JEV") == "1.000000000"
    assert ledger.release(_key("x"), evidence="repeat is idempotent") == "RELEASED"


def test_request_key_must_be_sha256_and_duplicate_key_returns_the_cached_status(
    tmp_path: Path,
) -> None:
    ledger = _ledger(tmp_path / "ledger.sqlite", _authorization(tmp_path, jev="1.00"))
    with pytest.raises(ValueError, match="SHA-256"):
        ledger.reserve("typesafe_jev", request_key="abc", usd="0.1")
    key = make_request_key(
        route="typesafe_jev",
        model_id="jev-1.14.0",
        config_fingerprint="f" * 64,
        body=b"{}",
    )
    ledger.reserve("typesafe_jev", request_key=key, usd="0.1")
    ledger.settle(key, observed_usd="0.05")
    with pytest.raises(DuplicateRequestKey) as info:
        ledger.reserve("typesafe_jev", request_key=key, usd="0.1")
    assert info.value.status == "SETTLED"
    cached = ledger.lookup(key)
    assert cached is not None
    assert cached["settled_usd"] == "0.050000000"


def test_settle_is_idempotent_for_the_same_observation_and_rejects_a_conflict(
    tmp_path: Path,
) -> None:
    ledger = _ledger(tmp_path / "ledger.sqlite", _authorization(tmp_path, jev="1.00"))
    ledger.reserve("typesafe_jev", request_key=_key("s"), usd="0.1")
    assert ledger.settle(_key("s"), observed_usd="0.05") == "SETTLED"
    assert ledger.settle(_key("s"), observed_usd="0.05") == "SETTLED"
    with pytest.raises(ValueError, match="already SETTLED"):
        ledger.settle(_key("s"), observed_usd="0.06")


def test_overrun_halts_further_reservations(tmp_path: Path) -> None:
    ledger = _ledger(tmp_path / "ledger.sqlite", _authorization(tmp_path, jev="1.00"))
    ledger.reserve("typesafe_jev", request_key=_key("o1"), usd="0.2")
    ledger.settle(_key("o1"), observed_usd="0.5")
    with pytest.raises(BudgetRefused) as info:
        ledger.reserve("typesafe_jev", request_key=_key("o2"), usd="0.01")
    assert info.value.reason == "OVERRUN_HALT"


def test_configuration_is_frozen_after_creation(tmp_path: Path) -> None:
    path = tmp_path / "ledger.sqlite"
    _ledger(path, _authorization(tmp_path, jev="1.00", name="a.json"))
    _ledger(path, _authorization(tmp_path, jev="1.00", name="same.json"))  # same content: accepted
    with pytest.raises(LedgerConfigurationError, match="caps are fixed"):
        _ledger(path, _authorization(tmp_path, jev="2.00", name="b.json"))


def test_ledger_created_without_a_record_cannot_later_take_one(tmp_path: Path) -> None:
    path = tmp_path / "ledger.sqlite"
    _ledger(path, None)
    with pytest.raises(LedgerConfigurationError):
        _ledger(path, _authorization(tmp_path, jev="1.00"))


def test_subscription_usage_has_no_amount_and_no_reservation(tmp_path: Path) -> None:
    path = tmp_path / "ledger.sqlite"
    ledger = _ledger(path, _authorization(tmp_path, jev="1.00"))
    ledger.record_subscription_usage(request_key=_key("h"), harness_reported_tokens=None)
    ledger.record_subscription_usage(request_key=_key("h"), harness_reported_tokens=None)
    rows = _events(path, "subscription_usage")
    assert len(rows) == 1
    assert rows[0]["settled_usd"] is None
    assert rows[0]["reserved_usd"] is None
    assert rows[0]["detail"]["token_status"] == "UNKNOWN"
    assert ledger.committed_usd() == "0.000000000"


def test_verify_chain_is_clean_after_normal_operations(tmp_path: Path) -> None:
    ledger = _ledger(tmp_path / "ledger.sqlite", _authorization(tmp_path, jev="1.00"))
    ledger.reserve("typesafe_jev", request_key=_key("c1"), usd="0.3")
    ledger.settle(_key("c1"), observed_usd="0.1")
    ledger.reserve("typesafe_jev", request_key=_key("c2"), usd="0.3")
    ledger.settle(_key("c2"), observed_usd=None)
    report = ledger.verify_chain()
    assert report.ok
    assert report.events_checked == 5


def test_verify_chain_detects_a_manually_edited_row(tmp_path: Path) -> None:
    path = tmp_path / "ledger.sqlite"
    ledger = _ledger(path, _authorization(tmp_path, jev="1.00"))
    ledger.reserve("typesafe_jev", request_key=_key("m1"), usd="0.3")
    ledger.reserve("typesafe_jev", request_key=_key("m2"), usd="0.2")
    with closing(sqlite3.connect(path)) as db:
        with pytest.raises(sqlite3.DatabaseError, match="append-only"):
            db.execute("UPDATE events SET reserved_usd = '0.000000001' WHERE id = 2")
        db.execute("DROP TRIGGER events_no_update")  # bypass the guard, as an attacker would
        db.execute("UPDATE events SET reserved_usd = '0.000000001' WHERE id = 2")
        db.commit()
    report = ledger.verify_chain()
    assert not report.ok
    assert report.first_break_id == 2
    assert report.reason == "row_hash mismatch"


def test_verify_chain_detects_a_deleted_row(tmp_path: Path) -> None:
    path = tmp_path / "ledger.sqlite"
    ledger = _ledger(path, _authorization(tmp_path, jev="1.00"))
    ledger.reserve("typesafe_jev", request_key=_key("d1"), usd="0.3")
    ledger.reserve("typesafe_jev", request_key=_key("d2"), usd="0.2")
    with closing(sqlite3.connect(path)) as db:
        db.execute("DROP TRIGGER events_no_delete")
        db.execute("DELETE FROM events WHERE id = 2")
        db.commit()
    report = ledger.verify_chain()
    assert not report.ok
    assert report.first_break_id == 3


def test_verify_chain_detects_a_projection_that_disagrees_with_events(tmp_path: Path) -> None:
    path = tmp_path / "ledger.sqlite"
    ledger = _ledger(path, _authorization(tmp_path, jev="1.00"))
    ledger.reserve("typesafe_jev", request_key=_key("p"), usd="0.3")
    with closing(sqlite3.connect(path)) as db:
        db.execute(
            "UPDATE reservations SET status = 'RELEASED' WHERE request_key = ?", (_key("p"),)
        )
        db.commit()
    report = ledger.verify_chain()
    assert not report.ok
    assert report.reason == "reservation projection differs from events"


def _worker_code() -> str:
    return (
        "import hashlib, sys\n"
        "from pathlib import Path\n"
        "from buildarticle.fse.ledger.authorization import load_authorization\n"
        "from buildarticle.fse.ledger.ledger import BudgetRefused, FseBudgetLedger\n"
        "from buildarticle.fse.ledger.ledger import load_budget_policy\n"
        "db, auth, label = sys.argv[1], sys.argv[2], sys.argv[3]\n"
        "ledger = FseBudgetLedger(Path(db), policy=load_budget_policy(),\n"
        "    authorization=load_authorization(Path(auth)), run_id='race')\n"
        "key = hashlib.sha256(label.encode('utf-8')).hexdigest()\n"
        "try:\n"
        "    ledger.reserve('typesafe_jev', request_key=key, usd='0.3')\n"
        "except BudgetRefused:\n"
        "    sys.exit(2)\n"
    )


def test_eight_processes_racing_never_exceed_the_cap(tmp_path: Path) -> None:
    _authorization(tmp_path, jev="1.00")
    auth = tmp_path / "auth.json"
    db = tmp_path / "race.sqlite"
    code = _worker_code()
    workers = [
        subprocess.Popen([sys.executable, "-c", code, str(db), str(auth), str(i)]) for i in range(8)
    ]
    codes = [worker.wait(timeout=120) for worker in workers]
    assert codes.count(0) == 3  # 3 x 0.3 = 0.9 <= 1.0; the fourth would reach 1.2
    assert codes.count(2) == 5
    ledger = _ledger(db, load_authorization(auth), run_id="race")
    assert ledger.committed_usd("JEV") == "0.900000000"
    assert ledger.remaining_usd("JEV") == "0.100000000"
    with pytest.raises(BudgetRefused) as info:
        ledger.reserve("typesafe_jev", request_key=_key("later"), usd="0.11")
    assert info.value.reason == "COMPONENT_CAP"
    assert ledger.verify_chain().ok


def test_six_processes_with_the_same_key_allow_exactly_one_reservation(tmp_path: Path) -> None:
    _authorization(tmp_path, jev="1.00")
    auth = tmp_path / "auth.json"
    db = tmp_path / "same-key.sqlite"
    code = _worker_code()
    workers = [
        subprocess.Popen([sys.executable, "-c", code, str(db), str(auth), "same-attempt"])
        for _ in range(6)
    ]
    codes = [worker.wait(timeout=120) for worker in workers]
    assert codes.count(0) == 1
    assert codes.count(2) == 5
    ledger = _ledger(db, load_authorization(auth), run_id="race")
    assert ledger.committed_usd("JEV") == "0.300000000"
    assert ledger.verify_chain().ok


def test_unknown_tariff_estimate_preserves_null_observed_and_chain(tmp_path):
    auth = _authorization(tmp_path, jev="2", deepseek="2")
    ledger = _ledger(tmp_path / "ledger.db", auth)
    key = _key("smoke")
    ledger.reserve("typesafe_jev", request_key=key, usd="2")
    ledger.settle(key, observed_usd=None, usage={"input_tokens": 8232})
    ledger.reconcile_unknown_estimate(
        key, estimated_usd="0.000345744", evidence="researcher authorized tariff-based estimate"
    )
    row = ledger.lookup(key)
    assert row["status"] == "UNKNOWN_COST" and row["settled_usd"] is None
    assert row["reserved_usd"] == "0.000345744"
    assert ledger.verify_chain().ok
    with sqlite3.connect(ledger.path) as db:
        db.execute("UPDATE reservations SET reserved_nano=1 WHERE request_key=?", (key,))
    assert not ledger.verify_chain().ok
    with sqlite3.connect(ledger.path) as db:
        db.execute("UPDATE reservations SET reserved_nano=345744 WHERE request_key=?", (key,))
        db.execute("UPDATE reservations SET usage_json='{}' WHERE request_key=?", (key,))
    assert not ledger.verify_chain().ok
    with sqlite3.connect(ledger.path) as db:
        db.execute(
            "UPDATE reservations SET usage_json=? WHERE request_key=?",
            ('{"input_tokens":8232}', key),
        )
    with pytest.raises(ValueError, match="already reconciled"):
        ledger.reconcile_unknown_estimate(key, estimated_usd="0.0001", evidence="duplicate")
    ledger.reconcile_unknown_observed(key, observed_usd="0.000345744", evidence="provider invoice")
    assert ledger.lookup(key)["settled_usd"] == "0.000345744"
    assert json.loads(ledger.lookup(key)["usage_json"])["input_tokens"] == 8232
    assert ledger.verify_chain().ok
