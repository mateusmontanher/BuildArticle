"""Assemble the PROPOSED G6.3 pilot protocol (Gate A) and its fingerprint.

Writes data/manifests/c064_g6_phase2_protocol_proposed.json. The fingerprint is the SHA-256
of the canonical JSON of the ``protocol`` object (sorted keys, compact separators, UTF-8).
Nothing is frozen or executed: the researcher's Gate A approval must reference this exact
fingerprint; any change produces a new version and a new fingerprint.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

from buildarticle.data.c064.g5 import common as g5c
from buildarticle.data.c064.g6 import adapters, assessability, contract, reconciliation

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "data/manifests/c064_g6_phase2_protocol_proposed.json"


def load(rel: str) -> dict[str, Any]:
    data: dict[str, Any] = json.loads((ROOT / rel).read_text(encoding="utf-8"))
    return data


def main() -> None:
    design = load("data/reports/c064_g6_phase2_design_proposal.json")["design"]
    baseline = load("data/reports/c064_g6_phase2_baseline_integrity.json")
    correct = load("data/reports/c064_g6_phase2_correct_strata.json")
    protocol: dict[str, Any] = {
        "protocol_id": "g6.3-pilot-protocol-v1",
        "status": "PROPOSED_AWAITING_GATE_A",
        "baseline": {
            "phase1_commit": "e81026a",
            "baseline_integrity": f"{baseline['status']} {baseline['passed']}/{baseline['total']}",
            **baseline["full_fingerprints"],
        },
        "populations": {
            "error_patterns": {
                "fingerprint": "1842ab89522560b40700e41cc943f80a0d887ae5b320c1a7ca211a42c66f14b1",
                "patterns": 22079,
                "events": 134980,
                "probability_strata": 18,
                "directed_strata": 9,
            },
            "correct_patterns": {
                "fingerprint": correct["correct_population_fingerprint"],
                "patterns": 7434,
                "events": 387754,
                "probability_strata": sorted(correct["strata"]),
            },
        },
        "sampling": {
            "seed": "g6.3-pilot-seed-31ace6106f4f166bb5458b1698da9ab1",
            "seed_origin": "secrets.token_hex(16), generated 2026-11-26 before any inference",
            "split": "hash split by pattern fingerprint (pilot.sample), audit fraction 1/2, "
            "development and audit disjoint by construction",
            "allocation_rule": design["allocation_rule"],
            "probability_sizes": design["probability_sizes"],
            "small_stratum_rule": "requested n_h is capped at the stratum population present in "
            "the split (take-all); a stratum absent from a split contributes nothing and is "
            "reported; development takes 0 when audit already exhausts the stratum",
            "directed": {
                "audit_per_tag": 5,
                "development_per_tag": 3,
                "tags": "9 Phase I directed tags; post hoc diagnostic categories from review: "
                "cross_language_phenomenon, lexical_or_orthographic_ambiguity, "
                "insufficient_evidence",
                "inclusion_probability": None,
            },
            "overlap_diagnosis": "exact pattern overlap impossible across splits; overlap by "
            "canonical exercise / source prompt reported between development and audit",
            "repeat_inference": "20 error + 20 correct audit probability patterns, one repeat "
            "per model (repeat_index=1)",
            "human_review_subset": "60 audit probability patterns (40 error + 20 correct) if the "
            "researcher can review; otherwise evaluation labelled AI_ADJUDICATED_ONLY",
        },
        "classifiers": {
            "haiku": {
                "channel_options": {
                    "H-API": "Anthropic Messages API, model claude-haiku-5-5 (identity verifiable "
                    "from response.model), commercial terms; RECOMMENDED",
                    "H-SUB": "Claude Code Agent tool alias 'haiku' on the subscription; "
                    "BLOCKED until account type and automated-use terms are confirmed",
                },
                "prompt_version": adapters.HAIKU_PROMPT_VERSION,
                "inference_configuration": "default effort; no temperature/top_p (rejected by "
                "API); max_tokens 8192; one JSON object",
            },
            "jev": {
                "provider": "TypeSafe System One",
                "model": "PIN AT APPROVAL: jev-1.13.0 (production) or jev-1.14.0 (preview; "
                "historical project pin); never jev-latest",
                "prompt_version": adapters.JEV_PROMPT_VERSION,
                "ambiguity_floor": adapters.JEV_DEFAULT_AMBIGUITY_FLOOR,
                "positive_threshold": adapters.JEV_POSITIVE,
            },
            "matched_design": "both classifiers receive byte-identical payloads for the same "
            "patterns; Jev interface differences documented in "
            "docs/g6_phase2_classifier_io_spec.md",
            "retry_policy": "max 2 attempts per (pattern, model, repeat): 1 primary + 1 retry for "
            "invalid output or technical failure; then quarantine",
        },
        "contracts": {
            "input_schema": contract.INPUT_SCHEMA_VERSION,
            "output_schema": contract.OUTPUT_SCHEMA_VERSION,
            "attribution_protocol": contract.PROTOCOL_VERSION,
            "assessability_protocol": assessability.ASSESSABILITY_VERSION,
            "s0_reconciliation": reconciliation.RECONCILIATION_VERSION,
            "taxonomy": {"version": g5c.TAXONOMY_VERSION, "sha256_lf": g5c.TAXONOMY_SHA256},
            "payload_fields_allowed": sorted(contract.ALLOWED_PAYLOAD_KEYS),
            "payload_key_words_forbidden": sorted(contract.FORBIDDEN_KEY_WORDS),
            "excluded": [
                "student identifiers", "student history", "S0/S1 rankings", "timestamps/days",
                "session/client/country", "event frequency and pattern multiplicity",
                "future observations", "project validation/test data", "Population B",
            ],
        },
        "independent_review": {
            "role": "Agent D: blinded AI adjudicator, NOT a third production classifier",
            "model": "claude-opus-5-5 via API (requires approval of processing and cost); "
            "max_tokens 8192 per adjudication; at most 1 retry, counted against the cap",
            "procedure": "1) adjudicator sees only the payload and writes its own evidence "
            "judgement; 2) then sees the two candidate outputs as A/B in seed-randomized order "
            "without provider names and rates each subject decision: supported / unsupported "
            "attribution, unsupported correctness, missed evidence-supported attribution, "
            "incorrect cross-language projection, fabricated explanation, unrecognized ambiguity",
            "scope": "all audit probability patterns (240) + audit directed patterns (<=44) + "
            "targeted sample of S0-changed rows (<=40)",
            "labels": "AI_ADJUDICATED; HUMAN_REVIEWED only where the researcher reviews; "
            "agreement with AI is never reported as accuracy",
        },
        "quality_criteria_preregistered": {
            "structural": {
                "schema_valid_after_retry_min": 0.95,
                "invalid_subject_ids_accepted": 0,
                "technical_failure_rate_max": 0.05,
                "jev_downgrade_rate": "reported, no threshold",
            },
            "semantic_evidence_quality_audit_probability_sample": {
                "unsupported_error_attribution_rate_max": 0.10,
                "unsupported_correctness_rate_max": 0.10,
                "fabricated_explanation_in_accepted_outputs": 0,
                "incorrect_cross_language_projection_max": 0.05,
                "upper_95_bound_rule": "a classifier passes a rate criterion only if the "
                "design-based upper 95% bound is <= 2x the threshold",
            },
            "consistency": {"repeat_exact_set_agreement_min": 0.80,
                            "empty_set_rule": "both empty = agreement 1; jointly-empty share and "
                            "agreement excluding jointly-empty reported"},
            "assessability_rule_validation": "a subject's CORRECT_SUPPORTED_CANDIDATE rule is "
            "validated only with >= 10 adjudicated correct-event cases and adjudicated precision "
            ">= 0.90 (lower 95% Wilson bound >= 0.75); otherwise it stays semantic-only",
            "selection_rule": "classifier chosen by review-based evidence quality on the audit "
            "probability sample (unsupported + missed + fabricated), NOT by coverage, number of "
            "errors or inter-model agreement; if the paired difference is within its 95% CI and "
            "< 5 points, prefer verifiable identity, then lower cost; if neither passes, G6.4 "
            "returns INCONCLUSIVE",
        },
        "budget_and_halts": {
            "incremental_budget_before_approval_usd": 0,
            "proposed_caps_usd": {"jev": 2.00, "haiku_api": 3.00, "adjudicator_opus_api": 70.00,
                                  "total_hard_ceiling": 75.00},
            "cost_basis": "measured local payload sizes (data/reports/"
            "c064_g6_phase2_payload_sizes.json, all 29,513 patterns); tokens/byte 0.25 expected, "
            "0.35 worst; prices: Jev US$42/B input; claude-haiku-5-5 US$0.10/0.50 per MTok; "
            "claude-opus-5-5 US$4/20 per MTok (re-verify at approval)",
            "max_unique_patterns": 391,
            "max_attempts_per_model": 475,
            "halts": [
                "budget: reservation would exceed a provider cap",
                "unauthorized transmission: any payload failing minimization -> immediate halt",
                "schema violations > 20% after >= 30 requests of a model",
                "technical failures > 20% after >= 30 requests of a model",
                "fabricated explanations > 5% of a model's outputs",
                "model identity mismatch (response model != pinned model)",
                "HTTP 429 / quota exhaustion: pause, never circumvent",
                "unexpected provider behaviour or protocol violation: halt and report",
            ],
        },
        "development_audit_rule": "prompts, schema and decision rules may be refined only on "
        "development results; any change creates protocol v2 with a new fingerprint and "
        "preserves v1 results; audit results are never used for refinement",
    }
    canonical = json.dumps(protocol, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    fingerprint = hashlib.sha256(canonical.encode("utf-8")).hexdigest()
    OUT.write_text(
        json.dumps({"fingerprint": fingerprint, "protocol": protocol}, indent=2, ensure_ascii=False)
        + "\n",
        encoding="utf-8",
    )
    print(fingerprint)


if __name__ == "__main__":
    main()
