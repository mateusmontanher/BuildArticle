"""Assemble, write and verify the G1 review ZIP.

    python -m buildarticle.data.c064.g1.bundle --root . --final-commit <hash>

The ZIP carries aggregated evidence, contracts, audit material and code. It never carries raw
corpora, prompt texts, reserved outcomes, raw student identifiers, event-level tables,
databases or credentials.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path
from typing import Any

from buildarticle.data.c064.g1 import contract as k
from buildarticle.data.c064.g1 import contracts_doc, evidence
from buildarticle.data.c064.g1 import run as g1run
from buildarticle.data.c064.g1.verify import verify_artifacts

BUNDLE_NAME = "m1_1_c064_G1_SELECTION_REVIEW_BUNDLE"
ZIP_REL = f"data/reports/{BUNDLE_NAME}.zip"
PROHIBITED_SUFFIXES = (
    ".sqlite3",
    ".sqlite",
    ".db",
    ".env",
    ".pem",
    ".key",
    ".pyc",
    ".ipynb",
    ".gz",
)
PROHIBITED_PARTS = ("datasets/", "__pycache__", "._", ".git/", "data/raw/")
MANDATORY = (
    "README_FIRST.md",
    "report.md",
    "manifest.json",
    "g1_selection_manifest.json",
    "contracts/dataset_selection.md",
    "contracts/shared_taxonomy_contract.md",
    "contracts/heldout_outcome_policy.md",
    "contracts/model_scope.md",
    "contracts/schemas.json",
    "analysis/split_counts.csv",
    "analysis/direction_counts.csv",
    "analysis/modality_counts.csv",
    "analysis/session_counts.csv",
    "analysis/exclusion_counts.csv",
    "analysis/prompt_identity_summary.csv",
    "analysis/cross_split_overlap.csv",
    "analysis/staple_bank_summary.csv",
    "analysis/g0_reconciliation.csv",
    "analysis/item_split_membership.csv",
    "analysis/events_cross_tab.csv",
    "analysis/student_event_count_distribution.csv",
    "audit/independent_recomputation.csv",
    "audit/integrity_report.md",
    "audit/input_checksums.json",
    "audit/artifact_fingerprints.json",
    "audit/test_report.md",
    "audit/final_qa_verdict.json",
    "code/reproduce_offline.py",
    "code/reproduction_instructions.md",
)
INSTRUCTIONS = """# Reproduction instructions

## A. Offline reproduction of the SUMMARY results (this ZIP is enough)

    python -I code/reproduce_offline.py .

Standard library only, sockets disabled. It recomputes the split-level counts, the non-additive
unions (canonical exercises, content keys, unique prompts), every cross-split overlap, the
modality/session/provider breakdowns, the funnel closure and the manifest semantic fingerprint
from the bundled evidence tables, and compares them with the shipped summaries.

## B. Complete regeneration of the production artifacts (needs the repository + local data)

The ZIP does NOT contain the SLAM / STAPLE corpora, the event indexes, the outcomes or the prompt
inventories; regeneration therefore needs the repository checkout and `datasets/`:

    uv sync
    python -m buildarticle.data.c064.g1.run --root . --out data/processed/m1_1_c064_g1
    python -m buildarticle.data.c064.g1.verify --root .

Expected: identical `semantic_fingerprint` and identical per-artifact `semantic_sha256`
(see `g1_selection_manifest.json` and `audit/artifact_fingerprints.json`). Tests:

    python -m pytest tests/test_c064_g1.py
"""


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def render_integrity_report(results: list[dict[str, Any]]) -> str:
    lines = [
        "# G1 integrity report (artifact-level invariants)",
        "",
        "| invariant | status | detail |",
        "|---|---|---|",
    ]
    for r in results:
        lines.append(f"| {r['invariant']} | {r['status']} | {r['detail']} |")
    return "\n".join(lines) + "\n"


def stage(root: Path, out: Path, qa_dir: Path, stage_dir: Path) -> None:
    if stage_dir.exists():
        shutil.rmtree(stage_dir)
    stage_dir.mkdir(parents=True)
    manifest = json.loads((out / "g1_selection_manifest.json").read_text(encoding="utf-8"))
    # analysis (tables written by the run + evidence derived from the artifacts)
    for p in sorted((out / "analysis").glob("*.csv")):
        (stage_dir / "analysis").mkdir(exist_ok=True)
        shutil.copyfile(p, stage_dir / "analysis" / p.name)
    evidence.build_evidence(out, stage_dir)
    # contracts
    for rel, text in contracts_doc.all_documents().items():
        (stage_dir / rel).parent.mkdir(parents=True, exist_ok=True)
        (stage_dir / rel).write_text(text, encoding="utf-8", newline="\n")
    (stage_dir / "contracts/schemas.json").write_text(
        json.dumps(g1run.schemas(), indent=2, sort_keys=True, ensure_ascii=False) + "\n",
        encoding="utf-8",
        newline="\n",
    )
    # manifest + audit
    shutil.copyfile(out / "g1_selection_manifest.json", stage_dir / "g1_selection_manifest.json")
    audit = stage_dir / "audit"
    audit.mkdir(exist_ok=True)
    g1run.write_json(
        audit / "input_checksums.json",
        {
            "algorithm": "sha256",
            "files": manifest["source_file_sha256"],
            "inputs_fingerprint": manifest["inputs_fingerprint"],
        },
    )
    g1run.write_json(
        audit / "artifact_fingerprints.json", manifest["artifact_semantic_fingerprints"]
    )
    (audit / "integrity_report.md").write_text(
        render_integrity_report(verify_artifacts(root, out, manifest)),
        encoding="utf-8",
        newline="\n",
    )
    for name in ("independent_recomputation.csv", "test_report.md", "final_qa_verdict.json"):
        shutil.copyfile(qa_dir / name, audit / name)
    for extra in sorted(qa_dir.glob("reviewer_*.md")):
        shutil.copyfile(extra, audit / extra.name)
    # code
    code = stage_dir / "code"
    src_code = code / "selection_source"
    src_code.mkdir(parents=True)
    pkg = root / "src/buildarticle/data/c064/g1"
    for p in sorted(pkg.glob("*.py")):
        shutil.copyfile(p, src_code / p.name)
    (code / "tests").mkdir()
    shutil.copyfile(root / "tests/test_c064_g1.py", code / "tests/test_c064_g1.py")
    shutil.copyfile(pkg / "reproduce_offline.py", code / "reproduce_offline.py")
    (code / "reproduction_instructions.md").write_text(INSTRUCTIONS, encoding="utf-8", newline="\n")
    for name in ("README_FIRST.md", "report.md"):
        shutil.copyfile(qa_dir / name, stage_dir / name)


def write_manifest(stage_dir: Path, final_commit: str) -> dict[str, Any]:
    members: dict[str, dict[str, Any]] = {}
    for p in sorted(stage_dir.rglob("*")):
        if p.is_file() and p.name != "manifest.json":
            data = p.read_bytes()
            members[p.relative_to(stage_dir).as_posix()] = {
                "sha256": sha256_bytes(data),
                "size_bytes": len(data),
            }
    manifest = {
        "bundle": BUNDLE_NAME,
        "algorithm": "sha256",
        "final_local_git_commit": final_commit,
        "note": "post-commit packaging metadata: the commit that contains this bundle's inputs "
        "cannot be written into the files it hashes",
        "members": members,
        "member_count_excluding_manifest": len(members),
    }
    g1run.write_json(stage_dir / "manifest.json", manifest)
    return manifest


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


TEXT_SUFFIXES = (".csv", ".json", ".jsonl", ".md", ".py", ".txt")


def verify_zip(zip_path: Path, root: Path, out: Path) -> dict[str, Any]:
    result: dict[str, Any] = {"checks": {}}
    with zipfile.ZipFile(zip_path) as zf:
        names = zf.namelist()
        result["checks"]["zip_integrity"] = zf.testzip() is None
        manifest = json.loads(zf.read("manifest.json"))
        mism = [
            rel
            for rel, meta in manifest["members"].items()
            if rel not in names or sha256_bytes(zf.read(rel)) != meta["sha256"]
        ]
        result["checks"]["declared_members_present_and_hashes_match"] = not mism
        result["checks"]["no_undeclared_members"] = not (
            set(names) - set(manifest["members"]) - {"manifest.json"}
        )
        missing = [m for m in MANDATORY if m not in names]
        result["checks"]["mandatory_members_present"] = not missing
        result["missing_mandatory"] = missing
        prohibited = [
            n
            for n in names
            if n.endswith(PROHIBITED_SUFFIXES) or any(part in n for part in PROHIBITED_PARTS)
        ]
        result["checks"]["no_prohibited_files"] = not prohibited
        result["prohibited_found"] = prohibited
        texts = {
            n: zf.read(n).decode("utf-8", errors="replace")
            for n in names
            if n.endswith(TEXT_SUFFIXES)
        }
        users = raw_user_ids(root / "datasets")
        pattern = re.compile("|".join(re.escape(u) for u in sorted(users) if len(u) >= 6))
        result["checks"]["no_raw_student_ids"] = not [
            n for n, t in texts.items() if pattern.search(t)
        ]
        # student pseudonyms, event ids and outcomes must not appear either
        with (root / k.SPLIT_CSV).open(encoding="utf-8", newline="") as fh:
            refs = {r["student_ref"] for r in csv.DictReader(fh)}
        token = re.compile(r"\b[0-9a-f]{32}\b")
        ref_hits = [n for n, t in texts.items() if refs & set(token.findall(t))]
        result["checks"]["no_student_pseudonyms"] = not ref_hits
        result["student_pseudonym_hits"] = ref_hits
        # real event ids look like slam.en_es.a.<10+ id characters>; documentation placeholders
        # such as 'slam.en_es.a.<encoded native id>' or '...a.N{n:09d}' do not match
        event_id = re.compile(r"slam\.en_es\.a\.[A-Za-z0-9_.\-]{8,}")
        event_hits = [n for n, t in texts.items() if event_id.search(t)]
        result["checks"]["no_event_level_identifiers"] = not event_hits
        result["event_id_hits"] = event_hits
        # an outcome table has both an event_id and a Y_error column in its header
        outcome_tables = [
            n
            for n, t in texts.items()
            if n.endswith(".csv")
            and {"event_id", "Y_error"} <= set(t.split("\n", 1)[0].strip().split(","))
        ]
        result["checks"]["no_outcome_tables"] = not outcome_tables and not [
            n for n in names if "slam_train_outcomes" in n
        ]
        result["outcome_table_hits"] = outcome_tables
        secret = re.compile(r"(sk-[A-Za-z0-9]{20,}|API_KEY\s*=\s*[A-Za-z0-9_\-]{12,})")
        result["checks"]["no_secrets"] = not any(secret.search(t) for t in texts.values())
        # cross-artifact consistency: manifest vs csv vs report
        gm = json.loads(zf.read("g1_selection_manifest.json"))
        split_rows = {
            r["split"]: r for r in csv.DictReader(io.StringIO(texts["analysis/split_counts.csv"]))
        }
        consistent = (
            all(
                int(split_rows[s]["metadata_eligible_events"])
                == gm["counts_by_split"][s]["metadata_eligible_events"]
                for s in k.PROJECT_SPLITS
            )
            and int(split_rows["union"]["students"]) == gm["union_counts"]["students"]
        )
        result["checks"]["manifest_matches_split_counts_csv"] = consistent
        report = texts["report.md"]
        missing_numbers = []
        for key in (
            "metadata_eligible_events",
            "students",
            "canonical_exercises",
            "unique_prompts",
        ):
            value = int(gm["union_counts"][key])
            if f"{value:,}".replace(",", ".") not in report:
                missing_numbers.append(f"union:{key}={value}")
        for s in k.PROJECT_SPLITS:
            value = int(gm["counts_by_split"][s]["metadata_eligible_events"])
            if f"{value:,}".replace(",", ".") not in report:
                missing_numbers.append(f"{s}:events={value}")
        result["checks"]["report_numbers_match_manifest"] = not missing_numbers
        result["report_number_mismatches"] = missing_numbers
        result["checks"]["report_has_final_fingerprint"] = (
            gm["semantic_fingerprint"]["value"] in report
        )
        with tempfile.TemporaryDirectory() as tmp:
            zf.extractall(tmp)
            proc = subprocess.run(
                [sys.executable, "-I", str(Path(tmp) / "code/reproduce_offline.py"), tmp],
                capture_output=True,
                text=True,
                timeout=900,
                check=False,
            )
            result["reproduce_offline_tail"] = proc.stdout.strip()[-600:]
            result["checks"]["reproduce_offline_exit_0"] = proc.returncode == 0
    result["all_passed"] = all(result["checks"].values())
    return result


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", type=Path, default=Path("."))
    ap.add_argument("--out", type=Path, default=Path(k.OUT_DIR))
    ap.add_argument("--qa-dir", type=Path, default=None)
    ap.add_argument("--zip", type=Path, default=Path(ZIP_REL))
    ap.add_argument("--final-commit", default="")
    args = ap.parse_args()
    root = args.root.resolve()
    out = args.out if args.out.is_absolute() else (root / args.out).resolve()
    qa_dir = args.qa_dir.resolve() if args.qa_dir else out / "qa"
    zip_path = args.zip if args.zip.is_absolute() else (root / args.zip).resolve()
    stage_dir = out / "bundle_src"
    stage(root, out, qa_dir, stage_dir)
    write_manifest(stage_dir, args.final_commit)
    write_zip(stage_dir, zip_path)
    result = verify_zip(zip_path, root, out)
    data = zip_path.read_bytes()
    result["zip_path"] = str(zip_path)
    result["zip_size_bytes"] = len(data)
    result["zip_sha256"] = sha256_bytes(data)
    g1run.write_json(out / "bundle_verification.json", result)
    print(
        json.dumps(
            {kk: result[kk] for kk in ("all_passed", "zip_size_bytes", "zip_sha256", "checks")},
            indent=2,
        )
    )
    return 0 if result["all_passed"] else 1


if __name__ == "__main__":
    sys.exit(main())
