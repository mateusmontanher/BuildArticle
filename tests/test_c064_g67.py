"""G6.7 unit and transaction regressions using synthetic records."""

import sqlite3
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

from buildarticle.data.c064 import outcome_guard
from buildarticle.data.c064.g5.access import Event
from buildarticle.data.c064.g6 import g67_inputs as inputs
from buildarticle.data.c064.g6.contract import Assessability, ContractViolation, EvidenceKind
from buildarticle.data.c064.g6.g67 import (
    authorize_event,
    publish,
    resolve_pattern,
    subject_rows,
    write_patterns,
)
from buildarticle.data.c064.g6.inventory import SourceAnnotation, _pattern
from buildarticle.data.c064.g6.patterns import Pattern
from buildarticle.data.c064.g6.policies import State
from buildarticle.data.c064.g6.source import Membership
from tests.test_c064_g6_contract import REQUEST, judgement, output

SID = "determiners.articles"
EXCLUDED = "verb_forms.copula_selection"
PATTERN = Pattern(REQUEST, "reverse_translate", "es", "en", "annotation", "test-taxonomy")


@pytest.mark.parametrize(
    ("state", "positions", "expected"),
    [
        (State.ERROR_SUPPORTED, (3,), (1, 1)),
        (State.CORRECT_SUPPORTED, (2,), (0, None)),
        (State.AMBIGUOUS, (), (None, None)),
        (State.UNOBSERVED, (), (None, None)),
    ],
)
def test_semantic_projection(
    state: State,
    positions: tuple[int, ...],
    expected: tuple[int | None, int | None],
) -> None:
    assessability = (
        Assessability.INSUFFICIENT_EVIDENCE
        if state == State.UNOBSERVED
        else Assessability.ASSESSABLE
    )
    raw = judgement(
        state=state,
        direct_positions=positions,
        assessability=assessability,
        evidence_kind=EvidenceKind.DIRECT if positions else EvidenceKind.NONE,
    )
    attribution = inputs.checked_output(PATTERN, output(raw).model_dump_json())
    (row,) = subject_rows(PATTERN, attribution, frozenset())
    assert row[1:4] == (state, raw.assessability, inputs.canonical(raw.model_dump(mode="json")))
    assert row[6] is None
    assert row[7:9] == expected
    assert row[10] == expected[0]


def test_correct_projection_and_np5() -> None:
    pattern = replace(
        PATTERN,
        request=replace(
            REQUEST,
            error_mask=(0, 0, 0, 0),
            candidate_subjects=(SID, EXCLUDED),
        ),
    )
    rows = {r[0]: r[1:] for r in subject_rows(pattern, None, frozenset({EXCLUDED}))}
    assert rows[SID][:3] == (None, None, None)
    assert rows[SID][5:] == (0, None, None, 0, 0, None)
    assert rows[EXCLUDED][5:] == (0, None, None, 1, None, "NP5_NOT_PRESERVED")
    assert rows[EXCLUDED][3] == "NOT_PRESERVED"


def test_no_candidates() -> None:
    pattern = replace(PATTERN, request=replace(REQUEST, candidate_subjects=()))
    assert list(subject_rows(pattern, None, frozenset())) == []


def test_reject_missing_invalid_and_mismatched_attribution() -> None:
    with pytest.raises(ValueError, match="missing or unexpected"):
        list(subject_rows(PATTERN, None, frozenset()))
    with pytest.raises(ContractViolation, match="invalid_schema"):
        inputs.checked_output(PATTERN, "{}")
    with pytest.raises(ContractViolation, match="invalid_subject_id"):
        list(subject_rows(PATTERN, output(judgement(subject_id=EXCLUDED)), frozenset()))
    pattern = replace(PATTERN, request=replace(REQUEST, candidate_subjects=(SID, SID)))
    with pytest.raises(ValueError, match="duplicate candidate"):
        list(subject_rows(pattern, output(judgement()), frozenset()))


def test_event_pattern_identity_and_quarantine() -> None:
    payload: dict[str, Any] = {
        "prompt": "Sí",
        "header": {"format": "reverse_translate"},
        "tokens": [
            {
                "token_id": "synthetic01",
                "head": "0",
                "surface": "Yes",
                "pos": "INTJ",
                "morph": "_",
                "dependency": "root",
                "outcome": 0,
            }
        ],
    }
    annotation = SourceAnnotation((SID,), "test-revision")
    pid = _pattern(payload, annotation).fingerprint()
    assert resolve_pattern(payload, annotation, pid) == (pid, None)
    with pytest.raises(ValueError, match="fingerprint mismatch"):
        resolve_pattern(payload, SourceAnnotation((EXCLUDED,), "test-revision"), pid)
    payload["tokens"][0]["head"] = "1"
    assert "self_head" in (resolve_pattern(payload, annotation, None)[1] or "")
    with pytest.raises(ValueError, match="structurally invalid"):
        resolve_pattern(payload, annotation, pid)


def test_atomic_groups_reproducibility_and_recovery(tmp_path: Path) -> None:
    target = tmp_path / "observations.sqlite3"
    pattern = replace(
        PATTERN,
        request=replace(
            REQUEST,
            error_mask=(0, 0, 0, 0),
            candidate_subjects=(SID, EXCLUDED),
        ),
    )
    pid = pattern.fingerprint()

    def build(db: sqlite3.Connection) -> None:
        db.execute("INSERT INTO annotations VALUES ('prompt','{}')")
        routes = write_patterns(
            db,
            {pid: pattern},
            {pid: "DETERMINISTIC_CORRECT"},
            {},
            frozenset({EXCLUDED}),
        )
        route, reference = routes[pid]
        row = (
            "event",
            "student",
            "item",
            "prompt",
            pid,
            reference,
            route,
            "DETERMINISTIC_CORRECT",
            None,
            "dev",
            1,
            4,
            0.125,
            "0.125",
            1,
            "lesson",
            None,
            None,
            None,
            "reverse_translate",
            4,
        )
        db.execute("INSERT INTO events VALUES (" + ",".join("?" for _ in row) + ")", row)
        db.execute("INSERT INTO observations VALUES (?,?,?)", ("event", pid, SID))
        db.execute("INSERT INTO observations VALUES (?,?,?)", ("event", pid, EXCLUDED))
        with pytest.raises(sqlite3.IntegrityError):
            db.execute("INSERT INTO observations VALUES (?,?,?)", ("event", pid, EXCLUDED))
        with pytest.raises(sqlite3.IntegrityError):
            db.execute("INSERT INTO observations VALUES (?,?,?)", ("missing", pid, SID))

    def interrupted(db: sqlite3.Connection) -> None:
        build(db)
        raise InterruptedError

    with pytest.raises(InterruptedError):
        publish(target, interrupted)
    assert not target.exists()
    fp = publish(target, build)
    assert publish(target, build) == fp
    with sqlite3.connect(target) as db:
        rows = db.execute("""
            SELECT event_id, replay_order, source_order, days_original, days_tie,
                   session_id,response_seconds,provider_split
            FROM subject_observations
        """).fetchall()
    assert rows == [("event", 1, 4, "0.125", 1, None, None, "dev")] * 2

    def changed(db: sqlite3.Connection) -> None:
        build(db)
        db.execute("UPDATE events SET source_order=5")

    with pytest.raises(ValueError, match="existing revision differs"):
        publish(target, changed)
    assert publish(target, build) == fp


def test_reserved_outcomes_are_refused() -> None:
    reserved = outcome_guard.ROOT / "datasets/en_es.slam.20190204.test.key"
    with outcome_guard.outcome_audit():
        with pytest.raises(outcome_guard.OutcomeAccessViolation):
            reserved.read_bytes()
        with (
            pytest.raises(outcome_guard.OutcomeAccessViolation),
            outcome_guard._g6_store_connection(reserved),
        ):
            pytest.fail("reserved source opened")


def test_partition_identity_gate_before_payload_processing() -> None:
    membership = Membership({"event": "train"}, {"event": "test"}, {"event": 4})
    event = Event("event", "train", "item", "prompt", "test", "lesson", 0.5, 7, True)
    assert authorize_event(event, membership, ("event", "train", "test", 4)) == event
    with pytest.raises(ValueError, match="frozen training partition"):
        authorize_event(event, membership, ("event", "held-out", "test", 4))
    with pytest.raises(ValueError, match="frozen training partition"):
        authorize_event(None, membership, ("reserved_event", "held-out", "test", 1))
    with pytest.raises(ValueError, match="frozen training partition"):
        authorize_event(event, membership, ("event", "train", "dev", 4))
