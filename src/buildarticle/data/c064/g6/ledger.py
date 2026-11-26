"""Restricted local inference ledger for G6.3 (sqlite; the path is always explicit).

The ledger is RESTRICTED: it stores raw provider responses. It must live outside tracked
paths; no default location exists. Every attempt is reserved before any request is sent,
inside ``BEGIN IMMEDIATE``, so that scope, retry, idempotency and budget checks cannot race.

Accounting rules:

* accounted spend = billed cost when known, otherwise the reservation (conservative: an
  interrupted or uncertain request is charged its full reserve);
* a subscription-billed provider (Haiku via the Claude Code Agent tool) reserves and records
  0 nano-USD but still counts requests and harness-reported tokens;
* technical failures never store a raw response and never surface as linguistic results;
  only ``success`` rows can be read back as outcomes (``successful_response``).
"""

from __future__ import annotations

import hashlib
import sqlite3
from collections.abc import Iterator, Mapping, Set
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

DEFAULT_MAX_ATTEMPTS = 2  # one primary attempt + one retry
STATUSES = ("reserved", "success", "invalid_output", "technical_failure", "quarantined")
FailureKind = Literal["invalid_output", "technical_failure"]
Billing = Literal["metered", "subscription"]

SCHEMA = """
CREATE TABLE IF NOT EXISTS g6_protocol (
    singleton INTEGER PRIMARY KEY CHECK (singleton = 1),
    fingerprint TEXT NOT NULL,
    bound_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS g6_scope (
    cache_key TEXT PRIMARY KEY
);
CREATE TABLE IF NOT EXISTS g6_attempts (
    attempt_id INTEGER PRIMARY KEY AUTOINCREMENT,
    cache_key TEXT NOT NULL REFERENCES g6_scope (cache_key),
    payload_fp TEXT NOT NULL,
    provider TEXT NOT NULL,
    model TEXT NOT NULL,
    prompt_version TEXT NOT NULL,
    repeat_index INTEGER NOT NULL CHECK (repeat_index >= 0),
    attempt_no INTEGER NOT NULL CHECK (attempt_no >= 1),
    billing TEXT NOT NULL CHECK (billing IN ('metered', 'subscription')),
    status TEXT NOT NULL CHECK (status IN
        ('reserved', 'success', 'invalid_output', 'technical_failure', 'quarantined')),
    failure_kind TEXT CHECK (failure_kind IN ('invalid_output', 'technical_failure')),
    error_code TEXT,
    input_tokens INTEGER CHECK (input_tokens >= 0),
    output_tokens INTEGER CHECK (output_tokens >= 0),
    cost_nano_usd INTEGER CHECK (cost_nano_usd >= 0),
    reserved_nano_usd INTEGER NOT NULL CHECK (reserved_nano_usd >= 0),
    latency_ms INTEGER CHECK (latency_ms >= 0),
    response_sha256 TEXT,
    raw_response BLOB,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    finished_at TEXT,
    UNIQUE (cache_key, attempt_no)
);
"""


class LedgerRefusal(Exception):
    """A reservation or transition the ledger must not allow; nothing was written."""

    def __init__(self, code: str, detail: str = "") -> None:
        super().__init__(f"{code}: {detail}" if detail else code)
        self.code = code


def open_ledger(path: Path) -> sqlite3.Connection:
    """Open (and create) the restricted ledger at an explicit path, in autocommit mode."""
    db = sqlite3.connect(path, isolation_level=None)
    db.execute("PRAGMA foreign_keys = ON")
    db.executescript(SCHEMA)
    return db


@contextmanager
def _immediate(db: sqlite3.Connection) -> Iterator[None]:
    db.execute("BEGIN IMMEDIATE")
    try:
        yield
    except BaseException:
        db.execute("ROLLBACK")
        raise
    db.execute("COMMIT")


def bind_protocol(db: sqlite3.Connection, fingerprint: str, keys: Set[str]) -> None:
    """Bind the ledger to one protocol fingerprint and freeze its cache-key scope."""
    if not fingerprint or not keys or any(not k for k in keys):
        raise ValueError("fingerprint and a non-empty scope are required")
    db.executescript(SCHEMA)
    with _immediate(db):
        db.execute("INSERT OR IGNORE INTO g6_protocol (singleton, fingerprint) VALUES (1, ?)",
                   (fingerprint,))
        bound = db.execute("SELECT fingerprint FROM g6_protocol WHERE singleton = 1").fetchone()
        if bound[0] != fingerprint:
            raise LedgerRefusal("protocol_mismatch", "ledger is bound to another protocol")
        current = {r[0] for r in db.execute("SELECT cache_key FROM g6_scope")}
        used = {r[0] for r in db.execute("SELECT DISTINCT cache_key FROM g6_attempts")}
        if (current and current != set(keys)) or not used <= set(keys):
            raise LedgerRefusal("scope_mismatch", "cache keys differ from the frozen scope")
        db.executemany("INSERT OR IGNORE INTO g6_scope (cache_key) VALUES (?)",
                       ((k,) for k in sorted(keys)))


def _accounted(db: sqlite3.Connection) -> int:
    row = db.execute(
        "SELECT coalesce(sum(coalesce(cost_nano_usd, reserved_nano_usd)), 0) FROM g6_attempts"
    ).fetchone()
    return int(row[0])


def reserve_attempt(
    db: sqlite3.Connection,
    *,
    cache_key: str,
    payload_fp: str,
    provider: str,
    model: str,
    prompt_version: str,
    repeat_index: int,
    billing: Billing,
    reserve_nano_usd: int,
    budget_nano_usd: int,
    max_attempts: int = DEFAULT_MAX_ATTEMPTS,
) -> int:
    """Reserve one attempt and return its id, or raise LedgerRefusal (nothing written).

    Refusal codes: ``outside_scope``, ``already_succeeded`` (idempotency), ``quarantined``,
    ``in_flight`` (an unresolved reservation exists), ``max_attempts``, ``budget_exceeded``.
    """
    if reserve_nano_usd < 0 or budget_nano_usd < 0 or max_attempts < 1:
        raise ValueError("invalid reserve, budget or attempt limit")
    if billing == "subscription" and reserve_nano_usd != 0:
        raise ValueError("a subscription-billed provider reserves 0 nano-USD")
    with _immediate(db):
        if not db.execute("SELECT 1 FROM g6_scope WHERE cache_key = ?", (cache_key,)).fetchone():
            raise LedgerRefusal("outside_scope", cache_key)
        statuses = [
            r[0]
            for r in db.execute(
                "SELECT status FROM g6_attempts WHERE cache_key = ? ORDER BY attempt_no",
                (cache_key,),
            )
        ]
        if "success" in statuses:
            raise LedgerRefusal("already_succeeded", cache_key)
        if "quarantined" in statuses:
            raise LedgerRefusal("quarantined", cache_key)
        if "reserved" in statuses:
            raise LedgerRefusal("in_flight", cache_key)
        if len(statuses) >= max_attempts:
            raise LedgerRefusal("max_attempts", cache_key)
        if _accounted(db) + reserve_nano_usd > budget_nano_usd:
            raise LedgerRefusal("budget_exceeded", cache_key)
        cursor = db.execute(
            """INSERT INTO g6_attempts (cache_key, payload_fp, provider, model, prompt_version,
                   repeat_index, attempt_no, billing, status, reserved_nano_usd)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'reserved', ?)""",
            (cache_key, payload_fp, provider, model, prompt_version, repeat_index,
             len(statuses) + 1, billing, reserve_nano_usd),
        )
        attempt_id = cursor.lastrowid
    if attempt_id is None:
        raise RuntimeError("sqlite did not return an attempt id")
    return attempt_id


def _reserved_billing(db: sqlite3.Connection, attempt_id: int) -> str:
    row = db.execute(
        "SELECT status, billing FROM g6_attempts WHERE attempt_id = ?", (attempt_id,)
    ).fetchone()
    if row is None:
        raise LedgerRefusal("unknown_attempt", str(attempt_id))
    if row[0] != "reserved":
        raise LedgerRefusal("attempt_not_reserved", f"{attempt_id} is {row[0]}")
    return str(row[1])


def _check_cost(billing: str, cost_nano_usd: int | None) -> None:
    if cost_nano_usd is not None and cost_nano_usd < 0:
        raise ValueError("negative cost")
    if billing == "subscription" and cost_nano_usd not in (0, None):
        raise ValueError("a subscription-billed provider records 0 nano-USD")


def record_success(
    db: sqlite3.Connection,
    attempt_id: int,
    *,
    raw_response: bytes,
    input_tokens: int | None,
    output_tokens: int | None,
    cost_nano_usd: int,
    latency_ms: int | None = None,
) -> None:
    """Close a reservation with a schema- and contract-valid response (restricted raw kept)."""
    with _immediate(db):
        billing = _reserved_billing(db, attempt_id)
        _check_cost(billing, cost_nano_usd)
        db.execute(
            """UPDATE g6_attempts SET status = 'success', input_tokens = ?, output_tokens = ?,
                   cost_nano_usd = ?, latency_ms = ?, response_sha256 = ?, raw_response = ?,
                   finished_at = CURRENT_TIMESTAMP
               WHERE attempt_id = ?""",
            (input_tokens, output_tokens, 0 if billing == "subscription" else cost_nano_usd,
             latency_ms, hashlib.sha256(raw_response).hexdigest(), raw_response, attempt_id),
        )


def record_failure(
    db: sqlite3.Connection,
    attempt_id: int,
    *,
    kind: FailureKind,
    error_code: str,
    input_tokens: int | None = None,
    output_tokens: int | None = None,
    cost_nano_usd: int | None = None,
    latency_ms: int | None = None,
    response_sha256: str | None = None,
    raw_response: bytes | None = None,
) -> None:
    """Close a reservation as an invalid output or a technical failure.

    ``cost_nano_usd=None`` means billing is uncertain: the reserve stays accounted. A
    technical failure keeps at most a response digest, never a raw body.
    """
    if kind not in ("invalid_output", "technical_failure") or not error_code:
        raise ValueError("invalid failure kind or missing error code")
    if kind == "technical_failure" and raw_response is not None:
        raise ValueError("technical failures never store a raw response")
    if raw_response is not None:
        digest = hashlib.sha256(raw_response).hexdigest()
        if response_sha256 not in (None, digest):
            raise ValueError("response digest does not match the raw response")
        response_sha256 = digest
    with _immediate(db):
        billing = _reserved_billing(db, attempt_id)
        _check_cost(billing, cost_nano_usd)
        db.execute(
            """UPDATE g6_attempts SET status = ?, failure_kind = ?, error_code = ?,
                   input_tokens = ?, output_tokens = ?, cost_nano_usd = ?, latency_ms = ?,
                   response_sha256 = ?, raw_response = ?, finished_at = CURRENT_TIMESTAMP
               WHERE attempt_id = ?""",
            (kind, kind, error_code, input_tokens, output_tokens,
             0 if billing == "subscription" else cost_nano_usd, latency_ms,
             response_sha256, raw_response, attempt_id),
        )


def mark_interrupted(db: sqlite3.Connection, attempt_id: int) -> None:
    """Resolve a reservation left open by an interruption: technical failure, billing uncertain.

    The reserve remains accounted (conservative) and the attempt counts against the limit.
    """
    record_failure(db, attempt_id, kind="technical_failure",
                   error_code="interrupted_uncertain_billing")


def quarantine(
    db: sqlite3.Connection, cache_key: str, *, max_attempts: int = DEFAULT_MAX_ATTEMPTS
) -> None:
    """Quarantine a key whose attempts are exhausted; every failure stays preserved."""
    with _immediate(db):
        rows = db.execute(
            "SELECT attempt_id, status FROM g6_attempts WHERE cache_key = ? ORDER BY attempt_no",
            (cache_key,),
        ).fetchall()
        statuses = {r[1] for r in rows}
        if statuses & {"success", "reserved", "quarantined"}:
            raise LedgerRefusal("not_quarantinable", cache_key)
        if len(rows) < max_attempts:
            raise LedgerRefusal("attempts_not_exhausted", cache_key)
        db.execute(
            "UPDATE g6_attempts SET status = 'quarantined' WHERE attempt_id = ?", (rows[-1][0],)
        )


def successful_response(db: sqlite3.Connection, cache_key: str) -> bytes | None:
    """The only read path for outcomes: the raw response of a successful attempt."""
    row = db.execute(
        "SELECT raw_response FROM g6_attempts WHERE cache_key = ? AND status = 'success'",
        (cache_key,),
    ).fetchone()
    return None if row is None else bytes(row[0])


def totals(db: sqlite3.Connection) -> dict[str, int]:
    """Request, outcome, token and cost totals (quarantined rows keep their failure kind)."""
    row = db.execute(
        """SELECT count(*),
               count(*) FILTER (WHERE status = 'success'),
               count(*) FILTER (WHERE failure_kind = 'invalid_output'),
               count(*) FILTER (WHERE failure_kind = 'technical_failure'),
               count(*) FILTER (WHERE status = 'reserved'),
               count(*) FILTER (WHERE status = 'quarantined'),
               count(*) FILTER (WHERE attempt_no > 1),
               count(*) FILTER (WHERE status <> 'reserved' AND cost_nano_usd IS NULL),
               coalesce(sum(input_tokens), 0),
               coalesce(sum(output_tokens), 0),
               coalesce(sum(cost_nano_usd), 0),
               coalesce(sum(coalesce(cost_nano_usd, reserved_nano_usd)), 0)
           FROM g6_attempts"""
    ).fetchone()
    names = (
        "requests", "successes", "invalid_outputs", "technical_failures", "in_flight",
        "quarantined", "retries", "uncertain_billing", "input_tokens", "output_tokens",
        "metered_nano_usd", "accounted_nano_usd",
    )
    result = {name: int(value) for name, value in zip(names, row, strict=True)}
    result["scope_keys"] = int(db.execute("SELECT count(*) FROM g6_scope").fetchone()[0])
    return result


@dataclass(frozen=True)
class PendingKey:
    cache_key: str
    attempts_used: int
    attempts_remaining: int
    in_flight_attempt_ids: tuple[int, ...]


@dataclass(frozen=True)
class ResumePlan:
    pending: tuple[PendingKey, ...]  # still to run (possibly after resolving in-flight rows)
    completed: tuple[str, ...]
    quarantined: tuple[str, ...]
    awaiting_quarantine: tuple[str, ...]  # attempts exhausted without success


def resume_plan(
    db: sqlite3.Connection, *, max_attempts: int = DEFAULT_MAX_ATTEMPTS
) -> ResumePlan:
    """Keys still to run, never repeating completed ones; open reservations count as used."""
    by_key: dict[str, list[tuple[int, str]]] = {
        r[0]: [] for r in db.execute("SELECT cache_key FROM g6_scope ORDER BY cache_key")
    }
    for key, attempt_id, status in db.execute(
        "SELECT cache_key, attempt_id, status FROM g6_attempts ORDER BY attempt_no"
    ):
        by_key[key].append((attempt_id, status))
    pending: list[PendingKey] = []
    completed: list[str] = []
    quarantined: list[str] = []
    exhausted: list[str] = []
    for key, rows in by_key.items():
        statuses = {status for _, status in rows}
        if "success" in statuses:
            completed.append(key)
        elif "quarantined" in statuses:
            quarantined.append(key)
        elif len(rows) >= max_attempts and "reserved" not in statuses:
            exhausted.append(key)
        else:
            pending.append(
                PendingKey(
                    key,
                    len(rows),
                    max(0, max_attempts - len(rows)),
                    tuple(a for a, s in rows if s == "reserved"),
                )
            )
    return ResumePlan(tuple(pending), tuple(completed), tuple(quarantined), tuple(exhausted))


@dataclass(frozen=True)
class HaltCondition:
    """Stop thresholds evaluated over finished attempts once ``min_sample`` is reached."""

    max_schema_violation_rate: float
    max_technical_failure_rate: float
    min_sample: int

    def __post_init__(self) -> None:
        rates = (self.max_schema_violation_rate, self.max_technical_failure_rate)
        if any(not 0 <= r <= 1 for r in rates) or self.min_sample < 1:
            raise ValueError("invalid halt thresholds")


def halt_reason(counts: Mapping[str, int], condition: HaltCondition) -> str | None:
    """Return a halt reason from ``totals()`` counts, or None while within thresholds."""
    finished = counts["successes"] + counts["invalid_outputs"] + counts["technical_failures"]
    if finished < condition.min_sample:
        return None
    invalid = counts["invalid_outputs"] / finished
    technical = counts["technical_failures"] / finished
    if invalid > condition.max_schema_violation_rate:
        return f"schema_violation_rate {invalid:.4f} > {condition.max_schema_violation_rate}"
    if technical > condition.max_technical_failure_rate:
        return f"technical_failure_rate {technical:.4f} > {condition.max_technical_failure_rate}"
    return None
