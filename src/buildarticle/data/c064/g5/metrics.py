"""G5.1 agreement metrics between the production annotation and the blinded AI reviewer.

Every quantity here is an AGREEMENT or REVIEWER-RELATIVE metric between two AI annotation sets. None is accuracy,
precision or recall: no independent ground truth exists.
"""

import math
import random
import re
from collections.abc import Iterable, Sequence
from typing import Any

from buildarticle.data.c064.g5 import common as c


def jaccard(a: Iterable[str], b: Iterable[str]) -> float:
    sa, sb = set(a), set(b)
    if not sa and not sb:
        return 1.0
    return len(sa & sb) / len(sa | sb)


def wilson(k: int, n: int, z: float = 1.959964) -> tuple[float | None, float | None]:
    if n == 0:
        return None, None
    p = k / n
    den = 1 + z * z / n
    centre = (p + z * z / (2 * n)) / den
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / den
    return max(0.0, centre - half), min(1.0, centre + half)


def bootstrap_mean_ci(values: Sequence[float], reps: int, seed: int) -> tuple[float | None, float | None]:
    """Prompt-level percentile bootstrap of the mean (resampling prompts with replacement)."""
    n = len(values)
    if n == 0:
        return None, None
    rng = random.Random(seed)
    means = sorted(sum(values[rng.randrange(n)] for _ in range(n)) / n for _ in range(reps))
    lo = means[int(0.025 * reps)]
    hi = means[min(reps - 1, int(math.ceil(0.975 * reps)) - 1)]
    return lo, hi


_TOK = re.compile(r"\w+", re.UNICODE)


def evidence_overlaps(prod: Iterable[str], rev: Iterable[str]) -> bool:
    """True when the production and reviewer evidence share at least one word token (case-insensitive)."""
    tp = {t.lower() for x in prod for t in _TOK.findall(x)}
    tr = {t.lower() for x in rev for t in _TOK.findall(x)}
    return bool(tp & tr)


def pair_rows(pairs: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """pairs: {request, phase, membership, production:set, reviewer:set, ambiguous:set, ...} -> per-prompt comparison."""
    out = []
    for p in pairs:
        a, b = set(p["production"]), set(p["reviewer"])
        out.append(
            {
                **p,
                "exact": a == b,
                "jaccard": jaccard(a, b),
                "both": sorted(a & b),
                "production_only": sorted(a - b),
                "reviewer_only": sorted(b - a),
            }
        )
    return out


def aggregate(rows: list[dict[str, Any]], subjects: list[str], probabilistic: bool, seed: int) -> dict[str, Any]:
    n = len(rows)
    exact = sum(1 for r in rows if r["exact"])
    jac = [r["jaccard"] for r in rows]
    sum_a = sum(len(r["production"]) for r in rows)
    sum_b = sum(len(r["reviewer"]) for r in rows)
    sum_ab = sum(len(r["both"]) for r in rows)
    ambiguous_prompts = sum(1 for r in rows if r["ambiguous"])
    per_subject = []
    macro_vals = []
    for s in subjects:
        pa = sum(1 for r in rows if s in r["production"])
        pb = sum(1 for r in rows if s in r["reviewer"])
        both = sum(1 for r in rows if s in r["production"] and s in r["reviewer"])
        pos_agree = c.ratio(2 * both, pa + pb)
        if pos_agree is not None:
            macro_vals.append(pos_agree)
        per_subject.append(
            {
                "subject_id": s,
                "n_prompts_reviewed": n,
                "production_positive": pa,
                "reviewer_positive": pb,
                "both_positive": both,
                "production_only": pa - both,
                "reviewer_only": pb - both,
                "reviewer_flagged_ambiguous": sum(1 for r in rows if s in r["ambiguous"]),
                "positive_agreement": pos_agree,
            }
        )
    out: dict[str, Any] = {
        "n_prompts": n,
        "exact_set_agreement": c.ratio(exact, n),
        "exact_set_agreement_count": exact,
        "mean_jaccard": c.ratio(sum(jac), n),
        "micro_positive_agreement": c.ratio(2 * sum_ab, sum_a + sum_b),
        "macro_positive_agreement": c.ratio(sum(macro_vals), len(macro_vals)),
        "macro_subjects_with_support": len(macro_vals),
        "production_labels": sum_a,
        "reviewer_labels": sum_b,
        "labels_in_both": sum_ab,
        "reviewer_relative_coverage_of_reviewer_labels": c.ratio(sum_ab, sum_b),
        "production_labels_confirmed_by_reviewer": c.ratio(sum_ab, sum_a),
        "reviewer_relative_omissions": sum_b - sum_ab,
        "reviewer_relative_inclusions": sum_a - sum_ab,
        "prompts_with_reviewer_ambiguity": ambiguous_prompts,
        "ambiguity_rate": c.ratio(ambiguous_prompts, n),
        "production_none": sum(1 for r in rows if not r["production"]),
        "reviewer_none": sum(1 for r in rows if not r["reviewer"]),
        "none_agreement": sum(1 for r in rows if not r["production"] and not r["reviewer"]),
        "per_subject": per_subject,
        "metric_kind": "AI-vs-AI agreement / reviewer-relative (not accuracy, precision or recall)",
    }
    if probabilistic:
        out["exact_set_agreement_ci95_wilson"] = wilson(exact, n)
        out["mean_jaccard_ci95_bootstrap"] = bootstrap_mean_ci(jac, c.CONFIG["bootstrap_replicates"], seed)
        out["production_labels_confirmed_ci95_wilson"] = wilson(sum_ab, sum_a)
        out["reviewer_relative_coverage_ci95_wilson"] = wilson(sum_ab, sum_b)
        out["ambiguity_rate_ci95_wilson"] = wilson(ambiguous_prompts, n)
        out["ci_note"] = (
            "Wilson intervals treat labels as independent Bernoulli trials for the label-level proportions, which "
            "ignores within-prompt clustering (label-level intervals are therefore optimistic); the prompt-level "
            "exact agreement and the bootstrap of mean Jaccard resample prompts."
        )
    else:
        out["ci_note"] = "targeted / known-case stratum: purposive, no interval and no corpus-level estimate"
    return out
