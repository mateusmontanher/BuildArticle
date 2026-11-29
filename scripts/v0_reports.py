"""V0 aggregate reports (no identifiers, no row-level outcomes): reconciliation, cache reuse,
feature quality, horizon coverage under both rules, per-subject reserved support.

Usage: ``uv run python scripts/v0_reports.py REVISION OUT.json``
"""

from __future__ import annotations

import json
import math
import sqlite3
import statistics
import sys
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "data/processed/m2_validation/restricted"
RULES = ("SESSION_INDEX_PARTIAL_ORDER_V1", "ANCHOR_INCLUSIVE_SUBSEQUENT_BATCHES_V1")
HORIZONS = (1, 3, 5, 6, 7, 8, 9, 10)
BANDS = ((0, 0, "0"), (1, 4, "1-4"), (5, 9, "5-9"), (10, 19, "10-19"), (20, 49, "20-49"),
         (50, 10**9, ">=50"))  # fmt: skip
P30_THRESHOLD = 30


def band(n: int) -> str:
    return next(label for lo, hi, label in BANDS if lo <= n <= hi)


def describe(values: list[float]) -> dict[str, Any]:
    if not values:
        return {"n": 0}
    values = sorted(values)
    q = statistics.quantiles(values, n=100, method="inclusive")
    return {
        "n": len(values),
        "mean": math.fsum(values) / len(values),
        "min": values[0],
        "p01": q[0],
        "p25": q[24],
        "median": statistics.median(values),
        "p75": q[74],
        "p99": q[98],
        "max": values[-1],
    }


def main(argv: list[str]) -> int:
    rev = OUT / argv[0]
    db = sqlite3.connect((rev / "observations.sqlite3").resolve().as_uri() + "?mode=ro", uri=True)
    db.execute(f"ATTACH DATABASE '{(rev / 'inputs.sqlite3').as_posix()}' AS i")
    db.execute(f"ATTACH DATABASE '{(rev / 'evaluation.sqlite3').as_posix()}' AS e")
    meta = dict(db.execute("SELECT key, value FROM metadata"))
    counts = json.loads(meta["counts"])
    report: dict[str, Any] = {
        "schema": "v0-validation-report-v1",
        "revision": argv[0],
        "status": meta["status"],
        "layer_fingerprints": json.loads(meta["layer_fingerprints"]),
        "attribution_sources": json.loads(meta["attribution_sources"]),
        "pipeline_counts": counts,
    }
    # ----------------------------------------------------------------- population
    per_student = [
        n for (n,) in db.execute("SELECT COUNT(*) FROM event_ledger GROUP BY student_id")
    ]
    report["population"] = {
        "students": len(per_student),
        "attempts": sum(per_student),
        "attempts_per_student": describe([float(n) for n in per_student]),
        "provider_partition": dict(
            db.execute("SELECT source_partition, COUNT(*) FROM event_ledger GROUP BY 1")
        ),
        "routes": dict(db.execute("SELECT route, COUNT(*) FROM event_ledger GROUP BY 1")),
        "duration_status": dict(
            db.execute("SELECT duration_status, COUNT(*) FROM event_ledger GROUP BY 1")
        ),
        "temporal_status": dict(
            db.execute("SELECT temporal_status, COUNT(*) FROM event_ledger GROUP BY 1")
        ),
        "causal_batches": counts["batches"],
        "subjects_observed": db.execute("SELECT COUNT(*) FROM subjects").fetchone()[0],
        "p30_subjects": db.execute("SELECT COUNT(*) FROM subjects WHERE p30 = 1").fetchone()[0],
        "observations_event_subject": counts["observations"],
        "p30_confirmed_exposures": counts["p30_exposures"],
        "p30_supervised_outcomes": counts["p30_supervised"],
        "p30_correct_y0": counts.get("p30_y0", 0),
        "p30_error_y1": counts.get("p30_y1", 0),
        "p30_exposure_only": {
            k.split(":", 1)[1]: v for k, v in counts.items() if k.startswith("p30_exposure_only:")
        },
        "observations_outside_p30": counts["observations"] - counts["observations_p30"],
        "primary_outside_p30": counts["primary_outside_p30"],
        "student_subject_histories": db.execute("SELECT COUNT(*) FROM pair_manifest").fetchone()[0],
        "histories_with_supervised_rows": db.execute(
            "SELECT COUNT(*) FROM pair_manifest WHERE n_supervised > 0"
        ).fetchone()[0],
        "histories_exposure_only": db.execute(
            "SELECT COUNT(*) FROM pair_manifest WHERE n_supervised = 0"
        ).fetchone()[0],
    }
    # ----------------------------------------------------------------- cache reuse
    origin_events = {
        k.split(":", 1)[1]: v for k, v in counts.items() if k.startswith("origin_events:")
    }
    patterns = {k.split(":", 1)[1]: v for k, v in counts.items() if k.startswith("pattern:")}
    obs_origin = dict(
        db.execute(
            "SELECT attribution_origin, COUNT(*) FROM subject_history WHERE p30_mask = 1 GROUP BY 1"
        )
    )
    unique_patterns = dict(
        db.execute(
            "SELECT route || ':' || CASE WHEN pattern_fp IN "
            "(SELECT pattern_fp FROM subject_history "
            "WHERE attribution_origin = 'V0_SEMANTIC_ATTRIBUTION') THEN 'NEW_V0' ELSE 'OTHER' END, "
            "COUNT(DISTINCT pattern_fp) FROM event_ledger WHERE pattern_fp IS NOT NULL GROUP BY 1"
        )
    )
    report["cache_reuse"] = {
        "a1_source_only": {
            "validation_prompts": db.execute("SELECT COUNT(*) FROM annotations").fetchone()[0]
            + report["attribution_sources"]["v0_a1_quarantined_prompts"],
            "training_cache_hits": db.execute("SELECT COUNT(*) FROM annotations").fetchone()[0]
            - report["attribution_sources"]["v0_a1_annotations"],
            "new_v0_annotations": report["attribution_sources"]["v0_a1_annotations"],
            "new_v0_quarantined": report["attribution_sources"]["v0_a1_quarantined_prompts"],
            "attempts_without_annotation": report["population"]["routes"].get(
                "A1_SOURCE_QUARANTINED", 0
            ),
        },
        "g66_pattern_events_by_route_and_cache": patterns,
        "g66_events_by_origin": origin_events,
        "g66_distinct_patterns": unique_patterns,
        "p30_observations_by_attribution_origin": obs_origin,
        "new_v0_semantic_patterns": report["attribution_sources"]["v0_attributions"],
        "outcome_reuse_rule": "only an IDENTICAL G6 pattern payload (prompt, reference tokens, "
        "this attempt's own token-error mask, candidate subjects, annotation revision) reuses an "
        "attribution; outcomes are never reused by exercise identity",
    }
    # ----------------------------------------------------------------- feature quality
    cols = ("alpha", "e_star", "v_raw", "t_raw", "delta_days", "n_outcomes", "n_exposures")
    feats: dict[str, dict[str, Any]] = {}
    rows = db.execute(
        "SELECT s." + ", s.".join(cols) + ", t.target_status FROM i.input_snapshots s "
        "JOIN e.anchor_targets t USING(snapshot_key)"
    ).fetchall()
    for scope, keep in (("all_input_snapshots", lambda r: True),
                        ("h1_eligible", lambda r: r[-1] == "H1_ELIGIBLE")):  # fmt: skip
        subset = [r for r in rows if keep(r)]
        feats[scope] = {
            c: describe([float(r[i]) for r in subset if r[i] is not None])
            for i, c in enumerate(cols)
        }
        feats[scope]["history_bands_n_outcomes"] = dict(
            sorted(Counter(band(int(r[5])) for r in subset).items())
        )
    status_counts = {
        c: dict(db.execute(f"SELECT {c}, COUNT(*) FROM i.input_snapshots GROUP BY 1"))  # noqa: S608
        for c in (
            "alpha_status",
            "e_status",
            "v_availability_reason",
            "t_availability_reason",
            "history_status",
        )  # fmt: skip
    }
    imputation = dict(
        zip(
            ("rows", "v_imputed", "t_imputed", "both_imputed"),
            db.execute(
                "SELECT COUNT(*), SUM(v_imputed), SUM(t_imputed), SUM(v_imputed AND t_imputed) "
                "FROM i.numeric_snapshots"
            ).fetchone(),
            strict=True,
        )
    )
    prior = json.loads(dict(db.execute("SELECT key, value FROM i.parameters"))["pi_train"])
    cold = db.execute(
        "SELECT COUNT(*), SUM(alpha = ?) FROM i.input_snapshots WHERE n_outcomes = 0", (prior,)
    ).fetchone()
    finite = db.execute(
        "SELECT COUNT(*) FROM i.numeric_snapshots WHERE alpha IS NULL OR e_star IS NULL "
        "OR v IS NULL OR t IS NULL"
    ).fetchone()[0]
    feats["availability"] = status_counts
    feats["numeric_imputation"] = imputation
    feats["global_prior_check"] = {
        "pi_train": prior,
        "cold_start_rows": cold[0],
        "cold_start_rows_with_alpha_equal_pi_train": cold[1],
    }
    feats["numeric_null_values"] = finite
    report["feature_quality"] = feats
    # ----------------------------------------------------------------- horizon coverage
    anchor = {
        k: (u, s, n, st)
        for k, u, s, n, st in db.execute(
            "SELECT t.snapshot_key, t.student_id, t.subject_id, s.n_outcomes, t.target_status "
            "FROM e.anchor_targets t JOIN i.input_snapshots s USING(snapshot_key)"
        )
    }
    coverage: dict[str, Any] = {}
    for rule in RULES:
        overall: dict[int, Counter[str]] = {h: Counter() for h in HORIZONS}
        by_subject: dict[int, dict[str, Counter[str]]] = {h: defaultdict(Counter) for h in HORIZONS}
        by_band: dict[int, dict[str, Counter[str]]] = {h: defaultdict(Counter) for h in HORIZONS}
        by_student: dict[int, dict[str, Counter[str]]] = {h: defaultdict(Counter) for h in HORIZONS}
        query = (
            "SELECT snapshot_key, h1,h2,h3,h4,h5,h6,h7,h8,h9,h10 FROM e.horizon_status "
            "WHERE rule = ?"
        )
        for row in db.execute(query, (rule,)):
            u, s, n, st = anchor[row[0]]
            if st != "H1_ELIGIBLE":
                continue
            for h in HORIZONS:
                status = row[h]
                overall[h][status] += 1
                by_subject[h][s][status] += 1
                by_band[h][band(int(n))][status] += 1
                by_student[h][u][status] += 1
        rule_doc: dict[str, Any] = {}
        for h in HORIZONS:
            total = sum(overall[h].values())
            student_rates = [
                c["COMPLETE"] / sum(c.values()) for c in by_student[h].values() if sum(c.values())
            ]
            rule_doc[f"H{h}"] = {
                "eligible_anchors": total,
                "status": dict(sorted(overall[h].items())),
                "complete_coverage": overall[h]["COMPLETE"] / total if total else None,
                "by_history_band": {
                    b: dict(sorted(c.items())) for b, c in sorted(by_band[h].items())
                },
                "by_subject_complete_coverage": {
                    s: round(c["COMPLETE"] / sum(c.values()), 4)
                    for s, c in sorted(by_subject[h].items())
                },
                "per_student_complete_coverage": describe(student_rates),
            }
        coverage[rule] = rule_doc
    report["horizon_coverage_h1_eligible_anchors"] = coverage
    # ----------------------------------------------------------------- per-subject support
    support: dict[str, Any] = {}
    for s, students, exposures, sup, err, students_err, days2 in db.execute(
        "SELECT h.subject_id, COUNT(DISTINCT h.student_id), SUM(h.exposure_confirmed), "
        "SUM(h.supervised), SUM(CASE WHEN h.supervised THEN h.y ELSE 0 END), "
        "COUNT(DISTINCT CASE WHEN h.y = 1 THEN h.student_id END), "
        "(SELECT COUNT(*) FROM (SELECT student_id FROM subject_history x WHERE x.subject_id = "
        "h.subject_id AND x.supervised = 1 GROUP BY student_id "
        "HAVING COUNT(DISTINCT CAST(causal_batch_index AS TEXT)) >= 2)) "
        "FROM subject_history h WHERE h.p30_mask = 1 GROUP BY h.subject_id ORDER BY 1"
    ):
        support[s] = {
            "students": students,
            "exposures": exposures,
            "supervised": sup,
            "errors": err,
            "correct": sup - err,
            "students_with_error": students_err,
            "students_with_supervision_in_two_or_more_batches": days2,
            "below_30_on": [
                k
                for k, v in (
                    ("errors", err),
                    ("correct", sup - err),
                    ("students_with_error", students_err),
                )  # fmt: skip
                if v < P30_THRESHOLD
            ],
        }
    report["p30_reserved_support_descriptive"] = {
        "note": "descriptive only; the P30 mask is frozen on PROJECT_TRAIN and is not changed by "
        "validation support (evaluation axis remains CONDITIONAL_CANDIDATE)",
        "subjects": support,
    }
    audit_totals = db.execute(
        "SELECT COUNT(*), SUM(trusted), SUM(n_events), SUM(n_tied_pairs), "
        "SUM(n_clock_ordered_pairs) FROM session_order_audit"
    ).fetchone()
    days_per_session = Counter(
        n
        for (n,) in db.execute(
            "SELECT COUNT(DISTINCT days_original) FROM event_ledger GROUP BY session_id"
        )
    )
    sessions_per_batch = Counter(
        n
        for (n,) in db.execute(
            "SELECT COUNT(DISTINCT session_id) FROM event_ledger "
            "GROUP BY student_id, causal_batch_index"
        )
    )
    report["session_order_audit"] = {
        "sessions": audit_totals[0],
        "trusted_sessions": audit_totals[1],
        "attempts": audit_totals[2],
        "consecutive_index_pairs": audit_totals[3] + audit_totals[4],
        "consecutive_pairs_same_days": audit_totals[3],
        "consecutive_pairs_days_increasing": audit_totals[4],
        "index_order_equals_provider_file_order": "all consecutive pairs (failures would "
        "make the session untrusted; 0 untrusted)",
        "distinct_days_values_per_session": dict(sorted(days_per_session.items())),
        "sessions_per_exact_time_batch": dict(sorted(sessions_per_batch.items())),
        "interpretation": "days is constant inside every provider session of this release, so "
        "the clock cannot corroborate within-session order (non-informative check). "
        "Precedence rests on the provider definition (sharedtask.duolingo.com/2018: the first 8 "
        "id characters represent the session, the next 2 denote the index of this exercise "
        "within the session) and on the 100% agreement of that index with the provider file "
        "serialization.",
    }
    Path(argv[1]).write_text(
        json.dumps(report, indent=1, sort_keys=True, ensure_ascii=False) + "\n",
        encoding="utf-8",
        newline="\n",
    )
    print(json.dumps({"written": argv[1], "status": report["status"]}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
