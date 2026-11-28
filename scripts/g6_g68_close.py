"""Capture quality gates and package the sanitized G6.8 closure."""

import argparse
import hashlib
import json
import re
import shutil
import subprocess
import sys
import zipfile
from contextlib import closing
from pathlib import Path
from typing import Any

from g6_g67_independent_check import check
from g6_g68_format import ARGS
from g6_g68_integrity import LOGICAL, TARGET
from g6_g68_statistics import PROTOCOL, write

from buildarticle.data.c064.g6 import g67_inputs as frozen

ROOT = frozen.ROOT
REPORTS = frozen.REPORTS
MANIFEST = frozen.MANIFESTS / "c064_g68_closure_manifest.json"
BUNDLE = REPORTS / "m1_1_c064_G68_CLOSURE_BUNDLE.zip"
G67_BUNDLE_SHA = "91f28a1aac6baac7fbc4b702f5582617551e12242085f1e2909701ca081825b5"
NAMES = (
    "format_baseline",
    "format_exception",
    "quality_gates",
    "invariants",
    "population",
    "subject_support",
    "longitudinal",
    "sensitivity",
    "g7_decision",
)
DOCUMENT = ROOT / "docs/g6_g68_closure_ptbr.md"
CODE = (
    "scripts/g6_g68_format.py",
    "scripts/g6_g68_integrity.py",
    "scripts/g6_g68_statistics.py",
    "scripts/g6_g68_close.py",
    "scripts/g6_g67_independent_check.py",
    "tests/test_c064_g68.py",
    "tests/test_c064_g67.py",
    "tests/test_c064_g6_contract.py",
)


def gates() -> None:
    python = Path(sys.executable)
    ruff = python.with_name("ruff.exe" if sys.platform == "win32" else "ruff")
    uv = shutil.which("uv")
    check(uv is not None, "uv is unavailable")
    assert uv is not None
    commands = {
        "pytest": [str(python), "-m", "pytest"],
        "ruff_lint": [str(ruff), "check", "."],
        "ruff_format_global": [str(ruff), *ARGS],
        "mypy_strict": [str(python), "-m", "mypy", "--strict"],
        "uv_lock": [uv, "lock", "--check"],
    }
    compared = frozen.read(REPORTS / "c064_g68_format_baseline.json")
    expected = compared["supplemental_checkout_eol_comparison"]["revisions"][1]["violations"]
    results: dict[str, Any] = {}
    for name, command in commands.items():
        run = subprocess.run(command, cwd=ROOT, capture_output=True, check=False)
        output = (run.stdout + run.stderr).decode("utf-8", errors="replace")
        summaries = [
            line.strip()
            for line in output.splitlines()
            if re.search(
                r"^=+ .* (passed|failed)|^All checks passed|^Success: no issues|"
                r"files would be reformatted|^Resolved \d+ packages",
                line.strip(),
            )
        ]
        results[name] = {
            "command": [Path(command[0]).stem, *command[1:]],
            "exit_code": run.returncode,
            "result": "PASS" if run.returncode == 0 else "FAIL",
            "summaries": summaries,
        }
        print(name, run.returncode, *summaries, flush=True)
        if name != "ruff_format_global" and run.returncode != 0:
            print(output[-4000:])
    diag = subprocess.run(
        [str(ruff), *ARGS, "--output-format", "json"],
        cwd=ROOT,
        capture_output=True,
        check=False,
    )
    paths = {
        Path(d["filename"]).relative_to(ROOT).as_posix(): frozen.digest(d["fix"]["edits"])
        for d in json.loads(diag.stdout or b"[]")
    }
    variant = compared["revisions"][1]["violations"]
    justified = (
        compared["exception_justified"]
        and results["ruff_format_global"]["exit_code"] == 1
        and diag.returncode == 1
        and paths in (expected, variant)
    )
    results["ruff_format_global"]["observed_violations"] = sorted(paths)
    results["ruff_format_global"]["exception_accepted"] = justified
    results["ruff_format_global"]["ruff_version"] = compared["ruff_version"]
    write("quality_gates", results)
    write(
        "format_exception",
        {
            "schema": "c064-g68-inherited-format-exception-v1",
            "status": "ACCEPTED" if justified else "UNRESOLVED",
            "authority": "Researcher G6.8 authorization and C0.6.4 section 21.10.1",
            "gate": "ruff format --check .",
            "gate_result": results["ruff_format_global"]["result"],
            "scope": "Only proven inherited file/diagnostic pairs, no waiver of other gates",
            "affected_checkout_paths": sorted(paths),
            "normal_git_checkout_paths": sorted(variant),
            "baseline_report_sha256": frozen.sha(REPORTS / "c064_g68_format_baseline.json"),
            "disposition": "No source reformatting and no provider-use authorization",
        },
    )


def verified_g67() -> dict[str, str]:
    previous_manifest = frozen.MANIFESTS / "c064_g67_manifest.json"
    previous = frozen.read(previous_manifest)
    previous_hash = previous.pop("manifest_fingerprint")
    check(previous_hash == frozen.digest(previous), "G6.7 manifest drift")
    paths = {previous_manifest.name: frozen.sha(previous_manifest)}
    for name, expected in previous["reports_sha256"].items():
        path = REPORTS / f"c064_g67_{name}.json"
        paths[path.name] = frozen.sha(path)
        check(paths[path.name] == expected, "G6.7 report drift")
    path = REPORTS / "m1_1_c064_G67_MATERIALIZATION_BUNDLE.zip"
    paths[path.name] = frozen.sha(path)
    check(paths[path.name] == G67_BUNDLE_SHA, "G6.7 bundle drift")
    with zipfile.ZipFile(path) as archive:
        hashes = json.loads(archive.read("SHA256.json"))
        check(
            archive.testzip() is None and set(archive.namelist()) == {*hashes, "SHA256.json"},
            "G6.7 bundle CRC or inventory mismatch",
        )
        for name, expected in hashes.items():
            check(
                hashlib.sha256(archive.read(name)).hexdigest() == expected,
                "G6.7 bundle member drift",
            )
    return paths


def verify_sanitization(members: dict[str, bytes]) -> None:
    """Supplement the fixed allowlist with an exact identifier and secret-marker scan."""
    values: set[bytes] = set()
    for raw in members.values():
        values.update(re.findall(rb"[A-Za-z0-9:_-]+", raw))
        check(
            not re.search(
                rb"-----BEGIN [A-Z ]*PRIVATE KEY-----|sk-(?:proj-|ant-)[A-Za-z0-9_-]{16,}", raw
            ),
            "possible credential in bundle",
        )
    with closing(frozen.ro(TARGET)) as db:
        for event, student in db.execute("SELECT event_id,student_ref FROM events"):
            check(
                event.encode() not in values and student.encode() not in values,
                "training identity in bundle",
            )


def package(paths: set[Path]) -> None:
    members = {p.relative_to(ROOT).as_posix(): p.read_bytes() for p in paths}
    verify_sanitization(members)
    hashes = {name: hashlib.sha256(body).hexdigest() for name, body in members.items()}
    files = {
        **members,
        "SHA256.json": json.dumps(hashes, indent=2, sort_keys=True).encode() + b"\n",
    }
    with zipfile.ZipFile(BUNDLE, "w") as archive:
        for name, data in sorted(files.items()):
            archive.writestr(
                zipfile.ZipInfo(name, (1980, 1, 1, 0, 0, 0)),
                data,
                compress_type=zipfile.ZIP_DEFLATED,
            )
    with zipfile.ZipFile(BUNDLE) as archive:
        check(
            archive.testzip() is None and set(archive.namelist()) == set(files),
            "G6.8 bundle inventory or CRC mismatch",
        )
        check(
            all(hashlib.sha256(archive.read(name)).hexdigest() == h for name, h in hashes.items()),
            "G6.8 bundle member drift",
        )


def close() -> None:
    evidence = {name: frozen.read(REPORTS / f"c064_g68_{name}.json") for name in NAMES}
    quality = evidence["quality_gates"]
    check(
        evidence["format_exception"]["status"] == "ACCEPTED"
        and all(
            g["result"] == "PASS" for name, g in quality.items() if name != "ruff_format_global"
        ),
        "unresolved QA gate",
    )
    checks = evidence["invariants"]
    check(
        checks["logical_sha256"] == LOGICAL and all(checks["checks"].values()),
        "unresolved input or data invariant",
    )
    check(not any(evidence["population"]["delta"].values()), "unresolved population delta")
    prior_fingerprints = verified_g67()
    items = {
        PROTOCOL,
        DOCUMENT,
        *(ROOT / name for name in CODE),
        *(REPORTS / f"c064_g68_{name}.json" for name in NAMES),
    }
    manifest = {
        "schema": "c064-g68-closure-manifest-v1",
        "g66": "COMPLETE",
        "g67": "COMPLETE_WITH_INHERITED_FORMAT_QA_EXCEPTION",
        "g68": "TECHNICALLY_COMPLETE",
        "g6": "TECHNICALLY_CLOSED_RESTRICTED_EXPERIMENTAL",
        "downstream_haiku_model_training": "UNRESOLVED_NOT_AUTHORIZED_BY_THIS_CLOSURE",
        "global_ruff_format": "FAIL_WITH_DOCUMENTED_INHERITED_EXCEPTION",
        "blocking_data_integrity_defects": 0,
        "restricted_dataset_logical_sha256": LOGICAL,
        "protected_input_fingerprints": checks["sources"],
        "g67_public_input_fingerprints": prior_fingerprints,
        "sqlite_schema_sha256": checks["sqlite_schema_sha256"],
        "audit_artifacts_sha256": {
            p.relative_to(ROOT).as_posix(): frozen.sha(p) for p in sorted(items)
        },
        "scope": "No new inference, reserved outcome access, external transfer or training",
    }
    manifest["manifest_fingerprint"] = frozen.digest(manifest)
    MANIFEST.write_text(
        json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8", newline="\n"
    )
    package({*items, MANIFEST})
    print(frozen.sha(BUNDLE), BUNDLE.name)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("gates", "close"))
    args = parser.parse_args()
    if args.action == "gates":
        gates()
    else:
        close()
