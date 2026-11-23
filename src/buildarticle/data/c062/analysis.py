"""Phases D-F: run S0-S7 offline, compare them, and measure stability, complementarity and cost.

Everything is computed from the master rows (stored predictions). Agreement is NOT accuracy: no
number here is a pedagogical-correctness estimate, and no human or AI gold is used as a target.
"""

import math
from collections import Counter, defaultdict
from collections.abc import Callable
from statistics import mean
from typing import Any

from buildarticle.data.c052.taxonomy import Taxonomy
from buildarticle.data.c062 import master as M
from buildarticle.data.c062 import strategies as S

Rec = dict[str, Any]
SEL: dict[str, Callable[[Rec], set[str]]] = {
    "final": lambda r: set(r["final_tags"]),
    "final+prov": lambda r: set(r["final_tags"]) | set(r["provisional_tags"]),
    "t1": lambda r: set(r["aggregation_trace"]["final_tags_at_threshold_1"]),
    "t3": lambda r: set(r["aggregation_trace"]["final_tags_at_threshold_3"]),
}
VIEWS: list[tuple[str, str, str]] = [
    ("S0a_haiku_pass1", "S0a_haiku_pass1", "final"),
    ("S0b_haiku_pass2", "S0b_haiku_pass2", "final"),
    ("S0c_jev_v3", "S0c_jev_v3", "final"),
    ("S1", "S1", "final"),
    ("S2", "S2", "final"),
    ("S3_t1_any_source", "S3", "t1"),
    ("S3_t2_two_of_three", "S3", "final"),
    ("S3_t3_unanimous", "S3", "t3"),
    ("S4_final", "S4", "final"),
    ("S4_final_plus_provisional", "S4", "final+prov"),
    ("S5a_jev_first_haiku_intersection", "S5a", "final"),
    ("S5b_jev_first_haiku_union", "S5b", "final"),
    ("S5c_jev_first_haiku_stable_plus_disputed", "S5c", "final"),
    ("S6_selective_routing", "S6", "final"),
    ("S7_compatibility_review", "S7", "final"),
]


def dom(tag: str) -> str:
    return tag.split(".", 1)[0]


def jac(a: set[str], b: set[str]) -> float:
    return S.jaccard(a, b)


def run_strategies(
    rows: list[Rec], relations: dict[tuple[str, str], dict[str, Any]]
) -> tuple[dict[str, list[Rec]], list[S.Obs]]:
    obs = [M.to_obs(r) for r in rows]
    outs: dict[str, list[Rec]] = defaultdict(list)
    for o in obs:
        for sid, rec in S.run_all(o, relations).items():
            outs[sid].append(rec)
    return outs, obs


# ----------------------------------------------------------------------------- strategy metrics


def _agree(finals: list[set[str]], ref: list[set[str]]) -> dict[str, Any]:
    n = len(finals)
    both = [(a, b) for a, b in zip(finals, ref, strict=True) if a and b]
    dj = [
        jac({dom(t) for t in a}, {dom(t) for t in b})
        for a, b in zip(finals, ref, strict=True)
        if a or b
    ]
    return {
        "exact_all": sum(a == b for a, b in zip(finals, ref, strict=True)),
        "n_all": n,
        "mean_jaccard_all": round(mean(jac(a, b) for a, b in zip(finals, ref, strict=True)), 4),
        "n_both_nonempty": len(both),
        "exact_both_nonempty": sum(a == b for a, b in both),
        "mean_jaccard_both_nonempty": round(mean(jac(a, b) for a, b in both), 4) if both else None,
        "mean_domain_jaccard_either_nonempty": round(mean(dj), 4) if dj else None,
        "n_either_nonempty": len(dj),
    }


def view_sets(outs: dict[str, list[Rec]], view: tuple[str, str, str]) -> list[set[str]]:
    _vid, sid, sel = view
    return [SEL[sel](r) for r in outs[sid]]


def strategy_metrics(rows: list[Rec], outs: dict[str, list[Rec]]) -> dict[str, Any]:
    h1 = [
        set(r["haiku_pass1_tags"]) if r["haiku_pass1_status"] == "classified" else set()
        for r in rows
    ]
    h2 = [
        set(r["haiku_pass2_tags"]) if r["haiku_pass2_status"] == "classified" else set()
        for r in rows
    ]
    jv = [set(r["jev_v3_tags"]) if r["jev_v3_status"] == "classified" else set() for r in rows]
    hu = [a | b for a, b in zip(h1, h2, strict=True)]
    hi = [a & b for a, b in zip(h1, h2, strict=True)]
    tot_hu, tot_hi = sum(map(len, hu)), sum(map(len, hi))
    groups = {"direction": [r["direction"] for r in rows], "dataset": [r["dataset"] for r in rows]}
    result: dict[str, Any] = {}
    for view in VIEWS:
        vid, sid, _sel = view
        fin = view_sets(outs, view)
        with_tag = [bool(f) for f in fin]
        tags = sum(map(len, fin))
        subj_f = {t for f in fin for t in f}
        subj_hu = {t for f in hu for t in f}
        cov = {}
        for gname, labels in groups.items():
            cov[gname] = {
                g: {
                    "n": sum(1 for lab in labels if lab == g),
                    "items_with_tag": sum(
                        1 for lab, w in zip(labels, with_tag, strict=True) if lab == g and w
                    ),
                    "total_tags": sum(
                        len(f) for lab, f in zip(labels, fin, strict=True) if lab == g
                    ),
                }
                for g in sorted(set(labels))
            }
        result[vid] = {
            "strategy_id": sid,
            "n_items": len(rows),
            "items_with_tag": sum(with_tag),
            "items_unresolved_or_abstained": len(rows) - sum(with_tag),
            "total_tags": tags,
            "mean_tags_per_classified_item": round(tags / sum(with_tag), 3)
            if sum(with_tag)
            else None,
            "subjects_represented": len(subj_f),
            "domains_represented": len({dom(t) for t in subj_f}),
            "tags_removed_vs_haiku_union": sum(len(u - f) for u, f in zip(hu, fin, strict=True)),
            "haiku_union_total_tags": tot_hu,
            "haiku_intersection_tags_retained": sum(
                len(i & f) for i, f in zip(hi, fin, strict=True)
            ),
            "haiku_intersection_total_tags": tot_hi,
            "jev_only_tags_accepted": sum(
                len((f - u) & j) for f, u, j in zip(fin, hu, jv, strict=True)
            ),
            "haiku_only_tags_accepted": sum(
                len((f & u) - j) for f, u, j in zip(fin, hu, jv, strict=True)
            ),
            "tags_in_all_three_sources_accepted": sum(
                len(f & a & b & j) for f, a, b, j in zip(fin, h1, h2, jv, strict=True)
            ),
            "subjects_lost_vs_haiku_union": len(subj_hu - subj_f),
            "agreement_vs_haiku_pass1": _agree(fin, h1),
            "agreement_vs_haiku_pass2": _agree(fin, h2),
            "agreement_vs_jev_v3": _agree(fin, jv),
            "coverage_by_group": cov,
            "review_status_counts": dict(Counter(r["review_status"] for r in outs[sid])),
        }
    return result


# ------------------------------------------------------------------------------------ stability


def sensitivity(
    rows: list[Rec],
    obs: list[S.Obs],
    relations: dict[tuple[str, str], dict[str, Any]],
    base: dict[str, list[Rec]],
) -> list[dict[str, Any]]:
    """Perturbation proxies (NOT test-retest of the ensemble): recompute every strategy offline."""
    table: list[dict[str, Any]] = []
    ordered = [v for v in VIEWS]
    perturbed: dict[str, dict[str, list[Rec]]] = {}
    for pname, fn in S.PERTURBATIONS.items():
        o2 = [fn(o) for o in obs]
        perturbed[pname] = defaultdict(list)
        for o in o2:
            for sid, rec in S.run_all(o, relations).items():
                perturbed[pname][sid].append(rec)
    for view in ordered:
        vid, sid, sel = view
        ref = [SEL[sel](r) for r in base[sid]]
        for pname in S.PERTURBATIONS:
            new = [SEL[sel](r) for r in perturbed[pname][sid]]
            table.append(_delta_row(vid, f"vs_baseline:{pname}", ref, new))
        a = [SEL[sel](r) for r in perturbed["haiku_pass1_only"][sid]]
        b = [SEL[sel](r) for r in perturbed["haiku_pass2_only"][sid]]
        table.append(_delta_row(vid, "haiku_realisation_swap:pass1_only_vs_pass2_only", a, b))
    return table


def _delta_row(vid: str, kind: str, ref: list[set[str]], new: list[set[str]]) -> dict[str, Any]:
    n = len(ref)
    return {
        "view": vid,
        "comparison": kind,
        "n_items": n,
        "items_identical": sum(a == b for a, b in zip(ref, new, strict=True)),
        "items_changed": sum(a != b for a, b in zip(ref, new, strict=True)),
        "mean_jaccard": round(mean(jac(a, b) for a, b in zip(ref, new, strict=True)), 4),
        "tags_added": sum(len(b - a) for a, b in zip(ref, new, strict=True)),
        "tags_removed": sum(len(a - b) for a, b in zip(ref, new, strict=True)),
        "tags_in_first": sum(map(len, ref)),
        "tags_in_second": sum(map(len, new)),
    }


# ---------------------------------------------------------------------------- complementarity


def per_subject(rows: list[Rec], tax: Taxonomy) -> list[dict[str, Any]]:
    out = []
    applicable: dict[str, list[Rec]] = defaultdict(list)
    for r in rows:
        for s in r["jev_subject_states"]:
            applicable[s].append(r)
    for sid in sorted(tax.subject_ids):
        c: Counter[str] = Counter()
        n_app = len(applicable[sid])
        for r in rows:
            h1 = sid in r["haiku_pass1_tags"] and r["haiku_pass1_status"] == "classified"
            h2 = sid in r["haiku_pass2_tags"] and r["haiku_pass2_status"] == "classified"
            st = r["jev_subject_states"].get(sid, {}).get("state")
            jp = st == "positive"
            hu = h1 or h2
            c["haiku_pass1_positives"] += h1
            c["haiku_pass2_positives"] += h2
            c["haiku_interpass_overlap"] += h1 and h2
            c["haiku_union_positives"] += hu
            c["jev_positives"] += jp
            c["haiku_jev_overlap"] += hu and jp
            c["haiku_only"] += hu and not jp
            c["jev_only"] += jp and not hu
            c["explicit_jev_negatives"] += st == "explicit_negative"
            c["explicit_jev_negatives_subdomain_level"] += (
                st == "explicit_negative" and r["jev_subject_states"][sid]["level"] == "subdomain"
            )
            c["unassessed_by_jev"] += st == "not_evaluated_or_abstained"
            c["haiku_stable_jev_positive"] += h1 and h2 and jp
            c["haiku_stable_jev_explicit_negative"] += h1 and h2 and st == "explicit_negative"
            c["haiku_stable_jev_unassessed"] += h1 and h2 and st == "not_evaluated_or_abstained"
            c["haiku_single_pass_jev_positive"] += (h1 != h2) and jp
            c["haiku_single_pass_jev_explicit_negative"] += (h1 != h2) and st == "explicit_negative"
            c["haiku_single_pass_jev_unassessed"] += (
                h1 != h2
            ) and st == "not_evaluated_or_abstained"
            c["haiku_only_domain_noul_ge_0.70"] += (
                hu
                and not jp
                and (r["jev_v3_evidence"].get("domain_noul", {}).get(dom(sid), 0) >= 0.70)
            )
        out.append({"subject_id": sid, "domain": dom(sid), "applicable_items": n_app, **dict(c)})
    keys = list(out[0])
    return [{k: row.get(k, 0) for k in keys} for row in out]


def cell_agreement(rows: list[Rec]) -> dict[str, Any]:
    """Cohen's kappa over every (item, applicable subject) cell: agreement, not accuracy."""
    cells: list[tuple[bool, bool, bool, str]] = []
    for r in rows:
        h1 = set(r["haiku_pass1_tags"]) if r["haiku_pass1_status"] == "classified" else set()
        h2 = set(r["haiku_pass2_tags"]) if r["haiku_pass2_status"] == "classified" else set()
        jp = set(r["jev_v3_tags"]) if r["jev_v3_status"] == "classified" else set()
        for s in r["jev_subject_states"]:
            cells.append((s in h1, s in h2, s in jp, r["jev_subject_states"][s]["state"]))

    def kappa(a: list[bool], b: list[bool]) -> dict[str, Any]:
        n = len(a)
        tp = sum(x and y for x, y in zip(a, b, strict=True))
        tn = sum((not x) and (not y) for x, y in zip(a, b, strict=True))
        po = (tp + tn) / n
        pa, pb = sum(a) / n, sum(b) / n
        pe = pa * pb + (1 - pa) * (1 - pb)
        return {
            "cells": n,
            "both_positive": tp,
            "a_only": sum(x and not y for x, y in zip(a, b, strict=True)),
            "b_only": sum(y and not x for x, y in zip(a, b, strict=True)),
            "both_negative_or_absent": tn,
            "observed_agreement": round(po, 4),
            "cohen_kappa": round((po - pe) / (1 - pe), 4) if pe < 1 else None,
        }

    b1 = [c[0] for c in cells]
    b2 = [c[1] for c in cells]
    bj = [c[2] for c in cells]
    bu = [c[0] or c[1] for c in cells]
    bi = [c[0] and c[1] for c in cells]
    # dose-response of Jev support against Haiku support (conditional positive rates)
    n_h = [c[0] + c[1] for c in cells]
    dose = {}
    for k in (0, 1, 2):
        sel = [c for c, n in zip(cells, n_h, strict=True) if n == k]
        dose[f"haiku_positive_in_{k}_of_2_passes"] = {
            "cells": len(sel),
            "jev_positive": sum(c[2] for c in sel),
            "jev_positive_rate": round(sum(c[2] for c in sel) / len(sel), 4) if sel else None,
            "jev_explicit_negative": sum(c[3] == "explicit_negative" for c in sel),
            "jev_unassessed": sum(c[3] == "not_evaluated_or_abstained" for c in sel),
        }
    return {
        "unit": "(content_key, subject applicable to the target language) cells",
        "haiku_pass1_vs_pass2": kappa(b1, b2),
        "haiku_union_vs_jev": kappa(bu, bj),
        "haiku_pass1_vs_jev": kappa(b1, bj),
        "haiku_pass2_vs_jev": kappa(b2, bj),
        "haiku_intersection_vs_jev": kappa(bi, bj),
        "jev_positive_rate_by_haiku_support": dose,
        "caveat": "kappa over mostly-absent cells is dominated by prevalence; agreement only",
    }


def disagreement_rows(rows: list[Rec]) -> list[dict[str, Any]]:
    out = []
    for r in rows:
        h1 = {t["subject_id"]: t for t in r["haiku_pass1"]["all_tags"]}
        h2 = {t["subject_id"]: t for t in r["haiku_pass2"]["all_tags"]}
        jp = set(r["jev_v3_tags"]) if r["jev_v3_status"] == "classified" else set()
        for s in sorted(set(h1) | set(h2) | jp):
            if s in h1 and s in h2 and s in jp:
                continue
            o = M.to_obs(r)
            ev = h1.get(s) or h2.get(s) or {}
            st = r["jev_subject_states"].get(
                s,
                {
                    "state": "not_applicable",
                    "level": None,
                    "detail": "subject_not_applicable_to_target_language",
                    "noul": None,
                },
            )
            out.append(
                {
                    "content_key": r["content_key"],
                    "item_id": r["item_id"],
                    "direction": r["direction"],
                    "subject_id": s,
                    "haiku_pass1": s in h1,
                    "haiku_pass2": s in h2,
                    "jev_positive": s in jp,
                    "jev_state": st["state"],
                    "jev_state_level": st["level"],
                    "jev_state_detail": st["detail"],
                    "jev_noul": st["noul"],
                    "jev_item_status": r["jev_v3_status"],
                    "s4_tier": S.tier_of(o, s),
                    "haiku_evidence_role": ev.get("evidence_role"),
                    "haiku_evidence_strength": ev.get("evidence_strength"),
                    "haiku_evidence_text": ev.get("evidence_text"),
                    "prompt": r["prompt"],
                    "target_reference": r["target_reference"],
                }
            )
    return out


def transitions(rows: list[Rec]) -> list[dict[str, Any]]:
    def tr(name: str, a: Callable[[Rec], str], b: Callable[[Rec], str]) -> list[dict[str, Any]]:
        c = Counter((a(r), b(r)) for r in rows)
        return [
            {"pair": name, "from": x, "to": y, "count": n, "of": len(rows)}
            for (x, y), n in sorted(c.items())
        ]

    def haiku_any(r: Rec) -> str:
        s = {r["haiku_pass1_status"], r["haiku_pass2_status"]}
        return (
            "classified_both"
            if s == {"classified"}
            else ("classified_one" if "classified" in s else "classified_none")
        )

    return (
        tr(
            "haiku_pass1->haiku_pass2",
            lambda r: r["haiku_pass1_status"],
            lambda r: r["haiku_pass2_status"],
        )
        + tr("haiku_pass1->jev_v3", lambda r: r["haiku_pass1_status"], lambda r: r["jev_v3_status"])
        + tr("haiku_pass2->jev_v3", lambda r: r["haiku_pass2_status"], lambda r: r["jev_v3_status"])
        + tr("haiku_classified_passes->jev_v3", haiku_any, lambda r: r["jev_v3_status"])
    )


# ------------------------------------------------------------------------------------- routing


def _wilson(k: int, n: int) -> list[float | None]:
    if n == 0:
        return [None, None]
    z, p = 1.96, k / n
    d = 1 + z * z / n
    c = p + z * z / (2 * n)
    m = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n))
    return [round((c - m) / d, 3), round((c + m) / d, 3)]


def severity(r: Rec) -> str:
    h = {
        "pass1": (r["haiku_pass1_status"], set(r["haiku_pass1_tags"])),
        "pass2": (r["haiku_pass2_status"], set(r["haiku_pass2_tags"])),
    }
    js, jt = r["jev_v3_status"], set(r["jev_v3_tags"])
    haiku_classified = all(v[0] == "classified" for v in h.values())
    if js != "classified" or not haiku_classified:
        anyh = any(v[0] == "classified" for v in h.values())
        if js != "classified" and anyh:
            return "S3_status_conflict_jev_not_classified"
        if js == "classified" and not haiku_classified:
            return "S3_status_conflict_haiku_not_classified"
        return "S0_both_abstain_or_unclassified"
    hu = h["pass1"][1] | h["pass2"][1]
    if not (hu & jt):
        return "S2_no_shared_tag"
    if hu == jt and h["pass1"][1] == h["pass2"][1]:
        return "S0_exact_agreement"
    return "S1_partial_overlap"


def routing_eval(rows: list[Rec], per_item_nano: list[int]) -> dict[str, Any]:
    sev_order = [
        "S0_exact_agreement",
        "S0_both_abstain_or_unclassified",
        "S1_partial_overlap",
        "S2_no_shared_tag",
        "S3_status_conflict_haiku_not_classified",
        "S3_status_conflict_jev_not_classified",
    ]
    sevs = [severity(r) for r in rows]
    disagree = [s not in ("S0_exact_agreement", "S0_both_abstain_or_unclassified") for s in sevs]
    severe = [
        s
        in (
            "S2_no_shared_tag",
            "S3_status_conflict_haiku_not_classified",
            "S3_status_conflict_jev_not_classified",
        )
        for s in sevs
    ]
    sel = [bool(r["routing_selected_for_review"]) for r in rows]
    out: dict[str, Any] = {"n": len(rows), "routed_selected_for_review": sum(sel)}
    for name, flags in (("any_disagreement", disagree), ("severe_conflict", severe)):
        tot = sum(flags)
        found = sum(f for f, s in zip(flags, sel, strict=True) if s)
        out[name] = {
            "total_in_census": tot,
            "found_by_routed_subset": found,
            "missed_in_unrouted": tot - found,
            "recall_of_routing": round(found / tot, 3) if tot else None,
            "rate_in_routed": [found, sum(sel), round(found / sum(sel), 3) if sum(sel) else None],
            "rate_in_unrouted": [
                tot - found,
                len(rows) - sum(sel),
                round((tot - found) / (len(rows) - sum(sel)), 3) if len(rows) > sum(sel) else None,
            ],
        }
    tiers: dict[str, Any] = {}
    for tier in ("hard", "soft", "low_risk"):
        idx = [i for i, r in enumerate(rows) if r["routing_risk_level"] == tier]
        k = sum(disagree[i] for i in idx)
        ks = sum(severe[i] for i in idx)
        tiers[tier] = {
            "n": len(idx),
            "any_disagreement": [
                k,
                len(idx),
                round(k / len(idx), 3) if idx else None,
                _wilson(k, len(idx)),
            ],
            "severe_conflict": [
                ks,
                len(idx),
                round(ks / len(idx), 3) if idx else None,
                _wilson(ks, len(idx)),
            ],
            "severity_counts": dict(Counter(sevs[i] for i in idx)),
        }
    out["by_tier"] = tiers
    # random controls vs unselected low-risk items (Horvitz-Thompson from recorded probabilities)
    low = [i for i, r in enumerate(rows) if r["routing_risk_level"] == "low_risk"]
    ctl = [i for i in low if sel[i]]
    unsel = [i for i in low if not sel[i]]
    ht_any = sum(disagree[i] / rows[i]["routing_inclusion_probability"] for i in ctl)
    ht_sev = sum(severe[i] / rows[i]["routing_inclusion_probability"] for i in ctl)
    out["random_controls"] = {
        "low_risk_items": len(low),
        "controls_selected": len(ctl),
        "disagreements_among_controls": sum(disagree[i] for i in ctl),
        "severe_among_controls": sum(severe[i] for i in ctl),
        "disagreements_among_unselected_low_risk_actual": sum(disagree[i] for i in unsel),
        "severe_among_unselected_low_risk_actual": sum(severe[i] for i in unsel),
        "n_unselected_low_risk": len(unsel),
        "horvitz_thompson_estimate_of_low_risk_disagreements": round(ht_any, 2),
        "horvitz_thompson_estimate_of_low_risk_severe": round(ht_sev, 2),
        "actual_low_risk_disagreements_census": sum(disagree[i] for i in low),
        "actual_low_risk_severe_census": sum(severe[i] for i in low),
        "note": "controls were drawn with the recorded stratum inclusion probabilities; the "
        "census shows how many disagreements the sample would have missed",
    }
    sel_cost = sum(c for c, s in zip(per_item_nano, sel, strict=True) if s)
    mean_new = mean(c for c in per_item_nano if c > 0)
    out["cost"] = {
        "jev_classifications_census": len(rows),
        "jev_classifications_if_routed": sum(sel),
        "classifications_saved": len(rows) - sum(sel),
        "fraction_saved": round(1 - sum(sel) / len(rows), 3),
        "observed_new_spend_usd_routed_subset": round(sel_cost / 1e9, 6),
        "observed_new_spend_usd_census": round(sum(per_item_nano) / 1e9, 6),
        "mean_observed_usd_per_newly_classified_item": round(mean_new / 1e9, 6),
        "equivalent_routed_cost_at_mean_usd": round(sum(sel) * mean_new / 1e9, 6),
    }
    out["severity_distribution_all"] = {k: dict(Counter(sevs)).get(k, 0) for k in sev_order}
    return out


# ------------------------------------------------------------------------------------- cost


def cost_table(rows: list[Rec], outs: dict[str, list[Rec]]) -> list[dict[str, Any]]:
    n = len(rows)
    by_item = {r["content_key"]: r for r in rows}

    def jev_stats(keys: list[str]) -> dict[str, Any]:
        sel = [by_item[k] for k in keys]
        return {
            "jev_classifications_required": len(sel),
            "jev_cache_reuse_items": sum(r["jev_cache_hit"] for r in sel),
            "jev_new_requests": sum(r["jev_new_request_count"] for r in sel),
            "observed_new_jev_usd": round(
                sum(r["jev_observed_cost_nano_usd"] for r in sel) / 1e9, 6
            ),
        }

    def review_items(sid: str) -> int:
        return sum(
            bool(r["provisional_tags"] or r["disputed_tags"] or r["unresolved_tags"])
            for r in outs[sid]
        )

    all_keys = [r["content_key"] for r in rows]
    routed = [r["content_key"] for r in rows if r["routing_selected_for_review"]]
    fb = [
        r["content_key"]
        for r in rows
        if not (r["jev_v3_status"] == "classified" and r["jev_v3_tags"])
    ]
    spec: list[tuple[str, int, list[str], str, int]] = [
        ("S0a_haiku_pass1", n, [], "one Haiku pass", 0),
        ("S0b_haiku_pass2", n, [], "one Haiku pass", 0),
        ("S0c_jev_v3", 0, all_keys, "Jev census", 0),
        ("S1", 2 * n, [], "two Haiku passes", review_items("S1")),
        ("S2", 2 * n, [], "two Haiku passes", 0),
        ("S3", 2 * n, all_keys, "two Haiku passes + Jev census", review_items("S3")),
        ("S4", 2 * n, all_keys, "two Haiku passes + Jev census", review_items("S4")),
        (
            "S5a/b/c",
            2 * len(fb),
            all_keys,
            f"Jev census; Haiku only on {len(fb)} fallback items",
            review_items("S5c"),
        ),
        (
            "S6",
            2 * n,
            routed,
            f"two Haiku passes (needed to route) + Jev on {len(routed)} routed items",
            review_items("S6"),
        ),
        ("S7", 2 * n, all_keys, "S4 + offline compatibility review", review_items("S7")),
    ]
    out = []
    for sid, hp, keys, note, rev in spec:
        j = jev_stats(keys)
        out.append(
            {
                "strategy": sid,
                "haiku_item_passes_required": hp,
                **j,
                "relative_workload_units_item_passes_plus_jev_classifications": hp
                + j["jev_classifications_required"],
                "items_needing_sonnet_or_human_review_proxy": rev,
                "haiku_dollar_cost": "not_estimated (subscription harness, no reliable billing)",
                "note": note,
            }
        )
    return out
