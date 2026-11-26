"""Record the researcher's Gate A decision and derive the V3 EXECUTION-CONDITIONS protocol.

The scientific methodology of V2 (fingerprint 2a86f9d1...) was approved by the researcher on
2026-11-26. The same decision rejected the US$50 API budget and asked for the existing Claude
subscription instead of paid API inference. Changing the execution channel is a material
change of execution conditions, so it gets a new fingerprint (V3). Methodology is copied from V2
unchanged; only channels, monetary caps, provider evidence, the contractual record and the
experimental/training separation change. V1 and V2 files are left untouched.

Fingerprint: SHA-256 of the canonical JSON of ``protocol`` (sorted keys, compact separators,
UTF-8), as in V1/V2.
"""

from __future__ import annotations

import copy
import hashlib
import json
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
V2 = ROOT / "data/manifests/c064_g6_phase2_protocol_proposed_v2.json"
OUT = ROOT / "data/manifests/c064_g6_phase2_protocol_v3_execution.json"
V2_FINGERPRINT = "2a86f9d1e4530319da6e7dce6bf46919c414dc585c42d298c323791301a77982"
DECIDED = "2026-11-26"


def canonical_fp(obj: Any) -> str:
    text = json.dumps(obj, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def main() -> None:
    v2 = json.loads(V2.read_text(encoding="utf-8"))
    if v2["fingerprint"] != V2_FINGERPRINT or canonical_fp(v2["protocol"]) != V2_FINGERPRINT:
        raise SystemExit("v2 protocol changed: refusing to derive v3")
    p: dict[str, Any] = copy.deepcopy(v2["protocol"])

    p["protocol_id"] = "g6.3-pilot-protocol-v3-execution"
    p["status"] = (
        "METHODOLOGY_APPROVED_AS_V2; EXECUTION_CONDITIONS_V3 per researcher decision "
        f"{DECIDED}; Jev arm HALTED_PRECONDITION; adjudication waits for both arms"
    )
    p["supersedes"] = {
        "protocol_id": "g6.3-pilot-protocol-v2",
        "fingerprint": V2_FINGERPRINT,
        "file": "data/manifests/c064_g6_phase2_protocol_proposed_v2.json (kept unchanged)",
        "methodology_unchanged": [
            "baseline", "populations", "sampling (seed, split, allocation, sizes, directed, "
            "40 repeats)", "contracts", "quality_criteria_preregistered",
            "development_audit_rule", "request_accounting (counts)",
            "independent_review procedure, effort rules, segments, quota rule, reduction order, "
            "checkpointing", "assessability_supervision_policy", "S0 hypothesis",
        ],
        "execution_conditions_changed": [
            "classifiers.haiku channel H-API -> H-SUB (native Agent tool on the researcher's "
            "own subscription)",
            "independent_review route -> PLAN on the researcher's own subscription; API route "
            "disabled",
            "budget_and_halts: monetary authorization US$0 for Anthropic; Jev credits require "
            "explicit approval",
            "provider_conditions: account evidence observed on 2026-11-26",
            "contractual_assessment: researcher counterarguments and remaining uncertainty",
            "experimental_output_separation (new)",
        ],
    }
    p["researcher_decision"] = {
        "date": DECIDED,
        "approved": "methodological and technical components of protocol V2 "
        f"({V2_FINGERPRINT})",
        "not_approved": "US$50 API budget; no automatic switch to paid API inference",
        "scope": "non-commercial academic research; no commercial deployment",
        "authorized": "G6.3-G6.5 through providers and channels whose processing conditions are "
        "established; G6.6 NOT authorized; no git push",
    }

    haiku = p["classifiers"]["haiku"]
    haiku["channel_options"] = {
        "H-SUB": "USED: native Claude Code Agent tool (subagent_type general-purpose, "
        "model=haiku, effort=medium) inside the researcher-directed session of the unmodified "
        "Claude Code binary, signed in through Anthropic's own flow with the researcher's own "
        "subscription; one pattern per subagent (independent context per inference and per "
        "repeat); identity = requested alias + model id recorded in the harness transcript; "
        "billing subscription (US$0 recorded), harness-reported tokens recorded",
        "H-API": "NOT USED: paid API inference not authorized",
    }
    haiku["inference_configuration"] = (
        "Agent tool effort=medium; sampling parameters are those of the Claude Code harness "
        "(not controllable); the worker reads one task file and writes one JSON reply; any "
        "contract violation is an invalid output (one retry, then quarantine)"
    )
    haiku["channel_difference_from_v2"] = (
        "the classifier is 'Haiku via Claude Code subagent', not a bare API call: harness system "
        "context and sampling are uncontrolled and identical across patterns; documented as a "
        "limitation of identity verification and reproducibility"
    )

    jev = p["classifiers"]["jev"]
    jev["precondition_check_2026_11_26"] = {
        "evidence": "GET /v1/models with the project's TypeSafe key returned HTTP 200 listing "
        "only jev-latest (release 2026-10-22) and jev-preview (2026-10-14); jev-1.14.0 is not "
        "listed",
        "preregistered_rule": "halt if GET /v1/models for the account does not list jev-1.14.0",
        "status": "HALTED_PRECONDITION: Jev arm not executed",
        "resolution_options": [
            "TypeSafe confirms that model 'jev-1.14.0' is addressable explicitly by this account "
            "(then one approved request must echo jev-1.14.0 before the arm proceeds)",
            "researcher approves a protocol amendment pinning by alias with response-echo check "
            "(material change: new fingerprint and explicit approval)",
        ],
    }

    review = p["independent_review"]
    review["routes"] = {
        "PLAN": "USED when both classifier arms exist: native Agent tool, model=opus, effort "
        "low (medium only on preregistered escalation), on the researcher's own subscription; "
        "identity = alias + transcript-recorded model id; consumes subscription quota; harness "
        "overhead measured in S-CAL",
        "API": "DISABLED: paid API inference not authorized; never a fallback",
    }
    review["quota_observability"] = (
        "per-request tokens and model id are read from the harness transcripts; the weekly "
        "allowance percentage is visible only in the researcher's /usage screen, so the 25% "
        "reserve check needs the researcher's reading before and after S-CAL"
    )

    budget = p["budget_and_halts"]
    budget["authorized_caps_usd"] = {
        "anthropic_api": 0.0,
        "haiku_subscription": 0.0,
        "opus_subscription": 0.0,
        "jev_typesafe_credits": "0 until the researcher explicitly approves use of TypeSafe "
        "credits (V2 projection: expected US$0.11, worst US$0.40)",
    }
    budget["proposed_caps_usd_v2_not_approved"] = budget.pop("proposed_caps_usd")
    budget["halts"] = [*budget["halts"],
                       "HTTP 429 / 5-hour or weekly subscription limit: stop dispatch, keep "
                       "in-flight units, resume after reset; never switch channel or account"]

    conditions = p["provider_conditions"]
    conditions["account_evidence_observed_2026_11_26"] = {
        "anthropic_plan": "local Claude Code credentials: subscriptionType=pro, "
        "subscriptionTypeSource=sign_in (OAuth through Anthropic's flow); no API key in the "
        "environment",
        "anthropic_host": "Claude Code harness hosted by T3 Code through the Agent SDK "
        "(CLAUDE_CODE_ENTRYPOINT=t3-code); credentials held by Claude Code itself",
        "anthropic_data_option": "researcher confirmation recorded in C0.6.4 Scale: provider "
        "data option OFF, 30-day retention accepted (not re-verified today)",
        "typesafe_models": "GET /v1/models: jev-latest, jev-preview only",
        "typesafe_dashboard_settings": "NOT VERIFIABLE BY API (OpenAPI exposes only "
        "GET /v1/models and POST /v1/systemone): ZDR, query sharing, auto-recharge, balance",
    }
    conditions["status"] = (
        "Anthropic subscription channel ESTABLISHED for the researcher's own use of Claude Code "
        "(see contractual_assessment.BLK-3); TypeSafe account conditions NOT VERIFIED"
    )

    contract = p["contractual_assessment"]
    contract["researcher_counterarguments"] = [
        "data are independently licensed (SLAM, STAPLE), not provider data; classifiers "
        "annotate existing records and generate no synthetic student data",
        "operations are linguistic classification, subject identification, error attribution, "
        "assessability and statistical reconciliation with explicit provenance",
        "downstream models (logistic regression, Transformer) predict student performance; "
        "they do not reproduce provider responses, imitate their classification capability, "
        "distil them, generate open-ended language or compete with the providers",
        "the TypeSafe MCA imitation/distillation restriction does not clearly describe the "
        "downstream educational prediction task; a categorical prohibition reading of BLK-1 is "
        "excessively conservative",
    ]
    contract["resolution_2026_11_26"] = {
        "BLK-1": "INTERPRETIVE_UNCERTAINTY (not a demonstrated prohibition, not an "
        "authorization): G6 Phase II is experimental annotation and does not train any "
        "downstream model; Jev stays a candidate classifier; Jev outputs remain experimental "
        "artifacts and are not promoted to training data while the question is open; if a "
        "restriction is confirmed, Jev stays an experimental comparator",
        "BLK-2": "OPEN: dashboard settings must be checked by the researcher; jev-1.14.0 "
        "not listed (preregistered halt)",
        "BLK-3": "RESOLVED for this workload: the code.claude.com legal page states that the "
        "restrictions on OAuth use do not prevent 'an end user from signing in to the "
        "unmodified Claude Code binary with their own Claude subscription, including where a "
        "platform hosts Claude Code'; demonstrated restrictions honoured: no token extraction, "
        "no scripted calls outside Claude Code, no routing for third parties, quotas respected; "
        "remaining uncertainty: whether a bounded research batch counts as the 'ordinary, "
        "individual usage' that plan limits assume (handled by stopping at limits, never "
        "circumventing)",
        "BLK-4": "Opus 5.5 approved as candidate adjudicator through the PLAN route",
        "BLK-5": "RESOLVED: non-commercial academic research; CC BY-NC attribution kept",
    }
    p["experimental_output_separation"] = {
        "rule": "every G6.3-G6.5 classifier/adjudicator output is an EXPERIMENTAL artifact with "
        "provenance (provider, channel, model id, protocol fingerprint, attempt id); none is "
        "promoted to the definitive training dataset by this phase",
        "promotion": "requires a separate researcher decision that also settles the "
        "downstream-use conditions of the selected provider (and of previous milestones' "
        "annotations, which keep their own provenance)",
        "soft_labels": "never promoted to confirmed outcomes",
    }

    out = {"fingerprint": canonical_fp(p), "protocol": p}
    OUT.write_text(json.dumps(out, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(out["fingerprint"])


if __name__ == "__main__":
    main()
