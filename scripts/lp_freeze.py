"""L3 experimental freeze of the longitudinal two-profile pilot.

Writes ``runs/longitudinal-pilot-v1/manifests/freeze_v1.json`` (restricted run dir) and a
tracked copy ``data/manifests/lp1_freeze_v1.json``. Refuses to overwrite an existing freeze
with different content (``--force`` is deliberately not offered).
"""

from __future__ import annotations

import hashlib
import json
import platform
import subprocess
import sys
from pathlib import Path
from typing import Any

from buildarticle.longitudinal import contracts
from buildarticle.longitudinal.adapters.jev_adapter import QUESTION_VERSION, JevConfig
from buildarticle.longitudinal.adapters.p_adapter import PAdapter
from buildarticle.longitudinal.adapters.qwen_adapter import PROMPT_VERSION, QwenInferenceConfig
from buildarticle.longitudinal.correction import AcceptedAnswerCorrector
from buildarticle.longitudinal.evaluation import frozen_rules
from buildarticle.longitudinal.simulator.profiles import load_profiles
from buildarticle.longitudinal.simulator.prompt import PROMPT_VERSION as SIM_PROMPT_VERSION
from buildarticle.longitudinal.simulator.prompt import prompt_sha256

REPO = Path(__file__).resolve().parents[1]
RUN = REPO / "runs" / "longitudinal-pilot-v1"
OUT = RUN / "manifests" / "freeze_v1.json"
TRACKED = REPO / "data" / "manifests" / "lp1_freeze_v1.json"


def sha_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def git(*args: str) -> str:
    return subprocess.run(["git", *args], cwd=REPO, capture_output=True, text=True).stdout.strip()


def load(path: Path) -> Any:
    return json.loads(path.read_text("utf-8-sig"))


ACCEPTANCE = {
    "C1_integrity": (
        "0 future-access violations; identical snapshot_id across the 3 predictors for 100% of "
        "trajectory-days; exactly 1 history update per lesson"
    ),
    "C2_completeness": "50/50 days per trajectory; >= 95% of exercises assessable (y != None)",
    "C3_prediction_coverage": (
        ">= 95% of model-days with status OK per model; every failure classified"
    ),
    "C4_simulator": (
        "schema-valid responses within <= 2 attempts in >= 98% of lessons; error prevalence of "
        "each profile in [5%, 60%]; pre-declared A-vs-D pattern: error rate after gaps >= 4 days "
        "higher in D than in A"
    ),
    "C5_costs": "caps respected; every external call has a usage record",
    "C6_reproducibility": (
        "independent recomputation of the reported metrics from artifacts within 1e-9"
    ),
    "verdict_rule": (
        "GO if C1-C6 hold and the independent review has no open CRITICAL/HIGH finding; "
        "REVISE if correctable failures exist; BLOCKED if execution is impossible"
    ),
}


def main() -> int:
    profiles_path = REPO / "configs" / "longitudinal" / "profiles_v1.json"
    profiles = load_profiles(profiles_path)
    sampling_path = REPO / "configs" / "longitudinal" / "sampling_v1.json"
    budget_path = REPO / "configs" / "longitudinal" / "budget_pilot_v1.json"
    schedule_fp = load(RUN / "schedule" / "schedule_v1.fingerprint.json")
    bank_fp = load(RUN / "bank" / "bank_fingerprint.json")
    p_verify = load(RUN / "p" / "verification.json")
    budget = load(budget_path)
    qwen = QwenInferenceConfig()
    jev = JevConfig()
    manifest: dict[str, Any] = {
        "freeze": "lp1-freeze-v1",
        "status": "FROZEN_BEFORE_L4",
        "protocol": "Longitudinal Model Comparison - Controlled Two-Profile Pilot (Notion)",
        "contracts": contracts.CONTRACT_VERSION,
        "git_commit": git("rev-parse", "HEAD"),
        "git_dirty_tracked_files": git("status", "--porcelain", "--untracked-files=no"),
        "researcher_decisions": {
            "date": "2026-11-30",
            "authorization_ref": budget["authorization_ref"],
            "external_processing": "AUTHORIZED: Haiku simulator, Jev, Qwen (caps below)",
            "simulator_steering": "DESCRIPTOR",
            "defaults": "ALL APPROVED (docs/longitudinal/l0_preflight_and_decision_record_ptbr.md)",
            "contractual_state": [
                "RESEARCHER_AUTHORIZED",
                "CONTRACTUAL_INTERPRETATION_UNCONFIRMED",
            ],
        },
        "design": {
            "profiles": ["A", "D"],
            "trajectories": ["lp1-A-r1", "lp1-D-r1"],
            "replicas_per_profile": 1,
            "n_days": contracts.N_DAYS,
            "lessons_per_day": 1,
            "subjects_per_lesson": 4,
            "exercises_per_subject": 2,
            "exercises_per_lesson": 8,
            "paired_schedule": True,
            "onboarding": "NONE (empty identical history on day 1)",
            "execution": "DECOUPLED: generate + seal each trajectory, then prequential replay",
            "prediction_target": (
                "error (y=1) on an eligible exercise targeting subject s in the next lesson, "
                "predicted before the lesson; both exercises of s share the prediction"
            ),
            "competitors": ["P", "JEV", "QWEN"],
            "no_q_no_ensembles_no_adaptive_selection": True,
        },
        "seeds": {"schedule_seed": 20261130, "simulator_seed": 20261130},
        "staple": {
            "bank_fingerprint": bank_fp,
            "inventory_sha256": sha_file(RUN / "bank" / "inventory.json"),
            "eligible_subjects": 21,
        },
        "sampling": {
            "config_sha256": sha_file(sampling_path),
            "config": load(sampling_path),
            "schedule_fingerprint": schedule_fp,
            "schedule_sha256": sha_file(RUN / "schedule" / "schedule_v1.json"),
        },
        "simulator": {
            "model": "claude-haiku-5-5 via Claude Code subagent lp-student-simulator",
            "agent_definition_sha256": sha_file(REPO / ".claude/agents/lp-student-simulator.md"),
            "profiles_sha256": sha_file(profiles_path),
            "profiles_fingerprint": profiles.fingerprint,
            "steering_mode": profiles.shared.steering_mode,
            "prompt_version": SIM_PROMPT_VERSION,
            "prompt_sha256": prompt_sha256(profiles.shared.steering_mode),
            "prompt_doc_sha256": sha_file(REPO / "configs/longitudinal/simulator_prompt_v1.md"),
            "correction_version": AcceptedAnswerCorrector().version,
            "max_attempts_per_lesson": 2,
            "durations": "SIMULATED (code-sampled)",
        },
        "history": {
            "serialization": contracts.HISTORY_SERIALIZATION_VERSION_V2,
            "public_tags": "eligible subjects only",
            "student_label": "opaque alias",
            "context_policy": "complete history, never truncated; overflow => CONTEXT_EXCEEDED",
        },
        "models": {
            "P": {
                "model_sha256": sha_file(REPO / "runs" / "p-m2m3-final-v1" / "model.json"),
                "manifest_sha256": sha_file(
                    REPO / "runs" / "p-m2m3-final-v1" / "model_manifest.json"
                ),
                "verification_phases": sorted(p_verify.get("phases", {})),
                "verification_sha256": sha_file(RUN / "p" / "verification.json"),
                "adapter_config_fingerprint": PAdapter(measure_memory=False).config_fingerprint(),
                "mode": "FULL frozen, m=10 h=1 C=0.1, X=[alpha,e_star,v,t]",
            },
            "JEV": {
                "request_model": jev.request_model,
                "primitive": "Noul, 1 question per subject, single request per day",
                "score_semantics": jev.score_semantics,
                "question_version": QUESTION_VERSION,
                "max_retries": jev.max_retries,
                "config_fingerprint": jev.fingerprint(),
            },
            "QWEN": {
                "model_id": qwen.model_id,
                "model_version": qwen.model_version,
                "prompt_version": PROMPT_VERSION,
                "reasoning_effort": qwen.reasoning_effort,
                "max_tokens": qwen.max_tokens,
                "context_budget_tokens": qwen.context_budget_tokens,
                "config_fingerprint": qwen.fingerprint(),
            },
        },
        "evaluation": {"rules": frozen_rules()},
        "failure_handling": (
            "explicit statuses, never silent; replay retries only by explicit --retry-failed "
            "(FAILED/INVALID_OUTPUT), all attempts kept"
        ),
        "budget": {"file_sha256": sha_file(budget_path), "caps": budget},
        "cost_assumptions": (
            "Jev cost estimated from reported input tokens x USD 42e-9; Qwen cost observed "
            "(OpenRouter usage.cost); Haiku USD 0 API (subscription, not zero economic cost); "
            "P equivalent infrastructure cost from measured CPU time x documented assumption"
        ),
        "acceptance_criteria": ACCEPTANCE,
        "software": {
            "python": sys.version,
            "platform": platform.platform(),
            "uv_lock_sha256": sha_file(REPO / "uv.lock"),
        },
    }
    manifest["fingerprint"] = contracts.fingerprint(
        {k: v for k, v in manifest.items() if k not in ("software", "git_dirty_tracked_files")}
    )
    text = json.dumps(manifest, indent=2, sort_keys=True, ensure_ascii=False) + "\n"
    for target in (OUT, TRACKED):
        if target.exists() and target.read_text("utf-8") != text:
            raise SystemExit(f"{target} exists with different content; freezes are immutable")
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8", newline="\n")
    print(manifest["fingerprint"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
