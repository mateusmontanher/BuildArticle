"""Build the sanitized C2 evidence bundle (code, tests, docs, aggregate manifests/reports).

The bundle never contains a restricted store, an identifier or a row-level outcome. Every
member is scanned for attempt-id, student-reference and session patterns of the restricted
store before it is written; any hit aborts the build.

    .venv\\Scripts\\python.exe -B scripts/c2_bundle.py
"""

from __future__ import annotations

import hashlib
import json
import re
import sqlite3
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "data/reports/m1_1_c2_FEATURE_ENGINEERING_CLOSURE_BUNDLE.zip"
STORE = ROOT / "data/processed/m1_1_c2/restricted/v1/c2_features.sqlite3"
MEMBERS = [
    "src/buildarticle/data/c2/__init__.py",
    "src/buildarticle/data/c2/contract.py",
    "src/buildarticle/data/c2/features.py",
    "src/buildarticle/data/c2/engine.py",
    "src/buildarticle/data/c2/preprocessing.py",
    "src/buildarticle/data/c2/decisions.py",
    "src/buildarticle/data/c2/access.py",
    "src/buildarticle/data/c2/materialize.py",
    "src/buildarticle/data/c2/store.py",
    "scripts/c2_materialize.py",
    "scripts/c2_independent_qa.py",
    "scripts/c2_bundle.py",
    "scripts/c2_reproducibility.py",
    "scripts/c2_freeze_manifest.py",
    "tests/test_c2_engine.py",
    "tests/test_c2_pipeline.py",
    "docs/adr/ADR-0024-c2-residual-feature-decisions.md",
    "docs/c2_feature_engineering_ptbr.md",
    "docs/c2_closure_ptbr.md",
    "data/manifests/c2_residual_decisions_v1.json",
    "data/manifests/c2_dataset_manifest_v1.json",
    "data/reports/c2_independent_qa.json",
    "data/reports/c2_feature_quality.json",
    "data/reports/c2_reproducibility.json",
]
GENERIC = [
    re.compile(r"slam\.en_es\.a\.[A-Za-z0-9_]{6,}"),
    re.compile(r"slam\.en_es\.u\.[A-Za-z0-9_]{4,}"),
]


def main() -> None:
    db = sqlite3.connect(STORE.resolve().as_uri() + "?mode=ro&immutable=1", uri=True)
    students = {s for (s,) in db.execute("SELECT DISTINCT student_id FROM event_ledger")}
    sessions = {s for (s,) in db.execute("SELECT DISTINCT session_id FROM event_ledger")}
    exercises = {s for (s,) in db.execute("SELECT DISTINCT exercise_id FROM event_ledger")}
    db.close()
    sensitive = [s for s in students | sessions | exercises if len(s) >= 8]
    files: dict[str, str] = {}
    for rel in MEMBERS:
        data = (ROOT / rel).read_bytes()
        text = data.decode("utf-8")
        if any(p.search(text) for p in GENERIC):
            raise SystemExit(f"identifier pattern in {rel}")
        tokens = set(re.findall(r"[A-Za-z0-9_.:+/=-]{8,}", text))
        if tokens & set(sensitive):
            raise SystemExit(f"restricted identifier in {rel}")
        files[rel] = hashlib.sha256(data).hexdigest()
    index = {
        "schema": "c2-closure-bundle-v1",
        "scope": "code, synthetic tests, documentation, aggregate manifests and reports only",
        "scanned_identifier_classes": ["attempt", "student", "session", "exercise"],
        "files_sha256": files,
    }
    with zipfile.ZipFile(OUT, "w", zipfile.ZIP_DEFLATED) as z:
        for rel in MEMBERS:
            info = zipfile.ZipInfo(rel, date_time=(2026, 11, 29, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            z.writestr(info, (ROOT / rel).read_bytes())
        info = zipfile.ZipInfo("BUNDLE_INDEX.json", date_time=(2026, 11, 29, 0, 0, 0))
        z.writestr(info, json.dumps(index, indent=2, sort_keys=True) + "\n")
    with zipfile.ZipFile(OUT) as z:
        if z.testzip() is not None:
            raise SystemExit("bundle CRC failure")
    print(OUT.name, hashlib.sha256(OUT.read_bytes()).hexdigest(), len(MEMBERS), "members")


if __name__ == "__main__":
    main()
