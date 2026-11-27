"""G6.6 Experiment A: optimistic deterministic correctness (local, no inference).

    sample   A.3 - the 50 probability-sampled fully correct audit patterns of G6 Phase II:
             existing ABSTAIN / ABSTAIN_PARTIAL (adjudicator reference, Haiku, Jev) versus
             the researcher-approved optimistic deterministic attribution
    dryrun   A.4 - full training census: routes, eliminated classifications, projected
             subject-level observations, coverage per subject and per student, exclusions

Reads only restricted training artefacts (G6.6 census index, pattern pickle, frozen G6.3
payloads and ledgers). No model is called, no definitive dataset is written: the public report
holds aggregates only; a restricted per-pattern route table is written for the production run.
The adjudication reference is AI (Opus / GPT-6.2 Sol), not human ground truth.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import pickle
import sqlite3
import statistics
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

from g6_g66_production import INDEX, OUT, PATTERNS, _pilot_cache
from g6_phase2_g63_adjudication import ROOT, R

import buildarticle.data.c064.g6.assessability as asm
from buildarticle.data.c064.g6 import optimistic as opt
from buildarticle.data.c064.g6.policies import Observation, Policy, State, project

REPORT = ROOT / "data/reports/c064_g66_optimistic_correct.json"
ROUTES = OUT / "routes_optimistic_v1.json"
EXPECTED = {
    "unique_patterns": 29_513,
    "correct_patterns": 7_434,
    "error_patterns": 22_079,
    "eliminated": 7_267,
    "error_remaining": 21_492,
}


def _read(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def _events_per_pattern() -> Counter[str]:
    db = sqlite3.connect(INDEX.resolve().as_uri() + "?mode=ro", uri=True)
    return Counter(
        fp for (fp,) in db.execute("SELECT pattern_fp FROM events WHERE pattern_fp IS NOT NULL")
    )


def _project(item: dict[str, Any] | None, policy: Policy) -> int | None:
    if item is None:
        return None
    obs = Observation(
        item["subject_id"],
        State(item["state"]),
        item["assessability"] in ("ASSESSABLE", "PARTIAL"),
    )
    return project(obs, policy, event_has_errors=False)


# ----------------------------------------------------------------------------------- A.3


def sample() -> dict[str, Any]:
    import g6_phase2_g64_analysis as g64

    units, outputs, _, _, _ = g64.load(False)
    chosen = [u for u in units if u.segment == "S-AUD-P" and u.kind == "correct"]
    if len(chosen) != 50:
        raise SystemExit(f"expected 50 probability-sampled correct patterns, got {len(chosen)}")
    events = _events_per_pattern()
    rows: Counter[str] = Counter()
    weighted: dict[str, Counter[str]] = {"pattern": Counter(), "event": Counter()}
    by_subject: dict[str, Counter[str]] = defaultdict(Counter)
    by_adjudicator: dict[str, Counter[str]] = defaultdict(Counter)
    newly_by_ref: Counter[str] = Counter()
    defects: list[str] = []
    missing_census = 0
    for u in chosen:
        payload = _read(R / "payloads" / f"{u.payload_fp}.json")
        mask = payload["error_mask"]
        subjects = [s["subject_id"] for s in payload["candidate_subjects"]]
        if opt.route_event(mask, subjects) is not opt.Route.FULLY_CORRECT_DETERMINISTIC:
            defects.append(f"{u.uid}: not a fully correct event with candidates")
            continue
        haiku = {s["subject_id"]: s for s in outputs["haiku"][u.payload_fp]["subjects"]}
        jev = {s["subject_id"]: s for s in outputs["jev"][u.payload_fp]["subjects"]}
        context = {
            s["subject_id"]: opt.SemanticContext(
                correspondence_prior=s["correspondence_prior"],
                detector_found=bool(s["detector_positions"]),
                raw_state=u.stage1[s["subject_id"]]["state"],
                raw_assessability=u.stage1[s["subject_id"]]["assessability"],
                raw_source=f"adjudicator:{u.adjudicator}",
            )
            for s in payload["candidate_subjects"]
        }
        labels = opt.optimistic_correct_labels(mask, subjects, context)
        if opt.labels_fingerprint(labels) != opt.labels_fingerprint(
            opt.optimistic_correct_labels(mask, list(reversed(subjects)), context)
        ):
            defects.append(f"{u.uid}: non-idempotent labels")
        n_events = events.get(u.pattern_id, 0)
        missing_census += n_events == 0
        w_pattern = u.weight or 0.0
        for label in labels:
            if (
                label.y != 0
                or label.label_source is not opt.LabelSource.OPTIMISTIC_DETERMINISTIC_CORRECT
                or label.semantic != context[label.subject_id]
            ):
                defects.append(f"{u.uid}/{label.subject_id}: provenance or value defect")
            ref = u.stage1[label.subject_id]
            values = {
                "ref_abstain": _project(ref, Policy.ABSTAIN),
                "ref_abstain_partial": _project(ref, Policy.ABSTAIN_PARTIAL),
                "haiku_abstain": _project(haiku.get(label.subject_id), Policy.ABSTAIN),
                "haiku_abstain_partial": _project(
                    haiku.get(label.subject_id), Policy.ABSTAIN_PARTIAL
                ),
                "jev_abstain": _project(jev.get(label.subject_id), Policy.ABSTAIN),
                "optimistic": label.y,
            }
            flags = {
                "new_vs_ref_abstain": values["ref_abstain"] is None,
                "new_vs_haiku_abstain": values["haiku_abstain"] is None,
                "ref_partial": ref["assessability"] == "PARTIAL",
                "ref_unobserved": ref["state"] == "UNOBSERVED",
                "ref_ambiguous": ref["state"] == "AMBIGUOUS",
                "ref_not_preserved": ref["assessability"] == "NOT_PRESERVED",
                "prior_not_preserved": opt.Caveat.PRIOR_NOT_PRESERVED in label.caveats,
                "prior_partial": opt.Caveat.PRIOR_PARTIAL in label.caveats,
                "detector_not_found": opt.Caveat.CONSTRUCTION_NOT_DETECTED in label.caveats,
            }
            cells = {f"{k}_y0": v == 0 for k, v in values.items()} | flags
            rows["subject_rows"] += 1
            by_subject[label.subject_id]["rows"] += 1
            by_adjudicator[u.adjudicator]["rows"] += 1
            weighted["pattern"]["rows"] += w_pattern  # type: ignore[assignment]
            weighted["event"]["rows"] += w_pattern * n_events  # type: ignore[assignment]
            for key, hit in cells.items():
                if hit:
                    rows[key] += 1
                    by_subject[label.subject_id][key] += 1
                    by_adjudicator[u.adjudicator][key] += 1
                    weighted["pattern"][key] += w_pattern  # type: ignore[assignment]
                    weighted["event"][key] += w_pattern * n_events  # type: ignore[assignment]
            if flags["new_vs_ref_abstain"]:
                newly_by_ref[f"{ref['assessability']}|{ref['state']}"] += 1
    total = rows["subject_rows"]

    def rate(c: Counter[str], key: str) -> float:
        return round(c[key] / c["rows" if "rows" in c else "subject_rows"], 4) if c else 0.0

    coverage_keys = (
        "ref_abstain_y0",
        "ref_abstain_partial_y0",
        "haiku_abstain_y0",
        "haiku_abstain_partial_y0",
        "jev_abstain_y0",
        "optimistic_y0",
    )
    report = {
        "segment": "S-AUD-P fully correct probability patterns (G6 Phase II audit)",
        "patterns": len(chosen),
        "adjudicators": dict(Counter(u.adjudicator for u in chosen)),
        "reference": "AI adjudicator stage-1 (Opus or GPT-6.2 Sol); not human ground truth",
        "implementation_defects": defects,
        "patterns_absent_from_training_census": missing_census,
        "subject_rows": total,
        "counts": dict(sorted(rows.items())),
        "coverage_unweighted": {k: round(rows[k] / total, 4) for k in coverage_keys},
        "coverage_pattern_weighted": {
            k: round(weighted["pattern"][k] / weighted["pattern"]["rows"], 4)
            for k in coverage_keys
        },
        "coverage_event_weighted": {
            k: round(weighted["event"][k] / weighted["event"]["rows"], 4) for k in coverage_keys
        },
        "newly_assigned_vs_reference_abstain": rows["new_vs_ref_abstain"],
        "newly_assigned_vs_haiku_abstain": rows["new_vs_haiku_abstain"],
        "newly_assigned_by_reference_state": dict(newly_by_ref.most_common()),
        "assignments_involving": {
            "partially_assessable_reference": rows["ref_partial"],
            "partial_prior": rows["prior_partial"],
            "unobservable_reference": rows["ref_unobserved"],
            "ambiguous_reference": rows["ref_ambiguous"],
            "not_preserved_reference": rows["ref_not_preserved"],
            "not_preserved_prior": rows["prior_not_preserved"],
            "construction_not_detected_locally": rows["detector_not_found"],
        },
        "event_weighted_share_newly_assigned": rate(weighted["event"], "new_vs_ref_abstain"),
        "pattern_weighted_share_newly_assigned": rate(weighted["pattern"], "new_vs_ref_abstain"),
        "by_adjudicator": {k: dict(v) for k, v in sorted(by_adjudicator.items())},
        "by_subject": {
            sid: {
                "rows": c["rows"],
                "ref_abstain_y0": c["ref_abstain_y0"],
                "optimistic_y0": c["optimistic_y0"],
                "newly_assigned": c["new_vs_ref_abstain"],
                "ref_not_preserved": c["ref_not_preserved"],
                "ref_unobserved": c["ref_unobserved"],
            }
            for sid, c in sorted(by_subject.items())
        },
        "interpretation": "Coverage gain is the intended consequence of the researcher-approved "
        "optimistic hypothesis; disagreement with the conservative AI reference is reported, "
        "not treated as a defect. Blocking defects are implementation, provenance or "
        "erroneous-event inclusion defects only.",
    }
    return report


# ----------------------------------------------------------------------------------- A.4


def dryrun() -> dict[str, Any]:
    with PATTERNS.open("rb") as handle:
        patterns = pickle.load(handle)
    db = sqlite3.connect(INDEX.resolve().as_uri() + "?mode=ro", uri=True)
    rows = db.execute("SELECT student_ref, kind, pattern_fp FROM events").fetchall()
    cached = _pilot_cache()
    pattern_route: dict[str, str] = {}
    contexts: dict[str, dict[str, opt.SemanticContext]] = {}
    defects: list[str] = []
    for fp, pattern in patterns.items():
        request = pattern.request
        mask = list(request.error_mask)
        subjects = list(request.candidate_subjects)
        route = opt.route_event(mask, subjects)
        pattern_route[fp] = route.value
        if route is opt.Route.FULLY_CORRECT_DETERMINISTIC:
            contexts[fp] = {
                s: opt.SemanticContext(
                    correspondence_prior=asm.correspondence_prior_label(s),
                    detector_found=bool(asm.detect(s, request.tokens)),
                )
                for s in subjects
            }
    kinds = dict(
        db.execute("SELECT DISTINCT pattern_fp, kind FROM events WHERE pattern_fp IS NOT NULL")
    )
    # Independent reconciliation: census kind (from store outcomes) vs pattern mask.
    for fp, kind in kinds.items():
        error_route = pattern_route[fp] in ("ERROR_SEMANTIC",) or (
            pattern_route[fp] == "NO_CANDIDATES" and any(patterns[fp].request.error_mask)
        )
        if (kind == "error") != error_route:
            defects.append(f"kind/mask mismatch {fp[:12]}")
    route_patterns: Counter[str] = Counter()
    for fp, route_name in pattern_route.items():
        route_patterns[f"{kinds[fp]}:{route_name}"] += 1
    eliminated = sorted(
        fp
        for fp, r in pattern_route.items()
        if r == "FULLY_CORRECT_DETERMINISTIC" and fp not in cached
    )
    error_remaining = sorted(
        fp for fp, r in pattern_route.items() if r == "ERROR_SEMANTIC" and fp not in cached
    )
    route_events: Counter[str] = Counter()
    det_subject: Counter[str] = Counter()
    sem_subject: Counter[str] = Counter()
    caveat_rows: Counter[str] = Counter()
    student_det: Counter[str] = Counter()
    student_sem: Counter[str] = Counter()
    students: set[str] = set()
    for student, _, fp in rows:
        students.add(student)
        if fp is None:
            route_events["QUARANTINED_PATTERN_BUILD"] += 1
            continue
        name = pattern_route[fp]
        route_events[name] += 1
        subjects = patterns[fp].request.candidate_subjects
        if name == "FULLY_CORRECT_DETERMINISTIC":
            labels = opt.optimistic_correct_labels(
                list(patterns[fp].request.error_mask), list(subjects), contexts[fp]
            )
            for label in labels:
                det_subject[label.subject_id] += 1
                student_det[student] += 1
                for c in label.caveats:
                    caveat_rows[c.value] += 1
                if not label.caveats:
                    caveat_rows["NONE"] += 1
        elif name == "ERROR_SEMANTIC":
            for sid in subjects:
                sem_subject[sid] += 1
                student_sem[student] += 1
    det_total = sum(det_subject.values())
    sem_total = sum(sem_subject.values())

    def quantiles(values: list[int]) -> dict[str, float]:
        values = sorted(values)
        q = statistics.quantiles(values, n=20) if len(values) > 1 else [values[0]] * 19
        return {
            "min": values[0],
            "p05": q[0],
            "p25": q[4],
            "median": statistics.median(values),
            "p75": q[14],
            "p95": q[18],
            "max": values[-1],
        }

    share = [
        student_det[s] / (student_det[s] + student_sem[s])
        for s in students
        if student_det[s] + student_sem[s]
    ]
    reconciliation = {
        "unique_patterns": len(patterns),
        "correct_patterns": sum(1 for k in kinds.values() if k == "correct"),
        "error_patterns": sum(1 for k in kinds.values() if k == "error"),
        "eliminated": len(eliminated),
        "error_remaining": len(error_remaining),
    }
    routes_doc = {
        "policy_version": opt.POLICY_VERSION,
        "routes": dict(sorted(pattern_route.items())),
        "eliminated_external_classifications": eliminated,
        "semantic_classifications_remaining": error_remaining,
    }
    routes_text = json.dumps(routes_doc, sort_keys=True)
    ROUTES.write_text(routes_text, encoding="utf-8")
    return {
        "scope": "project-train students only; outcome-blind except the training error mask "
        "already used by the approved census; validation/test outcomes not accessed",
        "reconciliation": reconciliation,
        "expected_inventory": EXPECTED,
        "reconciles_with_expected": reconciliation == EXPECTED,
        "implementation_defects": defects,
        "routes_patterns": dict(sorted(route_patterns.items())),
        "routes_events": dict(sorted(route_events.items())),
        "pilot_cache_patterns": len(cached & set(patterns)),
        "affected_historical_events": route_events["FULLY_CORRECT_DETERMINISTIC"],
        "projected_subject_level_correct_observations": det_total,
        "pending_semantic_subject_rows_error_events": sem_total,
        "deterministic_share_of_subject_rows": round(det_total / (det_total + sem_total), 4),
        "deterministic_rows_by_caveat": dict(sorted(caveat_rows.items())),
        "coverage_per_subject": {
            sid: {
                "deterministic_y0_rows": det_subject[sid],
                "error_event_rows_pending_semantic": sem_subject[sid],
                "deterministic_share": round(
                    det_subject[sid] / (det_subject[sid] + sem_subject[sid]), 4
                ),
            }
            for sid in sorted(set(det_subject) | set(sem_subject))
        },
        "coverage_per_student": {
            "students": len(students),
            "students_with_deterministic_rows": sum(1 for s in students if student_det[s]),
            "deterministic_rows_per_student": quantiles([student_det[s] for s in students]),
            "semantic_pending_rows_per_student": quantiles([student_sem[s] for s in students]),
            "deterministic_share_per_student": {
                k: round(v, 4) for k, v in quantiles(share).items()  # type: ignore[arg-type]
            },
        },
        "excluded": {
            "quarantined_events_pattern_build": route_events["QUARANTINED_PATTERN_BUILD"],
            "no_candidate_events_preserved_without_observation": route_events["NO_CANDIDATES"],
            "invalid_label_patterns": sum(
                1 for r in pattern_route.values() if r == "QUARANTINED_INVALID_LABELS"
            ),
        },
        "restricted_route_table_sha256": hashlib.sha256(routes_text.encode()).hexdigest(),
        "materialized_dataset": False,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("cmd", choices=("sample", "dryrun", "all"))
    args = parser.parse_args()
    report = _read(REPORT) if REPORT.exists() else {}
    report.update(
        {
            "schema": "c064-g66-optimistic-correct-v1",
            "policy_version": opt.POLICY_VERSION,
            "status": "LOCAL_DRY_RUN_NO_INFERENCE_NO_DATASET",
        }
    )
    if args.cmd in ("sample", "all"):
        report["a3_sample"] = sample()
    if args.cmd in ("dryrun", "all"):
        report["a4_population_dry_run"] = dryrun()
    REPORT.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=1, ensure_ascii=False)[:6000])


if __name__ == "__main__":
    main()
