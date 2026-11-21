"""Integrity checks of the assembled events (``slam-validate --events``).

Everything is re-derived from the facts, not from the assembler's memory:

* the exercise file, the event file and the ``unannotated`` file are walked in lockstep: every
  exercise must appear in exactly one of the two outputs, in source order (counts reconcile and
  equal Gate A);
* every event is validated again as a ``StudentEvent`` and compared field by field with its
  exercise row (response equals ``max(token labels)`` recomputed from the label string,
  ``timestamp = anchor + relative days`` computed with a different formula than the assembler,
  ``sequence_index`` strictly increasing per student, ids unique);
* chronology is re-validated per student with ``validate_event_chronology``;
* the offline attribution rule is re-verified on every event against the raw annotation row and the
  frozen taxonomy rank: the subject is the highest-confidence tag, ties to the smaller rank, and is
  a member of ``all_tags``;
* the annotation table contains no outcome-like field (an allow-list of keys), has exactly one row
  per item of the item table, and every routed exercise has a justified reason.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Callable
from datetime import timedelta
from pathlib import Path
from typing import Any

from buildarticle.config import load_config
from buildarticle.data.slam import fileio
from buildarticle.data.slam.assemble import STATUS_GATE_B_MET, STATUS_PROVISIONAL_NOT_MET
from buildarticle.data.slam.ids import item_id
from buildarticle.data.slam.policy import (
    DATASET_NAME,
    REASON_LABEL_MISSING,
    REASON_NO_ANNOTATION,
    REASON_UNCLASSIFIABLE,
)
from buildarticle.data.slam.validate import Checks
from buildarticle.data.sources import SourceProfile
from buildarticle.schemas import HistoryIntegrityError, StudentEvent, validate_event_chronology

ANNOTATION_KEYS = frozenset(
    {
        "annotator_id",
        "evidence",
        "item_key",
        "low_confidence",
        "offline_training_subject",
        "status",
        "tags",
        "taxonomy_version",
        "track",
    }
)
"""Allow-list: content, provenance and confidence only. No outcome, user, time or partition."""
FORBIDDEN_FRAGMENTS = ("label", "outcome", "response", "error", "correct", "days", "time", "user")
TAG_KEYS = frozenset({"subject", "confidence"})


def processed_digest(processed: Path, tracks: tuple[str, ...]) -> str:
    """SHA-256 over every assembled artefact of ``tracks`` (events, unannotated, manifest)."""
    digest = hashlib.sha256()
    names = [f"events/{t}.jsonl.gz" for t in tracks] + [f"unannotated/{t}.jsonl.gz" for t in tracks]
    names.append("assembly-manifest.json")
    for name in sorted(names):
        digest.update(f"{name}\0{fileio.file_sha256(processed / name)}\n".encode())
    return digest.hexdigest()


def _rank_of(taxonomy: Path) -> dict[str, int]:
    data = json.loads(taxonomy.read_bytes())
    return {s["id"]: int(s["rank"]) for s in data["subjects"]}


def _expected_subject(tags: list[dict[str, Any]], rank: dict[str, int]) -> str | None:
    if not tags:
        return None
    best = max(tags, key=lambda t: (t["confidence"], -rank[t["subject"]]))
    return str(best["subject"])


def check_events(
    checks: Checks,
    *,
    interim: Path,
    processed: Path,
    annotations_path: Path,
    taxonomy_path: Path,
    tracks: tuple[str, ...],
    profile: SourceProfile | None,
    students_file_complete: dict[str, bool],
    step: Callable[[str], None],
) -> None:
    manifest_path = processed / "assembly-manifest.json"
    if not manifest_path.is_file():
        checks.add("events: assembly manifest exists", False, str(manifest_path))
        return
    manifest = json.loads(manifest_path.read_bytes())
    anchor = load_config().engineering_defaults.sources.slam_synthetic_time_anchor
    rank = _rank_of(taxonomy_path)
    status = manifest.get("annotation_status")
    checks.add(
        "events: manifest carries annotation_status",
        status in (STATUS_PROVISIONAL_NOT_MET, STATUS_GATE_B_MET, "provisional_gate_b_unknown"),
        f"annotation_status={status!r}",
    )
    checks.expect(
        "events: manifest annotations sha256 equals the table now on disk",
        manifest.get("annotations_sha256"),
        fileio.file_sha256(annotations_path),
    )
    for key in ("gate_b_report", "gate_b_report_sha256", "gate_b_verdict", "annotations_manifest"):
        checks.add(f"events: manifest records {key}", manifest.get(key) is not None, "")
    for track in tracks:
        if track not in manifest["tracks"]:
            checks.add(f"events: manifest lists {track}", False, "run slam-assemble first")
            continue
        step(f"validate events {track}")
        _check_track(
            checks,
            track=track,
            entry=manifest["tracks"][track],
            interim=interim,
            processed=processed,
            annotations_path=annotations_path,
            rank=rank,
            anchor=anchor,
            profile=profile,
            status=status,
            track_complete=students_file_complete.get(track),
        )


def _check_track(
    checks: Checks,
    *,
    track: str,
    entry: dict[str, Any],
    interim: Path,
    processed: Path,
    annotations_path: Path,
    rank: dict[str, int],
    anchor: Any,
    profile: SourceProfile | None,
    status: str | None,
    track_complete: bool | None,
) -> None:
    ev_path = processed / "events" / f"{track}.jsonl.gz"
    un_path = processed / "unannotated" / f"{track}.jsonl.gz"
    checks.expect(
        f"events {track}: events sha256", fileio.file_sha256(ev_path), entry["events_sha256"]
    )
    checks.expect(
        f"events {track}: unannotated sha256",
        fileio.file_sha256(un_path),
        entry["unannotated_sha256"],
    )
    # annotation table: allow-listed keys, one row per item, ranks known
    items = {r["item_key"] for r in fileio.read_jsonl_gz(interim / "items" / f"{track}.jsonl.gz")}
    ann: dict[str, dict[str, Any]] = {}
    bad_keys = bad_tag_keys = outcome_like = repeated = unknown_subject = 0
    for row in fileio.read_jsonl_gz(annotations_path):
        if row.get("track") != track:
            continue
        keys = set(row)
        bad_keys += 0 if keys <= ANNOTATION_KEYS else 1
        outcome_like += sum(1 for k in keys if any(f in k.lower() for f in FORBIDDEN_FRAGMENTS))
        for tag in row["tags"]:
            bad_tag_keys += 0 if set(tag) <= TAG_KEYS else 1
            unknown_subject += 0 if tag["subject"] in rank else 1
        repeated += 1 if row["item_key"] in ann else 0
        ann[row["item_key"]] = row
    checks.expect(f"events {track}: annotation rows outside the key allow-list", bad_keys, 0)
    checks.expect(f"events {track}: outcome-like annotation fields", outcome_like, 0)
    checks.expect(
        f"events {track}: annotation tag keys outside subject/confidence", bad_tag_keys, 0
    )
    checks.expect(
        f"events {track}: annotation subjects missing from the taxonomy", unknown_subject, 0
    )
    checks.expect(f"events {track}: items with several annotation rows", repeated, 0)
    checks.expect(f"events {track}: annotated items equal the item table", set(ann), items)

    viol: dict[str, int] = {}

    def bad(name: str, count: int = 1) -> None:
        viol[name] = viol.get(name, 0) + count

    events = fileio.read_jsonl_gz(ev_path)
    unannotated = fileio.read_jsonl_gz(un_path)
    next_ev = next(events, None)
    next_un = next(unannotated, None)
    event_ids: set[str] = set()
    attempt_ids: set[str] = set()
    n_ex = n_ev = n_un = 0
    stream: list[StudentEvent] = []
    stream_student = ""
    closed: set[str] = set()
    last_seq = -1
    reasons: dict[str, int] = {}

    def flush() -> None:
        if not stream:
            return
        try:
            validate_event_chronology(stream, require_observed=True)
        except HistoryIntegrityError:
            bad("chronology_invalid")
        stream.clear()

    for row in fileio.read_jsonl_gz(interim / "exercises" / f"{track}.jsonl.gz"):
        n_ex += 1
        attempt = row["attempt_id"]
        if attempt in attempt_ids:
            bad("attempt_id_repeated")
        attempt_ids.add(attempt)
        labels = row["token_error_labels"]
        y = None if "?" in labels else (1 if "1" in labels else 0)
        item = ann.get(row["item_key"])
        if next_ev is not None and next_ev["event_id"] == attempt:
            n_ev += 1
            ev_dict, next_ev = next_ev, next(events, None)
            if item is None or item["status"] == "unclassifiable":
                bad("event_without_usable_annotation")
                continue
            try:
                event = StudentEvent.model_validate(ev_dict)
            except ValueError:
                bad("event_not_a_valid_student_event")
                continue
            if event.event_id in event_ids:
                bad("event_id_repeated")
            event_ids.add(event.event_id)
            if event.student_id != stream_student:
                flush()
                if event.student_id in closed:
                    bad("student_not_contiguous")
                closed.add(stream_student)
                stream_student = event.student_id
                last_seq = -1
            stream.append(event)
            if event.sequence_index is None or event.sequence_index <= last_seq:
                bad("sequence_index_not_strictly_increasing")
            last_seq = event.sequence_index if event.sequence_index is not None else last_seq
            if event.sequence_index != row["sequence_index"]:
                bad("sequence_index_differs_from_facts")
            if event.session_index != row["session_index"]:
                bad("session_index_differs_from_facts")
            if event.student_id != row["student_id"]:
                bad("student_differs_from_facts")
            if event.exercise_id != item_id(track, row["item_key"]):
                bad("exercise_id_is_not_the_item")
            if y is None or event.response != y:
                bad("response_not_max_of_token_labels")
            if event.duration_seconds != row["duration_seconds"]:
                bad("duration_differs_from_facts")
            if (
                event.relative_days != row["days"]
                or event.clock_kind != "relative_synthetic_anchor"
            ):
                bad("relative_clock_differs_from_facts")
            milli = round(row["days"] * 1000)
            expected_time = anchor + timedelta(
                days=milli // 1000, milliseconds=(milli % 1000) * 86_400
            )
            if event.timestamp != expected_time:
                bad("timestamp_is_not_anchor_plus_days")
            if event.source_actor.value != "dataset" or event.target_content is not None:
                bad("not_an_offline_record")
            if any(
                v is not None
                for v in (event.lesson_id, event.day_index, event.slot_type, event.model_id)
            ):
                bad("runtime_only_field_set")
            prov = event.provenance
            if (
                prov is None
                or prov.dataset != DATASET_NAME
                or prov.record_ref is None
                or f"{row['source_file']}:{row['line_offset']}|" not in prov.record_ref
                or f"|item:{row['item_key']}" not in prov.record_ref
                or f"|taxonomy:{item['taxonomy_version']}|" not in prov.record_ref
                or (status is not None and f"|annotation_status:{status}" not in prov.record_ref)
            ):
                bad("provenance_incomplete")
            tag_subjects = tuple(t["subject"] for t in item["tags"])
            if event.all_tags != tag_subjects:
                bad("all_tags_differ_from_annotation")
            expected = _expected_subject(item["tags"], rank)
            if (
                event.offline_training_subject != expected
                or event.offline_training_subject != item["offline_training_subject"]
                or event.offline_training_subject not in event.all_tags
            ):
                bad("offline_subject_violates_rule")
            if event.offline_low_confidence != (
                bool(item["low_confidence"]) or item["status"] == "low_confidence"
            ):
                bad("low_confidence_flag_differs")
            if event.taxonomy_version != item["taxonomy_version"]:
                bad("taxonomy_version_differs")
        elif next_un is not None and next_un["attempt_id"] == attempt:
            n_un += 1
            un_dict, next_un = next_un, next(unannotated, None)
            reason = un_dict["reason"]
            reasons[reason] = reasons.get(reason, 0) + 1
            if un_dict["item_key"] != row["item_key"]:
                bad("unannotated_item_differs")
            justified = (
                (
                    reason == REASON_UNCLASSIFIABLE
                    and item is not None
                    and item["status"] == "unclassifiable"
                )
                or (reason == REASON_NO_ANNOTATION and item is None)
                or (reason == REASON_LABEL_MISSING and y is None)
            )
            if not justified:
                bad("unannotated_reason_not_justified")
        else:
            bad("exercise_in_neither_output")
    flush()
    if next_ev is not None or next_un is not None:
        bad("output_rows_without_exercise")
    names = (
        "attempt_id_repeated",
        "event_id_repeated",
        "event_not_a_valid_student_event",
        "event_without_usable_annotation",
        "chronology_invalid",
        "student_not_contiguous",
        "sequence_index_not_strictly_increasing",
        "sequence_index_differs_from_facts",
        "session_index_differs_from_facts",
        "student_differs_from_facts",
        "exercise_id_is_not_the_item",
        "response_not_max_of_token_labels",
        "duration_differs_from_facts",
        "relative_clock_differs_from_facts",
        "timestamp_is_not_anchor_plus_days",
        "not_an_offline_record",
        "runtime_only_field_set",
        "provenance_incomplete",
        "all_tags_differ_from_annotation",
        "offline_subject_violates_rule",
        "low_confidence_flag_differs",
        "taxonomy_version_differs",
        "unannotated_item_differs",
        "unannotated_reason_not_justified",
        "exercise_in_neither_output",
        "output_rows_without_exercise",
    )
    for name in names:
        checks.expect(f"events {track}: {name}", viol.get(name, 0), 0)
    checks.expect(f"events {track}: events + unannotated = exercises", n_ev + n_un, n_ex)
    checks.expect(f"events {track}: events equal the manifest", n_ev, entry["events"])
    checks.expect(f"events {track}: unannotated equal the manifest", n_un, entry["unannotated"])
    checks.expect(f"events {track}: exercises equal the manifest", n_ex, entry["exercises"])
    checks.expect(
        f"events {track}: reasons equal the manifest",
        dict(sorted(reasons.items())),
        entry["dropped_by_reason"],
    )
    if profile is not None:
        gate = sum(f.exercises for f in profile.slam.files if f.track == track)
        checks.expect(f"events {track}: exercises equal Gate A", n_ex, gate)
    checks.expect(
        f"events {track}: manifest history_complete", entry["history_complete"], track_complete
    )
    checks.add(
        f"events {track}: students left with an empty history",
        True,
        f"{entry['students_without_events']} of {entry['students']}",
    )
    checks.expect(
        f"events {track}: students quarantined for chronology",
        entry["students_chronology_quarantined"],
        0,
    )
