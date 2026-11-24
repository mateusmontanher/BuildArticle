"""Shared paths, hashing, freeze log and protected-artifact digests for C0.6.4 / G3.

G1 and G2 are immutable experimental baselines; this module only *reads* them. Everything G3 produces lives in
``data/processed/m1_1_c064_g3`` (restricted, git-ignored), ``data/taxonomy/c064-shared-es-en-v2`` (if a new taxonomy
version is created), ``configs/c064/g3`` and ``data/manifests/c064_g3_*``.
"""

import datetime as dt
import hashlib
import json
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[5]
G1_OUT = ROOT / "data/processed/m1_1_c064_g1"
G2_OUT = ROOT / "data/processed/m1_1_c064_g2"
G2_PILOT = G2_OUT / "pilot"
OUT = ROOT / "data/processed/m1_1_c064_g3"
CONFIG = ROOT / "configs/c064/g3"
G2_CONFIG = ROOT / "configs/c064/g2"
V1_DIR = ROOT / "data/taxonomy/c064-shared-es-en-v1"
V2_DIR = ROOT / "data/taxonomy/c064-shared-es-en-v2"
FREEZE_LOG = OUT / "freeze_log.jsonl"

V1_VERSION = "c064-shared-es-en-v1"
V1_SHA256 = "a241ce56b85fdfdaba83024878f07c7e2a0b0ace46602b25cc7621c7b764fbee"
G1_FINGERPRINT = "5942a942bd78fc4e3c40ec4e2f26089ad8d44af7fe197bf97c6b5723cd15ead3"
G2_BUNDLE_SHA256 = "6c3888c9e81af33e0630dc8ebc619712e162e9f0849029252d6e3f47e103e878"
G2_PROTOCOL_SHA256 = "33c03fa69e54aba0e10cfaf289d6d1fec5a8a8b8b0224bde3804da610fd21019"
G2_PILOT_MANIFEST_FINGERPRINT = "d8f4b8f86afade039f9ed34b6d0a7c3c06bc973ae1ffcf902702ad96bac624e5"
G2_REFERENCE_SHA256 = "a872663bc2a78838370ce9cb5d8ca5a196a28b2a3cda0e5f94fb860c95e6f5d0"


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def sha256_lf_file(path: Path) -> str:
    """SHA-256 with CRLF folded to LF (Windows checkouts); identical to the G2 convention."""
    return hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def h(*parts: str) -> str:
    return hashlib.sha256("|".join(parts).encode("utf-8")).hexdigest()


def jl_read(path: Path) -> list[dict[str, Any]]:
    return [json.loads(x) for x in path.read_text(encoding="utf-8").splitlines() if x.strip()]


def jl_text(rows: list[dict[str, Any]]) -> str:
    return "".join(json.dumps(r, ensure_ascii=False, sort_keys=True) + "\n" for r in rows)


def write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8", newline="\n")


def write_json(path: Path, obj: Any) -> None:
    write_text(path, json.dumps(obj, indent=2, ensure_ascii=False, sort_keys=True) + "\n")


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
    """Every historical artefact G3 must never modify (G1, G2 and earlier stages)."""
    from buildarticle.data.c064.g1 import run as g1run  # local import: heavy module

    files = list(g1run.protected_files(ROOT))
    for sub in (
        "data/processed/m1_1_c064_g1",
        "data/processed/m1_1_c064_g2",
        "data/taxonomy/c064-shared-es-en-v1",
        "configs/c064/g2",
        "src/buildarticle/data/c064/g1",
        "src/buildarticle/data/c064/g2",
    ):
        d = ROOT / sub
        files += [p for p in sorted(d.rglob("*")) if p.is_file() and "__pycache__" not in p.parts]
    files += [
        ROOT / "data/manifests/c064_g1_selection_manifest.json",
        ROOT / "data/manifests/c064_g2_pilot_manifest.json",
        ROOT / "data/reports/m1_1_c064_G1_SELECTION_REVIEW_BUNDLE.zip",
        ROOT / "data/reports/m1_1_c064_G2_SHARED_TAXONOMY_PILOT_BUNDLE.zip",
        ROOT / "docs/m1_1_c064_g2_implementation.md",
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
