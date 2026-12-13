"""Tier-1 reproduction: recompute the FSE-3 results from the final audit bundle, offline.

Usage (any OS, Python >= 3.11 with numpy):

    python scripts/reproduce_fse3.py path/to/FINAL_SCIENTIFIC_EXPERIMENT_AUDIT_BUNDLE.zip

Steps: verify the bundle (hashes, index, credential scan), extract it to a temporary
directory, run ``scripts/fse_analysis.py`` from the bundle's own code on the committed
predictions, and compare every output (tables, figures) byte for byte with the outputs
shipped in the bundle. ``results.json`` is compared leaf by leaf, ignoring only the three
machine-dependent keys (input paths, git head, Python version). No network access and no
model calls are made. Exit code 0 means the results were reproduced exactly.
"""

from __future__ import annotations

import argparse
import filecmp
import json
import os
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path
from typing import Any

IGNORED_RESULT_KEYS = {
    "analysis_manifest/input_roots",
    "analysis_manifest/git_head",
    "analysis_manifest/python",
}


def _flatten(obj: Any, prefix: str = "") -> dict[str, Any]:
    if prefix in IGNORED_RESULT_KEYS:
        return {}
    out: dict[str, Any] = {}
    if isinstance(obj, dict):
        for key, value in obj.items():
            out.update(_flatten(value, f"{prefix}/{key}" if prefix else key))
    elif isinstance(obj, list):
        for i, value in enumerate(obj):
            out.update(_flatten(value, f"{prefix}[{i}]"))
    else:
        out[prefix] = obj
    return out


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("bundle", type=Path, help="FINAL_SCIENTIFIC_EXPERIMENT_AUDIT_BUNDLE.zip")
    parser.add_argument("--workdir", type=Path, help="keep outputs here instead of a temp dir")
    args = parser.parse_args(argv)

    bundle = args.bundle.resolve()
    work = args.workdir or Path(tempfile.mkdtemp(prefix="fse3-repro-"))
    root = work / "bundle"
    out = work / "fse3_commits"
    env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")

    print(f"[1/4] extracting {bundle.name} to {root}")
    with zipfile.ZipFile(bundle) as zf:
        zf.extractall(root)
    env["PYTHONPATH"] = str(root / "code" / "src")

    print("[2/4] verifying bundle integrity")
    subprocess.run(
        [sys.executable, str(root / "code/scripts/fse_final_bundle.py"), "verify", str(bundle)],
        check=True,
        env=env,
    )

    print("[3/4] recomputing FSE-3 from the committed predictions")
    subprocess.run(
        [
            sys.executable,
            str(root / "code/scripts/fse_analysis.py"),
            "--trajectories-dir",
            str(root / "raw/fse1/trajectories"),
            "--replay-dir",
            str(root / "raw/fse2"),
            "--out",
            str(out),
            "--predictions-source",
            "commits",
            "--benchmark-json",
            str(root / "code/runs/fse-v1/benchmark/benchmark_p_b2.json"),
            "--figure-format",
            "svg",
        ],
        check=True,
        env=env,
    )

    print("[4/4] comparing with the outputs shipped in the bundle")
    ref = root / "processed" / "fse3"
    problems = 0
    compared = 0
    for path in sorted(p for p in ref.rglob("*") if p.is_file()):
        rel = path.relative_to(ref)
        new = out / rel
        if rel.name == "results.json":
            continue
        compared += 1
        if not new.exists():
            print(f"  MISSING  {rel}")
            problems += 1
        elif not filecmp.cmp(path, new, shallow=False):
            print(f"  DIFFERS  {rel}")
            problems += 1
    a = _flatten(json.loads((ref / "results.json").read_text(encoding="utf-8")))
    b = _flatten(json.loads((out / "results.json").read_text(encoding="utf-8")))
    for key in sorted(a.keys() | b.keys()):
        if a.get(key, "<absent>") != b.get(key, "<absent>"):
            print(f"  DIFFERS  results.json:{key}")
            problems += 1

    if problems:
        print(f"NOT REPRODUCED: {problems} difference(s) over {compared} files + results.json")
        return 1
    print(
        f"REPRODUCED: {compared} files byte-identical; results.json identical "
        "except input paths, git head and Python version"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
