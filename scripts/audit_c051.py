"""Read-only, independent audit of frozen pairs, blind exports and raw train histories."""

import hashlib
import json
import sqlite3
from collections import Counter
from pathlib import Path

from audit_c0 import require
from audit_c05 import csv_rows, source_attempts


def main() -> None:
    data = Path("data")
    reports = data / "reports"
    local = data / "processed/m1_1_c051"
    dry = json.loads((local / "dry-run.json").read_bytes())
    cohort = json.loads((local / "cohort.json").read_bytes())
    manifest = json.loads((local / "manifest.json").read_bytes())
    plan = dry["plan"]
    old = csv_rows(reports / "m1_1_micro_pilot_events.csv")
    new = csv_rows(reports / "m1_1_c051_new_students_events.csv")
    pairs = csv_rows(reports / "m1_1_c051_protocol_comparison.csv")
    blind = csv_rows(reports / "m1_1_c051_blind_human_review.csv")
    new_items = csv_rows(reports / "m1_1_c051_new_items.csv")
    split = {r["student_ref"]: r for r in csv_rows(data / "manifests/split-v1.csv")}
    paths = [reports / f for f in ("m1_1_micro_pilot_events.csv", "m1_1_micro_pilot_items.csv")]
    paths += [
        data / "processed/m1_1_c0_5/frozen-sample.json",
        data / "taxonomy/pedagogical-c0_5-provisional-v1.json",
    ]
    for path in paths:
        require(
            hashlib.sha256(path.read_bytes()).hexdigest() == dry["baseline_digests"][path.name],
            "original V1 artifact changed",
        )
    require(
        len(new) == len(cohort["events"]) == len({r["event_id_alias"] for r in new}),
        "missing or duplicate events",
    )
    require(
        new
        == sorted(
            new,
            key=lambda r: (r["student_alias"], float(r["day_relative"]), int(r["sequence_index"])),
        ),
        "event chronology",
    )
    require(len(pairs) == len(plan["old"]) + len(plan["new"]), "wrong paired sample size")
    require(
        {r["canonical_item_hash"] for r in pairs if r["comparison_group"] == "old"}
        == set(plan["old"]),
        "unbalanced old pairing",
    )
    require(
        {r["canonical_item_hash"] for r in pairs if r["comparison_group"] == "new"}
        == set(plan["new"]),
        "unbalanced new pairing",
    )
    require(len(blind) == len({r["item_alias"] for r in blind}) == 50, "invalid blind sample")
    require(
        set(blind[0])
        == {
            "item_alias",
            "source_language",
            "target_language",
            "exercise_type",
            "prompt",
            "reference",
            "human_subject_ids",
            "human_uncertainty_or_abstention",
            "reviewer_comments",
        },
        "blind export leaks classification columns",
    )
    require(sum(int(r["occurrences"]) for r in new_items) == len(new), "unreconciled item reuse")
    items = {r["evidence_hash"]: r for r in new_items}
    for event in new:
        item = items[event["evidence_hash"]]
        require(
            item["v2_subject"] == event["offline_training_subject"]
            and item["v2_tags"] == event["all_tags"],
            "invalid V2 propagation",
        )
    people: set[str] = set()
    for track in ("en_es", "fr_en"):
        group, _ = source_attempts(
            Path("datasets"), track, split, [e for e in old + new if e["track"] == track]
        )
        require(len(group) == 10 and not people & group, "overlap in study train cohorts")
        people |= group
    db = sqlite3.connect("file:data/processed/m1_1_c0/identity-v1.sqlite3?mode=ro", uri=True)
    planned = {r["classification_key"] for r in plan["calls"]}
    allowed = {r[0] for r in db.execute("SELECT classification_key FROM c051_scope_items")}
    require(len(planned) == len(plan["calls"]) and planned == allowed, "scope diverged")
    ledger = list(
        db.execute(
            "SELECT classification_key,billed_nano_usd,reserved_nano_usd,"
            "input_tokens FROM c051_usage"
        )
    )
    require({r[0] for r in ledger} <= planned, "out-of-scope call")
    billed = sum(r[1] if r[1] is not None else r[2] for r in ledger)
    require(billed == manifest["usage"]["accounted_nano_usd"] <= 250_000_000, "budget mismatch")
    require(all(r[1] is None or r[1] == 42 * r[3] for r in ledger), "provider usage mismatch")
    catalog = json.loads(paths[-1].read_bytes())
    subject_ids = {s["subject_id"] for s in catalog["subjects"]}
    expected = {(r["item_hash"], r["version"]): r["classification_key"] for r in plan["calls"]}
    for pair in pairs:
        key = expected[pair["canonical_item_hash"], "v2"]
        cached = db.execute(
            """
            SELECT label_cache.status, all_tags, label_cache.error_code, validated_answers
            FROM label_cache JOIN c051_usage USING (classification_key)
            WHERE classification_key=? AND c051_usage.status='success'
        """,
            (key,),
        ).fetchone()
        if cached is None:
            require(not pair["v2_scores"], "export includes an unvalidated V2 response")
            continue
        status, tags_json, reason, scores_json = cached
        scores = json.loads(scores_json)
        require(set(scores) == subject_ids, "unknown or missing V2 subjects")
        require(all(0 <= p <= 1 for p in scores.values()), "out-of-range V2 answer")
        tags = sorted(s for s, p in scores.items() if p >= 0.70)
        sole = (
            tags[0]
            if len(tags) == 1 and all(p <= 0.30 for s, p in scores.items() if s != tags[0])
            else ""
        )
        if tags:
            target_status, target_reason = "classified", None
        elif all(p <= 0.30 for p in scores.values()):
            target_status, target_reason = "abstained", "no_applicable_subject"
        else:
            target_status, target_reason = "needs_review", "ambiguous_requires_review"
        require(
            (status, reason, json.loads(tags_json)) == (target_status, target_reason, tags)
            and pair["v2_status"] == status
            and json.loads(pair["v2_tags"]) == tags
            and json.loads(pair["v2_scores"]) == scores
            and pair["v2_subject"] == sole,
            "V2 decision differs from validated scores or export",
        )
    require(
        db.execute(
            "SELECT count(*),sum(input_tokens),sum(billed_nano_usd) FROM c05_usage"
        ).fetchone()
        == (297, 542850, 22799700),
        "original V1 ledger changed",
    )
    db.close()
    original_items = csv_rows(reports / "m1_1_micro_pilot_items.csv")
    diagnosed = [x for x in original_items if x["reason"] == "insufficient_semantic_evidence"]
    reasons = Counter(x["reason"] for x in original_items if x["canonical_item_hash"])
    high = sum(
        any(
            value >= 0.7 and key != "evidence_sufficient"
            for key, value in json.loads(x["noul_scores"]).items()
        )
        for x in diagnosed
    )
    short = sum(len(json.loads(x["evidence"])["prompt_normalized"].split()) <= 2 for x in diagnosed)
    require(
        reasons == {"": 218, "no_clear_subject": 39, "insufficient_semantic_evidence": 40}
        and (high, short) == (30, 34),
        "baseline diagnostics mismatch",
    )
    print(
        f"PASS: {len(people)} disjoint train students, {len(new)} new attempts, "
        f"{len(pairs)} cohort pair rows, {len(blind)} blind items, "
        f"{len(ledger)} billed/reserved calls"
    )


if __name__ == "__main__":
    main()
