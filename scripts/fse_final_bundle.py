"""Build and verify the self-sufficient FINAL_SCIENTIFIC_EXPERIMENT_AUDIT_BUNDLE.zip.

    .venv\\Scripts\\python.exe scripts/fse_final_bundle.py build \\
        --out-dir D:\\BuildArticle_FSE\\fse-100d-r2-v1-final [--staging DIR] [--dry-run] \\
        [--allow-missing fse3]
    .venv\\Scripts\\python.exe scripts/fse_final_bundle.py verify <zip>

The bundle is assembled from the FSE handoff root (raw trajectories, paid-call cache,
ledgers, predictions, evaluations, manifests, final analysis), the repository (code,
configs, tests, documentation, reviews) and historical evidence (by reference for the
large historical ZIPs). Every member is hashed into SHA256SUMS.txt and described in
ARTIFACT_INDEX.json (category, purpose, relations); every source file that is not
bundled is listed with a reason in ``exclusions``.

Determinism: sorted member order, fixed 1980-01-01 timestamps, fixed attributes,
ZIP_DEFLATED level 9. The builder never overwrites an existing ZIP, sidecar or report,
and it refuses the build when any member looks like it contains a credential (only the
member path and pattern name are printed, never the matched value).
"""

from __future__ import annotations

import argparse
import csv
import fnmatch
import hashlib
import io
import json
import re
import shutil
import sqlite3
import subprocess
import sys
import zipfile
from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
FSE_ROOT = Path(r"D:\BuildArticle_FSE")
HANDOFF_ROOT = FSE_ROOT / "handoff" / "fse-100d-r2-v1"
DEFAULT_OUT_DIR = FSE_ROOT / "fse-100d-r2-v1-final"

ARCHIVE_NAME = "FINAL_SCIENTIFIC_EXPERIMENT_AUDIT_BUNDLE.zip"
REPORT_NAME = "BUNDLE_BUILD_REPORT.json"
INDEX_NAME = "ARTIFACT_INDEX.json"
SUMS_NAME = "SHA256SUMS.txt"
LICENSE_NAME = "LICENSE_NOTICE.md"
FORMAT = "fse-final-audit-bundle-v1"
FIXED_TIME = (1980, 1, 1, 0, 0, 0)
FINAL_DOCS = (
    "README.md",
    "DATA_DICTIONARY.md",
    "REPRODUCTION_GUIDE.md",
    "FINAL_SCIENTIFIC_REPORT.md",
)
REQUIRED_ROOT = (*FINAL_DOCS, LICENSE_NAME, INDEX_NAME, SUMS_NAME)
ALLOW_MISSING_CHOICES = ("fse3",)

# Repository code selection (git-tracked files only; working-tree content).
CODE_PATHSPECS = (
    "src/buildarticle/fse",
    "src/buildarticle/longitudinal",
    "src/buildarticle/data/v0/contract.py",
    "scripts/fse_*.py",
    "scripts/fse1_*.py",
    "scripts/fse_*.ps1",
    "tests/fse",
    "tests/longitudinal",
    "configs/fse",
    "configs/longitudinal",
    "data/taxonomy/c064-shared-es-en-v2.1",
    ".claude/agents/lp-student-simulator.md",
    "pyproject.toml",
    "uv.lock",
    "requirements*.txt",
)
# The builder and its tests are bundled even before they are committed.
SELF_FILES = ("scripts/fse_final_bundle.py", "tests/fse/test_final_bundle.py")
HISTORICAL_MANIFESTS = (
    "data/manifests/lp1_freeze_v1.json",
    "data/manifests/lp2_freeze_v2.json",
    "data/manifests/lp2_freeze_v2_1_jev.json",
)
REPO_HISTORICAL_ZIPS = (
    "data/reports/LONGITUDINAL_COMPARISON_PILOT_AUDIT_BUNDLE.zip",
    "data/reports/LONGITUDINAL_COMPARISON_PILOT_V2_AUDIT_BUNDLE.zip",
)
SLAM_EMBED = (
    "report_ptbr.md",
    "consulting_report.md",
    "primary.json",
    "scientific.json",
    "longitudinal.json",
    "model_manifest.json",
    "fits.json",
    "configuration.json",
    "selected_candidate.json",
    "independent_qa.json",
    "local_evidence_sha256.json",
    "P_TRAINING_VALIDATION_AUDIT_BUNDLE.zip",
    "P_TRAINING_VALIDATION_AUDIT_BUNDLE.zip.sha256",
)
SLAM_CLOSURE_ZIPS = (
    "data/reports/m1_1_c2_FEATURE_ENGINEERING_CLOSURE_BUNDLE.zip",
    "data/reports/m2_v0_VALIDATION_PREPARATION_CLOSURE_BUNDLE.zip",
)
SLAM_REFERENCE_ONLY = (
    "predictions.npz",
    "horizon_evidence.npz",
    "horizon_evidence_before_review.npz",
)
FSE_ROOT_HISTORICAL_ZIPS = (
    (
        "FINAL_SCIENTIFIC_EXPERIMENT_AUDIT_BUNDLE.zip",
        "preserved historical PARTIAL/BLOCKED FSE bundle",
    ),
    ("FSE0_100DAY_PREFLIGHT_PARTIAL_v1.zip", "FSE-0 100-day preflight partial bundle v1"),
    ("FSE0_100DAY_PREFLIGHT_PARTIAL_v2.zip", "FSE-0 100-day preflight partial bundle v2"),
    ("FSE0_100DAY_PREFLIGHT_PARTIAL_v3.zip", "FSE-0 100-day preflight partial bundle v3"),
    ("FSE0_100DAY_PREFLIGHT_PARTIAL_v4.zip", "FSE-0 100-day preflight partial bundle v4"),
)

# Ordered (regex, category, purpose); the first match wins. Categories:
# raw / processed / operational / documentation / audit / historical / code.
PURPOSES: tuple[tuple[str, str, str], ...] = (
    (r"^README\.md$", "documentation", "Bundle entry point: scope, layout and how to start"),
    (
        r"^DATA_DICTIONARY\.md$",
        "documentation",
        "Field-level dictionary of every dataset in the bundle",
    ),
    (
        r"^REPRODUCTION_GUIDE\.md$",
        "documentation",
        "Step-by-step offline recomputation of all metrics and figures",
    ),
    (r"^FINAL_SCIENTIFIC_REPORT\.md$", "documentation", "Final scientific report and conclusions"),
    (
        r"^LICENSE_NOTICE\.md$",
        "documentation",
        "Licence and permitted-use notice (research, non-commercial)",
    ),
    (
        r"^ARTIFACT_INDEX\.json$",
        "documentation",
        "Machine-readable index of every member (this file)",
    ),
    (r"^SHA256SUMS\.txt$", "documentation", "SHA-256 of every member except itself"),
    (
        r"^raw/fse1/trajectories/generation/[^/]+/spec\.json$",
        "raw",
        "FSE-1 trajectory specification (profile, calendar, agenda) fixed before generation",
    ),
    (
        r"^raw/fse1/trajectories/generation/[^/]+/seal\.json$",
        "raw",
        "FSE-1 trajectory seal binding the completed trajectory by hash",
    ),
    (
        r"^raw/fse1/trajectories/generation/[^/]+/attempts\.jsonl$",
        "raw",
        "FSE-1 per-lesson generation attempt log (retries, divergences)",
    ),
    (
        r"^raw/fse1/trajectories/generation/[^/]+/lessons/",
        "raw",
        "Committed lesson record: exposures, observed outcomes, timing (predictor-visible history)",
    ),
    (
        r"^raw/fse1/trajectories/generation/[^/]+/requests/",
        "raw",
        "Exact request sent to the student simulator for one lesson",
    ),
    (
        r"^raw/fse1/trajectories/generation/[^/]+/responses/",
        "raw",
        "Student simulator response (learner answers) for one lesson",
    ),
    (r"^raw/fse1/trajectories/generation/", "raw", "FSE-1 trajectory generation artefact"),
    (
        r"^raw/fse1/trajectories/private/[^/]+/state_d\d+\.json$",
        "raw",
        "Simulator latent learner state (private ground truth; never shown to predictors)",
    ),
    (r"^raw/fse1/trajectories/private/", "raw", "Private simulator artefact (ground truth)"),
    (
        r"^raw/fse1/HANDOFF_FSE1\.json$",
        "operational",
        "FSE-1 to FSE-2 handoff record (trajectory seals)",
    ),
    (r"^raw/fse1/reports/", "operational", "FSE-1 orchestration log/report"),
    (
        r"^raw/fse2/predictions/commit_index\.jsonl$",
        "operational",
        "Append-only log of every prediction commit attempt (including failures)",
    ),
    (
        r"^raw/fse2/predictions/",
        "raw",
        "Per-lesson prediction commit: all predictors' probabilities and paid-request keys",
    ),
    (
        r"^raw/fse2/evaluations/evaluation_index\.jsonl$",
        "operational",
        "Log of per-lesson evaluations",
    ),
    (
        r"^raw/fse2/evaluations/",
        "processed",
        "Per-lesson evaluation of committed predictions against outcomes",
    ),
    (
        r"^raw/fse2/tables/",
        "processed",
        "Flattened long-format tables of predictions and paid calls",
    ),
    (
        r"^raw/fse2/cache/calls/",
        "raw",
        "Paid provider call record (route, model, usage, cost, hashes)",
    ),
    (r"^raw/fse2/cache/requests/", "raw", "Exact HTTP request body of a paid provider call"),
    (r"^raw/fse2/cache/replies/", "raw", "Exact provider reply body of a paid call"),
    (
        r"^raw/fse2/cache_rejected/",
        "raw",
        "Provider-rejected call records quarantined for retry (D-37/D-38)",
    ),
    (r"^raw/fse2/logs/", "operational", "FSE-2 replay driver stdout/stderr and status logs"),
    (
        r"^raw/fse2/ledgers/[^/]+\.sqlite3$",
        "operational",
        "Append-only budget ledger (SQLite, byte-identical copy)",
    ),
    (r"^raw/fse2/ledgers/[^/]+/schema\.sql$", "operational", "Schema of the budget ledger"),
    (
        r"^raw/fse2/ledgers/[^/]+/[^/]+\.csv$",
        "operational",
        "CSV export of one budget-ledger table (read-only; NULL exported as empty)",
    ),
    (
        r"^manifest/FSE0_FREEZE\.",
        "operational",
        "FSE-0 freeze manifest (frozen experimental design)",
    ),
    (
        r"^manifest/FSE2_REPLAY_ADDENDUM",
        "operational",
        "FSE-2 replay addendum (V1/V2) and hash sidecar",
    ),
    (
        r"^manifest/FSE0_FREEZE_(INVALID|CANDIDATE)",
        "operational",
        "Superseded/invalid freeze manifest kept for audit",
    ),
    (
        r"^manifest/route_smoke/cache/",
        "raw",
        "Route smoke-test paid call cache (records, bodies, replies)",
    ),
    (r"^manifest/route_smoke/", "operational", "Route smoke-test reports"),
    (r"^manifest/", "operational", "Experiment manifest, sidecar or readiness record"),
    (r"^processed/fse3/", "processed", "FSE-3 final analysis output (metrics, tables, figures)"),
    (r"^audits/", "audit", "Independent review / audit report"),
    (r"^docs/execution_reports/", "documentation", "Execution report of an FSE stage"),
    (r"^docs/NOTION_", "documentation", "Snapshot of the Notion project page"),
    (
        r"^docs/",
        "documentation",
        "FSE project documentation (status, decisions, tasks, errata, handoffs)",
    ),
    (
        r"^code/GIT_PROVENANCE\.json$",
        "code",
        "Git HEAD, working-tree status and recent log at build time",
    ),
    (
        r"^code/runs/p-m2m3-final-v1/model\.json$",
        "processed",
        "Frozen P model checkpoint used by FSE-2",
    ),
    (r"^code/runs/fse-v1/benchmark/", "processed", "Offline P benchmark output"),
    (r"^code/src/", "code", "Python source"),
    (r"^code/tests/", "code", "Test suite"),
    (r"^code/scripts/", "code", "Driver / analysis / bundling script"),
    (r"^code/configs/", "code", "Frozen configuration"),
    (r"^code/\.claude/agents/", "code", "Student simulator agent definition (prompt)"),
    (r"^code/", "code", "Project metadata / dependency pin"),
    (
        r"^historical/EXTERNAL_REFERENCES\.json$",
        "historical",
        "Path, size and SHA-256 of historical bundles referenced but not embedded",
    ),
    (r"^historical/sidecars/", "historical", "SHA-256 sidecar of a referenced historical bundle"),
    (r"^historical/manifests/", "historical", "LP1/LP2 freeze manifest"),
    (r"^historical/", "historical", "LP1/LP2/SLAM historical evidence"),
)
_PURPOSES = tuple((re.compile(rx), cat, text) for rx, cat, text in PURPOSES)

# Credential detectors. Only the member path and detector name are ever reported.
SECRET_PATTERNS: tuple[tuple[str, re.Pattern[bytes]], ...] = (
    ("openrouter_key", re.compile(rb"sk-or-[A-Za-z0-9_\-]{8,}")),
    ("anthropic_key", re.compile(rb"sk-ant-[A-Za-z0-9_\-]{8,}")),
    ("openai_style_key", re.compile(rb"(?<![A-Za-z0-9_\-])sk-(?:proj-)?[A-Za-z0-9]{32,}")),
    ("bearer_token", re.compile(rb"Bearer\s+[A-Za-z0-9._~+/\-]{20,}")),
    (
        "credential_assignment",
        re.compile(
            rb"[\"']?(?:api[_-]?key|x-api-key|authorization|access[_-]?token|secret[_-]?key)[\"']?"
            rb"\s*[:=]\s*[\"']?(?:Bearer\s+)?(?![0-9a-f]{40,64}(?:[^0-9A-Za-z]|$))"
            rb"[A-Za-z0-9_\-+/]{24,}",
            re.I,
        ),
    ),
    ("private_key_block", re.compile(rb"-----BEGIN (?:RSA |EC |OPENSSH |DSA )?PRIVATE KEY-----")),
    ("aws_access_key", re.compile(rb"AKIA[0-9A-Z]{16}")),
    ("google_api_key", re.compile(rb"AIza[0-9A-Za-z_\-]{35}")),
)

PLACEHOLDER_TEXT = (
    "# PLACEHOLDER — NOT THE FINAL DOCUMENT\n\n"
    "`{name}` was missing from docs/fse/final/ when this bundle was assembled in dry-run/test "
    "mode. A real build refuses to run without it. Do not cite or distribute this bundle.\n"
)

LICENSE_TEXT = """# Licence and permitted-use notice

**Use: research and non-commercial purposes only.**

This bundle contains text derived from third-party learner-language corpora inside simulator
lesson records, simulator requests/responses and paid-provider request bodies (prompts):

- Duolingo STAPLE (Simultaneous Translation and Paraphrase for Language Education) —
  licence CC BY-NC 4.0. Attribution: Mayhew, S., Bicknell, K., Brust, C., McDowell, B.,
  Monroe, W., & Settles, B. (2020). Simultaneous Translation And Paraphrase for Language
  Education. Proceedings of the Fourth Workshop on Neural Generation and Translation (WNGT),
  ACL. The frozen eligible bank (`code/runs/longitudinal-pilot-v1/bank/`) is derived from it.
- Duolingo SLAM (Second Language Acquisition Modeling) — licence CC BY-NC 4.0.
  Attribution: Settles, B., Brust, C., Gustafson, E., Hagiwara, M., & Madnani, N. (2018).
  Second Language Acquisition Modeling. Proceedings of the Thirteenth Workshop on Innovative
  Use of NLP for Building Educational Applications (BEA), NAACL. The frozen P checkpoint and
  `historical/slam_p/` are derived from it.

Under CC BY-NC, redistribution and adaptation are allowed only with attribution and only for
non-commercial purposes. Any reuse of this bundle must keep this notice and the attributions.
Redistribution of this bundle beyond the research team additionally requires the researcher's
authorization (project data-governance record BLK-1 and provider terms).

Provider outputs (DeepSeek via OpenRouter, Jev/TypeSafe, the Claude-based student simulator)
are included as experimental observations; their use remains subject to the respective
provider terms. Project code licence: the repository contains no open-source licence file; the
code is included solely for audit and reproduction of this experiment, all other rights
reserved by the project author. Project citation: BuildArticle — "Do We Really Need LLMs for
Personalized Learning?", Final Scientific Experiment (FSE) audit bundle, run fse-100d-r2-v1
(2026), unpublished data/software accompanying the article in preparation.

No credentials are included. Rebuilding paid outputs requires your own provider accounts;
all reported metrics can be recomputed offline from the cached requests and replies.
"""


class BundleError(Exception):
    """Fatal, user-facing bundle error."""


class SecretFoundError(BundleError):
    def __init__(self, hits: list[tuple[str, str]]) -> None:
        self.hits = hits
        lines = "\n".join(f"  {path} [{kind}]" for path, kind in hits)
        super().__init__(f"possible credential in {len(hits)} member(s); value not shown:\n{lines}")


@dataclass(frozen=True)
class Sources:
    """Root paths; injectable for tests."""

    repo: Path = REPO_ROOT
    handoff: Path = HANDOFF_ROOT
    fse_root: Path = FSE_ROOT

    @property
    def final_docs(self) -> Path:
        return self.repo / "docs" / "fse" / "final"

    @property
    def fse3(self) -> Path:
        return self.handoff / "fse3"

    def label(self, path: Path) -> str:
        """Portable source label (never an absolute home path)."""
        resolved = path.resolve()
        for name, root in (
            ("handoff", self.handoff),
            ("repo", self.repo),
            ("fse_root", self.fse_root),
        ):
            try:
                return f"{name}:{resolved.relative_to(root.resolve()).as_posix()}"
            except ValueError:
                continue
        return f"external:{path.name}"


@dataclass
class Member:
    path: str
    source: Path | None = None
    data: bytes | None = None
    origin: str = ""

    def size(self) -> int:
        if self.data is not None:
            return len(self.data)
        assert self.source is not None
        return self.source.stat().st_size

    def read(self) -> bytes:
        if self.data is not None:
            return self.data
        assert self.source is not None
        return self.source.read_bytes()


@dataclass
class Plan:
    sources: Sources
    members: dict[str, Member] = field(default_factory=dict)
    exclusions: list[dict[str, Any]] = field(default_factory=list)
    relocations: list[dict[str, str]] = field(default_factory=list)
    missing: list[dict[str, Any]] = field(default_factory=list)
    placeholders: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    consumed: set[Path] = field(default_factory=set)

    def add_file(self, path: str, source: Path) -> None:
        self._check(path)
        self.members[path] = Member(path, source=source, origin=self.sources.label(source))
        self.consumed.add(source.resolve())

    def add_data(self, path: str, data: bytes, origin: str) -> None:
        self._check(path)
        self.members[path] = Member(path, data=data, origin=origin)

    def exclude(self, source: Path, reason: str, **extra: Any) -> None:
        self.consumed.add(source.resolve())
        entry: dict[str, Any] = {"source": self.sources.label(source), "reason": reason}
        entry.update(extra)
        self.exclusions.append(entry)

    def need(self, key: str, what: str, required: bool) -> None:
        self.missing.append({"key": key, "source": what, "required": required})

    def _check(self, path: str) -> None:
        parts = PurePosixPath(path).parts
        if path in self.members:
            raise BundleError(f"duplicate member path: {path}")
        if path.startswith("/") or "\\" in path or any(p in ("", ".", "..") for p in parts):
            raise BundleError(f"unsafe member path: {path}")


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def name_exclusion(name: str) -> str | None:
    """Reason a file must never be bundled, from its name alone."""
    low = name.lower()
    if low == ".fse_replay_driver.lock":
        return "replay driver runtime lock file"
    if low == ".env" or low.startswith(".env."):
        return "environment file (may hold credentials)"
    if "secret" in low:
        return "file name suggests secret material"
    if "credential" in low:
        return "file name suggests credentials"
    if low.endswith((".key", ".pem", ".p12", ".pfx")):
        return "key material"
    if low.endswith(".lock") and low != "uv.lock":
        return "runtime lock file"
    if low.endswith(("-journal", "-wal", "-shm")):
        return "SQLite transient journal (ledger exported from the committed database state)"
    if low.endswith((".pyc", ".pyo")):
        return "Python bytecode"
    return None


DIR_EXCLUSIONS = {
    "__pycache__": "Python bytecode cache",
    ".pytest_cache": "pytest cache",
    ".ruff_cache": "ruff cache",
}


def walk(
    plan: Plan,
    base: Path,
    prefix: str,
    skip: dict[str, str | None] | None = None,
) -> int:
    """Add every file under ``base`` as ``prefix + relative``. ``skip`` maps a relative
    file or directory to an exclusion reason (None: consumed elsewhere, not an exclusion)."""
    skip = skip or {}
    added = 0
    if not base.is_dir():
        return 0
    for path in sorted(base.rglob("*"), key=lambda p: p.relative_to(base).as_posix()):
        if path.is_dir():
            continue
        rel = path.relative_to(base).as_posix()
        parts = rel.split("/")
        hit = next(
            (key for key in skip if rel == key or rel.startswith(key + "/")),
            None,
        )
        if hit is not None:
            reason = skip[hit]
            if reason is None:
                continue
            plan.exclude(path, reason)
            continue
        dir_reason = next((DIR_EXCLUSIONS[p] for p in parts[:-1] if p in DIR_EXCLUSIONS), None)
        if dir_reason:
            plan.exclude(path, dir_reason)
            continue
        if path.is_symlink() or any(
            base.joinpath(*parts[:i]).is_symlink() for i in range(1, len(parts))
        ):
            plan.exclude(path, "symbolic link (not followed)")
            continue
        reason = name_exclusion(path.name)
        if reason:
            plan.exclude(path, reason)
            continue
        plan.add_file(prefix + rel, path)
        added += 1
    return added


def exclude_tree(plan: Plan, base: Path, reason: str) -> None:
    """Record a whole directory as one aggregated exclusion."""
    files = [p for p in base.rglob("*") if p.is_file()]
    for path in files:
        plan.consumed.add(path.resolve())
    plan.exclusions.append(
        {
            "source": plan.sources.label(base) + "/",
            "reason": reason,
            "file_count": len(files),
            "bytes": sum(p.stat().st_size for p in files),
        }
    )


# --------------------------------------------------------------------------- ledgers
def export_ledger(path: Path) -> dict[str, bytes]:
    """Export every table of a SQLite ledger to CSV, opened strictly read-only."""
    uri = path.resolve().as_uri() + "?mode=ro"
    con = sqlite3.connect(uri, uri=True)
    try:
        rows = con.execute(
            "SELECT type, name, sql FROM sqlite_master WHERE sql IS NOT NULL ORDER BY type, name"
        ).fetchall()
        out: dict[str, bytes] = {
            "schema.sql": ("".join(f"{sql};\n" for _, _, sql in rows)).encode("utf-8")
        }
        tables = sorted(
            name for kind, name, _ in rows if kind == "table" and not name.startswith("sqlite_")
        )
        for table in tables:
            cursor = con.execute(f'SELECT * FROM "{table}" ORDER BY 1')
            buffer = io.StringIO()
            writer = csv.writer(buffer, lineterminator="\n")
            writer.writerow([col[0] for col in cursor.description])
            for row in cursor:
                writer.writerow(
                    ["" if v is None else (v.hex() if isinstance(v, bytes) else v) for v in row]
                )
            out[f"{table}.csv"] = buffer.getvalue().encode("utf-8")
    finally:
        con.close()
    return out


# --------------------------------------------------------------------------- code
def _git(repo: Path, *args: str) -> str | None:
    try:
        result = subprocess.run(
            ["git", "-C", str(repo), *args],
            capture_output=True,
            check=True,
            timeout=120,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    return result.stdout.decode("utf-8", errors="replace")


def _is_git_repo(repo: Path) -> bool:
    top = _git(repo, "rev-parse", "--show-toplevel")
    return top is not None and Path(top.strip()).resolve() == repo.resolve()


def _fs_match(repo: Path) -> list[str]:
    found: set[str] = set()
    for spec in CODE_PATHSPECS:
        target = repo / spec
        if "*" not in spec and target.is_dir():
            found.update(p.relative_to(repo).as_posix() for p in target.rglob("*") if p.is_file())
        elif "*" not in spec and target.is_file():
            found.add(spec)
        elif "*" in spec:
            parent = (repo / spec).parent
            if parent.is_dir():
                found.update(
                    p.relative_to(repo).as_posix()
                    for p in parent.iterdir()
                    if p.is_file() and fnmatch.fnmatch(p.relative_to(repo).as_posix(), spec)
                )
    return sorted(found)


IMPORT_RX = re.compile(
    r"^\s*(?:from\s+(buildarticle(?:\.\w+)*)\s+import\s+([\w\s,()]+)|import\s+(buildarticle(?:\.\w+)*))",
    re.M,
)


def _module_files(repo: Path, module: str) -> list[str]:
    """Files implementing ``module`` (and its package __init__ chain) under src/."""
    parts = module.split(".")
    out: list[str] = []
    for i in range(1, len(parts) + 1):
        init = f"src/{'/'.join(parts[:i])}/__init__.py"
        if (repo / init).is_file():
            out.append(init)
    leaf = f"src/{'/'.join(parts)}.py"
    if (repo / leaf).is_file():
        out.append(leaf)
    return out


def import_closure(repo: Path, start: Iterable[str], allowed: set[str] | None) -> list[str]:
    """Transitive ``buildarticle`` imports of the selected Python files."""
    seen = set(start)
    queue = [p for p in sorted(seen) if p.endswith(".py")]
    extra: set[str] = set()
    while queue:
        current = queue.pop()
        try:
            text = (repo / current).read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        for match in IMPORT_RX.finditer(text):
            modules: list[str] = []
            if match.group(1):
                modules.append(match.group(1))
                names = re.split(r"[\s,()]+", match.group(2))
                modules.extend(f"{match.group(1)}.{n}" for n in names if n.isidentifier())
            else:
                modules.append(match.group(3))
            for module in modules:
                for rel in _module_files(repo, module):
                    if rel in seen or (allowed is not None and rel not in allowed):
                        continue
                    seen.add(rel)
                    extra.add(rel)
                    queue.append(rel)
    return sorted(extra)


def plan_code(plan: Plan) -> None:
    repo = plan.sources.repo
    git = _is_git_repo(repo)
    if git:
        listed = _git(repo, "ls-files", "-z", "--", *CODE_PATHSPECS) or ""
        tracked = sorted(set(filter(None, listed.split("\0"))))
        others = (
            _git(repo, "ls-files", "-z", "--others", "--exclude-standard", "--", *CODE_PATHSPECS)
            or ""
        )
        untracked = sorted(set(filter(None, others.split("\0"))) - set(SELF_FILES))
        all_tracked = set(
            filter(None, (_git(repo, "ls-files", "-z", "--", "src") or "").split("\0"))
        )
    else:
        tracked = _fs_match(repo)
        untracked = []
        all_tracked = None
        plan.notes.append("repository is not a git work tree: code selected by filesystem patterns")
    selected = [rel for rel in tracked if (repo / rel).is_file()]
    for rel in SELF_FILES:
        if rel not in selected and (repo / rel).is_file():
            selected.append(rel)
    dependencies = import_closure(repo, selected, all_tracked)
    if dependencies:
        plan.notes.append(
            "code/: added transitive buildarticle import dependencies outside the declared "
            "code set: " + ", ".join(dependencies)
        )
    for rel in sorted(set(selected) | set(dependencies)):
        parts = rel.split("/")
        path = repo / rel
        reason = next((DIR_EXCLUSIONS[p] for p in parts[:-1] if p in DIR_EXCLUSIONS), None)
        reason = reason or name_exclusion(path.name)
        if reason:
            plan.exclude(path, reason)
        else:
            plan.add_file("code/" + rel, path)
    for rel in untracked:
        path = repo / rel
        if path.is_file() and "__pycache__" not in rel.split("/"):
            plan.exclude(path, "untracked in git at build time (not committed code)")
    if git:
        head = (_git(repo, "rev-parse", "HEAD") or "").strip()
        branch = (_git(repo, "rev-parse", "--abbrev-ref", "HEAD") or "").strip()
        status = (_git(repo, "status", "--porcelain") or "").splitlines()
        log = (_git(repo, "log", "--oneline", "-40") or "").splitlines()
        provenance: dict[str, Any] = {
            "git_available": True,
            "head": head,
            "branch": branch,
            "status_porcelain": status,
            "log_oneline_40": log,
            "content_source": "working tree at build time (see status_porcelain for local changes)",
        }
    else:
        provenance = {"git_available": False, "content_source": "filesystem"}
    provenance["selection_pathspecs"] = list(CODE_PATHSPECS)
    provenance["self_files"] = list(SELF_FILES)
    provenance["transitive_dependencies"] = dependencies
    plan.add_data("code/GIT_PROVENANCE.json", dump_json(provenance), "generated:git")

    model = repo / "runs" / "p-m2m3-final-v1" / "model.json"
    if model.is_file():
        plan.add_file("code/runs/p-m2m3-final-v1/model.json", model)
    else:
        plan.need("p_checkpoint", "repo:runs/p-m2m3-final-v1/model.json", True)
    # Frozen STAPLE eligible bank (CC BY-NC derived; needed offline by agenda/corrector checks).
    bank = repo / "runs" / "longitudinal-pilot-v1" / "bank"
    for name in ("eligible_bank.jsonl", "bank_fingerprint.json", "inventory.json"):
        if (bank / name).is_file():
            plan.add_file(f"code/runs/longitudinal-pilot-v1/bank/{name}", bank / name)
        else:
            plan.need("staple_bank", f"repo:runs/longitudinal-pilot-v1/bank/{name}", False)
    bench = repo / "runs" / "fse-v1" / "benchmark"
    if bench.is_dir():
        walk(plan, bench, "code/runs/fse-v1/benchmark/")
    else:
        plan.need("benchmark", "repo:runs/fse-v1/benchmark/", False)


# --------------------------------------------------------------------------- plan
def dump_json(obj: Any) -> bytes:
    return (json.dumps(obj, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode("utf-8")


def plan_bundle(sources: Sources, *, placeholders: bool) -> Plan:
    plan = Plan(sources)
    h = sources.handoff

    # raw/fse1
    for sub, required in (
        ("trajectories/generation", True),
        ("trajectories/private", True),
        ("reports", False),
    ):
        base = h / "fse1" / sub
        if not walk(plan, base, f"raw/fse1/{sub}/"):
            plan.need(f"fse1/{sub}", f"handoff:fse1/{sub}/", required)
    handoff_json = h / "HANDOFF_FSE1.json"
    if handoff_json.is_file():
        plan.add_file("raw/fse1/HANDOFF_FSE1.json", handoff_json)
    else:
        plan.need("handoff_fse1", "handoff:HANDOFF_FSE1.json", True)
    for empty in ("attempts", "checkpoints"):
        folder = h / "fse1" / empty
        if folder.is_dir() and not any(p.is_file() for p in folder.rglob("*")):
            plan.notes.append(f"handoff:fse1/{empty}/ exists but is empty (nothing to bundle)")

    # raw/fse2
    for sub, required in (
        ("predictions", True),
        ("evaluations", True),
        ("tables", True),
        ("cache", True),
        ("cache_rejected", False),
        ("logs", False),
    ):
        if not walk(plan, h / "fse2" / sub, f"raw/fse2/{sub}/"):
            plan.need(f"fse2/{sub}", f"handoff:fse2/{sub}/", required)

    # ledgers: byte copies + CSV exports
    ledgers = [h / "manifest" / "route_smoke" / "budget.sqlite3"]
    retry_dir = h / "fse2" / "retry_ledgers"
    if retry_dir.is_dir():
        ledgers.extend(sorted(retry_dir.glob("*.sqlite3")))
    for ledger in ledgers:
        if not ledger.is_file():
            plan.need(f"ledger/{ledger.name}", sources.label(ledger), True)
            continue
        plan.add_file(f"raw/fse2/ledgers/{ledger.name}", ledger)
        exports = export_ledger(ledger)
        for name in ("events.csv", "reservations.csv"):
            if name not in exports:
                plan.notes.append(f"ledger {ledger.name} has no table for {name}")
        for name, data in sorted(exports.items()):
            plan.add_data(
                f"raw/fse2/ledgers/{ledger.stem}/{name}",
                data,
                f"generated:sqlite-ro:{sources.label(ledger)}",
            )
    plan.relocations.append(
        {
            "source": "handoff:manifest/route_smoke/budget.sqlite3",
            "member": "raw/fse2/ledgers/budget.sqlite3",
            "reason": "all budget ledgers are grouped under raw/fse2/ledgers/ with CSV exports",
        }
    )

    # manifest/
    if not walk(plan, h / "manifest", "manifest/", skip={"route_smoke/budget.sqlite3": None}):
        plan.need("manifest", "handoff:manifest/", True)

    # processed/fse3
    if not walk(plan, sources.fse3, "processed/fse3/"):
        plan.need("fse3", "handoff:fse3/", True)
    # Audit evidence (Audit E O1): clean-room outputs, combined ledger totals, FSE-1 hash list,
    # and the superseded partial smoke run kept as process evidence for D-40.
    walk(plan, h / "fse3_independent", "processed/fse3_independent/")
    walk(plan, h / "fse3_smoke_partial", "processed/fse3_smoke_partial_superseded/")
    for src, member in (
        (h / "fse2" / "ledger_totals_combined.json", "raw/fse2/ledger_totals_combined.json"),
        (h / "FSE1_SHA256SUMS.txt", "raw/fse1/FSE1_SHA256SUMS.txt"),
    ):
        if src.is_file():
            plan.add_file(member, src)
        else:
            plan.need(member, sources.label(src), False)

    # Sweep: every other handoff file is recorded, never silently dropped.
    if h.is_dir():
        for path in sorted(h.rglob("*")):
            if path.is_file() and path.resolve() not in plan.consumed:
                plan.exclude(path, name_exclusion(path.name) or "outside the declared bundle scope")

    # audits/ and docs/
    fse_docs = sources.repo / "docs" / "fse"
    if not walk(plan, fse_docs / "reviews", "audits/"):
        plan.need("reviews", "repo:docs/fse/reviews/", True)
    walk(plan, fse_docs, "docs/", skip={"reviews": None, "final": None})

    # code/
    plan_code(plan)

    # historical/
    walk(plan, sources.repo / "docs" / "longitudinal", "historical/docs/longitudinal/")
    for rel in HISTORICAL_MANIFESTS:
        path = sources.repo / rel
        if path.is_file():
            plan.add_file(f"historical/manifests/{path.name}", path)
    references: list[dict[str, Any]] = []
    candidates = [
        (sources.repo / rel, "LP historical audit bundle") for rel in REPO_HISTORICAL_ZIPS
    ]
    candidates += [(sources.fse_root / name, role) for name, role in FSE_ROOT_HISTORICAL_ZIPS]
    for path, role in candidates:
        entry: dict[str, Any] = {
            "name": path.name,
            "location": sources.label(path),
            "role": role,
            "embedded": False,
        }
        if path.is_file():
            entry["size"] = path.stat().st_size
            entry["sha256"] = sha256_file(path)
        else:
            entry["present"] = False
        sidecar = path.with_name(path.name + ".sha256")
        if sidecar.is_file():
            # Audit E O2: never reuse the final bundle's sidecar name for the historical one.
            prefix = "PARTIAL_HISTORICAL__" if path.name == ARCHIVE_NAME else ""
            member = f"historical/sidecars/{prefix}{sidecar.name}"
            plan.add_file(member, sidecar)
            recorded = sidecar.read_text(encoding="utf-8", errors="replace").split()
            entry["sidecar_member"] = member
            entry["sidecar_matches"] = bool(recorded) and recorded[0].lower() == entry.get("sha256")
        references.append(entry)
    # Audit E R4: SLAM evidence for P (training/validation on real learner data).
    slam = sources.repo / "runs" / "p-m2m3-final-v1"
    for name in SLAM_EMBED:
        if (slam / name).is_file():
            plan.add_file(f"historical/slam_p/{name}", slam / name)
        else:
            plan.need(f"slam/{name}", f"repo:runs/p-m2m3-final-v1/{name}", False)
    for rel in SLAM_CLOSURE_ZIPS:
        if (sources.repo / rel).is_file():
            plan.add_file(f"historical/slam_p/{Path(rel).name}", sources.repo / rel)
    for name in SLAM_REFERENCE_ONLY:
        path = slam / name
        ref: dict[str, Any] = {
            "name": name,
            "location": sources.label(path),
            "role": "SLAM evidence for P (large array; referenced, not embedded)",
            "embedded": False,
        }
        if path.is_file():
            ref["size"] = path.stat().st_size
            ref["sha256"] = sha256_file(path)
        else:
            ref["present"] = False
        references.append(ref)
    plan.add_data(
        "historical/EXTERNAL_REFERENCES.json",
        dump_json(
            {
                "note": "Referenced by path, size and SHA-256 only; not embedded.",
                "references": references,
            }
        ),
        "generated:historical-references",
    )

    # root documents
    for name in FINAL_DOCS:
        path = sources.final_docs / name
        if path.is_file():
            plan.add_file(name, path)
        elif placeholders:
            plan.add_data(
                name, PLACEHOLDER_TEXT.format(name=name).encode("utf-8"), "generated:placeholder"
            )
            plan.placeholders.append(name)
        else:
            plan.need(f"final_docs/{name}", f"repo:docs/fse/final/{name}", True)
    license_path = sources.final_docs / LICENSE_NAME
    if license_path.is_file():
        plan.add_file(LICENSE_NAME, license_path)
    else:
        plan.add_data(LICENSE_NAME, LICENSE_TEXT.encode("utf-8"), "generated:license-notice")
    # Audit E R1: a real build must not ship unfinished root documents.
    if not placeholders:
        for name in (*FINAL_DOCS, LICENSE_NAME):
            member = plan.members.get(name)
            if member is None:
                continue
            text = member.read().decode("utf-8", errors="replace")
            if "PLACEHOLDER" in text or "{{" in text:
                raise BundleError(f"root document {name} still contains placeholder text")
    if sources.final_docs.is_dir():
        for path in sorted(sources.final_docs.rglob("*")):
            if path.is_file() and path.resolve() not in plan.consumed:
                plan.exclude(path, "not a recognised root document")
    plan.exclusions.sort(key=lambda e: (e["source"], e["reason"]))
    return plan


# --------------------------------------------------------------------------- index
def classify(path: str) -> tuple[str, str]:
    for rx, category, purpose in _PURPOSES:
        if rx.search(path):
            return category, purpose
    return "operational", "Unclassified member"


GEN_RX = re.compile(
    r"^raw/fse1/trajectories/generation/(?P<t>[^/]+)/(?P<kind>lessons|requests|responses)/"
    r"d(?P<n>\d+)(?:_request|_response)?\.json$"
)
TRAJ_RX = re.compile(
    r"^raw/fse1/trajectories/generation/(?P<t>[^/]+)/(?P<f>spec\.json|seal\.json|attempts\.jsonl)$"
)
STATE_RX = re.compile(r"^raw/fse1/trajectories/private/(?P<t>[^/]+)/state_d(?P<n>\d+)\.json$")
PRED_RX = re.compile(r"^raw/fse2/(?P<kind>predictions|evaluations)/(?P<t>[^/]+)/L(?P<n>\d+)\.json$")
CALL_RX = re.compile(r"^(?P<root>.+/cache(?:_rejected/[^/]+)?)/calls/(?P<k>[0-9a-f]{64})\.json$")
ROLE = {
    "lessons": "lesson",
    "requests": "simulator_request",
    "responses": "simulator_response",
    "predictions": "prediction_commit",
    "evaluations": "evaluation",
}


def build_relations(
    data: dict[str, bytes],
) -> tuple[dict[str, dict[str, Any]], dict[str, list[str]]]:
    """Relation groups: trajectory, lesson (trajectory/lesson_index) and paid-call groups."""
    groups: dict[str, dict[str, Any]] = defaultdict(dict)
    member_groups: dict[str, set[str]] = defaultdict(set)
    calls_by_key: dict[str, str] = {}

    def put(gid: str, role: str, path: str) -> None:
        groups[gid][role] = path
        member_groups[path].add(gid)

    for path in sorted(data):
        if m := TRAJ_RX.match(path):
            put(f"trajectory/{m['t']}", m["f"].split(".")[0], path)
        elif m := GEN_RX.match(path):
            put(f"lesson/{m['t']}/L{int(m['n']):03d}", ROLE[m["kind"]], path)
        elif m := STATE_RX.match(path):
            put(f"lesson/{m['t']}/L{int(m['n']):03d}", "latent_state", path)
        elif m := PRED_RX.match(path):
            put(f"lesson/{m['t']}/L{int(m['n']):03d}", ROLE[m["kind"]], path)
        elif m := CALL_RX.match(path):
            gid = f"call/{m['root']}/{m['k']}"
            put(gid, "call_record", path)
            # Prefer the FSE-2 production cache when a key also exists elsewhere.
            if m["root"] == "raw/fse2/cache" or m["k"] not in calls_by_key:
                calls_by_key[m["k"]] = gid
            try:
                record = json.loads(data[path])
            except (ValueError, UnicodeError):
                continue
            for field_name, folder, role in (
                ("body_sha256", "requests", "request_body"),
                ("reply_sha256", "replies", "reply_body"),
            ):
                digest = record.get(field_name) if isinstance(record, dict) else None
                target = f"{m['root']}/{folder}/{digest}.bin"
                if isinstance(digest, str) and target in data:
                    put(gid, role, target)
    for path in sorted(data):
        m = PRED_RX.match(path)
        if not m or m["kind"] != "predictions":
            continue
        gid = f"lesson/{m['t']}/L{int(m['n']):03d}"
        try:
            body = json.loads(data[path]).get("body", {})
            paid = body.get("paid_requests", {}) or {}
        except (ValueError, UnicodeError, AttributeError):
            continue
        for model, spec in sorted(paid.items()):
            key = spec.get("request_key") if isinstance(spec, dict) else None
            if isinstance(key, str) and key in calls_by_key:
                call_gid = calls_by_key[key]
                groups[gid].setdefault("paid_calls", {})[model] = call_gid
                for call_member in groups[call_gid].values():
                    if isinstance(call_member, str):
                        member_groups[call_member].add(gid)
    for gid in list(groups):
        if gid.startswith("lesson/"):
            traj = gid.split("/")[1]
            if f"trajectory/{traj}" in groups:
                groups[f"trajectory/{traj}"].setdefault("lessons", []).append(gid)
    return dict(sorted(groups.items())), {k: sorted(v) for k, v in member_groups.items()}


def build_index(plan: Plan, data: dict[str, bytes]) -> dict[str, Any]:
    groups, member_groups = build_relations(data)
    members = []
    for path in sorted([*data, INDEX_NAME, SUMS_NAME]):
        category, purpose = classify(path)
        entry: dict[str, Any] = {"path": path, "category": category, "purpose": purpose}
        if path in (INDEX_NAME, SUMS_NAME):
            entry.update(
                {
                    "size": None,
                    "sha256": None,
                    "integrity": "self-referential; ARTIFACT_INDEX.json is hashed in "
                    "SHA256SUMS.txt, "
                    "SHA256SUMS.txt is covered by the external ZIP sidecar",
                }
            )
        else:
            entry.update(
                {
                    "size": len(data[path]),
                    "sha256": sha256(data[path]),
                    "source": plan.members[path].origin,
                }
            )
            if path in member_groups:
                entry["relations"] = member_groups[path]
        members.append(entry)
    categories: dict[str, int] = defaultdict(int)
    for entry in members:
        categories[entry["category"]] += 1
    return {
        "format": FORMAT,
        "bundle": ARCHIVE_NAME,
        "member_count": len(members),
        "total_bytes_indexed": sum(e["size"] or 0 for e in members),
        "category_counts": dict(sorted(categories.items())),
        "purpose_table": [{"pattern": rx, "category": c, "purpose": p} for rx, c, p in PURPOSES],
        "relations_note": (
            "Lesson groups are keyed trajectory/L<lesson_index>: generation lessons dNNN, "
            "simulator "
            "request/response dNNN, private latent state_dNNN (d000 = initial state, no lesson), "
            "prediction commit LNNN, evaluation LNNN and the paid calls named by the prediction's "
            "paid_requests.*.request_key. Call groups link a call record to its exact request "
            "body (body_sha256) and reply body (reply_sha256)."
        ),
        "relation_groups": groups,
        "members": members,
        "exclusions": plan.exclusions,
        "relocations": plan.relocations,
        "missing_sources": plan.missing,
        "placeholder_documents": plan.placeholders,
        "notes": plan.notes,
    }


# --------------------------------------------------------------------------- assembly
def scan_secrets(data: dict[str, bytes]) -> list[tuple[str, str]]:
    hits: list[tuple[str, str]] = []
    for path in sorted(data):
        for kind, rx in SECRET_PATTERNS:
            if rx.search(data[path]):
                hits.append((path, kind))
    return hits


@dataclass
class Assembly:
    plan: Plan
    data: dict[str, bytes]
    secret_hits: list[tuple[str, str]]
    source_changes: list[str] = field(default_factory=list)


def tree_snapshot(root: Path) -> dict[str, tuple[int, int]]:
    """(size, mtime_ns) of every file under ``root``; used to detect concurrent writers."""
    if not root.is_dir():
        return {}
    out: dict[str, tuple[int, int]] = {}
    for path in root.rglob("*"):
        try:
            if path.is_file():
                stat = path.stat()
                out[path.relative_to(root).as_posix()] = (stat.st_size, stat.st_mtime_ns)
        except OSError:
            out[path.relative_to(root).as_posix()] = (-1, -1)
    return out


def assemble(
    sources: Sources,
    *,
    allow_missing: Iterable[str] = (),
    placeholders: bool = False,
    dry_run: bool = False,
) -> Assembly:
    before = tree_snapshot(sources.handoff)
    plan = plan_bundle(sources, placeholders=placeholders or dry_run)
    if (sources.handoff / "fse2" / ".fse_replay_driver.lock").exists():
        plan.notes.append(
            "handoff:fse2/.fse_replay_driver.lock is present (excluded). Verify the FSE-2 driver "
            "has finished; after the final run (594/594 commits) it is a stale lock file"
        )
    allowed = set(allow_missing)
    blocking = [m for m in plan.missing if m["required"] and m["key"] not in allowed]
    if blocking and not dry_run:
        raise BundleError(
            "required source(s) missing: "
            + "; ".join(m["source"] for m in blocking)
            + (
                " (use --allow-missing fse3 to bundle without FSE-3)"
                if any(m["key"] == "fse3" for m in blocking)
                else ""
            )
        )
    data = {path: member.read() for path, member in sorted(plan.members.items())}
    after = tree_snapshot(sources.handoff)
    changes = sorted(k for k in before.keys() | after.keys() if before.get(k) != after.get(k))
    if changes and not dry_run:
        raise BundleError(
            f"handoff tree changed during assembly ({len(changes)} file(s), e.g. "
            f"{', '.join(changes[:3])}); stop the FSE-2 replay driver and rebuild"
        )
    hits = scan_secrets(data)
    if hits and not dry_run:
        raise SecretFoundError(hits)
    data[INDEX_NAME] = dump_json(build_index(plan, data))
    data[SUMS_NAME] = "".join(f"{sha256(data[p])}  {p}\n" for p in sorted(data)).encode("ascii")
    return Assembly(plan, data, hits, changes)


def write_zip(data: dict[str, bytes], target: Path) -> None:
    with zipfile.ZipFile(
        target, mode="x", compression=zipfile.ZIP_DEFLATED, compresslevel=9
    ) as archive:
        for name in sorted(data):
            info = zipfile.ZipInfo(name, date_time=FIXED_TIME)
            info.compress_type = zipfile.ZIP_DEFLATED
            info.create_system = 3
            info.external_attr = 0o100644 << 16
            archive.writestr(info, data[name], compress_type=zipfile.ZIP_DEFLATED, compresslevel=9)


def prefix_of(path: str) -> str:
    parts = path.split("/")
    if len(parts) == 1:
        return "(root)"
    if parts[0] in ("raw", "processed"):
        return "/".join(parts[:2]) + "/"
    return parts[0] + "/"


def per_prefix(data: dict[str, bytes]) -> dict[str, dict[str, int]]:
    totals: dict[str, dict[str, int]] = defaultdict(lambda: {"members": 0, "bytes": 0})
    for path, blob in data.items():
        bucket = totals[prefix_of(path)]
        bucket["members"] += 1
        bucket["bytes"] += len(blob)
    return dict(sorted(totals.items()))


def build(
    sources: Sources,
    out_dir: Path,
    *,
    staging: Path | None = None,
    allow_missing: Iterable[str] = (),
    placeholders: bool = False,
) -> dict[str, Any]:
    """Real build. ``placeholders`` exists for tests only (not exposed on the CLI)."""
    out_dir = out_dir.resolve()
    target = out_dir / ARCHIVE_NAME
    sidecar = out_dir / (ARCHIVE_NAME + ".sha256")
    report_path = out_dir / REPORT_NAME
    for existing in (target, sidecar, report_path):
        if existing.exists():
            raise BundleError(f"refusing to overwrite existing {existing}")
    assembly = assemble(sources, allow_missing=allow_missing, placeholders=placeholders)
    staging = (staging or out_dir).resolve()
    staging.mkdir(parents=True, exist_ok=True)
    out_dir.mkdir(parents=True, exist_ok=True)
    partial = staging / (ARCHIVE_NAME + ".partial")
    if partial.exists():
        raise BundleError(f"stale partial archive present: {partial}; remove it after inspection")
    try:
        write_zip(assembly.data, partial)
        verify(partial, check_sidecar=False)
        if target.exists():
            raise BundleError(f"refusing to overwrite existing {target}")
        shutil.move(str(partial), str(target))
    finally:
        if partial.exists():
            partial.unlink()
    zip_sha = sha256_file(target)
    with sidecar.open("x", encoding="ascii", newline="\n") as handle:
        handle.write(f"{zip_sha}  {ARCHIVE_NAME}\n")
    verify(target)
    report = {
        "format": FORMAT + "-build-report",
        "bundle": ARCHIVE_NAME,
        "member_count": len(assembly.data),
        "total_uncompressed_bytes": sum(len(b) for b in assembly.data.values()),
        "zip_bytes": target.stat().st_size,
        "zip_sha256": zip_sha,
        "per_prefix": per_prefix(assembly.data),
        "secret_scan": "PASS",
        "verified": True,
        "exclusions": assembly.plan.exclusions,
        "missing_sources": assembly.plan.missing,
        "allowed_missing": sorted(set(allow_missing)),
        "placeholder_documents": assembly.plan.placeholders,
        "notes": assembly.plan.notes,
    }
    with report_path.open("xb") as handle:
        handle.write(dump_json(report))
    return report


# --------------------------------------------------------------------------- verify
def verify(path: Path, *, check_sidecar: bool = True) -> dict[str, Any]:
    """Re-hash every member, check index/member bijection, root docs and secrets."""
    warnings: list[str] = []
    if check_sidecar:
        sidecar = path.with_name(path.name + ".sha256")
        if sidecar.is_file():
            recorded = sidecar.read_text(encoding="ascii").split()
            if len(recorded) != 2 or recorded[0] != sha256_file(path):
                raise BundleError("ZIP sidecar hash mismatch")
        else:
            warnings.append("no .sha256 sidecar next to the ZIP")
    with zipfile.ZipFile(path) as archive:
        names = archive.namelist()
        if len(names) != len(set(names)):
            raise BundleError("duplicate member names")
        for name in names:
            parts = name.split("/")
            if name.startswith("/") or "\\" in name or any(p in ("", ".", "..") for p in parts):
                raise BundleError(f"unsafe member path: {name}")
        missing_root = [doc for doc in REQUIRED_ROOT if doc not in names]
        if missing_root:
            raise BundleError(f"missing required root document(s): {', '.join(missing_root)}")
        blobs = {name: archive.read(name) for name in names}
    sums: dict[str, str] = {}
    for line in blobs[SUMS_NAME].decode("ascii").splitlines():
        digest, _, name = line.partition("  ")
        if not re.fullmatch(r"[0-9a-f]{64}", digest) or not name or name in sums:
            raise BundleError("malformed or duplicate SHA256SUMS line")
        sums[name] = digest
    if SUMS_NAME in sums:
        raise BundleError("SHA256SUMS.txt must not list itself")
    if set(sums) != set(names) - {SUMS_NAME}:
        diff = sorted(set(sums) ^ (set(names) - {SUMS_NAME}))
        raise BundleError(f"SHA256SUMS inventory does not match members: {diff[:5]}")
    for name, digest in sums.items():
        if sha256(blobs[name]) != digest:
            raise BundleError(f"member hash mismatch: {name}")
    index = json.loads(blobs[INDEX_NAME])
    listed = [entry["path"] for entry in index["members"]]
    if len(listed) != len(set(listed)) or set(listed) != set(names):
        diff = sorted(set(listed) ^ set(names))
        raise BundleError(f"ARTIFACT_INDEX does not match members one-to-one: {diff[:5]}")
    for entry in index["members"]:
        if entry["path"] in (INDEX_NAME, SUMS_NAME):
            continue
        blob = blobs[entry["path"]]
        if entry["sha256"] != sha256(blob) or entry["size"] != len(blob):
            raise BundleError(f"ARTIFACT_INDEX entry mismatch: {entry['path']}")
    hits = scan_secrets(blobs)
    if hits:
        raise SecretFoundError(hits)
    if index.get("placeholder_documents"):
        warnings.append("placeholder root documents: " + ", ".join(index["placeholder_documents"]))
    return {"members": len(names), "warnings": warnings}


# --------------------------------------------------------------------------- CLI
def human(n: int) -> str:
    size = float(n)
    for unit in ("B", "KiB", "MiB", "GiB"):
        if size < 1024 or unit == "GiB":
            return f"{size:,.1f} {unit}" if unit != "B" else f"{n:,} B"
        size /= 1024
    return f"{n} B"


def print_dry_run(assembly: Assembly, allow_missing: set[str]) -> int:
    print(f"DRY RUN - nothing written. Planned members for {ARCHIVE_NAME}:")
    rows = per_prefix(assembly.data)
    width = max(len(k) for k in rows)
    for prefix, row in rows.items():
        print(f"  {prefix:<{width}}  {row['members']:>6} members  {human(row['bytes']):>12}")
    total = sum(len(b) for b in assembly.data.values())
    print(
        f"  {'TOTAL':<{width}}  {len(assembly.data):>6} members  {human(total):>12} ({total:,} B)"
    )
    print(f"Exclusions: {len(assembly.plan.exclusions)}")
    for entry in assembly.plan.exclusions:
        extra = (
            f" [{entry['file_count']} files, {entry['bytes']:,} B]" if "file_count" in entry else ""
        )
        print(f"  - {entry['source']}{extra}: {entry['reason']}")
    for item in assembly.plan.missing:
        state = (
            "ALLOWED"
            if item["key"] in allow_missing
            else ("REQUIRED" if item["required"] else "optional")
        )
        print(f"Missing source ({state}): {item['source']}")
    for name in assembly.plan.placeholders:
        print(f"Placeholder (real build would fail): {name}")
    for note in assembly.plan.notes:
        print(f"Note: {note}")
    if assembly.source_changes:
        print(
            f"WARNING: {len(assembly.source_changes)} handoff file(s) changed during the dry run "
            "(a real build would refuse): " + ", ".join(assembly.source_changes[:5])
        )
    if assembly.secret_hits:
        print("SECRET SCAN: FAILED (values not shown)")
        for path, kind in assembly.secret_hits:
            print(f"  {path} [{kind}]")
        return 2
    print("Secret scan: PASS")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    commands = parser.add_subparsers(dest="command", required=True)
    create = commands.add_parser("build", help="assemble the final bundle")
    create.add_argument("--out-dir", type=Path, default=DEFAULT_OUT_DIR)
    create.add_argument(
        "--staging", type=Path, default=None, help="directory for the temporary .partial ZIP"
    )
    create.add_argument(
        "--dry-run", action="store_true", help="list planned members and totals only"
    )
    create.add_argument(
        "--allow-missing", action="append", choices=ALLOW_MISSING_CHOICES, default=[]
    )
    create.add_argument("--repo", type=Path, default=REPO_ROOT, help=argparse.SUPPRESS)
    create.add_argument("--handoff", type=Path, default=HANDOFF_ROOT, help=argparse.SUPPRESS)
    create.add_argument("--fse-root", type=Path, default=FSE_ROOT, help=argparse.SUPPRESS)
    check = commands.add_parser("verify", help="verify a built bundle")
    check.add_argument("archive", type=Path)
    args = parser.parse_args(argv)
    try:
        if args.command == "build":
            sources = Sources(args.repo, args.handoff, args.fse_root)
            if args.dry_run:
                assembly = assemble(sources, allow_missing=args.allow_missing, dry_run=True)
                return print_dry_run(assembly, set(args.allow_missing))
            report = build(
                sources, args.out_dir, staging=args.staging, allow_missing=args.allow_missing
            )
            print(
                f"Wrote and verified {args.out_dir / ARCHIVE_NAME}: "
                f"{report['member_count']} members, "
                f"{report['total_uncompressed_bytes']:,} B uncompressed, "
                f"zip sha256 {report['zip_sha256']}"
            )
        else:
            result = verify(args.archive)
            for warning in result["warnings"]:
                print(f"WARNING: {warning}")
            print(f"VERIFIED {args.archive}: {result['members']} members")
    except SecretFoundError as exc:
        print(f"FSE final bundle error: {exc}", file=sys.stderr)
        return 3
    except (BundleError, OSError, KeyError, ValueError, zipfile.BadZipFile, sqlite3.Error) as exc:
        print(f"FSE final bundle error: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
