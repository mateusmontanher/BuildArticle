"""Build a G6 review bundle from an allowlist after restricted-content checks.

Only aggregate metrics, code, synthetic tests and documentation are candidates.
The scan compares candidate content to identities and text in the protected store,
without reporting any matching value. It is a defense in depth, not proof that all
possible disclosures have been found. Never include the restricted store itself.
"""

from __future__ import annotations

import hashlib
import json
import os
import sys
import tempfile
import zipfile
from pathlib import Path

from buildarticle.data.c064 import outcome_guard
from buildarticle.data.c064.g6.bundle_scan import ROW_VALUES, SECRET, scan_values
from buildarticle.data.c064.g6.store import STORE

ROOT = Path(__file__).resolve().parents[1]
TARGET = ROOT / "data/reports/m1_1_c064_G6_PHASE1_FOUNDATION_BUNDLE.zip"
# Closure bundle (V3); V1/V2 are preserved unchanged. Override with a CLI argument.
CLOSURE_TARGET = ROOT / "data/reports/m1_1_c064_G6_PHASE1_FOUNDATION_BUNDLE_V3.zip"
DOCS = (
    "docs/g6_phase1_checkpoint.md",
    "docs/m1_1_c064_g6_baseline_checkpoint.md",
    "docs/m1_1_c064_g6_token_audit_checkpoint.md",
    "docs/g6_phase1_slam_source_contract.md",
    "docs/g6_phase1_data_contract.md",
    "docs/g6_phase1_dependency_validation.md",
    "docs/g6_phase1_pilot_sampling.md",
    "docs/g6_phase1_g63_readiness.md",
    "docs/g6_phase1_reproducibility.md",
    "docs/g6_phase1_attribution_contract.md",
    "docs/g6_phase1_s0_s1_diagnostics.md",
    "docs/g6_phase1_s0_decision.md",
    "docs/g6_phase1_final_report_ptbr.md",
    "docs/g6_phase1_independent_qa.md",
    "docs/g6_phase1_pattern_independent_qa.md",
    "docs/g6_phase1_closure_reconciliation.md",
    "docs/g6_phase1_independent_closure_review.md",
)
REPORTS = (
    "data/reports/m1_1_c064_g6_token_audit.json",
    "data/reports/c064_g6_graph_audit.json",
    "data/reports/c064_g6_comparison_aggregate.json",
    "data/reports/c064_g6_alignment_aggregate.json",
    "data/reports/c064_g6_event_strata_aggregate.json",
    "data/reports/c064_g6_comparison_complete_diagnostics.json",
    "data/processed/m1_1_c064_g6/sanitized/pattern_inventory_provisional.json",
    "data/processed/m1_1_c064_g6/sanitized/independent_patterns.json",
    "data/reports/c064_g6_pilot_population_aggregate.json",
    "data/reports/c064_g6_evidence_extraction_aggregate.json",
    "data/processed/m1_1_c064_g6/sanitized/independent_closure_check.json",
    "data/processed/m1_1_c064_g6/sanitized/independent_replay_full_check.json",
)
SCRIPTS = (
    "scripts/g6_independent_replay_check.py",
    "scripts/g6_graph_source_reconcile.py",
    "scripts/g6_alignment_audit.py",
    "scripts/g6_independent_bootstrap.py",
    "scripts/g6_independent_pattern_check.py",
    "scripts/g6_sanitized_bundle.py",
    "scripts/g6_phase1_closure_reports.py",
    "scripts/g6_independent_closure_check.py",
    "scripts/g6_independent_replay_full_check.py",
)
CONFIG = (
    "pyproject.toml",
    "uv.lock",
    "src/buildarticle/data/c064/outcome_guard.py",
    "data/manifests/c064_g1_selection_manifest.json",
    "data/manifests/c064_g51r1_residual_validation_manifest.json",
    "data/manifests/c064_g52r_partition_protocol_v1.json",
    "data/manifests/c064_g52r_preliminary_eligibility_policy_v1.json",
    "data/manifests/c064_g52r_partition_and_eligibility_manifest.json",
)

def files() -> list[Path]:
    candidates = [ROOT / p for p in DOCS + REPORTS + SCRIPTS + CONFIG]
    if any(not p.is_file() for p in candidates):
        raise FileNotFoundError("a required bundle artifact is missing")
    candidates.extend((ROOT / "src/buildarticle/data/c064/g6").glob("*.py"))
    candidates.extend((ROOT / "tests").glob("test_c064_g6_*.py"))
    result = sorted({p for p in candidates if p.is_file()})
    if not result:
        raise ValueError("empty bundle allowlist")
    return result


def build(target: Path = CLOSURE_TARGET, paths: list[Path] | None = None) -> tuple[str, int]:
    blobs: dict[str, bytes] = {}
    for path in files() if paths is None else paths:
        name = path.relative_to(ROOT).as_posix()
        if "/restricted/" in name.lower():
            raise ValueError("restricted path on allowlist")
        content = path.read_bytes()
        if SECRET.search(content):
            raise ValueError("credential-shaped value found in candidate")
        if path.suffix.lower() in (".md", ".json") and ROW_VALUES.search(content):
            raise ValueError("row-level field found in candidate report")
        blobs[name] = content
    with outcome_guard.outcome_audit(), outcome_guard._g6_store_connection(STORE) as db:
        rows = db.execute("SELECT event_id,student_ref,payload FROM events")
        checked, violations = scan_values(blobs, rows)
    if checked != 535638 or any(violations.values()):
        # Values are deliberately not disclosed, even on failure.
        raise ValueError(f"restricted-data scan failed: {checked=}, counts={violations}")
    manifest = {
        "schema": "g6-sanitized-bundle-v1",
        "scanned_training_events": checked,
        "restricted_value_matches": violations,
        "limitations": "Exact-string scan; not proof of absence of all disclosures.",
        "files_sha256": {k: hashlib.sha256(v).hexdigest() for k, v in sorted(blobs.items())},
    }
    blobs["bundle_manifest.json"] = (json.dumps(manifest, indent=2, sort_keys=True) + "\n").encode()
    target.parent.mkdir(parents=True, exist_ok=True)
    fd, temp_name = tempfile.mkstemp(prefix=".g6-bundle-", suffix=".tmp", dir=target.parent)
    os.close(fd)
    temporary = Path(temp_name)
    try:
        with zipfile.ZipFile(temporary, "w", compression=zipfile.ZIP_DEFLATED) as archive:
            for name, content in sorted(blobs.items()):
                info = zipfile.ZipInfo(name, (1980, 1, 1, 0, 0, 0))
                info.compress_type = zipfile.ZIP_DEFLATED
                archive.writestr(info, content)
        if target.exists():
            if hashlib.sha256(target.read_bytes()).digest() != hashlib.sha256(
                temporary.read_bytes()
            ).digest():
                raise FileExistsError("existing bundle differs; preserve it")
        else:
            temporary.replace(target)
    finally:
        temporary.unlink(missing_ok=True)
    return hashlib.sha256(target.read_bytes()).hexdigest(), checked


if __name__ == "__main__":
    fingerprint, events = build(ROOT / sys.argv[1] if len(sys.argv) > 1 else CLOSURE_TARGET)
    print(json.dumps({"sha256": fingerprint, "scanned_training_events": events}))
