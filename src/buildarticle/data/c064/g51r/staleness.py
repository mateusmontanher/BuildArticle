"""Phase 5 — downstream invalidation register and the recomputable descriptive evidence affected by G5.1-R.

Historical artefacts are never edited: G5/G4/scale outputs that were computed from the pre-remediation annotations are
listed here with an explicit status. ``STALE`` means "computed from an annotation state that is no longer the
effective one; do not reuse without recomputation"; it is a register entry, not a file mutation.
"""

from pathlib import Path
from typing import Any

from buildarticle.data.c064.g51r import common as c

# G5 sanitized outputs and whether they depend on effective subject sets of the corrected subjects/corpora.
G5_DEPENDENT = {
    "subject_coverage.csv": "subject prevalence and coverage per corpus",
    "distribution_summary.json": "annotation density / multilabel distribution",
    "incidence_spectrum.json": "subjects-per-prompt spectrum",
    "student_subject_exposure_summary.csv": "SLAM student exposure per subject",
    "exposure_concentration.csv": "SLAM exposure concentration (N_eff) per subject",
    "temporal_support.csv": "SLAM active-day support per subject",
    "horizon_exposure_support.csv": "SLAM horizon exposure opportunities per subject",
    "cooccurrence_SLAM_event.csv": "pairwise co-occurrence (FIA rows)",
    "cooccurrence_SLAM_exercise.csv": "pairwise co-occurrence (FIA rows)",
    "cooccurrence_SLAM_prompt.csv": "pairwise co-occurrence (FIA rows)",
    "cooccurrence_STAPLE_exercise.csv": "pairwise co-occurrence (PNA rows)",
    "cooccurrence_STAPLE_prompt.csv": "pairwise co-occurrence (PNA rows)",
    "redundancy_flags.csv": "redundancy flags involving FIA/PNA",
    "redundancy_threshold_sensitivity.csv": "redundancy sensitivity",
    "multilabel_attribution_risk.csv": "attribution risk per subject",
    "cross_corpus_compatibility.csv": "cross-corpus support of PNA",
    "cross_corpus_cooccurrence_comparison.json": "cross-corpus co-occurrence",
    "subject_support_grid.csv": "support grid (eligibility input)",
    "sensitivity_analysis.csv": "eligibility sensitivity grid",
    "proposed_eligibility_scenarios.json": "PROPOSED scenarios A/B/C (subject membership may change)",
    "subject_decision_matrix.csv": "per-subject decision matrix",
    "subject_reliability.csv": "reliability flags (FIA, PNA = SEMANTIC_REVIEW_REQUIRED, pre-remediation)",
    "semantic_audit_aggregates.json": "reviewer-vs-production agreement (production side changed for 11 prompts)",
    "semantic_audit_per_subject.csv": "reviewer-vs-production agreement per subject",
    "semantic_review_pairs_sanitized.csv": "pairwise production side (11 prompts changed)",
    "semantic_divergences_sanitized.csv": "11 divergences resolved by remediation",
    "semantic_pattern_exposure.csv": "heuristic candidate counts (now 0 for both patterns)",
    "proposed_corrections_sanitized.csv": "11 of 19 proposals applied (D1/D2); 8 others untouched",
    "RELATORIO_G5_pt-BR.md": "G5 narrative statistics for FIA/PNA",
    "figures": "fig01-fig09 built from the tables above",
}
G5_NOT_DEPENDENT = {
    "baseline_integrity.json": "historical pre-G5 fingerprints (remain true for that time)",
    "sampling_manifest.json": "frozen G5 sample (prompt membership unchanged)",
    "review_authorisation_record.json": "authorisation record",
    "review_execution_notes.json": "execution notes",
    "independent_verification.csv": "verification of G5 at G5 time",
    "independent_verification_summary.json": "verification of G5 at G5 time",
    "longitudinal_meta.json": "event-level metadata (no subject sets)",
    "methodological_blockers.json": "blockers (partition, policy) unchanged",
    "human_review_protocol_optional.md": "protocol text",
    "passive_voice_investigation.json": "other subject",
    "semantic_reliability_rule.json": "rule text",
}
OTHER_DEPENDENT = {
    "data/processed/m1_1_c064_scale/final/analysis": "scale/G4 annotation analysis tables (pre-remediation)",
    "data/manifests/c064_g5_subject_eligibility_manifest.json": "G5 sanitized manifest (statistics pre-remediation)",
    "data/reports/m1_1_c064_G5_SUBJECT_ELIGIBILITY_REVIEW_BUNDLE.zip": "G5 bundle (statistics pre-remediation)",
    "data/manifests/c064_g4_annotation_closure_manifest.json": "G4 closure counts (subject counts pre-remediation)",
    "data/reports/m1_1_c064_G4_ANNOTATION_CLOSURE_BUNDLE.zip": "G4 bundle (subject counts pre-remediation)",
}


def register(promoted: bool) -> list[dict[str, Any]]:
    dep_status = "STALE" if promoted else "STALE_ON_PROMOTION"
    rows = []
    for name, why in G5_DEPENDENT.items():
        p = c.G5_SANITIZED / name
        rows.append({"artefact": _rel(p), "exists": p.exists(), "depends_on_corrected_annotations": True,
                     "status": dep_status, "dependency": why})  # fmt: skip
    for name, why in G5_NOT_DEPENDENT.items():
        p = c.G5_SANITIZED / name
        rows.append({"artefact": _rel(p), "exists": p.exists(), "depends_on_corrected_annotations": False,
                     "status": "VALID_HISTORICAL", "dependency": why})  # fmt: skip
    for rel, why in OTHER_DEPENDENT.items():
        p = c.ROOT / rel
        rows.append({"artefact": rel, "exists": p.exists(), "depends_on_corrected_annotations": True,
                     "status": dep_status, "dependency": why})  # fmt: skip
    return rows


def _rel(p: Path) -> str:
    return str(p.relative_to(c.ROOT)).replace("\\", "/")


def g5_agreement_recomputed(after_sets: dict[str, dict[str, list[str]]]) -> dict[str, Any]:
    """Exact-set agreement of the frozen G5 blinded review with production, before vs after remediation.

    NOT an independent accuracy estimate: 11 of the corrections were derived from these very G5 reviews (rule R1), so
    the after-agreement is mechanically inflated for those prompts. Reported only to show the descriptive change."""
    pairs = c.read_json(c.G5_RESTRICTED / "review_pairs.json")
    out: dict[str, Any] = {}
    for ph in ("A1", "A2"):
        for stratum in ("A_probabilistic", "all_strata"):
            rows = [r for r in pairs if r["phase"] == ph and (stratum == "all_strata" or "A" in r["membership"])]
            before = sum(1 for r in rows if sorted(r["production"]) == sorted(r["reviewer"]))
            after = sum(1 for r in rows if after_sets[ph][r["prompt_key"]] == sorted(r["reviewer"]))
            changed = sum(1 for r in rows if after_sets[ph][r["prompt_key"]] != sorted(r["production"]))
            out[f"{c.CORPUS[ph]}:{stratum}"] = {"pairs": len(rows), "exact_before": before, "exact_after": after,
                                                "exact_share_before": c.ratio(before, len(rows)),
                                                "exact_share_after": c.ratio(after, len(rows)),
                                                "production_changed_pairs": changed}  # fmt: skip
    out["caveat"] = ("not an independent estimate: the 11 G5-reviewed corrections were taken from the G5 review itself "
                     "(R1); after-agreement is mechanically higher for those prompts")  # fmt: skip
    return out
