"""``slam-parse``: stream the canonical SLAM files into validated longitudinal tables.

One pass per partition file, in the official order train, dev, test (the partitions are
chronological slices of the same learners, ADR-0011). Per exercise the run

* parses and merges labels (``parser``), assigns project ids (``ids``) and the student's
  ``sequence_index`` / ``session_index`` (source order, never random ids);
* checks chronology online (``days`` never decreases inside a student's concatenation);
* appends the compact exercise record to a spill file and remembers the byte range of each
  student, so the final file can be written **sorted by student, then sequence_index** without
  holding the records in memory;
* feeds the item table (one row per distinct item), the student index and the statistics.

Memory: no exercise record is kept; per exercise the run keeps one tuple per distinct
(student, record signature) and one native exercise id (about 0.5 GB for the largest track).
"""

from __future__ import annotations

import contextlib
import hashlib
import json
import os
import platform
import re
import statistics
import sys
import time as _time
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import IO, Any

from buildarticle.config import ProjectConfig, load_config
from buildarticle.config.loader import REPO_ROOT
from buildarticle.data.inventory import (
    CanonicalEntry,
    CanonicalSources,
    compute_tree_digest,
    git_state,
    peak_working_set_bytes,
)
from buildarticle.data.slam import fileio
from buildarticle.data.slam.ids import (
    attempt_id,
    canonical_head,
    item_key_of,
    student_id,
    user_key,
)
from buildarticle.data.slam.parser import ParsedExercise, PartitionReader, Token, duration_of, y_of
from buildarticle.data.slam.policy import (
    FLAG_DAYS_DECREASE,
    FLAG_DUPLICATE_EXERCISE_ID,
    FLAG_IDENTICAL_SIGNATURE,
    PARSER_VERSION,
    PARTITION_ORDER,
    TIME_UNIT_ASSUMPTION,
    Partition,
)
from buildarticle.data.slam.records import SlamExerciseRecord, SlamItem, SlamStudent, SlamToken
from buildarticle.data.slam.stats import PartitionStats, band_index, band_labels
from buildarticle.schemas.ids import ID_PATTERN

_ID_RE = re.compile(ID_PATTERN)
SCHEMA_VERSION = 1
ITEM_LEVEL_MIN_EXERCISES = 10
"""Minimum labelled exercises of an item for its own rate to enter the item-level view."""
SAMPLE_DIR_PREFIX = "slam-sample-"


class PipelineError(RuntimeError):
    """A source cell is missing, a file digest differs from the canonical map, or a rule fails."""


# ---------------------------------------------------------------------------- planning


@dataclass(frozen=True)
class PartitionFile:
    partition: Partition
    path: str
    sha256: str | None
    key_path: str | None
    key_sha256: str | None


@dataclass(frozen=True)
class TrackPlan:
    track: str
    partitions: tuple[PartitionFile, ...]
    missing: tuple[str, ...]
    """Partitions the canonical map marks MISSING_REQUIRED (es_en train)."""

    @property
    def history_complete(self) -> bool:
        """True iff the earliest partition (train) is present; derived from the canonical map."""
        return any(p.partition == PARTITION_ORDER[0] for p in self.partitions)


def plan_tracks(canonical: CanonicalSources, tracks: tuple[str, ...]) -> list[TrackPlan]:
    """Resolve the canonical ingestion map into per-track partition files (INGEST entries)."""
    slam = [e for e in canonical.entries if e.dataset == "slam"]
    plans: list[TrackPlan] = []
    for track in tracks:
        instances: dict[str, CanonicalEntry] = {}
        keys: dict[str, CanonicalEntry] = {}
        missing: list[str] = []
        for entry in slam:
            if entry.track != track or entry.partition is None:
                continue
            if entry.status == "MISSING_REQUIRED" and entry.role == "slam_instances":
                missing.append(entry.partition)
            elif entry.status == "INGEST" and entry.path is not None:
                if entry.role == "slam_instances":
                    instances[entry.partition] = entry
                elif entry.role == "slam_labels_key":
                    keys[entry.partition] = entry
        if not instances:
            raise PipelineError(f"no INGEST instance file for track {track!r} in the canonical map")
        files: list[PartitionFile] = []
        for partition in PARTITION_ORDER:
            inst = instances.get(partition)
            if inst is None:
                continue
            key = keys.get(partition)
            if partition != "train" and key is None:
                raise PipelineError(f"{track}/{partition} has no label key file (labels unknown)")
            assert inst.path is not None
            files.append(
                PartitionFile(
                    partition=partition,
                    path=inst.path,
                    sha256=inst.sha256,
                    key_path=key.path if key else None,
                    key_sha256=key.sha256 if key else None,
                )
            )
        plans.append(TrackPlan(track, tuple(files), tuple(sorted(missing))))
    return plans


# ---------------------------------------------------------------------------- state


@dataclass(slots=True)
class _User:
    index: int
    raw: str
    student_id: str
    user_key: str
    seq: int = 0
    session_index: int = 0
    last_session: str | None = None
    last_milli: int | None = None
    first_days: float = 0.0
    last_days: float = 0.0
    ties: int = 0
    decreases: int = 0
    counts: dict[str, int] = field(default_factory=dict)
    signatures: dict[tuple[str, ...], str] = field(default_factory=dict)


@dataclass(slots=True)
class _Item:
    key: str
    fmt: str
    tokens: tuple[Token, ...]
    words_id: int
    prompts: Counter[str] = field(default_factory=Counter)
    n_exercises: int = 0
    first_partition: int = 9
    last_partition: int = -1
    users: set[int] = field(default_factory=set)
    n_by_partition: list[int] = field(default_factory=lambda: [0, 0, 0])
    labelled_by_partition: list[int] = field(default_factory=lambda: [0, 0, 0])
    y1_by_partition: list[int] = field(default_factory=lambda: [0, 0, 0])


@dataclass
class TrackResult:
    track: str
    plan: TrackPlan
    stats: dict[str, Any]
    students: list[SlamStudent]
    outputs: dict[str, dict[str, Any]]
    partitions: dict[str, dict[str, Any]]


# ---------------------------------------------------------------------------- one track


class _TrackRun:
    def __init__(
        self,
        plan: TrackPlan,
        *,
        source: Path,
        out: Path,
        bounds: tuple[int, ...],
        limit_users: int | None,
        on_step: Callable[[str], None],
    ) -> None:
        self.plan = plan
        self.track = plan.track
        self.source = source
        self.out = out
        self.bounds = bounds
        self.limit_users = limit_users
        self.on_step = on_step
        self.users: dict[str, _User] = {}
        self.items: dict[tuple[str, tuple[Token, ...]], _Item] = {}
        self.item_keys: dict[str, tuple[str, tuple[Token, ...]]] = {}
        self.word_ids: dict[tuple[str, ...], int] = {}
        self.exercise_ids: dict[str, int] = {}
        self.student_ids: dict[str, str] = {}
        self.sessions = 0
        self.sessions_escaped = 0
        self.users_escaped = 0
        self.id_collisions = 0
        self.duplicate_exercise_ids = 0
        self.selected: set[str] | None = None
        self.ranges: dict[str, dict[int, list[list[int]]]] = {}
        self.pstats: dict[str, PartitionStats] = {}
        self.pinfo: dict[str, dict[str, Any]] = {}
        self.spill_dir = out / ".spill"

    # -- per exercise

    def _user(self, raw: str) -> _User:
        user = self.users.get(raw)
        if user is None:
            sid = student_id(self.track, raw)
            other = self.student_ids.setdefault(sid, raw)
            if other != raw:
                self.id_collisions += 1
            if not _ID_RE.match(raw):
                self.users_escaped += 1
            user = _User(len(self.users), raw, sid, user_key(raw))
            self.users[raw] = user
        return user

    def _item(self, ex: ParsedExercise) -> _Item:
        sig = (ex.format, tuple(ex.tokens))
        item = self.items.get(sig)
        if item is None:
            key = item_key_of(self.track, ex.format, ex.tokens)
            if key in self.item_keys:
                raise PipelineError(f"item key collision in {self.track}")
            self.item_keys[key] = sig
            words = tuple(t[0] for t in ex.tokens)
            words_id = self.word_ids.setdefault(words, len(self.word_ids))
            item = _Item(key, ex.format, sig[1], words_id)
            self.items[sig] = item
        return item

    def _record(
        self,
        ex: ParsedExercise,
        pf: PartitionFile,
        user: _User,
        item: _Item,
        stats: PartitionStats,
    ) -> SlamExerciseRecord:
        labels = ex.labels
        y = y_of(labels)
        flags = list(ex.flags)
        # exercise id uniqueness (never observed in the real files)
        native = ex.native_exercise_id
        occurrence = self.exercise_ids.get(native, 0) + 1
        self.exercise_ids[native] = occurrence
        if occurrence > 1:
            flags.append(FLAG_DUPLICATE_EXERCISE_ID)
            self.duplicate_exercise_ids += 1
        # chronology: source order inside the student, days never decrease
        milli = round(ex.days * 1000)
        sid = ex.native_session_id
        if user.last_milli is None:
            user.first_days = ex.days
        else:
            if milli < user.last_milli:
                flags.append(FLAG_DAYS_DECREASE)
                user.decreases += 1
                stats.days_decreases += 1
            elif milli == user.last_milli:
                user.ties += 1
                stats.ties += 1
                if sid != user.last_session:
                    stats.ties_cross_session += 1
        user.last_milli = milli
        user.last_days = ex.days
        if sid != user.last_session:
            user.session_index += 1
            self.sessions += 1
            if not _ID_RE.match(sid):
                self.sessions_escaped += 1
            user.last_session = sid
        sequence_index = user.seq
        user.seq += 1
        # identical record signature (as Gate A: student, days, format, client, session type,
        # time and the WORD sequence; pos, morph and dependencies are not part of it)
        signature = (
            ex.days_text,
            ex.format,
            ex.client,
            ex.session,
            ex.time_text,
            str(item.words_id),
        )
        previous = user.signatures.get(signature)
        if previous is None:
            user.signatures[signature] = labels
        else:
            flags.append(FLAG_IDENTICAL_SIGNATURE)
            if previous == labels:
                stats.identical_signature_same_labels += 1
        n_errors = None if y is None else labels.count("1")
        return SlamExerciseRecord(
            attempt_id=attempt_id(self.track, native, occurrence),
            native_exercise_id=native,
            student_id=user.student_id,
            track=self.track,
            partition=pf.partition,
            track_history_complete=self.plan.history_complete,
            source_file=pf.path,
            source_sha256=pf.sha256 or "",
            line_offset=ex.line_no,
            sequence_index=sequence_index,
            session_index=user.session_index,
            session_type=ex.session,
            client=ex.client,
            format=ex.format,
            countries=ex.countries,
            days=ex.days,
            time=ex.time,
            time_text=None if ex.time is not None or ex.time_text == "null" else ex.time_text,
            duration_seconds=duration_of(ex.time),
            n_tokens=len(ex.tokens),
            token_error_labels=labels,
            n_token_errors=n_errors,
            y_exercise=y,
            item_key=item.key,
            item_prompt=ex.prompt,
            flags=tuple(sorted(set(flags))),
        )

    # -- partitions

    def _ingest_partition(self, pf: PartitionFile, part_index: int, verify: bool) -> None:
        self.on_step(f"parse {pf.path}")
        key_path = self.source / pf.key_path if pf.key_path else None
        selected = self.selected
        reader = PartitionReader(
            self.source / pf.path,
            label=pf.path,
            key_path=key_path,
            label_column=pf.partition == "train",
            user_filter=(lambda u: u in selected) if selected is not None else None,
        )
        stats = self.pstats.setdefault(pf.partition, PartitionStats(pf.partition))
        ranges = self.ranges.setdefault(pf.partition, {})
        self.spill_dir.mkdir(parents=True, exist_ok=True)
        spill_path = self.spill_dir / f"{self.track}.{pf.partition}.spill"
        position = 0
        seen_here: set[int] = set()
        last_user = -1
        first_partition_limit = self.selected is None and self.limit_users is not None
        chosen: set[str] = set()
        with spill_path.open("wb") as spill:
            for ex in reader:
                if first_partition_limit:
                    assert self.limit_users is not None
                    if ex.user not in chosen and len(chosen) >= self.limit_users:
                        break
                    chosen.add(ex.user)
                user = self._user(ex.user)
                if user.index != last_user:
                    if user.index in seen_here:
                        stats.user_returns += 1
                    seen_here.add(user.index)
                    last_user = user.index
                item = self._item(ex)
                rec = self._record(ex, pf, user, item, stats)
                line = rec.model_dump_json().encode("utf-8")
                span = ranges.setdefault(user.index, [])
                if span and span[-1][1] == position:
                    span[-1][1] = position + len(line) + 1
                else:
                    span.append([position, position + len(line) + 1])
                spill.write(line)
                spill.write(b"\n")
                position += len(line) + 1
                user.counts[pf.partition] = user.counts.get(pf.partition, 0) + 1
                self._update_item(item, ex, rec, user, part_index)
                stats.add(
                    user_index=user.index,
                    fmt=ex.format,
                    n_tokens=rec.n_tokens,
                    labels=rec.token_error_labels,
                    y=rec.y_exercise,
                    flags=rec.flags,
                    days=ex.days,
                    time=ex.time,
                    client=ex.client,
                    session_type=ex.session,
                    has_prompt=ex.prompt is not None,
                )
        if first_partition_limit:
            self.selected = chosen
        verified: bool | None = None
        if reader.completed and verify:
            verified = reader.sha256 == pf.sha256
            if not verified:
                raise PipelineError(
                    f"{pf.path}: sha256 of the parsed bytes {reader.sha256} differs from the "
                    f"canonical map {pf.sha256}"
                )
        key_summary = reader.key_summary
        self.pinfo[pf.partition] = {
            "file": pf.path,
            "sha256": pf.sha256,
            "key_file": pf.key_path,
            "key_sha256": pf.key_sha256,
            "stream_sha256_verified": verified,
            "complete_read": reader.completed,
            "lines": reader.n_lines,
            "blocks": reader.n_blocks,
            "key": None if key_summary is None else dict(sorted(vars(key_summary).items())),
        }

    def _update_item(
        self, item: _Item, ex: ParsedExercise, rec: SlamExerciseRecord, user: _User, p: int
    ) -> None:
        item.n_exercises += 1
        item.users.add(user.index)
        item.first_partition = min(item.first_partition, p)
        item.last_partition = max(item.last_partition, p)
        if ex.prompt is not None:
            item.prompts[ex.prompt] += 1
        item.n_by_partition[p] += 1
        if rec.y_exercise is not None:
            item.labelled_by_partition[p] += 1
            item.y1_by_partition[p] += rec.y_exercise

    # -- outputs

    def run(self, verify: bool) -> TrackResult:
        for pf in self.plan.partitions:
            self._ingest_partition(pf, PARTITION_ORDER.index(pf.partition), verify)
        outputs = self._write_outputs()
        students = self._students()
        return TrackResult(
            track=self.track,
            plan=self.plan,
            stats=self._stats_json(),
            students=students,
            outputs=outputs,
            partitions=self.pinfo,
        )

    def _write_outputs(self) -> dict[str, dict[str, Any]]:
        track = self.track
        outputs: dict[str, dict[str, Any]] = {}
        ex_path = self.out / "exercises" / f"{track}.jsonl.gz"
        order = sorted(self.users.values(), key=lambda u: u.student_id)
        spills: dict[str, IO[bytes]] = {}
        try:
            for part in self.ranges:
                spills[part] = (self.spill_dir / f"{track}.{part}.spill").open("rb")
            rows = 0
            with fileio.atomic_gzip(ex_path) as out_handle:
                for user in order:
                    for part in PARTITION_ORDER:
                        spans = self.ranges.get(part, {}).get(user.index)
                        if not spans:
                            continue
                        handle = spills[part]
                        for start, end in spans:
                            handle.seek(start)
                            chunk = handle.read(end - start)
                            out_handle.write(chunk)
                            rows += chunk.count(b"\n")
        finally:
            for handle in spills.values():
                handle.close()
        for part in list(self.ranges):
            (self.spill_dir / f"{track}.{part}.spill").unlink(missing_ok=True)
        outputs["exercises"] = self._describe(ex_path, rows)

        item_path = self.out / "items" / f"{track}.jsonl.gz"
        item_rows = self._item_rows()
        n_items = fileio.write_jsonl_gz(
            item_path, (r.model_dump_json().encode() for r in item_rows)
        )
        outputs["items"] = self._describe(item_path, n_items)
        return outputs

    def _describe(self, path: Path, rows: int) -> dict[str, Any]:
        return {
            "path": path.relative_to(self.out).as_posix(),
            "rows": rows,
            "bytes": path.stat().st_size,
            "sha256": fileio.file_sha256(path),
        }

    def _item_rows(self) -> list[SlamItem]:
        rows: list[SlamItem] = []
        for item in sorted(self.items.values(), key=lambda i: i.key):
            prompt: str | None = None
            if item.prompts:  # most frequent text; ties: lexicographically smallest
                prompt = sorted(item.prompts.items(), key=lambda kv: (-kv[1], kv[0]))[0][0]
            rows.append(
                SlamItem(
                    item_key=item.key,
                    track=self.track,
                    format=item.fmt,
                    prompt_text=prompt,
                    n_prompt_variants=len(item.prompts),
                    tokens=tuple(
                        SlamToken(word=w, pos=p, morph=m, dep_label=d, dep_head=canonical_head(h))
                        for w, p, m, d, h in item.tokens
                    ),
                    n_tokens=len(item.tokens),
                    n_exercises=item.n_exercises,
                    first_partition=PARTITION_ORDER[item.first_partition],
                    last_partition=PARTITION_ORDER[item.last_partition],
                    n_users=len(item.users),
                )
            )
        return rows

    def _students(self) -> list[SlamStudent]:
        rows: list[SlamStudent] = []
        for user in sorted(self.users.values(), key=lambda u: u.student_id):
            present = tuple(p for p in PARTITION_ORDER if p in user.counts)
            rows.append(
                SlamStudent(
                    student_id=user.student_id,
                    track=self.track,
                    user_key=user.user_key,
                    partitions_present=present,
                    history_complete=self.plan.history_complete and PARTITION_ORDER[0] in present,
                    n_exercises={p: user.counts[p] for p in present},
                    n_exercises_total=sum(user.counts.values()),
                    first_days=user.first_days,
                    last_days=user.last_days,
                    n_same_days_ties=user.ties,
                    n_days_decreases=user.decreases,
                )
            )
        return rows

    def _stats_json(self) -> dict[str, Any]:
        labels = band_labels(self.bounds)
        item_level: dict[str, Any] = {}
        for p_index, part in enumerate(PARTITION_ORDER):
            if part not in self.pstats:
                continue
            by_band: dict[str, list[tuple[float, int]]] = {label: [] for label in labels}
            pooled: dict[str, list[int]] = {label: [0, 0] for label in labels}
            for item in self.items.values():
                n = len(item.tokens)
                b = band_index(n, self.bounds)
                if b is None:
                    continue
                labelled = item.labelled_by_partition[p_index]
                if labelled >= ITEM_LEVEL_MIN_EXERCISES:
                    rate = item.y1_by_partition[p_index] / labelled
                    by_band[labels[b]].append((rate, labelled))
                pooled[labels[b]][0] += item.labelled_by_partition[p_index]
                pooled[labels[b]][1] += item.y1_by_partition[p_index]
            item_level[part] = {
                label: {
                    "items_with_min_support": len(vals),
                    "mean_item_rate": round(statistics.fmean(v[0] for v in vals), 6)
                    if vals
                    else None,
                    "median_item_rate": round(statistics.median(v[0] for v in vals), 6)
                    if vals
                    else None,
                    "labelled_exercises_in_these_items": sum(v[1] for v in vals),
                    "labelled_exercises_all_items": pooled[label][0],
                    "y1_all_items": pooled[label][1],
                }
                for label, vals in by_band.items()
            }
        return {
            "track": self.track,
            "partitions_present": [p.partition for p in self.plan.partitions],
            "partitions_missing": list(self.plan.missing),
            "history_complete": self.plan.history_complete,
            "length_band_lower_bounds": list(self.bounds),
            "item_level_min_exercises": ITEM_LEVEL_MIN_EXERCISES,
            "users": len(self.users),
            "items": len(self.items),
            "word_sequences": len(self.word_ids),
            "word_sequence_format_pairs": len({(i.fmt, i.words_id) for i in self.items.values()}),
            "ids": {
                "users_failing_project_id_regex": self.users_escaped,
                "session_runs": self.sessions,
                "session_runs_failing_project_id_regex": self.sessions_escaped,
                "student_id_collisions": self.id_collisions,
                "duplicate_native_exercise_ids": self.duplicate_exercise_ids,
            },
            "partitions": {
                part: {**self.pstats[part].to_json(), **self.pinfo[part]}
                for part in PARTITION_ORDER
                if part in self.pstats
            },
            "item_level": item_level,
        }


# ---------------------------------------------------------------------------- run


@dataclass(frozen=True)
class ParseOptions:
    source: Path
    out: Path
    manifests: Path
    tracks: tuple[str, ...]
    limit_users: int | None = None
    verify_source: bool = True
    canonical_path: Path | None = None
    argv: tuple[str, ...] = ()


def _load_canonical(options: ParseOptions) -> tuple[CanonicalSources, str]:
    path = options.canonical_path or (options.manifests / "canonical-sources.json")
    data = path.read_bytes()
    return CanonicalSources.model_validate_json(data), hashlib.sha256(data).hexdigest()


def _merge_students(out: Path, new: list[SlamStudent], tracks: set[str]) -> int:
    """Write ``students.jsonl.gz``; rows of tracks not in this run are kept from the old file."""
    path = out / "students.jsonl.gz"
    rows = list(new)
    if path.exists():
        for old in fileio.read_jsonl_gz(path):
            if old.get("track") not in tracks:
                rows.append(SlamStudent.model_validate(old))
    rows.sort(key=lambda r: (r.track, r.student_id))
    return fileio.write_jsonl_gz(path, (r.model_dump_json().encode() for r in rows))


def run_parse(options: ParseOptions, on_step: Callable[[str], None] | None = None) -> int:
    """Run ``slam-parse``. Returns the exit code (0 ok, 3 if the source tree changed)."""
    step = on_step or (lambda _m: None)
    started = _time.perf_counter()
    config: ProjectConfig = load_config()
    canonical, canonical_sha = _load_canonical(options)
    for track in options.tracks:
        if track not in config.engineering_defaults.sources.slam_tracks:
            raise PipelineError(f"track {track!r} is not in engineering_defaults.sources")
    fileio.assert_outside(options.out, options.source)
    plans = plan_tracks(canonical, options.tracks)
    bounds = tuple(config.needs_empirical_validation.exercise_target.token_length_band_lower_bounds)
    full_read = options.limit_users is None
    tree_before = compute_tree_digest(options.source) if options.verify_source else None
    if tree_before is not None and tree_before != canonical.source_tree_sha256:
        step(
            "warning: source tree digest differs from canonical-sources.json "
            f"({tree_before} != {canonical.source_tree_sha256})"
        )
    results: list[TrackResult] = []
    for plan in plans:
        run = _TrackRun(
            plan,
            source=options.source,
            out=options.out,
            bounds=bounds,
            limit_users=options.limit_users,
            on_step=step,
        )
        result = run.run(verify=options.verify_source and full_read)
        fileio.atomic_write_bytes(
            options.out / "stats" / f"{plan.track}.json", fileio.dumps_json(result.stats)
        )
        results.append(result)
        step(f"{plan.track}: done, {run.sessions} session runs, {len(run.users)} users")
    with contextlib.suppress(OSError):
        (options.out / ".spill").rmdir()  # empty after every spill file was consumed
    n_students = _merge_students(
        options.out, [s for r in results for s in r.students], set(options.tracks)
    )
    tree_after = compute_tree_digest(options.source) if options.verify_source else None
    unchanged = tree_before == tree_after if options.verify_source else None
    manifest = _update_manifest(options, config, canonical, canonical_sha, results, n_students)
    fileio.atomic_write_bytes(options.out / "manifest.json", fileio.dumps_json(manifest))
    _write_run_sidecar(options, started, tree_before, tree_after, unchanged)
    if unchanged is False:
        print("ERROR: the source folder changed during the run", file=sys.stderr)
        return 3
    return 0


def _update_manifest(
    options: ParseOptions,
    config: ProjectConfig,
    canonical: CanonicalSources,
    canonical_sha: str,
    results: list[TrackResult],
    n_students: int,
) -> dict[str, Any]:
    path = options.out / "manifest.json"
    tracks: dict[str, Any] = {}
    if path.exists():
        previous = json.loads(path.read_bytes())
        tracks = {k: v for k, v in previous.get("tracks", {}).items() if k not in options.tracks}
    for result in results:
        tracks[result.track] = {
            "history_complete": result.plan.history_complete,
            "partitions_missing": list(result.plan.missing),
            "partitions": result.partitions,
            "outputs": result.outputs,
            "stats": fileio.file_sha256(options.out / "stats" / f"{result.track}.json"),
        }
    students_path = options.out / "students.jsonl.gz"
    return {
        "schema_version": SCHEMA_VERSION,
        "parser_version": PARSER_VERSION,
        "time_unit_assumption": TIME_UNIT_ASSUMPTION,
        "config_hash": config.config_hash(),
        "canonical_sources_sha256": canonical_sha,
        "source_tree_sha256": canonical.source_tree_sha256,
        "limit_users": options.limit_users,
        "students": {
            "path": "students.jsonl.gz",
            "rows": n_students,
            "bytes": students_path.stat().st_size,
            "sha256": fileio.file_sha256(students_path),
        },
        "tracks": dict(sorted(tracks.items())),
    }


def _write_run_sidecar(
    options: ParseOptions,
    started: float,
    before: str | None,
    after: str | None,
    unchanged: bool | None,
) -> None:
    commit, dirty = git_state(REPO_ROOT)
    sidecar = {
        "generated_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "python_version": platform.python_version(),
        "platform": platform.platform(),
        "git_commit": commit,
        "git_dirty": dirty,
        "runtime_seconds": round(_time.perf_counter() - started, 2),
        "peak_working_set_bytes": peak_working_set_bytes(),
        "source_tree_sha256_before": before,
        "source_tree_sha256_after": after,
        "source_tree_unchanged": unchanged,
        "tracks": list(options.tracks),
        "limit_users": options.limit_users,
        "argv": list(options.argv),
        "pid": os.getpid(),
    }
    fileio.atomic_write_bytes(options.out / "run.json", fileio.dumps_json(sidecar))
