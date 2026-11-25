"""G5.2 subject-level coverage and distributional analysis (every metric names its denominator).

Units are never mixed: SLAM prompt (5,098), SLAM canonical exercise (9,581), SLAM training event (535,638), SLAM
training student (1,815); STAPLE prompt (5,000) and STAPLE canonical exercise (5,000). A multilabel event contributes
to several subject counts but is one event; union coverage is always computed on unique units.
"""

import math
from collections import Counter
from collections.abc import Sequence
from typing import Any

from buildarticle.data.c064.g5 import common as c
from buildarticle.data.c064.g5.dataset import Data

QUANTILES = (0.0, 0.1, 0.25, 0.5, 0.75, 0.9, 0.95, 0.99, 1.0)


def quantile(sorted_vals: Sequence[float], q: float) -> float | None:
    """Linear-interpolation quantile (type 7) of an already sorted sequence."""
    n = len(sorted_vals)
    if n == 0:
        return None
    pos = q * (n - 1)
    lo = math.floor(pos)
    hi = min(lo + 1, n - 1)
    return float(sorted_vals[lo] + (sorted_vals[hi] - sorted_vals[lo]) * (pos - lo))


def describe(values: Sequence[float]) -> dict[str, Any]:
    v = sorted(values)
    n = len(v)
    mean = sum(v) / n if n else None
    sd = math.sqrt(sum((x - mean) ** 2 for x in v) / (n - 1)) if n > 1 and mean is not None else None
    return {"n": n, "mean": mean, "sd": sd, **{f"q{int(q * 100):02d}": quantile(v, q) for q in QUANTILES}}


def coverage_status(applicable: bool, count: int) -> str:
    if not applicable:
        return "NOT_APPLICABLE"
    return "OBSERVED" if count > 0 else "APPLICABLE_NOT_OBSERVED"


def subject_coverage(d: Data) -> list[dict[str, Any]]:
    a1, a2 = d.ann["A1"].subjects, d.ann["A2"].subjects
    n_p1, n_i1, n_e1, n_s1 = len(a1), len(d.slam.item_to_prompt), len(d.slam.events), len(d.slam.students)
    n_p2, n_i2 = len(a2), len(d.staple_items)
    # SLAM unit -> subjects
    item_subj = {it: a1[pk] for it, pk in d.slam.item_to_prompt.items()}
    p_cnt: Counter[str] = Counter()
    p_excl: Counter[str] = Counter()
    p_multi: Counter[str] = Counter()
    for subs in a1.values():
        for s in subs:
            p_cnt[s] += 1
            (p_excl if len(subs) == 1 else p_multi)[s] += 1
    i_cnt: Counter[str] = Counter()
    i_excl: Counter[str] = Counter()
    for subs in item_subj.values():
        for s in subs:
            i_cnt[s] += 1
            if len(subs) == 1:
                i_excl[s] += 1
    e_cnt: Counter[str] = Counter()
    e_excl: Counter[str] = Counter()
    students: dict[str, set[str]] = {s: set() for s in d.tax.ids}
    for e in d.slam.events:
        subs = a1[e.prompt_key]
        for s in subs:
            e_cnt[s] += 1
            students[s].add(e.student_id)
            if len(subs) == 1:
                e_excl[s] += 1
    sp_cnt: Counter[str] = Counter()
    sp_excl: Counter[str] = Counter()
    sp_multi: Counter[str] = Counter()
    for subs in a2.values():
        for s in subs:
            sp_cnt[s] += 1
            (sp_excl if len(subs) == 1 else sp_multi)[s] += 1
    si_cnt: Counter[str] = Counter()
    for pk in d.staple_items.values():
        for s in a2[pk]:
            si_cnt[s] += 1
    rows = []
    for s in d.tax.ids:
        info = d.tax.by_id[s]
        app_es, app_en = d.tax.is_applicable(s, "es"), d.tax.is_applicable(s, "en")
        pf, ef = c.ratio(p_cnt[s], n_p1), c.ratio(e_cnt[s], n_e1)
        rows.append(
            {
                "subject_id": s,
                "domain": info["domain"],
                "applicable_es": app_es,
                "applicable_en": app_en,
                "cross_language_equivalence_status": info["cross_language_equivalence_status"],
                "shared_recommendation_candidate": s in d.tax.shared_candidates,
                "slam_status": coverage_status(app_es, p_cnt[s]),
                "slam_prompts": p_cnt[s],
                "slam_prompt_prevalence": pf,
                "slam_exercises": i_cnt[s],
                "slam_exercise_prevalence": c.ratio(i_cnt[s], n_i1),
                "slam_events": e_cnt[s],
                "slam_event_prevalence": ef,
                "slam_students": len(students[s]),
                "slam_student_coverage": c.ratio(len(students[s]), n_s1),
                "slam_exclusive_prompts": p_excl[s],
                "slam_exclusive_exercises": i_excl[s],
                "slam_exclusive_events": e_excl[s],
                "slam_multilabel_prompts": p_multi[s],
                "slam_event_to_prompt_prevalence_ratio": c.ratio(ef or 0.0, pf or 0.0) if pf else None,
                "staple_status": coverage_status(app_en, sp_cnt[s]),
                "staple_prompts": sp_cnt[s],
                "staple_prompt_prevalence": c.ratio(sp_cnt[s], n_p2),
                "staple_exercises": si_cnt[s],
                "staple_exercise_prevalence": c.ratio(si_cnt[s], n_i2),
                "staple_exclusive_prompts": sp_excl[s],
                "staple_multilabel_prompts": sp_multi[s],
                "denominators": f"SLAM prompts {n_p1}; exercises {n_i1}; events {n_e1}; students {n_s1}; "
                f"STAPLE prompts {n_p2}; exercises {n_i2}",
            }
        )
    return rows


def _gini(xs: Sequence[float]) -> float | None:
    v = sorted(xs)
    n, tot = len(v), sum(v)
    if n == 0 or tot == 0:
        return None
    return (2 * sum((i + 1) * x for i, x in enumerate(v)) / (n * tot)) - (n + 1) / n


def distribution(d: Data, cov: list[dict[str, Any]]) -> dict[str, Any]:
    a1, a2 = d.ann["A1"].subjects, d.ann["A2"].subjects
    out: dict[str, Any] = {}
    dens_p1 = [len(a1[k]) for k in a1]
    dens_i1 = [len(a1[pk]) for pk in d.slam.item_to_prompt.values()]
    dens_e1 = [len(a1[e.prompt_key]) for e in d.slam.events]
    dens_p2 = [len(a2[k]) for k in a2]
    dens_i2 = [len(a2[pk]) for pk in d.staple_items.values()]
    for name, vals in (
        ("SLAM_prompt", dens_p1),
        ("SLAM_exercise", dens_i1),
        ("SLAM_event", dens_e1),
        ("STAPLE_prompt", dens_p2),
        ("STAPLE_exercise", dens_i2),
    ):
        n = len(vals)
        out[f"label_density_{name}"] = describe(vals) | {
            "denominator": f"{n} {name.split('_')[1]}s",
            "valid_none": sum(1 for x in vals if x == 0),
            "single_label": sum(1 for x in vals if x == 1),
            "multilabel": sum(1 for x in vals if x >= 2),
            "single_label_share": c.ratio(sum(1 for x in vals if x == 1), n),
            "multilabel_share": c.ratio(sum(1 for x in vals if x >= 2), n),
            "five_or_more_labels_share": c.ratio(sum(1 for x in vals if x >= 5), n),
        }
    for corpus, col, lang in (("SLAM", "slam_prompts", "es"), ("STAPLE", "staple_prompts", "en")):
        app = [r for r in cov if r["applicable_" + lang]]
        counts = sorted((r[col] for r in app), reverse=True)
        tot = sum(counts)
        shares = [x / tot for x in counts] if tot else []
        out[f"subject_frequency_{corpus}"] = {
            "applicable_subjects": len(app),
            "observed_subjects": sum(1 for x in counts if x > 0),
            "total_subject_incidences": tot,
            "incidence_note": "sum of multilabel incidences; NOT a count of unique prompts",
            "gini_over_applicable_subjects": _gini(counts),
            "hhi_of_incidence_shares": sum(x * x for x in shares) if shares else None,
            "top5_incidence_share": sum(shares[:5]) if shares else None,
            "subjects_below_1pct_prompt_prevalence": sum(
                1 for r in app if (r[col] / (len(a1) if corpus == "SLAM" else len(a2))) < 0.01
            ),
            "subjects_below_0_5pct_prompt_prevalence": sum(
                1 for r in app if (r[col] / (len(a1) if corpus == "SLAM" else len(a2))) < 0.005
            ),
        }
    repetition = []
    for r in cov:
        ratio_ = r["slam_event_to_prompt_prevalence_ratio"]
        if ratio_ is not None and (ratio_ >= 1.5 or ratio_ <= 1 / 1.5):
            repetition.append({"subject_id": r["subject_id"], "event_to_prompt_ratio": ratio_})
    out["subjects_whose_importance_shifts_with_repetition"] = {
        "rule": "event-weighted prevalence / prompt prevalence >= 1.5 or <= 1/1.5 (exploratory)",
        "subjects": sorted(repetition, key=lambda x: -x["event_to_prompt_ratio"]),
    }
    return out
