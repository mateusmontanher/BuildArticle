"""Assemble the PROPOSED G6.3 pilot protocol v2 (Gate A final revision) and its fingerprint.

Reads the v1 proposal (data/manifests/c064_g6_phase2_protocol_proposed.json, left untouched
as a historical artefact), applies the bounded Gate A revisions (provider configuration,
contractual blockers, exact request accounting, quota-aware adjudication, abstention policy,
caps) and writes data/manifests/c064_g6_phase2_protocol_proposed_v2.json plus the accounting
report data/reports/c064_g6_phase2_request_accounting_v2.json.

Fingerprint: SHA-256 of the canonical JSON of the ``protocol`` object (sorted keys, compact
separators, UTF-8), as in v1. Nothing is sent, frozen or executed.
"""

from __future__ import annotations

import copy
import hashlib
import json
from pathlib import Path
from typing import Any

from buildarticle.data.c064.g6 import adjudication as adj

ROOT = Path(__file__).resolve().parents[1]
V1 = ROOT / "data/manifests/c064_g6_phase2_protocol_proposed.json"
OUT = ROOT / "data/manifests/c064_g6_phase2_protocol_proposed_v2.json"
ACCOUNTING = ROOT / "data/reports/c064_g6_phase2_request_accounting_v2.json"
V1_FINGERPRINT = "a8b12778b782d3ed84494cc778e73e6a82554e7994f2391f71f36a975ee9b113"
CHECKED = "2026-11-26"


def canonical_fp(obj: Any) -> str:
    text = json.dumps(obj, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def main() -> None:
    v1 = json.loads(V1.read_text(encoding="utf-8"))
    if v1["fingerprint"] != V1_FINGERPRINT or canonical_fp(v1["protocol"]) != V1_FINGERPRINT:
        raise SystemExit("v1 protocol changed: refusing to derive v2")
    p: dict[str, Any] = copy.deepcopy(v1["protocol"])
    classifier_acc = adj.classifier_accounting()
    adjudication_acc = adj.adjudication_accounting()

    p["protocol_id"] = "g6.3-pilot-protocol-v2"
    p["status"] = "PROPOSED_AWAITING_GATE_A"
    p["supersedes"] = {
        "protocol_id": "g6.3-pilot-protocol-v1",
        "fingerprint": V1_FINGERPRINT,
        "file": "data/manifests/c064_g6_phase2_protocol_proposed.json (kept unchanged)",
        "unchanged": [
            "baseline", "populations", "sampling (seed, split, allocation, sizes, directed, "
            "repeats)", "contracts (schemas, payload minimization, taxonomy)",
            "quality_criteria_preregistered", "development_audit_rule",
            "S0 reconciliation hypothesis g6-s0-reconciliation-v1-PROPOSED",
        ],
        "changed": [
            "classifiers.haiku: API channel only; explicit effort", "classifiers.jev: pin and "
            "endpoint", "provider_conditions (new)", "contractual_assessment (new)",
            "request_accounting (new)", "independent_review -> quota-aware adjudication v2",
            "assessability_supervision_policy (new)", "budget_and_halts",
        ],
    }

    haiku = p["classifiers"]["haiku"]
    haiku["channel_options"] = {
        "H-API": "Anthropic Messages API, model claude-haiku-5-5, identity from response.model; "
        "ONLY channel (requires an eligible, authorized API account under Commercial Terms)",
        "H-SUB": "NOT USED: consumer subscriptions are never used for automated inference",
    }
    haiku["inference_configuration"] = (
        "output_config.effort medium (explicit; equals the documented default); adaptive "
        "thinking; no temperature/top_p; max_tokens 8192; one JSON object; no server-side "
        "fallbacks (a fallback would change model identity)"
    )
    jev = p["classifiers"]["jev"]
    jev["model"] = (
        "jev-1.14.0 pinned (docs.typesafe.ai/models lists it as Current; jev-latest and "
        "jev-preview are aliases of it and are never used); halt if GET /v1/models for the "
        "account does not list jev-1.14.0 or if a response echoes another model"
    )
    jev["endpoint"] = "POST https://api.typesafe.ai/v1/systemone (models: GET /v1/models)"

    p["provider_conditions"] = {
        "checked_on": CHECKED,
        "public_sources_verified": {
            "typesafe_endpoint": "api.typesafe.ai/openapi.json: POST /v1/systemone, GET /v1/models",
            "jev_1_14_0": "docs.typesafe.ai/models: Current, US$42 per billion input tokens, "
            "output free; deprecation notice promised 30 days for 1.14.0 (blog)",
            "typesafe_zdr_public_statement": "help.typesafe.ai/articles/5974925716 (updated "
            "about 2026-11-03): 'turn on zero data retention ... free for every organization'; "
            "docs.typesafe.ai/models refers ZDR details 'for enterprise customers' to the "
            "Legal page: wording inconsistent; MCA does not mention ZDR",
            "typesafe_auto_recharge": "MCA 8.2(a): automatic Purchased Credit refills are opt-in",
            "typesafe_query_sharing": "opt-in program (blog jev-1-14); not in the MCA",
            "anthropic_api_terms": "Commercial Terms (eff. 2025-06-17) govern API keys; "
            "Anthropic may not train on Customer Content",
            "claude_plans": "code.claude.com legal-and-compliance: Free/Pro/Max/Ultra under "
            "Consumer Terms, Team/Enterprise under Commercial Terms; plan limits 'assume "
            "ordinary, individual usage of Claude Code and the Agent SDK'",
        },
        "account_evidence_required_not_verified": [
            "TypeSafe: ZDR active for the actual organization",
            "TypeSafe: voluntary query sharing disabled",
            "TypeSafe: automatic recharge disabled; prepaid balance and spend limit",
            "TypeSafe: GET /v1/models for the account lists jev-1.14.0",
            "Anthropic: API organization eligible (Console account under Commercial Terms), "
            "key scoped to this project, monthly spend limit set at or below the cap",
            "Anthropic: Claude plan type (consumer vs Team/Enterprise) if the plan route is "
            "proposed for adjudication",
        ],
        "status": "NOT_VERIFIED_FOR_ACCOUNT: no account setting is claimed as verified",
    }

    p["contractual_assessment"] = {
        "nature": "reading of public terms, not legal advice",
        "anthropic_commercial_terms_D4": "prohibits accessing the Services to build a "
        "competing product or service, including to train competing AI models; Customer owns "
        "Outputs (B). Using Haiku/Opus outputs as weak-supervision labels for a non-competing "
        "educational prediction model is not prohibited on the text. Status: COMPATIBLE_ON_TEXT, "
        "researcher confirms the non-competing purpose",
        "anthropic_consumer_terms_3": "item 7 bars automated or scripted access except via an "
        "API key or explicit permission; item 2 bars using the Services to develop competing "
        "products 'including to develop or train any AI or ML algorithms or models'. Status: "
        "consumer plans BLOCKED for classification and for adjudication",
        "typesafe_mca_2_3_b": "bars using the Services or any Output to perform model "
        "distillation, to train a model to imitate the output of the Services, or to develop a "
        "similar or competing product. A downstream model trained on Jev attribution labels "
        "may be read as 'trained to imitate the output'. Status: BLOCKER_UNRESOLVED until "
        "TypeSafe confirms in writing, or Jev outputs are restricted to evaluation only",
        "typesafe_mca_other": "2.3(j) usage limits; 2.3(m) no use violating third-party rights; "
        "4.1 TypeSafe may derive Telemetry from Customer Data in perpetuity; 4.2 Output "
        "assigned to Customer; MCA appears to govern self-serve checkout Orders",
        "slam_licence": "Harvard Dataverse doi:10.7910/DVN/8SWHNO v4 (released 2019-02-13), "
        "re-verified 2026-11-26: CC BY-NC 4.0; attribution Settles, Brust, Gustafson, "
        "Hagiwara, Madnani (2018), indicate changes; noncommercial research purpose to be "
        "confirmed by the researcher; CC BY-NC does not address third-party processing: "
        "processing by a provider for the licensee's noncommercial purpose is not prohibited on "
        "the text, provider retention/telemetry is a residual risk (ZDR mitigates)",
        "blockers": [
            "BLK-1 TypeSafe MCA 2.3(b) vs weak-supervision use of Jev outputs",
            "BLK-2 TypeSafe account evidence (ZDR, query sharing off, auto-recharge off)",
            "BLK-3 Anthropic API account eligibility and spend limit evidence",
            "BLK-4 adjudication route: Claude plan route needs a Team/Enterprise plan and "
            "confirmation that batch adjudication through Claude Code subagents is ordinary "
            "permitted use; otherwise only the API route (explicit paid authorization) remains",
            "BLK-5 researcher confirmation of noncommercial research purpose (CC BY-NC)",
        ],
    }

    p["request_accounting"] = {
        "classifiers": classifier_acc,
        "adjudication": {k: adjudication_acc[k] for k in (
            "units", "observation_family", "total_units", "primary_requests",
            "request_types", "request_upper_bound")},
        "inclusion_probabilities": "classifier sample probabilities unchanged; repeats and "
        "escalations do not alter them; directed units have none; a reduced adjudication "
        "sample is a seeded phase-2 subsample with known n/N per (stratum x agreement) cell",
        "non_inference_calls": "GET /v1/models (account check, no cost) is not an inference",
    }

    p["independent_review"] = {
        "protocol": adj.ADJUDICATION_PROTOCOL_VERSION,
        "role": "Agent D: blinded AI adjudicator, NOT a third production classifier",
        "model": adj.ADJUDICATOR_MODEL,
        "routes": {
            "API": "Anthropic Messages API under Commercial Terms; identity from response.model; "
            "requires explicit researcher authorization of paid use (never an automatic fallback)",
            "PLAN": "Claude Code subagent (tool-less agent definition, model opus) under a "
            "Team/Enterprise plan only, if BLK-4 is resolved; identity is self-declared; "
            "consumes weekly quota; harness overhead per request measured in calibration",
        },
        "effort": {
            "default": "low",
            "medium": "only when stage 1 (blind to classifier outputs) sets escalate=true with "
            "a reason from " + ", ".join(adj.ESCALATION_REASONS) + "; the unit is re-run at "
            "medium from stage 1, the low record is kept, the medium result is final",
            "never": "high, xhigh, max",
            "escalation_cap": "15% of units; exceeding it halts and is reported (low effort "
            "insufficient -> protocol change)",
            "max_tokens": {"low": adj.MAX_TOKENS[adj.Effort.LOW],
                           "medium": adj.MAX_TOKENS[adj.Effort.MEDIUM]},
        },
        "procedure": "stage 1: payload only -> structured own judgement per candidate subject "
        "(assessability, supported state, positions) + escalate flag; stage 2 (same "
        "conversation): A/B outputs in seed-randomized order without provider names -> rating "
        "per subject decision: supported, unsupported attribution, unsupported correctness, "
        "missed supported attribution, incorrect cross-language projection, fabricated "
        "explanation, unrecognized ambiguity",
        "output": "JSON schema via structured outputs; enums only plus one note <= 200 chars; "
        "frozen cacheable instructions; no repeated evidence; no server-side fallbacks; a "
        "refusal is recorded and retried once on the same model",
        "segments": [
            "S-CAL: 20 development probability units (15 error + 5 correct, seeded) + 5 blind "
            "test-retest units; measures schema validity, escalation rate, test-retest "
            "agreement and observed usage per unit; results never enter audit estimates",
            "S-AUD-P: 240 audit probability units (design-based, semantic-only)",
            "S-S0: <= 40 S0-changed rows (statistical-assisted family, reported separately)",
            "S-AUD-D: <= 44 audit directed units (diagnostic, no inclusion probability)",
        ],
        "quota_rule": "before each segment: projected use (from S-CAL per-unit usage) must fit "
        "remaining allowance minus a reserve of 25% (band 20-30%, researcher confirms); "
        "otherwise stop and propose a reduction; never circumvent limits; resuming after a "
        "weekly reset needs researcher consent",
        "reduction_order": "1) directed to 2 per tag; 2) S0-changed to 20; 3) audit "
        "probability by the two-phase rule (disagreement cells first, agreement cells at a "
        "common rate, >= 2 per non-empty cell, floor "
        f"{adj.minimum_probability_units()} units)",
        "checkpointing": "idempotency key sha256(protocol fp | unit | stage | effort | attempt) "
        "in the restricted ledger; completed keys never resent; a unit with stage 1 done "
        "resumes at stage 2 with the stored stage-1 turn",
        "labels": "AI_ADJUDICATED; HUMAN_REVIEWED only where the researcher reviews; agreement "
        "with AI is never reported as accuracy",
        "observation_families": "semantic-only and statistical-assisted adjudications are "
        "stored, estimated and reported separately; soft labels are never promoted",
    }

    p["assessability_supervision_policy"] = {
        "policy": "ABSTAIN when a subject has no defensible corresponding English construction: "
        "exposure and source-only presence labels preserved, supervised outcome absent",
        "affected_preliminary_candidates": [
            "copula_selection", "gender_number_agreement", "formal_informal_address",
            "preposition_article_contraction",
        ],
        "visibility": "the four candidates stay listed, with counts, in every coverage and "
        "eligibility diagnostic",
        "unchanged": "frozen taxonomy v2.1, definitive training eligibility, source-only labels",
        "pilot_validation": "the adjudicator's stage-1 assessability judgement is compared with "
        "each abstention / NOT_PRESERVED decision; reported per subject with Wilson 95% CI; "
        "a decision is confirmed only with >= 10 adjudicated cases and agreement >= 0.90, "
        "otherwise it stays PROPOSED",
    }

    exp = adjudication_acc["expected"]
    worst = adjudication_acc["worst_case"]
    p["budget_and_halts"]["proposed_caps_usd"] = {
        "jev": 2.00,
        "haiku_api": 3.00,
        "adjudicator_opus_api_if_authorized": 45.00,
        "total_hard_ceiling": 50.00,
    }
    p["budget_and_halts"]["expenditure_projection_usd"] = {
        "jev": {"expected": 0.11, "worst": 0.40},
        "haiku_api": {"expected": 0.86, "worst": 2.39},
        "adjudicator_api_route": {"expected": exp["api_usd"], "worst_uncapped": worst["api_usd"]},
        "adjudicator_plan_route": "US$0 incremental; quota tokens expected "
        f"{exp['plan_route_tokens_incl_harness_overhead']:,}, worst "
        f"{worst['plan_route_tokens_incl_harness_overhead']:,} (assumed harness overhead)",
        "note": "worst_uncapped assumes every request hits max_tokens; the ledger reserves the "
        "worst case before each request, so spend can never exceed the caps",
    }
    p["budget_and_halts"]["cost_basis"] = (
        "measured payload sizes; adjudicator tokens ASSUMED_PRE_CALIBRATION (replaced by "
        "S-CAL measurements); prices: Jev US$42/B input, output free; claude-haiku-5-5 "
        "US$0.10/0.50 per MTok; claude-opus-5-5 US$4/20 per MTok (re-verify at approval)"
    )
    p["budget_and_halts"]["max_attempts_per_model"] = 475
    p["budget_and_halts"]["max_adjudication_requests"] = adjudication_acc["request_upper_bound"]
    p["budget_and_halts"]["halts"] = list(p["budget_and_halts"]["halts"]) + [
        "adjudicator escalation share > 15%",
        "adjudicator refusals > 5% of requests",
        "quota projection breaches the reserve",
        "TypeSafe account no longer lists jev-1.14.0 or deprecation notice received",
    ]

    fingerprint = canonical_fp(p)
    OUT.write_text(
        json.dumps({"fingerprint": fingerprint, "protocol": p}, indent=2, ensure_ascii=False)
        + "\n",
        encoding="utf-8",
    )
    ACCOUNTING.write_text(
        json.dumps({
            "schema": "c064-g6-phase2-request-accounting-v2",
            "protocol_fingerprint": fingerprint,
            "classifiers": classifier_acc,
            "adjudication": adjudication_acc,
            "minimum_probability_units": adj.minimum_probability_units(),
        }, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    print(fingerprint)


if __name__ == "__main__":
    main()
