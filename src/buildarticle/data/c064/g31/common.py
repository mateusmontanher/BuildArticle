"""Shared paths, hashing, freeze log and protected-artifact digests for C0.6.4 / G3.1-FC.

G1, G2 and G3 are immutable baselines; this stage only *reads* them. Everything G3.1 produces lives in
``data/processed/m1_1_c064_g31`` (restricted, git-ignored), ``data/taxonomy/c064-shared-es-en-v2.1``,
``configs/c064/g31`` and ``data/manifests/c064_g31_*``.
"""

import datetime as dt
import json
from pathlib import Path
from typing import Any

from buildarticle.data.c064.g3 import common as c3

ROOT = c3.ROOT
G3_OUT = c3.OUT
G3_CONFIG = c3.CONFIG
V2_DIR = c3.V2_DIR
OUT = ROOT / "data/processed/m1_1_c064_g31"
CONFIG = ROOT / "configs/c064/g31"
V21_DIR = ROOT / "data/taxonomy/c064-shared-es-en-v2.1"
FREEZE_LOG = OUT / "freeze_log.jsonl"
REPORTS = ROOT / "data/reports"

V2_VERSION = "c064-shared-es-en-v2"
V21_VERSION = "c064-shared-es-en-v2.1"
V2_SHA256 = "22fd36c478cdc42fc23875c183efde2e8d3b0893f0b0d3868f62a20af6c3ba63"
V2_MIGRATION_SHA256 = "c6443e1627fde209ca5be9a10caf47d48cdc54a4635b5887ff920f5064948719"
G1_FINGERPRINT = c3.G1_FINGERPRINT
G3_PROTOCOL_SHA256 = "a984a1a9dc4f72963cc1d01d38e86668a45d41357811ddfff684a655e5930a5a"
G3_BUNDLE_SHA256 = "263ec73511f597a6838e54dfb0a745bb04ba99cffbc84cda410e17f2bdb5ceec"
G3_FRESH_FINGERPRINT = "ea1b40c2452629c9895bc4a533ff89a9c53fc9c8f1bfbccba30a2706239bf295"
G3_COMMIT = "2bab9e0"

sha256_bytes = c3.sha256_bytes
sha256_text = c3.sha256_text
sha256_lf_file = c3.sha256_lf_file
h = c3.h
jl_read = c3.jl_read
jl_text = c3.jl_text
write_text = c3.write_text
write_json = c3.write_json


def log_event(step: str, **fields: Any) -> dict[str, Any]:
    """Append a timestamped freeze / execution event (proves ordering of freezes versus inference)."""
    OUT.mkdir(parents=True, exist_ok=True)
    ev = {"step": step, "utc": dt.datetime.now(dt.UTC).isoformat(timespec="seconds"), **fields}
    with FREEZE_LOG.open("a", encoding="utf-8", newline="\n") as fh:
        fh.write(json.dumps(ev, sort_keys=True, ensure_ascii=False) + "\n")
    return ev


def read_log() -> list[dict[str, Any]]:
    return jl_read(FREEZE_LOG) if FREEZE_LOG.exists() else []


def protected_paths() -> list[Path]:
    """Every historical artefact G3.1 must never modify (G1, G2, G3 and earlier stages)."""
    files = list(c3.protected_paths())
    for sub in (
        "data/processed/m1_1_c064_g3",
        "data/taxonomy/c064-shared-es-en-v2",
        "configs/c064/g3",
        "src/buildarticle/data/c064/g3",
    ):
        d = ROOT / sub
        files += [p for p in sorted(d.rglob("*")) if p.is_file() and "__pycache__" not in p.parts]
    files += [
        ROOT / "data/manifests/c064_g3_validation_manifest.json",
        ROOT / "data/reports/m1_1_c064_G3_FINAL_VALIDATION_BUNDLE.zip",
        ROOT / "docs/m1_1_c064_g3_implementation.md",
    ]
    return sorted({p for p in files if p.is_file()})


def protected_digests() -> dict[str, str]:
    return {
        str(p.relative_to(ROOT)).replace("\\", "/"): sha256_lf_file(p) for p in protected_paths()
    }


def protected_comparison() -> dict[str, Any]:
    before = json.loads((OUT / "protected_before.json").read_text(encoding="utf-8"))
    after = protected_digests()
    changed = sorted(k for k in before if after.get(k) != before[k])
    return {
        "files_checked": len(before),
        "changed": changed,
        "removed": sorted(set(before) - set(after)),
        "added_in_protected_roots": sorted(set(after) - set(before)),
        "before": before,
        "after": {k: after[k] for k in before if k in after},
    }
