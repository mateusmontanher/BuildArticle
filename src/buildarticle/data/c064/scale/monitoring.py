"""A2 monitored startup batch: deterministic sample, frozen criteria, two independent passes, no-retrospective-choice rule."""

from typing import Any

from buildarticle.data.c064.scale import common as c

SAMPLE_SEED = "c064-scale-a2-monitor-v1"
SAMPLE_SIZE = 25
CRITERIA: dict[str, Any] = {
    "valid_paired_outputs_required": 25,
    "exact_subject_set_agreement_min": 19,
    "mean_jaccard_min": 0.90,
    "language_inapplicable_subject_assignments_max": 0,
    "material_systematic_linguistic_defect_allowed": False,
    "empty_vs_empty_jaccard": 1.0,
    "designated_production_candidate": "pass 1 (the first validated pass); never chosen retrospectively",
    "pass_2_role": "monitoring-only classification; contributes 25 additional monitoring outputs, never a production annotation",
    "independence": "separate opaque ids and batch identity; no cache reuse; pass-1 predictions are not exposed to pass 2",
    "semantic_review": "bounded, blinded to model predictions, source prompts and frozen definitions only; AI-assisted unless a human actually reviews",
}


def criteria_fingerprint() -> str:
    from buildarticle.data.c064.g1.identity import canonical_json

    return c.sha256_text(
        canonical_json({"seed": SAMPLE_SEED, "n": SAMPLE_SIZE, "criteria": CRITERIA})
    )


def select_sample(
    units: list[dict[str, str]], seed: str = SAMPLE_SEED, n: int = SAMPLE_SIZE
) -> list[str]:
    """Deterministic: STAPLE prompts of the provider *training* partition, ascending SHA-256 of '<seed>|<prompt_key>'."""
    pool = [u["prompt_key"] for u in units if u["provider_partition"] == "train"]
    if len(pool) < n:
        raise ValueError("not enough provider-training prompts for the monitored batch")
    return sorted(pool, key=lambda k: c.h(seed, k))[:n]


def jaccard(a: frozenset[str], b: frozenset[str]) -> float:
    if not a and not b:
        return 1.0
    return len(a & b) / len(a | b)


def _subjects(rec: dict[str, Any]) -> frozenset[str]:
    return frozenset(s["subject_id"] for s in rec["subjects"])


def evaluate(
    primary: dict[str, dict[str, Any]],
    monitor: dict[str, dict[str, Any]],
    sample: list[str],
    allowed_ids: frozenset[str],
    *,
    review_defect_free: bool | None,
) -> dict[str, Any]:
    """Apply the frozen criteria. ``review_defect_free=None`` (no review done) can never yield a PASS."""
    paired = [k for k in sample if k in primary and k in monitor]
    exact = sum(_subjects(primary[k]) == _subjects(monitor[k]) for k in paired)
    jac = [jaccard(_subjects(primary[k]), _subjects(monitor[k])) for k in paired]
    inapplicable = sum(
        len((_subjects(primary[k]) | _subjects(monitor[k])) - allowed_ids) for k in paired
    )
    crit = CRITERIA
    checks = {
        "valid_paired_outputs": len(paired) >= crit["valid_paired_outputs_required"],
        "exact_agreement": exact >= crit["exact_subject_set_agreement_min"],
        "mean_jaccard": bool(jac) and sum(jac) / len(jac) >= crit["mean_jaccard_min"],
        "no_language_inapplicable_subjects": inapplicable
        <= crit["language_inapplicable_subject_assignments_max"],
        "no_material_systematic_defect": review_defect_free is True,
    }
    return {
        "sample_size": len(sample),
        "valid_pairs": len(paired),
        "exact_agreement": exact,
        "mean_jaccard": (sum(jac) / len(jac)) if jac else None,
        "inapplicable_assignments": inapplicable,
        "semantic_review_defect_free": review_defect_free,
        "checks": checks,
        "verdict": "PASS" if all(checks.values()) else "FAIL",
        "criteria_fingerprint": criteria_fingerprint(),
    }
