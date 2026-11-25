"""G5.1 comparison of the frozen blinded review with the effective production annotation, plus divergence typing.

Divergences are typed in two layers:

1. deterministic typing (always): reviewer-flagged ambiguity, potential production inclusion, potential production
   omission, evidence-span defect without subject-set disagreement, language-applicability violation;
2. executor adjudication (restricted file ``restricted/adjudication.json``, AI-assisted, not human gold): one of
   ADJUDICATION_CATEGORIES per divergence that was adjudicated. Unadjudicated divergences stay ``unresolved``.

Production annotations are never modified; proposed corrections go to a separate artefact.
"""

from collections import Counter
from typing import Any

from buildarticle.data.c064.g5 import common as c
from buildarticle.data.c064.g5 import metrics as m
from buildarticle.data.c064.g5.dataset import Data

ADJUDICATION_CATEGORIES = (
    "production_false_inclusion",
    "production_omission",
    "reviewer_error",
    "taxonomy_ambiguity",
    "insufficient_evidence",
    "evidence_span_defect_only",
    "language_applicability_violation",
    "evidence_consistent_false_alarm",
    "unresolved",
)
ADJ_PATH = c.RESTRICTED / "adjudication.json"


def build_pairs(d: Data, results: dict[str, Any]) -> list[dict[str, Any]]:
    pairs = []
    for rq, r in sorted(results.items()):
        phase, key = rq.split(":", 1)
        if r["status"] != "VALID":
            continue
        rec = r["record"]
        pairs.append(
            {
                "request": rq,
                "phase": phase,
                "prompt_key": key,
                "membership": r["membership"],
                "production": sorted(d.ann[phase].subjects[key]),
                "reviewer": rec["subjects"],
                "ambiguous": rec["ambiguous"],
                "production_evidence": {s: [e.get("text", "") for e in v] for s, v in d.ann[phase].evidence[key].items()},
                "reviewer_evidence": rec["subject_evidence"],
                "uncertainty": rec["uncertainty"],
            }
        )
    return m.pair_rows(pairs)


def divergences(d: Data, rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    out = []
    for r in rows:
        lang = c.LANG[r["phase"]]
        for s in r["production_only"] + r["reviewer_only"]:
            side = "production_only" if s in r["production_only"] else "reviewer_only"
            if not d.tax.is_applicable(s, lang):
                det = "language_applicability_violation"
            elif s in r["ambiguous"]:
                det = "reviewer_flagged_ambiguity"
            elif side == "production_only":
                det = "potential_production_false_inclusion"
            else:
                det = "potential_production_omission"
            out.append({"request": r["request"], "phase": r["phase"], "subject_id": s, "side": side,
                        "deterministic_type": det, "membership": r["membership"]})
        for s in r["both"]:
            if not m.evidence_overlaps(r["production_evidence"].get(s, []), r["reviewer_evidence"].get(s, [])):
                out.append({"request": r["request"], "phase": r["phase"], "subject_id": s, "side": "both",
                            "deterministic_type": "evidence_span_defect_without_subject_disagreement",
                            "membership": r["membership"]})
    return out


def strata(rows: list[dict[str, Any]], phase: str) -> dict[str, list[dict[str, Any]]]:
    ph = [r for r in rows if r["phase"] == phase]
    out: dict[str, list[dict[str, Any]]] = {
        "A_probabilistic": [r for r in ph if "A" in r["membership"]],
        "B_targeted": [r for r in ph if any(x.startswith("B:") for x in r["membership"])],
        "C_known_g4": [r for r in ph if "C" in r["membership"]],
    }
    groups = sorted({x.split(":")[1] for r in ph for x in r["membership"] if x.startswith("B:")})
    for g in groups:
        out[f"B_targeted:{g}"] = [r for r in ph if f"B:{g}" in {":".join(x.split(":")[:2]) for x in r["membership"]}]
    return out


def run(d: Data, results: dict[str, Any]) -> dict[str, Any]:
    rows = build_pairs(d, results)
    divs = divergences(d, rows)
    adj = c.read_json(ADJ_PATH) if ADJ_PATH.exists() else {}
    for v in divs:
        a = adj.get(f"{v['request']}|{v['subject_id']}")
        v["adjudication"] = a["category"] if a else "unresolved"
        if a and a["category"] not in ADJUDICATION_CATEGORIES:
            raise ValueError(f"bad adjudication category {a['category']}")
    c.write_json(c.RESTRICTED / "review_pairs.json", rows)
    c.write_json(c.RESTRICTED / "divergences.json", divs)
    agg: dict[str, Any] = {}
    for phase in ("A1", "A2"):
        subjects = sorted(d.tax.applicable[c.LANG[phase]])
        agg[phase] = {}
        for name, rs in strata(rows, phase).items():
            a = m.aggregate(rs, subjects, probabilistic=name == "A_probabilistic", seed=c.CONFIG["seed"])
            req = {r["request"] for r in rs}
            dv = [v for v in divs if v["request"] in req]
            a["divergences_deterministic"] = dict(sorted(Counter(v["deterministic_type"] for v in dv).items()))
            a["divergences_adjudicated"] = dict(sorted(Counter(v["adjudication"] for v in dv).items()))
            agg[phase][name] = a
    failures = {s: sum(1 for r in results.values() if r["status"] == s) for s in ("VALID", "FAILED")}
    attempts = sum(len(r["attempts"]) for r in results.values())
    summary = {
        "requests": len(results),
        "valid": failures["VALID"],
        "failed": failures["FAILED"],
        "attempt_outputs": attempts,
        "review_failure_rate": c.ratio(failures["FAILED"], len(results)),
        "first_attempt_valid": sum(1 for r in results.values() if r["attempts"] and r["attempts"][0]["ok"]),
        "divergences_total": len(divs),
        "adjudicated": sum(1 for v in divs if v["adjudication"] != "unresolved"),
    }
    return {"summary": summary, "aggregates": agg, "divergences": divs, "rows": rows}


def subject_reliability(d: Data, sem: dict[str, Any]) -> list[dict[str, Any]]:
    """Per subject and corpus: probabilistic positive agreement, targeted findings and adjudicated divergences."""
    out = []
    for s in d.tax.ids:
        row: dict[str, Any] = {"subject_id": s}
        for phase in ("A1", "A2"):
            p = c.CORPUS[phase]
            if not d.tax.is_applicable(s, c.LANG[phase]):
                row[f"{p}_status"] = "NOT_APPLICABLE"
                continue
            ps = {x["subject_id"]: x for x in sem["aggregates"][phase]["A_probabilistic"]["per_subject"]}[s]
            ts = {x["subject_id"]: x for x in sem["aggregates"][phase]["B_targeted"]["per_subject"]}[s]
            dv = [v for v in sem["divergences"] if v["phase"] == phase and v["subject_id"] == s and v["side"] != "both"]
            adj = Counter(v["adjudication"] for v in dv)
            row |= {
                f"{p}_prob_production_positive": ps["production_positive"],
                f"{p}_prob_reviewer_positive": ps["reviewer_positive"],
                f"{p}_prob_both": ps["both_positive"],
                f"{p}_prob_positive_agreement": ps["positive_agreement"],
                f"{p}_targeted_production_positive": ts["production_positive"],
                f"{p}_targeted_reviewer_positive": ts["reviewer_positive"],
                f"{p}_targeted_both": ts["both_positive"],
                f"{p}_divergences_all_strata": len(dv),
                f"{p}_adj_false_inclusion": adj["production_false_inclusion"],
                f"{p}_adj_omission": adj["production_omission"],
                f"{p}_adj_reviewer_error": adj["reviewer_error"],
                f"{p}_adj_ambiguity": adj["taxonomy_ambiguity"] + adj["insufficient_evidence"],
                f"{p}_unresolved": adj["unresolved"],
            }
            row[f"{p}_reliability_flag"] = reliability_flag(
                adj, ps["production_positive"] + ps["reviewer_positive"] + ts["production_positive"] + ts["reviewer_positive"],
                ps["both_positive"] + ts["both_positive"],
            )
        out.append(row)
    return out


RELIABILITY_RULE = (
    "SEMANTIC_REVIEW_REQUIRED: >= 3 adjudicated production defects in the same direction (systematic pattern) or "
    "(>= 2 confirmed defects and confirmed defects >= 25% of agreed positives + confirmed defects); MINOR_CONCERNS: >= 1 confirmed defect or >= 3 "
    "taxonomy-boundary ambiguities or >= 2 unresolved divergences; NO_REVIEW_EVIDENCE: no reviewed positive on either "
    "side; otherwise NO_MATERIAL_CONCERN. Exploratory rule over all review strata (probabilistic + targeted + known)."
)


def reliability_flag(adj: Counter[str], reviewed_positive: int, agreed_positive: int) -> str:
    fi, om = adj["production_false_inclusion"], adj["production_omission"]
    confirmed = fi + om
    if reviewed_positive == 0 and confirmed == 0:
        return "NO_REVIEW_EVIDENCE"
    if max(fi, om) >= 3 or (confirmed >= 2 and confirmed / (agreed_positive + confirmed) >= 0.25):
        return "SEMANTIC_REVIEW_REQUIRED"
    if confirmed >= 1 or adj["taxonomy_ambiguity"] + adj["insufficient_evidence"] >= 3 or adj["unresolved"] >= 2:
        return "MINOR_CONCERNS"
    return "NO_MATERIAL_CONCERN"


# Heuristic corpus-wide candidate counts for the two systematic patterns found by the adjudication (upper bounds of
# prompts where the pattern COULD occur; not confirmed errors).
PATTERNS = {
    "STAPLE_person_number_agreement_auxiliary_omission": {
        "phase": "A2",
        "subject": "verb_forms.person_number_agreement",
        "regex": r"\b(is|are|am|was|were|has|does)\b|\b(he|she|it|there|that|what|who|where|how)'s\b|'re\b|'m\b",
        "meaning": "prompt contains an overt agreeing form (incl. auxiliaries) but carries no person_number_agreement",
    },
    "SLAM_formal_informal_address_tu_form_omission": {
        "phase": "A1",
        "subject": "pronouns.formal_informal_address",
        "regex": r"\b(t[uú]|tus|te|ti|contigo)\b|\b\w+(as|es)\b(?=\s*[?¿!.,]|\s+\w)",
        "meaning": "prompt contains a tu-form marker (pronoun, possessive, clitic) or a 2sg-looking -as/-es verb ending "
        "but carries no formal_informal_address (the -as/-es arm over-matches plural nouns: upper bound only)",
    },
}


def pattern_exposure(d: Data, texts: dict[str, dict[str, str]]) -> list[dict[str, Any]]:
    import re

    out = []
    for name, p in PATTERNS.items():
        ann = d.ann[p["phase"]].subjects
        t = texts[p["phase"]]
        hits = [k for k in ann if re.search(p["regex"], t[k], re.IGNORECASE)]
        miss = [k for k in hits if p["subject"] not in ann[k]]
        strict = None
        if p["phase"] == "A1":
            strict_hits = [k for k in ann if re.search(r"\b(t[uú]|tus|te|ti|contigo)\b", t[k], re.IGNORECASE)]
            strict = sum(1 for k in strict_hits if p["subject"] not in ann[k])
        out.append({
            "pattern": name,
            "subject_id": p["subject"],
            "corpus_prompts": len(ann),
            "prompts_matching_heuristic": len(hits),
            "matching_without_subject": len(miss),
            "matching_without_subject_share_of_corpus": c.ratio(len(miss), len(ann)),
            "strict_marker_only_without_subject": strict,
            "regex": p["regex"],
            "meaning": p["meaning"],
            "status": "heuristic candidate count; not confirmed errors",
        })
    return out
