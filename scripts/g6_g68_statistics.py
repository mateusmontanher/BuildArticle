"""Descriptive G6.8 statistics. Student grouping is used locally, then discarded."""

import json
import math
import sqlite3
from collections import Counter, defaultdict
from collections.abc import Iterable
from contextlib import closing
from typing import Any

from g6_g67_independent_check import check
from g6_g68_integrity import TARGET

from buildarticle.data.c064.g5.common import STORE as ANNOTATION_STORE
from buildarticle.data.c064.g6 import g67_inputs as frozen
from buildarticle.data.c064.g6.assessability import PRIORS
from buildarticle.data.c064.g52r.eligibility import semantic_fingerprint

PROTOCOL = frozen.ROOT / "configs/c064_g68_v1.json"
ELIGIBILITY = frozen.MANIFESTS / "c064_g52r_preliminary_eligibility_policy_v1.json"
CONSERVATIVE = frozen.REPORTS / "c064_g66_optimistic_correct.json"
JOINS = """
FROM observations o JOIN events e USING(event_id,pattern_fp)
JOIN pattern_subjects s USING(pattern_fp,subject_id)
"""
EXPECTED = {
    "events": 535638,
    "students": 1815,
    "patterns": 29513,
    "raw": 1635321,
    "primary": 1302828,
    "correct": 1191423,
    "error": 111405,
    "missing": 332493,
    "np5": 267471,
}
ROUTES = {
    "ERROR_SEMANTIC": (21748, 128219),
    "FULLY_CORRECT_DETERMINISTIC": (7333, 360869),
    "NO_CANDIDATES": (432, 33646),
    "INHERITED_STRUCTURAL_QUARANTINE": (0, 12904),
}


def ratio(a: int | float, b: int | float) -> float | None:
    return a / b if b else None


def distribution(values: Iterable[int], population: int) -> dict[str, Any]:
    values = list(values)
    if len(values) > population or any(n < 0 for n in values):
        raise ValueError("invalid distribution denominator")
    ordered = sorted([0] * (population - len(values)) + values)
    histogram = Counter(ordered)
    bins = {
        "0": histogram[0],
        "1-4": sum(histogram[n] for n in range(1, 5)),
        "5-9": sum(histogram[n] for n in range(5, 10)),
        "10-19": sum(histogram[n] for n in range(10, 20)),
        "20-49": sum(histogram[n] for n in range(20, 50)),
        "50+": sum(f for n, f in histogram.items() if n >= 50),
    }
    return {
        "students": population,
        "quantiles_nearest_rank": {
            str(q): ordered[max(0, math.ceil(q * population) - 1)]
            for q in (0, 0.25, 0.5, 0.75, 0.9, 0.95, 1)
        }
        if ordered
        else {},
        "depth_intervals": bins,
    }


def concentration(values: Iterable[int]) -> dict[str, Any]:
    ordered = sorted((n for n in values if n), reverse=True)
    total = sum(ordered)
    return {
        "positive_units": len(ordered),
        "top_1_share": ratio(sum(ordered[:1]), total),
        "top_10_share": ratio(sum(ordered[:10]), total),
        "top_1_percent_share": ratio(sum(ordered[: math.ceil(len(ordered) / 100)]), total),
        "effective_units_inverse_simpson": ratio(total**2, sum(n * n for n in ordered)),
    }


def records(db: sqlite3.Connection, sql: str) -> list[dict[str, Any]]:
    cursor = db.execute(sql)
    names = [col[0] for col in cursor.description]
    return [dict(zip(names, row, strict=True)) for row in cursor]


def aggregate(db: sqlite3.Connection) -> dict[str, Any]:
    routes = dict(
        (r, (p, e))
        for r, p, e in db.execute(
            "SELECT route,count(DISTINCT pattern_fp),count(*) FROM events GROUP BY route"
        )
    )
    totals = records(
        db,
        f"""
        SELECT count(*) raw, count(s.primary_y) AS 'primary',
        sum(s.primary_y IS 0) correct, sum(s.primary_y IS 1) error,
        sum(s.primary_y IS NULL) missing, sum(s.np5) np5 {JOINS}
    """,
    )[0]
    totals.update(
        dict(
            db.execute("""
        SELECT 'events',count(*) FROM events UNION ALL
        SELECT 'students',count(DISTINCT student_ref) FROM events UNION ALL
        SELECT 'patterns',count(*) FROM patterns
    """)
        )
    )
    delta = {name: value - EXPECTED[name] for name, value in totals.items()}
    check(not any(delta.values()) and routes == ROUTES, "population reconciliation delta")
    status_patterns = dict(db.execute("SELECT terminal_status,count(*) FROM patterns GROUP BY 1"))
    check(status_patterns == frozen.STATUS_COUNTS, "pattern inventory reconciliation delta")
    multiplicity = dict(
        db.execute("""
        WITH k AS (SELECT e.event_id,count(o.subject_id) n
            FROM events e LEFT JOIN observations o USING(event_id) GROUP BY e.event_id)
        SELECT n,count(*) FROM k GROUP BY n
    """)
    )
    missing = dict(
        db.execute("""
        SELECT s.reason,count(*) FROM events e JOIN pattern_subjects s USING(pattern_fp)
        WHERE s.primary_y IS NULL GROUP BY s.reason
    """)
    )
    check(
        sum(missing.values()) == totals["missing"]
        and missing.get("NP5_NOT_PRESERVED") == totals["np5"],
        "missingness partition delta",
    )
    return {
        "counts": totals,
        "delta": delta,
        "routes_patterns_and_events": routes,
        "patterns_by_terminal_status": status_patterns,
        "events_by_terminal_status": dict(
            db.execute("SELECT terminal_status,count(*) FROM events GROUP BY 1")
        ),
        "quarantine_reason_combinations": dict(
            db.execute(
                "SELECT quarantine_reason,count(*) FROM events "
                "WHERE quarantine_reason IS NOT NULL GROUP BY 1"
            )
        ),
        "observation_counts_by_route": records(
            db,
            """
            SELECT e.route,count(*) raw,count(s.primary_y) supervised,
              sum(s.primary_y IS 0) correct,sum(s.primary_y IS 1) error,
              sum(s.primary_y IS NULL) missing,sum(s.np5) np5
            FROM events e JOIN pattern_subjects s USING(pattern_fp) GROUP BY e.route
        """,
        ),
        "event_multiplicity_all_candidate_rows": multiplicity,
        "missing_primary_by_exclusive_reason": missing,
        "coverage_all_candidate_rows": ratio(totals["primary"], totals["raw"]),
        "primary_error_share": ratio(totals["error"], totals["primary"]),
        "primary_correct_share": ratio(totals["correct"], totals["primary"]),
        "original_temporal_availability": records(
            db,
            """
            SELECT count(*) events,sum(days_tie) tied_with_previous,
                count(session_id) session_identifiers,count(response_seconds) response_times,
                count(*)-count(response_seconds) missing_response_times FROM events
        """,
        )[0],
    }


def by_pattern(db: sqlite3.Connection) -> dict[str, list[dict[str, Any]]]:
    result: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in records(
        db,
        """
        WITH weight AS (SELECT pattern_fp,count(*) n FROM events
                        WHERE pattern_fp IS NOT NULL GROUP BY 1)
        SELECT s.subject_id,n,s.primary_y,s.abstain_y,s.abstain_partial_y,s.operational_y,
               s.raw_state,s.raw_assessability,s.np5
        FROM pattern_subjects s JOIN weight USING(pattern_fp)
        ORDER BY s.subject_id,s.pattern_fp
    """,
    ):
        result[row.pop("subject_id")].append(row)
    return result


def sensitivity(rows: list[dict[str, Any]]) -> dict[str, Any]:
    raw = sum(r["n"] for r in rows)
    variants = {}
    for projection in (
        "primary_y",
        "abstain_y",
        "abstain_partial_y",
        "operational_y",
        "hybrid_partial",
        "hybrid_unmasked",
    ):
        for mask in (
            (False,)
            if projection == "hybrid_unmasked"
            else (True,)
            if projection in ("primary_y", "hybrid_partial")
            else (False, True)
        ):
            counts: Counter[int | None] = Counter()
            for r in rows:
                if projection == "hybrid_partial":
                    y = 0 if r["operational_y"] == 0 else r["abstain_partial_y"]
                elif projection == "hybrid_unmasked":
                    y = 0 if r["operational_y"] == 0 else r["abstain_y"]
                else:
                    y = r[projection]
                counts[None if mask and r["np5"] else y] += r["n"]
            labeled = counts[0] + counts[1]
            variants[f"{projection}_{'masked' if mask else 'unmasked'}"] = {
                "denominator_all_candidate_rows": raw,
                "correct": counts[0],
                "error": counts[1],
                "missing_or_outside_projection": counts[None],
                "coverage": ratio(labeled, raw),
                "error_prevalence": ratio(counts[1], labeled),
            }
    return variants


def describe_subject(
    sid: str,
    patterns: list[dict[str, Any]],
    students: list[tuple[int, ...]],
    population: int,
) -> tuple[dict[str, Any], dict[str, Any]]:
    values = [[r[i] for r in students] for i in range(6)]
    exposures, supervised, errors, days, missing, _ = values
    raw = sum(exposures)
    patterns0 = [p["n"] for p in patterns if p["primary_y"] == 0]
    patterns1 = [p["n"] for p in patterns if p["primary_y"] == 1]
    assessability: Counter[str] = Counter()
    semantic: Counter[str] = Counter()
    for r in patterns:
        assessability[r["raw_assessability"] or "ABSENT"] += r["n"]
        semantic[r["raw_state"] or "ABSENT"] += r["n"]
    prior, limitation = PRIORS[sid]
    summary = {
        "candidate_events": raw,
        "patterns": len(patterns),
        "correct_patterns": len(patterns0),
        "error_patterns": len(patterns1),
        "correct_events": sum(patterns0),
        "error_events": sum(patterns1),
        "deterministic_correct_before_mask": sum(
            r["n"] for r in patterns if r["operational_y"] == 0
        ),
        "deterministic_correct_primary": sum(
            r["n"] for r in patterns if r["operational_y"] == r["primary_y"] == 0
        ),
        "semantic_supported_correct": semantic["CORRECT_SUPPORTED"],
        "semantic_supported_error": semantic["ERROR_SUPPORTED"],
        "students_exposed": len(students),
        "students_supervised": sum(n > 0 for n in supervised),
        "students_correct": sum(s > e for s, e in zip(supervised, errors, strict=True)),
        "students_error": sum(n > 0 for n in errors),
        "students_both": sum(s > e > 0 for s, e in zip(supervised, errors, strict=True)),
        "ambiguous": semantic["AMBIGUOUS"],
        "unobserved": semantic["UNOBSERVED"],
        "np5": sum(r["n"] for r in patterns if r["np5"]),
        "missing": sum(missing),
        "coverage": ratio(sum(supervised), raw),
        "error_prevalence": ratio(sum(errors), sum(supervised)),
        "assessability_counts": dict(assessability),
        "correspondence_prior": prior,
        "cross_language_limitation": limitation,
    }
    check(
        raw == sum(r["n"] for r in patterns)
        and sum(errors) == sum(patterns1)
        and sum(supervised) == sum(patterns0) + sum(patterns1),
        "subject support mismatch",
    )
    longitudinal = {
        "student_support": {
            name: distribution(data, population)
            for name, data in zip(
                ("exposures", "primary", "errors", "distinct_observed_days", "missing"),
                values[:5],
                strict=True,
            )
        },
        "students_with_primary_on_two_or_more_days": sum(r[5] >= 2 for r in students),
        "sessions": None,
        "concentration": {
            "exposures_by_student": concentration(exposures),
            "errors_by_student": concentration(errors),
            "missing_by_student": concentration(missing),
            "exposures_by_pattern": concentration(r["n"] for r in patterns),
            "errors_by_pattern": concentration(patterns1),
        },
    }
    return summary, longitudinal


def group_students(db: sqlite3.Connection) -> dict[str, list[tuple[int, ...]]]:
    result: dict[str, list[tuple[int, ...]]] = defaultdict(list)
    for sid, *values in db.execute(f"""
        SELECT o.subject_id,count(*),count(s.primary_y),sum(s.primary_y IS 1),
            count(DISTINCT e.days),sum(s.primary_y IS NULL),
            count(DISTINCT CASE WHEN s.primary_y IS NOT NULL THEN e.days END)
        {JOINS} GROUP BY o.subject_id,e.student_ref
    """):
        result[sid].append(tuple(values))
    return result


def weighting(db: sqlite3.Connection) -> dict[str, Any]:
    result = records(
        db,
        """
        WITH event_weights AS (
            SELECT pattern_fp,count(*) n FROM events WHERE pattern_fp IS NOT NULL GROUP BY 1
        ), classes AS (
            SELECT pattern_fp,count(primary_y) k,sum(primary_y IS 1) errors
            FROM pattern_subjects GROUP BY 1
        )
        SELECT sum(n*k) label_weight_uniform, sum(n*errors) error_weight_uniform,
               sum(CASE WHEN k>0 THEN n ELSE 0 END) supervised_events,
               sum(CASE WHEN k>0 THEN 1.0*n*errors/k ELSE 0 END) error_weight_event_normalized
        FROM event_weights JOIN classes USING(pattern_fp)
    """,
    )[0]
    result["error_share_uniform"] = ratio(
        result["error_weight_uniform"], result["label_weight_uniform"]
    )
    result["error_share_event_normalized"] = ratio(
        result["error_weight_event_normalized"],
        result["supervised_events"],
    )
    return result


def missingness(db: sqlite3.Connection) -> dict[str, Any]:
    rows = records(
        db,
        """
        WITH depths AS (SELECT student_ref,max(replay_order) last FROM events GROUP BY 1),
        pattern_counts AS (
            SELECT pattern_fp,count(*) candidates,sum(primary_y IS NULL) missing
            FROM pattern_subjects GROUP BY 1
        )
        SELECT min(4,5*(e.replay_order-1)/d.last)+1 replay_quintile,
               i.kind event_error_status,count(*) events,
               sum(e.route='INHERITED_STRUCTURAL_QUARANTINE') quarantined,
               sum(e.route='NO_CANDIDATES') without_candidates,
               sum(coalesce(p.candidates,0)) candidate_rows,
               sum(coalesce(p.missing,0)) missing_rows
        FROM events e JOIN depths d USING(student_ref) JOIN source.events i USING(event_id)
        LEFT JOIN pattern_counts p ON e.pattern_fp=p.pattern_fp
        GROUP BY 1,2 ORDER BY 1,2
    """,
    )
    by_student = records(
        db,
        """
        SELECT sum(route='INHERITED_STRUCTURAL_QUARANTINE') quarantine,
               sum(route='NO_CANDIDATES') no_candidates FROM events GROUP BY student_ref
    """,
    )
    return {
        "by_replay_quintile_and_original_event_error_status": rows,
        "quarantine_concentration_students": concentration(r["quarantine"] for r in by_student),
        "no_candidates_concentration_students": concentration(
            r["no_candidates"] for r in by_student
        ),
    }


def g7_package(
    subjects: dict[str, Any],
    histories: dict[str, Any],
    config: dict[str, Any],
) -> dict[str, Any]:
    policy = frozen.read(ELIGIBILITY)
    check(
        semantic_fingerprint(policy)
        == policy["semantic_fingerprint"]["value"]
        == "d4c76ae133ae70048e6081cf7367f50a877e68bf0a4cd8fd34505b0e34b8fce1",
        "preliminary eligibility fingerprint mismatch",
    )
    check(set(subjects) == set(policy["dispositions"]), "preliminary taxonomy mismatch")
    with closing(frozen.ro(ANNOTATION_STORE)) as annotation_db:
        availability = dict(
            annotation_db.execute("""
            SELECT json_extract(s.value,'$.subject_id'),count(DISTINCT u.prompt_key)
            FROM units u JOIN cache k USING(cache_key),json_each(k.record,'$.subjects') s
            WHERE u.phase='A2' AND u.pass_kind='primary' AND u.status='VALIDATED'
            GROUP BY 1
        """)
        )
    metrics = (
        "correct_patterns",
        "error_patterns",
        "correct_events",
        "error_events",
        "students_error",
        "students_with_primary_on_two_or_more_days",
    )
    decision = {}
    for sid, summary in subjects.items():
        preliminary = policy["dispositions"][sid]
        n = availability.get(sid, 0)
        metrics_by_subject = {k: summary[k] for k in metrics[:-1]}
        metrics_by_subject[metrics[-1]] = histories[sid][metrics[-1]]
        decision[sid] = {
            "preliminary": preliminary,
            "staple_validated_prompt_keys": n,
            "slam_candidate_events": summary["candidate_events"],
            "primary_correct_events": summary["correct_events"],
            "primary_error_events": summary["error_events"],
            "np5": summary["np5"],
            "cross_language_limitation": summary["cross_language_limitation"],
            "metrics": metrics_by_subject,
            "exploratory_minimums_by_metric": {
                str(t): {k: v >= t for k, v in metrics_by_subject.items()}
                for t in config["exploratory_thresholds"]
            },
        }
    candidates = {sid for sid, r in decision.items() if r["preliminary"]["training"] == "CANDIDATE"}
    check(len(candidates) == 27, "preliminary candidate count mismatch")
    return {
        "preliminary_training_candidates": len(candidates),
        "candidates_without_both_classes": sorted(
            sid
            for sid in candidates
            if not (subjects[sid]["correct_events"] and subjects[sid]["error_events"])
        ),
        "non_candidates_with_both_classes": sorted(
            sid
            for sid in subjects.keys() - candidates
            if subjects[sid]["correct_events"] and subjects[sid]["error_events"]
        ),
        "candidates_with_fewer_than_10_error_patterns": sorted(
            sid for sid in candidates if subjects[sid]["error_patterns"] < 10
        ),
        "thresholds_are_descriptive_only": True,
        "subjects": decision,
    }


def write(name: str, body: object) -> None:
    (frozen.REPORTS / f"c064_g68_{name}.json").write_text(
        json.dumps(body, indent=2, sort_keys=True, ensure_ascii=False) + "\n",
        encoding="utf-8",
        newline="\n",
    )


def statistics(db: sqlite3.Connection) -> None:
    db.execute("ATTACH DATABASE ? AS source", (frozen.INDEX.as_uri() + "?mode=ro&immutable=1",))
    population = aggregate(db)
    patterns = by_pattern(db)
    students = group_students(db)
    config = frozen.read(PROTOCOL)
    global_students = records(
        db,
        f"""
        SELECT count(*) exposures,count(s.primary_y) supervised,sum(s.primary_y IS 1) errors,
               sum(s.primary_y IS NULL) missing {JOINS} GROUP BY e.student_ref
    """,
    )
    n_students = population["counts"]["students"]
    population["students_distributions"] = {
        key: distribution((r[key] for r in global_students), n_students)
        for key in ("exposures", "supervised", "errors", "missing")
    }
    population["class_weight_sensitivity"] = weighting(db)
    population["missingness"] = missingness(db)
    support, histories = {}, {}
    for sid in sorted(PRIORS):
        support[sid], histories[sid] = describe_subject(
            sid,
            patterns.get(sid, []),
            students.get(sid, []),
            n_students,
        )
    check(
        sum(r["candidate_events"] for r in support.values()) == population["counts"]["raw"],
        "subject inventory fails population reconciliation",
    )
    quarantined_associations = dict(
        db.execute("""
        SELECT json_extract(c.value,'$.subject_id'),count(*)
        FROM events e JOIN annotations a USING(prompt_key),json_each(a.record,'$.subjects') c
        WHERE e.route='INHERITED_STRUCTURAL_QUARANTINE' GROUP BY 1
    """)
    )
    for sid, row in support.items():
        row["original_candidate_events_in_quarantine"] = quarantined_associations.get(sid, 0)
        row["original_candidate_events_total"] = (
            row["candidate_events"] + row["original_candidate_events_in_quarantine"]
        )
    all_patterns = [row for rows in patterns.values() for row in rows]
    policies = {
        "global": sensitivity(all_patterns),
        "by_subject": {sid: sensitivity(patterns.get(sid, [])) for sid in sorted(PRIORS)},
        "conservative_reference_inherited_sample_only": {
            "source_sha256": frozen.sha(CONSERVATIVE),
            **{
                k: frozen.read(CONSERVATIVE)["a3_sample"][k]
                for k in ("patterns", "subject_rows", "reference", "counts")
            },
        },
    }
    package = g7_package(support, histories, config)
    write("population", population)
    write("subject_support", support)
    write("longitudinal", histories)
    write("sensitivity", policies)
    write("g7_decision", package)
    print(json.dumps(population["counts"]))


if __name__ == "__main__":
    with closing(frozen.ro(TARGET)) as database:
        database.execute("PRAGMA cache_size=-98304")
        statistics(database)
