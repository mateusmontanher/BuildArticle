"""Transactional local-only G6 training projection; never a sanitized artifact."""

import hashlib
import json
import os
import sqlite3
import tempfile
from collections.abc import Iterable, Mapping
from contextlib import closing
from dataclasses import asdict
from pathlib import Path

from buildarticle.data.c064 import outcome_guard
from buildarticle.data.c064.g6.reader import Event
from buildarticle.data.c064.g6.source import _iter_authorized, load_membership

STORE = outcome_guard.ROOT / "data/processed/m1_1_c064_g6/restricted/train_tokens_v1.sqlite3"
# Logical content fingerprint of the materialized Phase I projection (see checkpoint).
STORE_FINGERPRINT = "6ed4f9b25f4ba3a4deb0f828fd908ee8f29d27624962d3d9e640bb9946b52938"
ROW_QUERY = "SELECT event_id, student_ref, provider, replay_order, payload FROM events ORDER BY rowid"


class VerifiedRows:
    """Stream store rows while recomputing the logical content fingerprint.

    Call :meth:`check` after exhausting the iterator and before releasing any result:
    results derived from unverified content must be discarded on mismatch.
    """

    def __init__(self, conn: sqlite3.Connection, expected: str = STORE_FINGERPRINT) -> None:
        meta = dict(conn.execute("SELECT key, value FROM metadata"))
        if meta.get("schema") != "c064-g6-training-token-store-v1":
            raise ValueError("unexpected restricted store schema")
        if meta.get("content_sha256") != expected:
            raise ValueError("store metadata fingerprint mismatch")
        self._expected = expected
        self._rows = conn.execute(ROW_QUERY)
        self._digest = hashlib.sha256()
        self._exhausted = False
        self.count = 0

    def __iter__(self) -> "VerifiedRows":
        return self

    def __next__(self) -> tuple[str, str, str, int, str]:
        row = self._rows.fetchone()
        if row is None:
            self._exhausted = True
            raise StopIteration
        canonical = json.dumps(tuple(row), ensure_ascii=False, separators=(",", ":")) + "\n"
        self._digest.update(canonical.encode("utf-8"))
        self.count += 1
        return row[0], row[1], row[2], row[3], row[4]

    def check(self) -> None:
        if not self._exhausted or self._digest.hexdigest() != self._expected:
            raise ValueError("store content fingerprint mismatch")


def _write_transaction(
    target: Path, events: Iterable[tuple[str, Event]], replay_order: Mapping[str, int]
) -> tuple[int, str]:
    """Build off-path and replace only after source exhaustion and successful commit."""
    target.parent.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(prefix=".g6-staging-", suffix=".sqlite3", dir=target.parent)
    os.close(fd)
    temporary = Path(name)
    count = 0
    digest = hashlib.sha256()
    try:
        with closing(sqlite3.connect(temporary)) as conn:
            conn.execute("CREATE TABLE events (event_id TEXT PRIMARY KEY, student_ref TEXT NOT NULL, "
                         "provider TEXT NOT NULL, replay_order INTEGER NOT NULL, payload TEXT NOT NULL)")
            conn.execute("CREATE TABLE metadata (key TEXT PRIMARY KEY, value TEXT NOT NULL)")
            for provider, event in events:
                payload = json.dumps(asdict(event), ensure_ascii=False, sort_keys=True,
                                     separators=(",", ":"), allow_nan=False)
                row = (event.event_id, event.student_ref, provider, replay_order[event.event_id], payload)
                canonical = json.dumps(row, ensure_ascii=False, separators=(",", ":")) + "\n"
                digest.update(canonical.encode("utf-8"))
                conn.execute("INSERT INTO events VALUES (?, ?, ?, ?, ?)", row)
                count += 1
            fingerprint = digest.hexdigest()
            conn.executemany("INSERT INTO metadata VALUES (?, ?)", [
                ("schema", "c064-g6-training-token-store-v1"),
                ("content_sha256", fingerprint), ("event_count", str(count)),
            ])
            conn.commit()
        os.replace(temporary, target)
        return count, fingerprint
    finally:
        temporary.unlink(missing_ok=True)


def materialize() -> tuple[int, str]:
    """Create a restricted store after verified authorization and full reconciliation.

    The data tree is Git-ignored. Access control is application-level, not OS-level;
    the store contains student IDs, references and outcomes and must remain local.
    """
    membership = load_membership()
    return _write_transaction(STORE, _iter_authorized(), membership.replay_order)
