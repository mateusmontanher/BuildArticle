"""Build the sanitized G6 Phase II reproducibility bundle (aggregate artifacts only).

Reuses the Phase I allowlist builder: every candidate is checked for credential-shaped
values and row-level fields and scanned against the protected training store without
reporting matches. Restricted ledgers, payloads, snapshots and transcripts are never
candidates. The scan is defense in depth, not proof that no disclosure is possible.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

from g6_sanitized_bundle import ROOT, build

TARGET = ROOT / "data/reports/m1_1_c064_G6_PHASE2_REPRODUCIBILITY_BUNDLE.zip"
PATTERNS = (
    "docs/g6_phase2_*.md",
    "data/reports/c064_g6_phase2_*.json",
    "data/manifests/c064_g6_phase2_*.json",
    "scripts/g6_phase2_*.py",
    "scripts/g6_sanitized_bundle.py",
    "src/buildarticle/data/c064/g6/*.py",
    "tests/test_c064_g6_*.py",
)
FIXED = ("pyproject.toml", "uv.lock", "src/buildarticle/data/c064/outcome_guard.py")


def candidates() -> list[Path]:
    paths = {ROOT / name for name in FIXED}
    for pattern in PATTERNS:
        paths.update(ROOT.glob(pattern))
    if any(not p.is_file() for p in paths) or any("restricted" in p.parts for p in paths):
        raise ValueError("bundle allowlist contains a missing or restricted path")
    return sorted(paths)


if __name__ == "__main__":
    target = ROOT / sys.argv[1] if len(sys.argv) > 1 else TARGET
    fingerprint, events = build(target, candidates())
    print(json.dumps({"bundle": target.name, "sha256": fingerprint, "scanned": events}))
