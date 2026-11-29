"""Verify G7 against the frozen local project-train projection and Policy B."""

import csv
import json
from collections import Counter
from contextlib import closing
from pathlib import Path
from typing import Any, TypedDict

from g6_g68_integrity import logical_fingerprint, scoped_membership, verify_schema

from buildarticle.data.c064.g6 import g67_inputs as frozen

JOIN = """
    FROM observations o NOT INDEXED
    CROSS JOIN events e USING(event_id, pattern_fp)
    CROSS JOIN pattern_subjects p USING(pattern_fp, subject_id)
"""
NP5 = {
    "modality_mood.subjunctive",
    "noun_phrase.gender_number_agreement",
    "prepositions.preposition_article_contraction",
    "pronouns.formal_informal_address",
    "verb_forms.copula_selection",
}
THRESHOLDS = (10, 20, 30, 50, 100)


class Scenario(TypedDict):
    subjects: list[str]
    correct: int
    error: int


def qualifies(metrics: list[int], threshold: int) -> bool:
    return len(metrics) == 6 and min(metrics) >= threshold


def audit() -> dict[str, Any]:
    manifests = Path("data/manifests")
    g68 = frozen.read(manifests / "c064_g68_closure_manifest.json")
    g67 = frozen.read(manifests / "c064_g67_manifest.json")
    policy = frozen.read(manifests / "c064_g52r_preliminary_eligibility_policy_v1.json")
    subjects = set(policy["dispositions"])
    assert len(subjects) == 38
    partition = frozen.read(manifests / "c064_g52r_partition_protocol_v1.json")
    split = manifests / "split-v1.csv"
    assert frozen.sha(split) == partition["contract"]["partition_of_record"]["csv_sha256"]
    path = Path(g67["restricted_dataset"])
    assert path.stat().st_size == g67["database_bytes"]
    # Verify the complete event census before querying the observation layer.
    membership = scoped_membership()
    with closing(frozen.ro(path)) as db:
        db.execute("PRAGMA cache_size=-131072")
        for eid, sid, provider, order in db.execute(
            "SELECT event_id, student_ref, provider_split, replay_order FROM events"
        ):
            assert membership.pop(eid) == (sid, provider, order)
        assert not membership
        logical = logical_fingerprint(db)
        assert logical == g67["logical_sha256"] == g68["restricted_dataset_logical_sha256"]
        assert verify_schema(db) == g68["sqlite_schema_sha256"]
        assert db.execute("PRAGMA foreign_key_check").fetchone() is None
        assert db.execute(
            "SELECT COUNT(*) FROM (SELECT event_id, subject_id FROM observations "
            "GROUP BY 1,2 HAVING COUNT(*) != 1)"
        ).fetchone() == (0,)
        assert db.execute(
            "SELECT COUNT(*)" + JOIN + "WHERE primary_y IS NOT NULL AND np5 = 1"
        ).fetchone() == (0,)
        assert {
            sid
            for (sid,) in db.execute("SELECT DISTINCT subject_id FROM pattern_subjects WHERE np5=1")
        } == NP5
        metrics = {sid: [0] * 6 for sid in sorted(subjects)}
        for sid, y, patterns, events, students in db.execute(
            "SELECT subject_id, primary_y, COUNT(DISTINCT o.pattern_fp), COUNT(*), "
            "COUNT(DISTINCT e.student_ref)" + JOIN + "WHERE primary_y IS NOT NULL GROUP BY 1,2"
        ):
            assert y in (0, 1)
            metrics[sid][y] = patterns
            metrics[sid][2 + y] = events
            if y == 1:
                metrics[sid][4] = students
        for sid, students in db.execute(
            "SELECT subject_id, COUNT(*) FROM (SELECT subject_id, e.student_ref"
            + JOIN
            + "WHERE primary_y IS NOT NULL GROUP BY 1,2 HAVING COUNT(DISTINCT e.days)>=2)"
            " GROUP BY 1"
        ):
            metrics[sid][5] = students
        raw = db.execute("SELECT COUNT(*) FROM observations").fetchone()[0]
        assert raw == 1_635_321
        assert sum(m[2] for m in metrics.values()) == 1_191_423
        assert sum(m[3] for m in metrics.values()) == 111_405
        assert sum(bool(m[2] and m[3]) for m in metrics.values()) == 32
        training = set(policy["lists"]["training_candidates"])
        grid: dict[str, dict[str, Scenario]] = {}
        for k in THRESHOLDS:
            expanded = {sid for sid, m in metrics.items() if qualifies(m, k)}
            grid[str(k)] = {
                name: {
                    "subjects": sorted(selected),
                    "correct": sum(metrics[s][2] for s in selected),
                    "error": sum(metrics[s][3] for s in selected),
                }
                for name, selected in (("P", expanded & training), ("E", expanded))
            }
        effects = {}
        for name, scenario in grid["30"].items():
            ids = scenario["subjects"]
            clause = (
                "WHERE primary_y IS NOT NULL AND subject_id IN ("
                + (",".join("?" for _ in ids))
                + ")"
            )
            students, events, patterns = db.execute(
                "SELECT COUNT(DISTINCT e.student_ref), COUNT(DISTINCT e.event_id), "
                "COUNT(DISTINCT e.pattern_fp)" + JOIN + clause,
                ids,
            ).fetchone()
            routes = Counter(
                {
                    f"{route}|y={y}": count
                    for route, y, count in db.execute(
                        "SELECT e.route, primary_y, COUNT(*)" + JOIN + clause + " GROUP BY 1,2", ids
                    )
                }
            )
            assert routes.total() == scenario["correct"] + scenario["error"]
            effects[name + "30"] = {
                "students_with_eligible_observations": students,
                "students_without_eligible_observations": 1815 - students,
                "distinct_events": events,
                "distinct_patterns": patterns,
                "subject_event_observations_by_route_class": dict(routes),
            }
    taxonomy_manifest = frozen.read(frozen.TAXONOMY.with_name("taxonomy_manifest.json"))
    crosswalk = frozen.TAXONOMY.with_name("shared_subject_equivalence.csv")
    assert frozen.sha(crosswalk) == taxonomy_manifest["files_sha256"][crosswalk.name]
    return {
        "schema": "c064-g7-independent-source-qa-v1",
        "database_logical_sha256": logical,
        "database_physical_sha256": frozen.sha(path),
        "split_sha256": frozen.sha(split),
        "subjects": metrics,
        "support_order": [
            "correct_patterns",
            "error_patterns",
            "correct_events",
            "error_events",
            "students_error",
            "students_with_primary_on_two_or_more_days",
        ],
        "grid": grid,
        "scenario_impact": effects,
        "raw_observations": raw,
        "np5_primary_observations": 0,
        "foreign_key_violations": 0,
        "duplicate_subject_event_pairs": 0,
    }


def compare_support(result: dict[str, Any]) -> None:
    path = Path("data/reports/c064_g7_support_matrix.csv")
    with path.open(encoding="utf-8", newline="") as handle:
        rows = list(csv.DictReader(handle))
    assert len(rows) == len(result["subjects"])
    assert {r["subject_id"] for r in rows} == result["subjects"].keys()
    for row in rows:
        sid = row["subject_id"]
        assert [int(row[k]) for k in result["support_order"]] == result["subjects"][sid]
        for column, scenario in (("p30", "P"), ("e30", "E")):
            assert bool(int(row[column])) == (sid in result["grid"]["30"][scenario]["subjects"])


if __name__ == "__main__":
    result = audit()
    if Path("data/reports/c064_g7_support_matrix.csv").exists():
        compare_support(result)
    Path("data/reports/c064_g7_independent_source_qa.json").write_text(
        json.dumps(result, indent=2, sort_keys=True) + "\n", encoding="utf-8", newline="\n"
    )
