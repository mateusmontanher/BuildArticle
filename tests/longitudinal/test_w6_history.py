"""W6 - TrajectoryStore and HistoryAccess (append-only history, seal, prefix snapshots)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from buildarticle.longitudinal.contracts import (
    HistoricalEvent,
    OutcomeStatus,
    event_id,
    lesson_id,
    lesson_start_seconds,
)
from buildarticle.longitudinal.history import (
    HistoryAccess,
    IntegrityViolation,
    LessonConflict,
    TrajectoryMeta,
    TrajectorySealedError,
    TrajectoryStore,
    append_line_durable,
    read_jsonl,
)

TID = "lp1-A-r1"
SUBJECTS = ("adj", "nou", "ver")
OUTCOME: dict[int | None, OutcomeStatus] = {1: "INCORRECT", 0: "CORRECT", None: "NOT_ASSESSABLE"}


def _meta(n_days: int = 3) -> TrajectoryMeta:
    return TrajectoryMeta(TID, "A", n_days, SUBJECTS, "sched-fp", "bank-fp", "corr-v1")


def _lesson(day: int, *, outcomes: tuple[int | None, ...] = (1, 0)) -> tuple[HistoricalEvent, ...]:
    lid = lesson_id(TID, day)
    t = lesson_start_seconds(day)
    events = []
    for pos, y in enumerate(outcomes):
        status = OUTCOME[y]
        subject = SUBJECTS[(day + pos) % len(SUBJECTS)]
        events.append(
            HistoricalEvent(
                event_id(lid, pos),
                TID,
                lid,
                day,
                pos,
                t + 20 * pos,
                subject,
                (subject,),
                f"ex-{day}-{pos}",
                y,
                status,
                12.5,
            )
        )
    return tuple(events)


def _store(tmp_path: Path, n_days: int = 3) -> TrajectoryStore:
    return TrajectoryStore.create(tmp_path / TID, _meta(n_days))


def test_append_reload_and_idempotent_duplicate(tmp_path: Path) -> None:
    store = _store(tmp_path)
    assert store.append_lesson(1, _lesson(1)) == "APPENDED"
    assert store.append_lesson(1, _lesson(1)) == "ALREADY_PRESENT"
    with pytest.raises(LessonConflict):
        store.append_lesson(1, _lesson(1, outcomes=(0, 0)))
    reopened = TrajectoryStore.open(tmp_path / TID)
    assert reopened.events() == _lesson(1)
    assert reopened.completed_days() == 1
    assert not list((tmp_path / TID).glob("*.tmp"))
    assert not list((tmp_path / TID).glob(".*.tmp"))


def test_day_must_be_next_and_t_monotonic(tmp_path: Path) -> None:
    store = _store(tmp_path)
    with pytest.raises(IntegrityViolation):
        store.append_lesson(2, _lesson(2))
    bad = list(_lesson(1))
    bad[1] = HistoricalEvent(
        **{
            **{f: getattr(bad[1], f) for f in bad[1].__dataclass_fields__},
            "t_seconds": bad[0].t_seconds,
        }
    )
    with pytest.raises(IntegrityViolation, match="t_seconds"):
        store.append_lesson(1, bad)
    assert store.completed_days() == 0


def test_public_tags_must_be_eligible(tmp_path: Path) -> None:
    store = _store(tmp_path)
    e = _lesson(1)[0]
    leaky = HistoricalEvent(
        **{
            **{f: getattr(e, f) for f in e.__dataclass_fields__},
            "all_tags": tuple(sorted((e.target_subject, "zz-not-eligible"))),
        }
    )
    with pytest.raises(IntegrityViolation, match="all_tags"):
        store.append_lesson(1, [leaky])


def test_metadata_change_on_resume_refused(tmp_path: Path) -> None:
    _store(tmp_path)
    changed = TrajectoryMeta(TID, "A", 3, SUBJECTS, "OTHER-schedule", "bank-fp", "corr-v1")
    with pytest.raises(IntegrityViolation, match="schedule_fingerprint"):
        TrajectoryStore.create(tmp_path / TID, changed)


def test_seal_requires_complete_and_blocks_appends(tmp_path: Path) -> None:
    store = _store(tmp_path, n_days=2)
    store.append_lesson(1, _lesson(1))
    with pytest.raises(IntegrityViolation, match="cannot seal"):
        store.seal()
    store.append_lesson(2, _lesson(2))
    doc = store.seal()
    assert doc == store.seal()  # idempotent
    assert doc["n_events"] == 4 and len(doc["lessons"]) == 2
    with pytest.raises(TrajectorySealedError):
        store.append_lesson(3, _lesson(3))


def test_seal_detects_tampering(tmp_path: Path) -> None:
    store = _store(tmp_path, n_days=1)
    store.append_lesson(1, _lesson(1))
    store.seal()
    path = tmp_path / TID / "events.jsonl"
    path.write_bytes(path.read_bytes().replace(b'"duration_s":12.5', b'"duration_s":13.5', 1))
    with pytest.raises(IntegrityViolation, match="seal"):
        TrajectoryStore.open(tmp_path / TID).verify_seal()
    with pytest.raises(IntegrityViolation):
        HistoryAccess(TrajectoryStore.open(tmp_path / TID))


def test_snapshot_prefix_isolation_and_identity(tmp_path: Path) -> None:
    store = _store(tmp_path)
    for d in (1, 2, 3):
        store.append_lesson(d, _lesson(d))
    store.seal()
    access = HistoryAccess(store)
    for day in (1, 2, 3):
        snap = access.snapshot(day)
        assert all(e.day < day for e in snap.events)
        assert len(snap.events) == 2 * (day - 1)
        assert snap.prediction_t_seconds == lesson_start_seconds(day)
        assert snap.eligible_subject_ids == SUBJECTS
        assert access.snapshot(day) is snap  # same immutable object for every predictor
    other = HistoryAccess(TrajectoryStore.open(tmp_path / TID))
    assert other.snapshot(3).snapshot_id == access.snapshot(3).snapshot_id
    with pytest.raises(ValueError):
        access.snapshot(4)


def test_live_access_refuses_incomplete_prefix(tmp_path: Path) -> None:
    store = _store(tmp_path)
    with pytest.raises(IntegrityViolation):
        HistoryAccess(store)  # not sealed
    live = HistoryAccess(store, require_seal=False)
    assert live.snapshot(1).events == ()
    with pytest.raises(IntegrityViolation, match="incomplete"):
        live.snapshot(3)


def test_torn_events_file_is_an_integrity_violation(tmp_path: Path) -> None:
    store = _store(tmp_path)
    store.append_lesson(1, _lesson(1))
    with (tmp_path / TID / "events.jsonl").open("ab") as h:
        h.write(b'{"day":2')
    with pytest.raises(IntegrityViolation, match="unterminated"):
        TrajectoryStore.open(tmp_path / TID)


def test_jsonl_append_repairs_torn_tail(tmp_path: Path) -> None:
    path = tmp_path / "x.jsonl"
    append_line_durable(path, json.dumps({"a": 1}))
    with path.open("ab") as h:
        h.write(b'{"a":')
    rows, torn = read_jsonl(path)
    assert rows == [{"a": 1}] and torn == 5
    append_line_durable(path, json.dumps({"a": 2}))
    assert read_jsonl(path) == ([{"a": 1}, {"a": 2}], 0)
