"""G3 metrics (stdlib only, no package imports, so the same file runs inside the review bundle).

Conventions (stated once, used everywhere):
- A unit is *valid* when its final output passed deterministic validation (``classified`` or ``none``). Invalid or
  missing outputs are never counted as empty sets.
- ``Jaccard(A, B) = |A n B| / |A u B|``; two valid empty sets have Jaccard 1.0 by convention.
- Percentiles use linear interpolation between order statistics (type 7).
- Every ratio carries its integer numerator and denominator.
- Reference comparison, *strict*: reference subjects marked ``uncertain`` are treated as absent from the reference
  (a prediction of one counts as a false positive). *Uncertainty-aware*: uncertain subjects are removed from both
  sides of that prompt, so they are neither TP, FP nor FN.
- Two passes over the same prompt are not two independent ground-truth observations: confidence intervals resample
  distinct prompts (percentile bootstrap, fixed seed), keeping both passes of a prompt together.
"""

import random
from collections.abc import Callable, Sequence
from typing import Any

BOOTSTRAP_B = 2000
BOOTSTRAP_SEED = 20261124


def ratio(num: int, den: int) -> dict[str, Any]:
    return {"numerator": num, "denominator": den, "value": (num / den) if den else None}


def rnd(x: float | None, n: int = 6) -> float | None:
    return None if x is None else round(x, n)


def jaccard(a: frozenset[str], b: frozenset[str]) -> float:
    if not a and not b:
        return 1.0
    return len(a & b) / len(a | b)


def percentile(sorted_vals: Sequence[float], q: float) -> float | None:
    if not sorted_vals:
        return None
    if len(sorted_vals) == 1:
        return float(sorted_vals[0])
    pos = (len(sorted_vals) - 1) * q
    lo = int(pos)
    hi = min(lo + 1, len(sorted_vals) - 1)
    return sorted_vals[lo] + (sorted_vals[hi] - sorted_vals[lo]) * (pos - lo)


def median(vals: Sequence[float]) -> float | None:
    return percentile(sorted(vals), 0.5)


def mean(vals: Sequence[float]) -> float | None:
    return sum(vals) / len(vals) if vals else None


def f1(tp: int, fp: int, fn: int) -> tuple[float | None, float | None, float | None]:
    p = tp / (tp + fp) if tp + fp else None
    r = tp / (tp + fn) if tp + fn else None
    if p is None or r is None:
        return p, r, None
    return p, r, (2 * p * r / (p + r) if p + r else 0.0)


def bootstrap_ci(
    items: Sequence[Any], stat: Callable[[Sequence[Any]], float | None], seed_extra: int = 0
) -> dict[str, Any]:
    """Percentile bootstrap over ``items`` (distinct prompts). Returns point estimate and 95% interval."""
    n = len(items)
    point = stat(items)
    if n < 2 or point is None:
        return {"point": rnd(point), "ci95": None, "resamples": 0, "unit": "prompt"}
    rng = random.Random(BOOTSTRAP_SEED + seed_extra)
    vals = []
    for _ in range(BOOTSTRAP_B):
        sample = [items[rng.randrange(n)] for _ in range(n)]
        v = stat(sample)
        if v is not None:
            vals.append(v)
    vals.sort()
    return {
        "point": rnd(point),
        "ci95": [rnd(percentile(vals, 0.025)), rnd(percentile(vals, 0.975))],
        "resamples": len(vals),
        "unit": "prompt",
    }


# ---------------------------------------------------------------------------------------------------- structure
def group_units(data: dict[str, Any], kind: str, group: str) -> list[str]:
    out = []
    for uid, u in data["units"].items():
        if u["kind"] != kind:
            continue
        if (
            group == "combined"
            or (group == "slam_es" and u["language"] == "es")
            or (group == "staple_en" and u["language"] == "en")
        ):
            out.append(uid)
    return sorted(out)


def structural(data: dict[str, Any], uids: list[str]) -> dict[str, Any]:
    outs = [data["passes"][p][u] for u in uids for p in ("1", "2")]
    n = len(outs)
    return {
        "outputs": n,
        "first_attempt_validity_strict": ratio(sum(o["initial_strict_valid"] for o in outs), n),
        "first_attempt_validity_canonical": ratio(sum(o["initial_valid"] for o in outs), n),
        "post_retry_validity": ratio(sum(o["valid"] for o in outs), n),
        "duplicate_subject_rate": ratio(sum(o["initial_duplicate_subject"] for o in outs), n),
        "invalid_evidence_rate": ratio(
            sum(o["initial_strict_kind"] == "invalid_evidence" for o in outs), n
        ),
        "missing_output_rate": ratio(
            sum(o["initial_strict_kind"] == "execution_failure" for o in outs), n
        ),
        "retry_rate": ratio(sum(1 for o in outs if o["attempt"]), n),
    }


# ---------------------------------------------------------------------------------------------------- stability
def _pair(
    data: dict[str, Any], uid: str, vocab: frozenset[str] | None
) -> tuple[frozenset[str], frozenset[str]] | None:
    a, b = data["passes"]["1"][uid], data["passes"]["2"][uid]
    if not (a["valid"] and b["valid"]) or a["subjects"] is None or b["subjects"] is None:
        return None
    sa, sb = frozenset(a["subjects"]), frozenset(b["subjects"])
    if vocab is not None:
        sa, sb = sa & vocab, sb & vocab
    return sa, sb


def stability(
    data: dict[str, Any], uids: list[str], vocab: frozenset[str] | None
) -> dict[str, Any]:
    pairs = [(u, _pair(data, u, vocab)) for u in uids]
    valid = [(u, p) for u, p in pairs if p is not None]
    js = [jaccard(a, b) for _, (a, b) in valid]
    exact = sum(1 for _, (a, b) in valid if a == b)
    status = sum(
        1 for u in uids if data["passes"]["1"][u]["outcome"] == data["passes"]["2"][u]["outcome"]
    )
    return {
        "prompts": len(uids),
        "valid_pairs": len(valid),
        "exact_subject_set_agreement": ratio(exact, len(valid)),
        "mean_jaccard": rnd(mean(js)),
        "median_jaccard": rnd(median(js)),
        "status_agreement": ratio(status, len(uids)),
    }


def stability_ci(
    data: dict[str, Any], uids: list[str], vocab: frozenset[str] | None
) -> dict[str, Any]:
    vals = []
    for u in uids:
        p = _pair(data, u, vocab)
        if p is not None:
            vals.append((jaccard(*p), 1.0 if p[0] == p[1] else 0.0))
    return {
        "mean_jaccard": bootstrap_ci(vals, lambda xs: mean([x[0] for x in xs]), 1),
        "exact_agreement": bootstrap_ci(vals, lambda xs: mean([x[1] for x in xs]), 2),
    }


def per_subject_agreement(
    data: dict[str, Any], uids: list[str], vocab: list[str]
) -> list[dict[str, Any]]:
    rows = []
    pairs = [p for p in (_pair(data, u, None) for u in uids) if p is not None]
    for s in vocab:
        both = sum(1 for a, b in pairs if s in a and s in b)
        only1 = sum(1 for a, b in pairs if s in a and s not in b)
        only2 = sum(1 for a, b in pairs if s not in a and s in b)
        neither = len(pairs) - both - only1 - only2
        agree = both + neither
        rows.append(
            {
                "subject_id": s,
                "valid_pairs": len(pairs),
                "both_present": both,
                "only_pass1": only1,
                "only_pass2": only2,
                "neither": neither,
                "per_subject_agreement": rnd(agree / len(pairs) if pairs else None),
                "positive_subject_agreement": rnd(
                    both / (both + only1 + only2) if both + only1 + only2 else None
                ),
            }
        )
    return rows


# ---------------------------------------------------------------------------------------------------- reference
def _ref_sets(ref: dict[str, Any], mode: str) -> tuple[frozenset[str], frozenset[str]]:
    """(assigned set, uncertain set) of a reference record under a mode ('strict' | 'aware')."""
    conf = frozenset(s["id"] for s in ref["subjects"] if s["certainty"] == "confident")
    unc = frozenset(s["id"] for s in ref["subjects"] if s["certainty"] != "confident")
    return conf, unc


def reference_counts(
    data: dict[str, Any], uids: list[str], mode: str, vocab: frozenset[str] | None
) -> dict[str, dict[str, Any]]:
    """Per distinct prompt: summed tp/fp/fn over both passes and per-subject confusion cells."""
    out: dict[str, dict[str, Any]] = {}
    for u in uids:
        ref = data["fresh_reference"].get(u)
        if ref is None or not ref["valid"]:
            continue
        conf, unc = _ref_sets(ref, mode)
        cells: dict[str, list[int]] = {}
        tp = fp = fn = exact = n_valid = 0
        for p in ("1", "2"):
            o = data["passes"][p][u]
            if not o["valid"] or o["subjects"] is None:
                continue
            pred = frozenset(o["subjects"])
            truth = conf
            if mode == "aware":
                pred = pred - unc
            if vocab is not None:
                pred, truth = pred & vocab, truth & vocab
            n_valid += 1
            tp += len(pred & truth)
            fp += len(pred - truth)
            fn += len(truth - pred)
            exact += int(pred == truth)
            for s in pred | truth:
                c = cells.setdefault(s, [0, 0, 0])
                c[0] += int(s in pred and s in truth)
                c[1] += int(s in pred and s not in truth)
                c[2] += int(s not in pred and s in truth)
        out[u] = {
            "tp": tp,
            "fp": fp,
            "fn": fn,
            "exact": exact,
            "n_valid": n_valid,
            "cells": cells,
            "uncertain": len(unc),
        }
    return out


def _micro(items: Sequence[dict[str, Any]]) -> float | None:
    tp = sum(i["tp"] for i in items)
    fp = sum(i["fp"] for i in items)
    fn = sum(i["fn"] for i in items)
    return f1(tp, fp, fn)[2]


def reference_agreement(
    data: dict[str, Any], uids: list[str], mode: str, vocab: frozenset[str] | None = None
) -> dict[str, Any]:
    per = reference_counts(data, uids, mode, vocab)
    items = [per[u] for u in sorted(per)]
    tp = sum(i["tp"] for i in items)
    fp = sum(i["fp"] for i in items)
    fn = sum(i["fn"] for i in items)
    p, r, f = f1(tp, fp, fn)
    subj: dict[str, list[int]] = {}
    for i in items:
        for s, c in i["cells"].items():
            a = subj.setdefault(s, [0, 0, 0])
            for k in range(3):
                a[k] += c[k]
    macro = [f1(c[0], c[1], c[2])[2] for c in subj.values()]
    macro_vals = [x if x is not None else 0.0 for x in macro]
    return {
        "mode": mode,
        "prompts": len(items),
        "outputs": sum(i["n_valid"] for i in items),
        "tp": tp,
        "fp": fp,
        "fn": fn,
        "micro_precision": rnd(p),
        "micro_recall": rnd(r),
        "micro_f1": rnd(f),
        "macro_f1": rnd(mean(macro_vals)),
        "subjects_in_macro": len(subj),
        "exact_set_agreement": ratio(
            sum(i["exact"] for i in items), sum(i["n_valid"] for i in items)
        ),
        "uncertain_reference_count": sum(i["uncertain"] for i in items),
        "micro_f1_ci": bootstrap_ci(items, _micro, 3),
    }


def per_subject_confusion(
    data: dict[str, Any], uids: list[str], mode: str, vocab: frozenset[str] | None = None
) -> list[dict[str, Any]]:
    per = reference_counts(data, uids, mode, vocab)
    n_out = sum(i["n_valid"] for i in per.values())
    subj: dict[str, list[int]] = {}
    for i in per.values():
        for s, c in i["cells"].items():
            a = subj.setdefault(s, [0, 0, 0])
            for k in range(3):
                a[k] += c[k]
    rows = []
    for s in sorted(subj):
        tp, fp, fn = subj[s]
        p, r, f = f1(tp, fp, fn)
        rows.append(
            {
                "mode": mode,
                "subject_id": s,
                "tp": tp,
                "fp": fp,
                "fn": fn,
                "tn": n_out - tp - fp - fn,
                "precision": rnd(p),
                "recall": rnd(r),
                "f1": rnd(f),
                "reference_positive_outputs": tp + fn,
                "predicted_positive_outputs": tp + fp,
            }
        )
    return rows


def flagged_subjects(rows: list[dict[str, Any]], shared: frozenset[str]) -> list[dict[str, Any]]:
    """Predeclared material-systematic-error rule (strict rows, shared-candidate subjects, outputs pooled over passes).

    Counts are pooled over two passes, so '>= 3 prompts' is applied as '>= 6 outputs'.
    """
    out = []
    for r in rows:
        if r["subject_id"] not in shared:
            continue
        rec, prec = r["recall"], r["precision"]
        if r["reference_positive_outputs"] >= 6 and rec is not None and rec < 0.5:
            out.append(
                {
                    "subject_id": r["subject_id"],
                    "reason": f"recall {rec} < 0.5 over {r['reference_positive_outputs']} reference-positive outputs",
                }
            )
        elif r["predicted_positive_outputs"] >= 6 and prec is not None and prec < 0.5:
            out.append(
                {
                    "subject_id": r["subject_id"],
                    "reason": f"precision {prec} < 0.5 over {r['predicted_positive_outputs']} predicted-positive outputs",
                }
            )
    return out


# ---------------------------------------------------------------------------------------------------- diagnostics
def diagnostics(data: dict[str, Any]) -> dict[str, Any]:
    exp = data["diagnostics_expected"]
    res: dict[str, Any] = {}
    pooled = {"core": 0, "hit": 0, "forb": 0, "forb_total": 0, "sh_exp": 0, "sh_hit": 0}
    for p in ("1", "2"):
        core = hit = forb = forb_total = sh_exp = sh_hit = 0
        for uid, e in exp.items():
            r = data["passes"][p][uid]
            if not r["valid"]:
                continue
            pred = set(r["subjects"])
            core += len(e["core"])
            hit += len(set(e["core"]) & pred)
            forb_total += len(e["absent"])
            forb += len(set(e["absent"]) & pred)
        for pair in sorted({e["pair_id"] for e in exp.values()}):
            es, en = data["passes"][p][f"diag:{pair}-es"], data["passes"][p][f"diag:{pair}-en"]
            if not (es["valid"] and en["valid"]):
                continue
            shared = set(exp[f"diag:{pair}-es"]["core"]) & set(exp[f"diag:{pair}-en"]["core"])
            sh_exp += len(shared)
            sh_hit += len(shared & set(es["subjects"]) & set(en["subjects"]))
        res[f"pass_{p}"] = {
            "expected_core_recovered": ratio(hit, core),
            "prohibited_subject_assignments": ratio(forb, forb_total),
            "expected_shared_concepts_recovered_in_both_languages": ratio(sh_hit, sh_exp),
        }
        for k, v in (
            ("core", core),
            ("hit", hit),
            ("forb", forb),
            ("forb_total", forb_total),
            ("sh_exp", sh_exp),
            ("sh_hit", sh_hit),
        ):
            pooled[k] += v
    res["pooled"] = {
        "expected_core_recovered": ratio(pooled["hit"], pooled["core"]),
        "prohibited_subject_assignment_rate": ratio(pooled["forb"], pooled["forb_total"]),
        "expected_shared_concepts_recovered": ratio(pooled["sh_hit"], pooled["sh_exp"]),
    }
    return res


def diagnostic_pairs(data: dict[str, Any]) -> list[dict[str, Any]]:
    exp = data["diagnostics_expected"]
    rows = []
    for pair in sorted({e["pair_id"] for e in exp.values()}):
        for p in ("1", "2"):
            es, en = data["passes"][p][f"diag:{pair}-es"], data["passes"][p][f"diag:{pair}-en"]
            shared_exp = sorted(
                set(exp[f"diag:{pair}-es"]["core"]) & set(exp[f"diag:{pair}-en"]["core"])
            )
            obs = sorted(set(es["subjects"] or []) & set(en["subjects"] or []))
            row: dict[str, Any] = {
                "pair_id": pair,
                "pass": p,
                "expected_shared": ";".join(shared_exp),
                "observed_shared": ";".join(obs),
                "shared_recovered": ";".join(sorted(set(shared_exp) & set(obs))),
            }
            for lang, r in (("es", es), ("en", en)):
                e = exp[f"diag:{pair}-{lang}"]
                pred = set(r["subjects"] or [])
                row[f"{lang}_core_missed"] = ";".join(sorted(set(e["core"]) - pred))
                row[f"{lang}_prohibited_assigned"] = ";".join(sorted(set(e["absent"]) & pred))
                row[f"{lang}_predicted"] = ";".join(sorted(pred))
            # unexpected cross-language disagreement: shared expected concept present in one language only
            row["unexpected_cross_language_disagreement"] = ";".join(
                sorted(set(shared_exp) & (set(es["subjects"] or []) ^ set(en["subjects"] or [])))
            )
            rows.append(row)
    return rows


# ---------------------------------------------------------------------------------------------------- targeted
def item_status(c2: int, c3: int, truth: str) -> str:
    if truth == "U":
        return "ambiguous"
    if c2 == 2 and c3 == 2:
        return "stable_correct"
    if c2 < 2 and c3 == 2:
        return "corrected"
    if c2 == 2 and c3 < 2:
        return "new_error"
    return "persistent_error"


def issue_status(c2: int, c3: int, truth: str) -> str:
    """Known-issue status: resolved / improved / unchanged / regressed / unresolved."""
    if truth == "U":
        return "unresolved"
    if c3 == 2 and c2 < 2:
        return "resolved"
    if c3 > c2:
        return "improved"
    if c3 < c2:
        return "regressed"
    return "unchanged"


def _correct(pred: set[str], subject: str, truth: str) -> bool:
    return (subject in pred) == (truth == "Y")


def targeted_items(data: dict[str, Any]) -> list[dict[str, Any]]:
    rows = []
    renames = data["migration"]["renamed"]
    excluded = set(data["migration"]["not_comparable_v1_ids"])
    skip = excluded | set(data["migration"]["semantic_pairs"].values())
    for pid, t in sorted(data["targeted_truth"].items()):
        g2 = {
            p: {renames.get(s, s) for s in data["g2"][pid][p] if s not in excluded}
            for p in ("1", "2")
        }
        uid = f"tgt:{pid}"
        g3 = {p: set(data["passes"][p][uid]["subjects"] or []) for p in ("1", "2")}
        valid3 = all(data["passes"][p][uid]["valid"] for p in ("1", "2"))
        if t["scope"] == "full":
            subjects = (
                set(t["assigned"]) | set(t["uncertain"]) | g2["1"] | g2["2"] | g3["1"] | g3["2"]
            )
        else:
            subjects = {t["gna_subject"]}
        for s in sorted(subjects - skip):
            truth = "U" if s in t["uncertain"] else ("Y" if s in t["assigned"] else "N")
            if t["scope"] == "gna_only":
                truth = t["gna"]
            c2 = sum(_correct(g2[p], s, truth) for p in ("1", "2")) if truth != "U" else 0
            c3 = (
                sum(_correct(g3[p], s, truth) for p in ("1", "2")) if truth != "U" and valid3 else 0
            )
            rows.append(
                {
                    "pilot_id": pid,
                    "subject_id": s,
                    "scope": t["scope"],
                    "adjudicated_v2": truth,
                    "g2_pass1": int(s in g2["1"]),
                    "g2_pass2": int(s in g2["2"]),
                    "g3_pass1": int(s in g3["1"]),
                    "g3_pass2": int(s in g3["2"]),
                    "g2_correct_passes": c2,
                    "g3_correct_passes": c3,
                    "item_status": item_status(c2, c3, truth),
                }
            )
    return rows


def expected_label_changes(data: dict[str, Any]) -> list[dict[str, Any]]:
    """Subjects whose definition changed incompatibly: G2 and G3 labels are not comparable item by item."""
    rows = []
    for pid, t in sorted(data["targeted_truth"].items()):
        if t["scope"] != "full":
            continue
        uid = f"tgt:{pid}"
        for v1, v2 in data["migration"]["semantic_pairs"].items():
            g2 = [int(v1 in data["g2"][pid][p]) for p in ("1", "2")]
            g3 = [int(v2 in (data["passes"][p][uid]["subjects"] or [])) for p in ("1", "2")]
            truth = int(v2 in t["assigned"])
            if any(g2) or any(g3) or truth:
                rows.append(
                    {
                        "pilot_id": pid,
                        "v1_subject": v1,
                        "v2_subject": v2,
                        "g2_pass1": g2[0],
                        "g2_pass2": g2[1],
                        "g3_pass1": g3[0],
                        "g3_pass2": g3[1],
                        "adjudicated_v2": "Y" if truth else "N",
                        "classification": "expected_label_change"
                        if (any(g2) and not truth)
                        else "comparable_after_migration",
                        "g3_matches_adjudicated_v2": int(all(x == truth for x in g3)),
                    }
                )
    return rows


def gna_comparison(data: dict[str, Any]) -> dict[str, Any]:
    gna = data["gna_subject"]
    rows = []
    for pid, t in sorted(data["targeted_truth"].items()):
        if t["gna"] is None or not pid.startswith("PL"):
            continue
        uid = f"tgt:{pid}"
        if uid not in data["passes"]["1"]:
            continue
        g2 = [int(gna in data["g2"][pid][p]) for p in ("1", "2")]
        g3 = [int(gna in (data["passes"][p][uid]["subjects"] or [])) for p in ("1", "2")]
        truth = t["gna"]
        c2 = sum(_correct({gna} if x else set(), gna, truth) for x in g2) if truth != "U" else 0
        c3 = sum(_correct({gna} if x else set(), gna, truth) for x in g3) if truth != "U" else 0
        if truth == "U":
            kind = "ambiguous"
        elif c3 == 2 and c2 < 2:
            kind = "genuine_correction"
        elif c3 == 2:
            kind = "stable_correct"
        elif c2 == 2:
            kind = "new_error"
        elif (truth == "Y") and not any(g3):
            kind = "consistent_suppression_error"
        elif g3[0] != g3[1]:
            kind = "unstable"
        else:
            kind = "persistent_error"
        rows.append(
            {
                "pilot_id": pid,
                "affected_g2_disagreement": int(g2[0] != g2[1]),
                "adjudicated_v2": truth,
                "g2_pass1": g2[0],
                "g2_pass2": g2[1],
                "g3_pass1": g3[0],
                "g3_pass2": g3[1],
                "transition": kind,
            }
        )
    aff = [r for r in rows if r["affected_g2_disagreement"]]
    summ = {
        "affected_prompts": len(aff),
        "g2_pass1_frequency_on_affected": sum(r["g2_pass1"] for r in aff),
        "g2_pass2_frequency_on_affected": sum(r["g2_pass2"] for r in aff),
        "g3_pass1_frequency_on_affected": sum(r["g3_pass1"] for r in aff),
        "g3_pass2_frequency_on_affected": sum(r["g3_pass2"] for r in aff),
        "g2_disagreement_count_on_affected": sum(int(r["g2_pass1"] != r["g2_pass2"]) for r in aff),
        "g3_disagreement_count_on_affected": sum(int(r["g3_pass1"] != r["g3_pass2"]) for r in aff),
        "all_targeted_slam_prompts": len(rows),
        "g2_pass1_frequency_all": sum(r["g2_pass1"] for r in rows),
        "g2_pass2_frequency_all": sum(r["g2_pass2"] for r in rows),
        "g3_pass1_frequency_all": sum(r["g3_pass1"] for r in rows),
        "g3_pass2_frequency_all": sum(r["g3_pass2"] for r in rows),
        "g2_disagreement_count_all": sum(int(r["g2_pass1"] != r["g2_pass2"]) for r in rows),
        "g3_disagreement_count_all": sum(int(r["g3_pass1"] != r["g3_pass2"]) for r in rows),
        "g3_correct_outputs_vs_adjudicated": sum(
            int(r[k] == (r["adjudicated_v2"] == "Y"))
            for r in rows
            for k in ("g3_pass1", "g3_pass2")
            if r["adjudicated_v2"] != "U"
        ),
        "g2_correct_outputs_vs_adjudicated": sum(
            int(r[k] == (r["adjudicated_v2"] == "Y"))
            for r in rows
            for k in ("g2_pass1", "g2_pass2")
            if r["adjudicated_v2"] != "U"
        ),
        "scored_outputs": 2 * sum(1 for r in rows if r["adjudicated_v2"] != "U"),
    }
    return {"rows": rows, "summary": summ}


def compute_all(data: dict[str, Any]) -> dict[str, Any]:
    shared = frozenset(data["vocab"]["shared_candidate"])
    fresh_all = group_units(data, "fresh", "combined")
    out: dict[str, Any] = {"structural": {}, "stability": {}, "reference": {}}
    for kind in ("targeted", "fresh", "diagnostic"):
        for g in ("slam_es", "staple_en", "combined"):
            uids = group_units(data, kind, g)
            if not uids:
                continue
            key = f"{kind}:{g}"
            out["structural"][key] = structural(data, uids)
            full_vocab = None
            out["stability"][key] = {
                "full_raw_taxonomy": stability(data, uids, full_vocab),
                "shared_candidate_vocabulary": stability(data, uids, shared),
                "ci_full": stability_ci(data, uids, full_vocab),
                "ci_shared": stability_ci(data, uids, shared),
            }
    for g in ("slam_es", "staple_en", "combined"):
        uids = [u for u in group_units(data, "fresh", g) if u in data["fresh_reference"]]
        out["reference"][g] = {
            "strict": reference_agreement(data, uids, "strict"),
            "uncertainty_aware": reference_agreement(data, uids, "aware"),
            "strict_shared_candidate_vocabulary": reference_agreement(data, uids, "strict", shared),
        }
    out["diagnostics"] = diagnostics(data)
    out["gna"] = gna_comparison(data)["summary"]
    out["fresh_prompt_count"] = len(fresh_all)
    return out
