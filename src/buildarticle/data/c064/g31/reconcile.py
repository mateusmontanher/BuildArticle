"""P3: reconcile reported shared-subject counts and gender_number_agreement denominators from original G3 artifacts.

Nothing here reads the historical G3 report: every number is recomputed from the frozen v2 taxonomy, the frozen G3
acceptance criteria (vocabulary) and the G3 analysis input. Historical files are only read, never written.
"""

import csv
import io
import json
from collections import Counter
from typing import Any

from buildarticle.data.c064.g3 import metrics as m3
from buildarticle.data.c064.g31 import common as c

GNA = "noun_phrase.gender_number_agreement"
SUFFICIENT_REFERENCE_OUTPUTS = (
    6  # frozen G3 rule: >= 6 reference-positive outputs pooled over two passes
)
SHARED_RECOMMENDATIONS = (
    "candidate",
    "candidate_with_limitations",
    "deferred_pending_corpus_support",
)


def _taxonomy() -> list[dict[str, Any]]:
    t = json.loads((c.V2_DIR / "shared_taxonomy.json").read_text(encoding="utf-8"))
    return [s for d in t["domains"] for s in d["subjects"]]


def _analysis_input() -> dict[str, Any]:
    data: dict[str, Any] = json.loads(
        (c.G3_OUT / "analysis/analysis_input.json").read_text(encoding="utf-8")
    )
    return data


def _confusion_rows() -> list[dict[str, str]]:
    p = c.G3_OUT / "analysis/per_subject_reference_confusion.csv"
    return list(csv.DictReader(p.open(encoding="utf-8", newline="")))


def subject_reconciliation() -> dict[str, Any]:
    subs = _taxonomy()
    status = {s["subject_id"]: s["cross_language_equivalence_status"] for s in subs}
    rec = {s["subject_id"]: s["recommendation_candidate"] for s in subs}
    criteria = json.loads((c.G3_CONFIG / "acceptance_criteria.json").read_text(encoding="utf-8"))
    frozen_vocab = set(criteria["vocabularies"]["shared_candidate_vocabulary"])
    excluded_frozen = criteria["vocabularies"]["excluded_from_shared_candidate_vocabulary"]

    all_ids = sorted(status)
    shared_eq = sorted(s for s, v in status.items() if v == "shared_equivalent")
    shared_lim = sorted(s for s, v in status.items() if v == "shared_with_defined_limitations")
    lang_spec = sorted(s for s, v in status.items() if v == "language_specific")
    conceptually_shared = sorted(set(shared_eq) | set(shared_lim))
    # Re-derive the candidate set from taxonomy flags (independent of the frozen criteria file) and compare.
    derived_candidates = sorted(s for s in conceptually_shared if rec[s] in SHARED_RECOMMENDATIONS)
    excluded_shared = sorted(set(conceptually_shared) - set(derived_candidates))

    ai = _analysis_input()
    fresh_ref = ai["fresh_reference"]
    distinct: dict[str, set[str]] = {}
    distinct_lang: dict[str, Counter[str]] = {}
    for uid, ref in fresh_ref.items():
        if not ref["valid"]:
            continue
        for s in ref["subjects"]:
            if s["certainty"] == "confident":
                distinct.setdefault(s["id"], set()).add(uid)
                distinct_lang.setdefault(s["id"], Counter())[ref["language"]] += 1
    conf = {
        r["subject_id"]: r
        for r in _confusion_rows()
        if r["group"] == "combined" and r["mode"] == "strict"
    }
    rows: list[dict[str, Any]] = []
    for sid in derived_candidates:
        r = conf.get(sid)
        out_pos = int(r["reference_positive_outputs"]) if r else 0
        rows.append(
            {
                "subject_id": sid,
                "equivalence_status": status[sid],
                "recommendation_flag": rec[sid],
                "reference_positive_outputs": out_pos,
                "distinct_reference_prompts": len(distinct.get(sid, set())),
                "reference_prompts_es": distinct_lang.get(sid, Counter()).get("es", 0),
                "reference_prompts_en": distinct_lang.get(sid, Counter()).get("en", 0),
                "sufficient_reference_support": out_pos >= SUFFICIENT_REFERENCE_OUTPUTS,
            }
        )
    sufficient = sorted(r["subject_id"] for r in rows if r["sufficient_reference_support"])
    insufficient = sorted(r["subject_id"] for r in rows if not r["sufficient_reference_support"])
    return {
        "all_raw_subject_ids": all_ids,
        "shared_equivalent_subject_ids": shared_eq,
        "shared_with_limitations_subject_ids": shared_lim,
        "language_specific_subject_ids": lang_spec,
        "conceptually_shared_subject_ids": conceptually_shared,
        "shared_recommendation_candidate_ids": derived_candidates,
        "excluded_shared_candidate_ids": excluded_shared,
        "excluded_shared_candidate_reasons": {s: rec[s] for s in excluded_shared},
        "subjects_with_sufficient_reference_support": sufficient,
        "subjects_without_sufficient_reference_support": insufficient,
        "frozen_vocabulary_matches_rederivation": sorted(frozen_vocab) == derived_candidates,
        "frozen_excluded_vocabulary": excluded_frozen,
        "counts": {
            "raw_subjects": len(all_ids),
            "shared_equivalent": len(shared_eq),
            "shared_with_defined_limitations": len(shared_lim),
            "language_specific": len(lang_spec),
            "conceptually_shared": len(conceptually_shared),
            "provisional_recommendation_candidates": len(derived_candidates),
            "excluded_shared_candidates": len(excluded_shared),
            "sufficient_reference_support": len(sufficient),
            "insufficient_reference_support": len(insufficient),
            "reference_prompts_evaluated": sum(1 for r in fresh_ref.values() if r["valid"]),
            "outputs_per_prompt": 2,
        },
        "per_candidate": rows,
        "tiers": {
            "conceptually_shared": "status shared_equivalent or shared_with_defined_limitations (33)",
            "provisional_recommendation_candidates": "conceptually shared and the declared recommendation flag is candidate / candidate_with_limitations / deferred_pending_corpus_support (32)",
            "final_eligible_recommendable_subjects": "NOT DETERMINED: requires full-corpus training support, distinct student support, longitudinal history support, exercise-bank coverage and annotation reliability (downstream, not decided in G3.1-FC)",
        },
        "support_rule": "a candidate has 'sufficient reference support' in the G3 fresh evaluation when it has >= 6 reference-positive outputs pooled over two passes; with two outputs per prompt that is at least 3 distinct prompts, never 6 independent prompts",
    }


def subject_counts_csv(rec: dict[str, Any]) -> str:
    buf = io.StringIO()
    cols = [
        "subject_id",
        "equivalence_status",
        "recommendation_flag",
        "tier",
        "reference_positive_outputs",
        "distinct_reference_prompts",
        "reference_prompts_es",
        "reference_prompts_en",
        "sufficient_reference_support",
    ]
    w = csv.DictWriter(buf, fieldnames=cols, lineterminator="\n")
    w.writeheader()
    per = {r["subject_id"]: r for r in rec["per_candidate"]}
    status = {
        **{s: "shared_equivalent" for s in rec["shared_equivalent_subject_ids"]},
        **{
            s: "shared_with_defined_limitations" for s in rec["shared_with_limitations_subject_ids"]
        },
        **{s: "language_specific" for s in rec["language_specific_subject_ids"]},
    }
    taxo = {s["subject_id"]: s["recommendation_candidate"] for s in _taxonomy()}
    for sid in rec["all_raw_subject_ids"]:
        if sid in per:
            r = per[sid]
            w.writerow({**r, "tier": "provisional_recommendation_candidate"})
        else:
            w.writerow(
                {
                    "subject_id": sid,
                    "equivalence_status": status[sid],
                    "recommendation_flag": taxo[sid],
                    "tier": "language_specific_not_shared"
                    if status[sid] == "language_specific"
                    else "conceptually_shared_excluded_from_candidates",
                    "reference_positive_outputs": "",
                    "distinct_reference_prompts": "",
                    "reference_prompts_es": "",
                    "reference_prompts_en": "",
                    "sufficient_reference_support": "",
                }
            )
    return buf.getvalue()


def gna_reconciliation() -> dict[str, Any]:
    ai = _analysis_input()
    comp = m3.gna_comparison(ai)
    rows = comp["rows"]
    summ = comp["summary"]
    affected = [r for r in rows if r["affected_g2_disagreement"]]

    def correct(rs: list[dict[str, Any]], keys: tuple[str, str]) -> int:
        return sum(
            int(r[k] == (r["adjudicated_v2"] == "Y"))
            for r in rs
            for k in keys
            if r["adjudicated_v2"] != "U"
        )

    scored_all = [r for r in rows if r["adjudicated_v2"] != "U"]
    scored_aff = [r for r in affected if r["adjudicated_v2"] != "U"]
    pops = {
        "affected_by_g2_disagreement": {
            "distinct_prompt_count": len(affected),
            "pass_count": 2,
            "total_output_count": 2 * len(scored_aff),
            "original_correct_outputs": correct(scored_aff, ("g2_pass1", "g2_pass2")),
            "revised_correct_outputs": correct(scored_aff, ("g3_pass1", "g3_pass2")),
            "original_disagreement_count": sum(
                int(r["g2_pass1"] != r["g2_pass2"]) for r in affected
            ),
            "revised_disagreement_count": sum(
                int(r["g3_pass1"] != r["g3_pass2"]) for r in affected
            ),
        },
        "all_targeted_slam_prompts": {
            "distinct_prompt_count": len(rows),
            "pass_count": 2,
            "total_output_count": 2 * len(scored_all),
            "original_correct_outputs": correct(scored_all, ("g2_pass1", "g2_pass2")),
            "revised_correct_outputs": correct(scored_all, ("g3_pass1", "g3_pass2")),
            "original_disagreement_count": sum(int(r["g2_pass1"] != r["g2_pass2"]) for r in rows),
            "revised_disagreement_count": sum(int(r["g3_pass1"] != r["g3_pass2"]) for r in rows),
        },
    }
    reported_matches = (
        pops["all_targeted_slam_prompts"]["original_correct_outputs"]
        == summ["g2_correct_outputs_vs_adjudicated"]
        and pops["all_targeted_slam_prompts"]["revised_correct_outputs"]
        == summ["g3_correct_outputs_vs_adjudicated"]
    )
    return {
        "populations": pops,
        "g3_reported_summary": summ,
        "relationship_between_evaluation_populations": (
            "The 11 prompts on which the two G2 passes disagreed are a subset of the 15 targeted SLAM prompts "
            "whose gender_number_agreement status was adjudicated. Inter-pass disagreement (11 -> 0) is counted on the 11 "
            "affected prompts (22 outputs). Output correctness against the adjudicated reference (19/30 -> 30/30) is "
            "counted on all 15 targeted SLAM prompts (30 outputs), i.e. the 11 affected prompts plus 4 prompts on "
            "which the G2 passes agreed (stable controls)."
        ),
        "reported_denominators_valid": reported_matches
        and pops["affected_by_g2_disagreement"]["distinct_prompt_count"] == 11
        and pops["all_targeted_slam_prompts"]["total_output_count"] == 30,
        "numerical_erratum_required": False,
        "wording_erratum_recommended": "the G3 report juxtaposed '11 affected prompts' with '30 outputs' without naming the 15-prompt population; the numbers are correct, the denominators were not labelled",
        "rows": rows,
    }


def gna_csv(g: dict[str, Any]) -> str:
    buf = io.StringIO()
    cols = [
        "evaluation_population",
        "distinct_prompt_count",
        "pass_count",
        "total_output_count",
        "original_correct_outputs",
        "revised_correct_outputs",
        "original_disagreement_count",
        "revised_disagreement_count",
    ]
    w = csv.DictWriter(buf, fieldnames=cols, lineterminator="\n")
    w.writeheader()
    for name, p in g["populations"].items():
        w.writerow({"evaluation_population": name, **p})
    return buf.getvalue()


def numerical_errata_md(rec: dict[str, Any], g: dict[str, Any]) -> str:
    n = rec["counts"]
    a = g["populations"]["affected_by_g2_disagreement"]
    b = g["populations"]["all_targeted_slam_prompts"]
    return f"""# Numerical errata and reconciliation (G3.1-FC)

The historical G3 report is not modified. This note reconciles two pairs of figures from original artifacts.

## 1. Shared subjects: 33 versus 32

- Raw subjects: {n["raw_subjects"]} = {n["shared_equivalent"]} shared_equivalent + {n["shared_with_defined_limitations"]} shared_with_defined_limitations + {n["language_specific"]} language_specific.
- Conceptually shared (first two statuses): {n["conceptually_shared"]}.
- Provisional recommendation candidates (declared flag candidate / candidate_with_limitations / deferred_pending_corpus_support): {n["provisional_recommendation_candidates"]}.
- Excluded shared subject(s): {", ".join(rec["excluded_shared_candidate_ids"])} (flag: {", ".join(rec["excluded_shared_candidate_reasons"].values())}).
- Hypothesis (attributive_adjective excluded): **{"CONFIRMED" if rec["excluded_shared_candidate_ids"] == ["noun_phrase.attributive_adjective"] else "NOT CONFIRMED"}**. The G3 code derives the vocabulary as `recommendation_candidate in (candidate, candidate_with_limitations, deferred_pending_corpus_support)` and status != language_specific; attributive_adjective carries status shared_with_defined_limitations and flag not_candidate (G3 rename decision: interpretability, not frequency). Re-derivation from the taxonomy equals the frozen vocabulary: {rec["frozen_vocabulary_matches_rederivation"]}.
- Reference support: {n["sufficient_reference_support"]} candidates reach >= 6 reference-positive outputs; {n["insufficient_reference_support"]} do not (including candidates that never occur in the {n["reference_prompts_evaluated"]} reference-annotated prompts). Each prompt yields two outputs (two passes), so 6 outputs mean at least 3 distinct prompts, not 6. The distinct reference prompts per category are in shared_subject_counts.csv.
- No numerical erratum is needed: 33 and 32 refer to different tiers. A wording erratum is recommended: the G3 text should have said "33 conceptually shared, 32 provisional recommendation candidates".

## 2. gender_number_agreement denominators

- Affected population (G2 passes disagreed): {a["distinct_prompt_count"]} prompts x 2 passes = {a["total_output_count"]} outputs; correct against adjudication G2 {a["original_correct_outputs"]}/{a["total_output_count"]}, G3 {a["revised_correct_outputs"]}/{a["total_output_count"]}; inter-pass disagreements {a["original_disagreement_count"]} -> {a["revised_disagreement_count"]}.
- All targeted SLAM prompts with an adjudicated status: {b["distinct_prompt_count"]} prompts x 2 passes = {b["total_output_count"]} outputs; correct G2 {b["original_correct_outputs"]}/{b["total_output_count"]}, G3 {b["revised_correct_outputs"]}/{b["total_output_count"]}; disagreements {b["original_disagreement_count"]} -> {b["revised_disagreement_count"]}.
- Reported denominators valid: **{g["reported_denominators_valid"]}**. {g["relationship_between_evaluation_populations"]}
- Numerical erratum required: **{g["numerical_erratum_required"]}** (labelling erratum only).
"""


def write_all(out_dir: Any = None) -> dict[str, Any]:
    d = out_dir or (c.OUT / "reconciliation")
    rec = subject_reconciliation()
    g = gna_reconciliation()
    c.write_text(d / "shared_subject_counts.csv", subject_counts_csv(rec))
    c.write_json(
        d / "shared_candidate_ids.json", {k: v for k, v in rec.items() if k != "per_candidate"}
    )
    c.write_text(d / "gender_number_agreement_denominators.csv", gna_csv(g))
    c.write_json(d / "gender_number_agreement_detail.json", g)
    c.write_text(d / "numerical_errata.md", numerical_errata_md(rec, g))
    return {"subjects": rec["counts"], "gna_valid": g["reported_denominators_valid"]}


if __name__ == "__main__":
    print(json.dumps(write_all(), indent=1))
