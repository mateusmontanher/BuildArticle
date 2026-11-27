"""Build the sanitized G6.6 micropilot bundle with the Phase II builder's safeguards.

Reuses scripts/g6_phase2_bundle.py unchanged (credential scan, row-field scan, exact-value scan
against the protected training store, never overwrite a differing bundle) with this
micropilot's allowlist. Restricted data are never candidates.
"""

from __future__ import annotations

import json

import g6_phase2_bundle as base

base.PATTERNS = (  # type: ignore[assignment]
    "docs/g6_g66_*.md",
    "data/reports/c064_g66_*.json",
    "data/manifests/c064_g66_*.json",
    "scripts/g6_g66_*.py",
    "src/buildarticle/data/c064/g6/optimistic.py",
    "src/buildarticle/data/c064/g6/jev_specialized.py",
    "src/buildarticle/data/c064/g6/adapters.py",
    "src/buildarticle/data/c064/g6/contract.py",
    "src/buildarticle/data/c064/g6/policies.py",
    "tests/test_c064_g6_optimistic.py",
    "tests/test_c064_g6_jev_specialized.py",
    "tests/test_g66_production.py",
)
TARGET = base.ROOT / "data/reports/m1_1_c064_G66_MICROPILOT_BUNDLE.zip"

if __name__ == "__main__":
    digest, events = base.build(TARGET)
    print(json.dumps({"bundle": TARGET.name, "sha256": digest, "scanned": events}))
