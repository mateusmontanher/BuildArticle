"""Compare formatter diagnostics from isolated Git archives."""

import io
import json
import subprocess
import zipfile
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

from buildarticle.data.c064.g6.g67_inputs import ROOT, digest, sha

REVISIONS = ("2516a5e", "58d231e")
ARGS = ("format", "--check", ".")
CONFIGS = {"pyproject.toml", "ruff.toml", ".ruff.toml", ".gitignore"}


def git(*args: str) -> bytes:
    return subprocess.check_output(["git", *args], cwd=ROOT)


def compare(
    executable: Path,
    revisions: tuple[str, str] = REVISIONS,
    checkout_overlay: tuple[str, ...] = (),
) -> dict[str, Any]:
    entries: list[dict[str, Any]] = []
    for revision in revisions:
        with TemporaryDirectory(prefix="g68-format-") as temp:
            root = Path(temp).resolve()
            with zipfile.ZipFile(io.BytesIO(git("archive", "--format=zip", revision))) as archive:
                archive.extractall(root)
            subprocess.run(["git", "init", "-q"], cwd=root, check=True)
            for name in checkout_overlay:
                original = root / name
                local = (ROOT / name).read_bytes()
                if local.replace(b"\r\n", b"\n") != original.read_bytes():
                    raise ValueError("checkout overlay is not an EOL-only change")
                original.write_bytes(local)
            command = [str(executable), *ARGS]
            result = subprocess.run(command, cwd=root, capture_output=True, check=False)
            diagnostic = subprocess.run(
                [*command, "--output-format", "json"],
                cwd=root,
                capture_output=True,
                check=False,
            )
            if result.returncode not in (0, 1) or result.returncode != diagnostic.returncode:
                raise ValueError("formatter execution failed or diagnostic flags changed result")
            violations = {
                Path(entry["filename"]).relative_to(root).as_posix(): digest(entry["fix"]["edits"])
                for entry in json.loads(diagnostic.stdout or b"[]")
            }
            configuration = {
                p.relative_to(root).as_posix(): sha(p)
                for p in root.rglob("*")
                if p.is_file() and p.name in CONFIGS and ".git" not in p.parts
            }
            entries.append(
                {
                    "commit": git("rev-parse", revision).decode().strip(),
                    "exit_code": result.returncode,
                    "configuration_sha256": configuration,
                    "violations": violations,
                }
            )
    base, implementation = entries
    old = base["violations"]
    new = implementation["violations"]
    changed = git("diff", "--name-status", "--no-renames", *revisions).decode().splitlines()
    touched = {row.split("\t", 1)[1] for row in changed}
    inherited = old.keys() & new.keys()
    aggravated = {path for path in inherited if old[path] != new[path] or path in touched}
    compared = base["configuration_sha256"] == implementation["configuration_sha256"]
    approved = compared and not (new.keys() - old.keys() or aggravated)
    return {
        "schema": "c064-g68-format-baseline-v1",
        "ruff_version": subprocess.check_output([str(executable), "--version"]).decode().strip(),
        "command": ["ruff", *ARGS],
        "diagnostic_command": ["ruff", *ARGS, "--output-format", "json"],
        "discovery": "Git-tracked archive, fresh Git metadata, repository ignore files",
        "revisions": entries,
        "same_configuration": compared,
        "git_diff_name_status": changed,
        "unchanged_inherited": sorted(inherited - aggravated),
        "introduced": sorted(new.keys() - old.keys()),
        "resolved": sorted(old.keys() - new.keys()),
        "modified_inherited": sorted(aggravated),
        "exception_justified": approved,
        "identical_checkout_eol_overlay_sha256": {
            name: sha(ROOT / name) for name in checkout_overlay
        },
    }


if __name__ == "__main__":
    formatter = ROOT / ".venv/Scripts/ruff.exe"
    result = compare(formatter)
    # These unchanged paths differ only in checkout line endings.
    overlay = (
        "src/buildarticle/data/c064/g51r1/verify.py",
        "tests/test_c064_g6_comparison.py",
        "tests/test_c064_g6_evidence.py",
        "tests/test_g66_production.py",
    )
    local = compare(formatter, checkout_overlay=overlay)
    result["supplemental_checkout_eol_comparison"] = local
    result["exception_justified"] = result["exception_justified"] and local["exception_justified"]
    target = ROOT / "data/reports/c064_g68_format_baseline.json"
    target.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n", newline="\n")
    print(len(result["unchanged_inherited"]), result["exception_justified"])
