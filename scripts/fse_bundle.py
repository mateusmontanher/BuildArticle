"""Create and verify a clearly labelled partial FSE evidence archive, without overwrites.

This is not the final scientific deliverable. It intentionally exports only a narrow,
explicit allowlist; it never exports trajectory responses, credentials or authorization
records. See the generated README for exclusions and reproduction limits.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
import zipfile
from pathlib import Path, PurePosixPath

ROOT = Path(__file__).resolve().parents[1]
ARCHIVE_NAME = "FINAL_SCIENTIFIC_EXPERIMENT_AUDIT_BUNDLE.zip"

# Exact files and source trees only. Unknown files, raw data, responses, databases,
# authorizations, hidden files and archives never enter the bundle by discovery.
FILES = {
    "pyproject.toml",
    "uv.lock",
    "scripts/fse_bundle.py",
    "scripts/fse_exact_context.py",
    "scripts/fse_benchmark.py",
    "scripts/fse_gen_step.py",
    "scripts/fse_route_smoke.py",
    "scripts/fse_prepare_specs.py",
    "scripts/fse_reduced_design.py",
    "scripts/fse_reduced_budget_projection.py",
    "docs/fse/ORIGINAL_REQUEST.md",
    "docs/fse/HANDOFF_FSE1_BLOCKED.md",
    "docs/fse/HANDOFF_FSE1_BLOCKED.json",
    "docs/fse/FSE0_FREEZE_CANDIDATE_NOT_FROZEN.json",
    "docs/fse/NOTION_FSE_SNAPSHOT.md",
    "docs/fse/NOTION_FSE_REVISED_SNAPSHOT.md",
    "docs/fse/STATUS.md",
    "docs/fse/TASK_REGISTRY.md",
    "docs/fse/DECISION_LOG.md",
    "docs/fse/ERRATA_v1.md",
    "configs/fse/design_v1.json",
    "configs/fse/design_100day_v1.json",
    "configs/fse/profiles_fse_v1.json",
    "configs/fse/providers_v1.json",
    "configs/fse/context_policy_v1.json",
    "configs/fse/budget_policy_v1.json",
    "configs/longitudinal/profiles_v2.json",
    "configs/longitudinal/simulator_prompt_v1.md",
    "data/manifests/lp1_freeze_v1.json",
    "data/manifests/lp2_freeze_v2.json",
    "data/manifests/lp2_freeze_v2_1_jev.json",
    "runs/fse-v1/benchmark/benchmark_p_b2.json",
    "runs/fse-v1/context/calibration_lp2.json",
    "runs/fse-v1/context/projection_v1.json",
    "runs/fse-v1/context/exact_request_bytes_v1.json",
    "runs/fse-v1/context/exact_request_bytes_v2.json",
    "runs/fse-v1/context/reduced_100_day_projection_v1.json",
    "runs/fse-v1/context/exact_request_bytes_short_v1.json",
    "runs/fse-v1/diagnostics/t1_agenda_report.json",
    "runs/fse-v1/diagnostics/t1_calendar_report.json",
    "runs/fse-v1/diagnostics/e_profile_offline.json",
    "runs/fse-v1/diagnostics/e_profile_alternative_offline.json",
}
TREES = {
    "src/buildarticle": {".py", ".txt"},
    "tests/fse": {".py"},
    "tests/longitudinal": {".py"},
    "docs/longitudinal": {".md", ".json"},
    "docs/fse/execution_reports": {".md", ".json"},
    "docs/fse/reviews": {".md"},
}
DENY_NAMES = re.compile(r"(^\.|credential|secret|password|token|\.env)", re.I)
# A last-line check for common literal secrets, not a guarantee that unknown formats are absent.
SECRET_PATTERN = re.compile(
    rb"(?:sk-(?:proj-)?[A-Za-z0-9_-]{20,}|(?:Bearer\s+)[A-Za-z0-9._~-]{24,}|"
    rb"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----)",
    re.I,
)
DOCS = {
    "README.md": """# FSE evidence snapshot — PARTIAL / BLOCKED\n\nThis archive is an intermediate, explicitly incomplete evidence snapshot. It is not an independently audited final FSE bundle and must not be labelled COMPLETE. See docs/fse/STATUS.md and execution reports for observed state. No experimental results are implied by the presence of code or tests.\n\nThe manifest in ARTIFACT_INDEX.json lists included evidence and missing expected inputs. SHA256SUMS.txt covers every other member. The external .sha256 file covers the ZIP. Run `python scripts/fse_bundle.py verify <zip>` with the matching script to verify.\n\nThe snapshot excludes raw trajectories, model responses, request bodies, private state, ledgers, authorization files, credentials, historical datasets and model checkpoints by default. No inference should be made that those items are absent from the machine. Restrictions and omissions mean this archive alone cannot reproduce the full experiment or support article conclusions. Never export restricted data without authorization.\n""",  # noqa: E501
    "DATA_DICTIONARY.md": """# Data dictionary\n\nThis snapshot contains source code, proposed configuration, execution reports and selected offline diagnostic JSON. Consult their own schemas and versions; elapsed_day is a calendar coordinate and lesson_index an ordinal. Outcome convention: 0 correct, 1 incorrect, null not assessable. No FSE trajectory or prediction dataset is represented as present.\n""",  # noqa: E501
    "REPRODUCTION_GUIDE.md": """# Reproduction limits\n\nUse the pinned project dependency files and the commands in execution reports. Offline tests and measurements may require historical code, STAPLE data and a frozen P checkpoint not exported here. The present snapshot is not self-contained for scientific reproduction. Provider calls are not authorized by this archive; no credentials are included. Verify all hashes before examining results.\n""",  # noqa: E501
    "FINAL_SCIENTIFIC_REPORT.md": """# Scientific report: incomplete\n\nTechnical execution: PARTIAL / BLOCKED. Scientific integrity and research findings cannot be assessed for the unexecuted experiment. No conclusion about P, Jev, DeepSeek, baselines, or C4 is claimed. See the included status and preflight findings for evidence and unresolved gates. This is not a final scientific report or external scientific review.\n""",  # noqa: E501
}


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def allowed(root: Path, relative: str) -> Path | None:
    path = root / relative
    parts = PurePosixPath(relative).parts
    if "authorization" in relative.lower() and not relative.startswith(("src/", "tests/")):
        return None
    if any(DENY_NAMES.search(part) for part in parts):
        return None
    if not path.is_file() or path.is_symlink():
        return None
    # Reject symlinked parent directories as well as files.
    cursor = root
    for part in parts[:-1]:
        cursor = cursor / part
        if cursor.is_symlink():
            return None
    if not path.resolve().is_relative_to(root.resolve()):
        return None
    return path


def collect(root: Path) -> tuple[dict[str, bytes], list[str]]:
    members: dict[str, bytes] = {}
    missing: list[str] = []
    for name in sorted(FILES):
        path = allowed(root, name)
        if path is None:
            missing.append(name)
        else:
            members[name] = path.read_bytes()
    for folder, extensions in TREES.items():
        base = root / folder
        if not base.is_dir() or base.is_symlink():
            missing.append(folder + "/")
            continue
        for path in sorted(base.rglob("*")):
            name = path.relative_to(root).as_posix()
            if path.suffix.lower() in extensions and allowed(root, name):
                members[name] = path.read_bytes()
    return members, missing


def build(root: Path, output: Path) -> None:
    root = root.resolve()
    output = output.resolve()
    if output.suffix.lower() != ".zip":
        raise ValueError("output must be a ZIP file")
    sidecar = output.with_name(output.name + ".sha256")
    if output.exists() or sidecar.exists():
        raise FileExistsError("refusing to overwrite the ZIP or its SHA-256 sidecar")
    sources, missing = collect(root)
    for name, data in sources.items():
        if SECRET_PATTERN.search(data):
            raise ValueError(f"possible secret in allowlisted file {name}; inspect before export")
    members = dict(sources)
    members.update({name: text.encode("utf-8") for name, text in DOCS.items()})
    index = {
        "format": "fse-partial-evidence-v1",
        "technical_status": "PARTIAL_BLOCKED",
        "independently_audited": False,
        "reproducibility": "INCOMPLETE; see REPRODUCTION_GUIDE.md",
        "selection": "Explicit allowlist; not an inventory of all files on the machine.",
        "missing_allowlisted_paths": missing,
        "excluded_categories": [
            "credentials",
            "authorization records",
            "raw trajectories and responses",
            "model checkpoints",
            "historical datasets",
            "private state",
            "ledgers",
        ],
        "members": [
            {
                "path": name,
                "sha256": digest(data),
                "bytes": len(data),
                "purpose": "snapshot documentation"
                if name in DOCS
                else "allowlisted source or evidence",
            }
            for name, data in sorted(members.items())
        ],
        "inventory_excludes": ["ARTIFACT_INDEX.json", "SHA256SUMS.txt"],
    }
    members["ARTIFACT_INDEX.json"] = (
        json.dumps(index, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    ).encode()
    members["SHA256SUMS.txt"] = "".join(
        f"{digest(data)}  {name}\n" for name, data in sorted(members.items())
    ).encode()
    output.parent.mkdir(parents=True, exist_ok=True)
    # 'x' is essential: even a race with another process cannot overwrite evidence.
    with zipfile.ZipFile(
        output, mode="x", compression=zipfile.ZIP_DEFLATED, compresslevel=9
    ) as archive:
        for name, data in sorted(members.items()):
            info = zipfile.ZipInfo(name, date_time=(1980, 1, 1, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o100644 << 16
            archive.writestr(info, data, compress_type=zipfile.ZIP_DEFLATED, compresslevel=9)
    with sidecar.open("x", encoding="ascii", newline="\n") as handle:
        handle.write(f"{digest(output.read_bytes())}  {output.name}\n")
    verify(output)


def verify(path: Path) -> None:
    sidecar = path.with_name(path.name + ".sha256")
    expected = sidecar.read_text(encoding="ascii").strip().split("  ")
    if len(expected) != 2 or expected[1] != path.name or expected[0] != digest(path.read_bytes()):
        raise ValueError("ZIP sidecar hash mismatch")
    with zipfile.ZipFile(path) as archive:
        names = archive.namelist()
        if len(names) != len(set(names)) or any(
            name.startswith("/")
            or "\\" in name
            or any(part in ("", ".", "..") for part in name.split("/"))
            for name in names
        ):
            raise ValueError("duplicate or unsafe member path")
        lines = archive.read("SHA256SUMS.txt").decode("ascii").splitlines()
        checks: dict[str, str] = {}
        for line in lines:
            sha, name = line.split("  ", 1)
            if name in checks or not re.fullmatch(r"[0-9a-f]{64}", sha):
                raise ValueError("invalid or duplicate checksum")
            checks[name] = sha
        if set(checks) != set(names) - {"SHA256SUMS.txt"}:
            raise ValueError("checksum inventory does not match ZIP members")
        for name, sha in checks.items():
            if digest(archive.read(name)) != sha:
                raise ValueError(f"member hash mismatch: {name}")
        index = json.loads(archive.read("ARTIFACT_INDEX.json"))
        listed = index["members"]
        indexed_names = [entry["path"] for entry in listed]
        if len(indexed_names) != len(set(indexed_names)) or set(indexed_names) != set(names) - {
            "ARTIFACT_INDEX.json",
            "SHA256SUMS.txt",
        }:
            raise ValueError("artifact index does not match ZIP members")
        for entry in listed:
            data = archive.read(entry["path"])
            if entry["sha256"] != digest(data) or entry["bytes"] != len(data):
                raise ValueError(f"artifact index mismatch: {entry['path']}")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    create = commands.add_parser("build")
    create.add_argument("output", type=Path)
    create.add_argument("--root", type=Path, default=ROOT)
    check = commands.add_parser("verify")
    check.add_argument("archive", type=Path)
    args = parser.parse_args()
    try:
        if args.command == "build":
            build(args.root, args.output)
            print(f"Wrote and verified PARTIAL / BLOCKED snapshot: {args.output}")
        else:
            verify(args.archive)
            print(f"Verified hashes and inventory: {args.archive}")
    except (OSError, ValueError, KeyError, zipfile.BadZipFile, UnicodeError) as exc:
        print(f"FSE bundle error: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
