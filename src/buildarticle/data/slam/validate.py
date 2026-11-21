"""``slam-validate``: integrity checks of the parse output against Gate A and against itself.

Every check re-reads the written files (the exercise file is re-parsed from disk, not trusted
from memory), so it validates what a downstream agent will actually read:

* counts per track and partition against ``data/manifests/source-profile.json`` (Gate A);
* label alignment (key ids matched in order, nothing missing, nothing extra);
* user contiguity and chronology: students sorted, ``sequence_index`` 0..n-1, ``days`` never
  decreasing in the final order, official partitions in the order train, dev, test;
* no repeated exercise id, ``Y_exercise`` equal to ``max(token_error_labels)``, ``n_tokens``
  equal to the label length, every ``item_key`` present in the item table;
* the flag counters recomputed from the rows equal those of the parse statistics;
* item and student tables consistent with the exercises;
* the artefact digests equal those in the manifest (determinism digest) and, optionally, the
  source tree is unchanged.
"""

from __future__ import annotations

import hashlib
import json
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from buildarticle.data.inventory import CanonicalSources, compute_tree_digest
from buildarticle.data.slam import fileio
from buildarticle.data.slam.parser import y_of
from buildarticle.data.slam.policy import (
    FLAG_DAYS_DECREASE,
    FLAG_MULTI_COUNTRY,
    FLAG_TIME_NEGATIVE,
    FLAG_TIME_NULL,
    FLAG_TIME_ZERO,
    PARTITION_ORDER,
)
from buildarticle.data.sources import SourceProfile


@dataclass
class Check:
    name: str
    ok: bool
    detail: str


class Checks:
    def __init__(self) -> None:
        self.items: list[Check] = []

    def add(self, name: str, ok: bool, detail: str = "") -> None:
        self.items.append(Check(name, ok, detail))

    def expect(self, name: str, actual: object, expected: object) -> None:
        self.add(name, actual == expected, f"actual={actual!r} expected={expected!r}")

    @property
    def failed(self) -> list[Check]:
        return [c for c in self.items if not c.ok]


@dataclass(frozen=True)
class ValidateOptions:
    interim: Path
    manifests: Path
    source: Path
    tracks: tuple[str, ...]
    verify_source: bool = False
    profile_path: Path | None = None
    require_profile: bool = True
    events: bool = False
    processed: Path | None = None
    annotations: Path | None = None
    taxonomy: Path | None = None
    """A full run must be comparable with Gate A; synthetic runs have no profile."""


def determinism_digest(interim: Path, manifest: dict[str, Any], tracks: tuple[str, ...]) -> str:
    """SHA-256 over ``name \\0 sha256`` of every artefact of ``tracks`` plus the student index."""
    digest = hashlib.sha256()
    rows: list[tuple[str, str]] = [("students", fileio.file_sha256(interim / "students.jsonl.gz"))]
    for track in tracks:
        for kind, out in sorted(manifest["tracks"][track]["outputs"].items()):
            rows.append((f"{track}/{kind}", fileio.file_sha256(interim / out["path"])))
        rows.append((f"{track}/stats", fileio.file_sha256(interim / "stats" / f"{track}.json")))
    for name, sha in sorted(rows):
        digest.update(f"{name}\0{sha}\n".encode())
    return digest.hexdigest()


def _check_artifacts(
    checks: Checks, interim: Path, manifest: dict[str, Any], tracks: tuple[str, ...]
) -> None:
    students = manifest["students"]
    checks.expect(
        "manifest: students.jsonl.gz sha256",
        fileio.file_sha256(interim / students["path"]),
        students["sha256"],
    )
    for track in tracks:
        entry = manifest["tracks"][track]
        for kind, out in sorted(entry["outputs"].items()):
            checks.expect(
                f"manifest: {track} {kind} sha256",
                fileio.file_sha256(interim / out["path"]),
                out["sha256"],
            )
        checks.expect(
            f"manifest: {track} stats sha256",
            fileio.file_sha256(interim / "stats" / f"{track}.json"),
            entry["stats"],
        )


def _check_profile(
    checks: Checks, profile: SourceProfile, stats: dict[str, Any], track: str
) -> None:
    files = {f.partition: f for f in profile.slam.files if f.track == track}
    for part, st in stats["partitions"].items():
        gate = files.get(part)
        if gate is None:
            checks.add(f"gate A: {track}/{part} present in the profile", False, "no profile row")
            continue
        label = f"gate A: {track}/{part}"
        checks.expect(f"{label} exercises", st["exercises"], gate.exercises)
        checks.expect(f"{label} tokens", st["tokens"], gate.tokens)
        checks.expect(f"{label} users", st["users"], gate.users)
        checks.expect(f"{label} Y=1 exercises", st["y"].get("1", 0), gate.exercises_y1)
        checks.expect(
            f"{label} token labels 1", st["token_labels"].get("1", 0), gate.tokens_label_1
        )
        flags = st["flags"]
        checks.expect(f"{label} time null", flags.get(FLAG_TIME_NULL, 0), gate.time_null)
        checks.expect(
            f"{label} time negative", flags.get(FLAG_TIME_NEGATIVE, 0), gate.time_negative
        )
        checks.expect(f"{label} time zero", flags.get(FLAG_TIME_ZERO, 0), gate.time_zero)
        checks.expect(
            f"{label} multi-country", flags.get(FLAG_MULTI_COUNTRY, 0), gate.multi_country_exercises
        )
        checks.expect(
            f"{label} users returning after other users",
            st["user_returns"],
            gate.ordering.users_returning_after_other_users,
        )
        checks.expect(
            f"{label} days decreases (partition order)",
            st["days_decreases"],
            gate.ordering.days_decreases,
        )
        if gate.key_alignment is not None:
            key = st["key"]
            ka = gate.key_alignment
            checks.expect(
                f"{label} key ids matched in order", key["matched_in_order"], ka.matched_ids
            )
            checks.expect(f"{label} key id mismatches", key["out_of_order"], ka.id_mismatches)
            checks.expect(
                f"{label} tokens without key line",
                key["tokens_without_key"],
                ka.tokens_without_key_line,
            )
            checks.expect(f"{label} extra key lines", key["unused_key_ids"], ka.extra_key_lines)
        checks.expect(f"{label} missing labels", st["y"].get("missing", 0), 0)
    checks.expect(
        f"gate A: {track} partitions present",
        stats["partitions_present"],
        [p for p in PARTITION_ORDER if p in files],
    )


def _check_exercises(
    checks: Checks, interim: Path, track: str, stats: dict[str, Any], history_complete: bool
) -> dict[str, Any]:
    """Re-read one track's exercise file; return facts used by the table checks."""
    items = {
        row["item_key"]: row
        for row in fileio.read_jsonl_gz(interim / "items" / f"{track}.jsonl.gz")
    }
    item_order = sorted(items)
    checks.add(
        f"{track}: item table sorted and unique",
        list(items) == item_order,
        f"{len(items)} items",
    )
    attempt_ids: set[str] = set()
    per_student: dict[str, dict[str, Any]] = {}
    item_users: dict[str, set[str]] = {k: set() for k in items}
    item_counts: Counter[str] = Counter()
    flag_counts: dict[str, Counter[str]] = {p: Counter() for p in PARTITION_ORDER}
    ex_by_part: Counter[str] = Counter()
    violations: Counter[str] = Counter()
    last_student = ""
    closed: set[str] = set()
    item_words = {key: tuple(t["word"] for t in item["tokens"]) for key, item in items.items()}
    words_repeats: Counter[str] = Counter()
    words_seen: set[tuple[Any, ...]] = set()
    words_part = ""
    words_student = ""
    cur: dict[str, Any] | None = None
    for row in fileio.read_jsonl_gz(interim / "exercises" / f"{track}.jsonl.gz"):
        student = row["student_id"]
        if student != last_student:
            if student in closed:
                violations["student_not_contiguous"] += 1
            if student <= last_student and last_student:
                violations["students_not_sorted"] += 1
            closed.add(last_student)
            last_student = student
            cur = {
                "n": 0,
                "parts": Counter(),
                "last_days": None,
                "last_session": 0,
                "last_part": -1,
                "first_days": row["days"],
                "ties": 0,
                "decreases": 0,
            }
            per_student[student] = cur
        assert cur is not None
        if row["attempt_id"] in attempt_ids:
            violations["duplicate_attempt_id"] += 1
        attempt_ids.add(row["attempt_id"])
        if row["sequence_index"] != cur["n"]:
            violations["sequence_index_not_contiguous"] += 1
        if cur["last_days"] is not None:
            if row["days"] < cur["last_days"]:
                violations["days_decrease"] += 1
                cur["decreases"] += 1
            elif row["days"] == cur["last_days"]:
                cur["ties"] += 1
        if row["session_index"] not in (cur["last_session"], cur["last_session"] + 1):
            violations["session_index_jump"] += 1
        if student != words_student or row["partition"] != words_part:
            words_seen = set()
            words_student, words_part = student, row["partition"]
        words_signature = (
            row["days"],
            row["format"],
            row["client"],
            row["session_type"],
            row["time"],
            item_words.get(row["item_key"]),
        )
        if words_signature in words_seen:
            words_repeats[row["partition"]] += 1
        words_seen.add(words_signature)
        part_ix = PARTITION_ORDER.index(row["partition"])
        if part_ix < cur["last_part"]:
            violations["partition_order"] += 1
        labels = row["token_error_labels"]
        if row["y_exercise"] != y_of(labels):
            violations["y_not_max_of_labels"] += 1
        if row["n_tokens"] != len(labels):
            violations["n_tokens_not_label_length"] += 1
        if row["item_key"] not in items:
            violations["item_key_unknown"] += 1
        else:
            item_counts[row["item_key"]] += 1
            item_users[row["item_key"]].add(student)
        if row["track_history_complete"] != history_complete:
            violations["track_history_complete_wrong"] += 1
        for flag in row["flags"]:
            flag_counts[row["partition"]][flag] += 1
        ex_by_part[row["partition"]] += 1
        cur["n"] += 1
        cur["parts"][row["partition"]] += 1
        cur["last_days"] = row["days"]
        cur["last_session"] = row["session_index"]
        cur["last_part"] = part_ix
    for name in (
        "student_not_contiguous",
        "students_not_sorted",
        "duplicate_attempt_id",
        "sequence_index_not_contiguous",
        "days_decrease",
        "session_index_jump",
        "partition_order",
        "y_not_max_of_labels",
        "n_tokens_not_label_length",
        "item_key_unknown",
        "track_history_complete_wrong",
    ):
        checks.expect(f"{track}: {name} violations", violations[name], 0)
    for part in PARTITION_ORDER:
        if part in stats["partitions"]:
            st = stats["partitions"][part]
            checks.expect(f"{track}/{part}: exercise rows", ex_by_part[part], st["exercises"])
            for flag, count in st["flags"].items():
                if flag == FLAG_DAYS_DECREASE:
                    continue
                checks.expect(f"{track}/{part}: flag {flag}", flag_counts[part][flag], count)
    bad_items = sum(
        1
        for key, item in items.items()
        if item["n_exercises"] != item_counts[key]
        or item["n_users"] != len(item_users[key])
        or item["n_tokens"] != len(item["tokens"])
    )
    checks.expect(f"{track}: item rows consistent with exercises", bad_items, 0)
    checks.expect(f"{track}: sum of item n_exercises", sum(item_counts.values()), len(attempt_ids))
    return {
        "words_signature_repeats": dict(words_repeats),
        "students": per_student,
        "exercises": len(attempt_ids),
        "violations": dict(violations),
    }


def _check_students(
    checks: Checks, interim: Path, facts: dict[str, dict[str, Any]], complete: dict[str, bool]
) -> None:
    rows = list(fileio.read_jsonl_gz(interim / "students.jsonl.gz"))
    keys = [(r["track"], r["student_id"]) for r in rows]
    checks.add("students: sorted by (track, student_id) and unique", keys == sorted(set(keys)), "")
    by_track: dict[str, list[dict[str, Any]]] = {}
    for row in rows:
        by_track.setdefault(row["track"], []).append(row)
    for track, track_facts in facts.items():
        students = track_facts["students"]
        track_rows = by_track.get(track, [])
        checks.expect(f"{track}: student rows", len(track_rows), len(students))
        mismatches = 0
        incomplete_wrong = 0
        for row in track_rows:
            fact = students.get(row["student_id"])
            if (
                fact is None
                or row["n_exercises_total"] != fact["n"]
                or row["n_exercises"] != dict(fact["parts"])
                or row["first_days"] != fact["first_days"]
                or row["last_days"] != fact["last_days"]
                or row["n_same_days_ties"] != fact["ties"]
                or row["n_days_decreases"] != fact["decreases"]
            ):
                mismatches += 1
            expected_complete = complete[track] and "train" in row["partitions_present"]
            if row["history_complete"] != expected_complete:
                incomplete_wrong += 1
        checks.expect(f"{track}: student rows consistent with exercises", mismatches, 0)
        checks.expect(f"{track}: history_complete follows the canonical map", incomplete_wrong, 0)


def run_validate(
    options: ValidateOptions, on_step: Callable[[str], None] | None = None
) -> tuple[Checks, str]:
    """Run every check; returns the checks and the determinism digest."""
    step = on_step or (lambda _m: None)
    checks = Checks()
    manifest_path = options.interim / "manifest.json"
    if not manifest_path.is_file():
        checks.add("manifest exists", False, str(manifest_path))
        return checks, ""
    manifest = json.loads(manifest_path.read_bytes())
    tracks = tuple(t for t in options.tracks if t in manifest["tracks"])
    for missing in set(options.tracks) - set(tracks):
        checks.add(f"manifest lists track {missing}", False, "run slam-parse first")
    _check_artifacts(checks, options.interim, manifest, tracks)
    profile = None
    profile_path = options.profile_path or (options.manifests / "source-profile.json")
    full_run = manifest.get("limit_users") is None
    if full_run and profile_path.is_file():
        profile = SourceProfile.model_validate_json(profile_path.read_bytes())
    elif not full_run or not options.require_profile:
        checks.add("gate A counts compared", True, "skipped")
    else:
        checks.add("gate A counts compared", False, f"missing {profile_path}")
    facts: dict[str, dict[str, Any]] = {}
    complete: dict[str, bool] = {}
    for track in tracks:
        step(f"validate {track}")
        stats = json.loads((options.interim / "stats" / f"{track}.json").read_bytes())
        complete[track] = bool(stats["history_complete"])
        if profile is not None:
            _check_profile(checks, profile, stats, track)
        checks.expect(
            f"{track}: history_complete equals manifest",
            complete[track],
            manifest["tracks"][track]["history_complete"],
        )
        facts[track] = _check_exercises(checks, options.interim, track, stats, complete[track])
    if profile is not None:
        for track, track_facts in facts.items():
            for gate in (f for f in profile.slam.files if f.track == track):
                checks.expect(
                    f"gate A: {track}/{gate.partition} identical signatures (recomputed from rows)",
                    track_facts["words_signature_repeats"].get(gate.partition, 0),
                    gate.repeats.identical_record_signature_repeats,
                )
    _check_students(checks, options.interim, facts, complete)
    if options.events:
        from buildarticle.data.slam.validate_events import check_events

        assert options.processed and options.annotations and options.taxonomy
        check_events(
            checks,
            interim=options.interim,
            processed=options.processed,
            annotations_path=options.annotations,
            taxonomy_path=options.taxonomy,
            tracks=tracks,
            profile=profile,
            students_file_complete=complete,
            step=step,
        )
    if options.verify_source:
        step("source tree digest")
        canonical = CanonicalSources.model_validate_json(
            (options.manifests / "canonical-sources.json").read_bytes()
        )
        checks.expect(
            "source tree unchanged since Gate A",
            compute_tree_digest(options.source),
            canonical.source_tree_sha256,
        )
    digest = determinism_digest(options.interim, manifest, tracks)
    return checks, digest
