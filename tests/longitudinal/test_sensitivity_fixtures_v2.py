"""LP-R3 sensitivity fixtures: causal validity and perturbation locality."""

from __future__ import annotations

import json
from collections import Counter
from dataclasses import asdict, fields, replace
from pathlib import Path
from typing import Any

import pytest

from buildarticle.longitudinal import sensitivity_fixtures_v2 as fx
from buildarticle.longitudinal.adapters.llm_v2 import LlmAdapterConfig
from buildarticle.longitudinal.contracts import (
    HistoricalEvent,
    HistorySnapshot,
    serialize_history,
    serialize_history_calendar_v2,
)

META = Path("runs/longitudinal-pilot-v1/trajectories/lp1-A-r1/meta.json")


def _by_id(snapshot: HistorySnapshot) -> dict[str, dict[str, Any]]:
    return {e.event_id: asdict(e) for e in snapshot.events}


def _subject_events(snapshot: HistorySnapshot, subject: str) -> list[HistoricalEvent]:
    return [e for e in snapshot.events if e.target_subject == subject]


def _counts(snapshot: HistorySnapshot, subject: str) -> Counter[str]:
    return Counter(e.outcome_status for e in _subject_events(snapshot, subject))


def _others(snapshot: HistorySnapshot, subject: str) -> dict[str, dict[str, Any]]:
    return {k: v for k, v in _by_id(snapshot).items() if v["target_subject"] != subject}


def test_subject_constants() -> None:
    ids = fx.LP1_ELIGIBLE_SUBJECT_IDS
    assert len(ids) == 21 and list(ids) == sorted(set(ids))
    assert set(fx.FIXTURE_SUBJECT_IDS) <= set(ids) and len(fx.FIXTURE_SUBJECT_IDS) == 8
    assert list(fx.FIXTURE_SUBJECT_IDS) == sorted(fx.FIXTURE_SUBJECT_IDS)
    if META.exists():  # read-only cross-check against the LP1 trajectory metadata
        meta = json.loads(META.read_text(encoding="utf-8"))
        assert tuple(meta["eligible_subject_ids"]) == ids


@pytest.mark.parametrize("fixture", fx.standard_fixture_set(), ids=lambda f: f.fixture_id)
def test_fixture_is_causal_valid(fixture: fx.SensitivityFixture) -> None:
    snap = fixture.snapshot
    times = [e.t_seconds for e in snap.events]
    assert all(a < b for a, b in zip(times, times[1:], strict=False))
    assert all(t < snap.prediction_t_seconds for t in times)
    assert all(e.day < snap.as_of_day for e in snap.events)
    assert len({e.event_id for e in snap.events}) == len(snap.events)
    for e in snap.events:
        assert fx.elapsed_day(e.t_seconds) == fx.LESSON_ELAPSED_DAYS[e.day - 1]
        assert e.target_subject in snap.eligible_subject_ids
    days = [e.day for e in snap.events]
    assert days == sorted(days)
    assert fx.elapsed_day(snap.prediction_t_seconds) == fx.PREDICTION_ELAPSED_DAY
    assert fx.LESSON_ELAPSED_DAYS[-1] < fx.PREDICTION_ELAPSED_DAY
    cal = json.loads(serialize_history_calendar_v2(snap))
    assert cal["prediction_lesson_index"] == snap.as_of_day
    assert cal["prediction_elapsed_day"] == fx.PREDICTION_ELAPSED_DAY
    for lesson in cal["lessons"]:
        assert lesson["elapsed_day"] == fx.LESSON_ELAPSED_DAYS[lesson["lesson_index"] - 1]
        assert lesson["elapsed_day"] != lesson["lesson_index"] or lesson["lesson_index"] <= 3
    serialize_history(snap)  # the LP1 serializer accepts it as well


def test_base_design() -> None:
    snap = fx.base_snapshot()
    assert snap.as_of_day == 13 and len(snap.events) == 12 * 8
    for i, subject in enumerate(fx.FIXTURE_SUBJECT_IDS):
        counts = _counts(snap, subject)
        assert counts["INCORRECT"] == i + 1
        assert sum(counts.values()) == 12
    assert any(len(e.all_tags) > 1 for e in snap.events)
    assert any(e.outcome_status == "NOT_ASSESSABLE" for e in snap.events)
    assert fx.base_snapshot().snapshot_id == snap.snapshot_id


def test_increase_errors_changes_only_that_subjects_outcomes() -> None:
    fixture = fx.increase_errors()
    subject = fixture.perturbed_subject
    assert subject is not None and fixture.expected_direction == "UP"
    base, new = fx.base_snapshot(), fixture.snapshot
    assert _others(base, subject) == _others(new, subject)
    assert _counts(new, subject)["INCORRECT"] >= _counts(base, subject)["INCORRECT"] + 5
    assert _counts(new, subject)["CORRECT"] == 0
    assert _counts(new, subject)["NOT_ASSESSABLE"] == _counts(base, subject)["NOT_ASSESSABLE"]
    b, n = _by_id(base), _by_id(new)
    assert set(b) == set(n)
    for key in b:
        diff = {f for f in b[key] if b[key][f] != n[key][f]}
        assert diff <= {"y", "outcome_status"}


def test_errors_to_correct_changes_only_that_subjects_outcomes() -> None:
    fixture = fx.errors_to_correct()
    subject = fixture.perturbed_subject
    assert subject is not None and fixture.expected_direction == "DOWN"
    base, new = fx.base_snapshot(), fixture.snapshot
    assert _others(base, subject) == _others(new, subject)
    assert _counts(base, subject)["INCORRECT"] == 8 and _counts(new, subject)["INCORRECT"] == 0
    b, n = _by_id(base), _by_id(new)
    assert set(b) == set(n)
    assert all({f for f in b[k] if b[k][f] != n[k][f]} <= {"y", "outcome_status"} for k in b)


def test_recency_moves_last_practice_keeping_counts() -> None:
    fixture = fx.recency()
    subject = fixture.perturbed_subject
    assert subject is not None and fixture.expected_direction == "UP"
    base, new = fx.base_snapshot(), fixture.snapshot
    assert _others(base, subject) == _others(new, subject)
    assert _counts(base, subject) == _counts(new, subject)
    old_events, new_events = _subject_events(base, subject), _subject_events(new, subject)
    key = ("outcome_status", "duration_s", "all_tags", "exercise_id")
    assert Counter(tuple(getattr(e, k) for k in key) for e in old_events) == Counter(
        tuple(getattr(e, k) for k in key) for e in new_events
    )
    last_old = fx.elapsed_day(max(e.t_seconds for e in old_events))
    last_new = fx.elapsed_day(max(e.t_seconds for e in new_events))
    assert last_old == fx.LESSON_ELAPSED_DAYS[-1] and last_new <= last_old - 7
    others_last = max(e.t_seconds for e in new.events if e.target_subject != subject)
    assert fx.elapsed_day(others_last) == fx.LESSON_ELAPSED_DAYS[-1]


@pytest.mark.parametrize("subject", fx.FIXTURE_SUBJECT_IDS)
def test_semantic_perturbations_work_for_every_subject(subject: str) -> None:
    for build in (fx.increase_errors, fx.errors_to_correct, fx.recency):
        fixture = build(subject)
        assert fixture.perturbed_subject == subject
        assert _others(fx.base_snapshot(), subject) == _others(fixture.snapshot, subject)


def test_unknown_subject_rejected() -> None:
    with pytest.raises(ValueError):
        fx.increase_errors("tense_aspect.not_a_subject")


def test_presentation_fixtures_keep_semantics() -> None:
    base = fx.base_snapshot()
    config_fields = {f.name for f in fields(LlmAdapterConfig)}
    for fixture in (fx.permute_input_order(), fx.opaque_relabel()):
        assert fixture.snapshot.snapshot_id == base.snapshot_id
        assert not fixture.semantics_changed and fixture.expected_direction == "NONE_REQUIRED"
        assert fixture.presentation and set(fixture.presentation) <= config_fields
        replace(LlmAdapterConfig(), **fixture.presentation)


def test_fixture_set_is_deterministic_and_documented() -> None:
    a = [f.document() for f in fx.standard_fixture_set()]
    b = [f.document() for f in fx.standard_fixture_set()]
    assert a == b and fx.fixture_set_fingerprint() == fx.fixture_set_fingerprint()
    assert len({d["fixture_id"] for d in a}) == len(a)
    assert all(d["base_snapshot_id"] == fx.base_snapshot().snapshot_id for d in a)
    semantic = [d for d in a if d["semantics_changed"]]
    assert {d["snapshot_id"] for d in semantic}.isdisjoint({fx.base_snapshot().snapshot_id})


def test_assess_response_verdicts() -> None:
    order = list(fx.FIXTURE_SUBJECT_IDS)
    up = fx.increase_errors(order[3])
    raised = [order[3], *order[:3], *order[4:]]
    lowered = [*order[:3], *order[4:], order[3]]
    assert fx.assess_response(up, order, raised) == {
        "fixture_id": up.fixture_id,
        "rank_shift": 3,
        "verdict": "COHERENT",
    }
    assert fx.assess_response(up, order, order)["verdict"] == "UNCHANGED"
    assert fx.assess_response(up, order, lowered)["verdict"] == "INCOHERENT"
    down = fx.errors_to_correct(order[3])
    assert fx.assess_response(down, order, lowered)["verdict"] == "COHERENT"
    assert fx.assess_response(down, order, raised)["verdict"] == "INCOHERENT"
    perm = fx.permute_input_order()
    assert fx.assess_response(perm, order, order)["verdict"] == "INVARIANT"
    assert fx.assess_response(perm, order, raised)["verdict"] == "CHANGED"
    with pytest.raises(ValueError):
        fx.assess_response(up, order, order[:-1])
