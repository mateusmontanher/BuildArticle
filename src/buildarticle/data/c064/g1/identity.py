"""Prompt-only identity (``prompt-identity-v1``) and deterministic table I/O.

The prompt key identifies *text + language* and nothing else. It is a different entity from
``event_id``, ``canonical_item_hash``, ``content_key`` and ``student_id`` and is never a
classification-cache key by itself.
"""

from __future__ import annotations

import csv
import gzip
import hashlib
import io
import json
import re
import unicodedata
from collections.abc import Iterable, Sequence
from pathlib import Path
from typing import Any

from buildarticle.data.c064.g1 import contract as k

_HSPACE = re.compile(r"[ \t]+")


def canonical_json(value: object) -> str:
    return json.dumps(
        value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False
    )


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def normalize_prompt(text: str) -> str:
    """``prompt-normalizer-v1``: conservative layout normalization only (see contract rules)."""
    nfc = unicodedata.normalize("NFC", text.replace("\r\n", "\n").replace("\r", "\n"))
    return "\n".join(_HSPACE.sub(" ", line).strip(" \t") for line in nfc.split("\n")).strip()


def prompt_payload(language: str, normalized_prompt: str) -> dict[str, str]:
    return {
        "schema_version": k.PROMPT_IDENTITY_SCHEMA,
        "language": language,
        "normalized_prompt": normalized_prompt,
    }


def prompt_key(language: str, text: str) -> str:
    """SHA-256 of the versioned payload of the normalized prompt text."""
    return sha256_text(canonical_json(prompt_payload(language, normalize_prompt(text))))


# --------------------------------------------------------------------------- table writers


def _csv_bytes(columns: Sequence[str], rows: Iterable[Sequence[Any]]) -> bytes:
    buf = io.StringIO(newline="")
    writer = csv.writer(buf, lineterminator="\n")
    writer.writerow(columns)
    for row in rows:
        writer.writerow(row)
    return buf.getvalue().encode("utf-8")


def _write_gz(path: Path, payload: bytes) -> str:
    """Write ``payload`` gzip-compressed with a fixed header; return the file SHA-256."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    with (
        tmp.open("wb") as raw,
        gzip.GzipFile(filename="", mode="wb", fileobj=raw, mtime=0, compresslevel=6) as gz,
    ):
        gz.write(payload)
    tmp.replace(path)
    return hashlib.sha256(path.read_bytes()).hexdigest()


def write_csv_gz(
    path: Path, columns: Sequence[str], rows: Iterable[Sequence[Any]]
) -> dict[str, Any]:
    """Deterministic CSV (LF, UTF-8) in a fixed-header gzip. Returns row count and digests."""
    payload = _csv_bytes(columns, rows)
    n_rows = payload.count(b"\n") - 1  # only a sanity figure; callers pass explicit counts
    return {
        "rows_hint": n_rows,
        "semantic_sha256": hashlib.sha256(payload).hexdigest(),
        "file_sha256": _write_gz(path, payload),
        "uncompressed_bytes": len(payload),
    }


def write_jsonl_gz(path: Path, records: Iterable[dict[str, Any]]) -> dict[str, Any]:
    payload = b"".join((canonical_json(r) + "\n").encode("utf-8") for r in records)
    return {
        "rows_hint": payload.count(b"\n"),
        "semantic_sha256": hashlib.sha256(payload).hexdigest(),
        "file_sha256": _write_gz(path, payload),
        "uncompressed_bytes": len(payload),
    }


def read_csv_gz(path: Path) -> list[dict[str, str]]:
    with gzip.open(path, "rt", encoding="utf-8", newline="") as fh:
        return list(csv.DictReader(fh))


def read_jsonl_gz(path: Path) -> list[dict[str, Any]]:
    with gzip.open(path, "rt", encoding="utf-8") as fh:
        return [json.loads(line) for line in fh]


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()
