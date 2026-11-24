"""Predeclared G3.4 acceptance criteria (frozen before inference), vocabularies and the readiness evaluator.

The thresholds are engineering acceptance criteria proposed for this project. They are not universal linguistic
benchmarks, are not statistically proven scientific thresholds and say nothing about human-validated accuracy or
predictive transfer. Criteria and verdict rules are frozen in ``configs/c064/g3/acceptance_criteria.json`` before any
G3 classification output exists; the evaluator never reads a threshold from anywhere else.
"""

import json
from typing import Any

from buildarticle.data.c064.g2 import taxonomy as tx1
from buildarticle.data.c064.g3 import common as c

CRITERIA_PATH = c.CONFIG / "acceptance_criteria.json"
SHARED_CANDIDATE_RECOMMENDATIONS = (
    "candidate",
    "candidate_with_limitations",
    "deferred_pending_corpus_support",
)


def vocabularies(v2: dict[str, Any]) -> dict[str, Any]:
    """Frozen vocabularies: full raw index per language and the shared-candidate vocabulary (by declared flag)."""
    subs = tx1.all_subjects(v2)
    return {
        "full_raw_taxonomy": {
            lang: sorted(s["subject_id"] for s in subs if lang in s["applicable_languages"])
            for lang in ("es", "en")
        },
        "shared_candidate_vocabulary": sorted(
            s["subject_id"]
            for s in subs
            if s["recommendation_candidate"] in SHARED_CANDIDATE_RECOMMENDATIONS
            and s["cross_language_equivalence_status"] != "language_specific"
        ),
        "excluded_from_shared_candidate_vocabulary": {
            s["subject_id"]: (
                "language_specific"
                if s["cross_language_equivalence_status"] == "language_specific"
                else s["recommendation_candidate"]
            )
            for s in subs
            if s["recommendation_candidate"] not in SHARED_CANDIDATE_RECOMMENDATIONS
            or s["cross_language_equivalence_status"] == "language_specific"
        },
        "rule": "the shared-candidate vocabulary is fixed by the declared recommendation flag of taxonomy v2 before inference; it is never edited after seeing stability or accuracy results",
    }


def criteria(v2: dict[str, Any], manifests: dict[str, str]) -> dict[str, Any]:
    return {
        "criteria_version": "c064-g3-acceptance-v1",
        "status": "frozen_before_inference",
        "nature": "engineering acceptance criteria proposed for this project; not universal linguistic benchmarks and not statistically proven scientific thresholds; passing them does not establish human-validated linguistic accuracy or predictive transfer",
        "frozen_inputs": manifests,
        "vocabularies": vocabularies(v2),
        "integrity_requirements": [
            "no_reserved_outcome_access",
            "no_target_reference_exposure",
            "no_student_leakage",
            "no_g1_mutation",
            "no_g2_mutation",
            "no_unauthorized_data_distribution",
            "no_full_corpus_execution",
            "no_unauthorized_api_spending",
            "reproducible_manifests",
            "complete_adjudication_ledger",
            "no_unresolved_material_schema_or_evidence_defect",
        ],
        "classifier_criteria_fresh_sample": {
            "post_retry_structural_validity": {"op": "==", "value": 1.0},
            "first_attempt_structural_validity": {
                "op": ">=",
                "value": 0.95,
                "evaluated_on": "strict validity (output exactly as returned, G2 rule), pooled over the two passes (120 outputs); canonical validity is reported alongside",
            },
            "combined_exact_set_agreement_between_passes": {"op": ">=", "value": 0.75},
            "combined_mean_jaccard_between_passes": {"op": ">=", "value": 0.90},
            "mean_jaccard_per_language": {"op": ">=", "value": 0.85},
            "combined_micro_f1_vs_fresh_provisional_reference": {
                "op": ">=",
                "value": 0.90,
                "evaluated_on": "strict interpretation (uncertain reference subjects treated as absent), pooled over the two passes; the uncertainty-aware value is reported alongside; the confidence interval resamples distinct prompts",
            },
            "no_material_systematic_error_in_a_shared_candidate_subject": {
                "rule": "a shared-candidate subject with at least 3 reference-positive prompts and recall < 0.5, or with at least 3 predicted-positive prompts and precision < 0.5 (pooled over passes), is flagged; any flagged subject prevents the verdict SUFFICIENT_FOR_PROVISIONAL_SCALE",
            },
        },
        "diagnostic_criteria": {
            "expected_shared_concept_recovery": {"op": ">=", "value": 0.95},
            "prohibited_subject_assignment_rate": {"op": "<=", "value": 0.05},
            "evaluated_against": "diagnostic_expected_labels_v2 (versioned; v1 expectations untouched); pooled over the two passes",
        },
        "shared_taxonomy_criteria": [
            "every_recommended_shared_candidate_has_a_defensible_conceptual_definition",
            "language_specific_categories_excluded_from_automatic_shared_eligibility",
            "material_ambiguity_documented_not_hidden",
            "known_g2_disagreements_adjudicated_or_explicitly_unresolved",
            "no_systematic_contradiction_between_shared_definitions_and_language_specific_evidence_rules",
        ],
        "verdict_rules": {
            "engineering_readiness": {
                "PASS": "all integrity requirements hold, post-retry validity is 100% and strict first-attempt validity meets its threshold",
                "PASS_WITH_NOTES": "all integrity requirements hold and post-retry validity is 100%, but strict first-attempt validity is below its threshold while canonical first-attempt validity meets it (the shortfall is wholly canonicalizable duplicate-subject entries), or another documented non-blocking engineering note exists",
                "FAIL": "any integrity requirement fails, post-retry validity < 100%, or a material schema/evidence defect is unresolved",
            },
            "linguistic_annotation_readiness": {
                "SUFFICIENT_FOR_PROVISIONAL_SCALE": "every classifier and diagnostic criterion passes and no shared-candidate subject is flagged; always provisional while the reference is AI-assisted",
                "CONDITIONAL": "at least one classifier or diagnostic criterion fails by no more than 0.05 absolute, or a shared-candidate subject is flagged, and no failure is larger",
                "INSUFFICIENT": "post-retry validity < 100%, or any classifier criterion fails by more than 0.05 absolute",
            },
            "shared_recommendation_readiness": {
                "CONCEPTUAL_CONTRACT_READY": "all shared taxonomy criteria hold and no shared-candidate subject is flagged; corpus support (contract items 3-5) is still unmeasured and no final vocabulary is produced",
                "CONDITIONAL_ON_CORPUS_SUPPORT": "all shared taxonomy criteria hold but a shared-candidate subject is flagged or shared-subject reliability is only partially established",
                "BLOCKED": "a shared taxonomy criterion fails",
            },
            "scientific_validation_status": {
                "AI_ASSISTED_ONLY": "no independent qualified human review exists",
                "HUMAN_REVIEW_PARTIAL": "a qualified human reviewed part of the references",
                "HUMAN_REVIEW_COMPLETED": "a qualified human reviewed the references",
            },
            "gate_verdict": {
                "G3 COMPLETE — READY FOR RESEARCHER SCALE DECISION": "engineering PASS or PASS_WITH_NOTES, linguistic SUFFICIENT_FOR_PROVISIONAL_SCALE, shared not BLOCKED, integrity and QA hold",
                "G3 COMPLETE WITH BLOCKING FINDINGS": "G3 executed within budget but any of the above does not hold",
                "G3 PARTIAL / BLOCKED": "G3 could not be executed within its constraints (budget, licence, integrity)",
            },
        },
        "non_gating_reports": [
            "targeted regression statuses (resolved/improved/unchanged/regressed/unresolved) on a sample enriched for known problems",
            "gender_number_agreement before/after comparison",
            "per-language and per-subject metrics",
        ],
        "budget": {
            "planned_outputs_maximum": 216,
            "technical_retry_outputs_maximum": 12,
            "absolute_maximum_outputs": 228,
        },
    }


def freeze(v2: dict[str, Any], manifests: dict[str, str]) -> dict[str, Any]:
    doc = criteria(v2, manifests)
    text = json.dumps(doc, indent=2, ensure_ascii=False, sort_keys=True) + "\n"
    if CRITERIA_PATH.exists() and CRITERIA_PATH.read_text(encoding="utf-8") != text:
        raise FileExistsError("acceptance criteria are frozen and differ")
    c.write_text(CRITERIA_PATH, text)
    return {"acceptance_criteria_sha256": c.sha256_lf_file(CRITERIA_PATH)}


def load_criteria() -> dict[str, Any]:
    doc: dict[str, Any] = json.loads(CRITERIA_PATH.read_text(encoding="utf-8"))
    return doc


def check(op: str, value: float, ref: float) -> bool:
    return {">=": value >= ref, "<=": value <= ref, "==": value == ref}[op]


def margin(op: str, value: float, ref: float) -> float:
    """Signed shortfall (0 when the criterion passes)."""
    if check(op, value, ref):
        return 0.0
    return abs(value - ref)


def evaluate(
    summary: dict[str, Any],
    *,
    integrity: dict[str, bool],
    shared_taxonomy_checks: dict[str, bool],
    flagged: list[dict[str, Any]],
    testable_shared_subjects: int,
    shared_vocabulary_size: int,
    human_review: str = "none",
    external_blockers: list[str] | None = None,
) -> dict[str, Any]:
    """Apply the frozen criteria and verdict rules. Never reads a threshold from anywhere but the criteria file."""
    crit = load_criteria()
    m = summary["metrics"]
    cc = crit["classifier_criteria_fresh_sample"]
    st = m["structural"]["fresh:combined"]
    stab = m["stability"]["fresh:combined"]["full_raw_taxonomy"]
    ref = m["reference"]["combined"]["strict"]
    results: list[dict[str, Any]] = []

    def add(cid: str, value: float | None, spec: dict[str, Any], note: str = "") -> None:
        ok = value is not None and check(spec["op"], value, spec["value"])
        results.append(
            {
                "criterion": cid,
                "value": None if value is None else round(value, 6),
                "operator": spec["op"],
                "threshold": spec["value"],
                "passed": bool(ok),
                "shortfall": 0.0
                if value is None
                else round(margin(spec["op"], value, spec["value"]), 6),
                "note": note,
            }
        )

    add(
        "post_retry_structural_validity",
        st["post_retry_validity"]["value"],
        cc["post_retry_structural_validity"],
    )
    add(
        "first_attempt_structural_validity_strict",
        st["first_attempt_validity_strict"]["value"],
        cc["first_attempt_structural_validity"],
        f"canonical first-attempt validity: {st['first_attempt_validity_canonical']['value']}",
    )
    add(
        "combined_exact_set_agreement",
        stab["exact_subject_set_agreement"]["value"],
        cc["combined_exact_set_agreement_between_passes"],
    )
    add("combined_mean_jaccard", stab["mean_jaccard"], cc["combined_mean_jaccard_between_passes"])
    for g, lbl in (("slam_es", "slam_es"), ("staple_en", "staple_en")):
        add(
            f"mean_jaccard_{lbl}",
            m["stability"][f"fresh:{g}"]["full_raw_taxonomy"]["mean_jaccard"],
            cc["mean_jaccard_per_language"],
        )
    add(
        "combined_micro_f1_strict",
        ref["micro_f1"],
        cc["combined_micro_f1_vs_fresh_provisional_reference"],
    )
    dc = crit["diagnostic_criteria"]
    d = m["diagnostics"]["pooled"]
    add(
        "diagnostic_expected_shared_concept_recovery",
        d["expected_shared_concepts_recovered"]["value"],
        dc["expected_shared_concept_recovery"],
    )
    add(
        "diagnostic_prohibited_subject_assignment_rate",
        d["prohibited_subject_assignment_rate"]["value"],
        dc["prohibited_subject_assignment_rate"],
    )
    failed = [r for r in results if not r["passed"]]
    max_short = max((r["shortfall"] for r in failed), default=0.0)
    structural_fail = any(
        r["criterion"] == "post_retry_structural_validity" and not r["passed"] for r in results
    )
    canon_ok = (
        st["first_attempt_validity_canonical"]["value"]
        >= cc["first_attempt_structural_validity"]["value"]
    )
    first_attempt_ok = next(
        r for r in results if r["criterion"] == "first_attempt_structural_validity_strict"
    )["passed"]
    integrity_ok = all(integrity.values())
    if not integrity_ok or structural_fail:
        eng = "FAIL"
    elif first_attempt_ok and not external_blockers:
        eng = "PASS"
    elif first_attempt_ok or canon_ok:
        eng = "PASS_WITH_NOTES"
    else:
        eng = "FAIL"
    if structural_fail or max_short > 0.05:
        ling = "INSUFFICIENT"
    elif failed or flagged:
        ling = "CONDITIONAL"
    else:
        ling = "SUFFICIENT_FOR_PROVISIONAL_SCALE"
    tax_ok = all(shared_taxonomy_checks.values())
    partial = testable_shared_subjects < shared_vocabulary_size
    if not tax_ok:
        shared = "BLOCKED"
    elif flagged or partial:
        shared = "CONDITIONAL_ON_CORPUS_SUPPORT"
    else:
        shared = "CONCEPTUAL_CONTRACT_READY"
    sci = {
        "none": "AI_ASSISTED_ONLY",
        "partial": "HUMAN_REVIEW_PARTIAL",
        "completed": "HUMAN_REVIEW_COMPLETED",
    }[human_review]
    rules_ready = (
        eng in ("PASS", "PASS_WITH_NOTES")
        and ling == "SUFFICIENT_FOR_PROVISIONAL_SCALE"
        and shared != "BLOCKED"
        and integrity_ok
    )
    if rules_ready and not external_blockers:
        gate = "G3 COMPLETE — READY FOR RESEARCHER SCALE DECISION"
    else:
        gate = "G3 COMPLETE WITH BLOCKING FINDINGS"
    return {
        "criteria_sha256": c.sha256_lf_file(CRITERIA_PATH),
        "criteria_results": results,
        "integrity": integrity,
        "shared_taxonomy_checks": shared_taxonomy_checks,
        "flagged_shared_subjects": flagged,
        "shared_subject_reliability_coverage": {
            "testable_shared_subjects": testable_shared_subjects,
            "shared_candidate_vocabulary": shared_vocabulary_size,
            "testable_rule": "at least 6 reference-positive outputs (3 prompts x 2 passes) in the fresh reference",
        },
        "engineering_readiness": eng,
        "linguistic_annotation_readiness": ling,
        "shared_recommendation_readiness": shared,
        "scientific_validation_status": sci,
        "gate_verdict_by_frozen_rules": "G3 COMPLETE — READY FOR RESEARCHER SCALE DECISION"
        if rules_ready
        else "G3 COMPLETE WITH BLOCKING FINDINGS",
        "external_blockers_not_covered_by_frozen_rules": external_blockers or [],
        "final_gate_verdict": gate,
        "human_review": human_review,
    }
