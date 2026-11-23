"""Durable, resume-safe classification queue for C0.6 (separate SQLite file; never the identity DB).

Every canonical item has one persistent state per pass. Shards are claimed atomically, results are
validated and stored immediately, and a checkpoint JSON is rewritten after each batch so progress
survives context compaction, interruptions and quota stops. Two workers can never write
conflicting results for the same (pass, item) key: the primary key refuses the second write.
"""

import json
import sqlite3
import uuid
from collections import Counter
from collections.abc import Callable, Iterable, Mapping
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from buildarticle.data.c06 import protocol as p
from buildarticle.data.identity.canonicalization import canonical_json, sha256

STATES = (
    "pending",
    "claimed",
    "completed",
    "ambiguous",
    "failed_retryable",
    "failed_permanent",
)
MAX_ATTEMPTS = 2

SCHEMA = """
CREATE TABLE IF NOT EXISTS queue (
    pass_id TEXT NOT NULL,
    item_hash TEXT NOT NULL,
    item_id TEXT NOT NULL,
    dataset TEXT NOT NULL,
    track TEXT NOT NULL,
    shard TEXT NOT NULL,
    state TEXT NOT NULL CHECK (state IN
        ('pending','claimed','completed','ambiguous','failed_retryable','failed_permanent')),
    attempts INTEGER NOT NULL DEFAULT 0,
    claim_token TEXT,
    claimed_at TEXT,
    last_error TEXT,
    updated_at TEXT NOT NULL,
    PRIMARY KEY (pass_id, item_hash)
);
CREATE TABLE IF NOT EXISTS results (
    pass_id TEXT NOT NULL,
    item_hash TEXT NOT NULL,
    provenance TEXT NOT NULL CHECK (provenance IN
        ('haiku_primary','haiku_independent_review','sonnet_adjudication')),
    protocol_version TEXT NOT NULL,
    taxonomy_version TEXT NOT NULL,
    schema_version TEXT NOT NULL,
    classification_status TEXT NOT NULL,
    subject_ids TEXT NOT NULL,
    record_json TEXT NOT NULL,
    raw_sha256 TEXT NOT NULL,
    worker_model TEXT NOT NULL,
    ingested_at TEXT NOT NULL,
    PRIMARY KEY (pass_id, item_hash)
);
CREATE TABLE IF NOT EXISTS raw_outputs (
    pass_id TEXT NOT NULL,
    shard TEXT NOT NULL,
    attempt INTEGER NOT NULL,
    raw_sha256 TEXT NOT NULL,
    raw_text TEXT NOT NULL,
    ingested_at TEXT NOT NULL,
    PRIMARY KEY (pass_id, shard, attempt)
);
CREATE TABLE IF NOT EXISTS batches (
    pass_id TEXT NOT NULL,
    shard TEXT NOT NULL,
    attempt INTEGER NOT NULL,
    n_items INTEGER NOT NULL,
    n_valid INTEGER NOT NULL,
    n_invalid INTEGER NOT NULL,
    n_missing INTEGER NOT NULL,
    worker_model TEXT NOT NULL,
    usage_json TEXT NOT NULL,
    completed_at TEXT NOT NULL,
    PRIMARY KEY (pass_id, shard, attempt)
);
"""


def now() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def connect(path: Path) -> sqlite3.Connection:
    path.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(path, timeout=30)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA journal_mode=WAL")
    db.executescript(SCHEMA)
    return db


def enqueue(db: sqlite3.Connection, pass_id: str, items: Iterable[Mapping[str, str]]) -> int:
    """Idempotent: an existing (pass, item) row is never reset."""
    added = 0
    with db:
        for it in items:
            cur = db.execute(
                "INSERT OR IGNORE INTO queue(pass_id,item_hash,item_id,dataset,track,shard,state,"
                "updated_at) VALUES (?,?,?,?,?,?, 'pending', ?)",
                (
                    pass_id,
                    it["item_hash"],
                    it["item_id"],
                    it["dataset"],
                    it["track"],
                    it["shard"],
                    now(),
                ),
            )
            added += cur.rowcount
    return added


def claim_shard(db: sqlite3.Connection, pass_id: str, shard: str) -> tuple[str, list[str]]:
    """Atomically claim every pending/failed_retryable item of a shard; returns (token, hashes)."""
    token = uuid.uuid4().hex
    with db:
        db.execute("BEGIN IMMEDIATE")
        db.execute(
            "UPDATE queue SET state='claimed', claim_token=?, claimed_at=?, updated_at=?, "
            "attempts=attempts+1 WHERE pass_id=? AND shard=? "
            "AND state IN ('pending','failed_retryable')",
            (token, now(), now(), pass_id, shard),
        )
        rows = db.execute(
            "SELECT item_hash FROM queue WHERE pass_id=? AND claim_token=?", (pass_id, token)
        ).fetchall()
    return token, [r[0] for r in rows]


def release_claims(db: sqlite3.Connection, pass_id: str, token: str | None = None) -> int:
    """Return unfinished claims to retryable (e.g. after an interruption or quota stop)."""
    with db:
        sql = (
            "UPDATE queue SET state='failed_retryable', last_error='claim released', "
            "claim_token=NULL, updated_at=? WHERE pass_id=? AND state='claimed'"
        )
        args: list[Any] = [now(), pass_id]
        if token:
            sql += " AND claim_token=?"
            args.append(token)
        return db.execute(sql, args).rowcount


def ingest_shard_output(
    db: sqlite3.Connection,
    *,
    pass_id: str,
    shard: str,
    token: str,
    raw_text: str,
    items: Mapping[str, dict[str, Any]],  # item_hash -> worker_item
    subject_ids: frozenset[str],
    provenance: str,
    worker_model: str,
    usage: Mapping[str, Any],
    taxonomy_version: str,
    protocol_version: str = p.PROTOCOL_VERSION,
    validator: Callable[[Any, dict[str, Any]], p.Validated] | None = None,
) -> dict[str, Any]:
    """Validate a worker's JSONL output and persist each valid record immediately.

    ``validator`` (C0.6.3) replaces the built-in C0.6 schema check for another protocol schema.
    """
    if provenance not in p.WRITABLE_PROVENANCES:
        raise ValueError(f"provenance {provenance!r} may not be written by this pipeline")
    by_id = {it["item_id"]: (h, it) for h, it in items.items()}
    attempt = db.execute(
        "SELECT COALESCE(MAX(attempts),1) FROM queue WHERE pass_id=? AND claim_token=?",
        (pass_id, token),
    ).fetchone()[0]
    raw_hash = sha256(raw_text)
    with db:
        db.execute(
            "INSERT OR REPLACE INTO raw_outputs VALUES (?,?,?,?,?,?)",
            (pass_id, shard, attempt, raw_hash, raw_text, now()),
        )
    parsed: dict[Any, Any] = {}
    parse_errors: list[str] = []
    for lineno, line in enumerate(raw_text.splitlines(), 1):
        line = line.strip()
        if not line:
            continue
        try:
            obj = json.loads(line)
        except json.JSONDecodeError as exc:
            parse_errors.append(f"line {lineno}: invalid JSON ({exc.msg})")
            continue
        iid = obj.get("item_id") if isinstance(obj, dict) else None
        if iid in parsed:
            parse_errors.append(f"line {lineno}: duplicate item_id {iid!r}")
        else:
            parsed[iid] = obj
    valid = invalid = missing = 0
    per_item: dict[str, list[str]] = {}
    for iid, (item_hash, item) in sorted(by_id.items()):
        row = db.execute(
            "SELECT state, claim_token FROM queue WHERE pass_id=? AND item_hash=?",
            (pass_id, item_hash),
        ).fetchone()
        if row is None or row["claim_token"] != token or row["state"] != "claimed":
            continue  # not ours (already done or claimed elsewhere): never overwrite
        if iid not in parsed:
            missing += 1
            _fail(db, pass_id, item_hash, "missing from output")
            per_item[iid] = ["missing from output"]
            continue
        verdict = (
            validator(parsed[iid], item)
            if validator is not None
            else p.validate_record(parsed[iid], item, subject_ids, protocol_version)
        )
        if not verdict.ok or verdict.record is None:
            invalid += 1
            _fail(db, pass_id, item_hash, "; ".join(verdict.errors)[:900])
            per_item[iid] = list(verdict.errors)
            continue
        rec = verdict.record
        subjects = sorted(t["subject_id"] for t in rec["all_tags"])
        with db:
            db.execute(
                "INSERT INTO results VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                (
                    pass_id,
                    item_hash,
                    provenance,
                    protocol_version,
                    taxonomy_version,
                    p.SCHEMA_VERSION,
                    rec["classification_status"],
                    canonical_json(subjects),
                    canonical_json(rec),
                    raw_hash,
                    worker_model,
                    now(),
                ),
            )
            state = (
                "ambiguous"
                if rec["classification_status"] == "ambiguous_requires_review"
                else "completed"
            )
            db.execute(
                "UPDATE queue SET state=?, claim_token=NULL, last_error=NULL, updated_at=? "
                "WHERE pass_id=? AND item_hash=?",
                (state, now(), pass_id, item_hash),
            )
        valid += 1
    with db:
        db.execute(
            "INSERT OR REPLACE INTO batches VALUES (?,?,?,?,?,?,?,?,?,?)",
            (
                pass_id,
                shard,
                attempt,
                len(by_id),
                valid,
                invalid,
                missing,
                worker_model,
                canonical_json(dict(usage)),
                now(),
            ),
        )
    return {
        "shard": shard,
        "attempt": attempt,
        "n_items": len(by_id),
        "valid": valid,
        "invalid": invalid,
        "missing": missing,
        "parse_errors": parse_errors,
        "item_errors": per_item,
    }


def _fail(db: sqlite3.Connection, pass_id: str, item_hash: str, error: str) -> None:
    with db:
        attempts = db.execute(
            "SELECT attempts FROM queue WHERE pass_id=? AND item_hash=?", (pass_id, item_hash)
        ).fetchone()[0]
        state = "failed_permanent" if attempts >= MAX_ATTEMPTS else "failed_retryable"
        db.execute(
            "UPDATE queue SET state=?, claim_token=NULL, last_error=?, updated_at=? "
            "WHERE pass_id=? AND item_hash=?",
            (state, error, now(), pass_id, item_hash),
        )


def counts(db: sqlite3.Connection, pass_id: str) -> dict[str, int]:
    c: Counter[str] = Counter(
        r[0] for r in db.execute("SELECT state FROM queue WHERE pass_id=?", (pass_id,))
    )
    return {s: c.get(s, 0) for s in STATES}


def write_checkpoint(
    db: sqlite3.Connection,
    pass_id: str,
    path: Path,
    *,
    model_configuration: Mapping[str, Any],
    taxonomy_version: str,
) -> dict[str, Any]:
    c = counts(db, pass_id)
    last = db.execute(
        "SELECT shard FROM batches WHERE pass_id=? ORDER BY completed_at DESC, shard DESC LIMIT 1",
        (pass_id,),
    ).fetchone()
    usage_totals: dict[str, float] = {}
    for (usage,) in db.execute("SELECT usage_json FROM batches WHERE pass_id=?", (pass_id,)):
        for k, v in json.loads(usage).items():
            if isinstance(v, (int, float)):
                usage_totals[k] = usage_totals.get(k, 0) + v
    checkpoint = {
        "pass_id": pass_id,
        "written_at": now(),
        "last_completed_batch": last[0] if last else None,
        "pending_item_count": c["pending"] + c["claimed"] + c["failed_retryable"],
        "completed_item_count": c["completed"],
        "ambiguous_item_count": c["ambiguous"],
        "failed_item_count": c["failed_retryable"] + c["failed_permanent"],
        "state_counts": c,
        "taxonomy_version": taxonomy_version,
        "annotation_protocol_version": [
            r[0]
            for r in db.execute(
                "SELECT DISTINCT protocol_version FROM results WHERE pass_id=?", (pass_id,)
            )
        ]
        or [p.PROTOCOL_VERSION],
        "model_configuration": dict(model_configuration),
        "usage_totals": dict(usage_totals),
    }
    path.write_text(json.dumps(checkpoint, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return checkpoint


def open_readonly(path: Path) -> sqlite3.Connection:
    db = sqlite3.connect(f"file:{path.as_posix()}?mode=ro", uri=True)
    db.row_factory = sqlite3.Row
    return db


__all__ = [
    "MAX_ATTEMPTS",
    "STATES",
    "claim_shard",
    "connect",
    "counts",
    "enqueue",
    "ingest_shard_output",
    "open_readonly",
    "release_claims",
    "write_checkpoint",
]
