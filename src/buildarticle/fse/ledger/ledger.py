"""FSE budget ledger: reservations before paid calls, hash-chained append-only events.

Rules (DECISION_LOG D-09, D-16):

- Without an authorization record every reservation is refused.
- Each paid route has its own component (JEV or DEEPSEEK). Caps come only from the authorization
  record; the policy file keeps zero placeholders. Caps are frozen in the ``config`` table.
- ``reserve`` and every state change run inside ``BEGIN IMMEDIATE`` on a local SQLite file, with a
  30 second timeout and ``synchronous=FULL``, as in ``buildarticle.longitudinal.ledger_v2``.
- Amounts are decimal strings with nine decimals. Arithmetic is exact, in integer nano-USD.
- A settlement with an observed cost stores it. A settlement without one stores UNKNOWN_COST with
  ``settled_usd`` NULL and keeps the reserved amount counted as at risk, never as zero spend.
- ``events`` is append-only (triggers) and hash-chained. ``verify_chain`` recomputes every row
  hash, reports the first break, and replays the events against the ``reservations`` projection.
- A RESERVED row written by another ``run_id`` (a reservation left open at restart) blocks new
  reservations on its route until ``reconcile`` resolves it. Open reservations of the same run
  count against the caps but do not block, so concurrent workers can use the budget up to the cap.
- An observed cost above its reservation halts further reservations (overrun halt).
"""

from __future__ import annotations

import datetime as dt
import hashlib
import json
import re
import sqlite3
from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any, Final

from buildarticle.fse.contracts import PAID_ROUTES, canonical_json, sha256_of_json
from buildarticle.fse.ledger.authorization import (
    REPO_ROOT,
    AuthorizationError,
    AuthorizationRecord,
    parse_ceiling_usd,
    require_route,
)

DEFAULT_POLICY_PATH: Final[Path] = REPO_ROOT / "configs" / "fse" / "budget_policy_v1.json"
LEDGER_VERSION: Final[str] = "fse-budget-ledger-v1"
GENESIS_HASH: Final[str] = "0" * 64
NANO: Final[int] = 1_000_000_000
MAX_DECIMALS: Final[int] = 9

RESERVED: Final[str] = "RESERVED"
SETTLED: Final[str] = "SETTLED"
RELEASED: Final[str] = "RELEASED"
UNKNOWN_COST: Final[str] = "UNKNOWN_COST"
REFUSED: Final[str] = "REFUSED"
NO_API_CHARGE: Final[str] = "NO_API_CHARGE"
RESERVATION_STATES: Final[tuple[str, ...]] = (RESERVED, SETTLED, RELEASED, UNKNOWN_COST)
DECISIONS: Final[tuple[str, ...]] = ("SETTLE_OBSERVED", "SETTLE_UNKNOWN", "RELEASE_NO_CHARGE")
SUBSCRIPTION_ROUTE: Final[str] = "haiku_subagent_subscription"

_SHA256_HEX: Final = re.compile(r"[0-9a-f]{64}")


class BudgetRefused(RuntimeError):
    """A reservation was refused. ``reason`` is a stable code; the refusal is logged."""

    def __init__(self, reason: str, message: str) -> None:
        super().__init__(f"{reason}: {message}")
        self.reason = reason


class DuplicateRequestKey(BudgetRefused):
    """The request key already exists; the caller should use the cached settlement instead."""

    def __init__(self, status: str) -> None:
        super().__init__(
            "DUPLICATE_REQUEST_KEY", f"request key already exists with status {status}"
        )
        self.status = status


class LedgerConfigurationError(ValueError):
    """The ledger configuration differs from the configuration frozen at creation."""


@dataclass(frozen=True, slots=True)
class BudgetPolicy:
    fingerprint: str
    route_components: Mapping[str, str]
    components: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class ChainReport:
    ok: bool
    events_checked: int
    first_break_id: int | None
    reason: str | None


def load_budget_policy(path: Path = DEFAULT_POLICY_PATH) -> BudgetPolicy:
    """Load the budget policy. Its ceilings must stay zero: caps come from the authorization."""
    document = json.loads(path.read_text(encoding="utf-8"))
    routes: Mapping[str, Any] = document["routes"]
    paid = {route: str(spec["component"]) for route, spec in routes.items() if spec["paid"] is True}
    if set(paid) != set(PAID_ROUTES):
        raise LedgerConfigurationError("policy paid routes differ from contracts.PAID_ROUTES")
    if len(set(paid.values())) != len(paid):
        raise LedgerConfigurationError("each paid route needs its own budget component")
    components: Mapping[str, Any] = document["components"]
    if not set(paid.values()) <= set(components):
        raise LedgerConfigurationError("a paid route maps to an unknown component")
    for name, spec in components.items():
        if parse_ceiling_usd(spec["ceiling_usd"]) != 0:
            raise LedgerConfigurationError(f"policy ceiling for {name} must stay zero")
    if parse_ceiling_usd(document["global_ceiling_usd"]) != 0:
        raise LedgerConfigurationError("policy global ceiling must stay zero")
    return BudgetPolicy(
        fingerprint=sha256_of_json(document),
        route_components=dict(paid),
        components=tuple(components),
    )


def to_nano(amount: str) -> int:
    """Exact conversion of a non-negative decimal string (at most 9 decimals) to nano-USD."""
    if not isinstance(amount, str):
        raise TypeError("amounts must be decimal strings, never floats")
    if not amount or amount != amount.strip():
        raise ValueError(f"invalid amount {amount!r}")
    try:
        value = Decimal(amount)
    except InvalidOperation as exc:
        raise ValueError(f"invalid amount {amount!r}") from exc
    if not value.is_finite() or value < 0:
        raise ValueError(f"amount must be finite and >= 0, got {amount!r}")
    exponent = value.as_tuple().exponent
    if not isinstance(exponent, int) or exponent < -MAX_DECIMALS:
        raise ValueError(f"amounts may have at most {MAX_DECIMALS} decimals")
    return int(value.scaleb(MAX_DECIMALS))


def from_nano(nano: int) -> str:
    if nano < 0:
        raise ValueError("nano-USD amounts cannot be negative")
    return f"{nano // NANO}.{nano % NANO:09d}"


def make_request_key(*, route: str, model_id: str, config_fingerprint: str, body: bytes) -> str:
    """Cache and reservation key: SHA-256 over route, model, configuration and the exact body."""
    return sha256_of_json(
        {
            "route": route,
            "model_id": model_id,
            "config_fingerprint": config_fingerprint,
            "body_sha256": hashlib.sha256(body).hexdigest(),
        }
    )


def _is_sha256(value: str) -> bool:
    return bool(_SHA256_HEX.fullmatch(value))


def _row_hash(fields: Mapping[str, Any]) -> str:
    return sha256_of_json(dict(fields))


class FseBudgetLedger:
    """Process-safe FSE budget ledger backed by a local SQLite file."""

    def __init__(
        self,
        path: Path,
        *,
        policy: BudgetPolicy,
        authorization: AuthorizationRecord | None,
        run_id: str,
        timeout_s: float = 30.0,
    ) -> None:
        if not run_id or len(run_id) > 128:
            raise ValueError("run_id must be 1 to 128 characters")
        self.path = path
        self.run_id = run_id
        self._policy = policy
        self._timeout = timeout_s
        self._has_record = authorization is not None
        path.parent.mkdir(parents=True, exist_ok=True)
        caps: dict[str, int] = {component: 0 for component in policy.components}
        refusals: dict[str, str] = {}
        for route in sorted(policy.route_components):
            try:
                entry = require_route(route, authorization)
            except AuthorizationError as exc:
                refusals[route] = str(exc)
                continue
            caps[policy.route_components[route]] = int(
                parse_ceiling_usd(entry.ceiling_usd).scaleb(MAX_DECIMALS)
            )
        self._caps = caps
        self._refusals = refusals
        self._global_cap = sum(caps.values())
        config = {
            "ledger_version": LEDGER_VERSION,
            "policy_fingerprint": policy.fingerprint,
            "authorization_fingerprint": (
                None if authorization is None else authorization.fingerprint
            ),
            "component_caps_nano": dict(sorted(caps.items())),
            "global_cap_nano": self._global_cap,
            "route_refusals": dict(sorted(refusals.items())),
        }
        self._config_text = canonical_json(config)
        with self._transaction() as db:
            self._create_schema(db)
            row = db.execute("SELECT value FROM config WHERE id = 1").fetchone()
            if row is None:
                db.execute("INSERT INTO config (id, value) VALUES (1, ?)", (self._config_text,))
                self._append(
                    db,
                    kind="open",
                    route=None,
                    component=None,
                    request_key=None,
                    status=None,
                    reserved_usd=None,
                    settled_usd=None,
                    detail=config,
                )
            elif row[0] != self._config_text:
                raise LedgerConfigurationError(
                    "ledger configuration differs from the frozen configuration; "
                    "caps are fixed after creation"
                )

    @contextmanager
    def _transaction(self) -> Iterator[sqlite3.Connection]:
        db = sqlite3.connect(self.path, timeout=self._timeout, isolation_level=None)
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
    def _create_schema(db: sqlite3.Connection) -> None:
        db.execute(
            "CREATE TABLE IF NOT EXISTS config "
            "(id INTEGER PRIMARY KEY CHECK (id = 1), value TEXT NOT NULL)"
        )
        db.execute(
            "CREATE TABLE IF NOT EXISTS events ("
            "id INTEGER PRIMARY KEY, prev_hash TEXT NOT NULL, row_hash TEXT NOT NULL, "
            "at_utc TEXT NOT NULL, kind TEXT NOT NULL, route TEXT, component TEXT, "
            "request_key TEXT, run_id TEXT NOT NULL, status TEXT, reserved_usd TEXT, "
            "settled_usd TEXT, detail TEXT NOT NULL)"
        )
        db.execute(
            "CREATE TABLE IF NOT EXISTS reservations ("
            "request_key TEXT PRIMARY KEY, route TEXT NOT NULL, component TEXT NOT NULL, "
            "run_id TEXT NOT NULL, reserved_nano INTEGER NOT NULL CHECK (reserved_nano > 0), "
            "reserved_usd TEXT NOT NULL, "
            "status TEXT NOT NULL CHECK (status IN ('RESERVED', 'SETTLED', 'RELEASED', "
            "'UNKNOWN_COST')), "
            "settled_nano INTEGER CHECK (settled_nano IS NULL OR settled_nano >= 0), "
            "settled_usd TEXT, usage_json TEXT, opened_event_id INTEGER NOT NULL, "
            "closed_event_id INTEGER, "
            "CHECK ((status = 'SETTLED') = (settled_nano IS NOT NULL)))"
        )
        db.execute(
            "CREATE TRIGGER IF NOT EXISTS events_no_update BEFORE UPDATE ON events "
            "BEGIN SELECT RAISE(ABORT, 'events is append-only'); END"
        )
        db.execute(
            "CREATE TRIGGER IF NOT EXISTS events_no_delete BEFORE DELETE ON events "
            "BEGIN SELECT RAISE(ABORT, 'events is append-only'); END"
        )

    def _append(
        self,
        db: sqlite3.Connection,
        *,
        kind: str,
        route: str | None,
        component: str | None,
        request_key: str | None,
        status: str | None,
        reserved_usd: str | None,
        settled_usd: str | None,
        detail: Mapping[str, Any],
    ) -> int:
        previous = db.execute("SELECT row_hash FROM events ORDER BY id DESC LIMIT 1").fetchone()
        prev_hash = str(previous[0]) if previous is not None else GENESIS_HASH
        new_id = int(db.execute("SELECT COALESCE(MAX(id), 0) + 1 FROM events").fetchone()[0])
        at_utc = dt.datetime.now(dt.UTC).isoformat(timespec="seconds")
        detail_text = canonical_json(dict(detail))
        fields: dict[str, Any] = {
            "id": new_id,
            "prev_hash": prev_hash,
            "at_utc": at_utc,
            "kind": kind,
            "route": route,
            "component": component,
            "request_key": request_key,
            "run_id": self.run_id,
            "status": status,
            "reserved_usd": reserved_usd,
            "settled_usd": settled_usd,
            "detail": detail_text,
        }
        db.execute(
            "INSERT INTO events (id, prev_hash, row_hash, at_utc, kind, route, component, "
            "request_key, run_id, status, reserved_usd, settled_usd, detail) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                new_id,
                prev_hash,
                _row_hash(fields),
                at_utc,
                kind,
                route,
                component,
                request_key,
                self.run_id,
                status,
                reserved_usd,
                settled_usd,
                detail_text,
            ),
        )
        return new_id

    @staticmethod
    def _committed(db: sqlite3.Connection, component: str | None = None) -> int:
        """Money counted against caps: open and unknown-cost amounts at risk, plus observed cost."""
        sql = (
            "SELECT COALESCE(SUM(CASE WHEN status IN ('RESERVED', 'UNKNOWN_COST') "
            "THEN reserved_nano WHEN status = 'SETTLED' THEN settled_nano ELSE 0 END), 0) "
            "FROM reservations"
        )
        params: tuple[str, ...] = ()
        if component is not None:
            sql += " WHERE component = ?"
            params = (component,)
        return int(db.execute(sql, params).fetchone()[0])

    @staticmethod
    def _row(db: sqlite3.Connection, request_key: str) -> dict[str, Any]:
        cursor = db.execute(
            "SELECT request_key, route, component, run_id, reserved_nano, reserved_usd, status, "
            "settled_nano, settled_usd, usage_json, opened_event_id, closed_event_id "
            "FROM reservations WHERE request_key = ?",
            (request_key,),
        )
        found = cursor.fetchone()
        if found is None:
            raise KeyError(f"unknown reservation {request_key!r}")
        names = [column[0] for column in cursor.description]
        return dict(zip(names, found, strict=True))

    def _close(
        self,
        db: sqlite3.Connection,
        row: Mapping[str, Any],
        status: str,
        settled_nano: int | None,
        *,
        kind: str,
        usage: Mapping[str, Any] | None,
        detail: Mapping[str, Any],
    ) -> None:
        settled_usd = None if settled_nano is None else from_nano(settled_nano)
        usage_text = None if usage is None else canonical_json(dict(usage))
        event_id = self._append(
            db,
            kind=kind,
            route=str(row["route"]),
            component=str(row["component"]),
            request_key=str(row["request_key"]),
            status=status,
            reserved_usd=str(row["reserved_usd"]),
            settled_usd=settled_usd,
            detail={**detail, "usage": dict(usage or {})},
        )
        db.execute(
            "UPDATE reservations SET status = ?, settled_nano = ?, settled_usd = ?, "
            "usage_json = ?, closed_event_id = ? WHERE request_key = ?",
            (status, settled_nano, settled_usd, usage_text, event_id, row["request_key"]),
        )

    def reserve(
        self,
        route: str,
        *,
        request_key: str,
        usd: str,
        meta: Mapping[str, Any] | None = None,
    ) -> None:
        """Reserve ``usd`` for one paid call, or raise ``BudgetRefused`` (refusal is logged)."""
        if route not in self._policy.route_components:
            raise ValueError(f"{route!r} is not a paid route")
        if not _is_sha256(request_key):
            raise ValueError("request_key must be a SHA-256 hex digest (see make_request_key)")
        nano = to_nano(usd)
        if nano <= 0:
            raise ValueError("a reservation must be greater than zero")
        component = self._policy.route_components[route]
        refusal: tuple[str, str] | None = None
        duplicate_status: str | None = None
        detail: dict[str, Any] = {"meta": dict(meta or {}), "requested_nano": nano}
        with self._transaction() as db:
            existing = db.execute(
                "SELECT status FROM reservations WHERE request_key = ?", (request_key,)
            ).fetchone()
            if existing is not None:
                duplicate_status = str(existing[0])
                refusal = ("DUPLICATE_REQUEST_KEY", f"existing status {duplicate_status}")
            elif not self._has_record:
                refusal = ("NO_AUTHORIZATION", "no budget authorization record: paid calls refused")
            elif route in self._refusals:
                refusal = ("ROUTE_NOT_AUTHORIZED", self._refusals[route])
            elif db.execute(
                "SELECT 1 FROM reservations WHERE status = 'SETTLED' "
                "AND settled_nano > reserved_nano LIMIT 1"
            ).fetchone():
                refusal = ("OVERRUN_HALT", "an observed cost exceeded its reservation")
            else:
                orphans = db.execute(
                    "SELECT request_key FROM reservations WHERE status = 'RESERVED' "
                    "AND route = ? AND run_id <> ? ORDER BY opened_event_id LIMIT 5",
                    (route, self.run_id),
                ).fetchall()
                if orphans:
                    refusal = (
                        "ORPHANED_OPEN_RESERVATION",
                        f"{len(orphans)} open reservation(s) from another run on this route",
                    )
                elif self._committed(db, component) + nano > self._caps[component]:
                    refusal = ("COMPONENT_CAP", f"{component} cap would be exceeded")
                elif self._committed(db) + nano > self._global_cap:
                    refusal = ("GLOBAL_CAP", "global cap would be exceeded")
            if refusal is not None:
                self._append(
                    db,
                    kind="refused",
                    route=route,
                    component=component,
                    request_key=request_key,
                    status=REFUSED,
                    reserved_usd=from_nano(nano),
                    settled_usd=None,
                    detail={**detail, "reason": refusal[0], "message": refusal[1]},
                )
            else:
                event_id = self._append(
                    db,
                    kind="reserve",
                    route=route,
                    component=component,
                    request_key=request_key,
                    status=RESERVED,
                    reserved_usd=from_nano(nano),
                    settled_usd=None,
                    detail=detail,
                )
                db.execute(
                    "INSERT INTO reservations (request_key, route, component, run_id, "
                    "reserved_nano, reserved_usd, status, settled_nano, settled_usd, usage_json, "
                    "opened_event_id, closed_event_id) "
                    "VALUES (?, ?, ?, ?, ?, ?, 'RESERVED', NULL, NULL, NULL, ?, NULL)",
                    (request_key, route, component, self.run_id, nano, from_nano(nano), event_id),
                )
        if duplicate_status is not None:
            raise DuplicateRequestKey(duplicate_status)
        if refusal is not None:
            raise BudgetRefused(refusal[0], refusal[1])

    def settle(
        self,
        request_key: str,
        *,
        observed_usd: str | None,
        usage: Mapping[str, Any] | None = None,
    ) -> str:
        """Close a reservation. No observed cost means UNKNOWN_COST, which stays at risk."""
        observed_nano = None if observed_usd is None else to_nano(observed_usd)
        target = SETTLED if observed_nano is not None else UNKNOWN_COST
        with self._transaction() as db:
            row = self._row(db, request_key)
            if row["status"] != RESERVED:
                same = row["status"] == target and row["settled_nano"] == observed_nano
                if same:
                    return str(row["status"])
                raise ValueError(f"reservation {request_key[:12]} is already {row['status']}")
            overrun = observed_nano is not None and observed_nano > int(row["reserved_nano"])
            self._close(
                db,
                row,
                target,
                observed_nano,
                kind="settle",
                usage=usage,
                detail={"overrun": overrun},
            )
        return target

    def release(self, request_key: str, *, evidence: str) -> str:
        """Release an open reservation. Only for evidence that no request reached the provider."""
        if not evidence.strip():
            raise ValueError("release requires evidence that no charge can occur")
        with self._transaction() as db:
            row = self._row(db, request_key)
            if row["status"] == RELEASED:
                return RELEASED
            if row["status"] != RESERVED:
                raise ValueError(f"reservation {request_key[:12]} is already {row['status']}")
            self._close(
                db, row, RELEASED, None, kind="release", usage=None, detail={"evidence": evidence}
            )
        return RELEASED

    def reconcile(
        self,
        request_key: str,
        decision: str,
        *,
        evidence: str,
        observed_usd: str | None = None,
    ) -> str:
        """Resolve an open reservation left by an earlier run, with a recorded decision."""
        if decision not in DECISIONS:
            raise ValueError(f"decision must be one of {DECISIONS}")
        if not evidence.strip():
            raise ValueError("reconcile requires evidence")
        if (decision == "SETTLE_OBSERVED") != (observed_usd is not None):
            raise ValueError("observed_usd is required exactly for SETTLE_OBSERVED")
        observed_nano = None if observed_usd is None else to_nano(observed_usd)
        target = {
            "SETTLE_OBSERVED": SETTLED,
            "SETTLE_UNKNOWN": UNKNOWN_COST,
            "RELEASE_NO_CHARGE": RELEASED,
        }[decision]
        with self._transaction() as db:
            row = self._row(db, request_key)
            if row["status"] != RESERVED:
                raise ValueError("only an open reservation can be reconciled")
            self._close(
                db,
                row,
                target,
                observed_nano,
                kind="reconcile",
                usage=None,
                detail={"decision": decision, "evidence": evidence},
            )
        return target

    def reconcile_unknown_estimate(
        self, request_key: str, *, estimated_usd: str, evidence: str
    ) -> None:
        """Record an authorized tariff estimate while retaining UNKNOWN_COST and a null bill.

        This replaces the at-risk reservation with the estimated amount; it does not assert that
        the provider has invoiced that amount. The evidence must explain the estimate and approval.
        """
        if not evidence.strip():
            raise ValueError("estimate reconciliation requires evidence")
        amount = to_nano(estimated_usd)
        if amount <= 0:
            raise ValueError("estimate must be positive")
        with self._transaction() as db:
            row = self._row(db, request_key)
            if row["status"] != UNKNOWN_COST:
                raise ValueError("only UNKNOWN_COST may be reconciled as an estimate")
            if db.execute(
                "SELECT 1 FROM events WHERE request_key=? AND kind='estimate_reconcile'",
                (request_key,),
            ).fetchone():
                raise ValueError("estimate already reconciled; preserve the original evidence")
            if amount > int(row["reserved_nano"]):
                raise ValueError("estimate exceeds original reservation")
            event_id = self._append(
                db,
                kind="estimate_reconcile",
                route=row["route"],
                component=row["component"],
                request_key=request_key,
                status=UNKNOWN_COST,
                reserved_usd=from_nano(amount),
                settled_usd=None,
                detail={
                    "evidence": evidence,
                    "previous_reservation_usd": row["reserved_usd"],
                    "classification": "TARIFF_ESTIMATE_NOT_INVOICE",
                },
            )
            db.execute(
                "UPDATE reservations SET reserved_nano=?, reserved_usd=?, "
                "closed_event_id=? WHERE request_key=?",
                (amount, from_nano(amount), event_id, request_key),
            )

    def reconcile_unknown_observed(
        self, request_key: str, *, observed_usd: str, evidence: str
    ) -> None:
        """Record a subsequently evidenced provider charge, preserving the estimate event."""
        if not evidence.strip():
            raise ValueError("provider charge reconciliation requires evidence")
        amount = to_nano(observed_usd)
        with self._transaction() as db:
            row = self._row(db, request_key)
            if row["status"] != UNKNOWN_COST:
                raise ValueError("only UNKNOWN_COST may be reconciled with a provider charge")
            self._close(
                db,
                row,
                SETTLED,
                amount,
                kind="reconcile",
                usage=json.loads(row["usage_json"]) if row["usage_json"] else None,
                detail={"evidence": evidence, "overrun": amount > int(row["reserved_nano"])},
            )

    def open_reservations(self) -> list[dict[str, Any]]:
        with self._transaction() as db:
            cursor = db.execute(
                "SELECT request_key, route, component, run_id, reserved_usd, opened_event_id "
                "FROM reservations WHERE status = 'RESERVED' ORDER BY opened_event_id"
            )
            names = [column[0] for column in cursor.description]
            return [dict(zip(names, found, strict=True)) for found in cursor.fetchall()]

    def lookup(self, request_key: str) -> dict[str, Any] | None:
        with self._transaction() as db:
            exists = db.execute(
                "SELECT 1 FROM reservations WHERE request_key = ?", (request_key,)
            ).fetchone()
            return self._row(db, request_key) if exists is not None else None

    def committed_usd(self, component: str | None = None) -> str:
        with self._transaction() as db:
            return from_nano(self._committed(db, component))

    def remaining_usd(self, component: str) -> str:
        if component not in self._caps:
            raise ValueError(f"unknown component {component!r}")
        with self._transaction() as db:
            own = self._committed(db, component)
            total = self._committed(db)
        return from_nano(max(0, min(self._caps[component] - own, self._global_cap - total)))

    def record_subscription_usage(
        self,
        *,
        request_key: str,
        harness_reported_tokens: int | None,
        meta: Mapping[str, Any] | None = None,
    ) -> None:
        """Log subscription-route usage: no API charge, tokens UNKNOWN unless harness-reported."""
        if not _is_sha256(request_key):
            raise ValueError("request_key must be a SHA-256 hex digest")
        with self._transaction() as db:
            seen = db.execute(
                "SELECT 1 FROM events WHERE kind = 'subscription_usage' AND request_key = ?",
                (request_key,),
            ).fetchone()
            if seen is not None:
                return
            self._append(
                db,
                kind="subscription_usage",
                route=SUBSCRIPTION_ROUTE,
                component="SUBSCRIPTION_HAIKU",
                request_key=request_key,
                status=NO_API_CHARGE,
                reserved_usd=None,
                settled_usd=None,
                detail={
                    "harness_reported_tokens": harness_reported_tokens,
                    "token_status": (
                        "HARNESS_REPORTED" if harness_reported_tokens is not None else "UNKNOWN"
                    ),
                    "meta": dict(meta or {}),
                },
            )

    def verify_chain(self) -> ChainReport:
        """Recompute every row hash, check the links, then replay events against reservations."""
        with self._transaction() as db:
            rows = db.execute(
                "SELECT id, prev_hash, row_hash, at_utc, kind, route, component, request_key, "
                "run_id, status, reserved_usd, settled_usd, detail FROM events ORDER BY id"
            ).fetchall()
            prev = GENESIS_HASH
            for position, row in enumerate(rows, start=1):
                (
                    event_id,
                    prev_hash,
                    row_hash,
                    at_utc,
                    kind,
                    route,
                    component,
                    request_key,
                    run_id,
                    status,
                    reserved_usd,
                    settled_usd,
                    detail,
                ) = row
                if event_id != position:
                    return ChainReport(
                        False, len(rows), int(event_id), "event ids are not consecutive"
                    )
                if prev_hash != prev:
                    return ChainReport(False, len(rows), int(event_id), "prev_hash does not link")
                fields = {
                    "id": event_id,
                    "prev_hash": prev_hash,
                    "at_utc": at_utc,
                    "kind": kind,
                    "route": route,
                    "component": component,
                    "request_key": request_key,
                    "run_id": run_id,
                    "status": status,
                    "reserved_usd": reserved_usd,
                    "settled_usd": settled_usd,
                    "detail": detail,
                }
                if _row_hash(fields) != row_hash:
                    return ChainReport(False, len(rows), int(event_id), "row_hash mismatch")
                prev = str(row_hash)
            broken = self._projection_break(db, rows)
        if broken is not None:
            return ChainReport(False, len(rows), broken[0], broken[1])
        return ChainReport(True, len(rows), None, None)

    @staticmethod
    def _projection_break(
        db: sqlite3.Connection, rows: list[tuple[Any, ...]]
    ) -> tuple[int | None, str] | None:
        """Replay reservation events and compare the result with the reservations table."""
        state: dict[str, dict[str, Any]] = {}
        last_event: dict[str, int] = {}
        for row in rows:
            event_id, kind, route, component, request_key = row[0], row[4], row[5], row[6], row[7]
            run_id, status, reserved_usd, settled_usd = row[8], row[9], row[10], row[11]
            if kind == "reserve":
                state[request_key] = {
                    "route": route,
                    "component": component,
                    "run_id": run_id,
                    "status": status,
                    "reserved_usd": reserved_usd,
                    "settled_usd": None,
                    "usage": None,
                }
            elif kind in ("settle", "release", "reconcile", "estimate_reconcile"):
                if request_key not in state:
                    return int(event_id), "state change without a reservation event"
                state[request_key]["status"] = status
                state[request_key]["settled_usd"] = settled_usd
                if kind == "estimate_reconcile":
                    state[request_key]["reserved_usd"] = reserved_usd
                else:
                    usage = json.loads(row[12]).get("usage")
                    state[request_key]["usage"] = usage or None
            else:
                continue
            last_event[request_key] = int(event_id)
        for request_key, expected in state.items():
            found = db.execute(
                "SELECT route, component, run_id, status, reserved_usd, settled_usd, "
                "reserved_nano, settled_nano, usage_json "
                "FROM reservations WHERE request_key = ?",
                (request_key,),
            ).fetchone()
            wanted = (
                expected["route"],
                expected["component"],
                expected["run_id"],
                expected["status"],
                expected["reserved_usd"],
                expected["settled_usd"],
            )
            if found is None or tuple(found[:6]) != wanted:
                return last_event[request_key], "reservation projection differs from events"
            try:
                if found[6] != to_nano(found[4]) or (
                    found[7] != (None if found[5] is None else to_nano(found[5]))
                ):
                    return last_event[
                        request_key
                    ], "reservation numeric values differ from recorded amounts"
            except (ValueError, TypeError):
                return last_event[request_key], "reservation amounts are malformed"
            try:
                usage = json.loads(found[8]) if found[8] else None
                if (usage or None) != expected["usage"]:
                    return last_event[request_key], "reservation usage differs from events"
            except (ValueError, TypeError):
                return last_event[request_key], "reservation usage is malformed"
        count = int(db.execute("SELECT COUNT(*) FROM reservations").fetchone()[0])
        if count != len(state):
            return None, "reservations table has rows without events"
        return None
