"""CLI registration, the full command chain on a synthetic tree, and the guard rails."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import pytest

from buildarticle.data.cli import load_registry, main
from buildarticle.data.slam import fileio
from buildarticle.data.slam.commands import _out_dir
from tests.data.slam.synthetic import SyntheticSource, basic_source


def test_slam_commands_are_discovered_by_the_dispatcher() -> None:
    registry = load_registry()
    for name in ("slam-parse", "slam-validate", "slam-assemble", "slam-report"):
        assert name in registry
    assert "inventory" in registry  # the other agent's command is untouched


def test_sample_runs_get_their_own_default_folder() -> None:
    sample = _out_dir(argparse.Namespace(out=None, limit_users=5))
    full = _out_dir(argparse.Namespace(out=None, limit_users=None))
    assert sample.name == "slam-sample-5" and full.name == "slam"
    assert _out_dir(argparse.Namespace(out="x/y", limit_users=5)).name == "y"


def run(args: list[str]) -> int:
    return main(args)


def test_full_command_chain_on_a_synthetic_tree(tmp_path: Path) -> None:
    src: SyntheticSource = basic_source(tmp_path / "w")
    out = tmp_path / "interim"
    common = ["--source", str(src.source), "--manifests", str(src.manifests), "--quiet"]
    assert run(["slam-parse", *common, "--out", str(out), "--tracks", "en_es,es_en"]) == 0
    assert (out / "manifest.json").is_file() and (out / "students.jsonl.gz").is_file()
    assert (
        run(
            [
                "slam-validate",
                *common,
                "--out",
                str(out),
                "--tracks",
                "en_es,es_en",
                "--skip-gate-a",
            ]
        )
        == 0
    )
    reports = tmp_path / "reports"
    assert (
        run(
            [
                "slam-report",
                "--interim",
                str(out),
                "--report",
                str(reports),
                "--assembly",
                str(tmp_path / "none"),
                "--quiet",
            ]
        )
        == 0
    )
    assert (reports / "slam-processing.md").is_file() and (reports / "slam-label-bias.md").is_file()
    assert not (reports / "slam-assembly-coverage.md").exists()  # no assembly yet
    first = (reports / "slam-processing.md").read_bytes()
    run(
        [
            "slam-report",
            "--interim",
            str(out),
            "--report",
            str(reports),
            "--assembly",
            str(tmp_path / "none"),
            "--quiet",
        ]
    )
    assert (reports / "slam-processing.md").read_bytes() == first  # byte-identical rerun


def test_validate_fails_loudly_when_gate_a_profile_is_missing(tmp_path: Path) -> None:
    src = basic_source(tmp_path / "w")
    out = tmp_path / "interim"
    common = ["--source", str(src.source), "--manifests", str(src.manifests), "--quiet"]
    run(["slam-parse", *common, "--out", str(out), "--tracks", "en_es,es_en"])
    assert run(["slam-validate", *common, "--out", str(out), "--tracks", "en_es"]) == 1


def test_assemble_cli_reports_a_missing_annotation_file(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    src = basic_source(tmp_path / "w")
    out = tmp_path / "interim"
    common = ["--source", str(src.source), "--manifests", str(src.manifests), "--quiet"]
    run(["slam-parse", *common, "--out", str(out), "--tracks", "en_es,es_en"])
    code = run(
        [
            "slam-assemble",
            "--interim",
            str(out),
            "--out",
            str(tmp_path / "processed"),
            "--annotations",
            str(tmp_path / "missing.jsonl.gz"),
            "--tracks",
            "en_es",
            "--quiet",
        ]
    )
    assert code == 2
    assert "not found" in capsys.readouterr().err


def test_assemble_cli_end_to_end_and_report_of_coverage(tmp_path: Path) -> None:
    src = basic_source(tmp_path / "w")
    out = tmp_path / "interim"
    common = ["--source", str(src.source), "--manifests", str(src.manifests), "--quiet"]
    run(["slam-parse", *common, "--out", str(out), "--tracks", "en_es,es_en"])
    items = list(fileio.read_jsonl_gz(out / "items" / "en_es.jsonl.gz"))
    rows = [
        {
            "item_key": i["item_key"],
            "track": "en_es",
            "taxonomy_version": "t1",
            "annotator_id": "a1",
            "status": "tagged",
            "tags": [{"subject": "A", "confidence": 0.9}],
            "offline_training_subject": "A",
            "low_confidence": False,
        }
        for i in items
    ]
    ann = tmp_path / "ann.jsonl.gz"
    fileio.write_jsonl_gz(ann, (json.dumps(r).encode() for r in rows))
    processed = tmp_path / "processed"
    code = run(
        [
            "slam-assemble",
            "--interim",
            str(out),
            "--out",
            str(processed),
            "--annotations",
            str(ann),
            "--tracks",
            "en_es",
            "--taxonomy-version",
            "t1",
            "--quiet",
        ]
    )
    assert code == 0
    assert (processed / "events" / "en_es.jsonl.gz").is_file()
    reports = tmp_path / "reports"
    run(
        [
            "slam-report",
            "--interim",
            str(out),
            "--report",
            str(reports),
            "--assembly",
            str(processed),
            "--quiet",
        ]
    )
    text = (reports / "slam-assembly-coverage.md").read_text(encoding="utf-8")
    assert "Coverage per track" in text and "en_es" in text


def test_report_refuses_a_limited_sample(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    src = basic_source(tmp_path / "w")
    out = tmp_path / "sample"
    common = ["--source", str(src.source), "--manifests", str(src.manifests), "--quiet"]
    assert (
        run(
            [
                "slam-parse",
                *common,
                "--out",
                str(out),
                "--tracks",
                "en_es,es_en",
                "--limit-users",
                "1",
                "--no-verify-source",
            ]
        )
        == 0
    )
    code = run(["slam-report", "--interim", str(out), "--report", str(tmp_path / "r"), "--quiet"])
    assert code == 2 and "sample" in capsys.readouterr().err
    assert not (tmp_path / "r").exists()


def test_unknown_track_is_rejected(tmp_path: Path) -> None:
    with pytest.raises(SystemExit):
        run(["slam-parse", "--tracks", "xx_yy", "--out", str(tmp_path / "o"), "--quiet"])


def test_parse_rejects_non_positive_limit(tmp_path: Path) -> None:
    with pytest.raises(SystemExit):
        run(["slam-parse", "--limit-users", "0", "--out", str(tmp_path / "o"), "--quiet"])
