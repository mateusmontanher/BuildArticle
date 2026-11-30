"""W6 - authoritative public history per trajectory and prefix-only snapshot access.

Layout (inside ``<run>/trajectories/<tid>/``)::

    meta.json      frozen trajectory metadata (eligible subjects, schedule/bank fingerprints)
    events.jsonl   one ``HistoricalEvent`` per line (canonical JSON), days ascending
    seal.json      SHA-256 manifest of the complete trajectory (written once, never rewritten)

Guarantees:

* exactly one lesson append per (trajectory, day); days are contiguous from 1;
* an append rewrites the file atomically (temp file + fsync + ``os.replace``), so a crash leaves
  either the old or the new complete file, never a torn lesson;
* re-appending an identical lesson is an idempotent no-op; a different lesson for an existing
  day raises ``LessonConflict``;
* ``t_seconds`` strictly increases over the whole trajectory and stays inside its lesson's day;
* after ``seal()`` no further append is accepted and ``verify_seal()`` detects any tampering;
* ``HistoryAccess.snapshot(day)`` exposes only events of days ``< day`` and returns the same
  immutable object (same ``snapshot_id``) to every caller.

This module is single-writer per trajectory directory (one engine process); in-process
concurrency is guarded by a lock per store object.
"""

from __future__ import annotations

import dataclasses
import hashlib
import json
import os
import threading
import time
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

from buildarticle.longitudinal.contracts import (
    CONTRACT_VERSION,
    SECONDS_PER_DAY,
    HistoricalEvent,
    HistorySnapshot,
    canonical_json,
    event_id,
    fingerprint,
    lesson_id,
    lesson_start_seconds,
)

STORE_VERSION = "lp-trajectory-store-v1"
SEAL_VERSION = "lp-trajectory-seal-v1"

AppendOutcome = Literal["APPENDED", "ALREADY_PRESENT"]


class IntegrityViolation(RuntimeError):
    """A persisted artifact contradicts an invariant of the longitudinal pilot."""


class LessonConflict(IntegrityViolation):
    """A second, different lesson was offered for an already completed (trajectory, day)."""


class TrajectorySealedError(IntegrityViolation):
    """The trajectory is sealed; it can no longer be modified."""


# --------------------------------------------------------------------------------------------
# Durable IO helpers (shared with the engine and the ledger)
# --------------------------------------------------------------------------------------------


def plain(value: object) -> Any:
    """Recursively convert dataclasses / mappings / tuples into JSON-ready builtins."""
    if dataclasses.is_dataclass(value) and not isinstance(value, type):
        return {f.name: plain(getattr(value, f.name)) for f in dataclasses.fields(value)}
    if isinstance(value, Mapping):
        return {str(k): plain(v) for k, v in value.items()}
    if isinstance(value, list | tuple):
        return [plain(v) for v in value]
    return value


def _replace_with_retry(src: Path, dst: Path, attempts: int = 20) -> None:
    # Windows: os.replace can fail transiently while another handle (AV scanner, reader) is open.
    for i in range(attempts):
        try:
            os.replace(src, dst)
            return
        except PermissionError:
            if i == attempts - 1:
                raise
            time.sleep(0.02 * (i + 1))


def atomic_write_text(path: Path, text: str) -> None:
    """Write ``text`` (UTF-8, ``\\n`` newlines) via temp file + fsync + ``os.replace``."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.{os.getpid()}.{threading.get_ident()}.tmp")
    with tmp.open("w", encoding="utf-8", newline="\n") as handle:
        handle.write(text)
        handle.flush()
        os.fsync(handle.fileno())
    _replace_with_retry(tmp, path)


def repair_torn_tail(path: Path) -> int:
    """Truncate an unterminated last line (crash mid-append). Returns the bytes removed."""
    if not path.exists():
        return 0
    data = path.read_bytes()
    if not data or data.endswith(b"\n"):
        return 0
    keep = data.rfind(b"\n") + 1
    with path.open("r+b") as handle:
        handle.truncate(keep)
        handle.flush()
        os.fsync(handle.fileno())
    return len(data) - keep


def append_line_durable(path: Path, line: str) -> None:
    """Append one JSONL line and fsync it (append-only logs)."""
    if "\n" in line or "\r" in line:
        raise ValueError("a JSONL line must not contain newlines")
    path.parent.mkdir(parents=True, exist_ok=True)
    repair_torn_tail(path)
    with path.open("ab") as handle:
        handle.write((line + "\n").encode("utf-8"))
        handle.flush()
        os.fsync(handle.fileno())


def read_jsonl(path: Path) -> tuple[list[dict[str, Any]], int]:
    """Parse a JSONL file; a torn (unterminated, unparsable) last line is ignored and its byte
    count returned. Any other malformed line raises ``IntegrityViolation``."""
    if not path.exists():
        return [], 0
    data = path.read_bytes()
    torn = 0
    if data and not data.endswith(b"\n"):
        keep = data.rfind(b"\n") + 1
        torn = len(data) - keep
        data = data[:keep]
    rows: list[dict[str, Any]] = []
    for n, raw in enumerate(data.decode("utf-8").split("\n"), start=1):
        if not raw:
            continue
        try:
            row = json.loads(raw)
        except json.JSONDecodeError as exc:
            raise IntegrityViolation(f"{path}: malformed line {n}: {exc}") from exc
        if not isinstance(row, dict):
            raise IntegrityViolation(f"{path}: line {n} is not an object")
        rows.append(row)
    return rows, torn


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


# --------------------------------------------------------------------------------------------
# Event (de)serialization
# --------------------------------------------------------------------------------------------

_EVENT_FIELDS = frozenset(f.name for f in dataclasses.fields(HistoricalEvent))


def event_to_dict(event: HistoricalEvent) -> dict[str, Any]:
    result: dict[str, Any] = plain(event)
    return result


def event_from_dict(data: Mapping[str, Any]) -> HistoricalEvent:
    if set(data) != _EVENT_FIELDS:
        raise IntegrityViolation(f"event fields mismatch: {sorted(set(data) ^ _EVENT_FIELDS)}")
    try:
        return HistoricalEvent(
            event_id=str(data["event_id"]),
            trajectory_id=str(data["trajectory_id"]),
            lesson_id=str(data["lesson_id"]),
            day=int(data["day"]),
            position=int(data["position"]),
            t_seconds=int(data["t_seconds"]),
            target_subject=str(data["target_subject"]),
            all_tags=tuple(str(t) for t in data["all_tags"]),
            exercise_id=str(data["exercise_id"]),
            y=None if data["y"] is None else int(data["y"]),
            outcome_status=data["outcome_status"],
            duration_s=float(data["duration_s"]),
            duration_kind=data["duration_kind"],
        )
    except (ValueError, TypeError) as exc:
        raise IntegrityViolation(f"invalid event: {exc}") from exc


def event_line(event: HistoricalEvent) -> str:
    return canonical_json(event_to_dict(event))


# --------------------------------------------------------------------------------------------
# Trajectory metadata
# --------------------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class TrajectoryMeta:
    trajectory_id: str
    profile_id: str
    n_days: int
    eligible_subject_ids: tuple[str, ...]
    """Frozen eligible subject list (sorted, unique) shared by every snapshot."""
    schedule_fingerprint: str
    """Fingerprint of this trajectory's exogenous lesson plans."""
    bank_fingerprint: str
    corrector_version: str
    contract_version: str = CONTRACT_VERSION
    store_version: str = STORE_VERSION

    def __post_init__(self) -> None:
        if list(self.eligible_subject_ids) != sorted(set(self.eligible_subject_ids)):
            raise ValueError("eligible subjects must be sorted and unique")
        if not self.eligible_subject_ids:
            raise ValueError("eligible subject list is empty")
        if self.n_days < 1:
            raise ValueError("n_days must be >= 1")

    def to_dict(self) -> dict[str, Any]:
        result: dict[str, Any] = plain(self)
        return result

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> TrajectoryMeta:
        return cls(
            trajectory_id=str(data["trajectory_id"]),
            profile_id=str(data["profile_id"]),
            n_days=int(data["n_days"]),
            eligible_subject_ids=tuple(str(s) for s in data["eligible_subject_ids"]),
            schedule_fingerprint=str(data["schedule_fingerprint"]),
            bank_fingerprint=str(data["bank_fingerprint"]),
            corrector_version=str(data["corrector_version"]),
            contract_version=str(data["contract_version"]),
            store_version=str(data["store_version"]),
        )


# --------------------------------------------------------------------------------------------
# Validation
# --------------------------------------------------------------------------------------------


def validate_events(meta: TrajectoryMeta, events: Sequence[HistoricalEvent]) -> None:
    """Raise ``IntegrityViolation`` unless ``events`` is a well-formed trajectory prefix."""
    tid = meta.trajectory_id
    eligible = set(meta.eligible_subject_ids)
    prev_t: int | None = None
    prev_day = 0
    prev_pos: int | None = None
    for e in events:
        if e.trajectory_id != tid:
            raise IntegrityViolation(f"foreign trajectory event {e.event_id}")
        if e.day == prev_day + 1:
            prev_day, prev_pos = e.day, None
        elif e.day != prev_day:
            raise IntegrityViolation(f"non-contiguous day {e.day} after day {prev_day}")
        if e.day > meta.n_days:
            raise IntegrityViolation(f"day {e.day} beyond planned {meta.n_days}")
        if prev_pos is not None and e.position <= prev_pos:
            raise IntegrityViolation(f"positions not strictly increasing in day {e.day}")
        prev_pos = e.position
        expected_lesson = lesson_id(tid, e.day)
        if e.lesson_id != expected_lesson:
            raise IntegrityViolation(f"lesson id {e.lesson_id} != {expected_lesson}")
        if e.event_id != event_id(expected_lesson, e.position):
            raise IntegrityViolation(f"event id {e.event_id} inconsistent")
        if e.target_subject not in eligible:
            raise IntegrityViolation(f"target subject {e.target_subject} not eligible")
        if list(e.all_tags) != sorted(set(e.all_tags)) or not set(e.all_tags) <= eligible:
            # public events carry ONLY eligible subject tags, sorted and unique
            raise IntegrityViolation(f"{e.event_id}: all_tags must be sorted eligible subjects")
        if not lesson_start_seconds(e.day) <= e.t_seconds < e.day * SECONDS_PER_DAY:
            raise IntegrityViolation(f"t_seconds of {e.event_id} outside its lesson day")
        if prev_t is not None and e.t_seconds <= prev_t:
            raise IntegrityViolation(f"t_seconds not strictly increasing at {e.event_id}")
        prev_t = e.t_seconds


# --------------------------------------------------------------------------------------------
# Store
# --------------------------------------------------------------------------------------------


class TrajectoryStore:
    """Append-only, lesson-atomic public history of one trajectory."""

    META = "meta.json"
    EVENTS = "events.jsonl"
    SEAL = "seal.json"

    def __init__(self, directory: Path, meta: TrajectoryMeta) -> None:
        self._dir = directory
        self._meta = meta
        self._lock = threading.RLock()
        self._events: tuple[HistoricalEvent, ...] = ()
        self._by_day: dict[int, tuple[HistoricalEvent, ...]] = {}
        self._reload()

    # -- construction -------------------------------------------------------------------

    @classmethod
    def create(cls, directory: Path, meta: TrajectoryMeta) -> TrajectoryStore:
        """Create the store, or reopen it after checking the frozen metadata is unchanged."""
        meta_path = directory / cls.META
        if meta_path.exists():
            existing = TrajectoryMeta.from_dict(json.loads(meta_path.read_text("utf-8")))
            if existing != meta:
                diff = [k for k, v in existing.to_dict().items() if meta.to_dict().get(k) != v]
                raise IntegrityViolation(f"trajectory metadata changed on resume: {diff}")
        else:
            atomic_write_text(meta_path, canonical_json(meta.to_dict()))
        return cls(directory, meta)

    @classmethod
    def open(cls, directory: Path) -> TrajectoryStore:
        meta_path = directory / cls.META
        if not meta_path.exists():
            raise FileNotFoundError(f"no trajectory at {directory}")
        return cls(directory, TrajectoryMeta.from_dict(json.loads(meta_path.read_text("utf-8"))))

    # -- reading ------------------------------------------------------------------------

    def _read_disk(self) -> tuple[HistoricalEvent, ...]:
        path = self._dir / self.EVENTS
        if not path.exists():
            return ()
        rows, torn = read_jsonl(path)
        if torn:
            # Appends are whole-file atomic replacements: a torn line is never legitimate.
            raise IntegrityViolation(f"{path}: unterminated trailing line")
        events = tuple(event_from_dict(r) for r in rows)
        validate_events(self._meta, events)
        return events

    def _reload(self) -> None:
        with self._lock:
            self._events = self._read_disk()
            by_day: dict[int, list[HistoricalEvent]] = {}
            for e in self._events:
                by_day.setdefault(e.day, []).append(e)
            self._by_day = {d: tuple(v) for d, v in by_day.items()}

    @property
    def directory(self) -> Path:
        return self._dir

    @property
    def meta(self) -> TrajectoryMeta:
        return self._meta

    @property
    def trajectory_id(self) -> str:
        return self._meta.trajectory_id

    def events(self) -> tuple[HistoricalEvent, ...]:
        with self._lock:
            return self._events

    def completed_days(self) -> int:
        with self._lock:
            return max(self._by_day, default=0)

    def lesson_events(self, day: int) -> tuple[HistoricalEvent, ...]:
        with self._lock:
            if day not in self._by_day:
                raise KeyError(f"{self.trajectory_id}: day {day} not completed")
            return self._by_day[day]

    def prefix(self, day: int) -> tuple[HistoricalEvent, ...]:
        """Events of days strictly before ``day``; the prefix must be complete."""
        with self._lock:
            if day - 1 > self.completed_days():
                raise IntegrityViolation(
                    f"{self.trajectory_id}: prefix before day {day} incomplete "
                    f"(completed {self.completed_days()})"
                )
            return tuple(e for e in self._events if e.day < day)

    # -- writing ------------------------------------------------------------------------

    def append_lesson(self, day: int, events: Sequence[HistoricalEvent]) -> AppendOutcome:
        """Append the complete lesson of ``day`` exactly once (atomic, idempotent)."""
        new = tuple(events)
        if not new:
            raise ValueError("a lesson has at least one event")
        if any(e.day != day for e in new):
            raise IntegrityViolation("lesson events belong to another day")
        with self._lock:
            if self.is_sealed():
                raise TrajectorySealedError(f"{self.trajectory_id} is sealed")
            self._reload()  # authoritative state is the file, not the cache
            if day in self._by_day:
                if self._by_day[day] == new:
                    return "ALREADY_PRESENT"
                raise LessonConflict(f"{self.trajectory_id}: day {day} already has a lesson")
            if day != self.completed_days() + 1:
                raise IntegrityViolation(
                    f"{self.trajectory_id}: day {day} is not next "
                    f"(completed {self.completed_days()})"
                )
            combined = self._events + new
            validate_events(self._meta, combined)
            path = self._dir / self.EVENTS
            old = path.read_text("utf-8") if path.exists() else ""
            atomic_write_text(path, old + "".join(event_line(e) + "\n" for e in new))
            self._reload()
            return "APPENDED"

    # -- sealing ------------------------------------------------------------------------

    def is_sealed(self) -> bool:
        return (self._dir / self.SEAL).exists()

    def seal_document(self) -> dict[str, Any]:
        with self._lock:
            lessons = [
                {
                    "day": d,
                    "lesson_id": lesson_id(self.trajectory_id, d),
                    "n_events": len(evts),
                    "sha256": fingerprint([event_to_dict(e) for e in evts]),
                }
                for d, evts in sorted(self._by_day.items())
            ]
            body: dict[str, Any] = {
                "seal_version": SEAL_VERSION,
                "contract": CONTRACT_VERSION,
                "trajectory_id": self.trajectory_id,
                "n_days": self.completed_days(),
                "n_events": len(self._events),
                "meta_sha256": sha256_file(self._dir / self.META),
                "events_sha256": sha256_file(self._dir / self.EVENTS),
                "lessons": lessons,
            }
            return {**body, "seal_id": fingerprint(body)}

    def seal(self) -> dict[str, Any]:
        """Seal the complete trajectory (idempotent; requires all planned days)."""
        with self._lock:
            if self.is_sealed():
                return self.verify_seal()
            self._reload()
            if self.completed_days() != self._meta.n_days:
                raise IntegrityViolation(
                    f"{self.trajectory_id}: cannot seal {self.completed_days()}/"
                    f"{self._meta.n_days} days"
                )
            doc = self.seal_document()
            atomic_write_text(self._dir / self.SEAL, canonical_json(doc))
            return doc

    def verify_seal(self) -> dict[str, Any]:
        with self._lock:
            path = self._dir / self.SEAL
            if not path.exists():
                raise IntegrityViolation(f"{self.trajectory_id} is not sealed")
            stored = json.loads(path.read_text("utf-8"))
            self._reload()
            current = self.seal_document()
            if stored != current:
                raise IntegrityViolation(f"{self.trajectory_id}: seal does not match content")
            result: dict[str, Any] = stored
            return result


# --------------------------------------------------------------------------------------------
# Prefix access
# --------------------------------------------------------------------------------------------


class HistoryAccess:
    """The only path through which predictors obtain history: immutable day-prefix snapshots.

    ``require_seal=True`` (decoupled replay) verifies the trajectory seal first.
    ``require_seal=False`` is used by the interleaved live mode, where the prefix grows.
    """

    def __init__(self, store: TrajectoryStore, *, require_seal: bool = True) -> None:
        if require_seal:
            store.verify_seal()
        self._store = store
        self._lock = threading.Lock()
        self._cache: dict[int, HistorySnapshot] = {}

    @property
    def trajectory_id(self) -> str:
        return self._store.trajectory_id

    @property
    def meta(self) -> TrajectoryMeta:
        return self._store.meta

    def snapshot(self, day: int) -> HistorySnapshot:
        if not 1 <= day <= self._store.meta.n_days:
            raise ValueError(f"day {day} outside 1..{self._store.meta.n_days}")
        with self._lock:
            cached = self._cache.get(day)
            if cached is not None:
                return cached
            snap = HistorySnapshot(
                trajectory_id=self._store.trajectory_id,
                as_of_day=day,
                prediction_t_seconds=lesson_start_seconds(day),
                eligible_subject_ids=self._store.meta.eligible_subject_ids,
                events=self._store.prefix(day),
            )
            self._cache[day] = snap
            return snap


def snapshot_ids(access: HistoryAccess, days: Iterable[int]) -> dict[int, str]:
    return {d: access.snapshot(d).snapshot_id for d in days}
