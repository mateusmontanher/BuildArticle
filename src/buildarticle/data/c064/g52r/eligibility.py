"""G5.2-R Phase 5 (Agent E): preliminary subject eligibility and the Researcher Gate 2 decision package.

    .venv\\Scripts\\python.exe -m buildarticle.data.c064.g52r.eligibility [compute|package|all]

Nothing here freezes a policy. Every output is ``PROPOSED_NOT_FROZEN``; :func:`freeze_manifest` refuses
to run without an explicit researcher approval record and is never called by :func:`main`.

* ``compute`` (heavy): rebuilds the G5 evidence on the post-G5.1-R.1 annotations with
  :func:`recompute.evidence` (no G5 logic re-implemented), derives three reliability inputs for the two
  remediated subject/corpus pairs (spec 10.1), and runs ``g5.policy.run`` once per input inside
  :func:`recompute.redirect_g5_outputs` and ``outcome_guard.outcome_audit()``. As a control the same
  policy layer is run on the pre-G5.1-R snapshot and compared byte for byte with the historical G5
  scenario/matrix files, so that every membership change can be attributed to the annotation
  remediation (evidence) or to the reliability input (flag). ``data/processed/m1_1_c064_g5`` is
  hashed before and after and must be unchanged.
* ``package`` (light, reads phase-5 and phase-3 outputs only): preliminary eligibility matrix
  (38 rows), sensitivity reading (spec 10.2), scenario comparison and recommendation (10.4), the Gate 2
  package and the DRAFT policy manifest, and ``phase5/sanitized/dependencies.json`` in the format
  ``g52r/stale.py`` checks.

Sanitized outputs carry subject IDs and counts only. No outcome, label, answer, reference, held-out row,
population B, model or network call.
"""

from __future__ import annotations

import contextlib
import json
import sys
from collections import Counter
from collections.abc import Iterator, Mapping, Sequence
from pathlib import Path
from typing import Any

from buildarticle.data.c064 import outcome_guard
from buildarticle.data.c064.g5 import common as g5c
from buildarticle.data.c064.g5 import policy
from buildarticle.data.c064.g52r import baseline as bl
from buildarticle.data.c064.g52r import common as c
from buildarticle.data.c064.g52r import recompute as rc

PHASE5 = c.PHASE_DIRS["phase5"]
SAN = PHASE5 / "sanitized"
RES = PHASE5 / "restricted"
VARIANTS_DIR = SAN / "reliability_variants"
CONTROL_DIR = RES / "control_g5_policy_reproduction"
CHECKPOINT = PHASE5 / "checkpoint.json"
P3_SAN = c.PHASE_DIRS["phase3"] / "sanitized"
G5_SAN = c.G5_OUT / "sanitized"
SCHEMA = "c064-g52r-phase5-v1"
STATUS = "PROPOSED_NOT_FROZEN"
FIA, PNA = rc.FIA, rc.PNA
# The two remediated subject/corpus pairs whose flag is reassessed (spec 10.1).
REMEDIATED: tuple[tuple[str, str], ...] = ((FIA, "SLAM"), (PNA, "STAPLE"))
FLAG_ENUM = (
    "SEMANTIC_REVIEW_REQUIRED",
    "MINOR_CONCERNS",
    "NO_MATERIAL_CONCERN",
    "NO_REVIEW_EVIDENCE",
)
OPERATIONAL_ENUM = (
    "CANDIDATE_SHARED", "CANDIDATE_SLAM_ONLY", "BANK_ONLY", "SEMANTIC_REVIEW_REQUIRED", "INSUFFICIENT_SUPPORT",
)  # fmt: skip
PURPOSE_ENUM = ("CANDIDATE", "INSUFFICIENT_SUPPORT", "SEMANTIC_REVIEW_REQUIRED", "NOT_APPLICABLE")
PURPOSES = (
    "supervised_training",
    "predictive_evaluation",
    "recommendation_bank",
    "shared_operational",
)
SCENARIOS = tuple(policy.SCENARIOS)
# Reliability inputs (spec 10.1). The proposal (ii) is primary; (i) and (iii) show the consequences.
INPUTS: dict[str, str] = {
    "i_carryover_g5": "G5 flags carried over unchanged (SEMANTIC_REVIEW_REQUIRED retained for both pairs)",
    "ii_reassessed": "Agent E reassessment: MINOR_CONCERNS for both pairs (remediated, residual limitations)",
    "iii_retrospective_mechanical": "mechanical re-application of the G5 rule to the frozen G5 review vs the "
    "current production side (NO_MATERIAL_CONCERN; not an independent estimate)",
}  # fmt: skip
PRIMARY_INPUT = "ii_reassessed"
REASSESSED_FLAG = {(FIA, "SLAM"): "MINOR_CONCERNS", (PNA, "STAPLE"): "MINOR_CONCERNS"}
# G5 historical counts quoted by the specification (shared_operational categories + training).
G5_HISTORICAL_EXPECTED = {
    "A_permissive": {"training": 35, "shared": 29, "slam_only": 6, "bank_only": 3, "review": 0, "insufficient": 0},
    "B_intermediate": {"training": 26, "shared": 21, "slam_only": 5, "bank_only": 9, "review": 1, "insufficient": 2},
    "C_conservative": {"training": 13, "shared": 7, "slam_only": 6, "bank_only": 18, "review": 3, "insufficient": 4},
}  # fmt: skip
POLICY_FILES = (
    "proposed_eligibility_scenarios.json", "subject_decision_matrix.csv", "sensitivity_analysis.csv",
    "subject_support_grid.csv",
)  # fmt: skip


# ============================================================================== small helpers
def checkpoint(done: str, **info: Any) -> None:
    doc: dict[str, Any] = (
        c.read_json(CHECKPOINT) if CHECKPOINT.exists() else {"schema": SCHEMA, "tasks": {}}
    )
    doc["tasks"][done] = {"completed_at": c.utc_now(), **info}
    doc["updated_at"] = c.utc_now()
    g5c.write_json(CHECKPOINT, doc)


def _root(p: Path) -> str:
    return str(p).replace("\\", "/").lower().rstrip("/") + "/"


@contextlib.contextmanager
def phase5_write_guard() -> Iterator[dict[str, Any]]:
    """``recompute.write_guard`` re-targeted: phase 5 writable, phase 3 (Agent D) protected."""
    with rc.write_guard() as st:
        st["roots"] = tuple(r for r in st["roots"] if r != _root(PHASE5)) + (
            _root(c.PHASE_DIRS["phase3"]),
        )
        yield st


def status_counts(statuses: Mapping[str, Mapping[str, str]]) -> dict[str, int]:
    """G5 summary counts of one scenario: training candidates + shared_operational categories."""
    op = Counter(v["shared_operational"] for v in statuses.values())
    return {
        "training": sum(v["supervised_training"] == "CANDIDATE" for v in statuses.values()),
        "shared": op["CANDIDATE_SHARED"],
        "slam_only": op["CANDIDATE_SLAM_ONLY"],
        "bank_only": op["BANK_ONLY"],
        "review": op["SEMANTIC_REVIEW_REQUIRED"],
        "insufficient": op["INSUFFICIENT_SUPPORT"],
    }


def statuses_from_matrix(rows: Sequence[Mapping[str, Any]]) -> dict[str, dict[str, dict[str, str]]]:
    """``{scenario: {subject: {purpose: status}}}`` from a G5 ``subject_decision_matrix``."""
    return {
        n: {str(r["subject_id"]): {p: str(r[f"{n}_{p}"]) for p in PURPOSES} for r in rows}
        for n in SCENARIOS
    }


def reliability_inputs(
    retro: Sequence[Mapping[str, Any]], g5_original: Sequence[Mapping[str, Any]]
) -> tuple[dict[str, list[dict[str, Any]]], list[dict[str, Any]]]:
    """The three reliability inputs, plus every flag change outside the two remediated pairs.

    Each input is the retrospective (current) reliability table in which only the flags of the two
    remediated subject/corpus pairs differ: (i) G5 flag, (ii) reassessed flag, (iii) mechanical flag.
    """
    g5 = {str(r["subject_id"]): r for r in g5_original}
    others = []
    for r in retro:
        s = str(r["subject_id"])
        for corpus in ("SLAM", "STAPLE"):
            k = f"{corpus}_reliability_flag"
            if (s, corpus) not in REMEDIATED and r.get(k, "NA") != g5[s].get(k, "NA"):
                others.append(
                    {"subject_id": s, "corpus": corpus, "g5": g5[s].get(k), "current": r.get(k)}
                )
    out: dict[str, list[dict[str, Any]]] = {}
    for name in INPUTS:
        rows = []
        for r in retro:
            row = dict(r)
            s = str(r["subject_id"])
            for corpus in ("SLAM", "STAPLE"):
                if (s, corpus) not in REMEDIATED:
                    continue
                k = f"{corpus}_reliability_flag"
                if name == "i_carryover_g5":
                    row[k] = g5[s][k]
                elif name == "ii_reassessed":
                    row[k] = REASSESSED_FLAG[(s, corpus)]
            rows.append(row)
        out[name] = rows
    return out, others


def flags_of(
    rows: Sequence[Mapping[str, Any]], pairs: Sequence[tuple[str, str]] = REMEDIATED
) -> dict[str, str]:
    by = {str(r["subject_id"]): r for r in rows}
    return {f"{s}@{corpus}": str(by[s].get(f"{corpus}_reliability_flag")) for s, corpus in pairs}


def attribute_changes(
    hist: Mapping[str, Mapping[str, Mapping[str, str]]],
    by_input: Mapping[str, Mapping[str, Mapping[str, Mapping[str, str]]]],
) -> list[dict[str, Any]]:
    """Every (scenario, subject, purpose) status that differs from G5, attributed.

    G5 historical -> input (i) differs only by the evidence (annotation remediation; flags identical),
    input (i) -> (ii)/(iii) only by the reliability flag of the two remediated pairs.
    """
    out = []
    for n in SCENARIOS:
        for s in sorted(hist[n]):
            for p in PURPOSES:
                h = hist[n][s][p]
                i = by_input["i_carryover_g5"][n][s][p]
                for name in INPUTS:
                    v = by_input[name][n][s][p]
                    if v == h:
                        continue
                    if name == "i_carryover_g5":
                        cause = "EVIDENCE (annotation remediation)"
                    elif i == h:
                        cause = "RELIABILITY_INPUT"
                    elif v == i:
                        cause = "EVIDENCE (annotation remediation)"
                    else:
                        cause = "EVIDENCE + RELIABILITY_INPUT"
                    out.append({"scenario": n, "subject_id": s, "purpose": p, "reliability_input": name,
                                "g5_historical": h, "g52r_input_i": i, "g52r": v, "attribution": cause})  # fmt: skip
    return out


# ============================================================================== compute (heavy)
def _run_policy(
    ev: rc.Evidence, reliability: list[dict[str, Any]], san: Path, res: Path
) -> dict[str, Any]:
    args = list(ev.policy_args())
    args[4] = reliability
    with rc.redirect_g5_outputs(san, res):
        out: dict[str, Any] = policy.run(*args)
    return out


def compute() -> dict[str, Any]:
    started = c.utc_now()
    g5_before = rc.tree_hashes(c.G5_OUT)
    checkpoint("c0_g5_tree_hashed", files=len(g5_before))
    with outcome_guard.outcome_audit(), phase5_write_guard() as guard:
        d = rc.load_current()
        pop = rc.population_check(d)
        if not (pop["event_sets_equal"] and pop["partition_fingerprint_matches_approved"]):
            raise RuntimeError(
                "G5 event population differs from the approved partition protocol v1"
            )
        results = c.read_json(rc.G5_RESULTS)
        texts = rc.prompt_texts(d)
        ev = rc.evidence(d, results=results, texts=texts, label="current")
        ctl = rc.evidence(rc.with_store(d, rc.PRE_G51R_SNAPSHOT), results=results, texts=texts,
                          label="control_pre_g51r")  # fmt: skip
        del texts
        checkpoint("c1_evidence", events=len(d.slam.events), students=len(d.slam.students))
        inputs, other_changes = reliability_inputs(ev.reliability, ev.reliability_g5_original)
        # Control: G5 evidence + G5 flags must reproduce the historical G5 policy files byte for byte.
        ctl_out = _run_policy(ctl, ctl.reliability, CONTROL_DIR, CONTROL_DIR / "restricted")
        control: dict[str, dict[str, Any]] = {
            f: {
                "g5_sha256": c.sha256_file(G5_SAN / f),
                "control_sha256": c.sha256_file(CONTROL_DIR / f),
            }
            for f in POLICY_FILES
        }
        for v in control.values():
            v["byte_identical"] = v["g5_sha256"] == v["control_sha256"]
        outs: dict[str, dict[str, Any]] = {}
        for name, rel_rows in inputs.items():
            san = SAN if name == PRIMARY_INPUT else VARIANTS_DIR / name
            outs[name] = _run_policy(ev, rel_rows, san, RES / "policy_run" / name)
        checkpoint("c2_policy_runs", inputs=list(outs), control_byte_identical=all(
            v["byte_identical"] for v in control.values()))  # fmt: skip
        opened = list(guard["opened"])
        blocked = list(guard["blocked"])
    refused = list(outcome_guard.refused_events())
    g5_after = rc.tree_hashes(c.G5_OUT)
    g5_diff = rc.tree_diff(g5_before, g5_after)

    hist_rows = rc.read_csv(G5_SAN / "subject_decision_matrix.csv")
    hist = statuses_from_matrix(hist_rows)
    by_input = {n: statuses_from_matrix(o["matrix"]) for n, o in outs.items()}
    sens_identical = {
        f: c.sha256_file(SAN / f) == c.sha256_file(P3_SAN / f)
        for f in ("sensitivity_analysis.csv", "subject_support_grid.csv")
    }
    membership = {
        "schema": SCHEMA,
        "status": STATUS,
        "reliability_inputs": INPUTS,
        "primary_input": PRIMARY_INPUT,
        "remediated_pair_flags": {n: flags_of(r) for n, r in inputs.items()}
        | {"g5_historical": flags_of(ev.reliability_g5_original)},
        "other_flag_changes_vs_g5": other_changes,
        "g5_historical": {n: status_counts(hist[n]) for n in SCENARIOS},
        "g5_historical_matches_specification": {
            n: status_counts(hist[n]) == G5_HISTORICAL_EXPECTED[n] for n in SCENARIOS
        },
        "g52r": {name: {n: status_counts(by_input[name][n]) for n in SCENARIOS} for name in INPUTS},
        "lists": {
            name: {
                n: {
                    k: outs[name]["scenarios"][n][k]
                    for k in (
                        "training_candidates",
                        "shared_candidates",
                        "slam_only_candidates",
                        "bank_only",
                        "semantic_review_required",
                    )
                }
                for n in SCENARIOS
            }
            for name in INPUTS
        },  # fmt: skip
        "coverage": {
            name: {
                n: {
                    "training": outs[name]["scenarios"][n]["training_coverage"],
                    "shared": outs[name]["scenarios"][n]["shared_coverage"],
                }
                for n in SCENARIOS
            }
            for name in INPUTS
        },  # fmt: skip
        "g5_historical_coverage": {
            n: {"training": v["training_coverage"], "shared": v["shared_coverage"]}
            for n, v in c.read_json(G5_SAN / "proposed_eligibility_scenarios.json")[
                "scenarios"
            ].items()
        },
        "membership_changes_vs_g5": attribute_changes(hist, by_input),
        "statuses": {name: by_input[name] for name in INPUTS} | {"g5_historical": hist},
        "control_g5_policy_reproduction": {
            "method": "g5.policy.run on the pre-G5.1-R snapshot evidence with its own (G5) flags, outputs "
            "redirected to phase5/restricted; compared with the historical G5 files",
            "files": control,
            "all_byte_identical": all(v["byte_identical"] for v in control.values()),
            "summary": ctl_out["summary"],
        },
        "sensitivity_identical_to_phase3": sens_identical,
        "monotonicity": outs[PRIMARY_INPUT]["summary"]["monotonicity"],
    }
    g5c.write_json(SAN / "scenario_membership_by_reliability_input.json", membership)
    integrity = {
        "g5_tree": {"path": rc.rel(c.G5_OUT), **g5_diff},
        "g5_paths_restored": g5c.SANITIZED == c.G5_OUT / "sanitized" and g5c.RESTRICTED == c.G5_OUT / "restricted",
        "outcome_audit": {"wrapped": True, "refused_events": refused},
        "write_guard": {"blocked_write_attempts": blocked},
        "files_opened_under_data": opened,
        "forbidden_files_opened": [p for p in opened if bl.forbidden(p)],
        "population_check": {k: pop[k] for k in (
            "events_g5_loader", "students_g5_loader", "event_sets_equal", "student_sets_equal",
            "partition_fingerprint_matches_approved", "partition_semantic_fingerprint_recomputed")},
        "run": {"started_at": started, "finished_at": c.utc_now(), "python": sys.version.split()[0]},
    }  # fmt: skip
    g5c.write_json(SAN / "phase5_integrity.json", integrity)
    fails = [k for k, bad in (
        ("G5 tree changed", not g5_diff["unchanged"]), ("outcome refusals", refused), ("blocked writes", blocked),
        ("forbidden files opened", integrity["forbidden_files_opened"]),
        ("G5 paths not restored", not integrity["g5_paths_restored"]),
    ) if bad]  # fmt: skip
    if fails:
        raise RuntimeError(f"phase-5 integrity failure: {fails}")
    checkpoint("c3_membership", g5_tree_unchanged=True, control_byte_identical=membership[
        "control_g5_policy_reproduction"]["all_byte_identical"], counts=membership["g52r"])  # fmt: skip
    return membership


# ============================================================================== package (light)
RECOMMENDED_SCENARIO = "B_intermediate"
PHASE3_FP_AT_PHASE5 = "1193db25294f151702230bfcc80b948b32e10625687301a9b022912660e25bd2"
PHASE3_VOLATILE = (
    "dependencies.json",
    "stale_reconciliation_register.csv",
    "stale_reconciliation_summary.json",
)
SEMANTIC_EXCLUDED = ("semantic_fingerprint", "generated_at", "operational")
MANIFEST_SCHEMA = "c064-g52r-preliminary-eligibility-policy-v1"
FROZEN_STATUS = "PRELIMINARY_FROZEN"  # spec G5.2-R section 11 vocabulary
REQUIRED_DECISIONS = (
    "scenario",
    "reliability_input",
    "habias",
    "passive_voice",
    "attributive_adjective",
)
AXES = ("min_students", "min_exposures_per_student", "min_active_days", "min_staple_exercises")
PASSIVE, ATTRIBUTIVE = rc.PASSIVE, rc.ATTRIBUTIVE
NEAR_BAND = (0.8, 1.25)
NOT_ESTABLISHED = (
    "definitive supervised eligibility of any subject",
    "sufficient correct/incorrect outcome support per subject (no outcome was read in G5 or G5.2-R)",
    "authorisation to train any model",
)
SUBJECT_TO = (
    "G6/G7 evidence (outcome support, multilabel attribution method, model-level evaluation)"
)


def _num(x: Any) -> float | None:
    if x in (None, "", "NA", "None"):
        return None
    return float(x)


def _int(x: Any) -> int:
    v = _num(x)
    return 0 if v is None else int(v)


def load_phase3() -> dict[str, dict[str, dict[str, str]]]:
    files = {
        "cov": "subject_coverage.csv", "expo": "student_subject_exposure_summary.csv",
        "temp": "temporal_support.csv", "conc": "exposure_concentration.csv",
        "hor": "horizon_exposure_support.csv", "cc": "cross_corpus_compatibility.csv",
        "attr": "multilabel_attribution_risk.csv", "grid": "subject_support_grid.csv",
    }  # fmt: skip
    return {k: {r["subject_id"]: r for r in rc.read_csv(P3_SAN / f)} for k, f in files.items()}


def redundancy_by_subject(rows: Sequence[Mapping[str, str]]) -> dict[str, dict[str, Any]]:
    """Redundancy flags per subject: G5 policy-level (SLAM prompt, strong flags) and all levels."""
    strong = ("identical_columns", "jaccard_ge_0.9", "containment_ge_0.95")
    out: dict[str, dict[str, Any]] = {}
    for r in rows:
        fl = json.loads(r["flags"])
        for a, b in ((r["subject_a"], r["subject_b"]), (r["subject_b"], r["subject_a"])):
            d = out.setdefault(a, {"all_levels": 0, "strong_slam_prompt": []})
            d["all_levels"] += 1
            if r["level"] == "SLAM_prompt" and any(x in fl for x in strong):
                d["strong_slam_prompt"].append(f"{b} ({', '.join(fl)})")
    return out


def margin(grid_row: Mapping[str, str], sc: Mapping[str, Any]) -> float:
    e, d = sc["min_exposures_per_student"], sc["min_active_days"]
    return _int(grid_row[f"students_n_ge_{e}_days_ge_{d}"]) / float(sc["min_students"])


# ------------------------------------------------------------------------------ sensitivity (10.2)
def sensitivity_reading(rows: Sequence[Mapping[str, str]]) -> dict[str, Any]:
    """Completeness, monotonicity and neighbouring cells of each scenario on the phase-3 144-cell grid."""
    from itertools import product

    g = g5c.CONFIG["sensitivity_grid"]
    axes = [list(g[a]) for a in AXES]
    parsed: list[dict[str, Any]] = [{**r, **{a: int(r[a]) for a in AXES},
               "training_subjects_retained": int(r["training_subjects_retained"]),
               "shared_subjects_retained": int(r["shared_subjects_retained"]),
               "bank_subjects_retained": int(r["bank_subjects_retained"])} for r in rows]  # fmt: skip
    keys = [tuple(int(r[a]) for a in AXES) for r in parsed]
    complete = (
        len(parsed) == 144 and set(keys) == set(product(*axes)) and len(set(keys)) == len(keys)
    )
    mono = policy.monotonicity(parsed)
    idx = {k: r for k, r in zip(keys, parsed, strict=True)}

    def cell(k: tuple[int, ...]) -> dict[str, Any]:
        r = idx[k]
        return {"cell": dict(zip(AXES, k, strict=True)), "training": r["training_subjects_retained"],
                "shared": r["shared_subjects_retained"], "bank": r["bank_subjects_retained"],
                "slam_event_coverage": round(float(r["slam_event_coverage"]), 6),
                "shared_slam_event_coverage": round(float(r["shared_slam_event_coverage"]), 6),
                "excluded": json.loads(r["training_subjects_excluded"])}  # fmt: skip

    per: dict[str, Any] = {}
    for n, sc in policy.SCENARIOS.items():
        k0 = tuple(int(sc[a]) for a in AXES)
        neigh = []
        for i, a in enumerate(AXES):
            j = axes[i].index(k0[i])
            for jj in (j - 1, j + 1):
                if 0 <= jj < len(axes[i]):
                    k = list(k0)
                    k[i] = axes[i][jj]
                    neigh.append({"axis": a, "value": axes[i][jj], **cell(tuple(k))})
        days5 = cell((k0[0], k0[1], 5, k0[3])) if k0[2] != 5 else None
        tr = [x["training"] for x in neigh]
        per[n] = {"cell": cell(k0), "neighbours": neigh, "neighbour_training_range": [min(tr), max(tr)],
                  "days_ge_5_step": days5}  # fmt: skip
    return {"cells": len(parsed), "complete": complete, "monotonicity": mono, "scenarios": per,
            "note": "support-only probe (G5 sensitivity grid): no semantic or concentration gate; scenario "
                    "membership with those gates is reported separately"}  # fmt: skip


# ------------------------------------------------------------------------------ reliability (10.1)
def reliability_reassessment(
    m: Mapping[str, Any], rr: Mapping[str, Any], scope: Mapping[str, Any]
) -> dict[str, Any]:
    added = scope["added"]
    res = rr["5_g51r1_same_model_consistency"]["group_a_dispositions_by_corpus_decision"]
    ctrl = rr["6_difficult_controls_group_c"]["by_corpus_kind"]
    g5div = rr["3_retrospective_agreement_after_correction"]["remediated_subject_divergences"][
        "g5_original"
    ]
    common_limits = [
        "no human validation and no cross-family model validation (G5.1-R and G5.1-R.1 used the same reviewer model)",
        "Group B consistency 30/30 is same-model consistency, not independent validation",
        "one discovery heuristic per defect beyond the G5 regex (spaCy-sm); prompts found by neither were never "
        "reviewed, so the corpus-wide residual omission rate is unknown",
        "the mechanical retrospective flag (NO_MATERIAL_CONCERN) re-scores the frozen G5 review against a "
        "production side that was corrected FROM that review: it is not independent evidence",
    ]  # fmt: skip
    per = {
        f"{FIA}@SLAM": {
            "g5_flag": "SEMANTIC_REVIEW_REQUIRED",
            "g5_evidence": g5div[f"{FIA}@SLAM"],
            "remediation_added": {k: v for k, v in added.items() if k.endswith(f"SLAM|{FIA}")},
            "g51r1_residual": {k: v for k, v in res.items() if k.startswith("SLAM|")},
            "difficult_controls": {k: ctrl[k] for k in ctrl if k.startswith("SLAM|")},
            "specific_limitations": [
                "1 residual case (the pluperfect auxiliary 'Habías') decided AMBIGUOUS and NOT applied: "
                "pluperfect-exclusion rule vs address-subject definition; annotation kept as is",
                "residual spaCy pattern SLAM_FIA_2sg_without_tu: 16 reviewed, 7 applied, 8 already correct, 1 unresolved",
            ],
            "mechanical_retrospective_flag": "NO_MATERIAL_CONCERN",
            "proposed_flag": REASSESSED_FLAG[(FIA, "SLAM")],
        },
        f"{PNA}@STAPLE": {
            "g5_flag": "SEMANTIC_REVIEW_REQUIRED",
            "g5_evidence": g5div[f"{PNA}@STAPLE"],
            "remediation_added": {k: v for k, v in added.items() if k.endswith(f"STAPLE|{PNA}")},
            "g51r1_residual": {k: v for k, v in res.items() if k.startswith("STAPLE|")},
            "difficult_controls": {k: ctrl[k] for k in ctrl if k.startswith("STAPLE|")},
            "specific_limitations": [
                "STAPLE ambiguous controls: strict pass 1/3 (lenient 3/3, 0 failures): the reviewer resolves "
                "ambiguous 3sg-agreement cases more decisively than intended",
                "residual spaCy pattern STAPLE_PNA_lexical_3sg_s: 3 reviewed, 1 applied, 2 already correct",
            ],
            "mechanical_retrospective_flag": "NO_MATERIAL_CONCERN",
            "proposed_flag": REASSESSED_FLAG[(PNA, "STAPLE")],
        },
    }
    for k, v in per.items():
        s = k.split("@")[0]
        v["common_limitations"] = common_limits
        v["rationale"] = (
            "the systematic omission that triggered SEMANTIC_REVIEW_REQUIRED was remediated (blinded targeted "
            "review + same-model consistency check; the reviewed G5 divergences are now 0), so the defect is no "
            "longer an open, unquantified systematic pattern; but remediation evidence is AI-only, same-model, "
            "single-heuristic and retrieval-bounded, with residual limitations listed. Under the G5 rule "
            "vocabulary that is MINOR_CONCERNS (>= 1 confirmed defect / residual limitation), not "
            "NO_MATERIAL_CONCERN. The restriction is therefore NOT removed automatically: scenario C still "
            "blocks the pair, and the researcher chooses the input."
        )  # fmt: skip
        v["scenario_status_by_input"] = {
            name: {n: m["statuses"][name][n][s] for n in SCENARIOS} for name in INPUTS
        }
    return {
        "status": STATUS,
        "flag_vocabulary": list(FLAG_ENUM),
        "g5_rule": c.read_json(G5_SAN / "semantic_reliability_rule.json")["rule"],
        "pairs": per,
        "other_flag_changes_vs_g5": m["other_flag_changes_vs_g5"],
        "other_subjects": "every other subject keeps its G5 flag; the phase-3 mechanical re-application changed "
        "no other flag; the 8 G5 proposals outside the remediated scope were not applied",
        "primary_input": PRIMARY_INPUT,
    }


# ------------------------------------------------------------------------------ matrix (10.3)
def _rationale_and_limits(s: str, st: Mapping[str, str], p3: Mapping[str, Mapping[str, Mapping[str, str]]],
                          flags: Mapping[str, str], red: Mapping[str, Any], sc: Mapping[str, Any]) -> tuple[str, str]:  # fmt: skip
    cov, grid, conc, hor, attr = (p3[k][s] for k in ("cov", "grid", "conc", "hor", "attr"))
    smin, e, d, xmin = (sc[a] for a in AXES)
    n_ed = _int(grid[f"students_n_ge_{e}_days_ge_{d}"])
    why: list[str] = []
    if st["supervised_training"] == "CANDIDATE":
        why.append(
            f"training CANDIDATE: {n_ed} students with >= {e} exposures on >= {d} days (>= {smin})"
        )
    elif st["supervised_training"] == "INSUFFICIENT_SUPPORT":
        why.append("no SLAM training exposure" if _int(cov["slam_prompts"]) == 0 else
                   f"training excluded: {n_ed} students with >= {e} exposures on >= {d} days (< {smin})")  # fmt: skip
    else:
        why.append(f"training blocked by SLAM flag {flags['SLAM']}")
    if st["supervised_training"] == "CANDIDATE" and st["predictive_evaluation"] != "CANDIDATE":
        why.append(f"evaluation excluded: {hor['H10_students_with_prior_and_future_exposure_position']} students "
                   f"with prior+future H10 positions (< {smin})")  # fmt: skip
    if cov["applicable_en"] != "true":
        why.append("Spanish-specific: no STAPLE (en) bank")
    elif st["recommendation_bank"] == "INSUFFICIENT_SUPPORT":
        why.append(f"bank excluded: {cov['staple_exercises']} STAPLE exercises (< {xmin})")
    elif st["recommendation_bank"] == "SEMANTIC_REVIEW_REQUIRED":
        why.append(f"bank blocked by STAPLE flag {flags['STAPLE']}")
    else:
        why.append(f"bank CANDIDATE: {cov['staple_exercises']} STAPLE exercises")
    if cov["shared_recommendation_candidate"] != "true" and cov["applicable_en"] == "true":
        why.append(
            "not among the 32 shared candidates (frozen taxonomy decision): SLAM-only at most"
        )
    lim: list[str] = []
    r = margin(grid, sc)
    if NEAR_BAND[0] <= r < NEAR_BAND[1] and _int(cov["slam_prompts"]):
        lim.append(f"near the student threshold (ratio {r:.2f})")
    t10 = _num(conc["top10pct_students_share"])
    if t10 is not None and t10 >= 0.9:
        lim.append(f"exposure concentrated: top-10% students hold {t10:.0%} of exposures "
                   f"(N_eff {float(conc['n_eff_concentration']):.0f}, {cov['slam_students']} students reached)")  # fmt: skip
    if attr["risk"] == "HIGH":
        lim.append(
            f"multilabel attribution risk HIGH (exclusive event share {_num(attr['exclusive_event_share']) or 0:.2f})"
        )
    for p in ("SLAM", "STAPLE"):
        if flags[p] in ("MINOR_CONCERNS", "SEMANTIC_REVIEW_REQUIRED"):
            lim.append(f"{p} reliability {flags[p]}")
    if red["strong_slam_prompt"]:
        lim.append(
            f"redundancy: {len(red['strong_slam_prompt'])} strong SLAM-prompt overlap flag(s)"
        )
    if s == PASSIVE:
        lim.append(
            "G4 residual stative/eventive flag on one recovered STAPLE annotation; 0 SLAM annotations"
        )
    if s == FIA:
        lim.append("'Habías' ambiguity unresolved (annotation kept)")
    lim.append("AI-assisted annotation only")
    return "; ".join(why), "; ".join(lim)


def build_matrix(m: Mapping[str, Any], p3: Mapping[str, Mapping[str, Mapping[str, str]]],
                 red_rows: Sequence[Mapping[str, str]], rel_by_input: Mapping[str, Mapping[str, Mapping[str, str]]],
                 scenario: str = RECOMMENDED_SCENARIO) -> list[dict[str, Any]]:  # fmt: skip
    red = redundancy_by_subject(red_rows)
    sc = policy.SCENARIOS[scenario]
    pop = 1815
    rows = []
    for s in sorted(p3["cov"]):
        cov, expo, temp, conc, hor, cc, attr, grid = (p3[k][s] for k in
                                                       ("cov", "expo", "temp", "conc", "hor", "cc", "attr", "grid"))  # fmt: skip
        rd = red.get(s, {"all_levels": 0, "strong_slam_prompt": []})
        prim = m["statuses"][PRIMARY_INPUT]
        st = prim[scenario][s]
        flags = {p: rel_by_input[PRIMARY_INPUT][s][p] for p in ("SLAM", "STAPLE")}
        why, lim = _rationale_and_limits(s, st, p3, flags, rd, sc)
        row: dict[str, Any] = {
            "subject_id": s, "domain": cov["domain"],
            "slam_applicability": "APPLICABLE" if cov["applicable_es"] == "true" else "NOT_APPLICABLE",
            "slam_status": cov["slam_status"],
            "staple_applicability": "APPLICABLE" if cov["applicable_en"] == "true" else "NOT_APPLICABLE",
            "staple_status": cov["staple_status"],
            "cross_language_equivalence_status": cov["cross_language_equivalence_status"],
            "shared_recommendation_candidate": cov["shared_recommendation_candidate"],
            "cross_corpus_category": cc["recommendation_candidate_flag"],
            "observed_in_both": cc["observed_in_both"],
            **{f"reliability_{p.lower()}_{name.split('_')[0]}": rel_by_input[name][s][p]
               for p in ("SLAM", "STAPLE") for name in INPUTS},
            "slam_prompts": _int(cov["slam_prompts"]), "slam_items": _int(cov["slam_exercises"]),
            "staple_prompts": _int(cov["staple_prompts"]), "staple_items": _int(cov["staple_exercises"]),
            "slam_events": _int(cov["slam_events"]), "slam_students": _int(cov["slam_students"]),
            "students_ge5_exposures": _int(expo["students_ge_5_exposures"]),
            "frac_students_ge5_exposures": round(_int(expo["students_ge_5_exposures"]) / pop, 6),
            "students_ge3_active_days": _int(temp["students_ge_3_active_days"]),
            "frac_students_ge3_active_days": round(_int(temp["students_ge_3_active_days"]) / pop, 6),
            "students_ge5_exposures_and_ge3_days": _int(grid["students_n_ge_5_days_ge_3"]),
            "students_ge10_exposures_and_ge5_days": _int(grid["students_n_ge_10_days_ge_5"]),
            "active_days_median_exposed": _num(temp["active_days_median"]),
            "active_days_mean_exposed": _num(temp["active_days_mean"]),
            "h10_students_prior_and_future": _int(hor["H10_students_with_prior_and_future_exposure_position"]),
            "n_eff_concentration_index": _num(conc["n_eff_concentration"]),
            "top1pct_share": _num(conc["top1pct_students_share"]),
            "top5pct_share": _num(conc["top5pct_students_share"]),
            "top10pct_share": _num(conc["top10pct_students_share"]),
            "attribution_risk": attr["risk"],
            "exclusive_event_share": _num(attr["exclusive_event_share"]),
            "redundancy_flags_all_levels": rd["all_levels"],
            "redundancy_strong_slam_prompt": "; ".join(rd["strong_slam_prompt"]) or "none",
            **{f"{n}_{name.split('_')[0]}": m["statuses"][name][n][s]["shared_operational"]
               for name in INPUTS for n in SCENARIOS},
            "g5_historical_B": m["statuses"]["g5_historical"]["B_intermediate"][s]["shared_operational"],
            f"{scenario}_student_margin": round(margin(grid, sc), 4),
            "recommended_scenario": scenario,
            "preliminary_training_eligibility": st["supervised_training"],
            "preliminary_evaluation_eligibility": st["predictive_evaluation"],
            "preliminary_bank_eligibility": st["recommendation_bank"],
            "category": st["shared_operational"],
            "rationale": why,
            "remaining_limitations": lim,
            "policy_status": STATUS,
        }  # fmt: skip
        rows.append(row)
    return rows


def matrix_problems(rows: Sequence[Mapping[str, Any]], n_subjects: int = 38) -> list[str]:
    """Completeness checks: one row per subject, every status in its G5 enum, no empty cell."""
    bad = []
    if len(rows) != n_subjects or len({r["subject_id"] for r in rows}) != n_subjects:
        bad.append(f"expected {n_subjects} unique subjects, got {len(rows)}")
    for r in rows:
        if r["category"] not in OPERATIONAL_ENUM:
            bad.append(f"{r['subject_id']}: category {r['category']!r}")
        for k in ("preliminary_training_eligibility", "preliminary_evaluation_eligibility",
                  "preliminary_bank_eligibility"):  # fmt: skip
            if r[k] not in PURPOSE_ENUM:
                bad.append(f"{r['subject_id']}: {k} {r[k]!r}")
        for k, v in r.items():
            if k.startswith("reliability_") and v not in (*FLAG_ENUM, "NA", "NOT_APPLICABLE"):
                bad.append(f"{r['subject_id']}: {k} {v!r}")
            if k not in ("n_eff_concentration_index", "top1pct_share", "top5pct_share", "top10pct_share",
                         "active_days_median_exposed", "active_days_mean_exposed", "exclusive_event_share") and (
                v is None or v == ""
            ):  # fmt: skip
                bad.append(f"{r['subject_id']}: empty {k}")
        if r["policy_status"] != STATUS:
            bad.append(f"{r['subject_id']}: policy_status")
    return bad


# ------------------------------------------------------------------------------ scenario comparison (10.4)
def scenario_features(statuses: Mapping[str, Mapping[str, str]], p3: Mapping[str, Mapping[str, Mapping[str, str]]],
                      rel: Mapping[str, Mapping[str, str]], coverage: Mapping[str, Any], red_rows: Sequence[Mapping[str, str]],
                      sc: Mapping[str, Any]) -> dict[str, Any]:  # fmt: skip
    train = sorted(s for s, v in statuses.items() if v["supervised_training"] == "CANDIDATE")
    bank = sorted(s for s, v in statuses.items() if v["recommendation_bank"] == "CANDIDATE")
    ev = sorted(s for s, v in statuses.items() if v["predictive_evaluation"] == "CANDIDATE")
    cov, grid, conc, attr = p3["cov"], p3["grid"], p3["conc"], p3["attr"]

    def med(xs: list[float]) -> float | None:
        xs = sorted(xs)
        return (
            None
            if not xs
            else (
                xs[len(xs) // 2] if len(xs) % 2 else (xs[len(xs) // 2 - 1] + xs[len(xs) // 2]) / 2
            )
        )

    n53 = [float(_int(grid[s]["students_n_ge_5_days_ge_3"])) for s in train]
    neff = [float(_num(conc[s]["n_eff_concentration"]) or 0) for s in train]
    strong = ("identical_columns", "jaccard_ge_0.9", "containment_ge_0.95")
    tset = set(train)
    red_pairs = sorted({f"{r['subject_a']}~{r['subject_b']}" for r in red_rows if r["level"] == "SLAM_prompt"
                        and r["subject_a"] in tset and r["subject_b"] in tset and any(x in json.loads(r["flags"]) for x in strong)})  # fmt: skip
    rare = {
        s
        for s in cov
        if (_num(cov[s]["slam_prompt_prevalence"]) or 0) > 0
        and (_num(cov[s]["slam_prompt_prevalence"]) or 0) < 0.01
    }
    return {
        "training": len(train), "evaluation": len(ev), "bank": len(bank),
        "training_events_sum_multilabel": sum(_int(cov[s]["slam_events"]) for s in train),
        "training_coverage_union": coverage["training"], "shared_coverage_union": coverage["shared"],
        "students_ge5_exp_ge3_days_min": min(n53) if n53 else None,
        "students_ge5_exp_ge3_days_median": med(n53),
        "n_eff_min": round(min(neff), 1) if neff else None, "n_eff_median": round(med(neff) or 0, 1),
        "training_with_top10_share_ge_0.9": sorted(s for s in train if (_num(conc[s]["top10pct_students_share"]) or 0) >= 0.9),
        "training_reaching_lt_500_students": sorted(s for s in train if _int(cov[s]["slam_students"]) < 500),
        "rare_training_retained": f"{len(tset & rare)}/{len(rare)}",
        "language_specific_training_retained": sorted(s for s in train if cov[s]["applicable_en"] != "true"),
        "training_with_slam_minor_concerns": sorted(s for s in train if rel[s]["SLAM"] == "MINOR_CONCERNS"),
        "bank_with_staple_minor_concerns": sorted(s for s in bank if rel[s]["STAPLE"] == "MINOR_CONCERNS"),
        "training_attribution_risk_high": sum(attr[s]["risk"] == "HIGH" for s in train),
        "strong_redundancy_pairs_within_training": red_pairs,
        "near_threshold_training_retained": sorted(
            s for s in train if 1.0 <= margin(grid[s], sc) < NEAR_BAND[1]),
        "near_threshold_training_excluded": sorted(
            s for s in statuses if NEAR_BAND[0] <= margin(grid[s], sc) < 1.0),
        "bank_min_staple_exercises": min((_int(cov[s]["staple_exercises"]) for s in bank), default=None),
    }  # fmt: skip


def c_exclusion_decomposition(m: Mapping[str, Any], p3: Mapping[str, Mapping[str, Mapping[str, str]]],
                              rel: Mapping[str, Mapping[str, str]]) -> dict[str, Any]:  # fmt: skip
    """Why each scenario-B training/bank candidate is not one in scenario C (primary input)."""
    sb = m["statuses"][PRIMARY_INPUT]["B_intermediate"]
    scs = m["statuses"][PRIMARY_INPUT]["C_conservative"]
    c_sc = policy.SCENARIOS["C_conservative"]
    out: dict[str, Any] = {"training": {}, "bank": {}}
    for s in sorted(sb):
        if (
            sb[s]["supervised_training"] == "CANDIDATE"
            and scs[s]["supervised_training"] != "CANDIDATE"
        ):
            reasons = []
            if _int(p3["grid"][s]["students_n_ge_10_days_ge_5"]) < c_sc["min_students"]:
                reasons.append(
                    f"support: {p3['grid'][s]['students_n_ge_10_days_ge_5']} students with >= 10 exposures on >= 5 days"
                )
            elif (_num(p3["conc"][s]["n_eff_concentration"]) or 0) < c_sc["min_students"]:
                reasons.append(
                    f"concentration: N_eff {float(p3['conc'][s]['n_eff_concentration']):.0f} < 200"
                )
            if rel[s]["SLAM"] in ("MINOR_CONCERNS", "SEMANTIC_REVIEW_REQUIRED"):
                reasons.append(f"semantic gate: SLAM {rel[s]['SLAM']}")
            out["training"][s] = reasons
        if (
            sb[s]["recommendation_bank"] == "CANDIDATE"
            and scs[s]["recommendation_bank"] != "CANDIDATE"
        ):
            reasons = []
            if _int(p3["cov"][s]["staple_exercises"]) < c_sc["min_staple_exercises"]:
                reasons.append(f"support: {p3['cov'][s]['staple_exercises']} STAPLE exercises")
            if rel[s]["STAPLE"] in ("MINOR_CONCERNS", "SEMANTIC_REVIEW_REQUIRED"):
                reasons.append(f"semantic gate: STAPLE {rel[s]['STAPLE']}")
            out["bank"][s] = reasons
    cnt: Counter[str] = Counter()
    for kind in ("training", "bank"):
        for rs in out[kind].values():
            for r in rs:
                cnt[f"{kind}:{r.split(':')[0]}"] += 1
            if len(rs) > 1:
                cnt[f"{kind}:multiple"] += 1
    out["counts"] = dict(sorted(cnt.items()))
    return out


RECOMMENDATION_RATIONALE = (
    "B_intermediate under reliability input (ii) is recommended after comparing A, B and C on the evidence below, "
    "not by default. (1) Coverage: A retains 8 more training subjects than B but adds essentially no unit coverage "
    "(training union event coverage {a_ev:.4%} vs {b_ev:.4%}; prompt {a_pr:.4%} vs {b_pr:.4%}) because their prompts are "
    "almost always co-labelled with retained subjects; C loses {c_loss:.1f} points of shared event coverage and "
    "{c_bank_loss:.1f} points of STAPLE exercise coverage. (2) Longitudinal support: every B training subject has >= 100 "
    "students with >= 5 exposures over >= 3 active days (minimum {b_min:.0f}); A only asks for 25 students with >= 2 "
    "exposures on >= 2 days, and its weakest retained subject has {a_min:.0f} such students, i.e. A's extra subjects "
    "would be learned from a handful of learners. (3) Concentration / bias towards highly active students: A retains "
    "{a_conc} training subjects whose top-10% students hold >= 90% of the exposures, B {b_conc} "
    "(tense_aspect.past_simple, kept with an explicit limitation); C's concentration gate excludes {c_conc} subject(s) "
    "beyond its support gate. (4) Semantic reliability: C's gate also blocks MINOR_CONCERNS, which the G5 rule "
    "assigns after a single adjudicated divergence in a ~100-prompt AI-vs-AI review; it accounts for {c_sem} of the "
    "{c_total} B->C exclusions (training + bank; support accounts for {c_sup}) and turns well-supported subjects into "
    "bank-only or review categories on weak evidence. B blocks only SEMANTIC_REVIEW_REQUIRED (systematic defects), "
    "which under input (ii) leaves no subject blocked. (5) Sensitivity: B's neighbouring grid cells keep "
    "{b_lo}-{b_hi} training subjects and the 'days >= 5' step drops B to {b_d5}; the subjects that move are listed "
    "as near-threshold limitations rather than excluded, so no threshold is tuned to a curriculum size. "
    "(6) Trade-off acknowledged: B is biased towards common subjects (it keeps {b_rare} rare subjects for training "
    "vs {a_rare} in A); the rare subjects it drops stay available as bank-only, where the STAPLE bank supports them. "
    "B is therefore the least arbitrary compromise: it requires genuine repeated, multi-session exposure without "
    "letting a noisy semantic criterion or a few very active students decide membership."
)


def recommendation(m: Mapping[str, Any], feats: Mapping[str, Mapping[str, Any]], sens: Mapping[str, Any],
                   cdec: Mapping[str, Any]) -> dict[str, Any]:  # fmt: skip
    a, b, cc = (feats[n] for n in SCENARIOS)
    text = RECOMMENDATION_RATIONALE.format(
        a_ev=a["training_coverage_union"]["event_coverage"], b_ev=b["training_coverage_union"]["event_coverage"],
        a_pr=a["training_coverage_union"]["prompt_coverage"], b_pr=b["training_coverage_union"]["prompt_coverage"],
        c_loss=100 * (b["shared_coverage_union"]["event_coverage"] - cc["shared_coverage_union"]["event_coverage"]),
        c_bank_loss=100 * (b["shared_coverage_union"]["staple_exercise_coverage"]
                           - cc["shared_coverage_union"]["staple_exercise_coverage"]),
        b_min=b["students_ge5_exp_ge3_days_min"], a_min=a["students_ge5_exp_ge3_days_min"],
        a_conc=len(a["training_with_top10_share_ge_0.9"]), b_conc=len(b["training_with_top10_share_ge_0.9"]),
        c_sem=sum(v for k, v in cdec["counts"].items() if "semantic gate" in k),
        c_sup=sum(v for k, v in cdec["counts"].items() if k.endswith(":support")),
        c_conc=sum(v for k, v in cdec["counts"].items() if k.endswith(":concentration")),
        c_total=len(cdec["training"]) + len(cdec["bank"]),
        a_rare=a["rare_training_retained"], b_rare=b["rare_training_retained"],
        b_lo=sens["scenarios"]["B_intermediate"]["neighbour_training_range"][0],
        b_hi=sens["scenarios"]["B_intermediate"]["neighbour_training_range"][1],
        b_d5=sens["scenarios"]["B_intermediate"]["days_ge_5_step"]["training"],
    )  # fmt: skip
    return {"recommended_scenario": RECOMMENDED_SCENARIO, "reliability_input": PRIMARY_INPUT, "rationale": text,
            "not_optimised_for_curriculum_size": True, "status": STATUS}  # fmt: skip


# ------------------------------------------------------------------------------ manifest / freeze guard
def semantic_fingerprint(doc: Mapping[str, Any]) -> str:
    return rc.fp({k: v for k, v in doc.items() if k not in SEMANTIC_EXCLUDED})


def build_manifest(m: Mapping[str, Any], matrix: Sequence[Mapping[str, Any]], rel_primary: Mapping[str, Mapping[str, str]],
                   deps: Mapping[str, Any], rec: Mapping[str, Any], operational: Mapping[str, Any]) -> dict[str, Any]:  # fmt: skip
    sc = policy.SCENARIOS[RECOMMENDED_SCENARIO]
    lists = m["lists"][PRIMARY_INPUT][RECOMMENDED_SCENARIO]
    doc: dict[str, Any] = {
        "schema": MANIFEST_SCHEMA,
        "status": STATUS,
        "freezable_only_with": "an explicit researcher approval record (freeze_manifest); nothing is frozen here",
        "recommended_scenario": RECOMMENDED_SCENARIO,
        "thresholds": {k: v for k, v in sc.items() if k != "rationale"},
        "scenario_definitions_source": "src/buildarticle/data/c064/g5/policy.py SCENARIOS (unchanged)",
        "reliability_input": {
            "id": PRIMARY_INPUT,
            "description": INPUTS[PRIMARY_INPUT],
            "remediated_pair_flags": m["remediated_pair_flags"][PRIMARY_INPUT],
            "alternatives": {k: v for k, v in INPUTS.items() if k != PRIMARY_INPUT},
        },  # fmt: skip
        "reliability_flags": {s: dict(v) for s, v in sorted(rel_primary.items())},
        "counts": m["g52r"][PRIMARY_INPUT][RECOMMENDED_SCENARIO],
        "lists": lists,
        "dispositions": {
            r["subject_id"]: {
                "training": r["preliminary_training_eligibility"],
                "evaluation": r["preliminary_evaluation_eligibility"],
                "bank": r["preliminary_bank_eligibility"],
                "category": r["category"],
            }
            for r in matrix
        },  # fmt: skip
        "recommendation_rationale": rec["rationale"],
        "open_researcher_decisions": list(REQUIRED_DECISIONS),
        "does_not_establish": list(NOT_ESTABLISHED),
        "subject_to": SUBJECT_TO,
        "dependencies": dict(deps),
    }
    doc["semantic_fingerprint"] = {"algorithm": "sha256 of canonical JSON (sorted keys, compact) without "
                                                f"{list(SEMANTIC_EXCLUDED)}", "value": semantic_fingerprint(doc)}  # fmt: skip
    doc["generated_at"] = c.utc_now()
    doc["operational"] = dict(operational)
    return doc


def freeze_manifest(draft: Mapping[str, Any], approval: Mapping[str, Any] | None) -> dict[str, Any]:
    """Return the frozen form of ``draft``; refuses without an explicit, matching approval record.

    The approval record must say ``decision == "APPROVED"``, name the approver and time, carry the
    sha256 of the researcher's verbatim answer, quote the draft's semantic fingerprint and contain every
    decision in :data:`REQUIRED_DECISIONS`. Nothing in this module calls it.
    """
    if draft.get("status") != STATUS:
        raise PermissionError(f"draft status is {draft.get('status')!r}, expected {STATUS}")
    value = draft.get("semantic_fingerprint", {}).get("value")
    if value != semantic_fingerprint(draft):
        raise PermissionError("draft semantic fingerprint does not match its content")
    if not approval:
        raise PermissionError("refusing to freeze: no researcher approval record")
    missing = [k for k in ("decision", "approved_by", "approved_at", "verbatim_answer_sha256",
                           "approved_semantic_fingerprint", "decisions") if not approval.get(k)]  # fmt: skip
    if missing:
        raise PermissionError(f"refusing to freeze: approval record lacks {missing}")
    if approval["decision"] != "APPROVED":
        raise PermissionError(f"refusing to freeze: decision is {approval['decision']!r}")
    if approval["approved_semantic_fingerprint"] != value:
        raise PermissionError("refusing to freeze: approval refers to a different draft")
    undecided = [k for k in REQUIRED_DECISIONS if k not in approval["decisions"]]
    if undecided:
        raise PermissionError(f"refusing to freeze: undecided {undecided}")
    frozen = {k: v for k, v in draft.items() if k not in SEMANTIC_EXCLUDED}
    frozen["status"] = FROZEN_STATUS
    frozen["researcher_approval"] = dict(approval)
    frozen["semantic_fingerprint"] = {"value": semantic_fingerprint(frozen), "draft_value": value}
    return frozen


# ------------------------------------------------------------------------------ dependencies
def phase3_evidence_fingerprint() -> str:
    return str(rc.files_fingerprint(P3_SAN, exclude=PHASE3_VOLATILE)["fingerprint"])


def dependencies(current: Mapping[str, Any]) -> dict[str, Any]:
    p3 = c.read_json(P3_SAN / "dependencies.json")
    for k in ("A1", "A2"):
        for f in ("record_fingerprint", "subject_set_fingerprint"):
            if current["annotation_fingerprints"][k][f] != p3["annotation_fingerprints"][k][f]:
                raise RuntimeError(f"live annotation fingerprint {k}.{f} differs from phase 3")
    if current["partition_protocol_fingerprint"] != p3["partition_protocol_fingerprint"]:
        raise RuntimeError("partition protocol fingerprint differs from phase 3")
    return {
        "annotation_fingerprints": {
            "A1": {k: current["annotation_fingerprints"]["A1"][k] for k in ("record_fingerprint", "subject_set_fingerprint", "prompts")},
            "A2": {k: current["annotation_fingerprints"]["A2"][k] for k in ("record_fingerprint", "subject_set_fingerprint", "prompts")},
            "database_logical_fingerprint": p3["annotation_fingerprints"]["database_logical_fingerprint"],
            "record_revisions": p3["annotation_fingerprints"]["record_revisions"],
        },
        "taxonomy": {"version": c.TAXONOMY_VERSION, "sha256": current["taxonomy"]["sha256"]},
        "partition_protocol_fingerprint": current["partition_protocol_fingerprint"],
        "partition_protocol_status": p3["partition_protocol_status"],
        "baseline_fingerprint": p3["baseline_fingerprint"],
        "store_physical_sha256": p3["store_physical_sha256"],
        "g5_config_fingerprint": g5c.config_fingerprint(),
        "phase3_sanitized_fingerprint": PHASE3_FP_AT_PHASE5,
        "phase3_evidence_fingerprint": phase3_evidence_fingerprint(),
        "phase5_membership_sha256": c.sha256_file(SAN / "scenario_membership_by_reliability_input.json"),
    }  # fmt: skip


# ------------------------------------------------------------------------------ markdown
def _pct(x: Any) -> str:
    return "NA" if x is None else f"{float(x):.1%}"


def _md_table(head: Sequence[str], rows: Sequence[Sequence[Any]]) -> list[str]:
    out = ["| " + " | ".join(head) + " |", "|" + "|".join("---" for _ in head) + "|"]
    out += ["| " + " | ".join("" if v is None else str(v) for v in r) + " |" for r in rows]
    return out


def package_md(m: Mapping[str, Any], rea: Mapping[str, Any], sens: Mapping[str, Any], feats: Mapping[str, Mapping[str, Any]],
               cdec: Mapping[str, Any], rec: Mapping[str, Any], matrix: Sequence[Mapping[str, Any]],
               manifest: Mapping[str, Any], special: Mapping[str, Any]) -> str:  # fmt: skip
    L: list[str] = [
        "# G5.2-R Phase 5 — Researcher Gate 2 decision package (preliminary subject eligibility)",
        "",
        f"Status: **{STATUS}**. Nothing is frozen. Draft manifest `preliminary_policy_manifest_DRAFT.json`, semantic "
        f"fingerprint `{manifest['semantic_fingerprint']['value']}`. Sanitized: subject IDs and counts only.",
        "",
        "Scenarios A/B/C are exactly the G5 definitions (`g5/policy.py`, unchanged); membership is computed by "
        "`g5.policy.run` on the post-G5.1-R.1 evidence (Policy B training population: 535,638 events / 1,815 "
        "students). Control: the same policy layer on the pre-G5.1-R snapshot reproduces the historical G5 "
        f"scenario and matrix files byte for byte ({m['control_g5_policy_reproduction']['all_byte_identical']}).",
        "",
        "## 1. Scenario comparison: G5 vs G5.2-R under three reliability inputs",
        "",
        "Counts: training candidates / shared / SLAM-only / bank-only / semantic review / insufficient support.",
        "",
    ]  # fmt: skip

    def fmt(x: Mapping[str, int]) -> str:
        return " / ".join(
            str(x[k])
            for k in ("training", "shared", "slam_only", "bank_only", "review", "insufficient")
        )

    L += _md_table(["scenario", "G5 historical", "(i) carry-over G5 flags", "(ii) reassessed (primary)", "(iii) mechanical"],
                   [[n, fmt(m["g5_historical"][n]), *(fmt(m["g52r"][i][n]) for i in INPUTS)] for n in SCENARIOS])  # fmt: skip
    L += ["", "Every membership change vs G5 (scenario, subject, purpose, attribution):", ""]
    ch = [
        r
        for r in m["membership_changes_vs_g5"]
        if r["purpose"] in ("supervised_training", "recommendation_bank", "shared_operational")
    ]
    L += _md_table(["scenario", "input", "subject", "purpose", "G5", "G5.2-R", "attribution"],
                   [[r["scenario"], r["reliability_input"], r["subject_id"], r["purpose"], r["g5_historical"], r["g52r"],
                     r["attribution"]] for r in ch])  # fmt: skip
    ev_changes = sum(r["attribution"].startswith("EVIDENCE") for r in m["membership_changes_vs_g5"])
    L += ["", f"Changes attributable to the annotation remediation (evidence) alone: **{ev_changes}** — the 144 "
          "corrected omissions raised the support of the two remediated subjects but moved no subject across any "
          "threshold (input (i) reproduces the G5 counts exactly). Every change comes from the reliability input "
          "of the two remediated pairs. Predictive-evaluation changes mirror the training changes.", ""]  # fmt: skip

    L += ["## 2. Recommended preliminary policy", "",
          f"**{rec['recommended_scenario']}** (min 100 students with >= 5 exposures on >= 3 active days; >= 25 STAPLE "
          "exercises for the bank; blocks SEMANTIC_REVIEW_REQUIRED) with reliability input **(ii) reassessed**.", "",
          rec["rationale"], ""]  # fmt: skip
    L += _md_table(["feature (input ii)", *SCENARIOS], [
        ["training / evaluation / bank candidates", *(f"{feats[n]['training']} / {feats[n]['evaluation']} / {feats[n]['bank']}" for n in SCENARIOS)],
        ["training union: prompts / items / events", *(f"{_pct(feats[n]['training_coverage_union']['prompt_coverage'])} / "
         f"{_pct(feats[n]['training_coverage_union']['exercise_coverage'])} / {_pct(feats[n]['training_coverage_union']['event_coverage'])}" for n in SCENARIOS)],
        ["shared union: SLAM events / STAPLE exercises", *(f"{_pct(feats[n]['shared_coverage_union']['event_coverage'])} / "
         f"{_pct(feats[n]['shared_coverage_union']['staple_exercise_coverage'])}" for n in SCENARIOS)],
        ["min / median students >= 5 exp. & >= 3 days (training)", *(f"{feats[n]['students_ge5_exp_ge3_days_min']:.0f} / {feats[n]['students_ge5_exp_ge3_days_median']:.0f}" for n in SCENARIOS)],
        ["min / median N_eff index (training)", *(f"{feats[n]['n_eff_min']} / {feats[n]['n_eff_median']}" for n in SCENARIOS)],
        ["training with top-10% share >= 0.9", *(len(feats[n]["training_with_top10_share_ge_0.9"]) for n in SCENARIOS)],
        ["training reaching < 500 students", *(len(feats[n]["training_reaching_lt_500_students"]) for n in SCENARIOS)],
        ["rare (<1% prompts) training retained", *(feats[n]["rare_training_retained"] for n in SCENARIOS)],
        ["Spanish-specific training retained", *(len(feats[n]["language_specific_training_retained"]) for n in SCENARIOS)],
        ["training with SLAM MINOR_CONCERNS", *(len(feats[n]["training_with_slam_minor_concerns"]) for n in SCENARIOS)],
        ["bank with STAPLE MINOR_CONCERNS", *(len(feats[n]["bank_with_staple_minor_concerns"]) for n in SCENARIOS)],
        ["training with attribution risk HIGH", *(feats[n]["training_attribution_risk_high"] for n in SCENARIOS)],
        ["strong SLAM redundancy pairs within training", *(len(feats[n]["strong_redundancy_pairs_within_training"]) for n in SCENARIOS)],
        ["near-threshold retained / excluded (0.8-1.25)", *(f"{len(feats[n]['near_threshold_training_retained'])} / {len(feats[n]['near_threshold_training_excluded'])}" for n in SCENARIOS)],
    ])  # fmt: skip
    L += [
        "",
        "B -> C exclusions (input ii) by reason: "
        + ", ".join(f"{k} {v}" for k, v in cdec["counts"].items()),
        "",
    ]

    L += ["## 3. Included and excluded subjects (recommended: B, input ii)", ""]
    for cat in OPERATIONAL_ENUM:
        rows = [r for r in matrix if r["category"] == cat]
        if not rows:
            continue
        L += [f"**{cat}** ({len(rows)})", ""]
        L += _md_table(["subject", "training", "evaluation", "bank", "reason", "limitations"],
                       [[r["subject_id"], r["preliminary_training_eligibility"], r["preliminary_evaluation_eligibility"],
                         r["preliminary_bank_eligibility"], r["rationale"], r["remaining_limitations"]] for r in rows])  # fmt: skip
        L += [""]
    L += ["Full matrix (38 rows, per-corpus columns, A/B/C under the three inputs): "
          "`phase5/sanitized/preliminary_eligibility_matrix.csv`. G5-format outputs of `g5.policy.run` (input ii): "
          "`subject_decision_matrix.csv`, `proposed_eligibility_scenarios.json` (their column "
          "`proposed_status_recommended_scenario` and `global_blockers` are G5 code text: the first G5 blocker, the "
          "partition interpretation, is resolved by Researcher Gate 1 / Policy B). Inputs (i) and (iii): "
          "`reliability_variants/`.", ""]  # fmt: skip

    L += ["## 4. Sensitivity (phase-3 144-cell grid, support only)", "",
          f"Cells {sens['cells']}, complete {sens['complete']}; monotonicity (G5 definition) "
          f"{sens['monotonicity']['comparisons']} comparisons / {sens['monotonicity']['violations']} violations; the "
          "phase-5 `policy.run` re-derivation of `sensitivity_analysis.csv` and `subject_support_grid.csv` is "
          f"byte-identical to phase 3 ({all(m['sensitivity_identical_to_phase3'].values())}).", ""]  # fmt: skip
    srows: list[list[Any]] = []
    for n in SCENARIOS:
        s = sens["scenarios"][n]
        d5 = s["days_ge_5_step"]
        srows.append([n, s["cell"]["training"], s["cell"]["shared"], s["cell"]["bank"],
                     f"{s['neighbour_training_range'][0]}-{s['neighbour_training_range'][1]}",
                     "n/a" if d5 is None else d5["training"]])  # fmt: skip
    L += _md_table(
        [
            "scenario cell",
            "training (support only)",
            "shared",
            "bank",
            "neighbour training range",
            "days >= 5 step",
        ],
        srows,
    )
    b5 = sens["scenarios"]["B_intermediate"]["days_ge_5_step"]
    dropped = sorted(
        set(b5["excluded"]) - set(sens["scenarios"]["B_intermediate"]["cell"]["excluded"])
    )
    L += ["", f"B's 'days >= 5' step drops: {', '.join(dropped)}. Near-threshold B training subjects (ratio 1.00-1.25): "
          f"{', '.join(feats['B_intermediate']['near_threshold_training_retained']) or 'none'}; near-threshold excluded "
          f"(0.80-1.00): {', '.join(feats['B_intermediate']['near_threshold_training_excluded']) or 'none'}.", ""]  # fmt: skip

    L += ["## 5. Semantic limitations and the two remediated subjects", ""]
    for k, v in rea["pairs"].items():
        L += [f"**{k}** — G5 flag {v['g5_flag']}; mechanical retrospective {v['mechanical_retrospective_flag']}; "
              f"**proposed {v['proposed_flag']}**. G5 evidence: {v['g5_evidence']['total']} adjudicated omissions; "
              f"remediation added {sum(v['remediation_added'].values())} labels (G5.1-R + G5.1-R.1); G5.1-R.1 residual "
              "candidates: " + ", ".join(f"{n} {k.split('|')[1].lower().replace('_', ' ')}"
                                          for k, n in sorted(v["g51r1_residual"].items())) + ".", "",
              "Limitations: " + "; ".join(v["specific_limitations"] + v["common_limitations"]) + ".", ""]  # fmt: skip
        L += _md_table(
            ["input", *SCENARIOS],
            [
                [i, *(v["scenario_status_by_input"][i][n]["shared_operational"] for n in SCENARIOS)]
                for i in INPUTS
            ],
        )
        L += [""]
    L += ["Rationale: " + next(iter(rea["pairs"].values()))["rationale"], "",
          "Consequence of the choice: (i) keeps formal_informal_address out of B (SEMANTIC_REVIEW_REQUIRED) and "
          "person_number_agreement SLAM-only in B; (ii) and (iii) admit both in B (FIA SLAM-only, PNA shared); only "
          "(iii) also admits them in C. Other subjects: no flag change (" + rea["other_subjects"] + ").", ""]  # fmt: skip

    L += ["## 6. Open points", "",
          "- **`Habías`** (one SLAM prompt, formal_informal_address): the 2sg pluperfect auxiliary was decided "
          "AMBIGUOUS in G5.1-R.1 and not applied. Definitions conflict: the global pluperfect exclusion (no subject "
          "for pluperfect) vs the address-subject definition (a 2sg verb form marks informal address regardless of "
          "tense). Annotation kept as is (the prompt does not carry the label). The address-subject reading would add "
          "one label (1 of 597 FIA prompts); neither answer moves any threshold or scenario membership.",
          f"- **passive_voice**: {special[PASSIVE]['reassessment']} In B it is BANK_ONLY (70 STAPLE exercises >= 25, "
          "STAPLE flag NO_MATERIAL_CONCERN; no learner-model estimate is possible). Agent E proposal: keep BANK_ONLY "
          "as computed, recommendable only without a supervised mastery estimate (prior / cold-start). Researcher "
          "decides whether a bank-only subject without SLAM evidence may be recommended or is held back.",
          f"- **attributive_adjective**: {special[ATTRIBUTIVE]['reassessment']} In B it is CANDIDATE_SLAM_ONLY "
          "(training and bank supported) with multilabel attribution risk HIGH (never the only label of an event). "
          "Agent E proposal: keep CANDIDATE_SLAM_ONLY as computed (not promoted to shared; attribution handled at "
          "G6/G7). Researcher decides whether it stays a SLAM-only training candidate or is excluded from training.", ""]  # fmt: skip

    L += ["## 7. What a frozen preliminary policy would NOT establish", ""]
    L += [f"- It would NOT establish {x}." for x in NOT_ESTABLISHED]
    L += [f"- It remains subject to {SUBJECT_TO}.", "- Remaining global blockers (from G5): multilabel outcome "
          "attribution method not chosen; outcome support per subject not verified.", ""]  # fmt: skip

    L += ["## 8. Researcher decisions needed (Gate 2)", "",
          "1. **Scenario**: B_intermediate (recommended), A_permissive or C_conservative.",
          "2. **Reliability input for formal_informal_address@SLAM and person_number_agreement@STAPLE**: (i) keep "
          "SEMANTIC_REVIEW_REQUIRED, (ii) MINOR_CONCERNS (recommended), (iii) NO_MATERIAL_CONCERN.",
          "3. **`Habías`**: pluperfect exclusion (keep the prompt without the label; current state) vs address-subject "
          "definition (add the label: one record revision). No membership consequence either way.",
          "4. **passive_voice**: accept as BANK_ONLY (proposed) or hold back.",
          "5. **attributive_adjective**: keep as SLAM-only training candidate (proposed) or exclude from training.", "",
          "After approval, `freeze_manifest(draft, approval_record)` produces the frozen form from the DRAFT without "
          "recomputation; it refuses without an explicit approval record quoting the draft's semantic fingerprint.", ""]  # fmt: skip
    return "\n".join(L)


def package() -> dict[str, Any]:
    from buildarticle.data.c064.g52r import stale

    m = c.read_json(SAN / "scenario_membership_by_reliability_input.json")
    p3 = load_phase3()
    red_rows = rc.read_csv(P3_SAN / "redundancy_flags.csv")
    rr = c.read_json(P3_SAN / "reliability_reconciliation.json")
    scope = c.read_json(P3_SAN / "before_after_summary.json")["annotation_attribution"][
        "revision_scope"
    ]
    special = c.read_json(P3_SAN / "special_subjects_reassessment.json")
    retro = rc.read_csv(P3_SAN / "subject_reliability_retrospective.csv")
    g5_orig = rc.read_csv(G5_SAN / "subject_reliability.csv")
    inputs, _ = reliability_inputs(retro, g5_orig)
    rel_by_input = {
        name: {str(r["subject_id"]): {p: str(r.get(f"{p}_reliability_flag", "NA")) for p in ("SLAM", "STAPLE")}
               for r in rows} for name, rows in inputs.items()
    }  # fmt: skip
    rea = reliability_reassessment(m, rr, scope)
    g5c.write_json(SAN / "reliability_reassessment.json", rea)
    sens = sensitivity_reading(rc.read_csv(P3_SAN / "sensitivity_analysis.csv"))
    g5c.write_json(SAN / "sensitivity_reading.json", sens)
    checkpoint(
        "p1_reliability_and_sensitivity",
        sensitivity_complete=sens["complete"],
        monotonicity=sens["monotonicity"],
    )
    matrix = build_matrix(m, p3, red_rows, rel_by_input)
    problems = matrix_problems(matrix)
    if problems:
        raise RuntimeError(f"matrix incomplete: {problems[:5]}")
    g5c.write_csv(SAN / "preliminary_eligibility_matrix.csv", matrix)
    prim = rel_by_input[PRIMARY_INPUT]
    feats = {n: scenario_features(m["statuses"][PRIMARY_INPUT][n], p3, prim, m["coverage"][PRIMARY_INPUT][n],
                                  red_rows, policy.SCENARIOS[n]) for n in SCENARIOS}  # fmt: skip
    cdec = c_exclusion_decomposition(m, p3, prim)
    rec = recommendation(m, feats, sens, cdec)
    g5c.write_json(SAN / "scenario_recommendation.json", {
        "schema": SCHEMA, "status": STATUS, **rec, "features_by_scenario_input_ii": feats,
        "features_by_input": {name: {n: {k: v for k, v in scenario_features(
            m["statuses"][name][n], p3, rel_by_input[name], m["coverage"][name][n], red_rows, policy.SCENARIOS[n]).items()
            if k in ("training", "evaluation", "bank")} for n in SCENARIOS} for name in INPUTS},
        "b_to_c_exclusions": cdec,
        "subjects_not_candidate_shared_with_reasons": {
            r["subject_id"]: {"category": r["category"], "reason": r["rationale"]}
            for r in matrix if r["category"] != "CANDIDATE_SHARED"},
    })  # fmt: skip
    checkpoint("p2_matrix_and_recommendation", rows=len(matrix), recommended=RECOMMENDED_SCENARIO)
    with outcome_guard.outcome_audit():
        current = stale.current_state()
    deps = dependencies(current)
    p3_now = c.read_json(P3_SAN / "dependencies.json")["sanitized_files"]["fingerprint"]
    operational = {"phase3_sanitized_fingerprint_now": p3_now,
                   "phase3_sanitized_fingerprint_matches_phase5_start": p3_now == PHASE3_FP_AT_PHASE5,
                   "note": "phase-3 dependencies.json is refreshed when the stale register is re-run (stale register "
                           "files are inside phase3/sanitized); phase3_evidence_fingerprint excludes them"}  # fmt: skip
    manifest = build_manifest(m, matrix, prim, deps, rec, operational)
    g5c.write_json(SAN / "preliminary_policy_manifest_DRAFT.json", manifest)
    g5c.write_text(SAN / "eligibility_decision_package.md",
                   package_md(m, rea, sens, feats, cdec, rec, matrix, manifest, special))  # fmt: skip
    dep_doc = {
        "schema": SCHEMA, "phase": "phase5", "agent": "E (preliminary subject eligibility)", "status": STATUS,
        **deps,
        "draft_manifest_semantic_fingerprint": manifest["semantic_fingerprint"]["value"],
        "variants": {"fingerprint": rc.fp(sorted(rc.tree_hashes(VARIANTS_DIR).items())),
                     "files": len(rc.tree_hashes(VARIANTS_DIR))},
        "generated_at": c.utc_now(),
    }  # fmt: skip
    dep_doc["sanitized_files"] = rc.files_fingerprint(SAN)
    g5c.write_json(SAN / "dependencies.json", dep_doc)
    checkpoint("p3_package", manifest_semantic_fingerprint=manifest["semantic_fingerprint"]["value"],
               sanitized_fingerprint=dep_doc["sanitized_files"]["fingerprint"])  # fmt: skip
    return {"manifest": manifest, "feats": feats, "sens": sens, "cdec": cdec, "matrix": matrix}


def main(argv: list[str] | None = None) -> int:
    args = argv if argv is not None else sys.argv[1:]
    step = args[0] if args else "all"
    if step in ("compute", "all"):
        m = compute()
        print(json.dumps({"g5": m["g5_historical"], "g52r": m["g52r"],
                          "control": m["control_g5_policy_reproduction"]["all_byte_identical"]}, indent=1))  # fmt: skip
    if step in ("package", "all"):
        out = package()
        print(json.dumps({"semantic_fingerprint": out["manifest"]["semantic_fingerprint"]["value"],
                          "b_to_c": out["cdec"]["counts"]}, indent=1))  # fmt: skip
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
