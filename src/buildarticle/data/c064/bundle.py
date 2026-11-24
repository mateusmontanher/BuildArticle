"""Assemble, write and verify the G0 review ZIP.

    python -m buildarticle.data.c064.bundle --root . --out data/processed/m1_1_c064 \
        --zip data/reports/m1_1_c064_G0_DIRECTION_AUDIT_BUNDLE.zip

The ZIP holds aggregated evidence and the audit code. It never contains raw datasets, raw user ids,
databases, credentials or macOS resource-fork files.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path
from typing import Any

PROHIBITED_SUFFIXES = (".sqlite3", ".sqlite", ".db", ".env", ".pem", ".key", ".pyc", ".ipynb")
PROHIBITED_PARTS = ("datasets/", "__pycache__", "._", ".git/", "data/raw/")
MANDATORY = (
    "README_FIRST.md",
    "manifest.json",
    "experiment_manifest.json",
    "report.md",
    "provenance/dataset_inventory.csv",
    "provenance/raw_schema_report.md",
    "provenance/track_semantics.csv",
    "provenance/prompt_lineage.csv",
    "provenance/provenance_examples.jsonl",
    "provenance/outcome_semantics.md",
    "slam/direction_census.csv",
    "slam/direction_track_modality_split.csv",
    "slam/eligibility_funnel.csv",
    "slam/exclusion_reasons.csv",
    "slam/prompt_provenance_by_direction.csv",
    "slam/prompt_deduplication_audit.csv",
    "slam/slam_quantity_report.md",
    "longitudinal/student_history_summary.csv",
    "longitudinal/history_distributions.csv",
    "longitudinal/minimum_history_scenarios.csv",
    "longitudinal/track_population_comparison.csv",
    "longitudinal/split_integrity_report.md",
    "longitudinal/longitudinal_audit.md",
    "staple/staple_inventory.csv",
    "staple/reference_availability.csv",
    "staple/slam_staple_compatibility.csv",
    "staple/alternative_bank_feasibility.csv",
    "staple/exercise_bank_report.md",
    "analysis/master_direction_comparison.csv",
    "analysis/candidate_rankings.csv",
    "analysis/quantitative_summary.json",
    "analysis/decision_support.md",
    "analysis/limitations.md",
    "orchestration/agent_execution_manifest.json",
    "orchestration/agent_a1_report.md",
    "orchestration/agent_a2_report.md",
    "orchestration/agent_a3_report.md",
    "orchestration/agent_a4_report.md",
    "orchestration/agent_a5_report.md",
    "audit/independent_recomputation.csv",
    "audit/discrepancies.md",
    "audit/invariants_report.md",
    "audit/input_checksums.json",
    "audit/test_report.md",
    "audit/final_qa_verdict.json",
    "code/reproduce_offline.py",
    "code/reproduction_instructions.md",
)
STAGED_DIRS = ("provenance", "slam", "longitudinal", "staple", "analysis", "orchestration", "audit")
SKIP_STAGED = {"audit/a5/a5_detail.csv.bak"}


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def stage(root: Path, out: Path, stage_dir: Path) -> None:
    if stage_dir.exists():
        shutil.rmtree(stage_dir)
    stage_dir.mkdir(parents=True)
    for d in STAGED_DIRS:
        src = out / d
        if not src.is_dir():
            continue
        for p in sorted(src.rglob("*")):
            if p.is_file() and not p.name.startswith("._"):
                rel = p.relative_to(out).as_posix()
                if rel in SKIP_STAGED or p.suffix == ".pkl" or p.name.startswith(("log_", "a5_scan_")):
                    continue
                (stage_dir / rel).parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(p, stage_dir / rel)
    for name in ("README_FIRST.md", "report.md", "experiment_manifest.json"):
        shutil.copyfile(out / name, stage_dir / name)
    code = stage_dir / "code/audit_source_code"
    code.mkdir(parents=True)
    src_pkg = root / "src/buildarticle/data/c064"
    for p in sorted(src_pkg.glob("*.py")):
        shutil.copyfile(p, code / p.name)
    tests = code / "tests"
    tests.mkdir()
    for p in sorted((root / "tests").glob("test_c064_*.py")):
        shutil.copyfile(p, tests / p.name)
    shutil.copyfile(src_pkg / "reproduce_offline.py", stage_dir / "code/reproduce_offline.py")
    shutil.copyfile(out / "code_reproduction_instructions.md", stage_dir / "code/reproduction_instructions.md")


def write_manifest(stage_dir: Path) -> dict[str, Any]:
    members: dict[str, dict[str, Any]] = {}
    for p in sorted(stage_dir.rglob("*")):
        if p.is_file() and p.name != "manifest.json":
            rel = p.relative_to(stage_dir).as_posix()
            data = p.read_bytes()
            members[rel] = {"sha256": sha256_bytes(data), "size_bytes": len(data)}
    manifest = {"bundle": "m1_1_c064_G0_DIRECTION_AUDIT_BUNDLE", "algorithm": "sha256",
                "members": members, "member_count_excluding_manifest": len(members)}
    (stage_dir / "manifest.json").write_text(
        json.dumps(manifest, indent=2, sort_keys=True, ensure_ascii=False) + "\n",
        encoding="utf-8", newline="\n",
    )
    return manifest


def raw_user_ids(datasets: Path) -> set[str]:
    users: set[str] = set()
    for p in datasets.glob("*.slam.*"):
        if p.name.startswith("._") or p.name.endswith(".key"):
            continue
        with p.open(encoding="utf-8") as fh:
            for line in fh:
                if line.startswith("# user:"):
                    users.add(line[7:].split()[0])
    return users


def write_zip(stage_dir: Path, zip_path: Path) -> None:
    zip_path.parent.mkdir(parents=True, exist_ok=True)
    if zip_path.exists():
        zip_path.unlink()
    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as zf:
        for p in sorted(stage_dir.rglob("*")):
            if p.is_file():
                info = zipfile.ZipInfo(p.relative_to(stage_dir).as_posix(), (2026, 11, 24, 0, 0, 0))
                info.compress_type = zipfile.ZIP_DEFLATED
                info.external_attr = 0o644 << 16
                zf.writestr(info, p.read_bytes())


def verify_zip(zip_path: Path, datasets: Path) -> dict[str, Any]:
    result: dict[str, Any] = {"checks": {}}
    with zipfile.ZipFile(zip_path) as zf:
        bad = zf.testzip()
        names = zf.namelist()
        result["checks"]["zip_integrity"] = bad is None
        manifest = json.loads(zf.read("manifest.json"))
        mism = []
        for rel, meta in manifest["members"].items():
            if rel not in names:
                mism.append(f"missing:{rel}")
            elif sha256_bytes(zf.read(rel)) != meta["sha256"]:
                mism.append(f"hash:{rel}")
        extra = sorted(set(names) - set(manifest["members"]) - {"manifest.json"})
        result["checks"]["declared_members_present_and_hashes_match"] = not mism
        result["checks"]["no_undeclared_members"] = not extra
        result["manifest_mismatches"] = mism[:10]
        missing = [m for m in MANDATORY if m not in names]
        result["checks"]["mandatory_reports_present"] = not missing
        result["missing_mandatory"] = missing
        prohibited = [
            n for n in names
            if n.endswith(PROHIBITED_SUFFIXES) or any(part in n for part in PROHIBITED_PARTS)
        ]
        result["checks"]["no_prohibited_files"] = not prohibited
        result["prohibited_found"] = prohibited
        users = raw_user_ids(datasets)
        pattern = re.compile("|".join(re.escape(u) for u in sorted(users)))
        leaks = []
        for n in names:
            if n.endswith((".csv", ".json", ".jsonl", ".md", ".py", ".txt")):
                text = zf.read(n).decode("utf-8", errors="replace")
                if pattern.search(text):
                    leaks.append(n)
        result["checks"]["no_raw_student_ids"] = not leaks
        result["raw_id_leaks"] = leaks
        secret = re.compile(r"(sk-[A-Za-z0-9]{20,}|TYPESAFE_API_KEY\s*=\s*[A-Za-z0-9_\-]{12,}|ANTHROPIC_API_KEY\s*=\s*[A-Za-z0-9_\-]{12,})")
        result["checks"]["no_secrets"] = not any(
            secret.search(zf.read(n).decode("utf-8", errors="replace")) for n in names
            if n.endswith((".csv", ".json", ".jsonl", ".md", ".py", ".txt"))
        )
        import csv as _csv
        import io as _io

        master = list(_csv.DictReader(_io.StringIO(zf.read("analysis/master_direction_comparison.csv").decode("utf-8"))))
        decision = zf.read("analysis/decision_support.md").decode("utf-8")
        report = zf.read("report.md").decode("utf-8")
        missing_numbers: list[str] = []
        for m in master:
            for col in ("raw_exercise_events", "eligible_exercise_events", "eligible_students",
                        "unique_canonical_exercises", "unique_authentic_prompts"):
                value = int(m[col])
                if f"{value:,}" not in decision:
                    missing_numbers.append(f"decision_support:{m['actual_linguistic_direction']}:{col}")
                if f"{value:,}".replace(",", ".") not in report and f"{value:,}" not in report:
                    missing_numbers.append(f"report:{m['actual_linguistic_direction']}:{col}")
        result["checks"]["markdown_numbers_match_csv"] = not missing_numbers
        result["markdown_number_mismatches"] = missing_numbers[:10]
        with tempfile.TemporaryDirectory() as tmp:
            zf.extractall(tmp)
            proc = subprocess.run(
                [sys.executable, "-I", str(Path(tmp) / "code/reproduce_offline.py"), tmp],
                capture_output=True, text=True, timeout=900, check=False,
            )
            result["reproduce_offline_stdout"] = proc.stdout.strip()[-1500:]
            result["checks"]["reproduce_offline_exit_0"] = proc.returncode == 0
    result["all_passed"] = all(result["checks"].values())
    return result


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", type=Path, default=Path("."))
    ap.add_argument("--out", type=Path, default=Path("data/processed/m1_1_c064"))
    ap.add_argument("--zip", type=Path, default=Path("data/reports/m1_1_c064_G0_DIRECTION_AUDIT_BUNDLE.zip"))
    args = ap.parse_args()
    root = args.root.resolve()
    out = args.out if args.out.is_absolute() else (root / args.out).resolve()
    zip_path = args.zip if args.zip.is_absolute() else (root / args.zip).resolve()
    stage_dir = out / "bundle_src"
    stage(root, out, stage_dir)
    write_manifest(stage_dir)
    write_zip(stage_dir, zip_path)
    result = verify_zip(zip_path, root / "datasets")
    data = zip_path.read_bytes()
    result["zip_path"] = str(zip_path)
    result["zip_size_bytes"] = len(data)
    result["zip_sha256"] = sha256_bytes(data)
    (out / "bundle_verification.json").write_text(
        json.dumps(result, indent=2, sort_keys=True, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n"
    )
    print(json.dumps({k: result[k] for k in ("all_passed", "zip_size_bytes", "zip_sha256", "checks")}, indent=2))
    return 0 if result["all_passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
