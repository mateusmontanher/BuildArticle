"""Build the immutable LP2 V2 experimental freeze (LP-R5 12.4).

    python scripts/lp2_freeze.py candidate   # smoke-only candidate (status CANDIDATE)
    python scripts/lp2_freeze.py final --smoke-report S.json --qa-report Q.json

``final`` writes data/manifests/lp2_freeze_v2.json once (refuses to overwrite), freezes the
LP2 exercise schedule into the LP2 run directory and records every decision with the time it
became effective. Decisions are pre-execution: nothing here is derived from LP2 outcomes.
"""

from __future__ import annotations

import argparse
import dataclasses
import hashlib
import json
import platform
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from buildarticle.longitudinal.adapters.jev_adapter import PINNED_MODEL, JevConfig
from buildarticle.longitudinal.adapters.p_adapter import PAdapter
from buildarticle.longitudinal.agenda_v2 import PairedAgendaSampler, audit_agenda
from buildarticle.longitudinal.contracts import fingerprint
from buildarticle.longitudinal.engine import RunLayout, write_schedule
from buildarticle.longitudinal.simulator.lesson import STATE_MODEL_VERSION
from buildarticle.longitudinal.simulator.profiles import load_profiles
from buildarticle.longitudinal.simulator.prompt import PROMPT_VERSION, prompt_sha256
from buildarticle.longitudinal.staple import load_bank

ROOT = Path(__file__).resolve().parents[1]
BANK = ROOT / "runs/longitudinal-pilot-v1/bank"
PROFILES = ROOT / "configs/longitudinal/profiles_v2.json"
LLM_CONFIG = ROOT / "configs/longitudinal/lp2_llm_config.json"
BUDGET = ROOT / "configs/longitudinal/budget_lpr_v2.json"
LEDGER_DIR = "runs/longitudinal-pilot-v2/ledger"
LP2_RUN = "runs/longitudinal-pilot-v2/lp2"
SMOKE_RUN = "runs/longitudinal-pilot-v2/smoke"
FINAL = ROOT / "data/manifests/lp2_freeze_v2.json"
CANDIDATE = ROOT / "runs/longitudinal-pilot-v2/freeze/lp2_freeze_v2_candidate.json"
AGENDA_SEED = 20261201
SIM_SEED = 20261201
TRAJECTORIES = ("lp2-A-r1", "lp2-D-r1")
SMOKE_TRAJECTORIES = ("lp2-A-r9", "lp2-D-r9")


def sha_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def now() -> str:
    return datetime.now(UTC).isoformat()


def git(*args: str) -> str:
    return subprocess.run(
        ["git", *args], capture_output=True, text=True, check=True, cwd=ROOT
    ).stdout.strip()


def common_args(run_dir: str, freeze_path: str | None, freeze_sha: str | None) -> list[str]:
    args = [
        "--providers",
        "real",
        "--ledger-version",
        "sqlite-v2",
        "--ledger-dir",
        LEDGER_DIR,
        "--budget",
        "configs/longitudinal/budget_lpr_v2.json",
        "--wire",
        "sampler=buildarticle.longitudinal.wiring:build_agenda_v2_sampler",
        "--wire",
        "adapter.QWEN=buildarticle.longitudinal.wiring:build_llm_v2_adapter",
        "--option",
        "bank_dir=runs/longitudinal-pilot-v1/bank",
        "--option",
        "profiles=configs/longitudinal/profiles_v2.json",
        "--option",
        "attribution_version=target-only-v2",
        "--option",
        "history_serialization=calendar-v2",
        "--option",
        f"sim_seed={SIM_SEED}",
        "--option",
        "llm_config=configs/longitudinal/lp2_llm_config.json",
        "--option",
        "jev_transport=live",
        "--option",
        "qwen_transport=live",
        "--option",
        "authorization_ref=RESEARCHER_APPROVAL_LPR_2026-11-30_USD3",
    ]
    if freeze_path and freeze_sha:
        args += [
            "--option",
            f"freeze_manifest={freeze_path}",
            "--option",
            f"freeze_sha256={freeze_sha}",
        ]
    return args


def build(status: str, smoke: dict[str, Any] | None, qa: dict[str, Any] | None) -> dict[str, Any]:
    bank = load_bank(BANK)
    profiles = load_profiles(PROFILES)
    sampler = PairedAgendaSampler(bank)
    plans = {t: sampler.schedule(t, AGENDA_SEED) for t in TRAJECTORIES}
    audit = audit_agenda([p.sampled_subjects for p in plans["lp2-A-r1"]])
    identical = all(
        a.slots == d.slots and a.sampled_subjects == d.sampled_subjects
        for a, d in zip(plans["lp2-A-r1"], plans["lp2-D-r1"], strict=True)
    )
    schedule_fp = None
    if status == "FROZEN":
        schedule_fp = write_schedule(RunLayout(ROOT / LP2_RUN), plans, seed=AGENDA_SEED)
    llm_kwargs = json.loads(LLM_CONFIG.read_text("utf-8"))
    from buildarticle.longitudinal.adapters.llm_v2 import LlmAdapterConfig

    llm_cfg = LlmAdapterConfig(
        **{k: tuple(v) if isinstance(v, list) else v for k, v in llm_kwargs.items()}
    )
    jev_cfg = JevConfig(calendar_serialization_v2=True)
    budget = json.loads(BUDGET.read_text("utf-8"))
    sel = json.loads(
        (ROOT / "runs/longitudinal-pilot-v2/llm_dev/selection_decision.json").read_text("utf-8")
    )
    diag = ROOT / "runs/longitudinal-pilot-v2/simulator_diagnostics"
    doc: dict[str, Any] = {
        "format": "lp2-freeze-v2",
        "status": status,
        "created_at": now(),
        "git_commit": git("rev-parse", "HEAD"),
        "git_dirty_paths": [line for line in git("status", "--porcelain").splitlines() if line][
            :50
        ],
        "lp1_preservation": {
            "audit_bundle": "data/reports/LONGITUDINAL_COMPARISON_PILOT_AUDIT_BUNDLE.zip",
            "audit_bundle_sha256": sha_file(
                ROOT / "data/reports/LONGITUDINAL_COMPARISON_PILOT_AUDIT_BUNDLE.zip"
            ),
            "freeze_file_sha256": sha_file(ROOT / "data/manifests/lp1_freeze_v1.json"),
            "freeze_logical_fingerprint": "70e7c740adef8dd4e91434f0687b56c7d4b1dfa7a6cc2da47cf4061c36741b8d",
        },
        "p_model": PAdapter(attribution_version="target-only-v2").config_document(),
        "profiles": {
            "path": "configs/longitudinal/profiles_v2.json",
            "file_sha256": sha_file(PROFILES),
            "fingerprint": profiles.fingerprint,
            "version": profiles.version,
            "status_in_file": profiles.status,
            "document": profiles.document,
            "lp2_profile_types": ["A", "D"],
        },
        "simulator": {
            "mode": profiles.shared.steering_mode,
            "behaviour_source": (
                "Mathematical simulator with LLM-assisted response generation: the private "
                "probabilistic state draws the intended outcome; Claude Haiku (Claude Code "
                "subagent lp-student-simulator) only materializes the Portuguese answer; the "
                "STAPLE accepted-answer correction decides the observed outcome. Intended/"
                "observed disagreements are recorded; responses are never regenerated to reach "
                "an outcome and observed correctness is never overwritten."
            ),
            "state_model_version": STATE_MODEL_VERSION,
            "prompt_version": PROMPT_VERSION,
            "prompt_sha256_intended_outcome": prompt_sha256("INTENDED_OUTCOME"),
            "attribution": "target-only-v2",
            "co_tag_difficulty_policy": {
                "co_tag_risk_weight": profiles.shared.co_tag_risk_weight,
                "name": "NONE",
                "evidence": {p.name: sha_file(p) for p in sorted(diag.glob("final_cotag_*.json"))},
                "rationale": (
                    "Compared 0 / 0.10 / 0.25 offline (20 seeds): product-form co-tag risk "
                    "raised A's error from 0.233 to 0.294/0.376 (outside the plausible range) "
                    "and diluted the target retention contrast (I 0.121 -> 0.096/0.067). "
                    "Exercise-level incidental difficulty remains through the persistent "
                    "per-exercise difficulty term (same for A and D) and sentence length."
                ),
            },
            "mode_selection_evidence": {
                "lp1_descriptor_evidence_sha256": sha_file(
                    ROOT / "runs/longitudinal-pilot-v2/simulator_mode/lp1_descriptor_evidence.json"
                ),
                "summary": (
                    "LP1 DESCRIPTOR: 'solid' items 0/216 errors vs 8% model probability; overall "
                    "37.4% observed vs 30.5% model; intended/observed agreement 63%. "
                    "INTENDED_OUTCOME preserves the probabilistic state dynamics."
                ),
            },
            "attempt_policy": {
                "max_attempts_per_lesson": 3,
                "retry_only_on": "schema/transport failure (never on outcome)",
                "ledger": "simulator_attempts/ledger.jsonl + dNN_attempts.json manifests",
            },
            "sim_seed": SIM_SEED,
        },
        "bank": {
            "dir": "runs/longitudinal-pilot-v1/bank",
            "fingerprint": bank.bank_fingerprint,
            "eligible_subjects": list(bank.eligible_subjects()),
        },
        "agenda": {
            "version": PairedAgendaSampler.version,
            "seed": AGENDA_SEED,
            "replica": 1,
            "trajectories": list(TRAJECTORIES),
            "paired_identical": identical,
            "schedule_sha256": schedule_fp,
            "audit_target_lessons": audit,
            "planned_support_outcomes_per_profile": {
                k: 2 * v for k, v in audit["gap_support"].items()
            },
            "exogeneity": (
                "Depends only on bank, seed and replica; never on predictions, rankings, "
                "outcomes, metrics, Q or simulator state."
            ),
        },
        "calendar": {
            "lp2": "DAILY: lesson i on elapsed day i (50 lessons, 50 consecutive days)",
            "lesson_start": "engine.lesson_start_seconds(day) (09:00 of the elapsed day)",
            "irregular_support": "implemented and tested locally (L6 readiness); not executed",
        },
        "c4_v2": {
            "gap_definition": (
                "target_gap = elapsed_day(current lesson) - elapsed_day(last previous lesson "
                "with an assessable outcome on this target); current lesson excluded; both "
                "exercises of a target in a lesson share the pre-lesson gap; first exposures "
                "have no gap and are reported separately"
            ),
            "short_gap_days": [1, 3],
            "long_gap_min_days": 4,
            "diagnostic_bins": ["1", "2-3", "4-7", "8+", "first"],
            "F_u": "error_rate_long_gap - error_rate_short_gap (assessable target outcomes)",
            "I_forgetting": "F_D - F_A",
            "min_assessable_per_cell": 60,
            "min_relevant_interaction": 0.05,
            "min_F_D": 0.03,
            "stratified_check": "mean over (period 1-25/26-50 x prior exposures 1-3/4+) of F_D-F_A > 0",
            "verdict_rule": (
                "NOT_EVALUABLE if any profile x {short,long} cell < 60 assessable outcomes; "
                "MET if I >= 0.05 and F_D >= 0.03 and stratified I > 0; NOT_MET if I < 0 or "
                "F_D <= 0; otherwise INCONCLUSIVE"
            ),
            "inconclusive_interpretation": (
                "INCONCLUSIVE means the observed contrast is positive but below the relevant "
                "size or inconsistent across strata; it is neither evidence for nor against "
                "the forgetting mechanism with one trajectory per profile"
            ),
            "bootstrap_seed": 20261201,
            "bootstrap_replicates": 2000,
            "plausible_prevalence_ranges": {"A": [0.12, 0.40], "D": [0.15, 0.45]},
            "operating_characteristic_mock": (
                "Under the frozen parameters with perfect rendering, 17/20 offline seeds MET, "
                "3/20 INCONCLUSIVE, 0 NOT_MET (diagnostics final_cotag_0.json)"
            ),
            "not_sufficient": "A higher overall error rate of D is never sufficient for MET",
        },
        "jev": {
            "model": PINNED_MODEL,
            "primitive": "Noul (independent subject propositions, one grouped request)",
            "score_semantics": jev_cfg.score_semantics,
            "config_fingerprint": jev_cfg.fingerprint(),
            "config": {k: v for k, v in dataclasses.asdict(jev_cfg).items() if k != "raw_dir"},
            "information": "admissible observed history (calendar-v2, target-only), no P features",
        },
        "llm": {
            "selected_variant": sel["final_selection"],
            "selection_status": sel["status"],
            "selection_decision_sha256": sha_file(
                ROOT / "runs/longitudinal-pilot-v2/llm_dev/selection_decision.json"
            ),
            "dev_plan_sha256": json.loads(
                (ROOT / "runs/longitudinal-pilot-v2/llm_dev/plan.json").read_text("utf-8")
            )["plan_sha256"],
            "config_file": "configs/longitudinal/lp2_llm_config.json",
            "config_file_sha256": sha_file(LLM_CONFIG),
            "config_fingerprint": llm_cfg.fingerprint(),
            "config_document": llm_cfg.document(),
            "engine_model_key": "QWEN (LLM slot; model deepseek/deepseek-v4.1-flash-1017)",
            "score_semantics": "PROBABILITY",
        },
        "historical_serialization": "lp-history-calendar-v2 (contracts.serialize_history_calendar_v2)",
        "historical_ablation": {
            "calendar_windows_days": [5, 10, 20],
            "control": "complete admissible history = main full-history replay at the same anchor",
            "anchor_lessons": [25, 30, 35, 40, 45, 50],
            "window_semantics": (
                "history_windows.calendar_window: N days at elapsed day D keeps events of days "
                "D-N..D-1; the current lesson is never included"
            ),
            "lesson_windows_support": "last 5/10/20 lessons implemented for L6 (not executed)",
            "same_targets": "anchor lesson outcomes, identical across windows",
        },
        "lp2": {
            "run_dir": LP2_RUN,
            "trajectories": list(TRAJECTORIES),
            "competitors": ["P", "JEV", "QWEN"],
            "lessons_per_trajectory": 50,
            "subjects_per_lesson": 4,
            "exercises_per_subject": 2,
            "expected_counts": {
                "lessons": 100,
                "max_evaluable_outcomes": 800,
                "full_history_model_day_predictions": 300,
                "ablation_predictions": 2 * 6 * 3 * 3,
            },
            "common_args": common_args(LP2_RUN, None, None),
        },
        "smoke": {"run_dir": SMOKE_RUN, "trajectories": list(SMOKE_TRAJECTORIES), "lessons": 3},
        "metrics": {
            "primary": (
                "tie-aware pairwise subject-day concordance from raw scores / emitted ranks: "
                "observed-rate ties excluded, predicted ties 0.5, no ID tie-breaking"
            ),
            "secondary": [
                "within-day AUC (exercise pairs from the same trajectory-day)",
                "Kendall tau-b and Spearman rho per day (>= 3 observed subjects, non-constant)",
                "expected Precision@2 / Recall@2 over the observed subjects (fractional ties)",
                "log loss (clip 1e-6, raw kept), Brier, calibration (10 bins), ECE, mean p, prevalence",
            ],
            "probabilistic_scope": "P, LLM (probability variant), B1-B3; Jev ordinal: N/A",
            "aggregation": "individual trajectory; macro by profile (equal profile weight); micro pooled sums",
            "statistics": "descriptive only (one trajectory per profile; no significance claims)",
        },
        "baselines": {
            "B0_null": {"formula": "equal scores", "expected_concordance": 0.5},
            "B1_prevalence": {"formula": "(E+1)/(N+2) over the target-only assessable prefix"},
            "B2_frequency": {
                "formula": "(e_s + k*B1)/(n_s + k), cold start = B1",
                "strength": 5.0,
            },
            "B3_alpha": {
                "formula": "(e_s + m*prior)/(n_s + m), P's alpha definition",
                "m": 10.0,
                "prior": 110244 / 1291189,
            },
            "E_star_only": "not evaluated (optional diagnostic)",
            "prequential": "computed from the same prefix (or window) the models receive",
        },
        "failure_policies": {
            "simulator": "max 3 attempts per lesson (schema/transport only); otherwise stop the trajectory and report",
            "models": "adapter retry policy; failed model-days remain missing (coverage), never imputed",
            "budget": "ledger refusal stops paid calls; report incomplete scope",
            "material_failure": "preserve evidence, record, stop invalid part, continue valid work, require new freeze version",
        },
        "cost_assumptions": {
            "P": {
                "measured": "per-call CPU and wall time from the P adapter in a P-only process",
                "pricing_source": "AWS EC2 c7i.large on-demand us-east-1, USD 0.08925/h for 2 vCPU (instances.vantage.sh, assumption, not re-verified)",
                "usd_per_cpu_second": 0.08925 / 2 / 3600,
                "status": "ESTIMATE (measured resources reported separately)",
            },
            "LLM": {
                "endpoint_prices_usd_per_mtok": [
                    llm_cfg.endpoint_price_prompt_usd_per_mtok,
                    llm_cfg.endpoint_price_completion_usd_per_mtok,
                ],
                "observed": "OpenRouter usage.cost when reported",
            },
            "JEV": {"price_nano_usd_per_input_token": jev_cfg.price_nano_usd_per_input_token},
            "SIMULATOR": "Claude Code subscription subagents: API charge and tokens UNKNOWN (null)",
        },
        "budget": {
            "authorization_ref": budget["authorization_ref"],
            "global_cap_usd": budget["global_cap_usd"],
            "caps_usd": budget["caps_usd"],
            "ledger_path": f"{LEDGER_DIR}/budget-v2.sqlite3",
            "estimates_usd": {
                "development_experiment_observed": sel["ledger_committed_usd_after_dev"],
                "simulator": "0 API (subscription)",
                "lp2_llm_full_history": "~100 calls x ~0.0005 = ~0.05",
                "lp2_jev_full_history": "~100 calls (see smoke cost per call)",
                "ablation": "36 calls per external model",
                "retry_reserve": "worst-case reservation per attempt in the ledger",
                "proposed_maximum": budget["global_cap_usd"],
            },
            "data_processing": (
                "Researcher declared data retention disabled at all providers; requests use "
                "OpenRouter data_collection=deny and ZDR routing (not independently verified)."
            ),
        },
        "software": {
            "python": sys.version,
            "platform": platform.platform(),
            "uv_lock_sha256": sha_file(ROOT / "uv.lock") if (ROOT / "uv.lock").exists() else None,
        },
        "smoke_report": smoke,
        "qa_report": qa,
        "decision_times": {
            "lp_r3_dev_plan_frozen": json.loads(
                (ROOT / "runs/longitudinal-pilot-v2/llm_dev/plan.json").read_text("utf-8")
            )["frozen_at"],
            "llm_selection": sel["decided_at"],
            "freeze_created": now(),
        },
        "labels": "All decisions above precede LP2 execution; none is derived from LP2 data.",
    }
    doc["freeze_fingerprint"] = fingerprint({k: v for k, v in doc.items() if k != "created_at"})
    return doc


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("mode", choices=("candidate", "final"))
    ap.add_argument("--smoke-report", type=Path)
    ap.add_argument("--qa-report", type=Path)
    args = ap.parse_args()
    if args.mode == "candidate":
        doc = build("CANDIDATE", None, None)
        target = CANDIDATE
    else:
        if FINAL.exists():
            raise SystemExit("final freeze already exists; create a new version instead")
        if not args.smoke_report or not args.qa_report:
            raise SystemExit("final freeze requires --smoke-report and --qa-report")
        smoke = {
            "path": str(args.smoke_report),
            "sha256": sha_file(args.smoke_report),
            "summary": json.loads(args.smoke_report.read_text("utf-8")).get("summary"),
        }
        qa = {
            "path": str(args.qa_report),
            "sha256": sha_file(args.qa_report),
            "summary": json.loads(args.qa_report.read_text("utf-8")).get("summary"),
        }
        doc = build("FROZEN", smoke, qa)
        target = FINAL
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes((json.dumps(doc, indent=1, sort_keys=True) + "\n").encode("utf-8"))
    print(
        json.dumps(
            {"path": str(target), "sha256": sha_file(target), "fp": doc["freeze_fingerprint"]}
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
