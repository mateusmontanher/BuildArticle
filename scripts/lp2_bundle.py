"""Build LONGITUDINAL_COMPARISON_PILOT_V2_AUDIT_BUNDLE.zip (LP-R / LP2 final deliverable).

    python scripts/lp2_bundle.py [--out data/reports/<NAME>_AUDIT_BUNDLE.zip]

Copies evidence into a staging tree with the frozen section layout, writes a source patch
against the LP1 baseline commit, an inventory with the SHA-256 of every member, zips it
deterministically and writes ``<zip>.sha256``. Refuses to overwrite the LP1 bundle or an
existing V2 bundle. Credentials (.env) are never included.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import subprocess
import zipfile
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
V2 = "runs/longitudinal-pilot-v2"
LP2 = f"{V2}/lp2"
LP1_BASE_COMMIT = "0e10464d4ccedcad4124d27789530752d2e5f0a6"
NAME = "LONGITUDINAL_COMPARISON_PILOT_V2"
DEFAULT_OUT = ROOT / "data/reports/LONGITUDINAL_COMPARISON_PILOT_V2_AUDIT_BUNDLE.zip"
FORBIDDEN = (".env", "credentials", ".sqlite3-journal")

# (section, source glob relative to ROOT, required)
MAP: list[tuple[str, str, bool]] = [
    ("00_inventory", "docs/longitudinal/lpr/BUNDLE_README_ptbr.md", True),
    ("01_lp1_preservation", f"{V2}/preflight/lp1_reproduction/*", True),
    ("01_lp1_preservation", "docs/longitudinal/consulting_review_ptbr.md", True),
    ("01_lp1_preservation", "docs/longitudinal/final_report_ptbr.md", True),
    ("01_lp1_preservation", "data/manifests/lp1_freeze_v1.json", True),
    ("01_lp1_preservation", "docs/longitudinal/lpr/lp1_integrity.json", True),
    ("02_preflight", "docs/longitudinal/lpr_preflight_initial_ptbr.md", True),
    ("02_preflight", "docs/longitudinal/lpr/lpr0_preflight_decisions_ptbr.md", True),
    ("03_remediation_matrix", "docs/longitudinal/lpr/remediation_matrix_final_ptbr.md", True),
    ("03_remediation_matrix", "docs/longitudinal/lpr_remediation_matrix.md", True),
    ("04_shared_contracts", "src/buildarticle/longitudinal/contracts.py", True),
    ("04_shared_contracts", "src/buildarticle/longitudinal/calendar_v2.py", True),
    ("04_shared_contracts", "src/buildarticle/longitudinal/history_windows.py", True),
    ("04_shared_contracts", "src/buildarticle/longitudinal/ledger_v2.py", True),
    ("04_shared_contracts", "src/buildarticle/longitudinal/simulator/attempt_manifest_v2.py", True),
    ("05_parallel_execution", f"{V2}/parallel/*", True),
    ("05_parallel_execution", "docs/longitudinal/lpr/parallel_execution_ptbr.md", True),
    ("06_target_only_remediation", "src/buildarticle/longitudinal/simulator/lesson.py", True),
    ("06_target_only_remediation", "src/buildarticle/longitudinal/simulator/state.py", True),
    ("06_target_only_remediation", "src/buildarticle/longitudinal/adapters/p_adapter.py", True),
    ("06_target_only_remediation", "tests/longitudinal/test_lpr_target_only.py", True),
    ("07_simulator_diagnostics", f"{V2}/simulator_diagnostics/*.json", True),
    ("07_simulator_diagnostics", f"{V2}/simulator_mode/*.json", True),
    ("07_simulator_diagnostics", "configs/longitudinal/profiles_v1.json", True),
    ("07_simulator_diagnostics", "configs/longitudinal/profiles_v2.json", True),
    ("07_simulator_diagnostics", "configs/longitudinal/simulator_prompt_v1.md", True),
    ("07_simulator_diagnostics", "scripts/lpr_simulator_diagnostics.py", True),
    ("07_simulator_diagnostics", "scripts/lpr_simulator_mode_evidence.py", True),
    ("08_retention_and_C4", f"{LP2}/analysis/c4_v2.json", True),
    ("08_retention_and_C4", "src/buildarticle/longitudinal/simulator/c4_diagnostics_v2.py", True),
    ("09_temporal_calendars", "tests/longitudinal/test_calendar_v2.py", True),
    ("09_temporal_calendars", "tests/longitudinal/test_calendar_serialization_v2.py", True),
    ("09_temporal_calendars", "tests/longitudinal/test_calendar_wiring_v2.py", True),
    ("09_temporal_calendars", "tests/longitudinal/test_lpr_history_windows.py", True),
    ("10_staple_sampling", f"{LP2}/schedule/*", True),
    ("10_staple_sampling", "src/buildarticle/longitudinal/agenda_v2.py", True),
    ("11_metrics_and_baselines", "src/buildarticle/longitudinal/evaluation_v2.py", True),
    ("11_metrics_and_baselines", "src/buildarticle/longitudinal/scientific_v2.py", True),
    ("11_metrics_and_baselines", "tests/longitudinal/test_scientific_v2.py", True),
    ("11_metrics_and_baselines", "tests/longitudinal/test_evaluation_v2.py", True),
    ("12_llm_development_experiment", f"{V2}/llm_dev/plan.json", True),
    ("12_llm_development_experiment", f"{V2}/llm_dev/analysis.json", True),
    ("12_llm_development_experiment", f"{V2}/llm_dev/selection_decision.json", True),
    ("12_llm_development_experiment", f"{V2}/llm_dev/execution_log.jsonl", True),
    ("12_llm_development_experiment", f"{V2}/llm_dev/live_run*.log", True),
    ("12_llm_development_experiment/qwen", f"{V2}/llm_dev/qwen_*/**/*", True),
    ("12_llm_development_experiment/deepseek", f"{V2}/llm_dev/deepseek_*/**/*", True),
    ("12_llm_development_experiment", "scripts/lpr_llm_dev.py", True),
    ("12_llm_development_experiment", "src/buildarticle/longitudinal/adapters/llm_v2.py", True),
    (
        "12_llm_development_experiment",
        "src/buildarticle/longitudinal/sensitivity_fixtures_v2.py",
        True,
    ),
    ("13_experimental_freeze", "data/manifests/lp2_freeze_v2.json", True),
    ("13_experimental_freeze", "data/manifests/lp2_freeze_v2.json.sha256", True),
    ("13_experimental_freeze", f"{V2}/freeze/*", True),
    ("13_experimental_freeze", "data/manifests/lp2_freeze_v2_1_jev.json", True),
    ("13_experimental_freeze", "data/manifests/lp2_freeze_v2_1_jev.json.sha256", True),
    ("19_scientific_metrics/jev_v2_1_supplement", f"{V2}/lp2_jev_v2_1/analysis/*.json", True),
    ("19_scientific_metrics/jev_v2_1_supplement", f"{V2}/lp2_jev_v2_1/analysis/*.md", True),
    ("16_predictions/jev_v2_1_supplement", f"{V2}/lp2_jev_v2_1/predictions/**/*", True),
    ("16_predictions/jev_v2_1_supplement", f"{V2}/lp2_jev_v2_1/raw/**/*", True),
    (
        "18_historical_information_ablation/jev_v2_1_supplement",
        f"{V2}/lp2_jev_v2_1/ablation/**/*",
        True,
    ),
    ("13_experimental_freeze", "configs/longitudinal/lp2_llm_config.json", True),
    ("13_experimental_freeze", "configs/longitudinal/budget_lpr_v2.json", True),
    ("13_experimental_freeze", f"{V2}/smoke/smoke_report.json", True),
    ("13_experimental_freeze/smoke_run", f"{V2}/smoke/simulator/**/*", True),
    ("13_experimental_freeze/smoke_run", f"{V2}/smoke/simulator_attempts/*", True),
    ("13_experimental_freeze/smoke_run", f"{V2}/smoke/trajectories/**/*", True),
    ("14_lp2_trajectories", f"{LP2}/trajectories/**/*", True),
    ("14_lp2_trajectories", f"{LP2}/simulator/**/*", True),
    ("14_lp2_trajectories", f"{LP2}/simulator_attempts/*", True),
    ("15_shared_histories", f"{LP2}/analysis/history_fingerprints.json", True),
    ("16_predictions", f"{LP2}/predictions/**/*", True),
    ("16_predictions", f"{LP2}/raw/**/*", True),
    ("17_observed_outcomes", f"{LP2}/analysis/observed_outcomes.csv", True),
    ("17_observed_outcomes", f"{LP2}/analysis/associations.jsonl", True),
    ("18_historical_information_ablation", f"{LP2}/ablation/**/*", True),
    ("18_historical_information_ablation", "scripts/lp2_ablation.py", True),
    ("19_scientific_metrics", f"{LP2}/analysis/metrics.json", True),
    ("19_scientific_metrics", f"{LP2}/analysis/tables_ptbr.md", True),
    ("19_scientific_metrics", "scripts/lp2_analysis.py", True),
    ("20_cost_and_latency", f"{LP2}/analysis/operations.json", True),
    ("20_cost_and_latency", f"{V2}/ledger/ledger_export.json", True),
    ("21_figures", f"{LP2}/analysis/figures/**/*", True),
    ("21_figures", "scripts/lp2_figures.py", True),
    ("22_independent_qa", f"{V2}/qa/**/*", True),
    ("22_independent_qa", "scripts/lpr_independent_qa.py", True),
    ("23_consulting_review", "docs/longitudinal/lpr/consulting_review_v2_ptbr.md", True),
    ("24_reproduction", "docs/longitudinal/lpr/reproduction_v2_ptbr.md", True),
    ("24_reproduction", "scripts/lp_run.py", True),
    ("24_reproduction", "scripts/lp2_*.py", True),
    ("24_reproduction", "scripts/lpr_*.py", True),
    ("24_reproduction", "pyproject.toml", True),
    ("24_reproduction", "uv.lock", True),
    ("25_l6_readiness", "docs/longitudinal/lpr/l6_readiness_ptbr.md", True),
    ("25_l6_readiness", "configs/longitudinal/l6_factorial_template.json", True),
    (
        "25_l6_readiness",
        f"{V2}/simulator_diagnostics/final_irregular_calendar_L6_readiness.json",
        True,
    ),
    ("FINAL_REPORT", "docs/longitudinal/lpr/final_report_v2_ptbr.md", True),
]


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", type=Path, default=DEFAULT_OUT)
    ap.add_argument("--staging", type=Path, default=ROOT / V2 / "bundle_staging")
    args = ap.parse_args()
    if args.out.name == "LONGITUDINAL_COMPARISON_PILOT_AUDIT_BUNDLE.zip":
        raise SystemExit("refusing to overwrite the LP1 bundle")
    if args.out.exists():
        raise SystemExit(f"{args.out} exists; bundles are write-once")
    stage = args.staging / NAME
    if args.staging.exists():
        shutil.rmtree(args.staging)
    stage.mkdir(parents=True)
    missing: list[str] = []
    members: dict[str, str] = {}
    for section, pattern, required in MAP:
        matches = [p for p in sorted(ROOT.glob(pattern)) if p.is_file()]
        if not matches:
            if required:
                missing.append(pattern)
            continue
        base_dir = ROOT / pattern[: pattern.index("*")] if "*" in pattern else ROOT / pattern
        if not base_dir.is_dir():
            base_dir = base_dir.parent
        for src in matches:
            if any(f in src.name for f in FORBIDDEN) or "bundle_staging" in src.parts:
                continue
            rel = src.relative_to(base_dir) if "**" in pattern else Path(src.name)
            dest = stage / section / rel
            if dest.exists() and sha(dest) != sha(src):
                dest = dest.with_name(f"{src.parent.name}__{src.name}")
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, dest)
            members[dest.relative_to(stage).as_posix()] = src.relative_to(ROOT).as_posix()
    if missing:
        raise SystemExit("missing required evidence:\n  " + "\n  ".join(missing))
    patch = subprocess.run(
        [
            "git",
            "diff",
            LP1_BASE_COMMIT,
            "HEAD",
            "--",
            "src",
            "scripts",
            "tests",
            "configs",
            "pyproject.toml",
        ],
        capture_output=True,
        cwd=ROOT,
        check=True,
    ).stdout
    (stage / "24_reproduction" / "source_patch_vs_lp1_baseline.diff").write_bytes(patch)
    head = subprocess.run(
        ["git", "rev-parse", "HEAD"], capture_output=True, text=True, cwd=ROOT, check=True
    ).stdout.strip()
    inventory = []
    for path in sorted(p for p in stage.rglob("*") if p.is_file()):
        rel = path.relative_to(stage).as_posix()
        inventory.append(
            {
                "member": rel,
                "bytes": path.stat().st_size,
                "sha256": sha(path),
                "source": members.get(rel),
            }
        )
    inv = {
        "bundle": NAME,
        "created_at": datetime.now(UTC).isoformat(),
        "git_head": head,
        "lp1_baseline_commit": LP1_BASE_COMMIT,
        "members": inventory,
        "n_members": len(inventory),
    }
    (stage / "00_inventory" / "inventory.json").write_text(json.dumps(inv, indent=1), "utf-8")
    args.out.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(args.out, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for path in sorted(p for p in stage.rglob("*") if p.is_file()):
            info = zipfile.ZipInfo(
                f"{NAME}/{path.relative_to(stage).as_posix()}", (2026, 11, 30, 0, 0, 0)
            )
            info.compress_type = zipfile.ZIP_DEFLATED
            zf.writestr(info, path.read_bytes())
    digest = sha(args.out)
    args.out.with_name(args.out.name + ".sha256").write_text(
        f"{digest}  {args.out.name}\n", "utf-8"
    )
    with zipfile.ZipFile(args.out) as zf:
        bad = zf.testzip()
        names = zf.namelist()
    print(
        json.dumps({"zip": str(args.out), "sha256": digest, "members": len(names), "testzip": bad})
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
