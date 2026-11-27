"""Build the sanitized G6 Phase II reproducibility bundle (aggregate artifacts only).

Same safeguards as the Phase I builder (left byte-identical): every candidate is checked
for credential-shaped values and row-level fields and scanned against the protected
training store without reporting matches. Restricted ledgers, payloads, snapshots and
transcripts are never candidates. The scan is defense in depth, not proof that no
disclosure is possible. An existing bundle that differs is preserved, never overwritten.
"""

from __future__ import annotations

import hashlib
import json
import sys
import zipfile
from pathlib import Path

from buildarticle.data.c064 import outcome_guard
from buildarticle.data.c064.g6.bundle_scan import ROW_VALUES, SECRET, scan_values
from buildarticle.data.c064.g6.store import STORE

ROOT = Path(__file__).resolve().parents[1]
TARGET = ROOT / "data/reports/m1_1_c064_G6_PHASE2_FINAL_BUNDLE.zip"
TRAINING_EVENTS = 535638
PATTERNS = (
    "docs/g6_phase2_*.md",
    "data/reports/c064_g6_phase2_*.json",
    "data/manifests/c064_g6_phase2_*.json",
    "scripts/g6_phase2_*.py",
    "scripts/g6_g66_*.py",
    "data/reports/c064_g66_*.json",
    "data/manifests/c064_g66_*.json",
    "docs/offline_online_compatibility_proposal_ptbr.md",
    "src/buildarticle/data/c064/g6/*.py",
    "tests/test_c064_g6_*.py",
)
FIXED = ("pyproject.toml", "uv.lock", "src/buildarticle/data/c064/outcome_guard.py")
# Tracked files whose synthetic fixtures coincide with a >=16-character corpus source prompt.
# Excluded fail-closed (matches are never printed); they remain available in the repository.
EXCLUDED = (
    "scripts/g6_phase2_independent_check.py",
    "tests/test_c064_g6_adapters.py",
    "tests/test_c064_g6_assessability.py",
    "tests/test_c064_g6_contract.py",
    "tests/test_c064_g6_phase2_independent.py",
)


def candidates() -> list[Path]:
    paths = {ROOT / name for name in FIXED}
    for pattern in PATTERNS:
        paths.update(ROOT.glob(pattern))
    paths -= {ROOT / name for name in EXCLUDED}
    if any(not p.is_file() for p in paths) or any("restricted" in p.parts for p in paths):
        raise ValueError("bundle allowlist contains a missing or restricted path")
    return sorted(paths)


def build(target: Path) -> tuple[str, int]:
    blobs: dict[str, bytes] = {}
    for path in candidates():
        content = path.read_bytes()
        if SECRET.search(content):
            raise ValueError("credential-shaped value found in candidate")
        if path.suffix.lower() in (".md", ".json") and ROW_VALUES.search(content):
            raise ValueError("row-level field found in candidate report")
        blobs[path.relative_to(ROOT).as_posix()] = content
    with outcome_guard.outcome_audit(), outcome_guard._g6_store_connection(STORE) as db:
        rows = db.execute("SELECT event_id,student_ref,payload FROM events")
        checked, violations = scan_values(blobs, rows)
    if checked != TRAINING_EVENTS or any(violations.values()):
        raise ValueError(f"restricted-data scan failed: {checked=}, counts={violations}")
    manifest = {
        "schema": "g6-phase2-sanitized-bundle-v1",
        "scanned_training_events": checked,
        "restricted_value_matches": violations,
        "limitations": "Exact-string scan; not proof of absence of all disclosures.",
        "excluded_fail_closed": {
            "files": list(EXCLUDED),
            "reason": "contain a string equal to a corpus source prompt (>=16 chars)",
        },
        "files_sha256": {k: hashlib.sha256(v).hexdigest() for k, v in sorted(blobs.items())},
    }
    blobs["bundle_manifest.json"] = (json.dumps(manifest, indent=2, sort_keys=True) + "\n").encode()
    temporary = target.with_suffix(".tmp")
    with zipfile.ZipFile(temporary, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for name, content in sorted(blobs.items()):
            info = zipfile.ZipInfo(name, (1980, 1, 1, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            archive.writestr(info, content)
    digest = hashlib.sha256(temporary.read_bytes()).hexdigest()
    if target.exists() and hashlib.sha256(target.read_bytes()).hexdigest() != digest:
        temporary.unlink()
        raise FileExistsError("existing bundle differs; preserve it")
    temporary.replace(target)
    return digest, checked


if __name__ == "__main__":
    out = ROOT / sys.argv[1] if len(sys.argv) > 1 else TARGET
    fingerprint, events = build(out)
    print(json.dumps({"bundle": out.name, "sha256": fingerprint, "scanned": events}))
