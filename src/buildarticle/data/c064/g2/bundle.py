"""Review bundle for G2: redacted structured pilot evidence, deterministic ZIP and programmatic verification.

The bundle never contains dataset prompt text, evidence text, student identifiers, outcomes, event indexes or
unrelated caches. Restricted text stays in ``data/processed/m1_1_c064_g2`` (gitignored). The diagnostic suite is
authored for this project and ships in full.
"""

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

from buildarticle.data.c064.g2 import runs as rn
from buildarticle.data.c064.g2 import taxonomy as tx

ROOT = rn.ROOT
OUT = rn.OUT
STAGE = OUT / "bundle_stage"
ZIP_PATH = ROOT / "data/reports/m1_1_c064_G2_SHARED_TAXONOMY_PILOT_BUNDLE.zip"
FIXED_DATE = (2026, 11, 24, 0, 0, 0)
QUOTE = re.compile(r"(: )'.*'$|(: )\".*\"$")

REQUIRED = [
    "README_FIRST.md",
    "report.md",
    "manifest.json",
    "experiment_manifest.json",
    "taxonomy/shared_taxonomy.json",
    "taxonomy/shared_taxonomy.md",
    "taxonomy/subject_migration_matrix.csv",
    "taxonomy/cross_language_equivalence_matrix.csv",
    "taxonomy/semantic_review.md",
    "taxonomy/taxonomy_manifest.json",
    "taxonomy/subject_status.jsonl",
    "classifier/source_only_prompt.txt",
    "classifier/output_schema.json",
    "classifier/classification_protocol.json",
    "classifier/cache_contract.json",
    "classifier/implementation_report.md",
    "classifier/test_report.md",
    "pilot/sample_manifest.csv",
    "pilot/diagnostic_suite.jsonl",
    "pilot/diagnostic_expected_labels.jsonl",
    "pilot/pass_1_outputs.jsonl",
    "pilot/pass_2_outputs.jsonl",
    "pilot/initial_invalid_outputs.jsonl",
    "pilot/retries.jsonl",
    "pilot/blinded_reference_annotations.jsonl",
    "pilot/provisional_reference_export.jsonl",
    "pilot/execution_manifest.json",
    "analysis/agreement_by_language.csv",
    "analysis/agreement_by_subject.csv",
    "analysis/coverage.csv",
    "analysis/label_density.csv",
    "analysis/subject_frequencies.csv",
    "analysis/evidence_integrity.csv",
    "analysis/bilingual_diagnostics.csv",
    "analysis/provisional_reference_comparison.csv",
    "analysis/disputed_labels.csv",
    "analysis/historical_comparison.md",
    "analysis/limitations.md",
    "analysis/quantitative_summary.json",
    "audit/independent_recomputation.csv",
    "audit/invariants_report.md",
    "audit/protected_artifact_checksums.json",
    "audit/test_report.md",
    "audit/final_qa_verdict.json",
    "code/reproduce_offline.py",
    "code/reproduction_instructions.md",
]


def sha256_bytes(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def redact_failure_text(s: str) -> str:
    """Drop quoted model/evidence strings from error messages (they can echo restricted prompt text)."""
    return QUOTE.sub(r"\1<redacted>", s)


def redacted_results(path: Path) -> str:
    rows = []
    if path.exists():
        for ln in path.read_text(encoding="utf-8").splitlines():
            if not ln.strip():
                continue
            r = json.loads(ln)
            if r["valid"]:
                continue
            rows.append(
                {
                    "unit_id": r["unit_id"],
                    "kind": r["kind"],
                    "dataset": r["dataset"],
                    "prompt_key": r["prompt_key"],
                    "language": r["language"],
                    "pass": r["pass"],
                    "attempt": r["attempt"],
                    "run_id": r["run_id"],
                    "outcome": r["outcome"],
                    "errors": [redact_failure_text(e) for e in r["errors"]],
                    "raw_output_withheld": "restricted text kept locally in data/processed/m1_1_c064_g2",
                }
            )
    return "".join(json.dumps(r, ensure_ascii=False, sort_keys=True) + "\n" for r in rows)


def retries_export() -> str:
    path = rn.PILOT / "results_retry.jsonl"
    rows = []
    if path.exists():
        for ln in path.read_text(encoding="utf-8").splitlines():
            if ln.strip():
                r = json.loads(ln)
                rows.append(
                    {
                        "unit_id": r["unit_id"],
                        "pass": r["pass"],
                        "attempt": r["attempt"],
                        "run_id": r["run_id"],
                        "outcome": r["outcome"],
                        "valid": r["valid"],
                        "subjects": sorted(s["subject_id"] for s in r["record"]["subjects"])
                        if r["valid"] and r["record"]
                        else None,
                        "errors": [redact_failure_text(e) for e in r["errors"]],
                    }
                )
    return "".join(json.dumps(r, ensure_ascii=False, sort_keys=True) + "\n" for r in rows)


def reference_bundle_view() -> str:
    """Blinded reference with evidence offsets/lengths only (evidence text stays local)."""
    out = []
    for ln in (
        (rn.PILOT / "reference/blinded_reference_annotations.jsonl")
        .read_text(encoding="utf-8")
        .splitlines()
    ):
        r = json.loads(ln)
        for c in r["candidate_reference_subjects"]:
            c["supporting_evidence"] = [
                {"start": e["start"], "end": e["end"], "text_length": len(e["text"])}
                for e in c["supporting_evidence"]
            ]
            c["note"] = "withheld (restricted text)" if c.get("note") else None
        r["uncertainties"] = (
            [f"<{len(r['uncertainties'])} free-text doubt(s) withheld>"]
            if r["uncertainties"]
            else []
        )
        r["errors"] = [redact_failure_text(e) for e in r["errors"]]
        out.append(r)
    return "".join(json.dumps(r, ensure_ascii=False, sort_keys=True) + "\n" for r in out)


def subject_status_rows() -> str:
    tax = tx.load_frozen()
    rows = [
        {
            "subject_id": s["subject_id"],
            "equivalence_status": s["cross_language_equivalence_status"],
            "languages": s["applicable_languages"],
        }
        for s in tx.all_subjects(tax)
    ]
    return "".join(json.dumps(r, sort_keys=True) + "\n" for r in rows)


def build_zip(files: dict[str, bytes], zip_path: Path = ZIP_PATH) -> dict[str, Any]:
    manifest = {
        "bundle": "m1_1_c064_G2_SHARED_TAXONOMY_PILOT_BUNDLE",
        "files": {
            n: {"sha256": sha256_bytes(b), "bytes": len(b)}
            for n, b in sorted(files.items())
            if n != "manifest.json"
        },
    }
    files = {
        **files,
        "manifest.json": (json.dumps(manifest, indent=1, sort_keys=True) + "\n").encode("utf-8"),
    }
    zip_path.parent.mkdir(parents=True, exist_ok=True)
    tmp = zip_path.with_suffix(".tmp")
    with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        for name in sorted(files):
            zi = zipfile.ZipInfo(name, FIXED_DATE)
            zi.compress_type = zipfile.ZIP_DEFLATED
            zi.external_attr = 0o644 << 16
            z.writestr(zi, files[name])
    tmp.replace(zip_path)
    data = zip_path.read_bytes()
    return {
        "path": str(zip_path),
        "bytes": len(data),
        "sha256": sha256_bytes(data),
        "members": len(files),
    }


def restricted_texts() -> list[str]:
    """Every dataset prompt text that must not appear in the bundle (pilot sample, restricted)."""
    out = []
    for ln in (
        (rn.PILOT / "sample/pilot_prompts.restricted.jsonl")
        .read_text(encoding="utf-8")
        .splitlines()
    ):
        out.append(json.loads(ln)["original_prompt"])
    return out


def verify_zip(zip_path: Path = ZIP_PATH, *, run_offline: bool = True) -> dict[str, Any]:
    """Reopen the ZIP and check completeness, hashes, prohibited content and offline numerical reproduction."""
    res: dict[str, Any] = {"checks": {}}
    with zipfile.ZipFile(zip_path) as z:
        names = set(z.namelist())
        res["checks"]["mandatory_members_present"] = [n for n in REQUIRED if n not in names] == []
        res["missing_members"] = [n for n in REQUIRED if n not in names]
        manifest = json.loads(z.read("manifest.json"))
        res["checks"]["no_undeclared_members"] = (
            names - set(manifest["files"]) - {"manifest.json"} == set()
        )
        bad = [
            n
            for n, m in manifest["files"].items()
            if n not in names or sha256_bytes(z.read(n)) != m["sha256"]
        ]
        res["checks"]["declared_hashes_match"] = not bad
        restricted = [t for t in restricted_texts() if len(t) >= 8]
        leaks: list[str] = []
        for n in sorted(names):
            if n.endswith((".json", ".jsonl", ".csv", ".md", ".txt", ".py")):
                text = z.read(n).decode("utf-8", "replace")
                if (
                    n.startswith("taxonomy/")
                    and n.endswith(".md")
                    or n in ("code/implementation/subjects.py", "taxonomy/shared_taxonomy.json")
                ):
                    continue  # authored taxonomy examples are checked separately below
                for t in restricted:
                    if t in text:
                        leaks.append(f"{n}: restricted prompt text")
        res["checks"]["no_restricted_prompt_text"] = not leaks
        res["leaks"] = leaks[:10]
        authored = " ".join(
            z.read(n).decode("utf-8")
            for n in names
            if n.startswith("taxonomy/") and n.endswith((".md", ".json"))
        )
        res["authored_examples_equal_to_corpus_prompts"] = sorted(
            {t for t in restricted if t in authored}
        )[:10]
        pattern = re.compile(r"\b(?:slam\.en_es\.[A-Za-z0-9]+|[0-9a-f]{32})\b")
        res["checks"]["no_student_or_event_identifiers"] = not any(
            pattern.search(z.read(n).decode("utf-8", "replace"))
            for n in names
            if n.endswith((".csv", ".jsonl", ".json"))
        )
        res["checks"]["no_outcome_or_student_files"] = not any(
            re.search(r"outcome|student|event_index", n) for n in names
        )
        res["checks"]["no_credentials"] = not any(
            re.search(
                r"api[_-]?key|secret|token\s*[:=]", z.read(n).decode("utf-8", "replace"), re.I
            )
            for n in names
            if n.endswith((".md", ".json", ".py", ".txt")) and not n.startswith("code/")
        )
        if run_offline:
            tmp = Path(tempfile.mkdtemp(prefix="g2_bundle_check_"))
            try:
                z.extractall(tmp)
                proc = subprocess.run(
                    [sys.executable, "-I", str(tmp / "code/reproduce_offline.py")],
                    cwd=tmp,
                    capture_output=True,
                    text=True,
                    timeout=300,
                )
                res["offline_reproduction_exit_code"] = proc.returncode
                res["offline_reproduction_tail"] = (
                    proc.stdout.strip().splitlines()[-1]
                    if proc.stdout.strip()
                    else proc.stderr[-300:]
                )
                res["checks"]["offline_numerical_reproduction"] = proc.returncode == 0
            finally:
                shutil.rmtree(tmp, ignore_errors=True)
    res["all_passed"] = all(res["checks"].values())
    return res
