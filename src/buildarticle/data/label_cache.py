"""Local SQLite cache. No provider integration or automatic retry."""

import sqlite3
from collections.abc import Iterator, Set
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from buildarticle.data.identity.canonicalization import canonical_json, sha256

PAID_CALLS_ENABLED = False

SCHEMA = """
CREATE TABLE IF NOT EXISTS canonical_items (
    item_hash TEXT PRIMARY KEY,
    payload TEXT NOT NULL,
    identity_schema_version TEXT NOT NULL,
    normalizer_version TEXT NOT NULL,
    status TEXT NOT NULL,
    reason TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS source_item_map (
    dataset TEXT NOT NULL,
    track TEXT NOT NULL,
    partition TEXT NOT NULL,
    source_file TEXT NOT NULL,
    source_digest TEXT NOT NULL,
    line_number INTEGER NOT NULL,
    source_id TEXT NOT NULL,
    legacy_item TEXT,
    item_hash TEXT REFERENCES canonical_items,
    evidence_hash TEXT NOT NULL,
    mapping_status TEXT NOT NULL,
    evidence_used TEXT NOT NULL,
    event_id TEXT,
    outcome INTEGER,
    mapping_version TEXT NOT NULL DEFAULT 'source-map-v1',
    PRIMARY KEY (dataset, track, partition, source_file, source_digest, line_number)
) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS corpus (
    fingerprint TEXT PRIMARY KEY
);
CREATE TABLE IF NOT EXISTS label_cache (
    classification_key TEXT PRIMARY KEY,
    item_hash TEXT NOT NULL REFERENCES canonical_items,
    taxonomy_version TEXT NOT NULL,
    annotation_protocol_version TEXT NOT NULL,
    status TEXT NOT NULL CHECK (status IN (
        'pending','running','classified','abstained','needs_review','failed','superseded'
    )),
    all_tags TEXT,
    classification_id TEXT UNIQUE,
    label_source TEXT CHECK (label_source IN ('jev','local_model','human_review','rules_legacy')),
    provider_model_id TEXT,
    prompt_schema_version TEXT,
    confidence REAL,
    review_status TEXT,
    request_id TEXT,
    token_count INTEGER CHECK (token_count >= 0),
    estimated_cost REAL CHECK (estimated_cost >= 0),
    actual_cost REAL CHECK (actual_cost >= 0),
    provenance TEXT,
    error_code TEXT,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE (item_hash, taxonomy_version, annotation_protocol_version)
);
CREATE TABLE IF NOT EXISTS label_audit_events (
    sequence INTEGER PRIMARY KEY,
    classification_key TEXT NOT NULL REFERENCES label_cache,
    previous_status TEXT,
    status TEXT NOT NULL,
    details TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE TRIGGER IF NOT EXISTS audit_no_update BEFORE UPDATE ON label_audit_events
BEGIN SELECT RAISE(ABORT, 'append-only audit'); END;
CREATE TRIGGER IF NOT EXISTS audit_no_delete BEFORE DELETE ON label_audit_events
BEGIN SELECT RAISE(ABORT, 'append-only audit'); END;
"""


@contextmanager
def connect(path: Path) -> Iterator[sqlite3.Connection]:
    db = sqlite3.connect(path, timeout=60)
    try:
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys = ON")
        db.executescript(SCHEMA)
        yield db
    finally:
        db.close()


@dataclass(frozen=True)
class Versions:
    taxonomy: str
    protocol: str

    def __post_init__(self) -> None:
        if any(not value or value != value.strip() for value in (self.taxonomy, self.protocol)):
            raise ValueError("taxonomy and protocol require explicit versions")

    def key(self, item_hash: str) -> str:
        return sha256(
            canonical_json(
                {
                    "item_hash": item_hash,
                    "taxonomy_version": self.taxonomy,
                    "annotation_protocol_version": self.protocol,
                }
            )
        )


def audit(
    db: sqlite3.Connection, key: str, previous: str | None, status: str, details: object
) -> None:
    db.execute(
        """INSERT INTO label_audit_events(classification_key,previous_status,status,details)
           VALUES (?,?,?,?)""",
        (key, previous, status, canonical_json(details)),
    )


def lookup(
    db: sqlite3.Connection, payload: str, item_hash: str, versions: Versions
) -> sqlite3.Row | None:
    item = db.execute(
        "SELECT payload FROM canonical_items WHERE item_hash=?", (item_hash,)
    ).fetchone()
    if sha256(payload) != item_hash or (item is not None and item["payload"] != payload):
        raise ValueError("canonical payload does not match item hash")
    row: sqlite3.Row | None = db.execute(
        "SELECT * FROM label_cache WHERE classification_key=?", (versions.key(item_hash),)
    ).fetchone()
    return row


def enqueue(db: sqlite3.Connection, payload: str, item_hash: str, versions: Versions) -> str:
    key = versions.key(item_hash)
    with db:
        lookup(db, payload, item_hash, versions)
        added = db.execute(
            """INSERT INTO label_cache
               (classification_key,item_hash,taxonomy_version,annotation_protocol_version,status)
               SELECT ?, item_hash, ?, ?, 'pending' FROM canonical_items
               WHERE item_hash=? AND status='classifiable'
               ON CONFLICT(classification_key) DO NOTHING""",
            (key, versions.taxonomy, versions.protocol, item_hash),
        ).rowcount
        if added:
            audit(db, key, None, "pending", {})
        elif lookup(db, payload, item_hash, versions) is None:
            raise ValueError("item unavailable or ineligible")
    return key


def claim(db: sqlite3.Connection, key: str, worker: str) -> bool:
    """One atomic pending -> running transition. Running work never retries implicitly."""
    if not worker.strip():
        raise ValueError("worker provenance required")
    with db:
        claimed = db.execute(
            """UPDATE label_cache SET status='running', updated_at=CURRENT_TIMESTAMP
               WHERE classification_key=? AND status='pending'""",
            (key,),
        ).rowcount
        if claimed:
            audit(db, key, "pending", "running", {"worker": worker})
    return bool(claimed)


@dataclass(frozen=True)
class Result:
    status: Literal["classified", "abstained", "failed", "needs_review"]
    source: Literal["jev", "local_model", "human_review", "rules_legacy"]
    provenance: str
    tags: tuple[str, ...] = ()
    approved: bool = False
    provider_model_id: str | None = None
    prompt_schema_version: str | None = None
    request_id: str | None = None
    token_count: int | None = None
    estimated_cost: float | None = None
    actual_cost: float | None = None
    confidence: float | None = None
    error_code: str | None = None


def finish(
    db: sqlite3.Connection, key: str, worker: str, result: Result, valid_tags: Set[str]
) -> None:
    """Persist one imported result. A new protocol/version is required to reclassify."""
    if not result.provenance.strip():
        raise ValueError("result provenance required")
    tags = sorted(set(result.tags))
    if result.approved and (result.status != "classified" or result.source == "rules_legacy"):
        raise ValueError("inadmissible approval")
    if result.status == "classified":
        if not tags or not set(tags) <= valid_tags:
            raise ValueError("classification requires valid tags")
    elif tags:
        raise ValueError("only classified results may carry tags")
    classification_id = sha256(canonical_json({"key": key, "result": result.__dict__}))
    with db:
        changed = db.execute(
            """UPDATE label_cache SET status=?, label_source=?, all_tags=?, review_status=?,
               classification_id=?, provenance=?, provider_model_id=?, prompt_schema_version=?,
               request_id=?, token_count=?, estimated_cost=?, actual_cost=?, confidence=?,
               error_code=?, updated_at=CURRENT_TIMESTAMP
               WHERE classification_key=? AND status='running'
               AND ? = (SELECT json_extract(details,'$.worker') FROM label_audit_events
                        WHERE classification_key=? AND status='running')""",
            (
                result.status,
                result.source,
                canonical_json(tags),
                "approved" if result.approved else "unreviewed",
                classification_id,
                result.provenance,
                result.provider_model_id,
                result.prompt_schema_version,
                result.request_id,
                result.token_count,
                result.estimated_cost,
                result.actual_cost,
                result.confidence,
                result.error_code,
                key,
                worker,
                key,
            ),
        ).rowcount
        if not changed:
            raise ValueError("no matching active claim")
        audit(
            db,
            key,
            "running",
            result.status,
            {"classification_id": classification_id, "error_code": result.error_code},
        )


def supersede(db: sqlite3.Connection, key: str, replacement: str) -> None:
    with db:
        changed = db.execute(
            """UPDATE label_cache SET status='superseded', updated_at=CURRENT_TIMESTAMP
               WHERE classification_key=? AND status='classified' AND EXISTS (
                   SELECT 1 FROM label_cache AS next
                   WHERE next.classification_key=?
                   AND next.classification_key<>label_cache.classification_key
                   AND next.item_hash=label_cache.item_hash AND next.status='classified'
                   AND next.review_status='approved'
               )""",
            (key, replacement),
        ).rowcount
        if not changed:
            raise ValueError("supersession requires a classified replacement for the same item")
        audit(db, key, "classified", "superseded", {"replacement_key": replacement})


def plan_status(row: sqlite3.Row | None) -> str:
    if row is None:
        return "pending"
    if row["status"] == "classified":
        if (
            row["review_status"] == "approved"
            and row["label_source"] != "rules_legacy"
            and (row["all_tags"] and row["all_tags"] != "[]" and row["classification_id"])
        ):
            return "cache_hit"
        return "needs_review"
    return str(row["status"])
