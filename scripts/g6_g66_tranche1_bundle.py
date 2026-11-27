"""Build the sanitized G6.6 Tranche I bundle (Phase II builder safeguards; aggregates only)."""

from __future__ import annotations

import json

import g6_phase2_bundle as base

base.PATTERNS = (  # type: ignore[assignment]
    "docs/g6_g66_tranche1_report_ptbr.md",
    "data/reports/c064_g66_tranche1_*.json",
    "data/manifests/c064_g66_tranche1_*.json",
    "data/manifests/c064_g66_production_protocol_v2_proposed.json",
    "scripts/g6_g66_tranche*.py",
    "scripts/g6_g66_production.py",
    "src/buildarticle/data/c064/g6/batch.py",
    "src/buildarticle/data/c064/g6/contract.py",
    "src/buildarticle/data/c064/g6/adapters.py",
    "src/buildarticle/data/c064/g6/ledger.py",
    "src/buildarticle/data/c064/g6/optimistic.py",
    "tests/test_c064_g6_batch.py",
    ".claude/agents/g6-batch-classifier.md",
)
TARGET = base.ROOT / "data/reports/m1_1_c064_G66_TRANCHE1_BUNDLE.zip"

if __name__ == "__main__":
    digest, events = base.build(TARGET)
    print(json.dumps({"bundle": TARGET.name, "sha256": digest, "scanned": events}))
