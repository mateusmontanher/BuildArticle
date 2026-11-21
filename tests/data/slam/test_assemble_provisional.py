"""Provisional annotation status on the events, and ``slam-validate --events``."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from buildarticle.data.slam import fileio
from buildarticle.data.slam.assemble import (
    STATUS_GATE_B_MET,
    STATUS_PROVISIONAL_NOT_MET,
    STATUS_PROVISIONAL_UNKNOWN,
    Annotation,
    AssembleOptions,
    build_event,
    describe_annotation_status,
    run_assemble,
)
from buildarticle.data.slam.pipeline import ParseOptions, run_parse
from buildarticle.data.slam.validate import ValidateOptions, run_validate
from buildarticle.data.slam.validate_events import processed_digest
from tests.data.slam.synthetic import SyntheticSource, basic_source

TRACKS = ("en_es", "es_en")


def write_gate_b(path: Path, verdict: str) -> Path:
    path.write_text(f"# Gate B\n\n**Verdict: {verdict}**\n", encoding="utf-8")
    return path


def clean_row(item: dict[str, Any], *, unclassifiable: bool = False) -> dict[str, Any]:
    tags = (
        []
        if unclassifiable
        else [{"subject": "B", "confidence": 0.9}, {"subject": "A", "confidence": 0.9}]
    )
    return {
        "item_key": item["item_key"],
        "track": item["track"],
        "taxonomy_version": "tax-1",
        "annotator_id": "ann-1",
        "status": "unclassifiable" if unclassifiable else "tagged",
        "tags": tags,
        "offline_training_subject": None if unclassifiable else "A",  # A has the smaller rank
        "low_confidence": False,
        "evidence": ["x"],
    }


@pytest.fixture
def world(tmp_path: Path) -> dict[str, Any]:
    src: SyntheticSource = basic_source(tmp_path / "w")
    interim = tmp_path / "interim"
    assert run_parse(ParseOptions(src.source, interim, src.manifests, TRACKS)) == 0
    rows = []
    for track in TRACKS:
        for item in fileio.read_jsonl_gz(interim / "items" / f"{track}.jsonl.gz"):
            words = tuple(t["word"] for t in item["tokens"])
            rows.append(clean_row(item, unclassifiable=words == ("We", "go", "home")))
    ann = tmp_path / "taxonomy" / "annotations.jsonl.gz"
    fileio.write_jsonl_gz(ann, (json.dumps(r).encode() for r in rows))
    (tmp_path / "taxonomy" / "annotations.manifest.json").write_text(
        json.dumps({"status": "PROVISIONAL", "taxonomy_version": "tax-1"}), encoding="utf-8"
    )
    taxonomy = tmp_path / "taxonomy-v1.json"
    taxonomy.write_text(
        json.dumps({"subjects": [{"id": "A", "rank": 1}, {"id": "B", "rank": 2}]}), encoding="utf-8"
    )
    gate = write_gate_b(tmp_path / "gate-b.md", "NOT MET")
    processed = tmp_path / "processed"
    run_assemble(AssembleOptions(interim, processed, ann, TRACKS, gate_b_report=gate))
    return {
        "src": src,
        "interim": interim,
        "ann": ann,
        "taxonomy": taxonomy,
        "gate": gate,
        "processed": processed,
        "tmp": tmp_path,
    }


def validate(w: dict[str, Any], tracks: tuple[str, ...] = TRACKS) -> list[str]:
    options = ValidateOptions(
        w["interim"],
        w["src"].manifests,
        w["src"].source,
        tracks,
        require_profile=False,
        events=True,
        processed=w["processed"],
        annotations=w["ann"],
        taxonomy=w["taxonomy"],
    )
    checks, _ = run_validate(options)
    return [c.name for c in checks.failed]


# ---------------------------------------------------------------- status on the output


def test_status_follows_the_gate_b_verdict(tmp_path: Path) -> None:
    ann = tmp_path / "a.jsonl.gz"
    fileio.write_jsonl_gz(ann, [])
    assert (
        describe_annotation_status(ann, write_gate_b(tmp_path / "g.md", "NOT MET"))[
            "annotation_status"
        ]
        == STATUS_PROVISIONAL_NOT_MET
    )
    assert (
        describe_annotation_status(ann, write_gate_b(tmp_path / "g.md", "MET"))["annotation_status"]
        == STATUS_GATE_B_MET
    )
    unknown = describe_annotation_status(ann, tmp_path / "missing.md")
    assert unknown["annotation_status"] == STATUS_PROVISIONAL_UNKNOWN
    assert unknown["gate_b_report"] is None


def test_manifest_carries_status_hashes_and_annotator_manifest(world: dict[str, Any]) -> None:
    manifest = json.loads((world["processed"] / "assembly-manifest.json").read_bytes())
    assert manifest["annotation_status"] == "provisional_gate_b_not_met"
    assert manifest["annotations_sha256"] == fileio.file_sha256(world["ann"])
    assert manifest["gate_b_verdict"] == "NOT MET"
    assert manifest["gate_b_report_sha256"] == fileio.file_sha256(world["gate"])
    assert manifest["annotations_manifest"]["taxonomy_version"] == "tax-1"
    assert manifest["tracks"]["en_es"]["taxonomy_versions"] == ["tax-1"]
    assert manifest["tracks"]["en_es"]["annotator_ids"] == ["ann-1"]
    run = json.loads((world["processed"] / "assembly-run.json").read_bytes())
    assert run["runtime_seconds"] >= 0 and "manifest_sha256" in run


def test_every_event_marks_the_provisional_status_in_its_record_ref(world: dict[str, Any]) -> None:
    rows = list(fileio.read_jsonl_gz(world["processed"] / "events" / "en_es.jsonl.gz"))
    assert rows
    for row in rows:
        ref = row["provenance"]["record_ref"]
        assert "|taxonomy:tax-1|annotator:ann-1|annotation_status:provisional_gate_b_not_met" in ref
        assert row["taxonomy_version"] == "tax-1"


def test_all_tags_keep_the_annotation_order_not_an_alphabetical_tie_break() -> None:
    from datetime import UTC, datetime

    row = {
        "student_id": "slam.en_es.u.x",
        "attempt_id": "slam.en_es.a.y",
        "track": "en_es",
        "item_key": "k" * 64,
        "days": 1.0,
        "y_exercise": 0,
        "duration_seconds": None,
        "source_file": "f",
        "line_offset": 3,
        "native_exercise_id": "y",
        "sequence_index": 0,
        "session_index": 1,
    }
    ann = Annotation.model_validate(
        {
            "item_key": "k" * 64,
            "track": "en_es",
            "taxonomy_version": "v",
            "annotator_id": "a",
            "status": "tagged",
            "tags": [{"subject": "Z", "confidence": 0.9}, {"subject": "A", "confidence": 0.9}],
            "offline_training_subject": "Z",
        }
    )
    event = build_event(row, ann, datetime(1970, 1, 1, tzinfo=UTC), "provisional_gate_b_not_met")
    assert event.all_tags == ("Z", "A")  # rank order of the annotator, not alphabetical


# ---------------------------------------------------------------- slam-validate --events


def test_clean_synthetic_events_validate(world: dict[str, Any]) -> None:
    assert validate(world) == []
    assert len(processed_digest(world["processed"], TRACKS)) == 64


def test_assembly_twice_gives_identical_hashes(world: dict[str, Any], tmp_path: Path) -> None:
    again = tmp_path / "again"
    run_assemble(
        AssembleOptions(world["interim"], again, world["ann"], TRACKS, gate_b_report=world["gate"])
    )
    assert processed_digest(again, TRACKS) == processed_digest(world["processed"], TRACKS)


def rewrite(path: Path, edit: Any) -> None:
    rows = list(fileio.read_jsonl_gz(path))
    edit(rows)
    fileio.write_jsonl_gz(path, (json.dumps(r).encode() for r in rows))


def reseal(w: dict[str, Any]) -> None:
    """Make the manifest agree with the edited file so only the content check can fail."""
    manifest_path = w["processed"] / "assembly-manifest.json"
    manifest = json.loads(manifest_path.read_bytes())
    entry = manifest["tracks"]["en_es"]
    entry["events_sha256"] = fileio.file_sha256(w["processed"] / "events" / "en_es.jsonl.gz")
    entry["unannotated_sha256"] = fileio.file_sha256(
        w["processed"] / "unannotated" / "en_es.jsonl.gz"
    )
    manifest_path.write_bytes(fileio.dumps_json(manifest))


def test_flipped_response_is_detected(world: dict[str, Any]) -> None:
    def edit(rows: list[dict[str, Any]]) -> None:
        rows[0]["response"] = 1 - rows[0]["response"]

    rewrite(world["processed"] / "events" / "en_es.jsonl.gz", edit)
    reseal(world)
    assert "events en_es: response_not_max_of_token_labels" in validate(world, ("en_es",))


def test_wrong_offline_subject_is_detected(world: dict[str, Any]) -> None:
    def edit(rows: list[dict[str, Any]]) -> None:
        rows[0]["offline_training_subject"] = "B"  # B ties with A in confidence but has rank 2

    rewrite(world["processed"] / "events" / "en_es.jsonl.gz", edit)
    reseal(world)
    assert "events en_es: offline_subject_violates_rule" in validate(world, ("en_es",))


def test_timestamp_not_anchor_plus_days_is_detected(world: dict[str, Any]) -> None:
    def edit(rows: list[dict[str, Any]]) -> None:
        rows[1]["timestamp"] = "1971-01-01T00:00:00Z"

    rewrite(world["processed"] / "events" / "en_es.jsonl.gz", edit)
    reseal(world)
    assert "events en_es: timestamp_is_not_anchor_plus_days" in validate(world, ("en_es",))


def test_a_silently_dropped_event_is_detected(world: dict[str, Any]) -> None:
    rewrite(world["processed"] / "events" / "en_es.jsonl.gz", lambda rows: rows.pop(2))
    reseal(world)
    failed = validate(world, ("en_es",))
    assert "events en_es: exercise_in_neither_output" in failed
    assert "events en_es: events + unannotated = exercises" in failed


def test_an_unjustified_unannotated_row_is_detected(world: dict[str, Any]) -> None:
    def edit(rows: list[dict[str, Any]]) -> None:
        rows[0]["reason"] = "no_annotation"  # the item IS annotated

    rewrite(world["processed"] / "unannotated" / "en_es.jsonl.gz", edit)
    reseal(world)
    assert "events en_es: unannotated_reason_not_justified" in validate(world, ("en_es",))


def test_outcome_fields_in_the_annotation_table_are_detected(world: dict[str, Any]) -> None:
    def edit(rows: list[dict[str, Any]]) -> None:
        rows[0]["mean_error_rate"] = 0.2

    rewrite(world["ann"], edit)
    failed = validate(world, ("en_es",))
    assert "events en_es: annotation rows outside the key allow-list" in failed
    assert "events en_es: outcome-like annotation fields" in failed


def test_missing_provisional_marker_is_detected(world: dict[str, Any]) -> None:
    def edit(rows: list[dict[str, Any]]) -> None:
        rows[0]["provenance"]["record_ref"] = rows[0]["provenance"]["record_ref"].split(
            "|annotation_status"
        )[0]

    rewrite(world["processed"] / "events" / "en_es.jsonl.gz", edit)
    reseal(world)
    assert "events en_es: provenance_incomplete" in validate(world, ("en_es",))


def test_manifest_must_match_the_annotation_table_on_disk(world: dict[str, Any]) -> None:
    rewrite(world["ann"], lambda rows: rows[0].update(evidence=["changed"]))
    assert "events: manifest annotations sha256 equals the table now on disk" in validate(
        world, ("en_es",)
    )
