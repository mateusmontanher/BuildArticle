"""Deterministic writers: identical inputs give byte-identical CSV and JSON files."""

from __future__ import annotations

import csv
import dataclasses
import hashlib
import io
import json
import math
from collections.abc import Iterable, Mapping, Sequence
from pathlib import Path
from typing import Any


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def fmt(value: object) -> str:
    """CSV cell text: empty for None, lower-case booleans, shortest round-trip floats."""
    if value is None:
        return ""
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, float):
        if not math.isfinite(value):
            raise ValueError("non-finite float in an output table")
        return repr(value)
    return str(value)


def csv_text(fieldnames: Sequence[str], rows: Iterable[Mapping[str, Any]]) -> str:
    buf = io.StringIO()
    writer = csv.writer(buf, lineterminator="\n")
    writer.writerow(list(fieldnames))
    for row in rows:
        extra = set(row) - set(fieldnames)
        if extra:
            raise ValueError(f"row has columns outside the header: {sorted(extra)}")
        writer.writerow([fmt(row.get(name)) for name in fieldnames])
    return buf.getvalue()


def to_jsonable(value: Any) -> Any:
    if dataclasses.is_dataclass(value) and not isinstance(value, type):
        return {f.name: to_jsonable(getattr(value, f.name)) for f in dataclasses.fields(value)}
    if isinstance(value, Mapping):
        return {str(k): to_jsonable(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [to_jsonable(v) for v in value]
    if isinstance(value, (set, frozenset)):
        return sorted(to_jsonable(v) for v in value)
    if isinstance(value, float) and not math.isfinite(value):
        raise ValueError("non-finite float in a JSON output")
    return value


def json_text(value: Any) -> str:
    return (
        json.dumps(
            to_jsonable(value), indent=2, sort_keys=True, ensure_ascii=False, allow_nan=False
        )
        + "\n"
    )


class OutputWriter:
    """Writes files under one root only and records each file's SHA-256."""

    def __init__(self, root: Path) -> None:
        self.root = Path(root)
        self.written: dict[str, str] = {}

    def _target(self, relative: str) -> Path:
        target = (self.root / relative).resolve()
        if not target.is_relative_to(self.root.resolve()):
            raise ValueError(f"refusing to write outside the output directory: {relative}")
        target.parent.mkdir(parents=True, exist_ok=True)
        return target

    def bytes(self, relative: str, data: bytes) -> None:
        self._target(relative).write_bytes(data)
        self.written[relative] = sha256_bytes(data)

    def text(self, relative: str, text: str) -> None:
        self.bytes(relative, text.encode("utf-8"))

    def csv(
        self, relative: str, fieldnames: Sequence[str], rows: Iterable[Mapping[str, Any]]
    ) -> None:
        self.text(relative, csv_text(fieldnames, rows))

    def json(self, relative: str, value: Any) -> None:
        self.text(relative, json_text(value))
