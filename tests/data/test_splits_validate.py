"""Validator tests: it must catch seeded violations and bind a split to its inputs."""

from __future__ import annotations

import csv
import hashlib
import io
import re
from collections.abc import Callable

import pytest

from buildarticle.data.splits import (
    CSV_COLUMNS,
    CsvRecord,
    IndexRow,
    InventoryRef,
    SplitAssignment,
    SplitManifest,
    SplitParameters,
    UnknownStudentError,
    ValidationReport,
    assignment_table_sha256,
    check_events,
    filter_events,
    parse_assignment_csv,
    validate_split,
)
from tests.data.test_splits_helpers import INVENTORY, build, default_config, make_index

COUNTS = {"en_es": 120, "es_en": 130, "fr_en": 60}


def _validate(
    manifest: SplitManifest,
    csv_bytes: bytes,
    *,
    index: list[IndexRow] | None = None,
    inventory: InventoryRef | None = INVENTORY,
) -> ValidationReport:
    config = default_config()
    return validate_split(
        manifest=manifest,
        csv_bytes=csv_bytes,
        params=SplitParameters.from_config(config),
        config_hash=config.config_hash(),
        index=index,
        inventory=inventory,
    )


def _rewrite(csv_bytes: bytes, edit: Callable[[list[list[str]]], object]) -> bytes:
    rows = list(csv.reader(io.StringIO(csv_bytes.decode())))
    edit(rows)
    out = io.StringIO(newline="")
    csv.writer(out, lineterminator="\n").writerows(rows)
    return out.getvalue().encode()


def _rebind(manifest: SplitManifest, csv_bytes: bytes) -> SplitManifest:
    """Make hashes consistent with an edited CSV so the OTHER checks are exercised."""
    rows = [r.as_split() for r in parse_assignment_csv(csv_bytes)]
    return manifest.model_copy(
        update={
            "csv_sha256": hashlib.sha256(csv_bytes).hexdigest(),
            "assignment_table_sha256": assignment_table_sha256(rows),
        }
    )


def test_clean_split_passes_with_and_without_index() -> None:
    rows = make_index(COUNTS, shared={("es_en", "fr_en"): 2})
    built = build(rows)
    with_index = _validate(built.manifest, built.csv_bytes, index=rows)
    assert with_index.ok, with_index.findings
    assert not with_index.warnings
    without = _validate(built.manifest, built.csv_bytes)
    assert without.ok and without.has("NO_INDEX")


def test_detects_student_in_two_splits() -> None:
    rows = make_index(COUNTS)
    built = build(rows)

    def edit(table: list[list[str]]) -> None:
        table.append(
            list(table[1][:3]) + ["test" if table[1][3] != "test" else "train", *table[1][4:]]
        )

    bad = _rewrite(built.csv_bytes, edit)
    report = _validate(_rebind(built.manifest, bad), bad, index=rows)
    assert not report.ok
    assert report.has("DUP_STUDENT")
    assert report.has("OVERLAP_STUDENT")


def test_detects_group_split_across_two_students() -> None:
    rows = make_index(COUNTS, shared={("es_en", "fr_en"): 3})
    built = build(rows)
    spanning: dict[str, list[CsvRecord]] = {}
    for rec in parse_assignment_csv(built.csv_bytes):
        spanning.setdefault(rec.group_key, []).append(rec)
    target = next(v for v in spanning.values() if len(v) > 1)[1]

    def edit(table: list[list[str]]) -> None:
        for row in table[1:]:
            if row[0] == target.student_ref:
                row[3] = "validation" if row[3] != "validation" else "test"

    bad = _rewrite(built.csv_bytes, edit)
    report = _validate(_rebind(built.manifest, bad), bad, index=rows)
    assert report.has("OVERLAP_GROUP")
    assert report.has("RECOMPUTE")


def test_detects_missing_and_extra_students_against_the_index() -> None:
    rows = make_index(COUNTS)
    built = build(rows)
    without_last = _rewrite(built.csv_bytes, lambda t: t.pop())
    report = _validate(_rebind(built.manifest, without_last), without_last, index=rows)
    assert report.has("INDEX_MISSING")
    extra = _validate(built.manifest, built.csv_bytes, index=rows[:-1])
    assert extra.has("INDEX_EXTRA") and extra.has("INDEX_META") and not extra.ok


def test_detects_wrong_fraction_and_recomputation_mismatch() -> None:
    rows = make_index(COUNTS)
    built = build(rows)

    def edit(table: list[list[str]]) -> None:
        for row in table[1:]:
            if row[1] == "en_es":
                row[3] = "train"  # everything of en_es into train

    bad = _rewrite(built.csv_bytes, edit)
    report = _validate(_rebind(built.manifest, bad), bad, index=rows)
    assert report.has("PROPORTION")
    assert report.has("RECOMPUTE")
    assert report.has("COUNTS")
    assert not report.ok


def test_detects_tampered_csv_and_table_hash() -> None:
    rows = make_index(COUNTS)
    built = build(rows)
    bad = _rewrite(
        built.csv_bytes, lambda t: t[1].__setitem__(3, "test" if t[1][3] != "test" else "train")
    )
    report = _validate(built.manifest, bad, index=rows)
    assert report.has("CSV_HASH") and report.has("TABLE_HASH")


def test_detects_stale_parameters_and_changed_source_tree() -> None:
    rows = make_index(COUNTS)
    built = build(rows)
    other_seed = build(rows, seed=1)
    report = _validate(other_seed.manifest, other_seed.csv_bytes, index=rows)
    assert report.has("PARAMS") and not report.ok
    moved = InventoryRef(INVENTORY.path, "c" * 64, None)
    stale = _validate(built.manifest, built.csv_bytes, index=rows, inventory=moved)
    assert stale.has("SOURCE_TREE") and not stale.ok


def test_config_hash_drift_is_only_a_warning() -> None:
    rows = make_index(COUNTS)
    built = build(rows)
    drifted = built.manifest.model_copy(update={"config_hash": "0" * 64})
    report = _validate(drifted, built.csv_bytes, index=rows)
    assert report.ok and report.has("CONFIG_HASH")


def test_history_incomplete_flag_is_checked() -> None:
    rows = make_index(COUNTS)
    built = build(rows)
    assert built.manifest.history_incomplete_tracks == ["es_en"]
    assert built.manifest.history["es_en"].students_history_incomplete == COUNTS["es_en"]
    assert re.search(r",false,\d+$", built.csv_bytes.decode(), re.M)
    wrong = built.manifest.model_copy(update={"history_incomplete_tracks": []})
    report = _validate(wrong, built.csv_bytes, index=rows)
    assert report.has("HISTORY_FLAG")


def test_index_metadata_disagreement_is_detected() -> None:
    rows = make_index(COUNTS)
    built = build(rows)
    changed = [rows[0].model_copy(update={"n_exercises": {"all": 999_999}}), *rows[1:]]
    report = _validate(built.manifest, built.csv_bytes, index=changed)
    assert report.has("INDEX_META")


def test_privacy_check_flags_a_leaked_user_key_or_student_id() -> None:
    rows = make_index(COUNTS)
    built = build(rows)
    assert not _validate(built.manifest, built.csv_bytes, index=rows).has("PRIVACY")
    for secret in (rows[0].user_key, rows[0].student_id):
        leaky = built.manifest.model_copy(update={"history_note": f"see {secret} here"})
        report = _validate(leaky, built.csv_bytes, index=rows)
        assert report.has("PRIVACY"), secret


def test_csv_format_errors_are_reported_not_raised() -> None:
    rows = make_index(COUNTS)
    built = build(rows)
    report = _validate(built.manifest, b"a,b\n1,2\n")
    assert report.has("CSV_FORMAT") and not report.ok
    assert tuple(CSV_COLUMNS)[0] == "student_ref"


# --------------------------------------------------------------------- event level


def _assignment(built_csv: bytes) -> SplitAssignment:
    return SplitAssignment(r.as_split() for r in parse_assignment_csv(built_csv))


def test_event_check_passes_when_all_partitions_follow_the_student() -> None:
    rows = make_index({"en_es": 30})
    built = build(rows)
    assignment = _assignment(built.csv_bytes)
    events = [
        {
            "student_id": r.student_id,
            "split": assignment.split_of(r.student_id),
            "official_partition": p,
        }
        for r in rows
        for p in ("train", "dev", "test")
    ]
    result = check_events(events, assignment)
    assert result.ok and result.events == 90 and result.students_seen == 30
    assert {p for (_, p) in result.events_by_split_partition} == {"train", "dev", "test"}


def test_event_check_catches_wrong_split_unknown_student_and_crossing() -> None:
    rows = make_index({"en_es": 30})
    built = build(rows)
    assignment = _assignment(built.csv_bytes)
    sid = rows[0].student_id
    true_split = assignment.split_of(sid)
    other = "test" if true_split != "test" else "train"
    events = [
        {"student_id": sid, "split": true_split, "official_partition": "train"},
        {"student_id": sid, "split": other, "official_partition": "dev"},
        {"student_id": "ghost", "split": "train", "official_partition": "dev"},
    ]
    result = check_events(events, assignment)
    assert not result.ok
    assert result.split_mismatch_events == 1
    assert result.unknown_student_events == 1
    assert result.students_in_multiple_splits == 1


def test_filter_events_streams_only_one_split_and_rejects_unknown_students() -> None:
    rows = make_index({"en_es": 30})
    assignment = _assignment(build(rows).csv_bytes)
    events = [{"student_id": r.student_id} for r in rows]
    test_ids = {e["student_id"] for e in filter_events(iter(events), assignment, "test")}
    expected = {r.student_id for r in rows if assignment.split_of(r.student_id) == "test"}
    assert test_ids == expected and len(expected) == len(assignment.student_refs("test"))
    with pytest.raises(UnknownStudentError):
        list(filter_events([{"student_id": "ghost"}], assignment, "train"))
    assert assignment.split_of(rows[0].student_id) in ("train", "validation", "test")
