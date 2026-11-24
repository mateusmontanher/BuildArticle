"""Shared paths, frozen reference values and protected-artifact digests for C0.6.4 scale execution.

G1, G2, G3 and G3.1-FC are immutable baselines: this stage only *reads* them. Restricted production data lives in
``data/processed/m1_1_c064_scale`` (git-ignored); frozen configs in ``configs/c064/scale``; sanitized manifests in
``data/manifests/c064_scale_*``.
"""

import datetime as dt
import json
from pathlib import Path
from typing import Any

from buildarticle.data.c064.g31 import common as c31

ROOT = c31.ROOT
G1_OUT = c31.ROOT / "data/processed/m1_1_c064_g1"
G31_OUT = c31.OUT
G31_CONFIG = c31.CONFIG
V21_DIR = c31.V21_DIR
OUT = ROOT / "data/processed/m1_1_c064_scale"
CONFIG = ROOT / "configs/c064/scale"
REPORTS = ROOT / "data/reports"
FREEZE_LOG = OUT / "freeze_log.jsonl"

# Frozen reference values (verified, never silently changed).
G1_FINGERPRINT = c31.G1_FINGERPRINT
V21_VERSION = c31.V21_VERSION
V21_SHA256 = "0f33b8ecf8e385d322f4f469fcb976bbadc72d6e71467b211e93b5b61b195081"
G31_PROTOCOL_SHA256 = "742fa575e2d2ee6fdb493475b2263b9500ca500adfc0133c3bb67b2a9cc17bd1"
G31_VALIDATION_MANIFEST_FP = "0121437d2692dab3bb2a31e2f7bd1b4f9db927d2c5c832a1424075a0d7ddc72f"
G31_BUNDLE_SHA256 = "9b0beb8fb083f281eac08bf059fb12def4c742eb9a11988e4ffe99d1d10f9cea"
G31_COMMIT = "5ab3bde"

sha256_bytes = c31.sha256_bytes
sha256_text = c31.sha256_text
sha256_lf_file = c31.sha256_lf_file
h = c31.h
jl_read = c31.jl_read
jl_text = c31.jl_text
write_text = c31.write_text
write_json = c31.write_json


def utc_now() -> str:
    return dt.datetime.now(dt.UTC).isoformat(timespec="seconds")


def log_event(step: str, **fields: Any) -> dict[str, Any]:
    """Append a timestamped freeze / execution event (restricted local log; no corpus text)."""
    OUT.mkdir(parents=True, exist_ok=True)
    ev = {"step": step, "utc": utc_now(), **fields}
    with FREEZE_LOG.open("a", encoding="utf-8", newline="\n") as fh:
        fh.write(json.dumps(ev, sort_keys=True, ensure_ascii=False) + "\n")
    return ev


def protected_paths() -> list[Path]:
    """Every historical artefact this stage must never modify (G1..G3.1-FC)."""
    files = list(c31.protected_paths())
    for sub in (
        "data/processed/m1_1_c064_g31",
        "data/taxonomy/c064-shared-es-en-v2.1",
        "configs/c064/g31",
        "src/buildarticle/data/c064/g31",
    ):
        d = ROOT / sub
        files += [p for p in sorted(d.rglob("*")) if p.is_file() and "__pycache__" not in p.parts]
    files += [
        ROOT / "data/manifests/c064_g31_validation_manifest.json",
        ROOT / "data/reports/m1_1_c064_G3_1_FINAL_CLOSURE_BUNDLE.zip",
        ROOT / "docs/m1_1_c064_g31_implementation.md",
    ]
    return sorted({p for p in files if p.is_file()})


def protected_digests() -> dict[str, str]:
    return {
        str(p.relative_to(ROOT)).replace("\\", "/"): sha256_lf_file(p) for p in protected_paths()
    }


def record_protected_before() -> dict[str, str]:
    """Write ``protected_before.json`` once; refuse to overwrite an existing baseline."""
    p = OUT / "protected_before.json"
    if p.exists():
        raise FileExistsError(f"{p} already exists; the baseline is frozen")
    digests = protected_digests()
    write_text(p, json.dumps(digests, indent=1, sort_keys=True) + "\n")
    log_event("p0_protected_baseline_recorded", files=len(digests))
    return digests


def protected_comparison() -> dict[str, Any]:
    before = json.loads((OUT / "protected_before.json").read_text(encoding="utf-8"))
    after = protected_digests()
    return {
        "files_checked": len(before),
        "changed": sorted(k for k in before if after.get(k) != before[k]),
        "removed": sorted(set(before) - set(after)),
        "added_in_protected_roots": sorted(set(after) - set(before)),
        "before": before,
        "after": {k: after[k] for k in before if k in after},
    }
