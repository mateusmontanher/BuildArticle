"""Package only the explicit G6.7 reproducibility files and sanitized aggregates."""

import hashlib
import json
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MEMBERS = (
    "configs/c064_g67_v1.json",
    "data/manifests/c064_g67_manifest.json",
    "data/reports/c064_g67_aggregate.json",
    "data/reports/c064_g67_independent_reconciliation.json",
    "data/reports/c064_g67_subject_support.json",
    "docs/g6_g67_materialization_ptbr.md",
    "scripts/g6_g67.py",
    "scripts/g6_g67_bundle.py",
    "scripts/g6_g67_independent_check.py",
    "src/buildarticle/data/c064/g6/g67.py",
    "src/buildarticle/data/c064/g6/g67_inputs.py",
    "tests/test_c064_g67.py",
)
BUNDLE = ROOT / "data/reports/m1_1_c064_G67_MATERIALIZATION_BUNDLE.zip"


def info(name: str) -> zipfile.ZipInfo:
    member = zipfile.ZipInfo(name, date_time=(1980, 1, 1, 0, 0, 0))
    member.compress_type = zipfile.ZIP_DEFLATED
    return member


def main() -> None:
    files = {name: (ROOT / name).read_bytes() for name in MEMBERS}
    hashes = {name: hashlib.sha256(raw).hexdigest() for name, raw in files.items()}
    with zipfile.ZipFile(BUNDLE, "w") as archive:
        for name, raw in sorted(files.items()):
            archive.writestr(info(name), raw)
        archive.writestr(info("SHA256.json"), json.dumps(hashes, indent=2, sort_keys=True) + "\n")
    with zipfile.ZipFile(BUNDLE) as archive:
        if archive.testzip() is not None or set(archive.namelist()) != {*MEMBERS, "SHA256.json"}:
            raise ValueError("bundle integrity or allowlist failure")
        if any(
            hashlib.sha256(archive.read(name)).hexdigest() != sha for name, sha in hashes.items()
        ):
            raise ValueError("bundle member hash mismatch")
    print(f"{hashlib.sha256(BUNDLE.read_bytes()).hexdigest()}  {BUNDLE.name}")


if __name__ == "__main__":
    main()
