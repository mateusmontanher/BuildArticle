"""Read-only G6.7 reconciliation using direct SQL, without the materializer or projector."""

import hashlib
import json
import sqlite3
from collections import Counter
from contextlib import closing
from pathlib import Path
from typing import Any

from buildarticle.data.c064.g5.access import iter_train_events
from buildarticle.data.c064.g5.common import STORE as ANNOTATION_STORE
from buildarticle.data.c064.g6.assessability import PRIORS
from buildarticle.data.c064.g6.g67_inputs import (
    G63,
    G66,
    INDEX,
    MANIFESTS,
    RECONCILIATION,
    REPORTS,
    TERMINAL,
    digest,
    read,
    ro,
)

COUNTS = """
count(*) AS observations,
count(DISTINCT o.pattern_fp) AS unique_patterns,
count(DISTINCT e.student_ref) AS students,
count(s.primary_y) AS primary_observations,
count(*) - count(s.primary_y) AS missing_outcomes_and_exposures,
sum(s.np5) AS np5_exclusions,
count(NULLIF(s.primary_y,1)) AS primary_correct,
count(NULLIF(s.primary_y,0)) AS primary_error,
count(NULLIF(s.abstain_y,1)) AS unmasked_semantic_correct,
count(NULLIF(s.abstain_y,0)) AS unmasked_semantic_error,
count(s.operational_y) AS unmasked_deterministic_correct,
sum(s.raw_state IS 'AMBIGUOUS') AS ambiguous,
sum(s.raw_state IS 'UNOBSERVED') AS unobserved,
count(s.abstain_partial_y) AS unmasked_partial_error,
sum(s.abstain_partial_y IS 1 AND s.np5=0) AS masked_partial_error
"""
JOINS = """
FROM observations o JOIN pattern_subjects s USING(pattern_fp,subject_id)
JOIN events e USING(event_id,pattern_fp)
"""
TARGETS = {"det_y0": 967027, "sem_y0": 224396, "sem_y1": 111405}


def check(condition: bool, description: str) -> None:
    if not condition:
        raise ValueError(description)


def write(directory: Path, name: str, doc: object) -> None:
    (directory / f"c064_g67_{name}.json").write_text(
        json.dumps(doc, indent=2, sort_keys=True, ensure_ascii=False) + "\n",
        encoding="utf-8",
        newline="\n",
    )


def verify_rows(db: sqlite3.Connection) -> dict[str, bool]:
    db.execute("ATTACH DATABASE ? AS source", (INDEX.resolve().as_uri() + "?mode=ro&immutable=1",))
    mismatches = db.execute("""
        SELECT count(*) FROM source.events i LEFT JOIN main.events e USING(event_id)
        WHERE e.event_id IS NULL OR e.pattern_fp IS NOT i.pattern_fp
        OR e.student_ref IS NOT i.student_ref OR e.replay_order IS NOT i.replay_order
        OR e.days IS NOT i.days OR e.response_seconds IS NOT i.seconds
        OR e.format IS NOT i.format OR e.token_count IS NOT i.n_tokens
    """).fetchone()[0]
    check(
        mismatches == 0
        and db.execute("""
        SELECT (SELECT count(*) FROM source.events) = (SELECT count(*) FROM main.events)
    """).fetchone()[0]
        == 1,
        "event index coverage or source metadata changed",
    )
    check(
        dict(db.execute("SELECT pattern_fp,terminal_status FROM patterns"))
        == read(TERMINAL)["statuses"],
        "terminal inventory changed",
    )
    db.execute(
        "ATTACH DATABASE ? AS annotation_source",
        (ANNOTATION_STORE.as_uri() + "?mode=ro&immutable=1",),
    )
    check(
        db.execute("""
        SELECT count(*) FROM annotations a
        LEFT JOIN annotation_source.units u ON a.prompt_key=u.prompt_key AND u.phase='A1'
            AND u.pass_kind='primary' AND u.status='VALIDATED'
        LEFT JOIN annotation_source.cache k ON k.cache_key=u.cache_key
        WHERE a.record IS NOT k.record
    """).fetchone()[0]
        == 0,
        "source annotations changed",
    )
    expected = db.execute("""
        SELECT count(*) FROM main.events e JOIN pattern_subjects s USING(pattern_fp)
    """).fetchone()[0]
    check(
        db.execute("SELECT count(*) FROM observations").fetchone()[0] == expected
        and db.execute("PRAGMA foreign_key_check").fetchone() is None,
        "observation cardinality or references changed",
    )
    check(
        db.execute("""
        SELECT count(*) FROM events e LEFT JOIN patterns p USING(pattern_fp)
        WHERE (e.pattern_fp IS NULL AND
              (e.route!='INHERITED_STRUCTURAL_QUARANTINE' OR e.quarantine_reason IS NULL))
           OR (e.pattern_fp IS NOT NULL AND
              (e.route!=p.route OR e.terminal_status!=p.terminal_status
               OR e.reference_fp!=p.reference_fp OR e.quarantine_reason IS NOT NULL))
    """).fetchone()[0]
        == 0,
        "invalid event terminal state",
    )
    check(
        db.execute("""
        WITH expected AS (
            SELECT DISTINCT e.pattern_fp, json_extract(c.value,'$.subject_id') AS subject_id
            FROM events e JOIN annotations a USING(prompt_key),
              json_each(a.record,'$.subjects') c WHERE e.pattern_fp IS NOT NULL
        )
        SELECT NOT EXISTS (
            SELECT * FROM expected EXCEPT SELECT pattern_fp,subject_id FROM pattern_subjects
        ) AND NOT EXISTS (
            SELECT pattern_fp,subject_id FROM pattern_subjects EXCEPT SELECT * FROM expected
        )
    """).fetchone()[0]
        == 1,
        "candidate subjects changed",
    )
    check(
        db.execute("""
        SELECT count(*) FROM pattern_subjects s JOIN patterns p USING(pattern_fp)
        WHERE abstain_y IS NOT CASE raw_state WHEN 'ERROR_SUPPORTED' THEN 1
                                              WHEN 'CORRECT_SUPPORTED' THEN 0 END
           OR abstain_partial_y IS NOT CASE raw_state WHEN 'ERROR_SUPPORTED' THEN 1 END
           OR operational_y IS NOT CASE p.route WHEN 'FULLY_CORRECT_DETERMINISTIC' THEN 0 END
           OR primary_y IS NOT CASE WHEN np5=0 THEN coalesce(operational_y, abstain_y) END
           OR (operational_y IS NOT NULL AND
              (raw_state IS NOT NULL OR raw_evidence IS NOT NULL OR p.model IS NOT NULL))
           OR (operational_y IS NULL AND (raw_evidence IS NULL OR p.model IS NULL))
           OR np5 != (correspondence_prior='NOT_PRESERVED')
    """).fetchone()[0]
        == 0,
        "projection or NP5 policy mismatch",
    )
    cursor = iter(
        db.execute("""
        SELECT event_id,student_ref,item,prompt_key,provider_split,source_order,
               days,days_tie,session_type FROM events ORDER BY event_id
    """)
    )
    count = 0
    for event in sorted(iter_train_events(), key=lambda e: e.event_id):
        check(
            next(cursor, None)
            == (
                event.event_id,
                event.student_id,
                event.item,
                event.prompt_key,
                event.original_split,
                event.order,
                event.days,
                int(event.tie),
                event.session_type,
            ),
            "training event identity or temporal metadata changed",
        )
        count += 1
    check(next(cursor, None) is None and count == 535638, "training event census mismatch")
    return dict.fromkeys(
        (
            "one_to_one_source_event_index",
            "terminal_status",
            "original_annotations",
            "observation_multiplicity_and_fk",
            "quarantine",
            "exact_candidates",
            "projections_and_np5",
            "training_metadata_and_atomic_event_groups",
        ),
        True,
    )


def verify_ledger_evidence(db: sqlite3.Connection) -> None:
    """Compare full stored judgements directly to the successful ledger JSON."""
    statuses = read(TERMINAL)["statuses"]
    mapping = {
        entry["payload_fp"]: entry["pattern_id"]
        for entry in read(G63 / "sample_manifest.json")["entries"]
    }
    checked: set[str] = set()

    def verify(pid: str, raw: str | bytes, origin: str) -> None:
        check(pid not in checked and statuses[pid] == origin, "wrong evidence origin")
        checked.add(pid)
        payload = json.loads(raw)
        model, stored_event = db.execute(
            "SELECT model,event_evidence FROM patterns WHERE pattern_fp=?",
            (pid,),
        ).fetchone()
        check(
            bool(model)
            and all(json.loads(stored_event)[k] == v for k, v in payload["event"].items()),
            "event evidence changed",
        )
        subjects = {
            sid: json.loads(evidence)
            for sid, evidence in db.execute(
                "SELECT subject_id,raw_evidence FROM pattern_subjects WHERE pattern_fp=?",
                (pid,),
            )
        }
        check(len(subjects) == len(payload["subjects"]), "semantic evidence coverage changed")
        for judgment in payload["subjects"]:
            stored = subjects[judgment["subject_id"]]
            check(all(stored[k] == v for k, v in judgment.items()), "subject evidence changed")

    with closing(ro(G63 / "ledger_v3_1.sqlite3")) as ledger:
        for payload, raw in ledger.execute(
            "SELECT payload_fp,raw_response FROM g6_attempts "
            "WHERE status='success' AND repeat_index=0"
        ):
            pid = mapping[payload]
            if statuses.get(pid) == "PILOT_REUSED":
                verify(pid, raw, "PILOT_REUSED")
    for n in range(1, 5):
        with closing(ro(G66 / f"tranche{n}/ledger_production.sqlite3")) as ledger:
            for pid, raw in ledger.execute(
                "SELECT cache_key,raw_response FROM g6_attempts WHERE status='success'"
            ):
                verify(pid, raw, f"VALIDATED_T{n}")
    check(len(checked) == 21748, "semantic output inventory changed")


def report_support(db: sqlite3.Connection) -> dict[str, Any]:
    cursor = db.execute(f"SELECT o.subject_id,{COUNTS} {JOINS} GROUP BY o.subject_id")
    names = [column[0] for column in cursor.description]
    rows = {row[0]: dict(zip(names[1:], row[1:], strict=True)) for row in cursor}
    for sid, support in rows.items():
        prior, limitation = PRIORS[sid]
        per_student = db.execute(
            f"""
            SELECT count(*), sum(s.primary_y IS 1) {JOINS}
            WHERE o.subject_id=? GROUP BY e.student_ref
        """,
            (sid,),
        ).fetchall()
        observations = support["observations"]
        errors = support["primary_error"]
        support.update(
            historical_events=observations,
            correspondence_prior=prior,
            cross_language_limitation=limitation,
            observations_per_student_histogram=dict(Counter(n for n, _ in per_student)),
            primary_errors_per_student_histogram=dict(Counter(n for _, n in per_student)),
            largest_student_observation_share=max(n for n, _ in per_student) / observations,
            largest_student_primary_error_share=max(n for _, n in per_student) / errors
            if errors
            else None,
            primary_coverage=support["primary_observations"] / observations,
            by_raw_assessability=dict(
                db.execute(
                    f"""
                SELECT coalesce(s.raw_assessability,'ABSENT'),count(*) {JOINS}
                WHERE o.subject_id=? GROUP BY 1
            """,
                    (sid,),
                )
            ),
        )
    return rows


def reconcile(target: Path) -> None:
    with closing(ro(target)) as db:
        db.execute("PRAGMA cache_size=-65536")
        checks = verify_rows(db)
        verify_ledger_evidence(db)
        checks["full_semantic_evidence_against_ledgers"] = True
        meta = dict(db.execute("SELECT key,value FROM metadata"))
        check(meta["status"] == "COMPLETE", "dataset was not committed")
        cursor = db.execute(f"SELECT e.route,{COUNTS} {JOINS} GROUP BY e.route")
        names = [column[0] for column in cursor.description][1:]
        routes = {row[0]: dict(zip(names, row[1:], strict=True)) for row in cursor}
        sem, det = routes["ERROR_SEMANTIC"], routes["FULLY_CORRECT_DETERMINISTIC"]
        actual = {
            "det_y0": det["primary_correct"],
            "sem_y0": sem["primary_correct"],
            "sem_y1": sem["primary_error"],
        }
        closure = read(RECONCILIATION)["subject_rows"]["event_weighted"]
        check(actual == {key: closure[key] for key in actual}, "closure primary count mismatch")
        check(actual == TARGETS, "requested primary counts differ from closure and output")
        checks["primary_counts_match_frozen_closure"] = True
        event_routes = dict(db.execute("SELECT route,count(*) FROM events GROUP BY route"))
        check(
            event_routes
            == {
                "ERROR_SEMANTIC": 128219,
                "FULLY_CORRECT_DETERMINISTIC": 360869,
                "NO_CANDIDATES": 33646,
                "INHERITED_STRUCTURAL_QUARANTINE": 12904,
            },
            "unexpected route population",
        )
        checks["event_population"] = True
        support = report_support(db)
        checks["subject_support"] = sum(s["observations"] for s in support.values()) == sum(
            route["observations"] for route in routes.values()
        )
        check(checks["subject_support"], "subject support does not reconcile")
        total = {
            col: sum(route[col] for route in routes.values())
            for col in names
            if col not in {"students", "unique_patterns"}
        }
        totals = {
            **total,
            "students": db.execute("SELECT count(DISTINCT student_ref) FROM events").fetchone()[0],
            "patterns": db.execute("SELECT count(*) FROM patterns").fetchone()[0],
            "events": sum(event_routes.values()),
        }
        check(
            totals["students"] == 1815 and totals["patterns"] == 29513,
            "unexpected student or pattern count",
        )
        aggregate = {
            "schema": "c064-g67-aggregate-v1",
            "totals": totals,
            "event_routes": event_routes,
            "by_status": dict(db.execute("SELECT terminal_status,count(*) FROM events GROUP BY 1")),
            "quarantine_reasons": dict(
                db.execute("""
                SELECT quarantine_reason,count(*) FROM events
                WHERE quarantine_reason IS NOT NULL GROUP BY 1
            """)
            ),
            "observation_routes": routes,
            "primary_counts": actual,
            "primary_targets": TARGETS,
            "primary_delta": {key: actual[key] - TARGETS[key] for key in actual},
        }
        logical = meta["logical_sha256"]
    write(REPORTS, "aggregate", aggregate)
    write(
        REPORTS, "subject_support", {"schema": "c064-g67-subject-support-v1", "subjects": support}
    )
    write(
        REPORTS,
        "independent_reconciliation",
        {
            "schema": "c064-g67-independent-reconciliation-v1",
            "status": "PASS",
            "checks": checks,
            "logical_sha256": logical,
        },
    )
    manifest = {
        "schema": "c064-g67-manifest-v1",
        "dataset_status": "COMPLETE",
        "access": meta["access"],
        "downstream_provider_training_use": "UNRESOLVED",
        "protocol_sha256": meta["protocol_sha256"],
        "input_fingerprints": json.loads(meta["sources"]),
        "logical_sha256": logical,
        "restricted_dataset": "data/processed/m1_1_c064_g6/restricted/g67/v1/observations.sqlite3",
        "database_bytes": target.stat().st_size,
        "reports_sha256": {
            name: hashlib.sha256((REPORTS / f"c064_g67_{name}.json").read_bytes()).hexdigest()
            for name in ("aggregate", "subject_support", "independent_reconciliation")
        },
    }
    write(MANIFESTS, "manifest", {**manifest, "manifest_fingerprint": digest(manifest)})
    print(json.dumps({"checks": checks, "totals": totals, "logical_sha256": logical}))
