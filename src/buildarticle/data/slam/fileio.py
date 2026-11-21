"""Deterministic, atomic file output and JSONL(.gz) reading. Standard library only."""

from __future__ import annotations

import gzip
import hashlib
import json
import os
from collections.abc import Iterable, Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import IO, Any, cast

from buildarticle.data.slam.policy import CHUNK_BYTES


def _tmp(path: Path) -> Path:
    return path.with_name(path.name + ".tmp")


def atomic_write_bytes(path: Path, data: bytes) -> None:
    """Write ``data`` to a temp file then replace ``path`` (never a half-written target)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = _tmp(path)
    tmp.write_bytes(data)
    os.replace(tmp, path)


def dumps_json(obj: Any) -> bytes:
    """Sorted keys, 2-space indent, ASCII escapes, LF, trailing newline (as ADR-0009)."""
    return (json.dumps(obj, indent=2, sort_keys=True, ensure_ascii=True) + "\n").encode("ascii")


@contextmanager
def atomic_gzip(path: Path) -> Iterator[IO[bytes]]:
    """Binary writer into a gzip file with a fixed header (no name, mtime 0): byte-stable.

    The target is replaced only if the block finishes without an exception.
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = _tmp(path)
    try:
        with (
            tmp.open("wb") as raw,
            gzip.GzipFile(filename="", mode="wb", fileobj=raw, mtime=0, compresslevel=6) as gz,
        ):
            yield cast(IO[bytes], gz)
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise
    os.replace(tmp, path)


def write_jsonl_gz(path: Path, lines: Iterable[bytes]) -> int:
    """Write already-encoded JSON lines (no trailing newline) to ``path``; return the count."""
    n = 0
    with atomic_gzip(path) as out:
        for line in lines:
            out.write(line)
            out.write(b"\n")
            n += 1
    return n


def read_jsonl_gz(path: Path) -> Iterator[dict[str, Any]]:
    with gzip.open(path, "rb") as handle:
        for raw in handle:
            if raw.strip():
                row = json.loads(raw)
                if not isinstance(row, dict):
                    raise ValueError(f"{path}: JSONL row is not an object")
                yield row


def file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        while chunk := handle.read(CHUNK_BYTES):
            digest.update(chunk)
    return digest.hexdigest()


def is_inside(path: Path, parent: Path) -> bool:
    try:
        path.resolve().relative_to(parent.resolve())
    except ValueError:
        return False
    return True


def assert_outside(path: Path, forbidden_root: Path) -> None:
    """Refuse to write inside the immutable source folder (ADR-0009)."""
    if is_inside(path, forbidden_root):
        raise PermissionError(f"refusing to write inside the immutable source folder: {path}")
