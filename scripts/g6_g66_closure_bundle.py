"""Build the sanitized G6.6 closure bundle (Phase II builder safeguards; aggregates only)."""

from __future__ import annotations

import json

import g6_phase2_bundle as base

base.PATTERNS = (  # type: ignore[assignment]
    "docs/g6_g66_closure_report_ptbr.md",
    "docs/g6_g66_tranche1_report_ptbr.md",
    "data/reports/c064_g66_closure_reconciliation.json",
    "data/reports/c064_g66_tranche*_progress.json",
    "data/reports/c064_g66_tranche*_independent_check.json",
    "data/manifests/c064_g66_closure_manifest.json",
    "data/manifests/c064_g66_tranche*_selection.json",
    "data/manifests/c064_g66_tranche*_execution_protocol.json",
    "data/manifests/c064_g66_tranches2_4_authorization.json",
    "data/manifests/c064_g66_execution_authorization.json",
    "scripts/g6_g66_tranche.py",
    "scripts/g6_g66_tranche_independent_check.py",
    "scripts/g6_g66_closure.py",
    "scripts/g6_g66_closure_bundle.py",
    "src/buildarticle/data/c064/g6/batch.py",
    "src/buildarticle/data/c064/g6/contract.py",
    "src/buildarticle/data/c064/g6/ledger.py",
    "src/buildarticle/data/c064/g6/optimistic.py",
    "src/buildarticle/data/c064/g6/policies.py",
    "tests/test_c064_g6_batch.py",
    ".claude/agents/g6-batch-classifier.md",
)
TARGET = base.ROOT / "data/reports/m1_1_c064_G66_CLOSURE_BUNDLE.zip"

if __name__ == "__main__":
    digest, events = base.build(TARGET)
    print(json.dumps({"bundle": TARGET.name, "sha256": digest, "scanned": events}))
