"""End-to-end CLI runs on synthetic item tables and a synthetic STAPLE tree."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest

from buildarticle.data import cli
from buildarticle.data.taxonomy import staple as S
from buildarticle.data.taxonomy.models import ItemContent
from buildarticle.data.taxonomy.tables import read_annotations, read_jsonl_gz, write_jsonl_gz
from tests.data.taxonomy.builders import TAXONOMY_PATH
from tests.data.taxonomy.test_pilot import corpus

TRACKS = ("en_es", "es_en", "fr_en")


def _p_rows(items: list[ItemContent]) -> list[dict[str, object]]:
    rows: list[dict[str, object]] = []
    for n, i in enumerate(sorted(items, key=lambda x: x.item_key)):
        rows.append(
            {
                "item_key": i.item_key,
                "track": i.track,
                "format": i.format,
                "prompt_text": i.prompt_text,
                "n_prompt_variants": 0,
                "tokens": [t.model_dump() for t in i.tokens],
                "n_tokens": len(i.tokens),
                "n_exercises": n + 1,
                "first_partition": "train",
                "last_partition": "test",
                "n_users": 3,
                "y_exercise_rate": 0.5,
            }
        )
    return rows


@pytest.fixture
def p_dir(tmp_path: Path) -> Path:
    d = tmp_path / "p_items"
    for t in TRACKS:
        write_jsonl_gz(d / f"{t}.jsonl.gz", _p_rows(corpus(t)))
    return d


def _run(*args: str) -> int:
    return cli.main(list(args))


def test_commands_are_registered() -> None:
    registry = cli.load_registry()
    for name in (
        "taxonomy-design", "taxonomy-build-items", "taxonomy-annotate", "taxonomy-pilot",
        "taxonomy-gateb", "staple-prepare",
    ):  # fmt: skip
        assert name in registry


def test_pipeline_end_to_end(
    tmp_path: Path, p_dir: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    t_dir = tmp_path / "t_items"
    assert _run("taxonomy-build-items", "--source", str(p_dir), "--out", str(t_dir)) == 0
    for row in read_jsonl_gz(t_dir / "en_es.jsonl.gz"):
        assert set(row) == {"item_key", "track", "format", "prompt_text", "tokens"}, "content only"
    ann = tmp_path / "ann" / "annotations.jsonl.gz"
    report = tmp_path / "taxonomy-annotation.md"
    args = (
        "taxonomy-annotate", "--items-dir", str(t_dir), "--activity-dir", str(p_dir),
        "--taxonomy", str(TAXONOMY_PATH), "--out", str(ann), "--report", str(report),
    )  # fmt: skip
    assert _run(*args) == 0
    first = ann.read_bytes()
    assert _run(*args) == 0
    assert ann.read_bytes() == first, "annotation run is byte-identical on rerun"
    rows = list(read_annotations(ann))
    assert len(rows) == 270 and [r.item_key for r in rows] == sorted(r.item_key for r in rows)
    assert any(r.status == "unclassifiable" for r in rows)
    text = report.read_text(encoding="utf-8")
    assert "Gate B outcome NOT MET" in text and "Attempt-weighted" in text
    assert "passes the contract checks" in text
    manifest = json.loads((ann.parent / "annotations.manifest.json").read_text(encoding="utf-8"))
    assert manifest["status"].startswith("PROVISIONAL") and manifest["rows"] == 270

    sample = tmp_path / "pilot-sample-v1.json"
    review = tmp_path / "review"
    assert (
        _run(
            "taxonomy-pilot",
            "--items-dir",
            str(t_dir),
            "--annotations",
            str(ann),
            "--taxonomy",
            str(TAXONOMY_PATH),
            "--sample-out",
            str(sample),
            "--review-dir",
            str(review),
        )  # fmt: skip
        == 0
    )
    assert sorted(p.name for p in review.iterdir()) == [
        "packet-A.json", "packet-B.json", "reviewer-instructions.md",
    ]  # fmt: skip
    packet = json.loads((review / "packet-A.json").read_text(encoding="utf-8"))
    assert len(packet["items"]) == 270  # fewer than 100 sentences per track exist in the fixture
    blob = (review / "packet-A.json").read_text(encoding="utf-8")
    assert "offline_training_subject" not in blob and "confidence" not in blob

    # no reviewer files yet: honest INCOMPLETE verdict, nothing claimed
    gate_report = tmp_path / "gate-b.md"
    gate_args = (
        "taxonomy-gateb", "--sample", str(sample), "--annotations", str(ann),
        "--taxonomy", str(TAXONOMY_PATH), "--report", str(gate_report), "--resamples", "50",
    )  # fmt: skip
    assert _run(*gate_args) == 0
    assert "INCOMPLETE" in gate_report.read_text(encoding="utf-8")

    # reviewers that copy the classifier still cannot complete a gate with too few items
    by_key = {r.item_key: r for r in rows}
    keys_a = [i["item_key"] for i in packet["items"]]
    packet_b = json.loads((review / "packet-B.json").read_text(encoding="utf-8"))
    keys_b = [i["item_key"] for i in packet_b["items"]]
    for reviewer, keys in (("A", keys_a), ("B", keys_b)):
        lines = []
        for k in keys:
            tags = [t.subject for t in by_key[k].tags]
            lines.append(
                json.dumps({"item_key": k, "tags": tags, "unclassifiable": not tags, "note": ""})
            )
        (tmp_path / f"review-{reviewer}.jsonl").write_text(
            "\n".join(lines) + "\n", encoding="utf-8"
        )
    capsys.readouterr()
    assert (
        _run(
            *gate_args,
            "--reviews",
            str(tmp_path / "review-A.jsonl"),
            str(tmp_path / "review-B.jsonl"),
        )
        == 0
    )
    out = capsys.readouterr().out
    assert "incomplete" in out
    assert "fewer than the required 100" in gate_report.read_text(encoding="utf-8")


def test_blocked_inputs_exit_with_code_3(tmp_path: Path) -> None:
    assert (
        _run(
            "taxonomy-build-items", "--source", str(tmp_path / "nope"), "--out", str(tmp_path / "o")
        )
        == 3
    )
    assert _run("taxonomy-annotate", "--taxonomy", str(tmp_path / "missing.json")) == 3
    assert (
        _run(
            "taxonomy-annotate",
            "--items-dir",
            str(tmp_path / "none"),
            "--taxonomy",
            str(TAXONOMY_PATH),
        )  # fmt: skip
        == 3
    )
    assert _run("taxonomy-design", "--items-dir", str(tmp_path / "none")) == 3


def test_design_without_enough_support_builds_no_taxonomy(tmp_path: Path) -> None:
    p_dir = tmp_path / "small"
    for t in TRACKS:
        write_jsonl_gz(p_dir / f"{t}.jsonl.gz", _p_rows(corpus(t, n=6)))
    out = tmp_path / "tax.json"
    code = _run(
        "taxonomy-design", "--items-dir", str(p_dir), "--taxonomy", str(out), "--write-taxonomy",
        "--report", str(tmp_path / "design.md"),
    )  # fmt: skip
    assert code == 4 and not out.exists()


def _staple_tree(tmp_path: Path) -> tuple[Path, Path]:
    source = tmp_path / "datasets"
    entries = []
    for pair, parts in (("en_pt", ("train", "dev", "test")), ("en_xx", ("train",))):
        for part in parts:
            blocks = []
            for n in range(3):
                text = f"Do you like {pair} {part} {n}?"
                blocks.append(f"prompt_{S.md5_of(text)}|{text}\nalt a|0.7\nalt b|0.3\n")
            rel = f"staple-2020/{pair}/{part}.{pair}.gold.txt"
            path = source / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            data = "\n".join(blocks).encode("utf-8")
            path.write_bytes(data)
            entries.append(
                {
                    "dataset": "staple",
                    "track": pair,
                    "partition": part,
                    "role": "staple_gold",
                    "path": rel,
                    "sha256": hashlib.sha256(data).hexdigest(),
                    "status": "INGEST",
                }  # fmt: skip
            )
    canonical = tmp_path / "canonical-sources.json"
    canonical.write_text(json.dumps({"entries": entries}), encoding="utf-8")
    return source, canonical


def test_staple_prepare_end_to_end(tmp_path: Path, p_dir: Path) -> None:
    source, canonical = _staple_tree(tmp_path)
    t_dir = tmp_path / "t_items"
    assert _run("taxonomy-build-items", "--source", str(p_dir), "--out", str(t_dir)) == 0
    out = tmp_path / "bank" / "questions.jsonl.gz"
    report = tmp_path / "compat.md"
    args = (
        "staple-prepare", "--source", str(source), "--canonical", str(canonical),
        "--out", str(out), "--report", str(report), "--taxonomy", str(TAXONOMY_PATH),
        "--items-dir", str(t_dir),
    )  # fmt: skip
    assert _run(*args) == 0
    first = out.read_bytes()
    assert _run(*args) == 0 and out.read_bytes() == first
    rows = list(read_jsonl_gz(out))
    assert len(rows) == 9
    assert all(r["all_tags"] == [] and r["validation_status"] == "unreviewed" for r in rows)
    text = report.read_text(encoding="utf-8")
    assert "provisional surface-rule tags of unknown precision" in text
    assert "no word bank is built in M1" in text and "Unknown-subject risk" in text
    # a modified source file no longer matches the canonical map
    victim = source / "staple-2020/en_pt/dev.en_pt.gold.txt"
    victim.write_bytes(victim.read_bytes() + b"\n")
    assert _run(*args) == 4
