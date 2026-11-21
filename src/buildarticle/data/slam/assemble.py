"""``slam-assemble``: join exercises with taxonomy annotations into validated offline events.

Input: ``exercises/{track}.jsonl.gz`` (sorted by student, then ``sequence_index``) and the
annotation rows of Agent T (``data/processed/taxonomy/annotations.jsonl.gz``)::

    {item_key, track, taxonomy_version, annotator_id, status: tagged | low_confidence |
     unclassifiable, tags: [{subject, confidence}], offline_training_subject | null,
     low_confidence: bool}

Output per track: ``events/{track}.jsonl.gz`` (M0 ``StudentEvent`` records, offline kind,
sorted by student then ``sequence_index``) and ``unannotated/{track}.jsonl.gz`` (every exercise
that could NOT become an event, with its reason). No tag is ever fabricated: an exercise whose
item is ``unclassifiable``, lacks an annotation or has an unusable one is reported, not tagged,
and an exercise without an observed ``Y`` (a missing token label) is never turned into an event.
The dropped exercises are gaps in the student's longitudinal record; they are counted per track
and partition, together with the share of an event's prior history that is missing.
"""

from __future__ import annotations

import hashlib
import json
import re
import time
from collections import Counter, defaultdict
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, ValidationError

from buildarticle.config import load_config
from buildarticle.config.loader import REPO_ROOT
from buildarticle.data.inventory import peak_working_set_bytes
from buildarticle.data.slam import fileio
from buildarticle.data.slam.ids import item_id
from buildarticle.data.slam.policy import (
    CLOCK_KIND,
    DATASET_NAME,
    PARTITION_ORDER,
    REASON_CHRONOLOGY,
    REASON_INVALID_ANNOTATION,
    REASON_INVALID_EVENT,
    REASON_LABEL_MISSING,
    REASON_NO_ANNOTATION,
    REASON_UNCLASSIFIABLE,
)
from buildarticle.data.slam.stats import describe
from buildarticle.schemas import HistoryIntegrityError, StudentEvent, validate_event_chronology

MICROS_PER_DAY_MILLI = 86_400_000
"""Microseconds in one thousandth of a day: ``days`` has at most 3 decimals."""


class AssemblyError(RuntimeError):
    """The annotation input is missing or ambiguous (not a per-exercise problem)."""


class AnnotationTag(BaseModel):
    model_config = ConfigDict(frozen=True, extra="ignore")

    subject: str
    confidence: float


class Annotation(BaseModel):
    """One row of ``annotations.jsonl.gz`` (Agent T). Unknown extra keys are ignored."""

    model_config = ConfigDict(frozen=True, extra="ignore")

    item_key: str
    track: str
    taxonomy_version: str
    annotator_id: str
    status: Literal["tagged", "low_confidence", "unclassifiable"]
    tags: tuple[AnnotationTag, ...] = ()
    offline_training_subject: str | None = None
    low_confidence: bool = False


def load_annotations(
    path: Path,
    track: str,
    *,
    taxonomy_version: str | None = None,
    annotator_id: str | None = None,
) -> dict[str, Annotation]:
    """Annotations of one track by ``item_key``; exactly one row per item after filtering."""
    if not path.is_file():
        raise AssemblyError(f"annotation file not found: {path}")
    found: dict[str, Annotation] = {}
    duplicates: set[str] = set()
    for row in fileio.read_jsonl_gz(path):
        if row.get("track") != track:
            continue
        ann = Annotation.model_validate(row)
        if taxonomy_version is not None and ann.taxonomy_version != taxonomy_version:
            continue
        if annotator_id is not None and ann.annotator_id != annotator_id:
            continue
        if ann.item_key in found:
            duplicates.add(ann.item_key)
        found[ann.item_key] = ann
    if duplicates:
        raise AssemblyError(
            f"{len(duplicates)} item(s) of {track} have several annotation rows; pass "
            "--taxonomy-version and --annotator-id to select exactly one per item"
        )
    return found


def timestamp_of(anchor: datetime, days: float) -> datetime:
    """``anchor + days`` exactly: ``days`` has at most 3 decimals (thousandths of a day)."""
    return anchor + timedelta(microseconds=round(days * 1000) * MICROS_PER_DAY_MILLI)


def classify(row: dict[str, Any], ann: Annotation | None) -> str | None:
    """Reason the exercise cannot become an event, or ``None`` if it can (pure, outcome-free
    except for the unavoidable requirement that an offline record has an observed response)."""
    if ann is None:
        return REASON_NO_ANNOTATION
    if ann.status == "unclassifiable":
        return REASON_UNCLASSIFIABLE
    subjects = [t.subject for t in ann.tags]
    if (
        not subjects
        or len(set(subjects)) != len(subjects)
        or ann.offline_training_subject is None
        or ann.offline_training_subject not in subjects
    ):
        return REASON_INVALID_ANNOTATION
    if row["y_exercise"] is None:
        return REASON_LABEL_MISSING
    return None


def record_ref_of(row: dict[str, Any], ann: Annotation, annotation_status: str | None) -> str:
    """``EventProvenance.record_ref``: source file and line, attempt, item, and the annotation
    provenance (taxonomy version, annotator, status) so a provisional tag is marked on the event."""
    ref = (
        f"{row['source_file']}:{row['line_offset']}"
        f"|attempt:{row['native_exercise_id']}|item:{row['item_key']}"
        f"|taxonomy:{ann.taxonomy_version}|annotator:{ann.annotator_id}"
    )
    if annotation_status is not None:
        ref += f"|annotation_status:{annotation_status}"
    return ref


def build_event(
    row: dict[str, Any],
    ann: Annotation,
    anchor: datetime,
    annotation_status: str | None = None,
) -> StudentEvent:
    """One validated offline ``StudentEvent`` (raises ``ValidationError`` if M0 rejects it).

    ``all_tags`` keeps the order of the annotation (Agent T orders by confidence, then taxonomy
    rank); it is not re-sorted here, because a tie-break by subject name would contradict the
    taxonomy-rank rule of spec 11.2.
    """
    return StudentEvent.model_validate(
        {
            "student_id": row["student_id"],
            "event_id": row["attempt_id"],
            "exercise_id": item_id(row["track"], row["item_key"]),
            "all_tags": tuple(t.subject for t in ann.tags),
            "offline_training_subject": ann.offline_training_subject,
            "offline_low_confidence": ann.low_confidence or ann.status == "low_confidence",
            "timestamp": timestamp_of(anchor, row["days"]),
            "response": row["y_exercise"],
            "duration_seconds": row["duration_seconds"],
            "source_actor": "dataset",
            "provenance": {
                "dataset": DATASET_NAME,
                "record_ref": record_ref_of(row, ann, annotation_status),
            },
            "taxonomy_version": ann.taxonomy_version,
            "clock_kind": CLOCK_KIND,
            "relative_days": row["days"],
            "sequence_index": row["sequence_index"],
            "session_index": row["session_index"],
        }
    )


def _unannotated_row(row: dict[str, Any], reason: str, detail: str | None = None) -> dict[str, Any]:
    out = {
        "attempt_id": row["attempt_id"],
        "student_id": row["student_id"],
        "track": row["track"],
        "partition": row["partition"],
        "sequence_index": row["sequence_index"],
        "item_key": row["item_key"],
        "reason": reason,
    }
    if detail is not None:
        out["detail"] = detail
    return out


def iter_students(rows: Iterator[dict[str, Any]]) -> Iterator[list[dict[str, Any]]]:
    """Group consecutive rows of one student (the exercise file is sorted by student)."""
    group: list[dict[str, Any]] = []
    for row in rows:
        if group and row["student_id"] != group[0]["student_id"]:
            yield group
            group = []
        group.append(row)
    if group:
        yield group


@dataclass
class _Coverage:
    total: Counter[str] = field(default_factory=Counter)
    emitted: Counter[str] = field(default_factory=Counter)
    dropped: dict[str, Counter[str]] = field(default_factory=lambda: defaultdict(Counter))
    students: int = 0
    students_without_events: int = 0
    students_chronology_quarantined: int = 0
    dropped_fraction: list[float] = field(default_factory=list)
    prior_missing_sum: float = 0.0
    prior_missing_n: int = 0
    tags_per_event: Counter[int] = field(default_factory=Counter)
    low_confidence_events: int = 0
    invalid_event_samples: list[str] = field(default_factory=list)
    statuses: Counter[str] = field(default_factory=Counter)
    items_total: int = 0
    history_complete: bool | None = None
    # what the dropped exercises look like (descriptive; never an input of the annotation)
    dropped_items: set[str] = field(default_factory=set)
    dropped_y: Counter[str] = field(default_factory=Counter)
    emitted_y: Counter[str] = field(default_factory=Counter)
    total_by_n: Counter[int] = field(default_factory=Counter)
    dropped_by_n: Counter[int] = field(default_factory=Counter)
    total_by_format: Counter[str] = field(default_factory=Counter)
    dropped_by_format: Counter[str] = field(default_factory=Counter)


GAP_THRESHOLDS = (0.0, 0.01, 0.05, 0.10, 0.25, 0.50)
"""Per-student dropped-fraction cut points of the coverage report (``>`` for 0, ``>=`` else)."""


def _gap_counts(fractions: list[float]) -> dict[str, int]:
    out: dict[str, int] = {}
    for cut in GAP_THRESHOLDS:
        key = ">0" if cut == 0.0 else f">={cut:g}"
        out[key] = sum(1 for f in fractions if (f > 0 if cut == 0.0 else f >= cut))
    return out


def assemble_track(
    track: str,
    exercises: Path,
    annotations: dict[str, Annotation],
    anchor: datetime,
    events_path: Path,
    unannotated_path: Path,
    annotation_status: str | None = None,
) -> dict[str, Any]:
    """Assemble one track; return its coverage statistics (JSON-ready)."""
    cov = _Coverage(items_total=len(annotations))
    for ann in annotations.values():
        cov.statuses[ann.status] += 1

    with (
        fileio.atomic_gzip(events_path) as ev_out,
        fileio.atomic_gzip(unannotated_path) as un_out,
    ):
        n_events = n_unannotated = 0
        for group in iter_students(fileio.read_jsonl_gz(exercises)):
            for is_event, line in _assemble_student(
                group, annotations, anchor, cov, annotation_status
            ):
                if is_event:
                    ev_out.write(line + b"\n")
                    n_events += 1
                else:
                    un_out.write(line + b"\n")
                    n_unannotated += 1
    total = sum(cov.total.values())
    dropped_by_reason: Counter[str] = Counter()
    for counter in cov.dropped.values():
        dropped_by_reason.update(counter)
    return {
        "track": track,
        "history_complete": cov.history_complete,
        "exercises": total,
        "events": n_events,
        "unannotated": n_unannotated,
        "coverage": round(n_events / total, 6) if total else None,
        "dropped_by_reason": dict(sorted(dropped_by_reason.items())),
        "by_partition": {
            part: {
                "exercises": cov.total[part],
                "events": cov.emitted[part],
                "dropped_by_reason": dict(sorted(cov.dropped[part].items())),
            }
            for part in PARTITION_ORDER
            if cov.total[part]
        },
        "students": cov.students,
        "students_without_events": cov.students_without_events,
        "students_chronology_quarantined": cov.students_chronology_quarantined,
        "per_student_dropped_fraction": describe(cov.dropped_fraction, extra=True),
        "students_with_any_gap": sum(1 for f in cov.dropped_fraction if f > 0),
        "students_with_more_than_half_dropped": sum(1 for f in cov.dropped_fraction if f > 0.5),
        "students_by_dropped_fraction": _gap_counts(cov.dropped_fraction),
        "mean_missing_share_of_prior_history": (
            round(cov.prior_missing_sum / cov.prior_missing_n, 6) if cov.prior_missing_n else None
        ),
        "events_by_n_tags": {str(k): v for k, v in sorted(cov.tags_per_event.items())},
        "low_confidence_events": cov.low_confidence_events,
        "annotation_statuses": dict(sorted(cov.statuses.items())),
        "annotated_items": cov.items_total,
        "taxonomy_versions": sorted({a.taxonomy_version for a in annotations.values()}),
        "annotator_ids": sorted({a.annotator_id for a in annotations.values()}),
        "distinct_unannotated_items": len(cov.dropped_items),
        "y_emitted": dict(sorted(cov.emitted_y.items())),
        "y_dropped": dict(sorted(cov.dropped_y.items())),
        "exercises_by_n_tokens": {str(k): v for k, v in sorted(cov.total_by_n.items())},
        "dropped_by_n_tokens": {str(k): v for k, v in sorted(cov.dropped_by_n.items())},
        "exercises_by_format": dict(sorted(cov.total_by_format.items())),
        "dropped_by_format": dict(sorted(cov.dropped_by_format.items())),
        "invalid_event_samples": cov.invalid_event_samples[:5],
        "events_sha256": fileio.file_sha256(events_path),
        "unannotated_sha256": fileio.file_sha256(unannotated_path),
        "events_bytes": events_path.stat().st_size,
        "unannotated_bytes": unannotated_path.stat().st_size,
    }


def _assemble_student(
    group: list[dict[str, Any]],
    annotations: dict[str, Annotation],
    anchor: datetime,
    cov: _Coverage,
    annotation_status: str | None = None,
) -> list[tuple[bool, bytes]]:
    """Decide every exercise of one student; return ``(is_event, JSON line)`` in source order."""
    cov.students += 1
    cov.history_complete = bool(group[0]["track_history_complete"])
    decisions: list[tuple[dict[str, Any], StudentEvent | None, str | None, str | None]] = []
    for row in group:
        ann = annotations.get(row["item_key"])
        reason = classify(row, ann)
        if reason is not None or ann is None:
            decisions.append((row, None, reason, None))
            continue
        try:
            decisions.append((row, build_event(row, ann, anchor, annotation_status), None, None))
        except ValidationError as exc:
            message = str(exc.errors()[0]["msg"])[:200]
            if len(cov.invalid_event_samples) < 5:
                cov.invalid_event_samples.append(message)
            decisions.append((row, None, REASON_INVALID_EVENT, message))
    events = [event for _, event, _, _ in decisions if event is not None]
    try:
        validate_event_chronology(events)
    except HistoryIntegrityError as exc:
        cov.students_chronology_quarantined += 1
        chronology_detail = str(exc)[:200]
        decisions = [
            (row, None, REASON_CHRONOLOGY, chronology_detail)
            if event is not None
            else (row, None, why, d)
            for row, event, why, d in decisions
        ]
    lines: list[tuple[bool, bytes]] = []
    missing = emitted = 0
    for seen, (row, event, reason, detail) in enumerate(decisions):
        # ``seen`` = exercises of this student before this one (source order)
        cov.total[row["partition"]] += 1
        cov.total_by_n[row["n_tokens"]] += 1
        cov.total_by_format[row["format"]] += 1
        y = row["y_exercise"]
        if event is not None:
            if seen:  # share of this event's prior history that is absent from the event stream
                cov.prior_missing_sum += missing / seen
                cov.prior_missing_n += 1
            emitted += 1
            cov.emitted[row["partition"]] += 1
            cov.emitted_y["labelled"] += 1 if y is not None else 0
            cov.emitted_y["y1"] += 1 if y == 1 else 0
            cov.tags_per_event[len(event.all_tags)] += 1
            cov.low_confidence_events += 1 if event.offline_low_confidence else 0
            lines.append((True, event.model_dump_json().encode("utf-8")))
        else:
            assert reason is not None
            missing += 1
            cov.dropped[row["partition"]][reason] += 1
            cov.dropped_items.add(row["item_key"])
            cov.dropped_by_n[row["n_tokens"]] += 1
            cov.dropped_by_format[row["format"]] += 1
            cov.dropped_y["labelled"] += 1 if y is not None else 0
            cov.dropped_y["y1"] += 1 if y == 1 else 0
            out = _unannotated_row(row, reason, detail)
            lines.append((False, json.dumps(out, sort_keys=True).encode("utf-8")))
    cov.dropped_fraction.append(missing / len(group))
    if not emitted:
        cov.students_without_events += 1
    return lines


# ---------------------------------------------------------------------------- provisional status

STATUS_PROVISIONAL_NOT_MET = "provisional_gate_b_not_met"
STATUS_GATE_B_MET = "gate_b_met"
STATUS_PROVISIONAL_UNKNOWN = "provisional_gate_b_unknown"
_VERDICT_RE = re.compile(r"\*\*Verdict: ([A-Z ]+)\*\*")


def _rel(path: Path) -> str:
    try:
        return path.resolve().relative_to(REPO_ROOT.resolve()).as_posix()
    except ValueError:
        return path.name


def describe_annotation_status(annotations: Path, gate_b_report: Path | None) -> dict[str, Any]:
    """Machine-readable status of the annotation table that feeds the events.

    ``annotation_status`` follows the Gate B verdict printed in the taxonomy report
    (``**Verdict: NOT MET**`` gives ``provisional_gate_b_not_met``); the annotator's own manifest
    (``annotations.manifest.json`` next to the table) is copied verbatim.
    """
    info: dict[str, Any] = {
        "annotations_file": _rel(annotations),
        "annotations_sha256": fileio.file_sha256(annotations) if annotations.is_file() else None,
        "annotations_manifest": None,
        "gate_b_report": None,
        "gate_b_report_sha256": None,
        "gate_b_verdict": None,
    }
    side = annotations.with_name("annotations.manifest.json")
    if side.is_file():
        info["annotations_manifest"] = json.loads(side.read_bytes())
    if gate_b_report is not None and gate_b_report.is_file():
        info["gate_b_report"] = _rel(gate_b_report)
        info["gate_b_report_sha256"] = fileio.file_sha256(gate_b_report)
        match = _VERDICT_RE.search(gate_b_report.read_text(encoding="utf-8"))
        info["gate_b_verdict"] = match.group(1).strip() if match else None
    verdict = info["gate_b_verdict"]
    if verdict == "NOT MET":
        info["annotation_status"] = STATUS_PROVISIONAL_NOT_MET
    elif verdict == "MET":
        info["annotation_status"] = STATUS_GATE_B_MET
    else:
        info["annotation_status"] = STATUS_PROVISIONAL_UNKNOWN
    return info


@dataclass(frozen=True)
class AssembleOptions:
    interim: Path
    out: Path
    annotations: Path
    tracks: tuple[str, ...]
    taxonomy_version: str | None = None
    annotator_id: str | None = None
    gate_b_report: Path | None = None


def run_assemble(options: AssembleOptions, on_step: Callable[[str], None] | None = None) -> int:
    step = on_step or (lambda _m: None)
    started = time.perf_counter()
    config = load_config()
    anchor = config.engineering_defaults.sources.slam_synthetic_time_anchor
    status_info = describe_annotation_status(options.annotations, options.gate_b_report)
    annotation_status = status_info["annotation_status"]
    manifest_path = options.out / "assembly-manifest.json"
    tracks: dict[str, Any] = {}
    if manifest_path.exists():
        previous = json.loads(manifest_path.read_bytes())
        tracks = {k: v for k, v in previous.get("tracks", {}).items() if k not in options.tracks}
    for track in options.tracks:
        step(f"assemble {track}")
        annotations = load_annotations(
            options.annotations,
            track,
            taxonomy_version=options.taxonomy_version,
            annotator_id=options.annotator_id,
        )
        tracks[track] = assemble_track(
            track,
            options.interim / "exercises" / f"{track}.jsonl.gz",
            annotations,
            anchor,
            options.out / "events" / f"{track}.jsonl.gz",
            options.out / "unannotated" / f"{track}.jsonl.gz",
            annotation_status,
        )
    manifest = {
        "schema_version": 1,
        "dataset": DATASET_NAME,
        "clock_kind": CLOCK_KIND,
        "synthetic_time_anchor": anchor.isoformat(),
        "config_hash": config.config_hash(),
        **status_info,
        "annotations_taxonomy_version_filter": options.taxonomy_version,
        "annotations_annotator_filter": options.annotator_id,
        "tracks": dict(sorted(tracks.items())),
    }
    fileio.atomic_write_bytes(manifest_path, fileio.dumps_json(manifest))
    digest = hashlib.sha256(manifest_path.read_bytes()).hexdigest()
    run = {
        "generated_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "runtime_seconds": round(time.perf_counter() - started, 2),
        "peak_working_set_bytes": peak_working_set_bytes(),
        "tracks": list(options.tracks),
        "manifest_sha256": digest,
    }
    fileio.atomic_write_bytes(options.out / "assembly-run.json", fileio.dumps_json(run))
    step(f"assembly manifest sha256 {digest}; annotation_status {annotation_status}")
    return 0
