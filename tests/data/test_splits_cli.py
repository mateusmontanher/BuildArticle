"""CLI, atomic idempotent writes, report determinism, KS/quantile helpers."""

from __future__ import annotations

import gzip
import json
import math
import os
from pathlib import Path

import pytest

from buildarticle.data.cli import load_registry, main
from buildarticle.data.splits import (
    SplitAssignment,
    SplitManifest,
    check_events,
    iter_jsonl,
    ks_two_sample,
    label_rates,
    parse_assignment_csv,
    quantile,
    read_student_index,
    standardized_difference,
    write_atomic,
)
from buildarticle.data.splits_report import render_split_report
from tests.data.test_splits_helpers import build, default_config, make_index, write_index_gz

COUNTS = {"en_es": 120, "es_en": 130, "fr_en": 60}
WORK_ROWS = make_index(COUNTS, shared={("es_en", "fr_en"): 2})


def _inventory(path: Path, digest: str = "d" * 64) -> Path:
    path.write_text(json.dumps({"source_tree_sha256": digest, "config_hash": "e" * 64}))
    return path


def _argv(command: str, tmp_path: Path, *extra: str) -> list[str]:
    return [
        command,
        "--index",
        str(tmp_path / "students.jsonl.gz"),
        "--inventory",
        str(tmp_path / "inv.json"),
        "--out",
        str(tmp_path / "out"),
        "--quiet",
        *extra,
    ]


@pytest.fixture
def workspace(tmp_path: Path) -> Path:
    write_index_gz(
        tmp_path / "students.jsonl.gz", make_index(COUNTS, shared={("es_en", "fr_en"): 2})
    )
    _inventory(tmp_path / "inv.json")
    return tmp_path


def test_commands_are_registered_without_editing_cli() -> None:
    names = load_registry().names()
    assert {"splits-build", "splits-validate", "splits-report"} <= set(names)


def test_build_validate_report_roundtrip(
    workspace: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(_argv("splits-build", workspace)) == 0
    out = workspace / "out"
    manifest = SplitManifest.model_validate_json((out / "split-v1.json").read_text())
    assert manifest.counts.students == 310 + 4
    assert manifest.seed == 20261119
    assert manifest.source.source_tree_sha256 == "d" * 64
    assert main(_argv("splits-validate", workspace)) == 0
    assert "OK" in capsys.readouterr().out
    assert main([*_argv("splits-report", workspace), "--report", str(workspace / "rep")]) == 0
    text = (workspace / "rep" / "split-coverage.md").read_text(encoding="utf-8")
    assert "NOT the official SLAM split" in text
    assert "frozen once generated" in text
    assert "History-incomplete tracks: `es_en`" in text


def test_build_is_idempotent_and_does_not_touch_identical_files(workspace: Path) -> None:
    assert main(_argv("splits-build", workspace)) == 0
    target = workspace / "out" / "split-v1.csv"
    os.utime(target, (1_000_000_000, 1_000_000_000))
    before = target.read_bytes()
    assert main(_argv("splits-build", workspace)) == 0
    assert target.read_bytes() == before
    assert target.stat().st_mtime == 1_000_000_000
    assert not list((workspace / "out").glob("*.tmp"))


def test_frozen_split_is_not_silently_redrawn(workspace: Path) -> None:
    assert main(_argv("splits-build", workspace)) == 0
    csv_path = workspace / "out" / "split-v1.csv"
    before = csv_path.read_bytes()
    assert main(_argv("splits-build", workspace, "--seed", "5")) == 4
    assert csv_path.read_bytes() == before
    # a new version is the sanctioned way; the evidence seed is rejected by the validator
    assert main(_argv("splits-build", workspace, "--seed", "5", "--split-version", "v2")) == 0
    assert main([*_argv("splits-validate", workspace), "--split-version", "v2"]) == 1
    assert main(_argv("splits-build", workspace, "--seed", "5", "--force")) == 0


def test_validate_fails_after_source_tree_change(workspace: Path) -> None:
    assert main(_argv("splits-build", workspace)) == 0
    _inventory(workspace / "inv.json", "f" * 64)
    assert main(_argv("splits-validate", workspace)) == 1


def test_validate_with_events(workspace: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert main(_argv("splits-build", workspace)) == 0
    assignment = SplitAssignment.from_csv(workspace / "out" / "split-v1.csv")
    good = workspace / "events.jsonl.gz"
    with gzip.open(good, "wt", encoding="utf-8") as handle:
        for r in WORK_ROWS:
            for part in ("train", "dev", "test"):
                event = {
                    "student_id": r.student_id,
                    "split": assignment.split_of(r.student_id),
                    "official_partition": part,
                }
                handle.write(json.dumps(event) + "\n")
    assert main([*_argv("splits-validate", workspace), "--events", str(good)]) == 0
    bad = workspace / "bad.jsonl"
    first = WORK_ROWS[0]
    first_split = assignment.split_of(first.student_id)
    other = "test" if first_split != "test" else "train"
    bad.write_text(json.dumps({"student_id": first.student_id, "split": other}) + "\n")
    assert main([*_argv("splits-validate", workspace), "--events", str(bad)]) == 1
    assert "CONTAMINATION" in capsys.readouterr().out


def test_report_is_deterministic_and_label_rates_come_after_the_split(workspace: Path) -> None:
    assert main(_argv("splits-build", workspace)) == 0
    csv_before = (workspace / "out" / "split-v1.csv").read_bytes()
    assignment = SplitAssignment.from_csv(workspace / "out" / "split-v1.csv")
    facts = workspace / "facts.jsonl"
    with facts.open("w", encoding="utf-8") as handle:
        for i, r in enumerate(WORK_ROWS):
            handle.write(json.dumps({"student_id": r.student_id, "y": i % 2}) + "\n")
    args = [*_argv("splits-report", workspace), "--report", str(workspace / "rep")]
    assert main([*args, "--facts", str(facts)]) == 0
    first = (workspace / "rep" / "split-coverage.md").read_bytes()
    assert main([*args, "--facts", str(facts)]) == 0
    assert (workspace / "rep" / "split-coverage.md").read_bytes() == first
    assert b"Y rate" in first
    # reporting outcomes did not touch the frozen assignment
    assert (workspace / "out" / "split-v1.csv").read_bytes() == csv_before
    rates = label_rates(iter_jsonl(facts), assignment)
    assert sum(v[0] for v in rates.values()) == len(assignment)


def test_render_report_sections_without_optional_inputs() -> None:
    rows = make_index(COUNTS)
    built = build(rows)
    assignment = SplitAssignment(r.as_split() for r in parse_assignment_csv(built.csv_bytes))
    text = render_split_report(
        manifest=built.manifest, assignment=assignment, index=rows, config=default_config()
    )
    for heading in ("## 0.", "## 1.", "## 3.", "## 4.", "## 5.", "## 6.", "## 7."):
        assert heading in text
    assert "Not computed" in text and "Not run" in text
    assert "fractions train 0.7, validation 0.2, test 0.1" in text
    assert "min_students_per_band" in text
    assert "user_key" in text  # only in the privacy sentence
    for row in rows:
        assert row.user_key not in text


def test_event_check_with_official_partition_table() -> None:
    rows = make_index({"en_es": 10})
    built = build(rows)
    assignment = SplitAssignment(r.as_split() for r in parse_assignment_csv(built.csv_bytes))
    events = [{"student_id": r.student_id, "official_partition": "test"} for r in rows]
    result = check_events(events, assignment)
    assert result.ok
    assert all(partition == "test" for (_, partition) in result.events_by_split_partition)


def test_write_atomic_refuses_the_immutable_source(tmp_path: Path) -> None:
    source = tmp_path / "datasets"
    source.mkdir()
    with pytest.raises(PermissionError):
        write_atomic(source / "x.csv", b"x", forbidden_root=source)
    assert not any(source.iterdir())
    target = tmp_path / "new" / "f.txt"
    assert write_atomic(target, b"a") == "created"
    assert write_atomic(target, b"a") == "unchanged"
    assert write_atomic(target, b"b") == "replaced"
    assert not list(target.parent.glob("*.tmp"))


def test_read_student_index_accepts_per_partition_mappings(tmp_path: Path) -> None:
    from tests.data.test_splits_helpers import user_key

    path = tmp_path / "idx.jsonl"
    path.write_text(
        json.dumps(
            {
                "student_id": "s1",
                "track": "en_es",
                "user_key": user_key("x"),
                "partitions_present": ["train", "dev"],
                "history_complete": True,
                "n_exercises": {"train": 10, "dev": 3},
                "first_days": {"train": 0.5, "dev": 20.0},
                "last_days": {"train": 19.0, "dev": 25.5},
                "extra_field_from_parser": 1,
            }
        )
        + "\n"
    )
    (row,) = read_student_index(path)
    assert row.total_exercises == 13 and row.first_days == 0.5 and row.last_days == 25.5


# ------------------------------------------------------------------ stats helpers


def test_quantile_matches_linear_interpolation() -> None:
    assert quantile([1, 2, 3, 4], 0.5) == 2.5
    assert quantile([5], 0.95) == 5
    assert quantile([0, 10], 0.95) == pytest.approx(9.5)


def test_ks_identical_and_disjoint_samples() -> None:
    d, p = ks_two_sample([1.0, 2.0, 3.0], [1.0, 2.0, 3.0])
    assert d == 0 and p == 1.0
    d, p = ks_two_sample(list(range(100)), [x + 1000.0 for x in range(100)])
    assert d == 1.0 and p < 1e-10


def test_ks_known_value_with_ties() -> None:
    d, _ = ks_two_sample([0.0, 0.0, 1.0, 1.0], [0.0, 1.0, 1.0, 1.0])
    assert d == pytest.approx(0.25)


def test_standardized_difference() -> None:
    assert standardized_difference([1.0, 1.0], [1.0, 1.0]) == 0.0
    assert standardized_difference([0.0, 2.0], [2.0, 4.0]) == pytest.approx(-math.sqrt(2.0))


def test_label_rates_counts_missing_labels_without_imputing() -> None:
    rows = make_index({"en_es": 10})
    built = build(rows)
    assignment = SplitAssignment(r.as_split() for r in parse_assignment_csv(built.csv_bytes))
    facts = [
        {"student_id": r.student_id, "y": None if i == 0 else i % 2} for i, r in enumerate(rows)
    ]
    rates = label_rates(facts, assignment)
    assert sum(v[0] for v in rates.values()) == 10
    assert sum(v[2] for v in rates.values()) == 1
    assert sum(v[1] for v in rates.values()) == sum(1 for i in range(1, 10) if i % 2)


def test_event_check_flags_a_person_split_across_students() -> None:
    rows = make_index({}, shared={("es_en", "fr_en"): 1})
    built = build(rows)
    assignment = SplitAssignment(r.as_split() for r in parse_assignment_csv(built.csv_bytes))
    a, b = rows
    other = "test" if assignment.split_of(a.student_id) != "test" else "train"
    events = [
        {"student_id": a.student_id, "split": assignment.split_of(a.student_id)},
        {"student_id": b.student_id, "split": other},
    ]
    result = check_events(events, assignment)
    assert result.groups_in_multiple_splits == 1 and not result.ok


def test_cli_accepts_several_event_files(workspace: Path) -> None:
    assert main(_argv("splits-build", workspace)) == 0
    files = []
    for n, chunk in enumerate((WORK_ROWS[:100], WORK_ROWS[100:])):
        path = workspace / f"ev{n}.jsonl"
        path.write_text("".join(json.dumps({"student_id": r.student_id}) + "\n" for r in chunk))
        files.append(str(path))
    assert main([*_argv("splits-validate", workspace), "--events", *files]) == 0
