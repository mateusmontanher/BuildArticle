"""Append-only, hash-chained attempts ledger of one trajectory (T2.1).

Every request written, rendering received, rejection, transport failure, divergence, commit, halt
and seal is one JSONL row. Each row carries ``prev_row_sha256`` and its own ``row_sha256``, so any
edit, deletion or reordering breaks the chain. Rows contain no wall-clock time and no absolute
path, so two runs of the same inputs produce byte-identical ledgers.
"""

from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path
from typing import Any, Final

from buildarticle.fse import contracts as fse
from buildarticle.fse.engine.errors import FseIntegrityError
from buildarticle.longitudinal.history import append_line_durable, read_jsonl

GENESIS_SHA256: Final = "0" * 64
_CORE_KEYS: Final = frozenset(
    {
        "seq",
        "event",
        "trajectory_id",
        "lesson_index",
        "attempt",
        "content_sha256",
        "detail",
        "prev_row_sha256",
    }
)


def verify_rows(rows: list[dict[str, Any]]) -> None:
    """Raise ``FseIntegrityError`` unless the sequence and both hash links are intact."""
    previous = GENESIS_SHA256
    for seq, row in enumerate(rows):
        if row.get("seq") != seq or row.get("prev_row_sha256") != previous:
            raise FseIntegrityError(f"ledger chain broken at row {seq}")
        body = {key: value for key, value in row.items() if key != "row_sha256"}
        if fse.sha256_of_json(body) != row.get("row_sha256"):
            raise FseIntegrityError(f"ledger row {seq} content does not match its hash")
        previous = str(row["row_sha256"])


class AttemptLedger:
    """Ledger of one trajectory; the file is the source of truth, rows are cached in memory."""

    def __init__(self, path: Path, trajectory_id: str) -> None:
        self._path = path
        self._trajectory_id = trajectory_id
        self._rows: list[dict[str, Any]] | None = None

    @property
    def path(self) -> Path:
        return self._path

    def rows(self) -> list[dict[str, Any]]:
        if self._rows is None:
            loaded, _torn = read_jsonl(self._path)
            verify_rows(loaded)
            self._rows = loaded
        return self._rows

    def head_sha256(self) -> str:
        rows = self.rows()
        return str(rows[-1]["row_sha256"]) if rows else GENESIS_SHA256

    def find(
        self, event: str, lesson_index: int | None = None, attempt: int | None = None
    ) -> dict[str, Any] | None:
        for row in self.rows():
            if row["event"] != event:
                continue
            if lesson_index is not None and row["lesson_index"] != lesson_index:
                continue
            if attempt is not None and row["attempt"] != attempt:
                continue
            return row
        return None

    def has(self, event: str, lesson_index: int | None = None, attempt: int | None = None) -> bool:
        return self.find(event, lesson_index, attempt) is not None

    def append(
        self,
        event: str,
        *,
        lesson_index: int | None = None,
        attempt: int | None = None,
        content_sha256: str | None = None,
        detail: str = "",
        extra: Mapping[str, Any] | None = None,
    ) -> dict[str, Any]:
        rows = self.rows()
        body: dict[str, Any] = {
            "seq": len(rows),
            "event": event,
            "trajectory_id": self._trajectory_id,
            "lesson_index": lesson_index,
            "attempt": attempt,
            "content_sha256": content_sha256,
            "detail": detail,
            "prev_row_sha256": self.head_sha256(),
        }
        for key, value in (extra or {}).items():
            if key in _CORE_KEYS or key == "row_sha256":
                raise FseIntegrityError(f"extra field {key!r} collides with a ledger field")
            body[key] = value
        body["row_sha256"] = fse.sha256_of_json(body)
        append_line_durable(self._path, fse.canonical_json(body))
        rows.append(body)
        return body
