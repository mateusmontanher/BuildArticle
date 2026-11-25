"""G5.4 pairwise co-occurrence, structural redundancy, incidence rank and multilabel attribution risk; G5.5 cross-corpus.

Undefined quantities (zero denominators) are None and written as NA, never 0. Flags are exploratory diagnostics,
not exclusion rules. The incidence-matrix rank says nothing about the identifiability of the logistic P model.
"""

import math
from collections import Counter
from itertools import combinations
from typing import Any

import numpy as np

from buildarticle.data.c064.g5 import common as c
from buildarticle.data.c064.g5.dataset import Data

LEVELS = ("SLAM_prompt", "SLAM_exercise", "SLAM_event", "STAPLE_prompt", "STAPLE_exercise")


def units(d: Data, level: str) -> list[tuple[frozenset[str], int]]:
    """(subject set, weight) per unit of the level; weights only for the event level (prompt x event count)."""
    a1, a2 = d.ann["A1"].subjects, d.ann["A2"].subjects
    if level == "SLAM_prompt":
        return [(a1[k], 1) for k in sorted(a1)]
    if level == "SLAM_exercise":
        return [(a1[pk], 1) for _, pk in sorted(d.slam.item_to_prompt.items())]
    if level == "SLAM_event":
        return [(a1[pk], n) for pk, n in sorted(d.slam.prompt_events.items())]
    if level == "STAPLE_prompt":
        return [(a2[k], 1) for k in sorted(a2)]
    if level == "STAPLE_exercise":
        return [(a2[pk], 1) for _, pk in sorted(d.staple_items.items())]
    raise ValueError(level)


def pair_stats(n11: int, n10: int, n01: int, n00: int) -> dict[str, Any]:
    n1_, n0_, n_1, n_0 = n11 + n10, n01 + n00, n11 + n01, n10 + n00
    den = n1_ * n0_ * n_1 * n_0
    return {
        "joint": n11,
        "a_only": n10,
        "b_only": n01,
        "joint_absence": n00,
        "jaccard": c.ratio(n11, n11 + n10 + n01),
        "phi": None if den == 0 else (n11 * n00 - n10 * n01) / math.sqrt(den),
        "p_b_given_a": c.ratio(n11, n1_),
        "p_a_given_b": c.ratio(n11, n_1),
    }


def pairwise(d: Data, level: str) -> list[dict[str, Any]]:
    lang = "es" if level.startswith("SLAM") else "en"
    subs = sorted(d.tax.applicable[lang])
    us = units(d, level)
    total = sum(w for _, w in us)
    single: Counter[str] = Counter()
    joint: Counter[tuple[str, str]] = Counter()
    for ss, w in us:
        ls = sorted(ss)
        for s in ls:
            single[s] += w
        for a, b in combinations(ls, 2):
            joint[(a, b)] += w
    rows = []
    for a, b in combinations(subs, 2):
        n11 = joint[(a, b)]
        n10, n01 = single[a] - n11, single[b] - n11
        rows.append({"level": level, "subject_a": a, "subject_b": b, **pair_stats(n11, n10, n01, total - n11 - n10 - n01),
                     "units": total})
    return rows


def redundancy_flags(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    out = []
    for r in rows:
        if r["joint"] == 0:
            continue
        cont = max(x for x in (r["p_b_given_a"], r["p_a_given_b"]) if x is not None)
        flags = []
        if r["a_only"] == 0 and r["b_only"] == 0:
            flags.append("identical_columns")
        for t in c.CONFIG["redundancy_flags"]["jaccard"]:
            if r["jaccard"] is not None and r["jaccard"] >= t:
                flags.append(f"jaccard_ge_{t}")
        for t in c.CONFIG["redundancy_flags"]["containment"]:
            if cont >= t:
                flags.append(f"containment_ge_{t}")
        if flags:
            direction = (
                f"{r['subject_a']} within {r['subject_b']}"
                if (r["p_b_given_a"] or 0) >= (r["p_a_given_b"] or 0)
                else f"{r['subject_b']} within {r['subject_a']}"
            )
            out.append({"level": r["level"], "subject_a": r["subject_a"], "subject_b": r["subject_b"], "joint": r["joint"],
                        "jaccard": r["jaccard"], "max_containment": cont, "containment_direction": direction,
                        "flags": flags})
    return out


def threshold_sensitivity(all_rows: dict[str, list[dict[str, Any]]]) -> list[dict[str, Any]]:
    out = []
    for level, rows in all_rows.items():
        for t in (0.5, 0.6, 0.7, 0.8, 0.9, 0.95, 1.0):
            out.append({
                "level": level,
                "threshold": t,
                "pairs_jaccard_ge": sum(1 for r in rows if r["jaccard"] is not None and r["jaccard"] >= t),
                "pairs_containment_ge": sum(
                    1 for r in rows if r["joint"] and max(x for x in (r["p_b_given_a"], r["p_a_given_b"]) if x is not None) >= t
                ),
                "pairs_defined": sum(1 for r in rows if r["jaccard"] is not None),
            })
    return out


def incidence_spectrum(d: Data, level: str) -> dict[str, Any]:
    lang = "es" if level.startswith("SLAM") else "en"
    subs = sorted(d.tax.applicable[lang])
    us = units(d, level)
    m = np.zeros((len(us), len(subs)), dtype=float)
    ix = {s: i for i, s in enumerate(subs)}
    for r, (ss, _) in enumerate(us):
        for s in ss:
            m[r, ix[s]] = 1.0
    observed = [s for s in subs if m[:, ix[s]].any()]
    sv = np.linalg.svd(m, compute_uv=False)
    rank = int(np.linalg.matrix_rank(m))
    nonzero = [float(x) for x in sv if x > 1e-9]
    cols: dict[bytes, list[str]] = {}
    for s in observed:
        key = m[:, ix[s]].tobytes()
        cols.setdefault(key, []).append(s)
    return {
        "level": level,
        "rows": len(us),
        "applicable_columns": len(subs),
        "observed_columns": len(observed),
        "rank": rank,
        "singular_values": [float(x) for x in sv],
        "condition_number_nonzero": (nonzero[0] / nonzero[-1]) if nonzero else None,
        "identical_observed_column_groups": [g for g in cols.values() if len(g) > 1],
        "caveat": "rank/SVD of the binary incidence matrix; not evidence about identifiability of the logistic P model",
    }


def attribution_risk(d: Data) -> list[dict[str, Any]]:
    a1 = d.ann["A1"].subjects
    ev_total: Counter[str] = Counter()
    ev_multi: Counter[str] = Counter()
    co_labels: Counter[str] = Counter()
    partner: dict[str, Counter[str]] = {s: Counter() for s in d.tax.ids}
    for pk, n in d.slam.prompt_events.items():
        ss = a1[pk]
        for s in ss:
            ev_total[s] += n
            if len(ss) > 1:
                ev_multi[s] += n
            co_labels[s] += n * (len(ss) - 1)
            for o in ss:
                if o != s:
                    partner[s][o] += n
    rows = []
    for s in d.tax.ids:
        top = partner[s].most_common(1)
        rows.append({
            "subject_id": s,
            "slam_events": ev_total[s],
            "events_with_other_subjects_share": c.ratio(ev_multi[s], ev_total[s]),
            "exclusive_event_share": c.ratio(ev_total[s] - ev_multi[s], ev_total[s]),
            "mean_co_labels_per_event": c.ratio(co_labels[s], ev_total[s]),
            "most_frequent_partner": top[0][0] if top else None,
            "p_partner_given_subject": c.ratio(top[0][1], ev_total[s]) if top else None,
            "risk": "HIGH" if ev_total[s] and (ev_total[s] - ev_multi[s]) / ev_total[s] < 0.01 else (
                "MODERATE" if ev_total[s] and (ev_total[s] - ev_multi[s]) / ev_total[s] < 0.05 else (
                    "NA" if not ev_total[s] else "LOWER")),
            "denominator": "SLAM training events carrying the subject",
        })
    return rows


def cross_corpus(d: Data, cov: list[dict[str, Any]], slam_pairs: list[dict[str, Any]],
                 staple_pairs: list[dict[str, Any]], reliability: list[dict[str, Any]]) -> dict[str, Any]:
    rel = {r["subject_id"]: r for r in reliability}
    rows = []
    for r in cov:
        s = r["subject_id"]
        info = d.tax.by_id[s]
        sp, tp = r["slam_prompt_prevalence"] or 0.0, r["staple_prompt_prevalence"]
        rows.append({
            "subject_id": s,
            "applicable_es": r["applicable_es"],
            "applicable_en": r["applicable_en"],
            "cross_language_equivalence_status": r["cross_language_equivalence_status"],
            "recommendation_candidate_flag": info["recommendation_candidate"],
            "shared_recommendation_candidate": r["shared_recommendation_candidate"],
            "slam_prompts": r["slam_prompts"],
            "slam_prompt_prevalence": r["slam_prompt_prevalence"],
            "staple_prompts": r["staple_prompts"] if r["applicable_en"] else None,
            "staple_prompt_prevalence": tp if r["applicable_en"] else None,
            "staple_to_slam_prevalence_ratio": c.ratio(tp or 0.0, sp) if (r["applicable_en"] and sp) else None,
            "slam_exclusive_prompts": r["slam_exclusive_prompts"],
            "staple_exclusive_prompts": r["staple_exclusive_prompts"] if r["applicable_en"] else None,
            "staple_distinct_exercises": r["staple_exercises"] if r["applicable_en"] else None,
            "observed_in_both": bool(r["slam_prompts"] and r["applicable_en"] and r["staple_prompts"]),
            "linguistic_limitations": info.get("remaining_limitations", ""),
            "slam_review_flag": rel[s].get("SLAM_reliability_flag"),
            "staple_review_flag": rel[s].get("STAPLE_reliability_flag", "NOT_APPLICABLE"),
        })
    phi_s = {(r["subject_a"], r["subject_b"]): r["phi"] for r in slam_pairs}
    phi_t = {(r["subject_a"], r["subject_b"]): r["phi"] for r in staple_pairs}
    both = [(k, phi_s[k], phi_t[k]) for k in phi_t if k in phi_s and phi_s[k] is not None and phi_t[k] is not None]
    xs = [x for _, x, _ in both]
    ys = [y for _, _, y in both]
    corr = None
    if len(both) > 2:
        mx, my = sum(xs) / len(xs), sum(ys) / len(ys)
        num = sum((x - mx) * (y - my) for x, y in zip(xs, ys, strict=True))
        den = math.sqrt(sum((x - mx) ** 2 for x in xs) * sum((y - my) ** 2 for y in ys))
        corr = num / den if den else None
    diffs = sorted(
        ({"subject_a": k[0], "subject_b": k[1], "phi_slam": x, "phi_staple": y, "abs_difference": abs(x - y)}
         for k, x, y in both if abs(x - y) >= 0.3),
        key=lambda r: -r["abs_difference"],
    )
    return {
        "rows": rows,
        "cooccurrence_comparison": {
            "pairs_defined_in_both": len(both),
            "pearson_phi_slam_vs_staple": corr,
            "pairs_abs_phi_difference_ge_0_3": diffs,
            "level": "prompt level in both corpora",
        },
    }
