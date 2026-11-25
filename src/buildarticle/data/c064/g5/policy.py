"""G5.6 eligibility sensitivity analysis, three PROPOSED policy scenarios and the 38-subject decision matrix.

Nothing here is a researcher-approved rule. Thresholds are analytical probes taken from the configured grid; no
outcome is read and nothing is optimised for a curriculum size. Every subject keeps its taxonomy ID; statuses are per
purpose (supervised training, predictive evaluation, recommendation bank, shared operation).
"""

from collections import Counter
from itertools import product
from typing import Any

from buildarticle.data.c064.g5 import common as c
from buildarticle.data.c064.g5.dataset import Data
from buildarticle.data.c064.g5.longitudinal import Exposure

E_LEVELS = (1, 2, 5, 10)
D_LEVELS = (1, 2, 3, 5)

SCENARIOS: dict[str, dict[str, Any]] = {
    "A_permissive": {
        "min_students": 25,
        "min_exposures_per_student": 2,
        "min_active_days": 2,
        "min_staple_exercises": 10,
        "semantic_gate": "none (review concerns are reported as risk flags only)",
        "concentration_gate": None,
        "rationale": "lowest grid point on every axis: keeps every subject with any repeated, multi-day exposure in a "
        "few dozen students, so subject diversity is maximal and every risk stays visible as a flag",
    },
    "B_intermediate": {
        "min_students": 100,
        "min_exposures_per_student": 5,
        "min_active_days": 3,
        "min_staple_exercises": 25,
        "semantic_gate": "SEMANTIC_REVIEW_REQUIRED flag blocks candidacy",
        "concentration_gate": None,
        "rationale": "100 students is ~5.5% of the 1,815 training students; 5 exposures over 3 active days asks for "
        "repeated contact across sessions rather than one lesson; 25 distinct STAPLE exercises allow non-repeating "
        "recommendations over several sessions; material reviewer-confirmed defects block candidacy",
    },
    "C_conservative": {
        "min_students": 200,
        "min_exposures_per_student": 10,
        "min_active_days": 5,
        "min_staple_exercises": 50,
        "semantic_gate": "SEMANTIC_REVIEW_REQUIRED or MINOR_CONCERNS flag blocks candidacy",
        "concentration_gate": "N_eff (exposure concentration) >= min_students",
        "rationale": "200 students (~11%) each with >= 10 exposures over >= 5 active days, exposure not concentrated "
        "on fewer effective students than the student threshold, 50 distinct STAPLE exercises, and no "
        "reviewer-confirmed concern in the semantic audit",
    },
}


def support_grid(d: Data, ex: Exposure) -> dict[str, dict[tuple[int, int], int]]:
    out: dict[str, dict[tuple[int, int], int]] = {}
    for s in d.tax.ids:
        pr = ex.pairs[s]
        out[s] = {
            (e, dd): sum(1 for p in pr.values() if p.n >= e and len(p.days) >= dd) for e in E_LEVELS for dd in D_LEVELS
        }
    return out


class Coverage:
    """Union-based coverage of a retained subject set on unique units (cached per set)."""

    def __init__(self, d: Data, ex: Exposure) -> None:
        self.a1 = d.ann["A1"].subjects
        self.a2 = d.ann["A2"].subjects
        self.prompt_events = d.slam.prompt_events
        self.item_prompt = d.slam.item_to_prompt
        self.staple_items = d.staple_items
        self.student_subjects: dict[str, set[str]] = {u: set() for u in ex.students}
        for s, pr in ex.pairs.items():
            for u in pr:
                self.student_subjects[u].add(s)
        self.n_events = sum(self.prompt_events.values())
        self._cache: dict[frozenset[str], dict[str, Any]] = {}

    def slam(self, r: frozenset[str]) -> dict[str, Any]:
        if r not in self._cache:
            cp = {k for k, v in self.a1.items() if v & r}
            self._cache[r] = {
                "prompt_coverage": len(cp) / len(self.a1),
                "exercise_coverage": sum(1 for pk in self.item_prompt.values() if pk in cp) / len(self.item_prompt),
                "event_coverage": sum(n for pk, n in self.prompt_events.items() if pk in cp) / self.n_events,
                "student_coverage": sum(1 for ss in self.student_subjects.values() if ss & r) / len(self.student_subjects),
            }
        return self._cache[r]

    def staple(self, r: frozenset[str]) -> float:
        return sum(1 for pk in self.staple_items.values() if self.a2[pk] & r) / len(self.staple_items)


def _passes(grid: dict[tuple[int, int], int], s_min: int, e_min: int, d_min: int) -> bool:
    return grid[(e_min, d_min)] >= s_min


def sensitivity(d: Data, grid: dict[str, dict[tuple[int, int], int]], cov: dict[str, dict[str, Any]],
                covg: Coverage) -> list[dict[str, Any]]:
    g = c.CONFIG["sensitivity_grid"]
    rare = {s for s, r in cov.items() if r["slam_prompt_prevalence"] is not None and r["slam_prompt_prevalence"] < 0.01}
    lang_spec = {s for s in d.tax.ids if not d.tax.is_applicable(s, "en")}
    shared = set(d.tax.shared_candidates)
    rows = []
    for s_min, e_min, d_min, x_min in product(g["min_students"], g["min_exposures_per_student"], g["min_active_days"],
                                              g["min_staple_exercises"]):
        train = frozenset(s for s in d.tax.ids if _passes(grid[s], s_min, e_min, d_min))
        bank = frozenset(s for s in d.tax.ids if cov[s]["applicable_en"] and cov[s]["staple_exercises"] >= x_min)
        sh = frozenset(train & bank & shared)
        sc = covg.slam(train)
        shc = covg.slam(sh)
        rows.append({
            "min_students": s_min, "min_exposures_per_student": e_min, "min_active_days": d_min,
            "min_staple_exercises": x_min,
            "training_subjects_retained": len(train),
            "training_subjects_excluded": sorted(set(d.tax.ids) - train),
            "slam_prompt_coverage": sc["prompt_coverage"], "slam_exercise_coverage": sc["exercise_coverage"],
            "slam_event_coverage": sc["event_coverage"], "slam_student_coverage": sc["student_coverage"],
            "bank_subjects_retained": len(bank),
            "shared_subjects_retained": len(sh),
            "shared_candidates_retained_of_32": len(sh),
            "shared_slam_event_coverage": shc["event_coverage"],
            "shared_staple_exercise_coverage": covg.staple(sh),
            "rare_subjects_retained": len(train & rare), "rare_subjects_total": len(rare),
            "language_specific_retained": len(train & lang_spec), "language_specific_total": len(lang_spec),
            "coverage_basis": "union over unique units (a unit counts once if it carries any retained subject)",
        })
    return rows


def monotonicity(rows: list[dict[str, Any]]) -> dict[str, Any]:
    """Raising any one threshold with the others fixed never increases the retained subject count."""
    idx = {(r["min_students"], r["min_exposures_per_student"], r["min_active_days"], r["min_staple_exercises"]): r
           for r in rows}
    g = c.CONFIG["sensitivity_grid"]
    axes = [g["min_students"], g["min_exposures_per_student"], g["min_active_days"], g["min_staple_exercises"]]
    viol = 0
    checked = 0
    for key, r in idx.items():
        for ax in range(4):
            vals = axes[ax]
            i = vals.index(key[ax])
            if i + 1 < len(vals):
                k2 = list(key)
                k2[ax] = vals[i + 1]
                r2 = idx[tuple(k2)]
                checked += 1
                if r2["training_subjects_retained"] > r["training_subjects_retained"] or (
                    r2["shared_subjects_retained"] > r["shared_subjects_retained"]
                ):
                    viol += 1
    return {"comparisons": checked, "violations": viol}


def scenario_status(d: Data, name: str, sc: dict[str, Any], s: str, grid: dict[tuple[int, int], int],
                    cov: dict[str, Any], rel: dict[str, Any], conc: dict[str, Any], horizon: dict[str, Any]) -> dict[str, str]:
    slam_flag = rel.get("SLAM_reliability_flag", "NO_REVIEW_EVIDENCE")
    staple_flag = rel.get("STAPLE_reliability_flag", "NOT_APPLICABLE")
    blocking = {"none (review concerns are reported as risk flags only)": set(),
                "SEMANTIC_REVIEW_REQUIRED flag blocks candidacy": {"SEMANTIC_REVIEW_REQUIRED"},
                "SEMANTIC_REVIEW_REQUIRED or MINOR_CONCERNS flag blocks candidacy": {"SEMANTIC_REVIEW_REQUIRED", "MINOR_CONCERNS"}}[sc["semantic_gate"]]
    support = _passes(grid, sc["min_students"], sc["min_exposures_per_student"], sc["min_active_days"])
    if sc["concentration_gate"] and support:
        support = (conc["n_eff_concentration"] or 0) >= sc["min_students"]
    if not support:
        train = "INSUFFICIENT_SUPPORT"
    elif slam_flag in blocking:
        train = "SEMANTIC_REVIEW_REQUIRED"
    else:
        train = "CANDIDATE"
    hz = horizon["H10_students_with_prior_and_future_exposure_position"] >= sc["min_students"]
    evaluation = train if train != "CANDIDATE" else ("CANDIDATE" if hz else "INSUFFICIENT_SUPPORT")
    if not cov["applicable_en"]:
        bank = "NOT_APPLICABLE"
    elif cov["staple_exercises"] < sc["min_staple_exercises"]:
        bank = "INSUFFICIENT_SUPPORT"
    elif staple_flag in blocking:
        bank = "SEMANTIC_REVIEW_REQUIRED"
    else:
        bank = "CANDIDATE"
    shared = s in d.tax.shared_candidates
    if train == "CANDIDATE" and bank == "CANDIDATE" and shared:
        op = "CANDIDATE_SHARED"
    elif train == "CANDIDATE":
        op = "CANDIDATE_SLAM_ONLY"
    elif bank == "CANDIDATE":
        op = "BANK_ONLY"
    elif "SEMANTIC_REVIEW_REQUIRED" in (train, bank):
        op = "SEMANTIC_REVIEW_REQUIRED"
    else:
        op = "INSUFFICIENT_SUPPORT"
    return {"supervised_training": train, "predictive_evaluation": evaluation, "recommendation_bank": bank,
            "shared_operational": op}


def run(d: Data, ex: Exposure, cov_rows: list[dict[str, Any]], summ: dict[str, list[dict[str, Any]]],
        reliability: list[dict[str, Any]], flags: list[dict[str, Any]], attr: list[dict[str, Any]]) -> dict[str, Any]:
    cov = {r["subject_id"]: r for r in cov_rows}
    rel = {r["subject_id"]: r for r in reliability}
    expo = {r["subject_id"]: r for r in summ["exposure"]}
    temp = {r["subject_id"]: r for r in summ["temporal"]}
    conc = {r["subject_id"]: r for r in summ["concentration"]}
    hor = {r["subject_id"]: r for r in summ["horizon"]}
    att = {r["subject_id"]: r for r in attr}
    grid = support_grid(d, ex)
    c.write_csv(c.SANITIZED / "subject_support_grid.csv", [
        {"subject_id": s, **{f"students_n_ge_{e}_days_ge_{dd}": grid[s][(e, dd)] for e in E_LEVELS for dd in D_LEVELS}}
        for s in d.tax.ids
    ])
    covg = Coverage(d, ex)
    sens = sensitivity(d, grid, cov, covg)
    c.write_csv(c.SANITIZED / "sensitivity_analysis.csv", sens)
    mono = monotonicity(sens)

    red: dict[str, list[str]] = {s: [] for s in d.tax.ids}
    for f in flags:
        if f["level"] == "SLAM_prompt" and any(x in f["flags"] for x in ("identical_columns", "jaccard_ge_0.9", "containment_ge_0.95")):
            red[f["subject_a"]].append(f"{f['subject_b']} ({', '.join(f['flags'])})")
            red[f["subject_b"]].append(f"{f['subject_a']} ({', '.join(f['flags'])})")

    scen_out: dict[str, Any] = {}
    statuses: dict[str, dict[str, dict[str, str]]] = {}
    for name, sc in SCENARIOS.items():
        st = {s: scenario_status(d, name, sc, s, grid[s], cov[s], rel[s], conc[s], hor[s]) for s in d.tax.ids}
        statuses[name] = st
        train = frozenset(s for s in d.tax.ids if st[s]["supervised_training"] == "CANDIDATE")
        shared = frozenset(s for s in d.tax.ids if st[s]["shared_operational"] == "CANDIDATE_SHARED")
        scv = covg.slam(train)
        shv = covg.slam(shared)
        scen_out[name] = {
            "thresholds": {k: v for k, v in sc.items() if k != "rationale"},
            "rationale": sc["rationale"],
            "counts": {p: dict(sorted(Counter(st[s][p] for s in d.tax.ids).items()))
                       for p in ("supervised_training", "predictive_evaluation", "recommendation_bank", "shared_operational")},
            "training_candidates": sorted(train),
            "shared_candidates": sorted(shared),
            "slam_only_candidates": sorted(s for s in d.tax.ids if st[s]["shared_operational"] == "CANDIDATE_SLAM_ONLY"),
            "bank_only": sorted(s for s in d.tax.ids if st[s]["shared_operational"] == "BANK_ONLY"),
            "semantic_review_required": sorted(s for s in d.tax.ids if "SEMANTIC_REVIEW_REQUIRED" in st[s].values()),
            "training_coverage": scv,
            "shared_coverage": {**shv, "staple_exercise_coverage": covg.staple(shared)},
            "policy_status": c.CONFIG["policy_status"],
        }
    c.write_json(c.SANITIZED / "proposed_eligibility_scenarios.json", {
        "status": c.CONFIG["policy_status"],
        "scenarios": scen_out,
        "global_blockers": [
            "G1 provider/project partition interpretation unresolved (supervised training BLOCKED)",
            "multilabel outcome attribution method not chosen (supervised attribution is a separate gate)",
            "outcome support per subject not yet verified (no outcome read in G5)",
        ],
        "monotonicity": mono,
    })

    matrix = []
    for s in d.tax.ids:
        r = cov[s]
        matrix.append({
            "subject_id": s,
            "domain": r["domain"],
            "language_applicability": "+".join(x for x in ("es", "en") if r[f"applicable_{x}"]),
            "cross_language_equivalence_status": r["cross_language_equivalence_status"],
            "shared_recommendation_candidate": r["shared_recommendation_candidate"],
            "reliability_slam": rel[s].get("SLAM_reliability_flag"),
            "reliability_staple": rel[s].get("STAPLE_reliability_flag", "NOT_APPLICABLE"),
            "slam_prompts": r["slam_prompts"],
            "slam_exercises": r["slam_exercises"],
            "slam_events": r["slam_events"],
            "slam_students": r["slam_students"],
            "students_ge5_exposures": expo[s]["students_ge_5_exposures"],
            "students_ge3_active_days": temp[s]["students_ge_3_active_days"],
            "h10_students_prior_and_future": hor[s]["H10_students_with_prior_and_future_exposure_position"],
            "n_eff_concentration": conc[s]["n_eff_concentration"],
            "top10pct_share": conc[s]["top10pct_students_share"],
            "slam_exclusive_events": r["slam_exclusive_events"],
            "exclusive_event_share": att[s]["exclusive_event_share"],
            "attribution_risk": att[s]["risk"],
            "redundancy_findings": "; ".join(red[s]) or "none at the flagged thresholds",
            "staple_exercises": r["staple_exercises"] if r["applicable_en"] else None,
            "semantic_uncertainty": _uncertainty(s, rel[s]),
            **{f"{n}_{p}": statuses[n][s][p] for n in SCENARIOS for p in
               ("supervised_training", "predictive_evaluation", "recommendation_bank", "shared_operational")},
            "proposed_status_recommended_scenario": statuses["B_intermediate"][s]["shared_operational"],
            "decision_rationale": _rationale(s, r, statuses, rel[s], att[s], d),
            "policy_status": c.CONFIG["policy_status"],
        })
    c.write_csv(c.SANITIZED / "subject_decision_matrix.csv", matrix)
    return {
        "summary": {n: {"training": len(v["training_candidates"]), "shared": len(v["shared_candidates"]),
                        "slam_only": len(v["slam_only_candidates"]), "bank_only": len(v["bank_only"]),
                        "review": len(v["semantic_review_required"])} for n, v in scen_out.items()} | {"monotonicity": mono},
        "scenarios": scen_out,
        "matrix": matrix,
        "sensitivity": sens,
    }


def _uncertainty(s: str, rel: dict[str, Any]) -> str:
    notes = []
    if s == "clause_structure.passive_voice":
        notes.append("G4 residual stative/eventive flag on one recovered STAPLE annotation")
    for p in ("SLAM", "STAPLE"):
        f = rel.get(f"{p}_reliability_flag")
        if f in ("SEMANTIC_REVIEW_REQUIRED", "MINOR_CONCERNS"):
            notes.append(f"{p}: {f}")
    return "; ".join(notes) or "none beyond AI_ASSISTED_ONLY"


def _rationale(s: str, r: dict[str, Any], st: dict[str, dict[str, dict[str, str]]], rel: dict[str, Any],
               att: dict[str, Any], d: Data) -> str:
    parts = []
    if r["slam_prompts"] == 0:
        parts.append("no SLAM training exposure (cannot be a supervised training candidate)")
    if not r["applicable_en"]:
        parts.append("Spanish-specific: no STAPLE (en) bank by definition")
    if s == "noun_phrase.attributive_adjective":
        parts.append("excluded from the 32 shared candidates by the frozen taxonomy decision; not promoted")
    b = st["B_intermediate"][s]
    parts.append(f"intermediate: training {b['supervised_training']}, bank {b['recommendation_bank']}")
    if att["risk"] == "HIGH":
        parts.append("almost never the only label of an event (attribution risk HIGH)")
    if rel.get("SLAM_reliability_flag") in ("SEMANTIC_REVIEW_REQUIRED",) or rel.get("STAPLE_reliability_flag") in ("SEMANTIC_REVIEW_REQUIRED",):
        parts.append("reviewer-confirmed systematic defect")
    return "; ".join(parts)
