"""Read-only forensic inventory of the source-dataset folder (M1, Gate A).

What this module does
---------------------
* walks the source folder recursively (hidden files and macOS ``._*`` files included) and never
  writes, renames, deletes or follows links inside it;
* per file: relative POSIX path, size, SHA-256 (streamed, chunked), a normalised-content digest
  (CRLF/LF, BOM and trailing whitespace removed), name-based classification (dataset family,
  track, partition, role), a bounded and sanitised head sample, and streamed structure counts;
* inspects zip / tar / gzip / bzip2 / xz containers *without extracting them* and records the
  members as ``archive!/member`` rows;
* groups exact duplicates (``EXACT_FILE_DUPLICATE``) and same-content-different-bytes files
  (``EXACT_CONTENT_DUPLICATE``) and picks one canonical file per group with a deterministic
  policy (ADR-0008). Nothing is deleted: exclusions are recorded in the canonical-source map;
* writes byte-stable JSON/CSV manifests (sorted keys, no timestamps in the body) and a separate
  run-metadata sidecar (timestamp, python version, git commit, runtime, peak memory).

Record-level overlap classes (``POTENTIAL_RECORD_OVERLAP``, ``LEGITIMATE_REPEATED_INTERACTION``,
``AMBIGUOUS``) need dataset parsing and live in :mod:`buildarticle.data.sources`.
"""

from __future__ import annotations

import argparse
import bz2
import csv
import gzip
import hashlib
import io
import json
import lzma
import os
import platform
import re
import struct
import subprocess
import sys
import tarfile
import time
import zipfile
import zlib
from collections import Counter
from collections.abc import Callable, Iterator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path, PurePosixPath
from typing import IO, Literal, Protocol, cast

from pydantic import BaseModel, ConfigDict

import buildarticle
from buildarticle.config import load_config
from buildarticle.config.loader import REPO_ROOT
from buildarticle.data.cli import Registry, Subcommand

# ---------------------------------------------------------------------------- constants

SCHEMA_VERSION = 1
TOOL_NAME = "buildarticle.data.inventory"
NORMALISATION_ID = "normalised-content-v1"
CHUNK_BYTES = 1 << 20  # streaming read size for hashing
SAMPLE_BYTES = 8192  # bounded head read for the schema sample
SAMPLE_LINES = 6
SAMPLE_LINE_CHARS = 200
MAX_LINE_BYTES = 4 << 20  # a "line" longer than this is truncated, counted and skipped
MAX_MEMBER_BYTES = 16 << 30  # archive-bomb guard for member hashing (uncompressed bytes)

SLAM_PARTITIONS: tuple[str, ...] = ("train", "dev", "test")
STAPLE_PARTITIONS: tuple[str, ...] = ("train", "dev", "test")
DEFAULT_STAPLE_TRACKS: tuple[str, ...] = ("en_pt",)  # spec section 2: STAPLE is used for en_pt

APPLEDOUBLE_MAGIC = bytes.fromhex("00051607")
_ARCHIVE_SUFFIXES = frozenset({".zip", ".tar", ".gz", ".tgz", ".bz2", ".xz"})

Family = Literal["slam", "staple", "doc", "script", "junk", "unknown"]
Role = Literal[
    "slam_instances",
    "slam_labels_key",
    "staple_gold",
    "staple_prompts",
    "baseline_pred",
    "doc",
    "script",
    "junk_appledouble",
    "junk_system",
    "unknown",
]
DATA_ROLES: frozenset[str] = frozenset(
    {"slam_instances", "slam_labels_key", "staple_gold", "staple_prompts", "baseline_pred"}
)
Status = Literal["INGEST", "EXCLUDE_DUPLICATE", "EXCLUDE_JUNK", "MISSING_REQUIRED", "NOT_NEEDED"]
DuplicateClassName = Literal["EXACT_FILE_DUPLICATE", "EXACT_CONTENT_DUPLICATE"]

CANONICAL_POLICY = (
    "P1 loose file over archive member; P2 canonical text form (no BOM, no CRLF); "
    "P3 release directory covering the most distinct (family, track, partition, role) cells; "
    "P4 shallower path; P5 shorter path; P6 lexicographic path"
)

_STREAM_ERRORS = (
    OSError,
    ValueError,
    RuntimeError,
    NotImplementedError,
    EOFError,
    zlib.error,
    lzma.LZMAError,
    zipfile.BadZipFile,
    tarfile.TarError,
)

# ---------------------------------------------------------------------------- models


class _Model(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class Classification(_Model):
    family: Family
    role: Role
    track: str | None = None
    partition: str | None = None
    date_tag: str | None = None
    release_dir: str
    detail: str | None = None


class TextScan(_Model):
    """Streamed structure facts for a text file (counts are exact, not sampled)."""

    utf8_valid: bool
    invalid_utf8_lines: int
    first_invalid_utf8_line: int | None
    has_bom: bool
    lines: int
    crlf_lines: int
    blank_lines: int
    comment_lines: int
    data_lines: int
    blocks: int
    max_line_bytes: int
    overlong_lines: int
    ends_with_newline: bool
    trailing_whitespace_lines: int
    records: dict[str, int]
    structure_ok: bool | None
    structure_notes: list[str]


class AppleDoubleInfo(_Model):
    verdict: Literal["empty", "magic_ok", "magic_mismatch"]
    entry_ids: list[int]
    xattr_names: list[str]


class ArchiveInfo(_Model):
    format: str
    compression: str
    member_files: int
    member_dirs: int
    uncompressed_bytes: int
    unsafe_member_names: list[str]
    nested_archives: list[str]
    errors: list[str]


class FileRecord(_Model):
    path: str
    name: str
    extension: str
    kind: Literal["file", "archive_member", "symlink"]
    container: str | None
    hidden: bool
    size_bytes: int | None
    sha256: str | None
    norm_sha256: str | None
    compression: str
    is_text: bool | None
    readable: bool
    error: str | None
    classification: Classification
    sample_lines: list[str]
    sample_hex: str | None
    scan: TextScan | None
    archive: ArchiveInfo | None
    appledouble: AppleDoubleInfo | None


class DirectorySummary(_Model):
    path: str
    files: int
    bytes: int


class Totals(_Model):
    files: int
    directories: int
    bytes: int
    archives: int
    archive_members: int
    symlinks: int
    hidden_files: int
    appledouble_files: int
    appledouble_bytes: int
    empty_files: int
    unreadable_files: int
    non_utf8_text_files: int
    by_family: dict[str, int]
    by_role: dict[str, int]


class DuplicateGroup(_Model):
    group_id: str
    duplicate_class: DuplicateClassName
    digest: str
    size_bytes: int | None
    members: list[str]
    canonical: str
    excluded: list[str]
    completeness_by_member: dict[str, int]
    policy: str


class NameCollision(_Model):
    name: str
    paths: list[str]
    distinct_sha256: int


class SourceInventory(_Model):
    schema_version: int
    tool: str
    package_version: str
    config_hash: str
    source_root: str
    normalisation: str
    source_tree_sha256: str
    totals: Totals
    directories: list[DirectorySummary]
    files: list[FileRecord]
    empty_files: list[str]
    duplicate_groups: list[DuplicateGroup]
    same_name_different_content: list[NameCollision]


class CanonicalEntry(_Model):
    dataset: str
    track: str | None
    partition: str | None
    role: str
    path: str | None
    sha256: str | None
    size_bytes: int | None
    status: Status
    reason: str
    excluded_as_duplicate_of: str | None = None
    duplicate_group: str | None = None
    evidence: list[str]


class RequiredCells(_Model):
    slam_tracks: list[str]
    slam_partitions: list[str]
    staple_tracks: list[str]
    staple_partitions: list[str]


class CanonicalSources(_Model):
    schema_version: int
    tool: str
    package_version: str
    config_hash: str
    source_root: str
    source_tree_sha256: str
    policy: str
    required: RequiredCells
    summary: dict[str, int]
    entries: list[CanonicalEntry]


class RunMetadata(_Model):
    """Non-deterministic run facts. Lives in a sidecar so the manifests stay byte-stable."""

    generated_at: str
    python_version: str
    platform: str
    tool: str
    package_version: str
    config_hash: str
    git_commit: str | None
    git_dirty: bool | None
    source_tree_sha256: str
    source_tree_sha256_after_run: str | None
    source_tree_unchanged: bool | None
    runtime_seconds: float
    peak_working_set_bytes: int | None
    arguments: dict[str, str]
    outputs_sha256: dict[str, str]


# ---------------------------------------------------------------------------- classification

_SLAM_RE = re.compile(
    r"^(?P<track>[a-z]{2}_[a-z]{2})\.slam\.(?P<date>\d{8})\.(?P<partition>train|dev|test)"
    r"(?P<key>\.key)?$"
)
_STAPLE_RES: tuple[tuple[re.Pattern[str], Role], ...] = (
    (
        re.compile(
            r"^(?P<partition>train|dev|test)\.(?P<track>[a-z]{2}_[a-z]{2})\."
            r"(?P<date>\d{4}-\d{2}-\d{2})\.gold\.txt$"
        ),
        "staple_gold",
    ),
    (
        re.compile(
            r"^(?P<partition>train|dev|test)\.(?P<track>[a-z]{2}_[a-z]{2})\."
            r"(?P<date>\d{4}-\d{2}-\d{2})\.prompts\.txt$"
        ),
        "staple_prompts",
    ),
)
_STAPLE_PRED_RE = re.compile(
    r"^(?P<partition>train|dev|test)\.(?P<track>[a-z]{2}_[a-z]{2})\."
    r"(?P<system>[a-z0-9_]+)\.pred\.txt$"
)
_DOC_RE = re.compile(
    r"^(readme|license|licence|citing|changelog|notice|copying|authors)(\.[a-z0-9]+)?$",
    re.IGNORECASE,
)
_SYSTEM_JUNK_NAMES = frozenset({".ds_store", "thumbs.db", "desktop.ini", "ehthumbs.db"})
_SCRIPT_SUFFIXES = frozenset({".py", ".sh", ".bash", ".ps1", ".bat", ".r"})
_USER_FIELD_RE = re.compile(r"(user:)\S+")


def _release_dir(path: str) -> str:
    parts = PurePosixPath(path).parts
    return parts[0] if len(parts) > 1 else "."


def classify_name(path: str, container: str | None = None) -> Classification:
    """Infer family / track / partition / role from the file name only (no content read)."""
    posix = PurePosixPath(path)
    name = posix.name
    release = container if container is not None else _release_dir(path)
    lower = name.lower()
    if name.startswith("._") and len(name) > 2:
        return Classification(family="junk", role="junk_appledouble", release_dir=release)
    if lower in _SYSTEM_JUNK_NAMES or "__MACOSX" in posix.parts:
        return Classification(family="junk", role="junk_system", release_dir=release)
    slam = _SLAM_RE.match(name)
    if slam:
        slam_role: Role = "slam_labels_key" if slam["key"] else "slam_instances"
        return Classification(
            family="slam",
            role=slam_role,
            track=slam["track"],
            partition=slam["partition"],
            date_tag=slam["date"],
            release_dir=release,
        )
    for regex, staple_role in _STAPLE_RES:
        match = regex.match(name)
        if match:
            return Classification(
                family="staple",
                role=staple_role,
                track=match["track"],
                partition=match["partition"],
                date_tag=match["date"],
                release_dir=release,
            )
    pred = _STAPLE_PRED_RE.match(name)
    if pred:
        return Classification(
            family="staple",
            role="baseline_pred",
            track=pred["track"],
            partition=pred["partition"],
            release_dir=release,
            detail=pred["system"],
        )
    if _DOC_RE.match(name):
        return Classification(
            family="doc", role="doc", release_dir=release, detail=lower.split(".")[0]
        )
    if posix.suffix.lower() in _SCRIPT_SUFFIXES:
        return Classification(family="script", role="script", release_dir=release)
    return Classification(family="unknown", role="unknown", release_dir=release)


def cell_of(rec: FileRecord) -> tuple[str, str | None, str | None, str]:
    c = rec.classification
    return (c.family, c.track, c.partition, c.role)


# ---------------------------------------------------------------------------- hashing / scan


def sha256_stream(stream: IO[bytes], *, limit: int | None = None) -> tuple[str, int]:
    """Streamed SHA-256 of a binary stream; raises ``ValueError`` if ``limit`` is exceeded."""
    digest = hashlib.sha256()
    total = 0
    while True:
        chunk = stream.read(CHUNK_BYTES)
        if not chunk:
            break
        total += len(chunk)
        if limit is not None and total > limit:
            raise ValueError(f"stream exceeds the {limit}-byte hashing cap")
        digest.update(chunk)
    return digest.hexdigest(), total


def sha256_file(path: Path) -> tuple[str, int]:
    with path.open("rb") as handle:
        return sha256_stream(handle)


def _iter_lines(stream: IO[bytes]) -> Iterator[tuple[bytes, int, bytes, bool]]:
    """Yield ``(line_without_eol, total_bytes, eol, was_truncated)`` with bounded memory."""
    while True:
        chunk = stream.readline(MAX_LINE_BYTES + 1)
        if not chunk:
            return
        total = len(chunk)
        if len(chunk) > MAX_LINE_BYTES and not chunk.endswith(b"\n"):
            body = chunk[:MAX_LINE_BYTES]
            while True:  # skip the rest of an over-long line in bounded pieces
                more = stream.readline(MAX_LINE_BYTES)
                total += len(more)
                if not more or more.endswith(b"\n"):
                    break
            yield body, total, b"", True
            continue
        if chunk.endswith(b"\r\n"):
            yield chunk[:-2], total, b"\r\n", False
        elif chunk.endswith(b"\n"):
            yield chunk[:-1], total, b"\n", False
        else:
            yield chunk, total, b"", False


class _Probe:
    """Role-specific streaming counters. Subclasses override the hooks."""

    def __init__(self) -> None:
        self.records: Counter[str] = Counter()

    def feed(self, line: bytes) -> None:  # noqa: B027 - optional hook
        """Consume one non-blank line (end-of-line already stripped)."""

    def blank(self) -> None:  # noqa: B027 - optional hook
        """Called for every blank line."""

    def finish(self) -> tuple[bool | None, list[str]]:
        return None, []


class _SlamInstancesProbe(_Probe):
    def __init__(self) -> None:
        super().__init__()
        self._patterns: Counter[tuple[bytes, ...]] = Counter()
        self._columns: Counter[int] = Counter()
        self._header_seen = False
        self._tokens_in_current = 0

    def _close_exercise(self) -> None:
        if self._header_seen and self._tokens_in_current == 0:
            self.records["exercises_without_tokens"] += 1
        self._header_seen = False
        self._tokens_in_current = 0

    def blank(self) -> None:
        self._close_exercise()

    def feed(self, line: bytes) -> None:
        if line.startswith(b"# user:"):
            self._close_exercise()
            self.records["exercises"] += 1
            fields = line[2:].split()
            keys = tuple(f.split(b":", 1)[0] for f in fields)
            self._patterns[keys] += 1
            for key in keys:
                self.records["header_field:" + key.decode("ascii", "replace")] += 1
            for f in fields:
                if f == b"time:null":
                    self.records["time_null"] += 1
            self._header_seen = True
        elif line.startswith(b"# prompt:"):
            self.records["prompt_lines"] += 1
        elif line.startswith(b"#"):
            self.records["other_comment_lines"] += 1
        else:
            parts = line.split()
            self.records["tokens"] += 1
            self._columns[len(parts)] += 1
            self._tokens_in_current += 1
            if not self._header_seen:
                self.records["orphan_token_lines"] += 1
            if parts and len(parts[0]) != 12:
                self.records["token_id_not_12_chars"] += 1
            if len(parts) == 7:
                label = parts[6]
                if label == b"0":
                    self.records["label_0"] += 1
                elif label == b"1":
                    self.records["label_1"] += 1
                else:
                    self.records["label_other"] += 1

    def finish(self) -> tuple[bool | None, list[str]]:
        self._close_exercise()
        notes: list[str] = []
        ok = True
        for ncol, count in sorted(self._columns.items()):
            self.records[f"token_columns_{ncol}"] = count
        if len(self._columns) > 1:
            ok = False
            notes.append(
                f"token lines with mixed column counts: {dict(sorted(self._columns.items()))}"
            )
        if len(self._patterns) > 1:
            ok = False
            notes.append(f"{len(self._patterns)} different header field layouts")
        for key in ("orphan_token_lines", "exercises_without_tokens", "token_id_not_12_chars"):
            if self.records.get(key, 0):
                ok = False
                notes.append(f"{key}={self.records[key]}")
        return ok, notes


class _SlamKeyProbe(_Probe):
    def __init__(self) -> None:
        super().__init__()
        self._columns: Counter[int] = Counter()

    def feed(self, line: bytes) -> None:
        parts = line.split()
        self.records["labels_total"] += 1
        self._columns[len(parts)] += 1
        if len(parts) == 2:
            if len(parts[0]) != 12:
                self.records["key_id_not_12_chars"] += 1
            if parts[1] == b"0":
                self.records["label_0"] += 1
            elif parts[1] == b"1":
                self.records["label_1"] += 1
            else:
                self.records["label_other"] += 1

    def finish(self) -> tuple[bool | None, list[str]]:
        notes: list[str] = []
        ok = set(self._columns) <= {2}
        if not ok:
            notes.append(f"key lines are not all 'id label': {dict(sorted(self._columns.items()))}")
        for key in ("label_other", "key_id_not_12_chars"):
            if self.records.get(key, 0):
                ok = False
                notes.append(f"{key}={self.records[key]}")
        return ok, notes


class _StapleGoldProbe(_Probe):
    _BAD_KEYS = (
        "malformed_prompt_headers",
        "alternatives_without_weight",
        "alternatives_bad_weight",
        "empty_alternative_text",
        "stray_blank_lines",
    )

    def __init__(self) -> None:
        super().__init__()
        self._expect_header = True

    def blank(self) -> None:
        if self._expect_header:
            self.records["stray_blank_lines"] += 1
        self._expect_header = True

    def feed(self, line: bytes) -> None:
        if self._expect_header:
            self._expect_header = False
            if line.startswith(b"prompt_") and b"|" in line:
                self.records["prompts"] += 1
            else:
                self.records["malformed_prompt_headers"] += 1
            return
        text, sep, weight = line.rpartition(b"|")
        if not sep:
            self.records["alternatives_without_weight"] += 1
            return
        try:
            float(weight)
        except ValueError:
            self.records["alternatives_bad_weight"] += 1
            return
        self.records["alternatives"] += 1
        if not text:
            self.records["empty_alternative_text"] += 1

    def finish(self) -> tuple[bool | None, list[str]]:
        bad = [k for k in self._BAD_KEYS if self.records.get(k, 0)]
        return (not bad), [f"{k}={self.records[k]}" for k in bad]


class _StaplePromptsProbe(_Probe):
    def feed(self, line: bytes) -> None:
        if line.startswith(b"prompt_") and b"|" in line:
            self.records["prompts"] += 1
        else:
            self.records["malformed_lines"] += 1

    def finish(self) -> tuple[bool | None, list[str]]:
        bad = self.records.get("malformed_lines", 0)
        return bad == 0, ([f"malformed_lines={bad}"] if bad else [])


class _StaplePredProbe(_Probe):
    def __init__(self) -> None:
        super().__init__()
        self._expect_header = True

    def blank(self) -> None:
        self._expect_header = True

    def feed(self, line: bytes) -> None:
        if self._expect_header:
            self._expect_header = False
            if line.startswith(b"prompt_") and b"|" in line:
                self.records["prompts"] += 1
            else:
                self.records["malformed_headers"] += 1
        else:
            self.records["prediction_lines"] += 1

    def finish(self) -> tuple[bool | None, list[str]]:
        notes: list[str] = []
        if self.records.get("malformed_headers", 0):
            notes.append(f"malformed_headers={self.records['malformed_headers']}")
        if self.records.get("prompts", 0) != self.records.get("prediction_lines", 0):
            notes.append("prompt and prediction line counts disagree")
        return (not notes), notes


def _make_probe(role: str) -> _Probe:
    if role == "slam_instances":
        return _SlamInstancesProbe()
    if role == "slam_labels_key":
        return _SlamKeyProbe()
    if role == "staple_gold":
        return _StapleGoldProbe()
    if role == "staple_prompts":
        return _StaplePromptsProbe()
    if role == "baseline_pred":
        return _StaplePredProbe()
    return _Probe()


@dataclass(frozen=True)
class ScanOutcome:
    scan: TextScan
    norm_sha256: str


def scan_text_stream(stream: IO[bytes], role: str) -> ScanOutcome:
    """One streamed pass: counts, UTF-8 validity, normalised digest and role-specific records.

    Normalisation (``normalised-content-v1``): strip a UTF-8 BOM, drop ``\\r``, strip trailing
    spaces/tabs on each line, drop trailing blank lines, end with a single ``\\n``.
    """
    probe = _make_probe(role)
    norm = hashlib.sha256()
    lines = crlf = blank = comment = data = blocks = overlong = invalid = trailing_ws = 0
    first_invalid: int | None = None
    max_len = 0
    pending_blank = 0
    in_block = False
    has_bom = False
    ends_nl = True
    for number, (line, total, eol, truncated) in enumerate(_iter_lines(stream), start=1):
        lines += 1
        max_len = max(max_len, total)
        ends_nl = bool(eol)
        if truncated:
            overlong += 1
        if eol == b"\r\n":
            crlf += 1
        if number == 1 and line.startswith(b"\xef\xbb\xbf"):
            has_bom = True
            line = line[3:]
        try:
            line.decode("utf-8")
        except UnicodeDecodeError:
            invalid += 1
            if first_invalid is None:
                first_invalid = number
        stripped = line.rstrip(b" \t\r")
        if len(stripped) != len(line.rstrip(b"\r")):
            trailing_ws += 1
        if not stripped:
            blank += 1
            pending_blank += 1
            in_block = False
            probe.blank()
            continue
        if not in_block:
            blocks += 1
            in_block = True
        if stripped.startswith(b"#"):
            comment += 1
        else:
            data += 1
        for _ in range(pending_blank):
            norm.update(b"\n")
        pending_blank = 0
        norm.update(stripped)
        norm.update(b"\n")
        probe.feed(line.rstrip(b"\r"))
    ok, notes = probe.finish()
    if invalid:
        ok = False
        notes = [*notes, f"{invalid} line(s) are not valid UTF-8 (first at line {first_invalid})"]
    scan = TextScan(
        utf8_valid=invalid == 0,
        invalid_utf8_lines=invalid,
        first_invalid_utf8_line=first_invalid,
        has_bom=has_bom,
        lines=lines,
        crlf_lines=crlf,
        blank_lines=blank,
        comment_lines=comment,
        data_lines=data,
        blocks=blocks,
        max_line_bytes=max_len,
        overlong_lines=overlong,
        ends_with_newline=ends_nl,
        trailing_whitespace_lines=trailing_ws,
        records=dict(sorted(probe.records.items())),
        structure_ok=ok,
        structure_notes=notes,
    )
    return ScanOutcome(scan=scan, norm_sha256=norm.hexdigest())


def _sanitise_sample_line(line: str) -> str:
    if line.startswith("# user:"):
        line = _USER_FIELD_RE.sub(r"\1<redacted>", line, count=1)
    cleaned = "".join(ch if (ch.isprintable() or ch == "\t") else "?" for ch in line)
    return cleaned[:SAMPLE_LINE_CHARS]


def sample_from_head(head: bytes) -> tuple[list[str], str | None]:
    """Sanitised first lines of a text head, or a hex preview for binary content.

    ``# user:`` values are redacted (pseudonymous ids must not enter tracked manifests) and every
    line is cut to ``SAMPLE_LINE_CHARS`` characters.
    """
    if b"\x00" in head:
        return [], head[:16].hex()
    text = head.decode("utf-8", errors="replace").lstrip("﻿")
    return [_sanitise_sample_line(line) for line in text.splitlines()[:SAMPLE_LINES]], None


def parse_appledouble(data: bytes) -> AppleDoubleInfo:
    """Classify an ``._*`` file by magic bytes ``00 05 16 07`` and list its entries."""
    if not data:
        return AppleDoubleInfo(verdict="empty", entry_ids=[], xattr_names=[])
    if not data.startswith(APPLEDOUBLE_MAGIC) or len(data) < 26:
        return AppleDoubleInfo(verdict="magic_mismatch", entry_ids=[], xattr_names=[])
    (count,) = struct.unpack(">H", data[24:26])
    ids: list[int] = []
    for index in range(count):
        offset = 26 + 12 * index
        if offset + 12 > len(data):
            break
        entry_id, _entry_offset, _length = struct.unpack(">III", data[offset : offset + 12])
        ids.append(entry_id)
    names = sorted(set(re.findall(rb"com\.apple\.[A-Za-z0-9_.:#-]+", data)))
    return AppleDoubleInfo(
        verdict="magic_ok",
        entry_ids=sorted(ids),
        xattr_names=[n.decode("ascii", "replace") for n in names],
    )


# ---------------------------------------------------------------------------- records

_ARCHIVE_MAGICS: tuple[tuple[bytes, str], ...] = (
    (b"PK\x03\x04", "zip"),
    (b"PK\x05\x06", "zip"),
    (b"\x1f\x8b", "gzip"),
    (b"BZh", "bzip2"),
    (b"\xfd7zXZ\x00", "xz"),
)


def detect_archive_format(head: bytes) -> str | None:
    """Container format from magic bytes: zip, gzip, bzip2, xz or (plain) tar."""
    for magic, name in _ARCHIVE_MAGICS:
        if head.startswith(magic):
            return name
    if len(head) >= 262 and head[257:262] == b"ustar":
        return "tar"
    return None


@contextmanager
def _closing(stream: IO[bytes]) -> Iterator[IO[bytes]]:
    try:
        yield stream
    finally:
        stream.close()


def _blank_record(
    *,
    path: str,
    kind: Literal["file", "archive_member", "symlink"],
    container: str | None,
    classification: Classification,
    size_bytes: int | None = None,
    error: str | None = None,
) -> FileRecord:
    posix = PurePosixPath(path.split("!/")[-1])
    return FileRecord(
        path=path,
        name=posix.name,
        extension=posix.suffix.lower(),
        kind=kind,
        container=container,
        hidden=posix.name.startswith("."),
        size_bytes=size_bytes,
        sha256=None,
        norm_sha256=None,
        compression="none",
        is_text=None,
        readable=False,
        error=error,
        classification=classification,
        sample_lines=[],
        sample_hex=None,
        scan=None,
        archive=None,
        appledouble=None,
    )


def record_for_stream(
    *,
    path: str,
    container: str | None,
    kind: Literal["file", "archive_member"],
    opener: Callable[[], IO[bytes]],
    size_hint: int | None,
    limit: int | None,
) -> FileRecord:
    """Build a FileRecord by streaming a file (or archive member) in separate bounded passes."""
    inner = path.split("!/")[-1]
    classification = classify_name(inner, container=container)
    blank = _blank_record(path=path, kind=kind, container=container, classification=classification)
    try:
        with _closing(opener()) as stream:
            head = stream.read(SAMPLE_BYTES)
        with _closing(opener()) as stream:
            sha, size = sha256_stream(stream, limit=limit)
        is_text = (b"\x00" not in head) and size > 0
        apple: AppleDoubleInfo | None = None
        if classification.role == "junk_appledouble":
            with _closing(opener()) as stream:
                apple = parse_appledouble(stream.read(1 << 20))
        sample, hexhead = ([], None) if size == 0 else sample_from_head(head)
        scan: TextScan | None = None
        norm: str | None = None
        if is_text and classification.role != "junk_appledouble":
            with _closing(opener()) as stream:
                outcome = scan_text_stream(stream, classification.role)
            scan, norm = outcome.scan, outcome.norm_sha256
        nested: ArchiveInfo | None = None
        nested_format = detect_archive_format(head) if kind == "archive_member" else None
        if nested_format is not None:
            nested = ArchiveInfo(
                format=nested_format,
                compression=nested_format,
                member_files=0,
                member_dirs=0,
                uncompressed_bytes=0,
                unsafe_member_names=[],
                nested_archives=[],
                errors=["nested archive: listed only, not descended"],
            )
        return blank.model_copy(
            update={
                "size_bytes": size,
                "sha256": sha,
                "norm_sha256": norm,
                "is_text": is_text if size > 0 else None,
                "readable": True,
                "sample_lines": sample,
                "sample_hex": hexhead,
                "scan": scan,
                "appledouble": apple,
                "archive": nested,
            }
        )
    except _STREAM_ERRORS as exc:
        return blank.model_copy(
            update={"size_bytes": size_hint, "error": f"{type(exc).__name__}: {exc}"}
        )


# ---------------------------------------------------------------------------- archives


class _Closable(Protocol):
    def close(self) -> None: ...


class _OwnedStream(io.RawIOBase):
    """Raw stream that also closes the archive object that owns it."""

    def __init__(self, inner: IO[bytes], owner: _Closable) -> None:
        super().__init__()
        self._inner = inner
        self._owner = owner

    def readable(self) -> bool:
        return True

    def readinto(self, buffer: bytearray | memoryview) -> int:  # type: ignore[override]
        data = self._inner.read(len(buffer))
        buffer[: len(data)] = data
        return len(data)

    def close(self) -> None:
        try:
            self._inner.close()
            self._owner.close()
        finally:
            super().close()


def _owned(inner: IO[bytes], owner: _Closable) -> IO[bytes]:
    return cast("IO[bytes]", io.BufferedReader(_OwnedStream(inner, owner), CHUNK_BYTES))


@dataclass(frozen=True)
class _MemberSpec:
    name: str
    size: int | None
    opener: Callable[[], IO[bytes]]


def _zip_method_name(method: int) -> str:
    return {0: "stored", 8: "deflate", 12: "bzip2", 14: "lzma"}.get(method, f"method{method}")


def _zip_specs(path: Path) -> tuple[list[_MemberSpec], int, str]:
    specs: list[_MemberSpec] = []
    dirs = 0
    with zipfile.ZipFile(path) as zf:
        infos = sorted(zf.infolist(), key=lambda i: i.filename)
    methods: set[str] = set()
    for info in infos:
        if info.is_dir():
            dirs += 1
            continue
        methods.add(_zip_method_name(info.compress_type))

        def opener(i: zipfile.ZipInfo = info) -> IO[bytes]:
            zf = zipfile.ZipFile(path)
            try:
                return _owned(zf.open(i), zf)
            except BaseException:
                zf.close()
                raise

        specs.append(_MemberSpec(info.filename, info.file_size, opener))
    return specs, dirs, "zip:" + (",".join(sorted(methods)) or "empty")


TarMode = Literal["r:", "r:gz", "r:bz2", "r:xz"]
_TAR_MODES: tuple[TarMode, ...] = ("r:", "r:gz", "r:bz2", "r:xz")


def _open_tar(path: Path, mode: TarMode) -> tarfile.TarFile:
    return tarfile.open(path, mode)


def _detect_tar_mode(path: Path) -> TarMode | None:
    for mode in _TAR_MODES:
        try:
            with _open_tar(path, mode):
                return mode
        except _STREAM_ERRORS:
            continue
    return None


def _tar_specs(path: Path, mode: TarMode) -> tuple[list[_MemberSpec], int, list[str]]:
    specs: list[_MemberSpec] = []
    notes: list[str] = []
    dirs = 0
    with _open_tar(path, mode) as tf:
        members = tf.getmembers()
    for member in members:
        if member.isdir():
            dirs += 1
        elif member.isreg():

            def opener(name: str = member.name) -> IO[bytes]:
                handle = _open_tar(path, mode)
                extracted = handle.extractfile(name)
                if extracted is None:
                    handle.close()
                    raise OSError(f"cannot read tar member {name!r}")
                return _owned(extracted, handle)

            specs.append(_MemberSpec(member.name, member.size, opener))
        else:
            notes.append(f"non-regular member skipped: {member.name!r}")
    return specs, dirs, notes


def _single_member_name(path: Path) -> str:
    name = path.name
    for suffix in (".gz", ".bz2", ".xz"):
        if name.lower().endswith(suffix):
            return name[: -len(suffix)] or name
    return name + ".decompressed"


def _open_single(path: Path, fmt: str) -> IO[bytes]:
    if fmt == "gzip":
        return cast("IO[bytes]", gzip.open(path, "rb"))
    if fmt == "bzip2":
        return cast("IO[bytes]", bz2.open(path, "rb"))
    return cast("IO[bytes]", lzma.open(path, "rb"))


def _unsafe_member_name(name: str) -> bool:
    cleaned = name.replace("\\", "/")
    return (
        cleaned.startswith("/")
        or ".." in PurePosixPath(cleaned).parts
        or bool(re.match(r"^[A-Za-z]:", cleaned))
    )


def _clean_member_name(name: str) -> str:
    cleaned = name.replace("\\", "/")
    while cleaned.startswith("./"):
        cleaned = cleaned[2:]
    return cleaned.lstrip("/")


def inspect_archive(path: Path, rel: str, fmt: str) -> tuple[ArchiveInfo, list[FileRecord]]:
    """List and hash the members of an archive without extracting anything to disk."""
    errors: list[str] = []
    dirs = 0
    compression = fmt
    label = fmt
    specs: list[_MemberSpec] = []
    try:
        if fmt == "zip":
            specs, dirs, compression = _zip_specs(path)
        else:
            tar_mode = _detect_tar_mode(path)
            if tar_mode is not None:
                specs, dirs, notes = _tar_specs(path, tar_mode)
                errors.extend(notes)
                label = "tar" if tar_mode == "r:" else "tar." + {"gzip": "gz"}.get(fmt, fmt)
                compression = "none" if tar_mode == "r:" else fmt
            elif fmt in ("gzip", "bzip2", "xz"):
                specs = [
                    _MemberSpec(_single_member_name(path), None, lambda: _open_single(path, fmt))
                ]
    except _STREAM_ERRORS as exc:
        errors.append(f"{type(exc).__name__}: {exc}")
        specs = []
    members: list[FileRecord] = []
    unsafe: list[str] = []
    for spec in sorted(specs, key=lambda s: s.name):
        cleaned = _clean_member_name(spec.name)
        if _unsafe_member_name(spec.name):
            unsafe.append(spec.name)
        rec = record_for_stream(
            path=f"{rel}!/{cleaned}",
            container=rel,
            kind="archive_member",
            opener=spec.opener,
            size_hint=spec.size,
            limit=MAX_MEMBER_BYTES,
        )
        if rec.error:
            errors.append(f"{cleaned}: {rec.error}")
        members.append(rec)
    info = ArchiveInfo(
        format=label,
        compression=compression,
        member_files=len(members),
        member_dirs=dirs,
        uncompressed_bytes=sum(m.size_bytes or 0 for m in members),
        unsafe_member_names=sorted(unsafe),
        nested_archives=sorted(m.path.split("!/", 1)[1] for m in members if m.archive is not None),
        errors=sorted(errors),
    )
    return info, members


# ---------------------------------------------------------------------------- walking


def walk_source(root: Path) -> tuple[list[str], list[str]]:
    """Sorted relative POSIX paths of all files (incl. hidden) and all real directories.

    Symlinks (to files or directories) are listed as files and never followed.
    """
    files: list[str] = []
    dirs: list[str] = []
    for current, dirnames, filenames in os.walk(root, topdown=True, followlinks=False):
        base = Path(current)
        real_dirs: list[str] = []
        for d in sorted(dirnames):
            rel = (base / d).relative_to(root).as_posix()
            if (base / d).is_symlink():
                files.append(rel)
            else:
                dirs.append(rel)
                real_dirs.append(d)
        dirnames[:] = real_dirs
        files.extend((base / f).relative_to(root).as_posix() for f in sorted(filenames))
    return sorted(files), sorted(dirs)


def inspect_path(root: Path, rel: str) -> list[FileRecord]:
    """Inspect one path under ``root``; archives yield the container plus member rows."""
    full = root / rel
    classification = classify_name(rel)
    if full.is_symlink():
        return [
            _blank_record(
                path=rel,
                kind="symlink",
                container=None,
                classification=classification,
                error="symbolic link: not followed",
            )
        ]
    try:
        size = full.stat().st_size
        with full.open("rb") as handle:
            head = handle.read(SAMPLE_BYTES)
    except OSError as exc:
        return [
            _blank_record(
                path=rel,
                kind="file",
                container=None,
                classification=classification,
                error=f"{type(exc).__name__}: {exc}",
            )
        ]
    fmt = detect_archive_format(head) if classification.role != "junk_appledouble" else None
    base_rec = record_for_stream(
        path=rel,
        container=None,
        kind="file",
        opener=lambda: full.open("rb"),
        size_hint=size,
        limit=None,
    )
    if fmt is None:
        if full.suffix.lower() in _ARCHIVE_SUFFIXES and size > 0:
            info = ArchiveInfo(
                format="unrecognised",
                compression="unknown",
                member_files=0,
                member_dirs=0,
                uncompressed_bytes=0,
                unsafe_member_names=[],
                nested_archives=[],
                errors=["archive-like extension but magic bytes are not recognised (corrupt?)"],
            )
            return [base_rec.model_copy(update={"archive": info})]
        return [base_rec]
    info, members = inspect_archive(full, rel, fmt)
    archive_rec = base_rec.model_copy(
        update={"archive": info, "compression": info.compression, "sample_lines": []}
    )
    return [archive_rec, *members]


def compute_tree_digest(root: Path) -> str:
    """Independent digest of the source tree: (path, size, sha256) rows + directory names.

    Identical in definition to :func:`source_tree_sha256`, so it can be recomputed at any time
    (for example after a run) to prove that the source folder was not modified.
    """
    rels, dirs = walk_source(root)
    rows: list[tuple[str, int, str]] = [(d + "/", 0, "dir") for d in dirs]
    for rel in rels:
        full = root / rel
        if full.is_symlink():
            rows.append((rel, 0, "unreadable"))
            continue
        try:
            sha, size = sha256_file(full)
        except OSError:
            rows.append((rel, 0, "unreadable"))
            continue
        rows.append((rel, size, sha))
    return _digest_rows(rows)


def _digest_rows(rows: Sequence[tuple[str, int, str]]) -> str:
    digest = hashlib.sha256()
    for rel, size, sha in sorted(rows):
        digest.update(f"{rel}\0{size}\0{sha}\n".encode())
    return digest.hexdigest()


def source_tree_sha256(files: Sequence[FileRecord], directories: Sequence[str]) -> str:
    """Tree digest from inventory rows (loose files only; members are covered by containers)."""
    rows: list[tuple[str, int, str]] = [(d + "/", 0, "dir") for d in directories]
    for rec in files:
        if rec.kind == "archive_member":
            continue
        rows.append((rec.path, rec.size_bytes or 0, rec.sha256 or "unreadable"))
    return _digest_rows(rows)


# ---------------------------------------------------------------------------- duplicates


def release_completeness(files: Sequence[FileRecord]) -> dict[str, int]:
    """Distinct (family, track, partition, role) cells present per release directory."""
    cells: dict[str, set[tuple[str, str | None, str | None, str]]] = {}
    for rec in files:
        if rec.classification.role in DATA_ROLES:
            cells.setdefault(rec.classification.release_dir, set()).add(cell_of(rec))
    return {key: len(value) for key, value in cells.items()}


def canonical_sort_key(
    rec: FileRecord, completeness: dict[str, int]
) -> tuple[int, int, int, int, int, str]:
    """Deterministic preference order (smaller is better); see :data:`CANONICAL_POLICY`."""
    non_canonical_form = int(rec.scan is not None and (rec.scan.has_bom or rec.scan.crlf_lines > 0))
    depth = len(PurePosixPath(rec.path.split("!/")[0]).parts)
    return (
        int(rec.kind == "archive_member"),
        non_canonical_form,
        -completeness.get(rec.classification.release_dir, 0),
        depth,
        len(rec.path),
        rec.path,
    )


def _eligible_for_duplicates(rec: FileRecord) -> bool:
    return (
        rec.sha256 is not None
        and (rec.size_bytes or 0) > 0
        and rec.classification.role not in ("junk_appledouble", "junk_system")
        and rec.kind != "symlink"
    )


def _group(
    *,
    cls: DuplicateClassName,
    digest: str,
    members: Sequence[FileRecord],
    best: FileRecord,
    completeness: dict[str, int],
    size: int | None,
) -> DuplicateGroup:
    ordered = sorted(members, key=lambda r: r.path)
    prefix = "exact" if cls == "EXACT_FILE_DUPLICATE" else "content"
    return DuplicateGroup(
        group_id=f"{prefix}-{digest[:12]}",
        duplicate_class=cls,
        digest=digest,
        size_bytes=size,
        members=[m.path for m in ordered],
        canonical=best.path,
        excluded=[m.path for m in ordered if m.path != best.path],
        completeness_by_member={
            m.path: completeness.get(m.classification.release_dir, 0) for m in ordered
        },
        policy=CANONICAL_POLICY,
    )


def build_duplicate_groups(files: Sequence[FileRecord]) -> list[DuplicateGroup]:
    """Exact-file groups, then same-normalised-content groups across distinct byte streams."""
    completeness = release_completeness(files)
    by_sha: dict[str, list[FileRecord]] = {}
    for rec in files:
        if _eligible_for_duplicates(rec):
            assert rec.sha256 is not None
            by_sha.setdefault(rec.sha256, []).append(rec)
    groups: list[DuplicateGroup] = []
    representatives: list[FileRecord] = []
    for sha, members in sorted(by_sha.items()):
        best = min(members, key=lambda r: canonical_sort_key(r, completeness))
        representatives.append(best)
        if len(members) > 1:
            groups.append(
                _group(
                    cls="EXACT_FILE_DUPLICATE",
                    digest=sha,
                    members=members,
                    best=best,
                    completeness=completeness,
                    size=best.size_bytes,
                )
            )
    by_norm: dict[str, list[FileRecord]] = {}
    for rep in representatives:
        if rep.norm_sha256 is not None:
            by_norm.setdefault(rep.norm_sha256, []).append(rep)
    for norm, reps in sorted(by_norm.items()):
        if len(reps) > 1:
            best = min(reps, key=lambda r: canonical_sort_key(r, completeness))
            groups.append(
                _group(
                    cls="EXACT_CONTENT_DUPLICATE",
                    digest=norm,
                    members=reps,
                    best=best,
                    completeness=completeness,
                    size=None,
                )
            )
    return sorted(groups, key=lambda g: (g.duplicate_class, g.canonical, g.group_id))


def effective_canonical(groups: Sequence[DuplicateGroup]) -> dict[str, tuple[str, str]]:
    """Map every excluded path to ``(final canonical path, group id)``, following chains."""
    direct: dict[str, tuple[str, str]] = {}
    for group in groups:
        for path in group.excluded:
            direct.setdefault(path, (group.canonical, group.group_id))
    resolved: dict[str, tuple[str, str]] = {}
    for path, (target, gid) in direct.items():
        seen = {path}
        while target in direct and target not in seen:
            seen.add(target)
            target = direct[target][0]
        resolved[path] = (target, gid)
    return resolved


def find_name_collisions(files: Sequence[FileRecord]) -> list[NameCollision]:
    """Same base name in several places with different bytes (informational, not duplicates)."""
    by_name: dict[str, list[FileRecord]] = {}
    for rec in files:
        if rec.sha256 is not None and not rec.name.startswith("._"):
            by_name.setdefault(rec.name, []).append(rec)
    out: list[NameCollision] = []
    for name, recs in sorted(by_name.items()):
        digests = {r.sha256 for r in recs}
        if len(recs) > 1 and len(digests) > 1:
            out.append(
                NameCollision(
                    name=name, paths=sorted(r.path for r in recs), distinct_sha256=len(digests)
                )
            )
    return out


# ---------------------------------------------------------------------------- inventory


def _totals(files: Sequence[FileRecord], n_dirs: int) -> Totals:
    loose = [f for f in files if f.kind != "archive_member"]
    apple = [f for f in loose if f.classification.role == "junk_appledouble"]
    return Totals(
        files=len(loose),
        directories=n_dirs,
        bytes=sum(f.size_bytes or 0 for f in loose),
        archives=sum(
            1 for f in loose if f.archive is not None and f.archive.format != "unrecognised"
        ),
        archive_members=sum(1 for f in files if f.kind == "archive_member"),
        symlinks=sum(1 for f in loose if f.kind == "symlink"),
        hidden_files=sum(1 for f in loose if f.hidden),
        appledouble_files=len(apple),
        appledouble_bytes=sum(f.size_bytes or 0 for f in apple),
        empty_files=sum(1 for f in loose if f.size_bytes == 0),
        unreadable_files=sum(1 for f in files if not f.readable),
        non_utf8_text_files=sum(1 for f in files if f.scan is not None and not f.scan.utf8_valid),
        by_family=dict(sorted(Counter(f.classification.family for f in loose).items())),
        by_role=dict(sorted(Counter(f.classification.role for f in loose).items())),
    )


def _directory_summaries(
    files: Sequence[FileRecord], dirs: Sequence[str]
) -> list[DirectorySummary]:
    count: Counter[str] = Counter()
    size: Counter[str] = Counter()
    for rec in files:
        if rec.kind == "archive_member":
            continue
        parent = PurePosixPath(rec.path).parent.as_posix()
        count[parent] += 1
        size[parent] += rec.size_bytes or 0
    return [DirectorySummary(path=d, files=count[d], bytes=size[d]) for d in [".", *dirs]]


def build_inventory(
    root: Path,
    *,
    config_hash: str,
    source_label: str | None = None,
    on_file: Callable[[str], None] | None = None,
) -> SourceInventory:
    """Walk and inspect ``root`` (read-only) and assemble the inventory model."""
    rels, dirs = walk_source(root)
    records: list[FileRecord] = []
    for rel in rels:
        if on_file is not None:
            on_file(rel)
        records.extend(inspect_path(root, rel))
    records.sort(key=lambda r: r.path)
    return SourceInventory(
        schema_version=SCHEMA_VERSION,
        tool=TOOL_NAME,
        package_version=buildarticle.__version__,
        config_hash=config_hash,
        source_root=source_label if source_label is not None else root.name,
        normalisation=NORMALISATION_ID,
        source_tree_sha256=source_tree_sha256(records, dirs),
        totals=_totals(records, len(dirs)),
        directories=_directory_summaries(records, dirs),
        files=records,
        empty_files=sorted(r.path for r in records if r.size_bytes == 0 and r.kind != "symlink"),
        duplicate_groups=build_duplicate_groups(records),
        same_name_different_content=find_name_collisions(records),
    )


# ---------------------------------------------------------------------------- canonical map


def _expected_slam_name(
    inv: SourceInventory, track: str, partition: str, *, key: bool
) -> str | None:
    dates = Counter(
        f.classification.date_tag
        for f in inv.files
        if f.classification.family == "slam" and f.classification.date_tag
    )
    if not dates:
        return None
    date = sorted(dates.items(), key=lambda kv: (-kv[1], str(kv[0])))[0][0]
    return f"{track}.slam.{date}.{partition}" + (".key" if key else "")


def _status_for_present(rec: FileRecord, required: RequiredCells) -> tuple[Status, str]:
    c = rec.classification
    role = c.role
    if role == "junk_appledouble":
        info = rec.appledouble
        if info is not None and info.verdict == "magic_ok":
            return "EXCLUDE_JUNK", "macOS AppleDouble sidecar (magic 00 05 16 07), not data"
        if info is not None and info.verdict == "empty":
            return "EXCLUDE_JUNK", "empty `._*` AppleDouble placeholder, not data"
        return (
            "NOT_NEEDED",
            "name looks like AppleDouble but magic bytes are absent: UNVERIFIED, review manually",
        )
    if role == "junk_system":
        return "EXCLUDE_JUNK", "operating-system artefact, not data"
    if role in ("slam_instances", "slam_labels_key"):
        if c.track in required.slam_tracks and c.partition in required.slam_partitions:
            return "INGEST", "required SLAM source (track and partition in the project config)"
        return "NOT_NEEDED", "SLAM track outside the configured language tracks"
    if role == "staple_gold":
        if c.track in required.staple_tracks and c.partition in required.staple_partitions:
            return (
                "INGEST",
                "STAPLE gold prompts and weighted accepted translations (question bank)",
            )
        return (
            "NOT_NEEDED",
            "STAPLE track outside the required set; hashed and kept for provenance only",
        )
    if role == "staple_prompts":
        return (
            "NOT_NEEDED",
            "blind-release prompt list without answers; a view of gold dev/test prompts "
            "(see source-profile.json, staple.blind_vs_gold)",
        )
    if role == "baseline_pred":
        return "NOT_NEEDED", "third-party baseline predictions (system output), not source data"
    if role == "doc":
        return "NOT_NEEDED", "documentation kept for licence and provenance (not ingested)"
    if role == "script":
        return "NOT_NEEDED", "third-party task script (reference for format facts), not data"
    return "NOT_NEEDED", "unrecognised file: not mapped to any dataset role, review manually"


def build_canonical_sources(
    inv: SourceInventory,
    *,
    slam_tracks: Sequence[str],
    staple_tracks: Sequence[str] = DEFAULT_STAPLE_TRACKS,
) -> CanonicalSources:
    """Proposed ingestion map; derives every exclusion from the inventory, touches no file."""
    required = RequiredCells(
        slam_tracks=sorted(slam_tracks),
        slam_partitions=list(SLAM_PARTITIONS),
        staple_tracks=sorted(staple_tracks),
        staple_partitions=list(STAPLE_PARTITIONS),
    )
    excluded = effective_canonical(inv.duplicate_groups)
    entries: list[CanonicalEntry] = []
    for rec in inv.files:
        if rec.kind == "symlink":
            continue
        c = rec.classification
        status, reason = _status_for_present(rec, required)
        dup_of: str | None = None
        group_id: str | None = None
        evidence: list[str] = []
        if rec.path in excluded and status != "EXCLUDE_JUNK":
            dup_of, group_id = excluded[rec.path]
            status = "EXCLUDE_DUPLICATE"
            reason = f"byte/content duplicate of {dup_of}; canonical chosen by policy (ADR-0008)"
        elif status == "EXCLUDE_JUNK" and rec.appledouble and rec.appledouble.xattr_names:
            evidence.append("xattrs: " + ", ".join(rec.appledouble.xattr_names))
        if not rec.readable:
            status, reason = "NOT_NEEDED", f"unreadable: {rec.error}"
        entries.append(
            CanonicalEntry(
                dataset=c.family,
                track=c.track,
                partition=c.partition,
                role=c.role,
                path=rec.path,
                sha256=rec.sha256,
                size_bytes=rec.size_bytes,
                status=status,
                reason=reason,
                excluded_as_duplicate_of=dup_of,
                duplicate_group=group_id,
                evidence=evidence,
            )
        )

    present = {cell_of(r) for r in inv.files if r.classification.role in DATA_ROLES}
    paths = {r.path for r in inv.files}
    for track in required.slam_tracks:
        for partition in required.slam_partitions:
            roles = ["slam_instances"] + (["slam_labels_key"] if partition != "train" else [])
            for role in roles:
                if ("slam", track, partition, role) in present:
                    continue
                expected = _expected_slam_name(
                    inv, track, partition, key=(role == "slam_labels_key")
                )
                evidence = []
                if expected is not None:
                    evidence.append(f"expected file name: {expected}")
                    if "._" + expected in paths:
                        evidence.append(
                            f"AppleDouble companion present: ._{expected} "
                            "(the original download folder contained the data file)"
                        )
                entries.append(
                    CanonicalEntry(
                        dataset="slam",
                        track=track,
                        partition=partition,
                        role=role,
                        path=None,
                        sha256=None,
                        size_bytes=None,
                        status="MISSING_REQUIRED",
                        reason="required SLAM source not found in the source folder",
                        evidence=evidence,
                    )
                )
    for track in required.staple_tracks:
        for partition in required.staple_partitions:
            if ("staple", track, partition, "staple_gold") not in present:
                entries.append(
                    CanonicalEntry(
                        dataset="staple",
                        track=track,
                        partition=partition,
                        role="staple_gold",
                        path=None,
                        sha256=None,
                        size_bytes=None,
                        status="MISSING_REQUIRED",
                        reason="required STAPLE gold file not found in the source folder",
                        evidence=[],
                    )
                )
    entries.sort(key=lambda e: (e.dataset, e.track or "", e.partition or "", e.role, e.path or "~"))
    return CanonicalSources(
        schema_version=SCHEMA_VERSION,
        tool=TOOL_NAME,
        package_version=inv.package_version,
        config_hash=inv.config_hash,
        source_root=inv.source_root,
        source_tree_sha256=inv.source_tree_sha256,
        policy=CANONICAL_POLICY,
        required=required,
        summary=dict(sorted(Counter(e.status for e in entries).items())),
        entries=entries,
    )


# ---------------------------------------------------------------------------- output


def dumps_json(model: BaseModel) -> bytes:
    """Deterministic JSON: sorted keys, 2-space indent, ASCII escapes, LF, trailing newline."""
    text = json.dumps(model.model_dump(mode="json"), indent=2, sort_keys=True, ensure_ascii=True)
    return (text + "\n").encode("ascii")


CSV_COLUMNS = (
    "path",
    "name",
    "extension",
    "kind",
    "container",
    "size_bytes",
    "sha256",
    "norm_sha256",
    "compression",
    "is_text",
    "readable",
    "family",
    "role",
    "track",
    "partition",
    "date_tag",
    "release_dir",
    "lines",
    "exercises_or_prompts",
    "tokens_or_alternatives",
    "utf8_valid",
    "structure_ok",
    "duplicate_class",
    "duplicate_group",
    "canonical_path",
    "status",
)


def inventory_csv(inv: SourceInventory, canonical: CanonicalSources) -> bytes:
    """One row per file (archive members included), deterministic, LF line endings."""
    dup_class: dict[str, tuple[str, str, str]] = {}
    for group in inv.duplicate_groups:
        for member in group.members:
            dup_class.setdefault(member, (group.duplicate_class, group.group_id, group.canonical))
    status_by_path = {e.path: e.status for e in canonical.entries if e.path is not None}
    buffer = io.StringIO(newline="")
    writer = csv.writer(buffer, lineterminator="\n")
    writer.writerow(CSV_COLUMNS)
    for rec in inv.files:
        scan = rec.scan
        records = scan.records if scan else {}
        units = records.get("exercises", records.get("prompts", ""))
        subunits = records.get(
            "tokens", records.get("alternatives", records.get("labels_total", ""))
        )
        cls, gid, canon = dup_class.get(rec.path, ("", "", ""))
        c = rec.classification
        writer.writerow(
            [
                rec.path,
                rec.name,
                rec.extension,
                rec.kind,
                rec.container or "",
                "" if rec.size_bytes is None else rec.size_bytes,
                rec.sha256 or "",
                rec.norm_sha256 or "",
                rec.compression,
                "" if rec.is_text is None else str(rec.is_text).lower(),
                str(rec.readable).lower(),
                c.family,
                c.role,
                c.track or "",
                c.partition or "",
                c.date_tag or "",
                c.release_dir,
                "" if scan is None else scan.lines,
                units,
                subunits,
                "" if scan is None else str(scan.utf8_valid).lower(),
                "" if scan is None or scan.structure_ok is None else str(scan.structure_ok).lower(),
                cls,
                gid,
                canon,
                status_by_path.get(rec.path, ""),
            ]
        )
    return buffer.getvalue().encode("utf-8")


def _is_inside(path: Path, parent: Path) -> bool:
    try:
        path.resolve().relative_to(parent.resolve())
    except ValueError:
        return False
    return True


def write_bytes_outside(path: Path, data: bytes, *, forbidden_root: Path) -> None:
    """Write ``data`` atomically; refuses to write inside the immutable source folder."""
    if _is_inside(path, forbidden_root):
        raise PermissionError(f"refusing to write inside the immutable source folder: {path}")
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_bytes(data)
    os.replace(tmp, path)


def git_state(repo_root: Path) -> tuple[str | None, bool | None]:
    """``(HEAD commit, dirty?)`` from git, or ``(None, None)`` if git is unavailable."""
    try:
        head = subprocess.run(
            ["git", "rev-parse", "HEAD"],
            cwd=repo_root,
            capture_output=True,
            text=True,
            timeout=15,
            check=False,
        )
        if head.returncode != 0:
            return None, None
        status = subprocess.run(
            ["git", "status", "--porcelain"],
            cwd=repo_root,
            capture_output=True,
            text=True,
            timeout=30,
            check=False,
        )
        return head.stdout.strip(), bool(status.stdout.strip())
    except (OSError, subprocess.SubprocessError):
        return None, None


def peak_working_set_bytes() -> int | None:
    """Peak resident memory of this process, or None when it cannot be measured."""
    if sys.platform == "win32":
        import ctypes
        from ctypes import wintypes

        class _Counters(ctypes.Structure):
            _fields_ = (  # noqa: RUF012
                ("cb", wintypes.DWORD),
                ("PageFaultCount", wintypes.DWORD),
                ("PeakWorkingSetSize", ctypes.c_size_t),
                ("WorkingSetSize", ctypes.c_size_t),
                ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
                ("QuotaPagedPoolUsage", ctypes.c_size_t),
                ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
                ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
                ("PagefileUsage", ctypes.c_size_t),
                ("PeakPagefileUsage", ctypes.c_size_t),
            )

        counters = _Counters()
        counters.cb = ctypes.sizeof(_Counters)
        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        psapi = ctypes.WinDLL("psapi", use_last_error=True)
        kernel.GetCurrentProcess.restype = wintypes.HANDLE
        psapi.GetProcessMemoryInfo.argtypes = [
            wintypes.HANDLE,
            ctypes.POINTER(_Counters),
            wintypes.DWORD,
        ]
        psapi.GetProcessMemoryInfo.restype = wintypes.BOOL
        ok = psapi.GetProcessMemoryInfo(
            kernel.GetCurrentProcess(), ctypes.byref(counters), counters.cb
        )
        return int(counters.PeakWorkingSetSize) if ok else None
    try:
        import resource

        peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    except (ImportError, OSError):
        return None
    return int(peak) if sys.platform == "darwin" else int(peak) * 1024


# ---------------------------------------------------------------------------- command


def _repo_relative(path: Path) -> str:
    resolved = path.resolve()
    try:
        return resolved.relative_to(REPO_ROOT).as_posix()
    except ValueError:
        return resolved.name


def _argument_label(value: object) -> str:
    """Argument text for the sidecar; absolute paths are reduced to a repo-relative form."""
    text = str(value)
    if os.path.isabs(text):
        return _repo_relative(Path(text))
    return text


def _configure(parser: argparse.ArgumentParser) -> None:
    cfg = load_config().engineering_defaults.directories
    parser.add_argument("--source", default=cfg.source_datasets, help="source folder (read-only)")
    parser.add_argument("--out", default=cfg.manifests, help="manifest output directory")
    parser.add_argument("--report", default=cfg.data_reports, help="report output directory")
    parser.add_argument("--config", default=None, help="config TOML (default configs/default.toml)")
    parser.add_argument(
        "--staple-tracks",
        default=",".join(DEFAULT_STAPLE_TRACKS),
        help="comma separated STAPLE tracks required by the project (default: en_pt)",
    )
    parser.add_argument("--no-profile", action="store_true", help="skip the SLAM/STAPLE profile")
    parser.add_argument("--no-sidecar", action="store_true", help="do not write the run sidecar")
    parser.add_argument(
        "--generated-at",
        default=None,
        help="fixed ISO timestamp for the sidecar (default: now, UTC)",
    )
    parser.add_argument("--quiet", action="store_true", help="no progress output")


def run_inventory_command(args: argparse.Namespace) -> int:
    """Implementation of ``python -m buildarticle.data inventory``."""
    started = time.perf_counter()
    config = load_config(args.config)
    config_hash = config.config_hash()
    source = Path(args.source)
    if not source.is_absolute():
        source = Path.cwd() / source
    if not source.is_dir():
        print(f"error: source folder not found: {source}", file=sys.stderr)
        return 1
    out_dir = Path(args.out)
    report_dir = Path(args.report)
    quiet = bool(args.quiet)

    def progress(message: str) -> None:
        if not quiet:
            print(f"  {message}", file=sys.stderr)

    inventory = build_inventory(
        source,
        config_hash=config_hash,
        source_label=_repo_relative(source),
        on_file=lambda rel: progress(f"scan {rel}"),
    )
    staple_tracks = [t for t in str(args.staple_tracks).split(",") if t]
    canonical = build_canonical_sources(
        inventory, slam_tracks=config.locked.split.language_tracks, staple_tracks=staple_tracks
    )
    outputs: dict[str, bytes] = {
        "source-inventory.json": dumps_json(inventory),
        "source-inventory.csv": inventory_csv(inventory, canonical),
        "canonical-sources.json": dumps_json(canonical),
    }
    profile = None
    if not args.no_profile:
        from buildarticle.data import sources

        profile = sources.build_profile(source, canonical, config=config, on_step=progress)
        outputs["source-profile.json"] = dumps_json(profile)
    from buildarticle.data import audit_report

    report_bytes = audit_report.render_audit_report(inventory, canonical, profile).encode("utf-8")
    for name, data in outputs.items():
        write_bytes_outside(out_dir / name, data, forbidden_root=source)
    write_bytes_outside(report_dir / "source-audit.md", report_bytes, forbidden_root=source)

    after = compute_tree_digest(source)
    unchanged = after == inventory.source_tree_sha256
    if not unchanged:
        print(
            f"ERROR: the source folder changed during the run "
            f"({inventory.source_tree_sha256} -> {after})",
            file=sys.stderr,
        )
    if not args.no_sidecar:
        commit, dirty = git_state(REPO_ROOT)
        generated = args.generated_at or datetime.now(UTC).isoformat(timespec="seconds")
        digests = {name: hashlib.sha256(data).hexdigest() for name, data in outputs.items()}
        digests["source-audit.md"] = hashlib.sha256(report_bytes).hexdigest()
        meta = RunMetadata(
            generated_at=generated,
            python_version=platform.python_version(),
            platform=platform.platform(),
            tool=TOOL_NAME,
            package_version=buildarticle.__version__,
            config_hash=config_hash,
            git_commit=commit,
            git_dirty=dirty,
            source_tree_sha256=inventory.source_tree_sha256,
            source_tree_sha256_after_run=after,
            source_tree_unchanged=unchanged,
            runtime_seconds=round(time.perf_counter() - started, 2),
            peak_working_set_bytes=peak_working_set_bytes(),
            arguments={
                k: _argument_label(v)
                for k, v in sorted(vars(args).items())
                if not k.startswith("_")
            },
            outputs_sha256=dict(sorted(digests.items())),
        )
        write_bytes_outside(
            out_dir / "source-inventory.run.json", dumps_json(meta), forbidden_root=source
        )
    t = inventory.totals
    progress(
        f"inventory: {t.files} files, {t.directories} dirs, {t.bytes} bytes, "
        f"{len(inventory.duplicate_groups)} duplicate group(s), "
        f"tree sha256 {inventory.source_tree_sha256}"
    )
    return 0 if unchanged else 3


def register_commands(registry: Registry) -> None:
    """Dispatcher hook (see :mod:`buildarticle.data.cli`)."""
    registry.add(
        Subcommand(
            name="inventory",
            help="Read-only forensic inventory of the source datasets folder (Gate A).",
            configure=_configure,
            run=run_inventory_command,
        )
    )
