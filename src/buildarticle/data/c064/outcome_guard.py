"""Single path guard against row-level outcome material for every post-G1 C0.6.4 stage.

Researcher Gate 1 of G5.2-R (2026-11-26) approved a code guard so that no C0.6.4 stage can read
the M1 row-level outcome files. M1 decoded ``y_exercise`` for EVERY student and provider
partition and stored it row-level under two trees (``docs/slam-processing.md``):

* ``data/interim/slam/exercises``  (parsed exercises, one file per track)
* ``data/processed/slam/events``   (assembled StudentEvent files, one per track)

:func:`guard_c064_path` refuses any path inside those trees and any path carrying one of the G5
forbidden markers (G1 outcome file, G1 validation/test event files). It is wired into
:func:`buildarticle.data.c064.g5.access.guard_path`, so G5, G5.1-R, G5.1-R.1 and G5.2-R (all of
which open data through that access layer) are covered. The G1 training-student events file
``data/processed/m1_1_c064_g1/slam/events/slam_events_train.csv.gz`` is NOT blocked: matching is
by whole path segments, and its ``slam/events`` sits under ``m1_1_c064_g1``, not under
``data/processed``.

G5.2-R residual remediation (researcher authorisation 2026-11-27, risks R2/R3) extends this
module with three layers, all APPLICATION-LEVEL (bypassable by code that does not use them, by a
shell or by a human; no filesystem permission is changed):

1. a deny-by-default :data:`REGISTRY` of every outcome-bearing source found in the repository
   (raw SLAM files and ``.key`` files, the C0 identity SQLite stores, C0.5.x cohorts, row-level
   report CSVs and review bundles, the C0.6.3 presence bundle and its unpacked copies, M1
   aggregate label statistics). :func:`guard_c064_path` refuses all of them;
2. explicitly authorised METADATA projections (:func:`file_fingerprint`,
   :func:`open_identity_metadata`, :func:`zip_member_names`, :func:`zip_csv_header`,
   :func:`zip_csv_project`) that expose sizes, hashes, schemas, headers and identifier columns
   but refuse outcome columns (SQLite authorizer / column denylist);
3. an opt-in runtime audit hook (:func:`outcome_audit`) that refuses ``open`` and
   ``sqlite3.connect`` of any registered source inside the ``with`` block, whatever library
   performs the call.

Historical stages (M1, C0-C0.6.3, C0.6.4 G0 census and G1 materialisation) read raw SLAM files
and the identity store by design; the guard is NOT wired into them, so their reproduction is
unchanged. Matching rules: the path is made absolute against the repository root when relative
(against the working directory inside the audit hook), normalised (``..`` collapsed, both
separators accepted) and compared case-insensitively.
"""

from __future__ import annotations

import contextlib
import csv
import fnmatch
import hashlib
import io
import os
import sqlite3
import sys
import threading
import zipfile
from collections.abc import Callable, Iterable, Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal
from urllib.parse import unquote

ROOT = Path(__file__).resolve().parents[4]

# Row-level M1 outcome trees (repository-relative, POSIX, lower case).
M1_OUTCOME_TREES: tuple[str, ...] = (
    "data/interim/slam/exercises",
    "data/processed/slam/events",
)
# Must stay a superset of buildarticle.data.c064.g5.access.FORBIDDEN_FILES (pinned by a test).
G5_FORBIDDEN_MARKERS: tuple[str, ...] = ("outcomes", "slam_events_validation", "slam_events_test")

# Column names that carry (or may carry) student outcomes. Metadata projections refuse them.
OUTCOME_COLUMN_MARKERS: tuple[str, ...] = (
    "outcome",
    "y_exercise",
    "y_error",
    "label",
    "correct",
    "response",
)

Kind = Literal["file", "tree", "basename_glob"]


@dataclass(frozen=True, slots=True)
class OutcomeSource:
    """One registered outcome-bearing source.

    ``pattern`` is a repository-relative POSIX path (``file``/``tree``, matched as a whole-segment
    suffix/infix of the normalised path) or a basename glob (``basename_glob``). Matching is
    case-insensitive.
    """

    source_id: str
    kind: Kind
    pattern: str
    outcome_fields: tuple[str, ...]
    granularity: Literal["row_level", "aggregate"]
    coverage: str


REGISTRY: tuple[OutcomeSource, ...] = (
    OutcomeSource(
        "g6_restricted", "tree", "data/processed/m1_1_c064_g6/restricted",
        ("token labels", "reference", "student identifier"), "row_level",
        "G6 project-training outcomes only",
    ),
    OutcomeSource(
        "m1_exercises_tree", "tree", M1_OUTCOME_TREES[0], ("y_exercise", "token labels"),
        "row_level", "all project splits x all provider partitions, all tracks (E1)",
    ),
    OutcomeSource(
        "m1_events_tree", "tree", M1_OUTCOME_TREES[1], ("y_exercise", "response"),
        "row_level", "all project splits x all provider partitions, all tracks (E1)",
    ),
    OutcomeSource(
        "m1_label_stats_tree", "tree", "data/interim/slam/stats", ("partitions.*.token_labels",),
        "aggregate", "per provider partition, pooled over all users (E2/E3-like)",
    ),
    OutcomeSource(
        "key_files", "basename_glob", "*.key", ("token label (second column)",),
        "row_level", "provider dev/test labels of all users (all project splits)",
    ),
    OutcomeSource(
        "slam_raw_files", "basename_glob", "*.slam.*", ("token label (last column, train)",),
        "row_level",
        "all users of every track; train inline labels, dev/test unlabeled inputs of held-out "
        "and training students",
    ),
    OutcomeSource(
        "c0_identity_db", "basename_glob", "identity*.sqlite3*", ("source_item_map.outcome",),
        "row_level", "all project splits x all provider partitions, all tracks (E5)",
    ),
    OutcomeSource(
        "c0_metrics_aggregate", "basename_glob", "metrics-v1.json",
        ("metrics.*.outcome_counts",), "aggregate", "pooled over students and partitions (E5)",
    ),
    OutcomeSource(
        "c0_metrics_manifest", "file", "data/manifests/m1_1_c0_metrics.json",
        ("metrics.*.outcome_counts",), "aggregate", "pooled over students and partitions (E5)",
    ),
    OutcomeSource(
        "g1_train_outcomes", "file",
        "data/processed/m1_1_c064_g1/slam/outcomes/slam_train_outcomes.csv.gz", ("Y_error",),
        "row_level", "project train x provider train/dev/test (E12)",
    ),
    OutcomeSource(
        "g1_validation_events", "basename_glob", "slam_events_validation*",
        ("(no outcome column; held-out rows)",), "row_level", "project validation students",
    ),
    OutcomeSource(
        "g1_test_events", "basename_glob", "slam_events_test*",
        ("(no outcome column; held-out rows)",), "row_level", "project test students",
    ),
    OutcomeSource(
        "c05_frozen_sample", "file", "data/processed/m1_1_c0_5/frozen-sample.json",
        ("events[].y_exercise",), "row_level", "project train x provider train (E6)",
    ),
    OutcomeSource(
        "c051_cohort", "file", "data/processed/m1_1_c051/cohort.json",
        ("events[].y_exercise",), "row_level", "project train x provider train (E7)",
    ),
    OutcomeSource(
        "c052_cohort", "file", "data/processed/m1_1_c052/cohort.json",
        ("events[].y_exercise",), "row_level", "project train x provider train (E8)",
    ),
    OutcomeSource(
        "micro_pilot_events_report", "file", "data/reports/m1_1_micro_pilot_events.csv",
        ("y_exercise",), "row_level", "project train x provider train (E6)",
    ),
    OutcomeSource(
        "c051_events_report", "file", "data/reports/m1_1_c051_new_students_events.csv",
        ("y_exercise",), "row_level", "project train x provider train (E7)",
    ),
    OutcomeSource(
        "c052_review_bundle", "file", "data/reports/m1_1_c052_REVIEW_BUNDLE.zip",
        ("slam_events.csv:y_exercise_descriptive_only",), "row_level",
        "project train x provider train (E8)",
    ),
    OutcomeSource(
        "c053_review_bundle", "file", "data/reports/m1_1_c053_REVIEW_BUNDLE.zip",
        ("slam_events.csv:y_exercise_descriptive_only",), "row_level",
        "project train x provider train (E9)",
    ),
    OutcomeSource(
        "c063_presence_bundle", "file", "data/reports/m1_1_c063_PRESENCE_REVIEW_BUNDLE.zip",
        ("analysis/operational_projection_demo.csv:observed_outcome",), "row_level",
        "34 events of 5 students (E10; split per residual investigation)",
    ),
    OutcomeSource(
        "c063_projection_demo", "basename_glob", "operational_projection_demo.csv",
        ("observed_outcome",), "row_level",
        "unpacked copies of the C0.6.3 slice (bundle_src, zip_check)",
    ),
)  # fmt: skip
REGISTRY_BY_ID: dict[str, OutcomeSource] = {s.source_id: s for s in REGISTRY}
# Directories walked by :func:`registered_files` (basename globs are matched only below these).
SEARCH_ROOTS: tuple[str, ...] = ("datasets", "data")


class OutcomeAccessViolation(PermissionError):
    """A C0.6.4 stage tried to open row-level outcome material."""


def normalise(path: str | os.PathLike[str], root: Path = ROOT) -> str:
    """Absolute, ``..``-collapsed, forward-slash, lower-case form of ``path``."""
    text = os.fspath(path).replace("\\", "/")
    p = Path(text)
    if not p.is_absolute():
        p = root / p
    return os.path.normpath(str(p)).replace("\\", "/").lower()


def _probe(path: str | os.PathLike[str], root: Path) -> str:
    return "/" + normalise(path, root).strip("/") + "/"


def m1_tree_of(path: str | os.PathLike[str], root: Path = ROOT) -> str | None:
    """The M1 outcome tree ``path`` lies in (segment-bounded match), or ``None``."""
    probe = _probe(path, root)
    for tree in M1_OUTCOME_TREES:
        if "/" + tree + "/" in probe:
            return tree
    return None


def source(source_id: str) -> OutcomeSource:
    """The registered source with this id (KeyError when unknown)."""
    return REGISTRY_BY_ID[source_id]


def _matches(src: OutcomeSource, probe: str) -> bool:
    pattern = src.pattern.lower()
    if src.kind == "tree":
        return "/" + pattern + "/" in probe
    if src.kind == "file":
        return probe.endswith("/" + pattern + "/")
    return fnmatch.fnmatchcase(probe.rstrip("/").rsplit("/", 1)[-1], pattern)


def registered_source_of(path: str | os.PathLike[str], root: Path = ROOT) -> OutcomeSource | None:
    """The first registered outcome-bearing source ``path`` belongs to, or ``None``."""
    probe = _probe(path, root)
    return next((s for s in REGISTRY if _matches(s, probe)), None)


def violation_of(path: str | os.PathLike[str], root: Path = ROOT) -> str | None:
    """Why a post-G1 stage may not open ``path`` (``None`` when it may)."""
    tree = m1_tree_of(path, root)
    if tree is not None:
        return f"M1 row-level outcome files ({tree})"
    src = registered_source_of(path, root)
    if src is not None:
        return f"registered outcome source {src.source_id!r}"
    low = normalise(path, root)
    marker = next((m for m in G5_FORBIDDEN_MARKERS if m in low), None)
    if marker is not None:
        return f"marker {marker!r}"
    return None


def guard_c064_path(path: str | os.PathLike[str], root: Path = ROOT) -> Path:
    """Return ``Path(path)`` unchanged, or raise :class:`OutcomeAccessViolation`."""
    reason = violation_of(path, root)
    if reason is not None:
        raise OutcomeAccessViolation(f"C0.6.4 may not open {Path(os.fspath(path)).name}: {reason}")
    return Path(os.fspath(path))


def registered_files(root: Path = ROOT) -> list[tuple[OutcomeSource, Path]]:
    """Every file on disk under :data:`SEARCH_ROOTS` that belongs to a registered source."""
    out: list[tuple[OutcomeSource, Path]] = []
    for top in SEARCH_ROOTS:
        base = root / top
        if not base.is_dir():
            continue
        for dirpath, dirnames, filenames in os.walk(base):
            dirnames.sort()
            for name in sorted(filenames):
                p = Path(dirpath) / name
                src = registered_source_of(p, root)
                if src is not None:
                    out.append((src, p))
    return out


# --------------------------------------------------------------- authorised metadata projections
def is_outcome_column(name: str) -> bool:
    low = name.lower()
    return any(m in low for m in OUTCOME_COLUMN_MARKERS)


def file_fingerprint(path: Path) -> tuple[int, str]:
    """(size, sha256) of the whole file; bytes are hashed, never decoded."""
    d = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 22), b""):
            d.update(chunk)
    return path.stat().st_size, d.hexdigest()


Authorizer = Callable[[int, str | None, str | None, str | None, str | None], int]


def _metadata_authorizer(denied: frozenset[tuple[str, str]]) -> Authorizer:
    def authorizer(
        action: int, arg1: str | None, arg2: str | None, _db: str | None, _src: str | None
    ) -> int:
        if (
            action == sqlite3.SQLITE_READ
            and arg1 is not None
            and arg2 is not None
            and ((arg1.lower(), arg2.lower()) in denied or is_outcome_column(arg2))
        ):
            return sqlite3.SQLITE_DENY
        if action in (sqlite3.SQLITE_INSERT, sqlite3.SQLITE_UPDATE, sqlite3.SQLITE_DELETE):
            return sqlite3.SQLITE_DENY
        return sqlite3.SQLITE_OK

    return authorizer


IDENTITY_DENIED_COLUMNS: frozenset[tuple[str, str]] = frozenset({("source_item_map", "outcome")})


def open_identity_metadata(
    path: Path, denied: frozenset[tuple[str, str]] = IDENTITY_DENIED_COLUMNS
) -> sqlite3.Connection:
    """Read-only (``mode=ro``) connection whose authorizer refuses every outcome column.

    Schema (``sqlite_master``, ``PRAGMA table_info``), ``COUNT(*)`` and identifier columns stay
    readable; ``SELECT outcome`` (or any column named like an outcome/label) fails with
    ``sqlite3.DatabaseError: not authorized``. Writes are refused as well.
    """
    if not path.is_file():
        raise FileNotFoundError(path)
    cx = sqlite3.connect("file:" + path.as_posix() + "?mode=ro", uri=True)
    cx.set_authorizer(_metadata_authorizer(denied))
    return cx


def zip_member_names(path: Path) -> list[str]:
    with zipfile.ZipFile(path) as z:
        return z.namelist()


def _csv_reader(z: zipfile.ZipFile, member: str) -> Iterator[list[str]]:
    with z.open(member) as raw:
        yield from csv.reader(io.TextIOWrapper(raw, encoding="utf-8", newline=""))


def zip_csv_header(path: Path, member: str) -> list[str]:
    """Header row of a CSV member (names only)."""
    with zipfile.ZipFile(path) as z:
        return next(_csv_reader(z, member), [])


def zip_csv_project(path: Path, member: str, columns: Iterable[str]) -> list[tuple[str, ...]]:
    """Rows of a CSV member projected on ``columns``; outcome-like columns are refused.

    Every other column is dropped immediately while parsing and never returned.
    """
    cols = tuple(columns)
    bad = [c for c in cols if is_outcome_column(c)]
    if bad:
        raise OutcomeAccessViolation(f"projection may not include outcome columns: {bad}")
    with zipfile.ZipFile(path) as z:
        rows = _csv_reader(z, member)
        header = next(rows)
        idx = [header.index(c) for c in cols]
        return [tuple(r[i] for i in idx) for r in rows if r]


# -------------------------------------------------------------------------- runtime audit hook
class _HookState:
    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.installed = False
        self.depth = 0
        self.refused: list[str] = []


_STATE = _HookState()


def _sqlite_target(database: str) -> str:
    if not database.lower().startswith("file:"):
        return database
    text = unquote(database[5:].split("?", 1)[0])
    if text.startswith("///"):
        text = text[2:]
    if len(text) > 3 and text[0] == "/" and text[2] == ":":  # /C:/... (Windows URI form)
        text = text[1:]
    return text


def _path_arg(event: str, args: tuple[Any, ...]) -> str | None:
    if not args:
        return None
    raw = args[0]
    if raw is None or isinstance(raw, int):
        return None
    try:
        text = os.fsdecode(raw)
    except TypeError:
        return None
    if event == "sqlite3.connect":
        text = _sqlite_target(text)
    if not text or text == ":memory:":
        return None
    return text


def _audit_hook(event: str, args: tuple[Any, ...]) -> None:
    if _STATE.depth == 0 or event not in ("open", "sqlite3.connect"):
        return
    text = _path_arg(event, args)
    if text is None:
        return
    if event == "open" and getattr(_G6_OPEN, "path", None) == normalise(text):
        # Single, read-only, exact-path G6 opener below. Other threads and paths remain guarded.
        mode = args[1] if len(args) > 1 else None
        if mode == "r":
            return
    if event == "sqlite3.connect" and getattr(_G6_OPEN, "store", None) == normalise(text):
        return
    reason = violation_of(text, Path(os.getcwd()))
    if reason is not None:
        _STATE.refused.append(f"{event}:{Path(text).name}")
        raise OutcomeAccessViolation(
            f"outcome audit hook refused {event} of {Path(text).name}: {reason}"
        )


_G6_OPEN = threading.local()


@contextlib.contextmanager
def _g6_source_open(path: Path) -> Iterator[Any]:
    """G6-only read of a fixed provider file; application-level, not OS isolation.

    The caller must enforce event/student authorization before decoding outcomes. This
    private grant is thread-local, limited to the open operation, and does not modify
    normal guard decisions or the audit policy for any other file.
    """
    allowed = {
        (ROOT / "datasets" / f"en_es.slam.20190204.{part}{suffix}").resolve()
        for part in ("train", "dev", "test")
        for suffix in (("",) if part == "train" else ("", ".key"))
    }
    resolved = path.resolve()
    if resolved not in allowed:
        raise OutcomeAccessViolation("G6 source is not an approved provider file")
    if getattr(_G6_OPEN, "path", None) is not None:
        raise OutcomeAccessViolation("nested G6 source grant")
    _G6_OPEN.path = normalise(resolved)
    try:
        handle = resolved.open("rb")
    finally:
        _G6_OPEN.path = None
    try:
        yield handle
    finally:
        handle.close()


@contextlib.contextmanager
def _g6_store_connection(path: Path) -> Iterator[sqlite3.Connection]:
    """Open only the G6 training projection in SQLite read-only mode."""
    expected = (ROOT / "data/processed/m1_1_c064_g6/restricted/train_tokens_v1.sqlite3").resolve()
    if path.resolve() != expected or getattr(_G6_OPEN, "store", None) is not None:
        raise OutcomeAccessViolation("G6 store is not the approved training projection")
    _G6_OPEN.store = normalise(expected)
    try:
        cx = sqlite3.connect(expected.as_uri() + "?mode=ro", uri=True)
    finally:
        _G6_OPEN.store = None
    try:
        yield cx
    finally:
        cx.close()


def install_audit_hook() -> None:
    """Install the process-global hook once (audit hooks cannot be removed)."""
    with _STATE.lock:
        if not _STATE.installed:
            sys.addaudithook(_audit_hook)
            _STATE.installed = True


def audit_active() -> bool:
    return _STATE.depth > 0


def refused_events() -> tuple[str, ...]:
    """File names (never contents) refused by the hook so far in this process."""
    return tuple(_STATE.refused)


@contextlib.contextmanager
def outcome_audit() -> Iterator[None]:
    """Refuse ``open``/``sqlite3.connect`` of any guarded path while the block runs.

    The hook is process-global and permanent once installed; it is inert outside the block
    (depth counter, so nesting is allowed). It sees calls from every thread of the process but
    not from subprocesses, ``ctypes``/C extensions that bypass CPython's audit events, or other
    processes; it is a tripwire, not isolation.
    """
    install_audit_hook()
    with _STATE.lock:
        _STATE.depth += 1
    try:
        yield
    finally:
        with _STATE.lock:
            _STATE.depth -= 1
