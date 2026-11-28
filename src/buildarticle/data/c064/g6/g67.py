"""Build the restricted G6.7 observation layer from the verified G6.6 closure."""

from __future__ import annotations

import hashlib
import json
import os
import sqlite3
from collections import Counter
from collections.abc import Callable, Iterator
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

from buildarticle.data.c064 import outcome_guard
from buildarticle.data.c064.g5 import access, common
from buildarticle.data.c064.g6 import g67_inputs as inputs
from buildarticle.data.c064.g6.assessability import PRIORS, detect
from buildarticle.data.c064.g6.contract import ClassifierOutput, validate_output
from buildarticle.data.c064.g6.graph_audit import graph_status
from buildarticle.data.c064.g6.inventory import SourceAnnotation, _pattern
from buildarticle.data.c064.g6.optimistic import POLICY_VERSION, Route, route_event
from buildarticle.data.c064.g6.patterns import Pattern
from buildarticle.data.c064.g6.policies import Observation, Policy, State, project
from buildarticle.data.c064.g6.source import Membership, load_membership
from buildarticle.data.c064.g6.store import STORE, STORE_FINGERPRINT, VerifiedRows

TARGET = STORE.parent / "g67/v1/observations.sqlite3"
CONFIG = inputs.ROOT / "configs/c064_g67_v1.json"
SCHEMA = "c064-g67-observations-v1"
QUARANTINE = "INHERITED_STRUCTURAL_QUARANTINE"

DDL = """
CREATE TABLE metadata (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE annotations (prompt_key TEXT PRIMARY KEY, record TEXT NOT NULL);
CREATE TABLE patterns (
    pattern_fp TEXT PRIMARY KEY, terminal_status TEXT NOT NULL, route TEXT NOT NULL,
    reference_fp TEXT NOT NULL, annotation_revision TEXT NOT NULL,
    model TEXT, prompt_version TEXT, event_evidence TEXT
);
CREATE TABLE pattern_subjects (
    pattern_fp TEXT NOT NULL REFERENCES patterns,
    subject_id TEXT NOT NULL, raw_state TEXT, raw_assessability TEXT,
    raw_evidence TEXT, correspondence_prior TEXT NOT NULL,
    detector_positions TEXT, operational_y INTEGER,
    abstain_y INTEGER, abstain_partial_y INTEGER, np5 INTEGER NOT NULL CHECK(np5 IN (0,1)),
    primary_y INTEGER, reason TEXT,
    PRIMARY KEY(pattern_fp, subject_id)
) WITHOUT ROWID;
CREATE TABLE events (
    event_id TEXT PRIMARY KEY, student_ref TEXT NOT NULL, item TEXT NOT NULL,
    prompt_key TEXT NOT NULL REFERENCES annotations, pattern_fp TEXT REFERENCES patterns,
    reference_fp TEXT NOT NULL, route TEXT NOT NULL, terminal_status TEXT NOT NULL,
    quarantine_reason TEXT, provider_split TEXT NOT NULL, replay_order INTEGER NOT NULL,
    source_order INTEGER NOT NULL, days REAL NOT NULL, days_original TEXT NOT NULL,
    days_tie INTEGER NOT NULL, session_type TEXT NOT NULL, session_id TEXT,
    response_seconds REAL, response_time_original TEXT, format TEXT NOT NULL,
    token_count INTEGER NOT NULL, UNIQUE(student_ref, replay_order), UNIQUE(event_id, pattern_fp)
);
CREATE TABLE observations (
    event_id TEXT NOT NULL, pattern_fp TEXT NOT NULL, subject_id TEXT NOT NULL,
    PRIMARY KEY(event_id, subject_id),
    FOREIGN KEY(event_id, pattern_fp) REFERENCES events(event_id, pattern_fp),
    FOREIGN KEY(pattern_fp, subject_id) REFERENCES pattern_subjects(pattern_fp, subject_id)
) WITHOUT ROWID;
CREATE INDEX observation_subject ON observations(subject_id, pattern_fp);
CREATE INDEX event_pattern ON events(pattern_fp);
CREATE VIEW subject_observations AS
SELECT e.*, s.subject_id, s.raw_state, s.raw_assessability, s.raw_evidence,
       s.correspondence_prior, s.detector_positions, s.operational_y, s.abstain_y,
       s.abstain_partial_y, s.np5, s.primary_y, (s.primary_y IS NOT NULL) AS primary_mask,
       CASE WHEN s.np5=0 THEN s.abstain_partial_y END AS masked_abstain_partial_y,
       s.reason, 1 AS exposure, p.model, p.prompt_version, p.annotation_revision,
       p.event_evidence, a.record AS candidate_annotation,
       CASE WHEN e.route='ERROR_SEMANTIC' THEN 'ABSTAIN'
            ELSE 'OPTIMISTIC_DETERMINISTIC_CORRECT' END AS attribution_policy,
       e.terminal_status AS attribution_origin,
       CASE WHEN s.operational_y IS NOT NULL THEN
           (SELECT value FROM metadata WHERE key='deterministic_policy') END AS policy_version,
       (SELECT value FROM metadata WHERE key='schema') AS schema_version,
       (SELECT value FROM metadata WHERE key='protocol_sha256') AS protocol_sha256,
       (SELECT value FROM metadata WHERE key='sources') AS source_fingerprints
FROM observations o
JOIN events e USING(event_id, pattern_fp)
JOIN pattern_subjects s USING(pattern_fp, subject_id)
JOIN patterns p USING(pattern_fp)
JOIN annotations a USING(prompt_key);
"""


def subject_rows(
    pattern: Pattern,
    output: ClassifierOutput | None,
    np5: frozenset[str],
) -> Iterator[tuple[Any, ...]]:
    req = pattern.request
    route = route_event(req.error_mask, req.candidate_subjects)
    inputs.require(route != Route.QUARANTINED_INVALID_LABELS, "invalid pattern labels")
    inputs.require(
        len(req.candidate_subjects) == len(set(req.candidate_subjects)),
        "duplicate candidate subject",
    )
    inputs.require(
        (output is not None) == (route == Route.ERROR_SEMANTIC),
        "missing or unexpected semantic attribution",
    )
    if output is not None:
        validate_output(req, output)
    judgments = {s.subject_id: s for s in output.subjects} if output else {}
    for sid in sorted(req.candidate_subjects):
        prior = PRIORS[sid][0]
        raw = judgments.get(sid)
        state = raw.state if raw else None
        assessability = raw.assessability if raw else None
        evidence = inputs.canonical(raw.model_dump(mode="json")) if raw else None
        operational = 0 if route == Route.FULLY_CORRECT_DETERMINISTIC else None
        detector = detect(sid, req.tokens) if operational is not None else None
        abstain = partial = None
        if raw:
            observation = Observation(
                sid,
                State(raw.state),
                raw.assessability
                in {
                    "ASSESSABLE",
                    "PARTIAL",
                },
            )
            abstain = project(observation, Policy.ABSTAIN, event_has_errors=True)
            partial = project(observation, Policy.ABSTAIN_PARTIAL, event_has_errors=True)
        excluded = sid in np5
        primary = None if excluded else operational if raw is None else abstain
        reason = "NP5_NOT_PRESERVED" if excluded else state if primary is None else None
        yield (
            sid,
            state,
            assessability,
            evidence,
            prior,
            inputs.canonical(detector) if detector is not None else None,
            operational,
            abstain,
            partial,
            int(excluded),
            primary,
            reason,
        )


def write_patterns(
    db: sqlite3.Connection,
    patterns: dict[str, Pattern],
    statuses: dict[str, str],
    outputs: dict[str, tuple[ClassifierOutput, str, str]],
    np5: frozenset[str],
) -> dict[str, tuple[str, str]]:
    routes: dict[str, tuple[str, str]] = {}
    for pid, pattern in sorted(patterns.items()):
        req = pattern.request
        output, model, prompt = outputs.get(pid, (None, None, None))
        reference = inputs.digest([t.surface for t in req.tokens])
        route = route_event(req.error_mask, req.candidate_subjects)
        routes[pid] = (route, reference)
        db.execute(
            "INSERT INTO patterns VALUES (?,?,?,?,?,?,?,?)",
            (
                pid,
                statuses[pid],
                route,
                reference,
                pattern.annotation_revision,
                model,
                prompt,
                inputs.canonical(output.event.model_dump(mode="json")) if output else None,
            ),
        )
        db.executemany(
            "INSERT INTO pattern_subjects VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
            ((pid, *row) for row in subject_rows(pattern, output, np5)),
        )
    return routes


def resolve_pattern(
    payload: dict[str, Any],
    annotation: SourceAnnotation,
    indexed: str | None,
) -> tuple[str | None, str | None]:
    try:
        actual = _pattern(payload, annotation).fingerprint()
    except (ValueError, TypeError, KeyError):
        inputs.require(indexed is None, "indexed pattern now structurally invalid")
        issues = graph_status(payload["tokens"])
        if not issues and payload["prompt"] is None:
            issues = {"missing_source_prompt"}
        inputs.require(bool(issues), "unexplained inherited structural quarantine")
        return None, inputs.canonical(sorted(issues))
    inputs.require(actual == indexed, "event-to-pattern fingerprint mismatch")
    return actual, None


def authorize_event(
    event: access.Event | None,
    membership: Membership,
    identity: tuple[str, str, str, int],
) -> access.Event:
    event_id, student, provider, order = identity
    if (
        event is None
        or event.event_id != event_id
        or membership.students.get(event_id) != student
        or event.student_id != student
        or membership.provider.get(event_id) != provider
        or event.original_split != provider
        or membership.replay_order.get(event_id) != order
    ):
        raise ValueError("event does not belong to the frozen training partition")
    return event


def write_events(
    db: sqlite3.Connection,
    statuses: dict[str, str],
    routes: dict[str, tuple[str, str]],
) -> dict[str, int]:
    membership = load_membership()
    metadata = {e.event_id: e for e in access.iter_train_events()}
    annotations: dict[str, SourceAnnotation] = {}
    prompt_keys = {e.prompt_key for e in metadata.values()}
    with closing(inputs.ro(common.STORE)) as source:
        for key, raw in source.execute(
            "SELECT u.prompt_key,k.record FROM units u JOIN cache k ON k.cache_key=u.cache_key "
            "WHERE u.phase='A1' AND u.pass_kind='primary' AND u.status='VALIDATED'"
        ):
            if key in prompt_keys:
                subjects = tuple(sorted(s["subject_id"] for s in json.loads(raw)["subjects"]))
                annotations[key] = SourceAnnotation(
                    subjects, hashlib.sha256(raw.encode()).hexdigest()
                )
                db.execute("INSERT INTO annotations VALUES (?,?)", (key, raw))
    counts: Counter[str] = Counter()
    seen_patterns: set[str] = set()
    with (
        closing(inputs.ro(inputs.INDEX)) as index,
        outcome_guard.outcome_audit(),
        outcome_guard._g6_store_connection(STORE) as source,
    ):
        verified = VerifiedRows(source)
        indexed = iter(
            index.execute(
                "SELECT event_id,student_ref,replay_order,days,format,seconds,n_tokens,kind,pattern_fp "
                "FROM events ORDER BY rowid"
            )
        )
        for event_id, student, provider, order, raw in verified:
            event = authorize_event(
                metadata.pop(event_id, None),
                membership,
                (event_id, student, provider, order),
            )
            payload = json.loads(raw)
            header = payload["header"]
            tokens = payload["tokens"]
            raw_time = header.get("time")
            seconds = None if raw_time in (None, "", "null") else float(raw_time)
            format_name = header.get("format") or "unknown"
            row = next(indexed, None)
            kind = "error" if any(t["outcome"] for t in tokens) else "correct"
            inputs.require(
                row is not None
                and row[:8]
                == (
                    event_id,
                    student,
                    order,
                    event.days,
                    format_name,
                    seconds,
                    len(tokens),
                    kind,
                )
                and float(header["days"]) == event.days
                and header["session"] == event.session_type,
                "training event index metadata mismatch",
            )
            assert row is not None
            pid, reason = resolve_pattern(payload, annotations[event.prompt_key], row[8])
            if pid is None:
                terminal = route = QUARANTINE
                reference = inputs.digest([t["surface"] for t in tokens])
            else:
                route, reference = routes[pid]
                terminal = statuses[pid]
                seen_patterns.add(pid)
            db.execute(
                "INSERT INTO events VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (
                    event_id,
                    student,
                    event.item,
                    event.prompt_key,
                    pid,
                    reference,
                    route,
                    terminal,
                    reason,
                    provider,
                    order,
                    event.order,
                    event.days,
                    header["days"],
                    int(event.tie),
                    event.session_type,
                    header.get("session_id"),
                    seconds,
                    raw_time,
                    format_name,
                    len(tokens),
                ),
            )
            counts[route] += 1
        verified.check()
        inputs.require(next(indexed, None) is None, "extra rows in event index")
    inputs.require(
        not metadata
        and sum(counts.values()) == len(membership.students)
        and len(set(membership.students.values())) == 1815,
        "incomplete frozen training population",
    )
    inputs.require(
        counts == inputs.EVENT_COUNTS and seen_patterns == statuses.keys(),
        "event route reconciliation failed",
    )
    db.execute("""
        INSERT INTO observations
        SELECT e.event_id,e.pattern_fp,s.subject_id FROM events e JOIN pattern_subjects s
        USING(pattern_fp)
    """)
    return dict(counts)


def logical_fingerprint(db: sqlite3.Connection) -> str:
    digest = hashlib.sha256()
    queries = (
        "SELECT * FROM metadata WHERE key NOT IN ('logical_sha256','status') ORDER BY key",
        "SELECT * FROM annotations ORDER BY prompt_key",
        "SELECT * FROM patterns ORDER BY pattern_fp",
        "SELECT * FROM pattern_subjects ORDER BY pattern_fp,subject_id",
        "SELECT * FROM events ORDER BY student_ref,replay_order",
        "SELECT * FROM observations ORDER BY event_id,subject_id",
    )
    for query in queries:
        digest.update((query + "\n").encode())
        for row in db.execute(query):
            digest.update((inputs.canonical(row) + "\n").encode())
    return digest.hexdigest()


def publish(target: Path, build: Callable[[sqlite3.Connection], None]) -> str:
    """Build in isolation, then publish without replacing an existing revision."""
    target.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix=".g67-staging-", dir=target.parent) as staging:
        candidate = Path(staging) / target.name
        with closing(sqlite3.connect(candidate)) as db, db:
            db.execute("PRAGMA foreign_keys=ON")
            db.execute("PRAGMA cache_size=-65536")
            db.executescript(DDL)
            build(db)
            inputs.require(
                db.execute("PRAGMA foreign_key_check").fetchone() is None,
                "broken event/subject references",
            )
            fingerprint = logical_fingerprint(db)
            db.executemany(
                "INSERT INTO metadata VALUES (?,?)",
                (
                    ("logical_sha256", fingerprint),
                    ("status", "COMPLETE"),
                ),
            )
        try:
            os.link(candidate, target)
        except FileExistsError:
            with closing(inputs.ro(target)) as db:
                meta = dict(db.execute("SELECT key,value FROM metadata"))
                inputs.require(
                    meta.get("status") == "COMPLETE"
                    and meta.get("logical_sha256") == fingerprint
                    and logical_fingerprint(db) == fingerprint,
                    "existing revision differs; choose a new reviewed revision",
                )
    return fingerprint


def materialize() -> str:
    fingerprints = inputs.verified_inputs()
    fingerprints["closure_manifest_logical"] = inputs.CLOSURE_FP
    fingerprints["training_token_store_logical"] = STORE_FINGERPRINT
    config = inputs.read(CONFIG)
    inputs.require(
        config["schema"] == SCHEMA
        and config["access"] == "RESTRICTED_LOCAL_EXPERIMENTAL"
        and config["downstream_provider_use"] == "UNRESOLVED_FOR_TRAINING",
        "invalid G6.7 local-only protocol",
    )
    patterns, statuses, np5 = inputs.load_patterns()
    outputs = inputs.load_attributions(patterns, statuses)

    def build(db: sqlite3.Connection) -> None:
        db.executemany(
            "INSERT INTO metadata VALUES (?,?)",
            {
                "schema": SCHEMA,
                "access": config["access"],
                "protocol_sha256": inputs.digest(config),
                "sources": inputs.canonical(fingerprints),
                "deterministic_policy": POLICY_VERSION,
            }.items(),
        )
        routes = write_patterns(db, patterns, statuses, outputs, np5)
        write_events(db, statuses, routes)

    return publish(TARGET, build)
