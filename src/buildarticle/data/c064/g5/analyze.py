"""G5 offline analysis orchestration: semantic metrics, coverage, longitudinal, co-occurrence, cross-corpus, policy.

Writes sanitized tables to ``data/processed/m1_1_c064_g5/sanitized`` (subject IDs and counts only) and row-level
restricted artefacts to ``restricted``. Returns a compact summary.
"""

from typing import Any

from buildarticle.data.c064.g5 import access, policy, sampling, semantic
from buildarticle.data.c064.g5 import common as c
from buildarticle.data.c064.g5 import cooccurrence as co
from buildarticle.data.c064.g5 import coverage as cv
from buildarticle.data.c064.g5 import longitudinal as lg
from buildarticle.data.c064.g5.dataset import Data

S = c.SANITIZED


def _sem_sanitized(sem: dict[str, Any]) -> None:
    aggs = []
    per_subject = []
    for phase, strata in sem["aggregates"].items():
        for name, a in strata.items():
            aggs.append({"corpus": c.CORPUS[phase], "stratum": name,
                         **{k: v for k, v in a.items() if k != "per_subject"}})
            for r in a["per_subject"]:
                if name in ("A_probabilistic", "B_targeted", "C_known_g4"):
                    per_subject.append({"corpus": c.CORPUS[phase], "stratum": name, **r})
    c.write_json(S / "semantic_audit_aggregates.json", {"summary": sem["summary"], "strata": aggs})
    c.write_csv(S / "semantic_audit_per_subject.csv", per_subject)
    c.write_csv(
        S / "semantic_review_pairs_sanitized.csv",
        [
            {
                "corpus": c.CORPUS[r["phase"]],
                "opaque_prompt": sampling.opaque(r["prompt_key"]),
                "membership": r["membership"],
                "production_subjects": r["production"],
                "reviewer_subjects": r["reviewer"],
                "reviewer_ambiguous": r["ambiguous"],
            }
            for r in sem["rows"]
        ],
    )
    adj = c.read_json(semantic.ADJ_PATH) if semantic.ADJ_PATH.exists() else {}
    c.write_csv(
        S / "semantic_divergences_sanitized.csv",
        [
            {
                "corpus": c.CORPUS[v["phase"]],
                "opaque_prompt": sampling.opaque(v["request"].split(":", 1)[1]),
                "membership": v["membership"],
                "subject_id": v["subject_id"],
                "side": v["side"],
                "deterministic_type": v["deterministic_type"],
                "adjudication": v["adjudication"],
                "rationale": "restricted (may quote corpus words); kept in restricted/adjudication.json",
            }
            for v in sem["divergences"]
        ],
    )
    # proposed corrections: separate artefact, never applied
    props = [
        {"phase": v["phase"], "prompt_key": v["request"].split(":", 1)[1], "subject_id": v["subject_id"],
         "proposal": "remove" if v["adjudication"] == "production_false_inclusion" else "add",
         "basis": adj.get(f"{v['request']}|{v['subject_id']}", {}).get("rationale", "")}
        for v in sem["divergences"]
        if v["adjudication"] in ("production_false_inclusion", "production_omission")
    ]
    c.write_json(c.RESTRICTED / "proposed_corrections_restricted.json",
                 {"status": "PROPOSED_NOT_APPLIED", "proposals": props})
    c.write_csv(
        S / "proposed_corrections_sanitized.csv",
        [{"corpus": c.CORPUS[p["phase"]], "opaque_prompt": sampling.opaque(p["prompt_key"]),
          "subject_id": p["subject_id"], "proposal": p["proposal"], "basis": "frozen v2.1 definition (detail restricted)",
          "status": "PROPOSED_NOT_APPLIED"} for p in props],
    )


def run(d: Data) -> dict[str, Any]:
    results = c.read_json(c.RESTRICTED / "review_results.json")
    sem = semantic.run(d, results)
    _sem_sanitized(sem)
    reliability = semantic.subject_reliability(d, sem)
    c.write_csv(S / "subject_reliability.csv", reliability)
    texts = {ph: access.prompt_texts(ph, set(d.ann[ph].subjects)) for ph in ("A1", "A2")}
    patterns = semantic.pattern_exposure(d, texts)
    c.write_csv(S / "semantic_pattern_exposure.csv", patterns)
    c.write_json(S / "semantic_reliability_rule.json", {"rule": semantic.RELIABILITY_RULE})

    cov = cv.subject_coverage(d)
    c.write_csv(S / "subject_coverage.csv", cov)
    dist = cv.distribution(d, cov)
    c.write_json(S / "distribution_summary.json", dist)

    ex = lg.build(d)
    summ = lg.summaries(d, ex)
    c.write_csv(S / "student_subject_exposure_summary.csv", summ["exposure"])
    c.write_csv(S / "temporal_support.csv", summ["temporal"])
    c.write_csv(S / "exposure_concentration.csv", summ["concentration"])
    c.write_csv(S / "horizon_exposure_support.csv", summ["horizon"])
    limited = lg.flag_limited_diversity(summ["concentration"])
    c.write_json(S / "longitudinal_meta.json", {"chronology": ex.chronology, "student_distribution": lg.student_distribution(ex),
                                                "large_count_limited_diversity": limited})

    pairs = {lvl: co.pairwise(d, lvl) for lvl in co.LEVELS}
    for lvl, rows in pairs.items():
        c.write_csv(S / f"cooccurrence_{lvl}.csv", rows)
    flags = [f for lvl in co.LEVELS for f in co.redundancy_flags(pairs[lvl])]
    c.write_csv(S / "redundancy_flags.csv", flags)
    c.write_csv(S / "redundancy_threshold_sensitivity.csv", co.threshold_sensitivity(pairs))
    spectra = [co.incidence_spectrum(d, lvl) for lvl in ("SLAM_prompt", "SLAM_exercise", "STAPLE_prompt")]
    c.write_json(S / "incidence_spectrum.json", spectra)
    attr = co.attribution_risk(d)
    c.write_csv(S / "multilabel_attribution_risk.csv", attr)
    cc = co.cross_corpus(d, cov, pairs["SLAM_prompt"], pairs["STAPLE_prompt"], reliability)
    c.write_csv(S / "cross_corpus_compatibility.csv", cc["rows"])
    c.write_json(S / "cross_corpus_cooccurrence_comparison.json", cc["cooccurrence_comparison"])

    pv = "clause_structure.passive_voice"
    a1_heur = [k for k, t in texts["A1"].items() if pv not in d.ann["A1"].subjects[k] and sampling.heuristic_match(pv, "es", t)]
    st_rows = [r for r in sem["rows"] if r["phase"] == "A2" and (pv in r["production"] or pv in r["reviewer"])]
    sl_slot = [r for r in sem["rows"] if r["phase"] == "A1" and "B:risk_heur:passive_voice" in r["membership"]]
    c.write_json(S / "passive_voice_investigation.json", {
        "slam_prompts_annotated": sum(1 for v in d.ann["A1"].subjects.values() if pv in v),
        "staple_prompts_annotated": sum(1 for v in d.ann["A2"].subjects.values() if pv in v),
        "slam_unannotated_heuristic_matches": len(a1_heur),
        "slam_heuristic_candidates_reviewed": len(sl_slot),
        "slam_heuristic_candidates_reviewer_positive": sum(1 for r in sl_slot if pv in r["reviewer"]),
        "slam_heuristic_candidates_reviewer_ambiguous": sum(1 for r in sl_slot if pv in r["ambiguous"]),
        "staple_reviewed_with_passive_either_side": len(st_rows),
        "staple_agreed": sum(1 for r in st_rows if pv in r["production"] and pv in r["reviewer"]),
        "staple_production_only": sum(1 for r in st_rows if pv in r["production"] and pv not in r["reviewer"]),
        "staple_reviewer_only": sum(1 for r in st_rows if pv in r["reviewer"] and pv not in r["production"]),
        "staple_flagged_ambiguous": sum(1 for r in st_rows if pv in r["ambiguous"]),
        "heuristic": sampling.HEURISTICS[pv]["es"],
    })

    pol = policy.run(d, ex, cov, summ, reliability, flags, attr)
    return {
        "semantic": sem["summary"],
        "patterns": [{k: p[k] for k in ("pattern", "matching_without_subject", "strict_marker_only_without_subject")}
                     for p in patterns],
        "review_flags": {f"{r['subject_id']}|{k}": v for r in reliability for k, v in r.items()
                         if k.endswith("reliability_flag") and v not in ("NO_MATERIAL_CONCERN", "NOT_APPLICABLE")},
        "redundancy_flags": len(flags),
        "limited_diversity": [x["subject_id"] for x in limited],
        "policy": pol["summary"],
    }
