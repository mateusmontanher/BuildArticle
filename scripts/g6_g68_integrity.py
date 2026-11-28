"""Independent read-only verification of the frozen training observation layer."""

import ast
import csv
import gzip
import hashlib
import json
import pickle
import sqlite3
from collections import Counter
from contextlib import closing
from dataclasses import asdict
from typing import Any

from g6_g67_independent_check import check, verify_ledger_evidence, verify_rows

from buildarticle.data.c064 import outcome_guard
from buildarticle.data.c064.g5.common import TAXONOMY_VERSION
from buildarticle.data.c064.g6 import g67_inputs as frozen
from buildarticle.data.c064.g6.assessability import PRIORS, detect
from buildarticle.data.c064.g6.contract import parse_output, validate_output
from buildarticle.data.c064.g6.store import STORE
from buildarticle.data.c064.g52r import partition

LOGICAL = "114c2f98b2b43ae6a82b24028e740ccfb4c780fabbfa73e9cbdf6c781bea8cdc"
TARGET = STORE.parent / "g67/v1/observations.sqlite3"
TABLE_ORDER = (
    ("metadata WHERE key NOT IN ('logical_sha256','status')", "key"),
    ("annotations", "prompt_key"),
    ("patterns", "pattern_fp"),
    ("pattern_subjects", "pattern_fp,subject_id"),
    ("events", "student_ref,replay_order"),
    ("observations", "event_id,subject_id"),
)


def canonical(value: object) -> bytes:
    return json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    ).encode("utf-8")


def logical_fingerprint(db: sqlite3.Connection) -> str:
    digest = hashlib.sha256()
    for table, order in TABLE_ORDER:
        statement = f"SELECT * FROM {table} ORDER BY {order}"
        digest.update(statement.encode() + b"\n")
        for row in db.execute(statement):
            digest.update(canonical(row) + b"\n")
    return digest.hexdigest()


def ordered_mask(tokens: list[dict[str, Any]]) -> tuple[int, ...]:
    labels = tuple(token["outcome"] for token in tokens)
    check(all(type(label) is int and label in (0, 1) for label in labels), "invalid token label")
    return labels


def structural_issues(tokens: list[dict[str, Any]]) -> set[str]:
    """Determine the original unrepairable graph findings by walking each head chain."""
    if not tokens:
        return {"empty_sequence"}
    positions = [int(t["token_id"][-2:]) for t in tokens]
    heads = {pos: int(t["head"]) for pos, t in zip(positions, tokens, strict=True)}
    issues = set()
    if len(heads) != len(tokens):
        issues.add("duplicate_positions")
    if positions != list(range(1, len(tokens) + 1)):
        issues.add("noncontiguous_or_unordered_positions")
    if sum(head == 0 for head in heads.values()) != 1:
        issues.add("not_exactly_one_root")
    if any(
        (heads[pos] == 0) != (t["dependency"].lower() == "root")
        for pos, t in zip(positions, tokens, strict=True)
    ):
        issues.add("root_relation_mismatch")
    if any(head != 0 and head not in heads for head in heads.values()):
        issues.add("head_references_absent_position")
    for start, head in heads.items():
        if start == head:
            issues.add("self_head")
        seen = {start}
        while head and head in heads:
            if head in seen:
                issues.add("cycle")
                break
            seen.add(head)
            head = heads[head]
    return issues


def event_pattern(
    payload: dict[str, Any],
    subjects: list[str],
    revision: str,
    taxonomy: str,
) -> dict[str, Any]:
    tokens = payload["tokens"]
    offsets = {int(t["token_id"][-2:]): i for i, t in enumerate(tokens)}
    return {
        "request": {
            "tokens": [
                {
                    "position": i,
                    "surface": t["surface"],
                    "pos": t["pos"],
                    "morphology": [["provider_raw", t["morph"]]],
                    "relation": t["dependency"],
                    "head": offsets[int(t["head"])] if int(t["head"]) else None,
                }
                for i, t in enumerate(tokens)
            ],
            "error_mask": ordered_mask(tokens),
            "source_prompt": payload["prompt"],
            "candidate_subjects": subjects,
            "alignment_evidence": None,
            "protocol_version": "g6-attribution-provisional-v1",
        },
        "exercise_format": payload["header"].get("format", ""),
        "source_language": "es",
        "reference_language": "en",
        "annotation_revision": revision,
        "taxonomy_version": taxonomy,
        "schema_version": "g6-pattern-v1",
    }


def scoped_membership() -> dict[str, tuple[str, str, int]]:
    manifest = frozen.read(partition.MANIFEST)
    semantic = {
        k: v for k, v in manifest.items() if k not in ("semantic_fingerprint", "operational")
    }
    pinned = "82fa25f58cdb7f76ed4d20d878e050544813ac57f4e867551fdbacab52aa8e7d"
    check(
        hashlib.sha256(canonical(semantic)).hexdigest()
        == manifest["semantic_fingerprint"]["value"]
        == pinned,
        "Policy B manifest mismatch",
    )
    splits = frozen.MANIFESTS / "split-v1.csv"
    check(
        frozen.sha(splits) == manifest["contract"]["partition_of_record"]["csv_sha256"],
        "split manifest fingerprint mismatch",
    )
    with splits.open(encoding="utf-8", newline="") as handle:
        training = {
            r["student_ref"]
            for r in csv.DictReader(handle)
            if r["track"] == "en_es" and r["split"] == "train"
        }
    check(
        frozen.sha(partition.RESTRICTED_TABLE) == manifest["restricted_table"]["sha256"],
        "training membership fingerprint mismatch",
    )
    result = {}
    with gzip.open(partition.RESTRICTED_TABLE, "rt", encoding="utf-8", newline="") as handle:
        for r in csv.DictReader(handle):
            sid, eid, provider = r["student_ref"], r["event_id"], r["provider_split"]
            check(
                eid not in result
                and sid in training
                and r["project_split"] == "train"
                and provider in ("train", "dev", "test"),
                "partition membership invalid",
            )
            result[eid] = (sid, provider, int(r["replay_order"]))
    check(
        {r[0] for r in result.values()} == training and len(training) == 1815,
        "train student census mismatch",
    )
    return result


def verify_census(db: sqlite3.Connection, patterns: dict[str, Any]) -> dict[str, Any]:
    membership = scoped_membership()
    annotations = {}
    for key, record in db.execute("SELECT * FROM annotations"):
        annotations[key] = (
            sorted(s["subject_id"] for s in json.loads(record)["subjects"]),
            hashlib.sha256(record.encode()).hexdigest(),
        )
    rows = iter(
        db.execute("""
        SELECT e.event_id,e.student_ref,e.provider_split,e.replay_order,e.pattern_fp,e.prompt_key,
               e.reference_fp,e.route,e.terminal_status,e.quarantine_reason,e.days_original,
               e.session_type,e.session_id,e.response_time_original,i.kind
        FROM source.events i JOIN main.events e USING(event_id) ORDER BY i.rowid
    """)
    )
    seen: dict[str, bytes] = {}
    strata: Counter[tuple[str, str, str]] = Counter()
    token_digest = hashlib.sha256()
    with outcome_guard.outcome_audit(), outcome_guard._g6_store_connection(STORE) as source:
        for raw in source.execute(
            "SELECT event_id,student_ref,provider,replay_order,payload FROM events ORDER BY rowid"
        ):
            eid, sid, provider, order, body = raw
            check(
                membership.pop(eid, None) == (sid, provider, order), "unauthorized training event"
            )
            token_digest.update(canonical(raw) + b"\n")
            row = next(rows)
            check(row[:4] == raw[:4], "event identity or Policy B replay mismatch")
            payload = json.loads(body)
            tokens = payload["tokens"]
            header = payload["header"]
            labels = ordered_mask(tokens)
            kind = "error" if any(labels) else "correct"
            check(
                row[10:]
                == (
                    header["days"],
                    header["session"],
                    header.get("session_id"),
                    header.get("time"),
                    kind,
                ),
                "source temporal detail or kind changed",
            )
            reference = hashlib.sha256(canonical([t["surface"] for t in tokens])).hexdigest()
            check(row[6] == reference, "reference fingerprint mismatch")
            issues = structural_issues(tokens)
            if payload["prompt"] is None and not issues:
                issues.add("missing_source_prompt")
            if issues:
                check(
                    row[4] is None
                    and row[7] == row[8] == "INHERITED_STRUCTURAL_QUARANTINE"
                    and json.loads(row[9]) == sorted(issues),
                    "inherited graph finding changed",
                )
            else:
                subjects, version = annotations[row[5]]
                exact = canonical(event_pattern(payload, subjects, version, TAXONOMY_VERSION))
                pid = hashlib.sha256(exact).hexdigest()
                route = (
                    "NO_CANDIDATES"
                    if not subjects
                    else "ERROR_SEMANTIC"
                    if kind == "error"
                    else "FULLY_CORRECT_DETERMINISTIC"
                )
                check(
                    pid == row[4] and route == row[7] and pid in patterns,
                    "event pattern identity or route mismatch",
                )
                if pid not in seen:
                    seen[pid] = canonical(asdict(patterns[pid]))
                check(exact == seen[pid], "pattern collision or drift")
                status = row[8]
                expected = (
                    f"NO_CANDIDATE_{kind.upper()}"
                    if not subjects
                    else "DETERMINISTIC_CORRECT"
                    if kind == "correct"
                    else status
                )
                check(
                    status == expected
                    and (route != "ERROR_SEMANTIC" or status.startswith(("PILOT_", "VALIDATED_"))),
                    "terminal status disagrees",
                )

            strata[row[7], kind, provider] += 1
    check(
        not membership and next(rows, None) is None and seen.keys() == patterns.keys(),
        "unreconciled events or patterns",
    )
    check(
        token_digest.hexdigest()
        == frozen.read(frozen.MANIFESTS / "c064_g6_phase1_closure_manifest.json")["inputs"][
            "restricted_training_projection_logical_sha256"
        ],
        "training token store mismatch",
    )
    return {
        "training_token_logical_sha256": token_digest.hexdigest(),
        "routes_by_event_error_and_provider_split": {"|".join(k): v for k, v in strata.items()},
    }


def verify_policies(db: sqlite3.Connection, patterns: dict[str, Any]) -> None:
    protocol = frozen.read(frozen.MANIFESTS / "c064_g66_tranche1_execution_protocol.json")
    np5 = set(
        protocol["protocol"]["policy"]["not_preserved_subjects_excluded_from_primary_outcomes"]
    )
    check(
        len(np5) == 5
        and np5 == {sid for sid, (prior, _) in PRIORS.items() if prior == "NOT_PRESERVED"},
        "NP5 protocol mismatch",
    )
    for pid, origin, model, prompt, evidence, revision in db.execute(
        "SELECT pattern_fp,terminal_status,model,prompt_version,event_evidence,annotation_revision "
        "FROM patterns"
    ):
        pattern = patterns[pid]
        check(revision == pattern.annotation_revision, "annotation revision mismatch")
        rows = db.execute(
            "SELECT subject_id,raw_evidence,raw_state,raw_assessability,reason,np5,"
            "correspondence_prior,detector_positions,primary_y "
            "FROM pattern_subjects WHERE pattern_fp=?",
            (pid,),
        ).fetchall()
        check(
            {r[0] for r in rows} == set(pattern.request.candidate_subjects),
            "pattern candidate expansion mismatch",
        )
        if origin == "PILOT_REUSED":
            check(
                (model, prompt) == ("haiku", "g6.3-haiku-attribution-prompt-v1"),
                "wrong pilot classifier provenance",
            )
        elif origin.startswith("VALIDATED_T"):
            check(
                (model, prompt) == ("claude-haiku-5-5", "g6.6-haiku-batch-prompt-v1"),
                "wrong production classifier provenance",
            )
        else:
            check(
                model is prompt is evidence is None, "nonsemantic route has classifier provenance"
            )
        if evidence:
            joined = {
                "schema_version": "g6-attribution-output-v1",
                "event": json.loads(evidence),
                "subjects": [json.loads(r[1]) for r in rows],
            }
            validate_output(pattern.request, parse_output(canonical(joined)))
        for sid, raw, state, assessability, reason, excluded, prior, detector, y in rows:
            semantics = json.loads(raw) if raw else {}
            check(
                (state, assessability) == (semantics.get("state"), semantics.get("assessability"))
                and prior == PRIORS[sid][0]
                and excluded == int(sid in np5),
                "raw evidence or correspondence metadata mismatch",
            )
            expected_reason = "NP5_NOT_PRESERVED" if excluded else state if y is None else None
            check(reason == expected_reason, "missingness reason mismatch")
            positions = (
                detect(sid, pattern.request.tokens) if origin == "DETERMINISTIC_CORRECT" else None
            )
            check(
                detector == (canonical(positions).decode() if positions is not None else None),
                "descriptive detector metadata changed",
            )


def verify_schema(db: sqlite3.Connection) -> str:
    """Verify physical constraints and the observation view against the frozen DDL."""
    path = frozen.ROOT / "src/buildarticle/data/c064/g6/g67.py"
    tree = ast.parse(path.read_text(encoding="utf-8"))
    ddl = next(
        ast.literal_eval(stmt.value)
        for stmt in tree.body
        if isinstance(stmt, ast.Assign)
        and any(isinstance(t, ast.Name) and t.id == "DDL" for t in stmt.targets)
    )
    query = (
        "SELECT type,name,tbl_name,sql FROM sqlite_schema "
        "WHERE name NOT LIKE 'sqlite_%' ORDER BY type,name"
    )
    with closing(sqlite3.connect(":memory:")) as reference:
        reference.executescript(ddl)
        expected = reference.execute(query).fetchall()
    check(db.execute(query).fetchall() == expected, "SQLite schema or observation view changed")
    return hashlib.sha256(canonical(expected)).hexdigest()


def audit(db: sqlite3.Connection) -> dict[str, Any]:
    sources = frozen.verified_inputs()
    manifest = frozen.read(frozen.MANIFESTS / "c064_g67_manifest.json")
    fingerprint = manifest.pop("manifest_fingerprint")
    check(
        hashlib.sha256(canonical(manifest)).hexdigest() == fingerprint,
        "G6.7 manifest digest mismatch",
    )
    with (frozen.G66 / "patterns.pkl").open("rb") as handle:
        patterns = pickle.load(handle)
    schema_sha = verify_schema(db)
    checks = verify_rows(db)
    verify_ledger_evidence(db)
    verify_policies(db, patterns)
    census = verify_census(db, patterns)
    check(db.execute("PRAGMA main.integrity_check").fetchall() == [("ok",)], "SQLite integrity")
    meta = dict(db.execute("SELECT key,value FROM metadata"))
    logical = logical_fingerprint(db)
    check(
        logical == LOGICAL == manifest["logical_sha256"] == meta["logical_sha256"],
        "logical dataset fingerprint mismatch",
    )
    config = frozen.read(frozen.ROOT / "configs/c064_g67_v1.json")
    policy = "g6.6-hybrid-attribution-v1-optimistic-correct"
    check(
        meta["access"] == config["access"] == "RESTRICTED_LOCAL_EXPERIMENTAL"
        and meta["status"] == "COMPLETE"
        and meta["schema"] == config["schema"]
        and meta["deterministic_policy"] == config["deterministic_policy"] == policy
        and meta["protocol_sha256"] == hashlib.sha256(canonical(config)).hexdigest(),
        "configuration or provenance mismatch",
    )
    sources.update(
        closure_manifest_logical=frozen.CLOSURE_FP,
        training_token_store_logical=census["training_token_logical_sha256"],
    )
    check(
        sources == manifest["input_fingerprints"] == json.loads(meta["sources"]),
        "protected source fingerprints mismatch",
    )
    checks.update(
        dict.fromkeys(
            (
                "ledger_evidence_and_contract",
                "raw_state_np5_reason_classifier_and_detector",
                "every_training_event_token_mask_pattern_and_reference",
                "partition_policy_b",
                "original_temporal_fields",
                "sqlite_integrity",
                "constraints_and_observation_view",
                "canonical_dataset_fingerprint",
                "protected_input_fingerprints",
                "schema_and_policy_versions",
            ),
            True,
        )
    )
    return {
        "checks": checks,
        "logical_sha256": logical,
        "sources": sources,
        "sqlite_schema_sha256": schema_sha,
        **census,
    }


if __name__ == "__main__":
    with closing(frozen.ro(TARGET)) as database:
        database.execute("PRAGMA cache_size=-98304")
        result = audit(database)
    path = frozen.REPORTS / "c064_g68_invariants.json"
    path.write_bytes(json.dumps(result, indent=2, sort_keys=True).encode() + b"\n")
    print(result["logical_sha256"], len(result["checks"]))
