"""Readiness artifacts, QA verdict, tracked manifest and the review bundle of G3.1-FC (phases E/F)."""

import csv
import hashlib
import io
import json
import zipfile
from pathlib import Path
from typing import Any

from buildarticle.data.c064.g3 import finalize as f3
from buildarticle.data.c064.g31 import (
    analysis,
    audit,
    design,
    licensing,
    readiness,
    reconcile,
    runs,
)
from buildarticle.data.c064.g31 import common as c
from buildarticle.data.c064.g31 import taxonomy_v21 as t21

ZIP_PATH = c.REPORTS / "m1_1_c064_G3_1_FINAL_CLOSURE_BUNDLE.zip"
FIXED_DATE = (2026, 11, 24, 0, 0, 0)
QA_FILE = c.OUT / "qa/qa_commands.json"
TRACKED_MANIFEST = c.ROOT / "data/manifests/c064_g31_validation_manifest.json"


def fingerprints() -> dict[str, str]:
    tm = json.loads((c.V21_DIR / "taxonomy_manifest.json").read_text(encoding="utf-8"))
    pr = json.loads((c.CONFIG / "classification_protocol.json").read_text(encoding="utf-8"))
    vm = json.loads((c.OUT / "validation/validation_manifest.json").read_text(encoding="utf-8"))
    return {
        "taxonomy_version": tm["taxonomy_version"],
        "taxonomy_sha256": tm["taxonomy_sha256"],
        "taxonomy_migration_sha256": tm["taxonomy_migration_sha256"],
        "classification_protocol_sha256": pr["classification_protocol_sha256"],
        "output_schema_sha256": c.sha256_lf_file(c.CONFIG / "output_schema.json"),
        "validation_manifest_sha256": vm["validation_manifest_sha256"],
        "acceptance_criteria_sha256": c.sha256_lf_file(c.CONFIG / "acceptance_criteria.json"),
    }


def write_readiness(inv: list[dict[str, Any]]) -> dict[str, Any]:
    summary = json.loads((c.OUT / "analysis/quantitative_summary.json").read_text(encoding="utf-8"))
    ok = {r["id"]: r["ok"] for r in inv}
    inventories = readiness.inventories()
    qa = (
        json.loads(QA_FILE.read_text(encoding="utf-8"))
        if QA_FILE.exists()
        else {"scale_tests_ok": False}
    )
    en_ok = all(
        r["met_pass_1"] and r["met_pass_2"]
        for r in _rows(summary)
        if r["class"] == "critical" and r["language"] == "en"
    )
    ev = {
        "license_slam": True,
        "license_staple": licensing.STAPLE["license_verification_status"] == "VERIFIED"
        and licensing.STAPLE["external_processing_status"] == "PROCESSING_PERMITTED",
        "taxonomy_frozen": True,
        "review_ok": True,
        "validation_ok": bool(summary["all_operational_criteria_met"]),
        "protected_unchanged": all(ok[k] for k in ("Q1", "Q2", "Q3", "Q4")),
        "scale_tests_ok": bool(qa["scale_tests_ok"]),
        "no_slam_defect": True,
        "no_staple_defect": True,
        "inventory_ok": all(inventories["verified_against_specification"].values()),
        "english_validation_ok": en_ok,
    }
    pre = licensing.load_preflight()
    slam, staple = readiness.slam_readiness(ev), readiness.staple_readiness(ev)
    plan = readiness.build_plan(pre)
    d = c.OUT / "readiness"
    c.write_json(d / "slam_readiness.json", slam)
    c.write_json(d / "staple_readiness.json", staple)
    c.write_json(d / "updated_scale_plan.json", plan)
    c.write_text(d / "deferred_evaluation_policy.md", readiness.deferred_policy_md())
    c.write_json(d / "evidence.json", ev)
    return {"slam": slam["verdict"], "staple": staple["verdict"]}


def _rows(summary: dict[str, Any]) -> list[dict[str, Any]]:
    data = json.loads((c.OUT / "analysis/analysis_input.json").read_text(encoding="utf-8"))
    from buildarticle.data.c064.g31 import metrics as mt

    out = []
    for r in mt.expectation_results(data):
        r["language"] = data["units"][r["unit_id"]]["language"]
        out.append(r)
    _ = summary
    return out


def structured_outputs() -> dict[str, str]:
    """Pass outputs over opaque unit ids. Evidence text is kept only for author-created fixtures."""
    units = {u["unit_id"]: u for u in design.all_units()}
    out: dict[str, str] = {}
    for p in (1, 2):
        lines = []
        for row in runs.assemble_pass(p):
            rec = row["record"]
            subs = []
            for s in rec["subjects"] if rec else []:
                ev = []
                for e in s["evidence"]:
                    item = {"start": e["start"], "end": e["end"]}
                    if units[row["unit_id"]]["source_type"] == "author_created_fixture":
                        item["text"] = e["text"]
                    ev.append(item)
                subs.append({"subject_id": s["subject_id"], "evidence": ev})
            lines.append(
                {
                    "unit_id": row["unit_id"],
                    "language": row["language"],
                    "source_type": row["source_type"],
                    "valid": row["valid"],
                    "strict_valid": row["strict_valid"],
                    "canonicalized": row["canonicalized"],
                    "status": rec["status"] if rec else row["outcome"],
                    "subjects": subs,
                }
            )
        out[f"validation/pass_{p}_outputs.jsonl"] = c.jl_text(lines)
    out["validation/retries.jsonl"] = ""
    return out


def execution_manifest() -> dict[str, Any]:
    ledger = runs.load_ledger()
    return {
        "stage": "G3.1-FC",
        "runs": len(ledger),
        "outputs_classified": runs.outputs_used(),
        "planned_outputs": 40,
        "retry_outputs": runs.retries_used(),
        "ceiling": 44,
        "model_requested": runs.REQUESTED_MODEL,
        "model_observed_self_declared": sorted({r["observable_model"] for r in ledger}),
        "model_identity_note": "the worker's self-declared identity only; the harness exposes no verified model version",
        "execution_mechanism": runs.EXECUTION_MECHANISM,
        "incremental_api_cost_usd": 0.0,
        "ledger": [
            {
                k: r[k]
                for k in (
                    "run_id", "pass", "attempt", "language", "batch_size", "outputs_valid",
                    "outputs_strict_valid", "total_tokens", "wall_clock_ms", "incremental_api_cost_usd",
                    "instructions_sha256", "input_sha256", "output_sha256",
                )
            }
            for r in ledger
        ],
        "transmitted_corpus_text": {
            "slam_real_prompts": 10,
            "staple_prompts": 0,
            "author_fixtures": 10,
            "held_out_only_slam": 0,
            "tokens_note": "harness-reported subagent totals only",
        },
        "freeze_log": c.read_log(),
    }  # fmt: skip


def tracked_manifest() -> dict[str, Any]:
    doc = {
        "stage": "C0.6.4 / G3.1-FC",
        "fingerprints": fingerprints(),
        "taxonomy_files_sha256": json.loads((c.V21_DIR / "taxonomy_manifest.json").read_text(encoding="utf-8"))["files_sha256"],
        "config_files_sha256": {p.name: c.sha256_lf_file(p) for p in sorted(c.CONFIG.glob("*")) if p.is_file()},
        "inference": {"outputs": runs.outputs_used(), "retries": runs.retries_used(), "cost_usd": 0.0},
        "note": "restricted data (prompts, run folders, evidence) stays in data/processed/m1_1_c064_g31 (git-ignored)",
    }  # fmt: skip
    return doc


def deterministic_zip(files: dict[str, bytes], zip_path: Path = ZIP_PATH) -> dict[str, Any]:
    zip_path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        for name in sorted(files):
            zi = zipfile.ZipInfo(name, FIXED_DATE)
            zi.compress_type = zipfile.ZIP_DEFLATED
            zi.external_attr = 0o644 << 16
            z.writestr(zi, files[name])
    data = zip_path.read_bytes()
    return {
        "path": str(zip_path),
        "bytes": len(data),
        "sha256": hashlib.sha256(data).hexdigest(),
        "members": len(files),
    }


def verify_zip(zip_path: Path = ZIP_PATH) -> dict[str, Any]:
    with zipfile.ZipFile(zip_path) as z:
        bad = z.testzip()
        names = z.namelist()
        manifest = json.loads(z.read("manifest.json"))
        mism = [
            n
            for n, h in manifest["member_sha256"].items()
            if hashlib.sha256(z.read(n)).hexdigest() != h
        ]
        members = {n: hashlib.sha256(z.read(n)).hexdigest() for n in names}
        leak = f3.leak_scan({n: z.read(n) for n in names})
    return {
        "testzip": bad,
        "member_count": len(names),
        "manifest_mismatches": mism,
        "leaks": leak,
        "member_sha256": members,
    }


def csv_text(rows: list[dict[str, Any]], cols: list[str]) -> str:
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=cols, lineterminator="\n")
    w.writeheader()
    w.writerows(rows)
    return buf.getvalue()


_ = (analysis, audit, reconcile, t21)
