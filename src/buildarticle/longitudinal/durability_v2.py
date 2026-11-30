"""Exclusive, flushed file writes for replay evidence."""

from __future__ import annotations

import os
from pathlib import Path


def sync_directory(path: Path) -> None:
    """Flush directory metadata on POSIX; Windows does not expose this operation here."""
    if os.name == "nt":
        return
    fd = os.open(path, os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def write_new(path: Path, payload: bytes) -> None:
    """Create exactly once, sync file content and then its directory entry."""
    with path.open("xb") as stream:
        stream.write(payload)
        stream.flush()
        os.fsync(stream.fileno())
    sync_directory(path.parent)


def write_completion(path: Path, payload: bytes) -> None:
    """Publish a completion marker only after the marker bytes are synced.

    The parent directory must be dedicated to this writer. A failed operation
    can leave a pending file and must be treated as an incomplete artifact.
    """
    if path.exists():
        raise FileExistsError(path)
    pending = path.with_name(path.name + ".pending")
    write_new(pending, payload)
    os.rename(pending, path)
    try:
        sync_directory(path.parent)
    except OSError:
        path.unlink(missing_ok=True)
        raise
