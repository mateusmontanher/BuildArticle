"""Build LONGITUDINAL_COMPARISON_PILOT_AUDIT_BUNDLE.zip (local, restricted evidence scope).

The bundle is assembled from the pilot run directory, the two smoke run directories, the
tracked sources/docs/configs and the coordinator reports. Every member is listed with its
SHA-256 in ``00_inventory/inventory.json``; the ZIP SHA-256 is written next to the ZIP.

Excluded by policy: credentials (.env), the 49 MB restricted STAPLE eligible bank (hash and
inventory only), Python caches. Usage: python scripts/lp_bundle.py
"""

from __future__ import annotations

import hashlib
import json
import platform
import subprocess
import sys
import zipfile
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
RUN = REPO / "runs" / "longitudinal-pilot-v1"
SMOKE_MOCK = REPO / "runs" / "longitudinal-pilot-v1-smoke-mock"
SMOKE_LIVE = REPO / "runs" / "longitudinal-pilot-v1-smoke-live"
ROOT = "LONGITUDINAL_COMPARISON_PILOT_AUDIT_BUNDLE"
OUT = REPO / "data" / "reports" / f"{ROOT}.zip"
EXCLUDE_NAMES = {".env", "eligible_bank.jsonl"}


def sha(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def git(*args: str) -> str:
    return subprocess.run(["git", *args], cwd=REPO, capture_output=True, text=True).stdout


def files_under(base: Path) -> list[Path]:
    if base.is_file():
        return [base]
    if not base.exists():
        return []
    return sorted(
        p
        for p in base.rglob("*")
        if p.is_file() and p.name not in EXCLUDE_NAMES and "__pycache__" not in p.parts
    )


def plan() -> list[tuple[str, Path, Path]]:
    """(bundle folder, source root, source path) triples."""
    m: list[tuple[str, Path]] = [
        ("01_scientific_contracts", REPO / "src/buildarticle/longitudinal/contracts.py"),
        ("01_scientific_contracts", REPO / "docs/longitudinal/workstreams.md"),
        ("02_preflight", REPO / "docs/longitudinal/l0_preflight_and_decision_record_ptbr.md"),
        ("02_preflight", RUN / "preflight"),
        ("02_preflight", RUN / "p"),
        ("02_preflight/smoke", REPO / "docs/longitudinal/l2_smoke_report_ptbr.md"),
        ("02_preflight/smoke/mock_run", SMOKE_MOCK / "evaluation" / "tables"),
        ("02_preflight/smoke/mock_run", SMOKE_MOCK / "execution_ledger.json"),
        ("02_preflight/smoke/live_run", SMOKE_LIVE),
        ("03_parallel_execution", REPO / "docs/longitudinal/parallel_execution_report_ptbr.md"),
        ("03_parallel_execution", RUN / "manifests"),
        ("04_experimental_freeze", REPO / "data/manifests/lp1_freeze_v1.json"),
        ("05_staple_inventory", RUN / "bank"),
        ("05_staple_inventory", REPO / "scripts/lp_staple_inventory.py"),
        ("06_sampling_schedules", RUN / "schedule"),
        ("06_sampling_schedules", REPO / "configs/longitudinal/sampling_v1.json"),
        ("07_profile_configurations", REPO / "configs/longitudinal/profiles_v1.json"),
        ("07_profile_configurations", REPO / "configs/longitudinal/simulator_prompt_v1.md"),
        ("07_profile_configurations", REPO / ".claude/agents/lp-student-simulator.md"),
        ("08_simulator", RUN / "simulator"),
        ("08_simulator", REPO / "src/buildarticle/longitudinal/simulator"),
        ("09_model_adapters/p", REPO / "src/buildarticle/longitudinal/adapters/p_adapter.py"),
        ("09_model_adapters/p", REPO / "runs/p-m2m3-final-v1/model.json"),
        ("09_model_adapters/p", REPO / "runs/p-m2m3-final-v1/model_manifest.json"),
        ("09_model_adapters/jev", REPO / "src/buildarticle/longitudinal/adapters/jev_adapter.py"),
        ("09_model_adapters/qwen", REPO / "src/buildarticle/longitudinal/adapters/qwen_adapter.py"),
        ("10_shared_histories", RUN / "trajectories"),
        ("11_predictions", RUN / "predictions"),
        ("11_predictions/raw_provider_responses", RUN / "raw"),
        ("12_observed_outcomes", RUN / "evaluation" / "associations.jsonl"),
        ("13_scientific_metrics", RUN / "evaluation" / "metrics.json"),
        ("13_scientific_metrics", RUN / "evaluation" / "rules.json"),
        ("13_scientific_metrics", RUN / "evaluation" / "tables"),
        ("14_cost_and_latency", RUN / "ledger"),
        ("14_cost_and_latency", RUN / "execution_ledger.json"),
        ("14_cost_and_latency", RUN / "analysis" / "cost_summary.json"),
        ("15_longitudinal_analysis", RUN / "analysis"),
        ("16_figures", RUN / "evaluation" / "figures"),
        ("17_independent_qa", RUN / "qa"),
        ("18_reproducibility/src", REPO / "src/buildarticle/longitudinal"),
        ("18_reproducibility/scripts", REPO / "scripts/lp_run.py"),
        ("18_reproducibility/scripts", REPO / "scripts/lp_evaluate.py"),
        ("18_reproducibility/scripts", REPO / "scripts/lp_freeze.py"),
        ("18_reproducibility/scripts", REPO / "scripts/lp_gen_step.ps1"),
        ("18_reproducibility/scripts", REPO / "scripts/lp_smoke_live.py"),
        ("18_reproducibility/scripts", REPO / "scripts/lp_p_verify.py"),
        ("18_reproducibility/scripts", REPO / "scripts/lp_independent_qa.py"),
        ("18_reproducibility/scripts", REPO / "scripts/lp_analysis.py"),
        ("18_reproducibility/scripts", REPO / "scripts/lp_bundle.py"),
        ("18_reproducibility/tests", REPO / "tests/longitudinal"),
        ("18_reproducibility/configs", REPO / "configs/longitudinal"),
        ("18_reproducibility", REPO / "docs/longitudinal/reproduction_ptbr.md"),
        ("18_reproducibility", REPO / "pyproject.toml"),
        ("18_reproducibility", REPO / "uv.lock"),
        ("19_consulting_report", REPO / "docs/longitudinal/consulting_review_ptbr.md"),
        ("19_consulting_report", REPO / "docs/longitudinal/final_report_ptbr.md"),
    ]
    out: list[tuple[str, Path, Path]] = []
    for folder, src in m:
        base = src if src.is_dir() else src.parent
        for f in files_under(src):
            out.append((folder, base, f))
    return out


def main() -> int:
    members: dict[str, Path] = {}
    for folder, base, f in plan():
        rel = f.relative_to(base).as_posix()
        arc = f"{ROOT}/{folder}/{rel}"
        members.setdefault(arc, f)
    inventory = {
        "bundle": ROOT,
        "git_commit": git("rev-parse", "HEAD").strip(),
        "python": sys.version,
        "platform": platform.platform(),
        "excluded_by_policy": sorted(EXCLUDE_NAMES) + ["__pycache__"],
        "restricted_note": (
            "Local restricted evidence (STAPLE-derived items, simulator I/O, provider outputs). "
            "Do not redistribute: STAPLE CC BY-NC; BLK-1 RESEARCHER_AUTHORIZED / "
            "CONTRACTUAL_INTERPRETATION_UNCONFIRMED. The 49 MB eligible bank is represented by "
            "its fingerprint and inventory only."
        ),
        "members": {
            arc: {"sha256": sha(p), "bytes": p.stat().st_size} for arc, p in sorted(members.items())
        },
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    inv_text = json.dumps(inventory, indent=1, sort_keys=True)
    with zipfile.ZipFile(OUT, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
        for arc, p in sorted(members.items()):
            zf.write(p, arc)
        zf.writestr(f"{ROOT}/00_inventory/inventory.json", inv_text)
        zf.writestr(f"{ROOT}/00_inventory/git_log.txt", git("log", "--oneline", "-40"))
    digest = sha(OUT)
    OUT.with_suffix(".zip.sha256").write_text(f"{digest}  {OUT.name}\n", encoding="utf-8")
    print(
        json.dumps(
            {
                "zip": str(OUT),
                "sha256": digest,
                "members": len(members) + 2,
                "bytes": OUT.stat().st_size,
            },
            indent=1,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
