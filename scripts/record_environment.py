"""Record the real development environment into docs/environment-snapshot.md.

Standard library only, so it also runs before the project is installed. The output is
deterministic for a given machine/environment (no timestamps, no host names, no paths).

Usage:
    uv run python scripts/record_environment.py            # (re)write the snapshot
    uv run python scripts/record_environment.py --check    # exit 1 if the file is stale
    uv run python scripts/record_environment.py --stdout   # print instead of writing

--check ignores the "Git branch" and "Git commit" rows (they are still recorded): the
commit changes as soon as the snapshot itself is committed, which must not make the check fail.

What is recorded is what is DETECTED on the machine running the script. The reference
machine reported by the researcher (GTX 1660 Super 6 GB, i5-10400F, 16 GB RAM) is a
planning assumption and is NOT necessarily this machine.
"""

from __future__ import annotations

import argparse
import hashlib
import os
import platform
import re
import shutil
import subprocess
import sys
import tomllib
from importlib import metadata
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
SNAPSHOT_PATH = REPO_ROOT / "docs" / "environment-snapshot.md"
NOT_DETECTED = "not detected"


def run(*command: str) -> str | None:
    """Run a command and return stripped stdout, or None if unavailable/failing."""
    if shutil.which(command[0]) is None:
        return None
    try:
        result = subprocess.run(
            command,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=20,
            cwd=REPO_ROOT,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    if result.returncode != 0:
        return None
    return result.stdout.strip() or None


def git_branch() -> str:
    # symbolic-ref also works on a repository without commits (rev-parse does not).
    return run("git", "symbolic-ref", "--short", "HEAD") or "not a git repository / detached"


def git_commit() -> str:
    return run("git", "rev-parse", "HEAD") or "none (no commits yet)"


def cpu_description() -> str:
    name: str | None = None
    if sys.platform == "win32":
        try:
            import winreg

            key = winreg.OpenKey(
                winreg.HKEY_LOCAL_MACHINE, r"HARDWARE\DESCRIPTION\System\CentralProcessor\0"
            )
            with key:
                name = str(winreg.QueryValueEx(key, "ProcessorNameString")[0]).strip()
        except OSError:
            name = None
    elif Path("/proc/cpuinfo").is_file():
        for line in (
            Path("/proc/cpuinfo").read_text(encoding="utf-8", errors="replace").splitlines()
        ):
            if line.lower().startswith("model name"):
                name = line.split(":", 1)[1].strip()
                break
    name = re.sub(r"\s+", " ", name or platform.processor() or NOT_DETECTED)
    return f"{name} ({os.cpu_count()} logical cores)"


def ram_description() -> str:
    total_bytes: int | None = None
    if sys.platform == "win32":
        import ctypes

        class MemoryStatus(ctypes.Structure):
            _fields_ = (
                ("dwLength", ctypes.c_ulong),
                ("dwMemoryLoad", ctypes.c_ulong),
                ("ullTotalPhys", ctypes.c_ulonglong),
                ("ullAvailPhys", ctypes.c_ulonglong),
                ("ullTotalPageFile", ctypes.c_ulonglong),
                ("ullAvailPageFile", ctypes.c_ulonglong),
                ("ullTotalVirtual", ctypes.c_ulonglong),
                ("ullAvailVirtual", ctypes.c_ulonglong),
                ("sullAvailExtendedVirtual", ctypes.c_ulonglong),
            )

        status = MemoryStatus()
        status.dwLength = ctypes.sizeof(MemoryStatus)
        if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status)):  # type: ignore[attr-defined,unused-ignore]
            total_bytes = int(status.ullTotalPhys)
    elif Path("/proc/meminfo").is_file():
        for line in (
            Path("/proc/meminfo").read_text(encoding="utf-8", errors="replace").splitlines()
        ):
            if line.startswith("MemTotal:"):
                total_bytes = int(line.split()[1]) * 1024
                break
    if total_bytes is None:
        return NOT_DETECTED
    return f"{total_bytes / 1024**3:.1f} GiB"


def gpu_description() -> str:
    output = run(
        "nvidia-smi",
        "--query-gpu=name,memory.total,driver_version",
        "--format=csv,noheader",
    )
    if output is None:
        return NOT_DETECTED
    return "; ".join(line.strip() for line in output.splitlines())


def lockfile_hash() -> str:
    lock = REPO_ROOT / "uv.lock"
    if not lock.is_file():
        return "uv.lock not found"
    # Normalise line endings so the hash does not depend on checkout settings.
    content = lock.read_bytes().replace(b"\r\n", b"\n")
    return hashlib.sha256(content).hexdigest()


def normalise(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


def requirement_name(requirement: str) -> str:
    match = re.match(r"\s*([A-Za-z0-9][A-Za-z0-9._-]*)", requirement)
    return normalise(match.group(1)) if match else requirement


def direct_dependencies() -> dict[str, list[str]]:
    """Direct runtime and dev dependency names declared in pyproject.toml."""
    data = tomllib.loads((REPO_ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    runtime = [requirement_name(r) for r in data.get("project", {}).get("dependencies", [])]
    dev = [
        requirement_name(r)
        for r in data.get("dependency-groups", {}).get("dev", [])
        if isinstance(r, str)
    ]
    return {"runtime": sorted(set(runtime)), "dev": sorted(set(dev))}


def first_value(dist: metadata.Distribution, key: str) -> str | None:
    values = dist.metadata.get_all(key)
    return values[0] if values else None


def licence_of(dist: metadata.Distribution) -> str:
    expression = first_value(dist, "License-Expression")
    if expression:
        return str(expression)
    licence = first_value(dist, "License")
    if licence and len(licence) < 80 and "\n" not in licence:
        return str(licence)
    classifiers = [
        c.split("::")[-1].strip()
        for c in dist.metadata.get_all("Classifier") or []
        if c.startswith("License ::")
    ]
    if classifiers:
        return "; ".join(classifiers)
    return "not declared in metadata (check the project page)"


def installed_distributions() -> dict[str, metadata.Distribution]:
    found: dict[str, metadata.Distribution] = {}
    for dist in metadata.distributions():
        name = first_value(dist, "Name")
        if name:
            found.setdefault(normalise(name), dist)
    return dict(sorted(found.items()))


VOLATILE_ROW_PREFIXES = ("| Git branch |", "| Git commit |")


def without_volatile_rows(text: str) -> str:
    """Drop the git rows, which legitimately change when the snapshot is committed."""
    return "\n".join(
        line for line in text.splitlines() if not line.startswith(VOLATILE_ROW_PREFIXES)
    )


def build_snapshot() -> str:
    dists = installed_distributions()
    direct = direct_dependencies()
    uv_version = run("uv", "--version") or NOT_DETECTED
    lines: list[str] = [
        "# Environment snapshot",
        "",
        "<!-- Generated by scripts/record_environment.py; do not edit by hand. -->",
        "",
        "Values are what was DETECTED on the machine that ran the script. The researcher-reported",
        "reference machine (GTX 1660 Super 6 GB, i5-10400F, 16 GB RAM) is a planning assumption",
        "and is not necessarily this machine. See [environment.md](environment.md).",
        "",
        "## Machine and toolchain",
        "",
        "| Item | Detected value |",
        "| --- | --- |",
        f"| Git branch | {git_branch()} |",
        f"| Git commit | {git_commit()} |",
        f"| Python | {platform.python_version()} ({platform.python_implementation()}) |",
        f"| OS | {platform.platform()} |",
        f"| CPU | {cpu_description()} |",
        f"| RAM | {ram_description()} |",
        f"| GPU (nvidia-smi) | {gpu_description()} |",
        f"| uv | {uv_version} |",
        f"| uv.lock SHA-256 | `{lockfile_hash()}` |",
        "",
        "## Direct dependencies and licences (from installed package metadata)",
        "",
        "| Package | Scope | Version | Licence |",
        "| --- | --- | --- | --- |",
    ]
    for scope in ("runtime", "dev"):
        for name in direct[scope]:
            dist = dists.get(name)
            if dist is None:
                lines.append(f"| {name} | {scope} | not installed | not installed |")
            else:
                lines.append(f"| {name} | {scope} | {dist.version} | {licence_of(dist)} |")
    lines += [
        "",
        "Licences are the declared metadata values, not a legal review.",
        "",
        "## Installed packages",
        "",
        "| Package | Version |",
        "| --- | --- |",
    ]
    lines += [f"| {name} | {dist.version} |" for name, dist in dists.items()]
    return "\n".join(lines) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0] if __doc__ else None)
    parser.add_argument("--check", action="store_true", help="fail if the snapshot is stale")
    parser.add_argument("--stdout", action="store_true", help="print instead of writing")
    args = parser.parse_args()

    snapshot = build_snapshot()
    if args.stdout:
        sys.stdout.write(snapshot)
        return 0
    if args.check:
        current = SNAPSHOT_PATH.read_text(encoding="utf-8") if SNAPSHOT_PATH.is_file() else ""
        if without_volatile_rows(current) != without_volatile_rows(snapshot):
            print(f"{SNAPSHOT_PATH} is stale; rerun scripts/record_environment.py", file=sys.stderr)
            return 1
        return 0
    SNAPSHOT_PATH.parent.mkdir(parents=True, exist_ok=True)
    with SNAPSHOT_PATH.open("w", encoding="utf-8", newline="\n") as handle:
        handle.write(snapshot)
    print(f"wrote {SNAPSHOT_PATH.relative_to(REPO_ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
