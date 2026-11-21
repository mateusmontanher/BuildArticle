"""Deterministic, leakage-safe, student-disjoint train/validation/test split (M1).

What this module guarantees
---------------------------
* **Unit = student**, grouped by ``group_key`` (a salted re-hash of the sha256 ``user_key`` of the
  raw user id), so a raw user id that appears in several language tracks lands in ONE split.
* The assignment is a pure function of ``(seed, fractions, tracks)`` and of the triples
  ``(student_ref, track, group_key)``. Nothing else reaches :func:`assign_splits`: no label, no
  outcome, no history length, no day, no performance statistic (the type :class:`StudentKey`
  has exactly those three fields and a test pins that).
* Algorithm ``hash-largest-remainder`` v1 (ADR-0014, ``docs/splits.md``):

  1. each group gets a *primary stratum*: the first track, in configuration order, in which the
     group has a student row;
  2. inside a stratum, groups are ordered by ``sha256("{seed}|{salt}|{group_key}")`` (hex,
     ascending; ties, which cannot happen for distinct keys, by ``group_key``);
  3. the stratum quotas come from the largest-remainder (Hamilton) method in exact rational
     arithmetic (``fractions.Fraction``; ties between remainders go to train, validation, test
     in that order), so the counts are exact and add up to the stratum size;
  4. the first ``q_train`` groups of the order go to train, the next ``q_validation`` to
     validation, the rest to test.

* Stability: the result is independent of the input order and bit-for-bit reproducible (only
  :mod:`hashlib` and exact integer/rational arithmetic; no ``hash()``, no :mod:`random`). It
  depends on the complete set of groups of each stratum (the quotas depend on the stratum size),
  so adding students can move a few groups that sit near a boundary; a split is therefore tied
  to its inputs (``input_keys_sha256``, ``source_tree_sha256``) and is **frozen** once generated.
* The manifest records the digests that bind the split to its inputs; the validator recomputes
  everything from the tracked CSV alone.

Standard library plus pydantic only.
"""

from __future__ import annotations

import csv
import gzip
import hashlib
import io
import json
import math
import os
import re
import statistics
from collections import Counter, defaultdict
from collections.abc import Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass, field
from fractions import Fraction
from pathlib import Path
from typing import IO, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from buildarticle.config.schema import ProjectConfig

TOOL_NAME = "buildarticle.data.splits"
SPLIT_NAMES: tuple[str, ...] = ("train", "validation", "test")
ALGORITHM_ID = "hash-largest-remainder"
ALGORITHM_VERSION = 1
HASH_SALT = "buildarticle.split.v1"
GROUP_KEY_SALT = "buildarticle.split.group.v1"
STUDENT_REF_SALT = "buildarticle.split.student.v1"
GROUP_KEY_LENGTH = 32
DEFAULT_SPLIT_VERSION = "v1"
CSV_COLUMNS: tuple[str, ...] = (
    "student_ref",
    "track",
    "group_key",
    "split",
    "history_complete",
    "n_exercises",
)

GROUP_POLICY = (
    "Grouping key = group_key = sha256(GROUP_KEY_SALT | user_key)[:32]; user_key is the sha256 of "
    "the raw user id alone, so an id shared by several tracks has one group_key and lands in one "
    "split. This is the conservative policy: whether two tracks' identical raw ids are the same "
    "person is unknown. The per-track student rows are kept. A group is allocated once, in its "
    "primary stratum (first track in configuration order); its rows in the other tracks follow it."
)
OFFICIAL_SPLIT_NOTE = (
    "The official SLAM 2018 train/dev/test files are TEMPORAL slices of the SAME users (the "
    "earliest days in train, later days in dev, the latest in test). This project's split is by "
    "student (spec 6, 11.2) and is NOT equivalent to the official one: the official test "
    "partition is not a held-out test for students of this project's train split, and the "
    "official partition stays only as per-event metadata."
)
FREEZE_NOTE = (
    "The split is frozen once generated. Any change (new inputs such as the missing es_en train "
    "file, a different seed or fractions) requires a new split version and an ADR; never re-draw "
    "after looking at results."
)
PRIVACY_NOTE = (
    "No raw user id, no user_key and no student_id is written to any tracked file (the project "
    "student_id is a REVERSIBLE re-encoding of the raw pseudonymous user id, ADR-0011). The CSV "
    "identifies a student by student_ref = sha256(STUDENT_REF_SALT | student_id)[:32] and a "
    "person by group_key; both are salted hashes. split_of(student_id) hashes the id, so no "
    "private table is needed to join the split to events."
)

_HEX64 = re.compile(r"^[0-9a-f]{64}$")
_TOKEN = re.compile(r"^[^\s,\"'|]+$")


class SplitInputError(ValueError):
    """The inputs of the split are inconsistent (never silently repaired)."""


class UnknownStudentError(KeyError):
    """A student id is not part of the frozen split."""


class _Model(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


# ------------------------------------------------------------------------ parameters


class SplitParameters(_Model):
    """Everything the assignment may depend on besides the keys: seed, fractions, tracks.

    Fractions are kept as decimal strings (``repr`` of the configured floats) and converted to
    exact :class:`~fractions.Fraction` values, so ``0.7`` means exactly 7/10.
    """

    seed: int = Field(ge=0)
    fractions: dict[str, str]
    tracks: tuple[str, ...]

    @model_validator(mode="after")
    def _check(self) -> SplitParameters:
        if tuple(self.fractions) != SPLIT_NAMES:
            raise ValueError(f"fractions must have exactly the keys {SPLIT_NAMES} in this order")
        values = [Fraction(v) for v in self.fractions.values()]
        if any(v <= 0 for v in values):
            raise ValueError("every split fraction must be > 0")
        if sum(values) != 1:
            raise ValueError(f"split fractions must sum to exactly 1, got {sum(values)}")
        if not self.tracks or len(set(self.tracks)) != len(self.tracks):
            raise ValueError("tracks must be non-empty and unique")
        for track in self.tracks:
            if not _TOKEN.fullmatch(track):
                raise ValueError(f"invalid track name {track!r}")
        return self

    @classmethod
    def from_config(cls, config: ProjectConfig, *, seed: int | None = None) -> SplitParameters:
        """Seed, fractions and tracks from the central configuration (single source of truth)."""
        split = config.locked.split
        return cls(
            seed=config.locked.reproducibility.seed if seed is None else seed,
            fractions={
                "train": repr(split.train),
                "validation": repr(split.validation),
                "test": repr(split.test),
            },
            tracks=tuple(split.language_tracks),
        )

    def fraction(self, split: str) -> Fraction:
        return Fraction(self.fractions[split])

    def fraction_floats(self) -> dict[str, float]:
        return {name: float(Fraction(text)) for name, text in self.fractions.items()}

    def sha256(self) -> str:
        """Digest of the parameters the assignment depends on (and the algorithm identity)."""
        payload = {
            "algorithm": [
                ALGORITHM_ID,
                ALGORITHM_VERSION,
                HASH_SALT,
                GROUP_KEY_SALT,
                STUDENT_REF_SALT,
            ],
            "seed": self.seed,
            "fractions": self.fractions,
            "tracks": list(self.tracks),
        }
        return _sha256_text(json.dumps(payload, sort_keys=True, separators=(",", ":")))


# ------------------------------------------------------------------------------ keys


def _sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def student_ref_of(student_id: str) -> str:
    """The student identifier written to tracked files: a salted hash of the project id.

    The project ``student_id`` is a reversible re-encoding of the raw user id, so it must not
    appear in tracked files; ``student_ref`` cannot be inverted and is deterministic.
    """
    return _sha256_text(f"{STUDENT_REF_SALT}|{student_id}")[:GROUP_KEY_LENGTH]


def group_key_of(user_key: str) -> str:
    """The grouping key written to tracked files: a salted re-hash of ``user_key``."""
    if not _HEX64.fullmatch(user_key):
        raise SplitInputError("user_key must be a lowercase sha256 hex digest (64 characters)")
    return _sha256_text(f"{GROUP_KEY_SALT}|{user_key}")[:GROUP_KEY_LENGTH]


@dataclass(frozen=True)
class StudentKey:
    """The ONLY per-student information the assignment may use. No outcome-like field exists."""

    student_ref: str
    track: str
    group_key: str


@dataclass(frozen=True)
class StudentSplit:
    student_ref: str
    track: str
    group_key: str
    split: str


def largest_remainder(total: int, fractions: Mapping[str, Fraction]) -> dict[str, int]:
    """Exact quotas (Hamilton method). ``sum(result.values()) == total`` always.

    Leftover units go to the largest fractional remainders; equal remainders are resolved in
    the iteration order of ``fractions`` (train, validation, test).
    """
    if total < 0:
        raise ValueError("total must be >= 0")
    names = list(fractions)
    exact = {name: total * fractions[name] for name in names}
    quotas = {name: math.floor(exact[name]) for name in names}
    leftover = total - sum(quotas.values())
    by_remainder = sorted(names, key=lambda n: (-(exact[n] - quotas[n]), names.index(n)))
    for name in by_remainder[:leftover]:
        quotas[name] += 1
    return quotas


def _order_key(seed: int, group_key: str) -> tuple[str, str]:
    return (_sha256_text(f"{seed}|{HASH_SALT}|{group_key}"), group_key)


def _validated_keys(keys: Iterable[StudentKey], params: SplitParameters) -> list[StudentKey]:
    items = list(keys)
    seen_ids: set[str] = set()
    seen_pairs: set[tuple[str, str]] = set()
    tracks = set(params.tracks)
    for key in items:
        if not _TOKEN.fullmatch(key.student_ref):
            raise SplitInputError(f"invalid student_ref {key.student_ref!r}")
        if not _TOKEN.fullmatch(key.group_key):
            raise SplitInputError(f"invalid group_key for student {key.student_ref!r}")
        if key.track not in tracks:
            raise SplitInputError(f"student {key.student_ref!r} has unknown track {key.track!r}")
        if key.student_ref in seen_ids:
            raise SplitInputError(f"duplicate student_ref {key.student_ref!r}")
        seen_ids.add(key.student_ref)
        pair = (key.group_key, key.track)
        if pair in seen_pairs:
            raise SplitInputError(
                f"two student rows share (group_key, track)={pair!r}; the index must have one "
                "row per user and track"
            )
        seen_pairs.add(pair)
    return items


def primary_track(group_tracks: Iterable[str], tracks: Sequence[str]) -> str:
    """Primary stratum of a group: its first track in configuration order."""
    present = set(group_tracks)
    for track in tracks:
        if track in present:
            return track
    raise SplitInputError("group has no configured track")


def assign_splits(keys: Iterable[StudentKey], params: SplitParameters) -> tuple[StudentSplit, ...]:
    """Deterministic student-disjoint assignment, sorted by ``(track, student_ref)``."""
    items = _validated_keys(keys, params)
    group_tracks: dict[str, set[str]] = defaultdict(set)
    for key in items:
        group_tracks[key.group_key].add(key.track)
    strata: dict[str, list[str]] = {track: [] for track in params.tracks}
    for group, present in group_tracks.items():
        strata[primary_track(present, params.tracks)].append(group)
    fractions = {name: params.fraction(name) for name in SPLIT_NAMES}
    group_split: dict[str, str] = {}
    for track in params.tracks:
        ordered = sorted(strata[track], key=lambda g: _order_key(params.seed, g))
        quotas = largest_remainder(len(ordered), fractions)
        cursor = 0
        for name in SPLIT_NAMES:
            for group in ordered[cursor : cursor + quotas[name]]:
                group_split[group] = name
            cursor += quotas[name]
    rows = [
        StudentSplit(k.student_ref, k.track, k.group_key, group_split[k.group_key]) for k in items
    ]
    rows.sort(key=lambda r: (r.track, r.student_ref))
    return tuple(rows)


# ----------------------------------------------------------------------- the index


class IndexRow(BaseModel):
    """One row of ``data/interim/slam/students.jsonl.gz`` (contract with the SLAM parser).

    Only ``student_id``, ``track`` and ``user_key`` reach the split. The other fields are used
    by the coverage report and the consistency checks, never by the assignment. Scalars and
    per-partition mappings are both accepted for ``n_exercises``, ``first_days``, ``last_days``
    and ``partitions_present``; they are normalised to totals, min and max.
    """

    model_config = ConfigDict(frozen=True, extra="ignore")

    student_id: str
    track: str
    user_key: str = Field(pattern=r"^[0-9a-f]{64}$")
    partitions_present: tuple[str, ...] = ()
    history_complete: bool
    n_exercises: dict[str, int]
    first_days: float | None = None
    last_days: float | None = None

    @model_validator(mode="before")
    @classmethod
    def _normalise(cls, data: Any) -> Any:
        if not isinstance(data, dict):
            return data
        out: dict[str, Any] = dict(data)
        count = out.get("n_exercises")
        if isinstance(count, int) and not isinstance(count, bool):
            out["n_exercises"] = {"all": count}
        for name, take_max in (("first_days", False), ("last_days", True)):
            value = out.get(name)
            if isinstance(value, dict):
                numbers = [float(x) for x in value.values() if x is not None]
                if not numbers:
                    out[name] = None
                else:
                    out[name] = max(numbers) if take_max else min(numbers)
        partitions = out.get("partitions_present")
        if isinstance(partitions, dict):
            out["partitions_present"] = sorted(k for k, v in partitions.items() if v)
        return out

    @field_validator("student_id", "track")
    @classmethod
    def _token(cls, value: str) -> str:
        if not _TOKEN.fullmatch(value):
            raise ValueError(f"invalid identifier {value!r}")
        return value

    @property
    def total_exercises(self) -> int:
        return sum(self.n_exercises.values())

    def key(self) -> StudentKey:
        return StudentKey(student_ref_of(self.student_id), self.track, group_key_of(self.user_key))


def keys_from_index(rows: Iterable[IndexRow]) -> list[StudentKey]:
    """Project index rows onto the split's input type (drops every other field)."""
    return [row.key() for row in rows]


def iter_jsonl(path: Path) -> Iterator[dict[str, Any]]:
    """Stream the JSON objects of a ``.jsonl`` or ``.jsonl.gz`` file."""
    opener: Any = gzip.open if path.suffix == ".gz" else open
    with opener(path, "rt", encoding="utf-8") as handle:
        for number, line in enumerate(handle, start=1):
            text = line.strip()
            if not text:
                continue
            try:
                value = json.loads(text)
            except json.JSONDecodeError as exc:
                raise SplitInputError(f"{path.name} line {number}: invalid JSON ({exc})") from exc
            if not isinstance(value, dict):
                raise SplitInputError(f"{path.name} line {number}: expected a JSON object")
            yield value


def read_student_index(path: Path) -> list[IndexRow]:
    """Read and validate the student index; rejects duplicates and malformed rows."""
    rows: list[IndexRow] = []
    for number, raw in enumerate(iter_jsonl(path), start=1):
        try:
            rows.append(IndexRow.model_validate(raw))
        except ValueError as exc:
            raise SplitInputError(f"{path.name} row {number}: {exc}") from exc
    if not rows:
        raise SplitInputError(f"{path.name} holds no student rows")
    return rows


# --------------------------------------------------------------- tables and digests


def _table_lines(rows: Iterable[StudentSplit], *, with_split: bool) -> Iterator[str]:
    for r in sorted(rows, key=lambda r: (r.track, r.student_ref)):
        fields = [r.student_ref, r.track, r.group_key]
        if with_split:
            fields.append(r.split)
        yield "\t".join(fields) + "\n"


def assignment_table_sha256(rows: Iterable[StudentSplit]) -> str:
    """SHA-256 of the assignment table (student_ref, track, group_key, split), sorted."""
    return _sha256_text("".join(_table_lines(rows, with_split=True)))


def input_keys_sha256(rows: Iterable[StudentSplit]) -> str:
    """SHA-256 of the input keys (student_ref, track, group_key), sorted: the input fingerprint."""
    return _sha256_text("".join(_table_lines(rows, with_split=False)))


def _bool_text(value: bool) -> str:
    return "true" if value else "false"


def assignment_csv(rows: Iterable[StudentSplit], index: Mapping[str, IndexRow]) -> bytes:
    """Deterministic tracked CSV (LF, sorted). ``index`` is keyed by ``student_ref``.

    No raw id, no student_id, no user_key (see ``PRIVACY_NOTE``).
    """
    buffer = io.StringIO(newline="")
    writer = csv.writer(buffer, lineterminator="\n")
    writer.writerow(CSV_COLUMNS)
    for r in sorted(rows, key=lambda r: (r.track, r.student_ref)):
        item = index[r.student_ref]
        writer.writerow(
            [
                r.student_ref,
                r.track,
                r.group_key,
                r.split,
                _bool_text(item.history_complete),
                item.total_exercises,
            ]
        )
    return buffer.getvalue().encode("utf-8")


@dataclass(frozen=True)
class CsvRecord:
    student_ref: str
    track: str
    group_key: str
    split: str
    history_complete: bool
    n_exercises: int

    def as_split(self) -> StudentSplit:
        return StudentSplit(self.student_ref, self.track, self.group_key, self.split)


def parse_assignment_csv(data: bytes) -> list[CsvRecord]:
    """Parse the tracked CSV; raises :class:`SplitInputError` on any malformed line."""
    text = data.decode("utf-8")
    reader = csv.reader(io.StringIO(text, newline=""))
    try:
        header = next(reader)
    except StopIteration as exc:
        raise SplitInputError("empty split CSV") from exc
    if tuple(header) != CSV_COLUMNS:
        raise SplitInputError(f"unexpected CSV header {header!r}")
    records: list[CsvRecord] = []
    for number, row in enumerate(reader, start=2):
        if len(row) != len(CSV_COLUMNS):
            raise SplitInputError(f"CSV line {number}: expected {len(CSV_COLUMNS)} columns")
        if row[4] not in ("true", "false"):
            raise SplitInputError(f"CSV line {number}: history_complete must be true/false")
        try:
            count = int(row[5])
        except ValueError as exc:
            raise SplitInputError(f"CSV line {number}: n_exercises is not an integer") from exc
        records.append(CsvRecord(row[0], row[1], row[2], row[3], row[4] == "true", count))
    return records


# --------------------------------------------------------------------------- manifest


class StratumSummary(_Model):
    """Per-track allocation facts (the stratum of the primary groups plus followers)."""

    primary_groups: int
    expected_quotas: dict[str, int]
    assigned_primary_groups: dict[str, int]
    students: int
    students_by_split: dict[str, int]
    follower_students: int
    proportion_tolerance: int


class HistorySummary(_Model):
    students_history_complete: int
    students_history_incomplete: int


class AlgorithmInfo(_Model):
    id: str
    version: int
    hash_salt: str
    group_key_salt: str
    group_key_length: int
    ordering: str
    quotas: str
    primary_stratum: str


class SourceBinding(_Model):
    inventory_path: str
    source_tree_sha256: str
    inventory_config_hash: str | None


class InputBinding(_Model):
    index_path: str
    index_rows: int
    input_keys_sha256: str


class Counts(_Model):
    students: int
    groups: int
    spanning_groups: int
    students_by_split: dict[str, int]
    groups_by_split: dict[str, int]


class SplitManifest(_Model):
    schema_version: Literal[1] = 1
    tool: str = TOOL_NAME
    split_version: str
    algorithm: AlgorithmInfo
    seed: int
    fractions: dict[str, float]
    tracks: list[str]
    unit: str
    stratify_by: str
    group_policy: str
    parameters_sha256: str
    config_hash: str
    source: SourceBinding
    inputs: InputBinding
    counts: Counts
    per_track: dict[str, StratumSummary]
    history: dict[str, HistorySummary]
    history_incomplete_tracks: list[str]
    history_note: str
    assignment_table_sha256: str
    csv_file: str
    csv_columns: list[str]
    csv_sha256: str
    privacy: str
    official_slam_split: str
    frozen_policy: str


def _algorithm_info() -> AlgorithmInfo:
    return AlgorithmInfo(
        id=ALGORITHM_ID,
        version=ALGORITHM_VERSION,
        hash_salt=HASH_SALT,
        group_key_salt=GROUP_KEY_SALT,
        group_key_length=GROUP_KEY_LENGTH,
        ordering="groups of a stratum sorted by sha256('{seed}|{hash_salt}|{group_key}') ascending",
        quotas="largest remainder (Hamilton), exact rational arithmetic, ties: train, "
        "validation, test; first q_train groups to train, next q_validation, then test",
        primary_stratum="first track of the group in configuration order",
    )


def group_tracks_of(rows: Iterable[StudentSplit]) -> dict[str, set[str]]:
    result: dict[str, set[str]] = defaultdict(set)
    for r in rows:
        result[r.group_key].add(r.track)
    return result


def strata_summary(
    rows: Sequence[StudentSplit], params: SplitParameters
) -> dict[str, StratumSummary]:
    """Per-track allocation facts computed from the assignment rows alone."""
    group_tracks = group_tracks_of(rows)
    group_split = {r.group_key: r.split for r in rows}
    primary_groups: dict[str, list[str]] = {track: [] for track in params.tracks}
    for group, present in group_tracks.items():
        primary_groups[primary_track(present, params.tracks)].append(group)
    fractions = {name: params.fraction(name) for name in SPLIT_NAMES}
    summary: dict[str, StratumSummary] = {}
    for track in params.tracks:
        groups = primary_groups[track]
        track_rows = [r for r in rows if r.track == track]
        by_split = Counter(r.split for r in track_rows)
        assigned = Counter(group_split[g] for g in groups)
        followers = len(track_rows) - len(groups)
        summary[track] = StratumSummary(
            primary_groups=len(groups),
            expected_quotas=largest_remainder(len(groups), fractions),
            assigned_primary_groups={n: assigned.get(n, 0) for n in SPLIT_NAMES},
            students=len(track_rows),
            students_by_split={n: by_split.get(n, 0) for n in SPLIT_NAMES},
            follower_students=followers,
            proportion_tolerance=1 + followers,
        )
    return summary


@dataclass(frozen=True)
class InventoryRef:
    """What the split records about the source inventory it is bound to."""

    path: str
    source_tree_sha256: str
    config_hash: str | None


def read_inventory_ref(path: Path, *, label: str | None = None) -> InventoryRef:
    """Read ``source_tree_sha256`` (and the config hash) from ``source-inventory.json``."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise SplitInputError(f"cannot read the source inventory {path}: {exc}") from exc
    digest = data.get("source_tree_sha256") if isinstance(data, dict) else None
    if not isinstance(digest, str) or not _HEX64.fullmatch(digest):
        raise SplitInputError(f"{path} has no valid source_tree_sha256")
    config_hash = data.get("config_hash")
    return InventoryRef(
        path=label or path.as_posix(),
        source_tree_sha256=digest,
        config_hash=config_hash if isinstance(config_hash, str) else None,
    )


@dataclass(frozen=True)
class BuiltSplit:
    manifest: SplitManifest
    manifest_bytes: bytes
    csv_bytes: bytes
    rows: tuple[StudentSplit, ...]


def dumps_manifest(manifest: SplitManifest) -> bytes:
    """Deterministic JSON: sorted keys, 2-space indent, ASCII, LF, trailing newline."""
    text = json.dumps(manifest.model_dump(mode="json"), indent=2, sort_keys=True, ensure_ascii=True)
    return (text + "\n").encode("ascii")


def csv_file_name(split_version: str) -> str:
    return f"split-{split_version}.csv"


def manifest_file_name(split_version: str) -> str:
    return f"split-{split_version}.json"


def build_split(
    index_rows: Sequence[IndexRow],
    *,
    config: ProjectConfig,
    inventory: InventoryRef,
    index_label: str,
    split_version: str = DEFAULT_SPLIT_VERSION,
    seed: int | None = None,
) -> BuiltSplit:
    """Assign, summarise and serialise. ``seed`` overrides the config only for evidence runs."""
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]*", split_version):
        raise SplitInputError(f"invalid split version {split_version!r}")
    params = SplitParameters.from_config(config, seed=seed)
    by_student = {student_ref_of(row.student_id): row for row in index_rows}
    if len(by_student) != len(index_rows):
        raise SplitInputError("duplicate student_id in the index")
    rows = assign_splits(keys_from_index(index_rows), params)
    csv_bytes = assignment_csv(rows, by_student)
    group_tracks = group_tracks_of(rows)
    group_split = {r.group_key: r.split for r in rows}
    students_by_split = Counter(r.split for r in rows)
    groups_by_split = Counter(group_split.values())
    history: dict[str, HistorySummary] = {}
    incomplete_tracks: list[str] = []
    for track in params.tracks:
        flags = [by_student[r.student_ref].history_complete for r in rows if r.track == track]
        history[track] = HistorySummary(
            students_history_complete=sum(flags),
            students_history_incomplete=len(flags) - sum(flags),
        )
        if flags and not all(flags):
            incomplete_tracks.append(track)
    split_cfg = config.locked.split
    manifest = SplitManifest(
        split_version=split_version,
        algorithm=_algorithm_info(),
        seed=params.seed,
        fractions=params.fraction_floats(),
        tracks=list(params.tracks),
        unit=split_cfg.unit,
        stratify_by=split_cfg.stratify_by,
        group_policy=GROUP_POLICY,
        parameters_sha256=params.sha256(),
        config_hash=config.config_hash(),
        source=SourceBinding(
            inventory_path=inventory.path,
            source_tree_sha256=inventory.source_tree_sha256,
            inventory_config_hash=inventory.config_hash,
        ),
        inputs=InputBinding(
            index_path=index_label,
            index_rows=len(index_rows),
            input_keys_sha256=input_keys_sha256(rows),
        ),
        counts=Counts(
            students=len(rows),
            groups=len(group_tracks),
            spanning_groups=sum(1 for t in group_tracks.values() if len(t) > 1),
            students_by_split={n: students_by_split.get(n, 0) for n in SPLIT_NAMES},
            groups_by_split={n: groups_by_split.get(n, 0) for n in SPLIT_NAMES},
        ),
        per_track=strata_summary(rows, params),
        history=history,
        history_incomplete_tracks=incomplete_tracks,
        history_note=(
            "Students of a history-incomplete track are assigned (so later milestones can see "
            "them) but their observed histories start mid-course (the track's train file is "
            "missing from the source folder): alpha, E* and n-band statistics estimated on them "
            "are biased. history_complete=false marks every such student in the CSV."
        ),
        assignment_table_sha256=assignment_table_sha256(rows),
        csv_file=csv_file_name(split_version),
        csv_columns=list(CSV_COLUMNS),
        csv_sha256=hashlib.sha256(csv_bytes).hexdigest(),
        privacy=PRIVACY_NOTE,
        official_slam_split=OFFICIAL_SPLIT_NOTE,
        frozen_policy=FREEZE_NOTE,
    )
    return BuiltSplit(manifest, dumps_manifest(manifest), csv_bytes, rows)


# ------------------------------------------------------------------------ file output


def _is_inside(path: Path, parent: Path) -> bool:
    try:
        path.resolve().relative_to(parent.resolve())
    except ValueError:
        return False
    return True


def write_atomic(
    path: Path, data: bytes, *, forbidden_root: Path | None = None
) -> Literal["created", "unchanged", "replaced"]:
    """Atomic, idempotent write: identical bytes are left untouched (mtime included).

    Refuses to write inside the immutable source folder when ``forbidden_root`` is given.
    """
    if forbidden_root is not None and _is_inside(path, forbidden_root):
        raise PermissionError(f"refusing to write inside the immutable source folder: {path}")
    existed = path.exists()
    if existed and path.read_bytes() == data:
        return "unchanged"
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_bytes(data)
    os.replace(tmp, path)
    return "replaced" if existed else "created"


# ------------------------------------------------------------- lookup and filtering


class SplitAssignment:
    """Frozen split in memory. Lookups take the project ``student_id`` and hash it.

    The tracked CSV only holds ``student_ref``; ``split_of(student_id)`` computes the ref, so
    joining events to the split needs no private table.
    """

    def __init__(self, rows: Iterable[StudentSplit]) -> None:
        self._rows = tuple(rows)
        self._by_ref: dict[str, StudentSplit] = {}
        self._group_split: dict[str, str] = {}
        self._refs: dict[str, str] = {}
        for r in self._rows:
            if r.student_ref in self._by_ref:
                raise SplitInputError(f"duplicate student_ref {r.student_ref!r}")
            self._by_ref[r.student_ref] = r
            if self._group_split.setdefault(r.group_key, r.split) != r.split:
                raise SplitInputError(f"group {r.group_key!r} is in more than one split")

    @classmethod
    def from_csv(cls, path: Path) -> SplitAssignment:
        return cls(rec.as_split() for rec in parse_assignment_csv(path.read_bytes()))

    @property
    def rows(self) -> tuple[StudentSplit, ...]:
        return self._rows

    def __len__(self) -> int:
        return len(self._by_ref)

    def _ref(self, student_id: str) -> str:
        ref = self._refs.get(student_id)
        if ref is None:
            ref = self._refs[student_id] = student_ref_of(student_id)
        return ref

    def __contains__(self, student_id: object) -> bool:
        return isinstance(student_id, str) and self._ref(student_id) in self._by_ref

    def _row(self, student_id: str) -> StudentSplit:
        try:
            return self._by_ref[self._ref(student_id)]
        except KeyError:
            raise UnknownStudentError(student_id) from None

    def split_of(self, student_id: str) -> str:
        return self._row(student_id).split

    def track_of(self, student_id: str) -> str:
        return self._row(student_id).track

    def group_key_of(self, student_id: str) -> str:
        return self._row(student_id).group_key

    def group_split_of(self, group_key: str) -> str:
        return self._group_split[group_key]

    def student_refs(self, split: str) -> frozenset[str]:
        return frozenset(r.student_ref for r in self._rows if r.split == split)


def filter_events(
    events: Iterable[Mapping[str, Any]],
    assignment: SplitAssignment,
    split: str,
    *,
    student_field: str = "student_id",
) -> Iterator[Mapping[str, Any]]:
    """Stream only the events of students that belong to ``split``.

    Events of a student that is not in the frozen split raise :class:`UnknownStudentError`
    (an unassigned student must never be silently dropped or silently used).
    """
    if split not in SPLIT_NAMES:
        raise ValueError(f"unknown split {split!r}")
    for event in events:
        if assignment.split_of(str(event[student_field])) == split:
            yield event


@dataclass
class ContaminationResult:
    """Outcome of an event-level leakage check on processed data."""

    events: int = 0
    students_seen: int = 0
    unknown_student_events: int = 0
    split_mismatch_events: int = 0
    students_in_multiple_splits: int = 0
    groups_in_multiple_splits: int = 0
    events_by_split_partition: dict[tuple[str, str], int] = field(default_factory=dict)
    violations: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return (
            self.unknown_student_events == 0
            and self.split_mismatch_events == 0
            and self.students_in_multiple_splits == 0
            and self.groups_in_multiple_splits == 0
        )


def check_events(
    events: Iterable[Mapping[str, Any]],
    assignment: SplitAssignment,
    *,
    student_field: str = "student_id",
    split_field: str = "split",
    partition_field: str = "official_partition",
    max_violations: int = 20,
) -> ContaminationResult:
    """Verify that every event carries its student's split and no student crosses splits.

    ``split_field`` is optional per event: when present it must equal the student's split.
    ``partition_field`` (the official SLAM partition) is only tabulated, never used to move an
    event: all partitions of a student travel with the student.
    """
    result = ContaminationResult()
    seen_splits: dict[str, set[str]] = defaultdict(set)
    group_splits: dict[str, set[str]] = defaultdict(set)
    by_cell: Counter[tuple[str, str]] = Counter()

    def note(message: str) -> None:
        if len(result.violations) < max_violations:
            result.violations.append(message)

    for event in events:
        result.events += 1
        student = str(event.get(student_field, ""))
        if student not in assignment:
            result.unknown_student_events += 1
            note(f"event {result.events}: student not in the split")
            continue
        expected = assignment.split_of(student)
        declared = event.get(split_field)
        effective = expected if declared is None else str(declared)
        seen_splits[student].add(effective)
        group_splits[assignment.group_key_of(student)].add(effective)
        if declared is not None and declared != expected:
            result.split_mismatch_events += 1
            note(f"event {result.events}: carries split {declared!r}, student is in {expected!r}")
        partition = event.get(partition_field)
        by_cell[(expected, "" if partition is None else str(partition))] += 1
    result.students_seen = len(seen_splits)
    result.students_in_multiple_splits = sum(1 for s in seen_splits.values() if len(s) > 1)
    result.groups_in_multiple_splits = sum(1 for s in group_splits.values() if len(s) > 1)
    if result.students_in_multiple_splits:
        note(f"{result.students_in_multiple_splits} student(s) have events in several splits")
    if result.groups_in_multiple_splits:
        note(f"{result.groups_in_multiple_splits} person(s) have events in several splits")
    result.events_by_split_partition = dict(sorted(by_cell.items()))
    return result


# ------------------------------------------------------------------------- validator


@dataclass(frozen=True)
class Finding:
    severity: Literal["error", "warning"]
    code: str
    message: str


@dataclass
class ValidationReport:
    findings: list[Finding] = field(default_factory=list)
    checks_run: list[str] = field(default_factory=list)

    def error(self, code: str, message: str) -> None:
        self.findings.append(Finding("error", code, message))

    def warning(self, code: str, message: str) -> None:
        self.findings.append(Finding("warning", code, message))

    @property
    def errors(self) -> list[Finding]:
        return [f for f in self.findings if f.severity == "error"]

    @property
    def warnings(self) -> list[Finding]:
        return [f for f in self.findings if f.severity == "warning"]

    @property
    def ok(self) -> bool:
        return not self.errors

    def has(self, code: str) -> bool:
        return any(f.code == code for f in self.findings)


def validate_split(
    *,
    manifest: SplitManifest,
    csv_bytes: bytes,
    params: SplitParameters,
    config_hash: str,
    index: Sequence[IndexRow] | None = None,
    inventory: InventoryRef | None = None,
) -> ValidationReport:
    """All structural, leakage and provenance checks of a frozen split.

    The CSV alone is enough to recompute the assignment (the hash input is ``group_key``), so
    the determinism check does not need the untracked index; the index adds the completeness,
    metadata and privacy checks.
    """
    report = ValidationReport()

    def ran(name: str) -> None:
        report.checks_run.append(name)

    # -- file integrity
    ran("csv_sha256")
    if hashlib.sha256(csv_bytes).hexdigest() != manifest.csv_sha256:
        report.error("CSV_HASH", "the CSV does not match manifest.csv_sha256")
    try:
        records = parse_assignment_csv(csv_bytes)
    except SplitInputError as exc:
        report.error("CSV_FORMAT", str(exc))
        return report
    rows = [rec.as_split() for rec in records]
    ran("assignment_table_sha256")
    if assignment_table_sha256(rows) != manifest.assignment_table_sha256:
        report.error("TABLE_HASH", "assignment table digest differs from the manifest")

    # -- parameters and provenance
    ran("parameters")
    if manifest.parameters_sha256 != params.sha256():
        report.error(
            "PARAMS",
            "seed/fractions/tracks/algorithm differ from the current configuration; the split "
            "is stale: generate a new split version and record an ADR",
        )
    if manifest.seed != params.seed or manifest.tracks != list(params.tracks):
        report.error("PARAMS", "manifest seed or tracks differ from the configuration")
    if manifest.fractions != params.fraction_floats():
        report.error("PARAMS", "manifest fractions differ from the configuration")
    if manifest.algorithm.id != ALGORITHM_ID or manifest.algorithm.version != ALGORITHM_VERSION:
        report.error("ALGORITHM", "manifest algorithm identity differs from this implementation")
    ran("config_hash")
    if manifest.config_hash != config_hash:
        report.warning(
            "CONFIG_HASH",
            "the whole-configuration hash changed since the split was built (the split "
            "parameters themselves are checked by PARAMS)",
        )
    ran("source_tree")
    if inventory is not None and inventory.source_tree_sha256 != manifest.source.source_tree_sha256:
        report.error(
            "SOURCE_TREE",
            "the source inventory digest differs from the one the split was built from; the "
            "split must be regenerated as a new version",
        )

    # -- structure: every student exactly once, every group in one split
    ran("unique_students")
    id_counts = Counter(r.student_ref for r in rows)
    duplicates = sorted(i for i, c in id_counts.items() if c > 1)
    if duplicates:
        report.error("DUP_STUDENT", f"{len(duplicates)} student_ref appear more than once")
    ran("valid_splits_and_tracks")
    bad_split = [r.student_ref for r in rows if r.split not in SPLIT_NAMES]
    if bad_split:
        report.error("BAD_SPLIT", f"{len(bad_split)} row(s) have an unknown split value")
    bad_track = [r.student_ref for r in rows if r.track not in params.tracks]
    if bad_track:
        report.error("BAD_TRACK", f"{len(bad_track)} row(s) have an unknown track")
    ran("pairwise_disjoint")
    by_split_students: dict[str, set[str]] = {n: set() for n in SPLIT_NAMES}
    by_split_groups: dict[str, set[str]] = {n: set() for n in SPLIT_NAMES}
    for r in rows:
        if r.split in by_split_students:
            by_split_students[r.split].add(r.student_ref)
            by_split_groups[r.split].add(r.group_key)
    for i, a in enumerate(SPLIT_NAMES):
        for b in SPLIT_NAMES[i + 1 :]:
            shared_students = by_split_students[a] & by_split_students[b]
            shared_groups = by_split_groups[a] & by_split_groups[b]
            if shared_students:
                report.error("OVERLAP_STUDENT", f"{len(shared_students)} student(s) in {a} and {b}")
            if shared_groups:
                report.error("OVERLAP_GROUP", f"{len(shared_groups)} group(s) in {a} and {b}")
    ran("empty_splits")
    for name in SPLIT_NAMES:
        if not by_split_students[name]:
            report.error("EMPTY_SPLIT", f"split {name} has no student")

    # -- recomputation (determinism, group policy, quotas)
    ran("recompute")
    if not report.has("DUP_STUDENT") and not report.has("BAD_TRACK"):
        try:
            recomputed = assign_splits(
                [StudentKey(r.student_ref, r.track, r.group_key) for r in rows], params
            )
        except SplitInputError as exc:
            report.error("RECOMPUTE", f"inputs rejected by the algorithm: {exc}")
        else:
            expected = {r.student_ref: r.split for r in recomputed}
            wrong = [r.student_ref for r in rows if expected[r.student_ref] != r.split]
            if wrong:
                report.error(
                    "RECOMPUTE",
                    f"{len(wrong)} assignment(s) differ from the deterministic recomputation",
                )
            ran("counts_and_proportions")
            _check_counts(report, manifest, rows, params)

    # -- history flags
    ran("history_flags")
    tracks_with_gap = sorted({r.track for r in records if not r.history_complete})
    if tracks_with_gap != sorted(manifest.history_incomplete_tracks):
        report.error(
            "HISTORY_FLAG",
            f"history-incomplete tracks in the CSV {tracks_with_gap} differ from the manifest "
            f"{sorted(manifest.history_incomplete_tracks)}",
        )

    if index is not None:
        _check_against_index(report, manifest, records, index)
    else:
        report.warning("NO_INDEX", "no student index supplied: completeness checks were skipped")
    return report


def _check_counts(
    report: ValidationReport,
    manifest: SplitManifest,
    rows: Sequence[StudentSplit],
    params: SplitParameters,
) -> None:
    summary = strata_summary(rows, params)
    if {t: s.model_dump() for t, s in summary.items()} != {
        t: s.model_dump() for t, s in manifest.per_track.items()
    }:
        report.error("COUNTS", "per-track summary differs from the recomputation")
    by_split = Counter(r.split for r in rows)
    if manifest.counts.students != len(rows) or any(
        manifest.counts.students_by_split.get(n, 0) != by_split.get(n, 0) for n in SPLIT_NAMES
    ):
        report.error("COUNTS", "manifest student counts differ from the CSV")
    groups = group_tracks_of(rows)
    if manifest.counts.groups != len(groups) or manifest.counts.spanning_groups != sum(
        1 for t in groups.values() if len(t) > 1
    ):
        report.error("COUNTS", "manifest group counts differ from the CSV")
    for track, stratum in summary.items():
        if stratum.students == 0:
            continue
        for name in SPLIT_NAMES:
            ideal = stratum.students * float(params.fraction(name))
            got = stratum.students_by_split[name]
            if abs(got - ideal) > stratum.proportion_tolerance:
                report.error(
                    "PROPORTION",
                    f"track {track}: {name} has {got} students, ideal {ideal:.2f}, tolerance "
                    f"{stratum.proportion_tolerance}",
                )
        if stratum.primary_groups >= len(SPLIT_NAMES) * 3:
            empty = [n for n in SPLIT_NAMES if stratum.students_by_split[n] == 0]
            if empty:
                report.warning("EMPTY_TRACK_SPLIT", f"track {track} has no student in {empty}")


def _check_against_index(
    report: ValidationReport,
    manifest: SplitManifest,
    records: Sequence[CsvRecord],
    index: Sequence[IndexRow],
) -> None:
    ran = report.checks_run.append
    ran("index_completeness")
    by_id = {student_ref_of(row.student_id): row for row in index}
    csv_ids = {rec.student_ref for rec in records}
    missing = sorted(set(by_id) - csv_ids)
    extra = sorted(csv_ids - set(by_id))
    if missing:
        report.error("INDEX_MISSING", f"{len(missing)} indexed student(s) have no split")
    if extra:
        report.error("INDEX_EXTRA", f"{len(extra)} split student(s) are not in the index")
    if manifest.inputs.index_rows != len(index):
        report.error("INDEX_META", "manifest.inputs.index_rows differs from the index")
    ran("index_consistency")
    mismatched = 0
    for rec in records:
        row = by_id.get(rec.student_ref)
        if row is None:
            continue
        if (
            row.track != rec.track
            or group_key_of(row.user_key) != rec.group_key
            or row.history_complete != rec.history_complete
            or row.total_exercises != rec.n_exercises
        ):
            mismatched += 1
    if mismatched:
        report.error("INDEX_META", f"{mismatched} CSV row(s) disagree with the index metadata")
    ran("index_keys_digest")
    keys = [row.key() for row in index]
    if (
        input_keys_sha256(StudentSplit(k.student_ref, k.track, k.group_key, "") for k in keys)
        != manifest.inputs.input_keys_sha256
    ):
        report.error(
            "INPUT_DIGEST", "the index no longer matches manifest.inputs.input_keys_sha256"
        )
    ran("group_consistency")
    group_of_user: dict[str, set[str]] = defaultdict(set)
    for row in index:
        group_of_user[group_key_of(row.user_key)].add(row.user_key)
    if any(len(users) > 1 for users in group_of_user.values()):
        report.error("GROUP_COLLISION", "two distinct user_key values share one group_key")
    ran("privacy")
    tracked_text = dumps_manifest(manifest).decode("ascii") + "\n".join(
        ",".join((rec.student_ref, rec.track, rec.group_key)) for rec in records
    )
    tokens = set(re.findall(r"[A-Za-z0-9._\-]+", tracked_text))
    leaked_keys = sum(1 for row in index if row.user_key in tokens)
    leaked_ids = sum(1 for row in index if row.student_id in tokens)
    if leaked_keys or leaked_ids:
        report.error(
            "PRIVACY",
            f"{leaked_keys} user_key and {leaked_ids} student_id value(s) appear in tracked files",
        )


# ------------------------------------------------------------------- statistics (stdlib)


def quantile(values: Sequence[float], q: float) -> float:
    """Linear-interpolation quantile (type 7); ``values`` must be non-empty."""
    if not values:
        raise ValueError("quantile of an empty sequence")
    ordered = sorted(values)
    position = (len(ordered) - 1) * q
    low = math.floor(position)
    high = math.ceil(position)
    if low == high:
        return float(ordered[low])
    return float(ordered[low] + (ordered[high] - ordered[low]) * (position - low))


def ks_two_sample(a: Sequence[float], b: Sequence[float]) -> tuple[float, float]:
    """Two-sample Kolmogorov-Smirnov statistic D and the asymptotic p-value.

    Ties are handled by comparing the empirical CDFs at every distinct value. The p-value uses
    the asymptotic Smirnov series with the usual finite-sample correction; with ties and small
    samples it is approximate. It is descriptive only.
    """
    if not a or not b:
        raise ValueError("both samples must be non-empty")
    sa, sb = sorted(a), sorted(b)
    n, m = len(sa), len(sb)
    i = j = 0
    d = 0.0
    while i < n or j < m:
        x = min(sa[i] if i < n else math.inf, sb[j] if j < m else math.inf)
        while i < n and sa[i] == x:
            i += 1
        while j < m and sb[j] == x:
            j += 1
        d = max(d, abs(i / n - j / m))
    effective = math.sqrt(n * m / (n + m))
    lam = (effective + 0.12 + 0.11 / effective) * d
    if lam < 1e-9:
        return d, 1.0
    total = 0.0
    for k in range(1, 101):
        term = math.exp(-2.0 * k * k * lam * lam)
        total += term if k % 2 == 1 else -term
        if term < 1e-12:
            break
    return d, min(1.0, max(0.0, 2.0 * total))


def standardized_difference(a: Sequence[float], b: Sequence[float]) -> float:
    """(mean_a - mean_b) / sqrt((var_a + var_b) / 2); 0 when both variances are 0."""
    if len(a) < 2 or len(b) < 2:
        return 0.0
    pooled = (statistics.variance(a) + statistics.variance(b)) / 2
    if pooled <= 0:
        return 0.0
    return (statistics.fmean(a) - statistics.fmean(b)) / math.sqrt(pooled)


def label_rates(
    facts: Iterable[Mapping[str, Any]],
    assignment: SplitAssignment,
    *,
    student_field: str = "student_id",
    label_field: str = "y",
) -> dict[tuple[str, str], tuple[int, int, int]]:
    """``{(split, track): (exercises, positives, unlabelled)}`` from per-exercise facts.

    A fact whose label is ``None`` (no observed outcome) is counted as unlabelled and is not
    part of the rate; it is never imputed.

    Outcome statistics are computed HERE, after the split is frozen, and are only ever reported.
    Nothing in this module reads their result back into the assignment.
    """
    totals: dict[tuple[str, str], list[int]] = defaultdict(lambda: [0, 0, 0])
    for fact in facts:
        student = str(fact[student_field])
        cell = totals[(assignment.split_of(student), assignment.track_of(student))]
        cell[0] += 1
        label = fact.get(label_field)
        if label is None:
            cell[2] += 1
        elif int(label) == 1:
            cell[1] += 1
    return {key: (v[0], v[1], v[2]) for key, v in sorted(totals.items())}


def open_text(path: Path) -> IO[str]:
    """Open a text file, transparently gunzipping ``.gz``."""
    if path.suffix == ".gz":
        return gzip.open(path, "rt", encoding="utf-8")
    return path.open("rt", encoding="utf-8")
