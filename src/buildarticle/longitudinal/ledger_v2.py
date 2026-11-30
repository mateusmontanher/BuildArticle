"""Process-safe budget reservations backed by a transactional SQLite database.

Keep the database on a local filesystem supporting SQLite locking. A reservation
survives process death and remains committed until explicitly reconciled. This
module enforces a monetary ceiling; it does not authorize data transfers.
"""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from pathlib import Path
from typing import Any

from buildarticle.longitudinal.contracts import BudgetExceeded, Component, UsageRecord, fingerprint
from buildarticle.longitudinal.ledger import COMPONENTS, _to_nano, _usd, charge_for, usage_to_dict


def read_budget_summary(path: Path) -> dict[str, Any]:
    """Read a consistent budget snapshot without modifying the ledger database."""
    db = sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True, isolation_level=None)
    try:
        db.execute("BEGIN")
        cfg = SQLiteBudgetLedger._config(db)
        rows = db.execute(
            "SELECT component,status,COUNT(*),COALESCE(SUM(reserved),0),"
            "COALESCE(SUM(charged),0) FROM reservations GROUP BY component,status"
        ).fetchall()
        groups = [
            {
                "component": c,
                "status": s,
                "count": n,
                "reserved_usd": _usd(r),
                "charged_usd": _usd(ch),
            }
            for c, s, n, r, ch in rows
        ]
        committed = SQLiteBudgetLedger._total(db)
        db.commit()
        return {
            "global_cap_usd": _usd(int(cfg["global"])),
            "global_committed_usd": _usd(committed),
            "global_remaining_usd": _usd(max(0, int(cfg["global"]) - committed)),
            "groups": groups,
            "note": (
                "Committed includes outstanding reservations; unknown charges retain their "
                "reservation."
            ),
        }
    finally:
        db.close()


class SQLiteBudgetLedger:
    """Shared cap and per-component caps, immutable after database creation.

    Transactions serialize all decisions across independent processes and instances.
    Observed overruns are recorded even when they exceed the cap; no subsequent
    reservation may proceed until the total committed amount is within the cap.
    """

    def __init__(self, path: Path, caps_usd: Mapping[str, float], *, global_cap_usd: float):
        if set(caps_usd) - set(COMPONENTS):
            raise ValueError("unknown budget component")
        self.path = path
        path.parent.mkdir(parents=True, exist_ok=True)
        caps = {c: _to_nano(caps_usd.get(c, 0.0)) for c in COMPONENTS}
        config = json.dumps({"global": _to_nano(global_cap_usd), "caps": caps}, sort_keys=True)
        with self._transaction() as db:
            db.execute(
                "CREATE TABLE IF NOT EXISTS config "
                "(id INTEGER PRIMARY KEY CHECK(id=1), value TEXT NOT NULL)"
            )
            db.execute(
                "CREATE TABLE IF NOT EXISTS reservations (key TEXT PRIMARY KEY, "
                "component TEXT NOT NULL, reserved INTEGER NOT NULL, status TEXT NOT NULL, "
                "charged INTEGER, usage_fp TEXT)"
            )
            db.execute(
                "CREATE TABLE IF NOT EXISTS events (id INTEGER PRIMARY KEY AUTOINCREMENT, "
                "at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP, kind TEXT NOT NULL, "
                "key TEXT NOT NULL, detail TEXT NOT NULL)"
            )
            row = db.execute("SELECT value FROM config WHERE id=1").fetchone()
            if row is None:
                db.execute("INSERT INTO config VALUES (1, ?)", (config,))
            elif row[0] != config:
                raise ValueError("budget configuration differs from existing ledger")

    @contextmanager
    def _transaction(self) -> Iterator[sqlite3.Connection]:
        db = sqlite3.connect(self.path, timeout=30, isolation_level=None)
        try:
            db.execute("PRAGMA synchronous=FULL")
            db.execute("BEGIN IMMEDIATE")
            yield db
            db.commit()
        except BaseException:
            db.rollback()
            raise
        finally:
            db.close()

    @staticmethod
    def _config(db: sqlite3.Connection) -> dict[str, Any]:
        return dict(json.loads(db.execute("SELECT value FROM config WHERE id=1").fetchone()[0]))

    def bind_run_configuration(
        self, configuration: Mapping[str, Any], *, run_key: str = "default"
    ) -> str:
        """Bind a run to a configuration fingerprint, rejecting changes on resume.

        One shared ledger may serve several runs (development, smoke, pilot); each run key
        is bound independently. Only the fingerprint is persisted: callers must separately
        retain the public freeze, and must not treat this binding as an experimental freeze.
        """
        if not run_key:
            raise ValueError("run_key must be non-empty")
        digest = fingerprint(dict(configuration))
        with self._transaction() as db:
            db.execute(
                "CREATE TABLE IF NOT EXISTS run_configurations "
                "(run_key TEXT PRIMARY KEY, digest TEXT NOT NULL)"
            )
            row = db.execute(
                "SELECT digest FROM run_configurations WHERE run_key=?", (run_key,)
            ).fetchone()
            if row is None:
                db.execute("INSERT INTO run_configurations VALUES (?, ?)", (run_key, digest))
                self._event(db, "bind_run", run_key, {"digest": digest})
            elif row[0] != digest:
                raise ValueError("run configuration differs from the existing V2 run")
        return digest

    def record_simulator_attempt(self, key: str, stage: str, metadata: Mapping[str, Any]) -> None:
        """Append simulator attempt lifecycle evidence against an existing reservation."""
        if stage not in (
            "transport_succeeded",
            "transport_failed",
            "schema_accepted",
            "schema_rejected",
        ):
            raise ValueError("invalid simulator attempt stage")
        with self._transaction() as db:
            row = db.execute("SELECT component FROM reservations WHERE key=?", (key,)).fetchone()
            if row is None or row[0] != "SIMULATOR":
                raise ValueError("simulator reservation required")
            self._event(db, f"simulator_{stage}", key, metadata)

    @staticmethod
    def _total(db: sqlite3.Connection, component: str | None = None) -> int:
        query = (
            "SELECT COALESCE(SUM(CASE WHEN status='reserved' THEN reserved "
            "WHEN status='settled' THEN charged ELSE 0 END),0) FROM reservations"
        )
        if component is not None:
            query += " WHERE component=?"
        return int(db.execute(query, (component,) if component is not None else ()).fetchone()[0])

    @staticmethod
    def _event(db: sqlite3.Connection, kind: str, key: str, detail: Mapping[str, Any]) -> None:
        db.execute(
            "INSERT INTO events(kind,key,detail) VALUES(?,?,?)",
            (kind, key, json.dumps(detail, sort_keys=True)),
        )

    def reserve(
        self,
        component: Component,
        usd: float,
        *,
        key: str,
        meta: Mapping[str, Any] | None = None,
        simulator_request_sha256: str | None = None,
    ) -> None:
        if component not in COMPONENTS or not key:
            raise ValueError("invalid component or reservation key")
        if simulator_request_sha256 is not None and (
            component != "SIMULATOR"
            or len(simulator_request_sha256) != 64
            or any(c not in "0123456789abcdef" for c in simulator_request_sha256)
        ):
            raise ValueError("invalid simulator request fingerprint")
        nano = _to_nano(usd)
        refused = False
        with self._transaction() as db:
            row = db.execute(
                "SELECT component,reserved,status FROM reservations WHERE key=?", (key,)
            ).fetchone()
            if row is not None:
                raise ValueError("reservation key already used")
            cfg = self._config(db)
            cap = int(cfg["caps"][component])
            overrun = db.execute(
                "SELECT 1 FROM reservations WHERE status='settled' AND charged > reserved LIMIT 1"
            ).fetchone()
            refused = bool(
                overrun
                or cap == 0
                or self._total(db, component) + nano > cap
                or self._total(db) + nano > int(cfg["global"])
            )
            if refused:
                self._event(
                    db,
                    "refused",
                    key,
                    {
                        "component": component,
                        "nano": nano,
                        "overrun": bool(overrun),
                        "meta": dict(meta or {}),
                    },
                )
            else:
                db.execute(
                    "INSERT INTO reservations(key,component,reserved,status) "
                    "VALUES(?,?,?,'reserved')",
                    (key, component, nano),
                )
                self._event(
                    db,
                    "reserve",
                    key,
                    {"component": component, "nano": nano, "meta": dict(meta or {})},
                )
                if simulator_request_sha256 is not None:
                    self._event(
                        db, "simulator_started", key, {"request_sha256": simulator_request_sha256}
                    )
        if refused:
            raise BudgetExceeded(
                "reservation exceeds authorized budget or ledger halted after overrun"
            )

    def settle(
        self, key: str, usage: UsageRecord, *, meta: Mapping[str, Any] | None = None
    ) -> None:
        data = usage_to_dict(usage)
        fp = fingerprint(data)
        with self._transaction() as db:
            row = db.execute(
                "SELECT component,reserved,status,usage_fp FROM reservations WHERE key=?", (key,)
            ).fetchone()
            if row is None:
                raise KeyError(key)
            component, reserved, status, prior_fp = row
            if status == "settled" and prior_fp == fp:
                return
            if status != "reserved":
                raise ValueError("reservation already closed")
            if usage.component != component:
                raise ValueError("usage component differs from reservation")
            charge, basis = charge_for(usage, reserved)
            db.execute(
                "UPDATE reservations SET status='settled',charged=?,usage_fp=? WHERE key=?",
                (charge, fp, key),
            )
            self._event(
                db,
                "settle",
                key,
                {"charge_nano": charge, "basis": basis, "usage": data, "meta": dict(meta or {})},
            )

    def release(self, key: str) -> None:
        """Release only after external evidence establishes no charge can occur."""
        with self._transaction() as db:
            row = db.execute("SELECT status FROM reservations WHERE key=?", (key,)).fetchone()
            if row is None:
                raise KeyError(key)
            if row[0] == "released":
                return
            if row[0] != "reserved":
                raise ValueError("reservation already settled")
            db.execute("UPDATE reservations SET status='released' WHERE key=?", (key,))
            self._event(db, "release", key, {})

    def remaining_usd(self, component: Component) -> float:
        if component not in COMPONENTS:
            raise ValueError("invalid component")
        with self._transaction() as db:
            cfg = self._config(db)
            return _usd(
                max(
                    0,
                    min(
                        int(cfg["global"]) - self._total(db),
                        int(cfg["caps"][component]) - self._total(db, component),
                    ),
                )
            )
