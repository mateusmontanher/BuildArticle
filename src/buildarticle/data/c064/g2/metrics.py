"""Pilot metrics (stdlib only, no package imports so the same file runs inside the review bundle).

Conventions (stated once, used everywhere):
- A unit is *valid* when its final output passed deterministic validation (status ``classified`` or ``none``).
  Invalid or missing outputs are never counted as empty sets.
- ``Jaccard(A, B) = |A n B| / |A u B|``; two valid empty sets (both ``none``) have Jaccard 1.0 by convention.
  Every agreement statistic is reported both including and excluding jointly empty pairs.
- Percentiles use linear interpolation between order statistics (the common "type 7" definition).
- Every ratio is reported with its integer numerator and denominator.
"""

from collections import defaultdict
from collections.abc import Callable, Sequence
from typing import Any

GROUPS: dict[str, Callable[[dict[str, Any]], bool]] = {
    "slam_es": lambda u: u["kind"] == "real" and u["dataset"] == "slam",
    "staple_en": lambda u: u["kind"] == "real" and u["dataset"] == "staple",
    "combined_real": lambda u: u["kind"] == "real",
    "diagnostic_es": lambda u: u["kind"] == "diagnostic" and u["language"] == "es",
    "diagnostic_en": lambda u: u["kind"] == "diagnostic" and u["language"] == "en",
    "diagnostic_all": lambda u: u["kind"] == "diagnostic",
}
SHARED_STATUSES = ("shared_equivalent", "shared_with_defined_limitations")
VALID_OUTCOMES = ("classified", "none")


def ratio(num: int, den: int) -> dict[str, Any]:
    return {"numerator": num, "denominator": den, "value": (num / den) if den else None}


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


def _sets(data: dict[str, Any], uid: str) -> tuple[frozenset[str] | None, frozenset[str] | None]:
    out = []
    for p in ("1", "2"):
        r = data["passes"][p].get(uid)
        out.append(
            frozenset(r["subjects"]) if r and r["valid"] and r["subjects"] is not None else None
        )
    return out[0], out[1]


def _rnd(x: float | None) -> float | None:
    return None if x is None else round(x, 6)


def agreement_by_group(data: dict[str, Any]) -> list[dict[str, Any]]:
    rows = []
    for g, pred in GROUPS.items():
        us = [uid for uid, u in data["units"].items() if pred(u)]
        paired: list[tuple[str, frozenset[str], frozenset[str]]] = []
        for uid in us:
            a, b = _sets(data, uid)
            if a is not None and b is not None:
                paired.append((uid, a, b))
        n = len(paired)
        both_empty = sum(1 for _, a, b in paired if not a and not b)
        exact = sum(1 for _, a, b in paired if a == b)
        exact_nonempty = sum(1 for _, a, b in paired if a == b and (a or b))
        js = [jaccard(a, b) for _, a, b in paired]
        js_ne = [jaccard(a, b) for _, a, b in paired if a or b]
        st_agree = sum(
            1
            for uid in us
            if data["passes"]["1"][uid]["outcome"] == data["passes"]["2"][uid]["outcome"]
        )
        v1 = sum(1 for uid in us if data["initial_valid"]["1"][uid])
        v2 = sum(1 for uid in us if data["initial_valid"]["2"][uid])
        p1 = sum(1 for uid in us if data["passes"]["1"][uid]["valid"])
        p2 = sum(1 for uid in us if data["passes"]["2"][uid]["valid"])
        r1 = sum(1 for uid in us if data["passes"]["1"][uid]["attempt"])
        r2 = sum(1 for uid in us if data["passes"]["2"][uid]["attempt"])
        rows.append(
            {
                "group": g,
                "prompts": len(us),
                "valid_paired_outputs": n,
                "jointly_empty_pairs": both_empty,
                "exact_agreement_incl_empty": ratio(exact, n),
                "exact_agreement_excl_empty": ratio(exact_nonempty, n - both_empty),
                "mean_jaccard_incl_empty": _rnd(mean(js)),
                "median_jaccard_incl_empty": _rnd(median(js)),
                "mean_jaccard_excl_empty": _rnd(mean(js_ne)),
                "median_jaccard_excl_empty": _rnd(median(js_ne)),
                "status_agreement": ratio(st_agree, len(us)),
                "first_pass_structural_validity_pass1": ratio(v1, len(us)),
                "first_pass_structural_validity_pass2": ratio(v2, len(us)),
                "post_retry_structural_validity_pass1": ratio(p1, len(us)),
                "post_retry_structural_validity_pass2": ratio(p2, len(us)),
                "retried_units_pass1": r1,
                "retried_units_pass2": r2,
            }
        )
    return rows


def agreement_by_subject(data: dict[str, Any]) -> list[dict[str, Any]]:
    rows = []
    for g in ("slam_es", "staple_en", "combined_real"):
        us = [uid for uid, u in data["units"].items() if GROUPS[g](u)]
        pairs: list[tuple[frozenset[str], frozenset[str]]] = []
        for uid in us:
            a, b = _sets(data, uid)
            if a is not None and b is not None:
                pairs.append((a, b))
        n = len(pairs)
        for sid in sorted(data["taxonomy_status"]):
            both = sum(1 for a, b in pairs if sid in a and sid in b)
            o1 = sum(1 for a, b in pairs if sid in a and sid not in b)
            o2 = sum(1 for a, b in pairs if sid not in a and sid in b)
            neither = n - both - o1 - o2
            rows.append(
                {
                    "group": g,
                    "subject_id": sid,
                    "paired_prompts": n,
                    "both_present": both,
                    "only_pass1": o1,
                    "only_pass2": o2,
                    "neither": neither,
                    "presence_agreement": ratio(both + neither, n),
                    "positive_agreement": ratio(both, both + o1 + o2),
                }
            )
    return rows


def coverage(data: dict[str, Any]) -> list[dict[str, Any]]:
    rows = []
    for g, pred in GROUPS.items():
        us = [uid for uid, u in data["units"].items() if pred(u)]
        for p in ("1", "2"):
            recs = [data["passes"][p][uid] for uid in us]
            classified = sum(1 for r in recs if r["outcome"] == "classified")
            none = sum(1 for r in recs if r["outcome"] == "none")
            invalid = sum(1 for r in recs if r["outcome"] in ("invalid_schema", "invalid_evidence"))
            missing = sum(
                1
                for r in recs
                if r["outcome"] in ("missing_input", "unsupported_language", "execution_failure")
            )
            valid = classified + none
            shared = sum(
                1
                for r in recs
                if r["valid"]
                and any(data["taxonomy_status"][s] in SHARED_STATUSES for s in r["subjects"])
            )
            rows.append(
                {
                    "group": g,
                    "pass": p,
                    "prompts": len(us),
                    "classified_count": classified,
                    "valid_none_count": none,
                    "invalid_count": invalid,
                    "missing_count": missing,
                    "coverage_rate_structural": ratio(valid, len(us)),
                    "linguistic_annotation_coverage": ratio(classified, valid),
                    "shared_subject_coverage": ratio(shared, valid),
                }
            )
    return rows


def label_density(data: dict[str, Any]) -> list[dict[str, Any]]:
    rows = []
    for g, pred in GROUPS.items():
        us = [uid for uid, u in data["units"].items() if pred(u)]
        for p in ("1", "2"):
            counts = sorted(
                len(data["passes"][p][uid]["subjects"])
                for uid in us
                if data["passes"][p][uid]["valid"]
            )
            rows.append(
                {
                    "group": g,
                    "pass": p,
                    "valid_prompts": len(counts),
                    "mean_subjects_per_prompt": _rnd(mean(counts)),
                    "median": _rnd(median(counts)),
                    "minimum": counts[0] if counts else None,
                    "maximum": counts[-1] if counts else None,
                    "p25": _rnd(percentile(counts, 0.25)),
                    "p75": _rnd(percentile(counts, 0.75)),
                    "p90": _rnd(percentile(counts, 0.90)),
                    "distribution": dict(sorted((str(k), counts.count(k)) for k in set(counts))),
                }
            )
    return rows


def subject_frequencies(data: dict[str, Any]) -> list[dict[str, Any]]:
    def cnt(sid: str, dataset: str, p: str) -> int:
        return sum(
            1
            for uid, u in data["units"].items()
            if u["kind"] == "real"
            and u["dataset"] == dataset
            and data["passes"][p][uid]["valid"]
            and sid in data["passes"][p][uid]["subjects"]
        )

    rows = []
    for sid in sorted(data["taxonomy_status"]):
        es1, es2, en1, en2 = (
            cnt(sid, "slam", "1"),
            cnt(sid, "slam", "2"),
            cnt(sid, "staple", "1"),
            cnt(sid, "staple", "2"),
        )
        in_slam, in_staple = (es1 + es2) > 0, (en1 + en2) > 0
        if in_slam and in_staple:
            where = "both_datasets"
        elif in_slam:
            where = "slam_only"
        elif in_staple:
            where = "staple_only"
        else:
            where = "not_observed_in_pilot"
        rows.append(
            {
                "subject_id": sid,
                "spanish_pass_1_count": es1,
                "spanish_pass_2_count": es2,
                "english_pass_1_count": en1,
                "english_pass_2_count": en2,
                "combined_count": es1 + es2 + en1 + en2,
                "equivalence_status": data["taxonomy_status"][sid],
                "applicable_languages": "+".join(data["subject_languages"][sid]),
                "observed_in": where,
                "spanish_prevalence_pass1": ratio(es1, _n_valid(data, "slam", "1")),
                "english_prevalence_pass1": ratio(en1, _n_valid(data, "staple", "1")),
            }
        )
    return rows


def _n_valid(data: dict[str, Any], dataset: str, p: str) -> int:
    return sum(
        1
        for uid, u in data["units"].items()
        if u["kind"] == "real" and u["dataset"] == dataset and data["passes"][p][uid]["valid"]
    )


def evidence_integrity(data: dict[str, Any]) -> list[dict[str, Any]]:
    rows = []
    for g in ("slam_es", "staple_en", "combined_real", "diagnostic_all"):
        us = [uid for uid, u in data["units"].items() if GROUPS[g](u)]
        for p in ("1", "2"):
            ok = bad = amb = n_items = 0
            for uid in us:
                r = data["passes"][p][uid]
                if not r["valid"]:
                    bad += r["invalid_evidence_strings"]
                    continue
                plen = data["units"][uid]["prompt_length"]
                for e in r["evidence"]:
                    n_items += 1
                    consistent = (
                        0 <= e["start"] < e["end"] <= plen
                        and e["end"] - e["start"] == e["text_length"]
                    )
                    ok += consistent
                    bad += not consistent
                    amb += e["occurrences_in_prompt"] > 1
            rows.append(
                {
                    "group": g,
                    "pass": p,
                    "valid_evidence_count": ok,
                    "invalid_evidence_count": bad,
                    "evidence_span_consistency": ratio(ok, n_items),
                    "evidence_items_with_repeated_text_in_prompt": amb,
                    "units_with_invalid_evidence_final": sum(
                        1 for uid in us if data["passes"][p][uid]["outcome"] == "invalid_evidence"
                    ),
                    "units_with_invalid_evidence_first_attempt": sum(
                        1 for uid in us if data["initial_outcome"][p][uid] == "invalid_evidence"
                    ),
                }
            )
    return rows


def provisional_reference_comparison(data: dict[str, Any]) -> list[dict[str, Any]]:
    """Agreement with the blinded AI-assisted provisional reference. Not validated linguistic accuracy."""
    rows = []
    ref = {uid: r for uid, r in data["reference"].items() if r["valid"]}
    for variant in ("all_reference_labels", "confident_reference_labels_only"):
        for g in ("slam_es", "staple_en", "combined_real"):
            for p in ("1", "2", "pooled"):
                tp = fp = fn = exact = n = 0
                per: dict[str, list[int]] = defaultdict(lambda: [0, 0, 0])
                for uid, r in ref.items():
                    if not GROUPS[g](data["units"][uid]):
                        continue
                    refset = {
                        s["subject_id"]
                        for s in r["subjects"]
                        if variant == "all_reference_labels" or s["certainty"] == "confident"
                    }
                    uncertain = {
                        s["subject_id"] for s in r["subjects"] if s["certainty"] != "confident"
                    }
                    for pp in ("1", "2") if p == "pooled" else (p,):
                        rec = data["passes"][pp][uid]
                        if not rec["valid"]:
                            continue
                        pred = set(rec["subjects"])
                        if variant != "all_reference_labels":
                            pred -= uncertain  # labels the reference itself doubts are ignored on both sides
                        n += 1
                        exact += pred == refset
                        tp += len(pred & refset)
                        fp += len(pred - refset)
                        fn += len(refset - pred)
                        for s in pred & refset:
                            per[s][0] += 1
                        for s in pred - refset:
                            per[s][1] += 1
                        for s in refset - pred:
                            per[s][2] += 1
                p_micro = tp / (tp + fp) if tp + fp else None
                r_micro = tp / (tp + fn) if tp + fn else None
                f_micro = (2 * tp / (2 * tp + fp + fn)) if (2 * tp + fp + fn) else None
                macro_f = []
                macro_p = []
                macro_r = []
                for _s, (a, b, c) in per.items():
                    macro_f.append(2 * a / (2 * a + b + c) if (2 * a + b + c) else 0.0)
                    macro_p.append(a / (a + b) if a + b else 0.0)
                    macro_r.append(a / (a + c) if a + c else 0.0)
                rows.append(
                    {
                        "variant": variant,
                        "group": g,
                        "pass": p,
                        "prompt_outputs_compared": n,
                        "exact_set_match": ratio(exact, n),
                        "tp": tp,
                        "fp": fp,
                        "fn": fn,
                        "micro_precision": _rnd(p_micro),
                        "micro_recall": _rnd(r_micro),
                        "micro_f1": _rnd(f_micro),
                        "macro_precision": _rnd(mean(macro_p)),
                        "macro_recall": _rnd(mean(macro_r)),
                        "macro_f1": _rnd(mean(macro_f)),
                        "subjects_in_macro": len(per),
                    }
                )
    return rows


def disputed_labels(data: dict[str, Any]) -> list[dict[str, Any]]:
    rows = []
    for uid, r in sorted(data["reference"].items()):
        if not r["valid"]:
            rows.append(
                {
                    "pilot_id": uid,
                    "dataset": data["units"][uid]["dataset"],
                    "subject_id": "",
                    "dispute": "reference_annotation_invalid",
                    "reference_label": "",
                    "reference_certainty": "",
                    "pass1": "",
                    "pass2": "",
                }
            )
            continue
        refmap = {s["subject_id"]: s["certainty"] for s in r["subjects"]}
        s1 = data["passes"]["1"][uid]["subjects"] if data["passes"]["1"][uid]["valid"] else None
        s2 = data["passes"]["2"][uid]["subjects"] if data["passes"]["2"][uid]["valid"] else None
        for sid in sorted({*refmap, *(s1 or []), *(s2 or [])}):
            in1 = None if s1 is None else sid in s1
            in2 = None if s2 is None else sid in s2
            inref = sid in refmap
            if (in1 == inref and in2 == inref and refmap.get(sid, "confident") == "confident") or (
                in1 is None and in2 is None
            ):
                continue
            kind = (
                "uncertain_reference_label"
                if inref and refmap[sid] != "confident"
                else "model_extra_vs_reference"
                if not inref
                else "model_missing_vs_reference"
                if not (in1 and in2)
                else "passes_disagree"
            )
            if in1 != in2 and kind != "uncertain_reference_label":
                kind = "passes_disagree_" + kind
            rows.append(
                {
                    "pilot_id": uid,
                    "dataset": data["units"][uid]["dataset"],
                    "subject_id": sid,
                    "dispute": kind,
                    "reference_label": inref,
                    "reference_certainty": refmap.get(sid, ""),
                    "pass1": "" if in1 is None else in1,
                    "pass2": "" if in2 is None else in2,
                }
            )
    return rows


def bilingual_diagnostics(data: dict[str, Any]) -> list[dict[str, Any]]:
    rows = []
    exp = data["diagnostics_expected"]
    pairs = sorted({e["pair_id"] for e in exp.values()})
    for pair in pairs:
        row: dict[str, Any] = {"pair_id": pair}
        for lang in ("es", "en"):
            uid = f"{pair}-{lang}"
            e = exp[uid]
            for p in ("1", "2"):
                r = data["passes"][p][uid]
                row[f"{lang}_predictions_pass_{p}"] = (
                    sorted(r["subjects"]) if r["valid"] else r["outcome"]
                )
            row[f"{lang}_expected_core"] = e["core"]
            row[f"{lang}_expected_absent"] = e["absent"]
            for p in ("1", "2"):
                r = data["passes"][p][uid]
                pred = set(r["subjects"]) if r["valid"] else set()
                row[f"{lang}_core_missed_pass_{p}"] = (
                    sorted(set(e["core"]) - pred) if r["valid"] else "n/a"
                )
                row[f"{lang}_forbidden_assigned_pass_{p}"] = (
                    sorted(set(e["absent"]) & pred) if r["valid"] else "n/a"
                )
        shared_expected = sorted(set(exp[f"{pair}-es"]["core"]) & set(exp[f"{pair}-en"]["core"]))
        row["expected_shared_concepts"] = shared_expected
        for p in ("1", "2"):
            es = data["passes"][p][f"{pair}-es"]
            en = data["passes"][p][f"{pair}-en"]
            both = (
                sorted(set(es["subjects"]) & set(en["subjects"]))
                if es["valid"] and en["valid"]
                else "n/a"
            )
            row[f"observed_shared_pass_{p}"] = both
            row[f"expected_shared_recovered_pass_{p}"] = (
                sorted(set(shared_expected) & set(both)) if both != "n/a" else "n/a"
            )
        rows.append(row)
    return rows


def diagnostic_summary(data: dict[str, Any]) -> dict[str, Any]:
    exp = data["diagnostics_expected"]
    out: dict[str, Any] = {}
    for p in ("1", "2"):
        core = hit = forb = forb_total = 0
        sh_exp = sh_hit = 0
        for uid, e in exp.items():
            r = data["passes"][p][uid]
            if not r["valid"]:
                continue
            pred = set(r["subjects"])
            core += len(e["core"])
            hit += len(set(e["core"]) & pred)
            forb_total += len(e["absent"])
            forb += len(set(e["absent"]) & pred)
        for pair in {e["pair_id"] for e in exp.values()}:
            es, en = data["passes"][p][f"{pair}-es"], data["passes"][p][f"{pair}-en"]
            if not (es["valid"] and en["valid"]):
                continue
            shared = set(exp[f"{pair}-es"]["core"]) & set(exp[f"{pair}-en"]["core"])
            sh_exp += len(shared)
            sh_hit += len(shared & set(es["subjects"]) & set(en["subjects"]))
        out[f"pass_{p}"] = {
            "expected_core_recovered": ratio(hit, core),
            "forbidden_subjects_assigned": ratio(forb, forb_total),
            "expected_shared_concepts_recovered_in_both_languages": ratio(sh_hit, sh_exp),
        }
    return out


def compute_all(data: dict[str, Any]) -> dict[str, Any]:
    return {
        "agreement_by_language": agreement_by_group(data),
        "agreement_by_subject": agreement_by_subject(data),
        "coverage": coverage(data),
        "label_density": label_density(data),
        "subject_frequencies": subject_frequencies(data),
        "evidence_integrity": evidence_integrity(data),
        "bilingual_diagnostics": bilingual_diagnostics(data),
        "diagnostic_summary": diagnostic_summary(data),
        "provisional_reference_comparison": provisional_reference_comparison(data),
        "disputed_labels": disputed_labels(data),
    }
