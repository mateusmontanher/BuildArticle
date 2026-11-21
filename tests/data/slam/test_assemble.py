"""``slam-assemble``: annotations joined into validated offline events, gaps reported."""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from buildarticle.config import load_config
from buildarticle.data.slam import fileio
from buildarticle.data.slam.assemble import (
    Annotation,
    AssembleOptions,
    AssemblyError,
    build_event,
    classify,
    load_annotations,
    run_assemble,
    timestamp_of,
)
from buildarticle.data.slam.ids import item_id, student_id
from buildarticle.data.slam.pipeline import ParseOptions, run_parse
from buildarticle.data.slam.report import render_assembly_report
from buildarticle.schemas import StudentEvent, group_by_history, validate_event_chronology
from tests.data.slam.synthetic import Ex, SyntheticSource, basic_source

ANCHOR = datetime(1970, 1, 1, tzinfo=UTC)


def words_of(item: dict[str, Any]) -> tuple[str, ...]:
    return tuple(t["word"] for t in item["tokens"])


def ann(
    item: dict[str, Any],
    *,
    status: str = "tagged",
    subjects: tuple[tuple[str, float], ...] = (("A", 0.9), ("B", 0.4)),
    subject: str | None = "A",
    low: bool = False,
    version: str = "tax-1",
    annotator: str = "ann-1",
) -> dict[str, Any]:
    return {
        "item_key": item["item_key"],
        "track": item["track"],
        "taxonomy_version": version,
        "annotator_id": annotator,
        "status": status,
        "tags": [{"subject": s, "confidence": c} for s, c in subjects],
        "offline_training_subject": subject,
        "low_confidence": low,
        "extra_column": "ignored",
    }


@pytest.fixture
def world(tmp_path: Path) -> tuple[SyntheticSource, Path]:
    src = basic_source(tmp_path / "w")
    out = tmp_path / "interim"
    assert run_parse(ParseOptions(src.source, out, src.manifests, ("en_es", "es_en"))) == 0
    return src, out


def write_annotations(path: Path, rows: list[dict[str, Any]]) -> Path:
    fileio.write_jsonl_gz(path, (json.dumps(r).encode() for r in rows))
    return path


def items_of(interim: Path, track: str) -> list[dict[str, Any]]:
    return list(fileio.read_jsonl_gz(interim / "items" / f"{track}.jsonl.gz"))


def assemble(
    interim: Path,
    tmp: Path,
    annotations: Path,
    tracks: tuple[str, ...] = ("en_es",),
    **kw: Any,
) -> Path:
    out = tmp / "processed"
    run_assemble(AssembleOptions(interim, out, annotations, tracks, **kw))
    return out


def events_of(out: Path, track: str = "en_es") -> list[StudentEvent]:
    return [
        StudentEvent.model_validate(r)
        for r in fileio.read_jsonl_gz(out / "events" / f"{track}.jsonl.gz")
    ]


def full_annotations(interim: Path, tmp: Path, track: str = "en_es") -> list[dict[str, Any]]:
    rows = []
    for item in items_of(interim, track):
        if words_of(item) == ("We", "go", "home"):
            rows.append(ann(item, status="unclassifiable", subjects=(), subject=None))
        elif words_of(item) == ("She", "runs"):
            continue  # never annotated
        elif words_of(item) == ("You", "are"):
            rows.append(
                ann(item, status="low_confidence", low=True, subjects=(("B", 0.3),), subject="B")
            )
        else:
            rows.append(ann(item))
    return rows


# ---------------------------------------------------------------- events


def test_events_are_valid_offline_student_events_with_synthetic_anchor(
    world: tuple[SyntheticSource, Path], tmp_path: Path
) -> None:
    _, interim = world
    path = write_annotations(tmp_path / "ann.jsonl.gz", full_annotations(interim, tmp_path))
    out = assemble(interim, tmp_path, path)
    events = events_of(out)
    rows = {r["attempt_id"]: r for r in fileio.read_jsonl_gz(interim / "exercises/en_es.jsonl.gz")}
    assert events
    anchor = load_config().engineering_defaults.sources.slam_synthetic_time_anchor
    assert anchor == ANCHOR
    for event in events:
        row = rows[event.event_id]
        assert event.source_actor.value == "dataset"
        assert event.offline_training_subject in event.all_tags
        assert event.target_content is None  # never fabricated for a historical attempt
        assert event.clock_kind == "relative_synthetic_anchor"
        assert event.relative_days == row["days"]
        assert event.timestamp == anchor + timedelta(days=row["days"])
        assert event.sequence_index == row["sequence_index"]
        assert event.session_index == row["session_index"]
        assert event.response == row["y_exercise"]
        assert event.duration_seconds == row["duration_seconds"]
        assert event.student_id == row["student_id"]
        assert event.exercise_id == item_id("en_es", row["item_key"])
        assert event.provenance is not None
        assert event.provenance.dataset == "slam-2018"
        assert event.provenance.record_ref is not None
        assert f"{row['source_file']}:{row['line_offset']}" in event.provenance.record_ref
        assert row["item_key"] in event.provenance.record_ref
        assert event.taxonomy_version == "tax-1"
        assert event.lesson_id is None and event.day_index is None  # no runtime-only fields
        assert event.model_id is None and event.score_when_selected is None


def test_low_confidence_flag_and_tag_order_follow_the_annotation(
    world: tuple[SyntheticSource, Path], tmp_path: Path
) -> None:
    _, interim = world
    rows = full_annotations(interim, tmp_path)
    path = write_annotations(tmp_path / "ann.jsonl.gz", rows)
    events = events_of(assemble(interim, tmp_path, path))
    low = [e for e in events if e.offline_low_confidence]
    assert low and all(e.offline_training_subject == "B" for e in low)
    normal = next(e for e in events if not e.offline_low_confidence)
    assert normal.all_tags == ("A", "B")  # confidence order, stable tie-break by subject


def test_events_sorted_by_student_then_sequence_and_chronology_valid(
    world: tuple[SyntheticSource, Path], tmp_path: Path
) -> None:
    _, interim = world
    path = write_annotations(tmp_path / "ann.jsonl.gz", full_annotations(interim, tmp_path))
    events = events_of(assemble(interim, tmp_path, path))
    keys = [(e.student_id, e.sequence_index) for e in events]
    assert keys == sorted(keys)
    groups = group_by_history(events)  # validates the chronology of every student
    assert len(groups) == 2
    for stream in groups.values():
        validate_event_chronology(stream, require_observed=True)


def test_unclassifiable_and_unannotated_items_get_no_tags_and_are_reported(
    world: tuple[SyntheticSource, Path], tmp_path: Path
) -> None:
    _, interim = world
    path = write_annotations(tmp_path / "ann.jsonl.gz", full_annotations(interim, tmp_path))
    out = assemble(interim, tmp_path, path)
    events = events_of(out)
    un = list(fileio.read_jsonl_gz(out / "unannotated" / "en_es.jsonl.gz"))
    reasons = sorted(r["reason"] for r in un)
    assert reasons == ["no_annotation", "unclassifiable", "unclassifiable"]
    assert len(events) + len(un) == 9 and len(events) == 6
    emitted_ids = {e.event_id for e in events}
    assert emitted_ids.isdisjoint(r["attempt_id"] for r in un)
    manifest = json.loads((out / "assembly-manifest.json").read_bytes())
    track = manifest["tracks"]["en_es"]
    assert track["events"] == 6 and track["unannotated"] == 3
    assert track["dropped_by_reason"] == {"no_annotation": 1, "unclassifiable": 2}
    assert track["history_complete"] is True
    assert track["students"] == 2 and track["students_with_any_gap"] == 1  # only uB
    assert track["coverage"] == pytest.approx(6 / 9, abs=1e-6)
    assert track["by_partition"]["train"] == {
        "exercises": 5,
        "events": 4,
        "dropped_by_reason": {"unclassifiable": 1},
    }
    assert track["mean_missing_share_of_prior_history"] is not None


def test_invalid_annotations_are_reported_not_repaired(
    world: tuple[SyntheticSource, Path], tmp_path: Path
) -> None:
    _, interim = world
    rows = []
    for item in items_of(interim, "en_es"):
        words = words_of(item)
        if words == ("We", "go", "home"):
            rows.append(ann(item, subject="Z"))  # subject not among the tags
        elif words == ("She", "runs"):
            rows.append(ann(item, subjects=(("A", 0.9), ("A", 0.5))))  # duplicate tag
        elif words == ("You", "are"):
            rows.append(ann(item, subjects=(("bad subject!", 1.0),), subject="bad subject!"))
        else:
            rows.append(ann(item))
    path = write_annotations(tmp_path / "ann.jsonl.gz", rows)
    out = assemble(interim, tmp_path, path)
    track = json.loads((out / "assembly-manifest.json").read_bytes())["tracks"]["en_es"]
    assert track["dropped_by_reason"]["invalid_annotation"] == 3  # Z + the duplicated tag x2
    assert track["dropped_by_reason"]["invalid_event"] == 1  # M0 rejects the subject id
    assert track["invalid_event_samples"]  # the reason is kept
    assert all("A" in e.all_tags for e in events_of(out))  # nothing was tagged by guesswork


def test_exercise_without_observed_y_is_never_an_event(
    world: tuple[SyntheticSource, Path], tmp_path: Path
) -> None:
    _, interim = world
    rows = list(fileio.read_jsonl_gz(interim / "exercises" / "en_es.jsonl.gz"))
    rows[0]["y_exercise"] = None
    rows[0]["token_error_labels"] = "?" * rows[0]["n_tokens"]
    mutated = tmp_path / "interim2"
    (mutated / "exercises").mkdir(parents=True)
    fileio.write_jsonl_gz(
        mutated / "exercises" / "en_es.jsonl.gz", (json.dumps(r).encode() for r in rows)
    )
    path = write_annotations(
        tmp_path / "ann.jsonl.gz", [ann(i) for i in items_of(interim, "en_es")]
    )
    out = assemble(mutated, tmp_path, path)
    un = list(fileio.read_jsonl_gz(out / "unannotated" / "en_es.jsonl.gz"))
    assert [r["reason"] for r in un] == ["label_missing"]
    assert rows[0]["attempt_id"] not in {e.event_id for e in events_of(out)}


def test_chronology_violation_quarantines_the_student_not_the_run(
    world: tuple[SyntheticSource, Path], tmp_path: Path
) -> None:
    _, interim = world
    rows = list(fileio.read_jsonl_gz(interim / "exercises" / "en_es.jsonl.gz"))
    first_student = rows[0]["student_id"]
    mine = [r for r in rows if r["student_id"] == first_student]
    mine[-1]["days"] = 0.0  # earlier than its predecessors: not a valid history
    mutated = tmp_path / "interim2"
    (mutated / "exercises").mkdir(parents=True)
    fileio.write_jsonl_gz(
        mutated / "exercises" / "en_es.jsonl.gz", (json.dumps(r).encode() for r in rows)
    )
    path = write_annotations(
        tmp_path / "ann.jsonl.gz", [ann(i) for i in items_of(interim, "en_es")]
    )
    out = assemble(mutated, tmp_path, path)
    track = json.loads((out / "assembly-manifest.json").read_bytes())["tracks"]["en_es"]
    assert track["students_chronology_quarantined"] == 1
    assert track["dropped_by_reason"] == {"chronology_violation": len(mine)}
    assert {e.student_id for e in events_of(out)}.isdisjoint({first_student})


def test_no_future_information_in_an_event(
    world: tuple[SyntheticSource, Path], tmp_path: Path
) -> None:
    _, interim = world
    path = write_annotations(
        tmp_path / "ann.jsonl.gz", [ann(i) for i in items_of(interim, "en_es")]
    )
    baseline = assemble(interim, tmp_path / "a", path)
    rows = list(fileio.read_jsonl_gz(interim / "exercises" / "en_es.jsonl.gz"))
    last_of = {r["student_id"]: r["attempt_id"] for r in rows}
    for r in rows:
        if r["attempt_id"] == last_of[r["student_id"]]:
            r["y_exercise"] = 1 - r["y_exercise"]  # change every student's LAST outcome
    mutated = tmp_path / "interim2"
    (mutated / "exercises").mkdir(parents=True)
    fileio.write_jsonl_gz(
        mutated / "exercises" / "en_es.jsonl.gz", (json.dumps(r).encode() for r in rows)
    )
    changed = assemble(mutated, tmp_path / "b", path)
    before = {e.event_id: e for e in events_of(baseline)}
    after = {e.event_id: e for e in events_of(changed)}
    assert before.keys() == after.keys()
    differing = {k for k in before if before[k] != after[k]}
    assert differing == set(last_of.values())  # only the events whose own outcome changed


def test_assembly_is_deterministic_and_idempotent(
    world: tuple[SyntheticSource, Path], tmp_path: Path
) -> None:
    _, interim = world
    path = write_annotations(tmp_path / "ann.jsonl.gz", full_annotations(interim, tmp_path))
    first = assemble(interim, tmp_path / "a", path)
    second = assemble(interim, tmp_path / "b", path)
    for name in ("events/en_es.jsonl.gz", "unannotated/en_es.jsonl.gz", "assembly-manifest.json"):
        assert (first / name).read_bytes() == (second / name).read_bytes(), name
    run_assemble(AssembleOptions(interim, first, path, ("en_es",)))
    assert (first / "events/en_es.jsonl.gz").read_bytes() == (
        second / "events/en_es.jsonl.gz"
    ).read_bytes()


def test_incomplete_track_is_flagged_in_the_assembly_manifest_and_report(
    world: tuple[SyntheticSource, Path], tmp_path: Path
) -> None:
    _, interim = world
    path = write_annotations(
        tmp_path / "ann.jsonl.gz",
        [ann(i) for t in ("en_es", "es_en") for i in items_of(interim, t)],
    )
    out = assemble(interim, tmp_path, path, ("en_es", "es_en"))
    manifest = json.loads((out / "assembly-manifest.json").read_bytes())
    assert manifest["tracks"]["es_en"]["history_complete"] is False
    assert manifest["tracks"]["en_es"]["history_complete"] is True
    text = render_assembly_report(manifest)
    assert "INCOMPLETE track(s): es_en" in text
    assert text == render_assembly_report(manifest)  # pure
    assert "NOT an observed date" in text


# ---------------------------------------------------------------- annotation input


def test_duplicate_annotation_rows_need_an_explicit_selection(
    world: tuple[SyntheticSource, Path], tmp_path: Path
) -> None:
    _, interim = world
    items = items_of(interim, "en_es")
    rows = [ann(i) for i in items] + [ann(items[0], version="tax-2", annotator="ann-2")]
    path = write_annotations(tmp_path / "ann.jsonl.gz", rows)
    with pytest.raises(AssemblyError, match="several annotation rows"):
        load_annotations(path, "en_es")
    chosen = load_annotations(path, "en_es", taxonomy_version="tax-1")
    assert len(chosen) == len(items) and chosen[items[0]["item_key"]].taxonomy_version == "tax-1"
    only_two = load_annotations(path, "en_es", annotator_id="ann-2")
    assert list(only_two) == [items[0]["item_key"]]


def test_missing_annotation_file_is_an_error(tmp_path: Path) -> None:
    with pytest.raises(AssemblyError, match="not found"):
        load_annotations(tmp_path / "missing.jsonl.gz", "en_es")


def test_annotations_of_other_tracks_are_ignored(
    world: tuple[SyntheticSource, Path], tmp_path: Path
) -> None:
    _, interim = world
    rows = [ann(i) for i in items_of(interim, "es_en")]
    path = write_annotations(tmp_path / "ann.jsonl.gz", rows)
    assert load_annotations(path, "en_es") == {}


# ---------------------------------------------------------------- pure helpers


def test_timestamp_of_is_exact() -> None:
    assert timestamp_of(ANCHOR, 0.0) == ANCHOR
    assert timestamp_of(ANCHOR, 12.395) == ANCHOR + timedelta(days=12, seconds=34128)
    assert timestamp_of(ANCHOR, 0.001) == ANCHOR + timedelta(seconds=86.4)
    assert timestamp_of(ANCHOR, 29.85).tzinfo is not None


def test_classify_reasons_are_exclusive_and_ordered() -> None:
    row = {"y_exercise": 1}
    tagged = Annotation.model_validate(
        {
            "item_key": "k",
            "track": "en_es",
            "taxonomy_version": "v",
            "annotator_id": "a",
            "status": "tagged",
            "tags": [{"subject": "A", "confidence": 0.5}],
            "offline_training_subject": "A",
        }
    )
    assert classify(row, tagged) is None
    assert classify(row, None) == "no_annotation"
    assert classify({"y_exercise": None}, tagged) == "label_missing"
    unclass = tagged.model_copy(update={"status": "unclassifiable"})
    assert classify({"y_exercise": None}, unclass) == "unclassifiable"  # item reason wins
    no_subject = tagged.model_copy(update={"offline_training_subject": None})
    assert classify(row, no_subject) == "invalid_annotation"


def test_build_event_rejects_what_m0_rejects() -> None:
    from pydantic import ValidationError

    row = {
        "student_id": "slam.en_es.u.x",
        "attempt_id": "slam.en_es.a.y",
        "track": "en_es",
        "item_key": "k" * 64,
        "days": 1.5,
        "y_exercise": 1,
        "duration_seconds": None,
        "source_file": "f",
        "line_offset": 1,
        "native_exercise_id": "y",
        "sequence_index": 0,
        "session_index": 1,
    }
    annotation = Annotation.model_validate(
        {
            "item_key": "k" * 64,
            "track": "en_es",
            "taxonomy_version": "v1",
            "annotator_id": "a",
            "status": "tagged",
            "tags": [{"subject": "A", "confidence": 0.5}],
            "offline_training_subject": "A",
        }
    )
    event = build_event(row, annotation, ANCHOR)
    assert event.offline_low_confidence is False
    bad_row = {**row, "y_exercise": None}
    with pytest.raises(ValidationError):
        build_event(bad_row, annotation, ANCHOR)


def test_annotations_for_a_complete_synthetic_track_with_all_items(tmp_path: Path) -> None:
    src = SyntheticSource(tmp_path / "w")
    src.add_track("fr_en", {"train": [Ex("u", str(d), ("a", "b"), "01") for d in range(1, 6)]})
    src.write_canonical()
    interim = tmp_path / "i"
    run_parse(ParseOptions(src.source, interim, src.manifests, ("fr_en",)))
    path = write_annotations(
        tmp_path / "ann.jsonl.gz", [ann(i) for i in items_of(interim, "fr_en")]
    )
    out = assemble(interim, tmp_path, path, ("fr_en",))
    track = json.loads((out / "assembly-manifest.json").read_bytes())["tracks"]["fr_en"]
    assert track["coverage"] == 1.0 and track["unannotated"] == 0
    assert track["students_without_events"] == 0 and track["students_with_any_gap"] == 0
    assert track["mean_missing_share_of_prior_history"] == 0.0
    assert [student_id("fr_en", "u")] == [e.student_id for e in events_of(out, "fr_en")][:1]
