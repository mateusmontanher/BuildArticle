"""Review-bundle completeness, reconciliation, blindness and secret redaction."""

import json
import zipfile
from pathlib import Path

from buildarticle.data.c052 import bundle as bd
from buildarticle.data.c052.export import blind_sample

from .builders import taxonomy

TAX = taxonomy()
SECRET = "sk-test-SECRET-VALUE-123456"


def master_row(alias: str, dataset: str, key: str, review: str = "") -> dict[str, object]:
    return {
        "dataset": dataset,
        "track": "en_pt" if dataset == "STAPLE" else "en_es",
        "item_alias": alias,
        "canonical_item_hash": key,
        "exercise_type": "reverse_tap",
        "prompt": f"prompt of {alias}",
        "linguistic_evidence_sent_to_jev": json.dumps(
            {
                "task": {"source_language": "es", "target_language": "en", "learner_activity": "x"},
                "prompt": f"prompt of {alias}",
                "target_reference": {"form": "ordered_words", "ordered_words": ["a"]},
            }
        ),
        "reference_shown_to_jev": "a",
        "plan_selected": True,
        "v3_status": "pending_paid_execution",
        "v3_domains": "[]",
        "v3_subdomains": "[]",
        "flat_ablation_subdomains": "[]",
        "blind_review_id": review,
        "track_x": "",
    }


def make_files(
    blind_extra: dict[str, str] | None = None, secret_in_report: bool = False
) -> dict[str, bytes]:
    keys = [f"{i:064x}" for i in range(1, 5)]
    master = [
        master_row("slam-001", "SLAM", keys[0], "rv-001"),
        master_row("slam-002", "SLAM", keys[1]),
        master_row("staple-001", "STAPLE", keys[2], "rv-002"),
        master_row("staple-002", "STAPLE", keys[3]),
    ]
    blind = [
        {c: "" for c in bd.BLIND_COLUMNS} | {"blind_review_id": "rv-001", "prompt": "p1"},
        {c: "" for c in bd.BLIND_COLUMNS} | {"blind_review_id": "rv-002", "prompt": "p2"},
    ]
    if blind_extra:
        blind[0].update(blind_extra)
    events = [
        {"student_alias": "c052-en_es-01", "item_alias": "slam-001"},
        {"student_alias": "c052-fr_en-01", "item_alias": "slam-002"},
    ]
    staple = [{"item_alias": "staple-001"}, {"item_alias": "staple-002"}]
    metrics = {
        "execution_status": "pending_paid_execution",
        "A_semantic": {"v3": {"SLAM": {"items_total": 2}, "STAPLE": {"items_total": 2}}},
    }
    files = {
        "README_FIRST.md": b"read blind first",
        "master_item_comparison.csv": bd.csv_bytes(master),
        "slam_events.csv": bd.csv_bytes(events),
        "staple_items.csv": bd.csv_bytes(staple),
        "blind_human_review.csv": bd.csv_bytes(blind, bd.BLIND_COLUMNS),
        "taxonomy_hierarchy.json": bd.json_bytes(TAX.export()),
        "taxonomy_crosswalk.json": b"{}\n",
        "discovery_candidates.csv": b"item_alias\n",
        "jev_request_response_sanitized.jsonl": (
            json.dumps({"record_type": "dry_run_payload_sample", "response": None}) + "\n"
        ).encode(),
        "metrics.json": bd.json_bytes(metrics),
        "report.md": (f"report {SECRET}" if secret_in_report else "report").encode(),
    }
    manifest: dict[str, object] = {"cohort": {"events": 2, "students": 2}}
    manifest["files_sha256"] = bd.manifest_hashes({**files, "experiment_manifest.json": b""})
    files["experiment_manifest.json"] = bd.json_bytes(manifest)
    return files


def test_valid_bundle_passes_and_is_deterministic(tmp_path: Path) -> None:
    files = make_files()
    a = bd.assemble(files, tmp_path / "a.zip")
    b = bd.assemble(files, tmp_path / "b.zip")
    assert a == b  # same inputs, same bytes
    verdict = bd.validate(tmp_path / "a.zip", [SECRET], TAX)
    assert verdict["ok"], verdict["problems"]
    assert verdict["checks"]["files"] == 12 and verdict["checks"]["master_rows"] == 4


def test_missing_file_is_reported(tmp_path: Path) -> None:
    files = make_files()
    del files["report.md"]
    bd.assemble(files, tmp_path / "x.zip")
    verdict = bd.validate(tmp_path / "x.zip", [], TAX)
    assert not verdict["ok"] and "missing files" in verdict["problems"][0]


def test_blind_file_must_stay_blind_and_empty(tmp_path: Path) -> None:
    leaky = make_files({"human_domain_ids": "tense_aspect"})
    bd.assemble(leaky, tmp_path / "l.zip")
    assert not bd.validate(tmp_path / "l.zip", [], TAX)["ok"]
    prefilled = make_files({"prompt": "tense_aspect.past_simple"})
    bd.assemble(prefilled, tmp_path / "p.zip")
    assert (
        "blind file contains taxonomy subject IDs"
        in bd.validate(tmp_path / "p.zip", [], TAX)["problems"]
    )
    files = make_files()
    files["blind_human_review.csv"] = bd.csv_bytes(
        [{"blind_review_id": "rv-001", "v3_status": "classified"}]
    )
    bd.assemble(files, tmp_path / "c.zip")
    assert (
        "blind file has unexpected columns" in bd.validate(tmp_path / "c.zip", [], TAX)["problems"]
    )


def test_secrets_and_credentials_are_detected(tmp_path: Path) -> None:
    bd.assemble(make_files(secret_in_report=True), tmp_path / "s.zip")
    assert (
        "a secret value appears in the bundle"
        in bd.validate(tmp_path / "s.zip", [SECRET], TAX)["problems"]
    )
    files = make_files()
    files["report.md"] = b"JEV_API_KEY=abcdef"
    bd.assemble(files, tmp_path / "k.zip")
    assert "credential-like text found" in bd.validate(tmp_path / "k.zip", [], TAX)["problems"]


def test_count_mismatch_and_duplicate_ids_are_detected(tmp_path: Path) -> None:
    files = make_files()
    files["staple_items.csv"] = bd.csv_bytes([{"item_alias": "staple-001"}])
    bd.assemble(files, tmp_path / "m.zip")
    assert any("STAPLE" in p for p in bd.validate(tmp_path / "m.zip", [], TAX)["problems"])
    dup = make_files()
    rows = bd.read_csv_text(dup["master_item_comparison.csv"])
    rows[1]["item_alias"] = rows[0]["item_alias"]
    dup["master_item_comparison.csv"] = bd.csv_bytes(rows)
    bd.assemble(dup, tmp_path / "d.zip")
    assert any("duplicate" in p for p in bd.validate(tmp_path / "d.zip", [], TAX)["problems"])


def test_tampered_member_fails_hash_check(tmp_path: Path) -> None:
    path = tmp_path / "t.zip"
    bd.assemble(make_files(), path)
    with zipfile.ZipFile(path) as z:
        members = {n: z.read(n) for n in z.namelist()}
    members[f"{bd.ROOT}/report.md"] = b"changed"
    with zipfile.ZipFile(path, "w") as z:
        for n, blob in members.items():
            z.writestr(n, blob)
    assert any("hash mismatch" in p for p in bd.validate(path, [], TAX)["problems"])


def test_blind_sample_depends_on_no_labels_and_is_deterministic() -> None:
    rows = []
    for i in range(40):
        row = master_row(f"slam-{i:03d}", "SLAM", f"{i:064x}")
        rows.append(row)
    for i in range(40, 80):
        rows.append(master_row(f"staple-{i:03d}", "STAPLE", f"{i:064x}"))
    first = blind_sample([dict(r) for r in rows], 10)
    labelled = [
        dict(r, v3_status="classified", v3_subdomains='["tense_aspect.past_simple"]') for r in rows
    ]
    second = blind_sample(labelled, 10)
    assert [r["blind_review_id"] for r in first] == [r["blind_review_id"] for r in second]
    assert [r["prompt"] for r in first] == [r["prompt"] for r in second]
    assert len(first) == 20 and set(first[0]) == set(bd.BLIND_COLUMNS)
    assert not any(r["human_domain_ids"] or r["reviewer_comments"] for r in first)
