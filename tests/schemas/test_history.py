"""Chronology validation and student/branch isolation (pure functions, no store)."""

import pytest

from buildarticle.schemas import (
    BranchId,
    ChronologyError,
    DuplicateEventError,
    HistoryIntegrityError,
    HistoryKey,
    IncompleteEventError,
    MixedHistoryError,
    StudentEvent,
    StudentId,
    event_sort_key,
    group_by_history,
    sort_events,
    validate_event_chronology,
)
from tests.fixtures.factories import at, make_event, make_offline_event


def key(student: str, branch: str) -> HistoryKey:
    return (StudentId(student), BranchId(branch))


def ev(event_id: str, minute: float, **kw: object) -> StudentEvent:
    kw.setdefault("lesson_id", f"l-{event_id}")
    kw.setdefault("exercise_id", f"x-{event_id}")
    return make_event(event_id=event_id, timestamp=at(minute), **kw)


def test_empty_and_single_sequences_are_valid() -> None:
    validate_event_chronology([])
    validate_event_chronology([ev("a", 0)])


def test_ordered_events_accepted() -> None:
    validate_event_chronology([ev("a", 0), ev("b", 1), ev("c", 5)])


def test_out_of_order_rejected() -> None:
    with pytest.raises(ChronologyError):
        validate_event_chronology([ev("a", 5), ev("b", 1)])


def test_equal_timestamps_ordered_by_session_then_exercise_then_event_id() -> None:
    first = ev("z", 0, session_index=1, exercise_id="x9")
    second = ev("a", 0, session_index=2, exercise_id="x1")
    validate_event_chronology([first, second])  # session decides before exercise
    with pytest.raises(ChronologyError):
        validate_event_chronology([second, first])

    by_exercise = [ev("z", 0, exercise_id="x1"), ev("a", 0, exercise_id="x2")]
    validate_event_chronology(by_exercise)
    with pytest.raises(ChronologyError):
        validate_event_chronology(by_exercise[::-1])

    by_id = [
        ev("a", 0, exercise_id="x1", lesson_id="l1"),
        ev("b", 0, exercise_id="x1", lesson_id="l2"),
    ]
    validate_event_chronology(by_id)
    with pytest.raises(ChronologyError):
        validate_event_chronology(by_id[::-1])


def test_missing_session_index_sorts_before_present_one() -> None:
    no_session = ev("a", 0)
    with_session = ev("b", 0, session_index=1)
    validate_event_chronology([no_session, with_session])
    with pytest.raises(ChronologyError):
        validate_event_chronology([with_session, no_session])


def test_sort_events_is_deterministic_and_input_order_independent() -> None:
    events = [ev("b", 0, exercise_id="x1"), ev("a", 0, exercise_id="x1"), ev("c", -1)]
    expected = [e.event_id for e in sort_events(events)]
    assert expected == ["c", "a", "b"]
    assert [e.event_id for e in sort_events(reversed(events))] == expected
    assert event_sort_key(events[2]) < event_sort_key(events[1])
    validate_event_chronology(sort_events(events))


def test_mixed_cross_instants_use_instants_not_wall_clock() -> None:
    plus3 = make_event(event_id="a", timestamp="2026-01-05T15:30:00+03:00")  # 12:30 UTC
    utc = make_event(event_id="b", timestamp=at(10), lesson_id="l2", exercise_id="x2")  # 12:10
    with pytest.raises(ChronologyError):
        validate_event_chronology([plus3, utc])
    validate_event_chronology([utc, plus3])


def test_duplicate_event_id_rejected() -> None:
    with pytest.raises(DuplicateEventError, match="event_id"):
        validate_event_chronology([ev("a", 0), ev("a", 1, lesson_id="l2", exercise_id="x2")])


def test_duplicate_idempotency_key_rejected() -> None:
    first = make_event(event_id="a", timestamp=at(0))
    second = make_event(event_id="b", timestamp=at(1))
    assert first.idempotency_key == second.idempotency_key
    with pytest.raises(DuplicateEventError, match="idempotency"):
        validate_event_chronology([first, second])


def attempt_record(event_id: str, minute: float, *, observed: bool, **kw: object) -> StudentEvent:
    """Same attempt (lesson l1, exercise x1), pending or observed."""
    response = {"response": 1} if observed else {"response": None, "duration_seconds": None}
    return make_event(event_id=event_id, timestamp=at(minute), **response, **kw)


def test_pending_then_observed_for_the_same_attempt_is_allowed() -> None:
    pending = attempt_record("p1", 0, observed=False)
    done = attempt_record("d1", 1, observed=True)
    assert pending.idempotency_key == done.idempotency_key
    validate_event_chronology([pending, done])
    assert set(group_by_history([pending, done])) == {key("s1", "main")}


def test_observed_then_pending_for_the_same_attempt_is_rejected() -> None:
    done = attempt_record("d1", 0, observed=True)
    pending = attempt_record("p1", 1, observed=False)
    with pytest.raises(DuplicateEventError, match="idempotency"):
        validate_event_chronology([done, pending])


def test_two_observed_records_for_the_same_attempt_are_rejected() -> None:
    with pytest.raises(DuplicateEventError, match="idempotency"):
        validate_event_chronology(
            [attempt_record("a", 0, observed=True), attempt_record("b", 1, observed=True)]
        )


def test_two_pending_records_for_the_same_attempt_are_rejected() -> None:
    with pytest.raises(DuplicateEventError, match="idempotency"):
        validate_event_chronology(
            [attempt_record("a", 0, observed=False), attempt_record("b", 1, observed=False)]
        )


def test_a_third_record_for_a_completed_attempt_is_rejected() -> None:
    with pytest.raises(DuplicateEventError, match="idempotency"):
        validate_event_chronology(
            [
                attempt_record("p", 0, observed=False),
                attempt_record("d", 1, observed=True),
                attempt_record("d2", 2, observed=True),
            ]
        )


def test_completion_cannot_change_the_attributed_subject() -> None:
    pending = attempt_record("p1", 0, observed=False)
    changed = attempt_record("d1", 1, observed=True, target_content="B")
    with pytest.raises(DuplicateEventError, match="attributed subject"):
        validate_event_chronology([pending, changed])


def test_pending_and_completed_records_still_need_distinct_event_ids() -> None:
    with pytest.raises(DuplicateEventError, match="event_id"):
        validate_event_chronology(
            [attempt_record("same", 0, observed=False), attempt_record("same", 1, observed=True)]
        )


def test_observed_only_view_of_a_pending_pair_is_valid() -> None:
    pair = [attempt_record("p1", 0, observed=False), attempt_record("d1", 1, observed=True)]
    observed = [e for e in pair if e.is_observed]
    validate_event_chronology(observed, require_observed=True)
    with pytest.raises(IncompleteEventError):
        validate_event_chronology(pair, require_observed=True)


def test_same_exercise_in_another_lesson_or_branch_is_not_a_duplicate() -> None:
    validate_event_chronology(
        [
            make_event(event_id="a", timestamp=at(0), lesson_id="l1"),
            make_event(event_id="b", timestamp=at(1), lesson_id="l2"),
        ]
    )


def test_offline_records_without_lesson_rely_on_event_id() -> None:
    validate_event_chronology(
        [make_offline_event(event_id="o1"), make_offline_event(event_id="o2", timestamp=at(1))]
    )
    with pytest.raises(DuplicateEventError):
        validate_event_chronology(
            [make_offline_event(event_id="o1"), make_offline_event(event_id="o1")]
        )


def test_mixed_students_rejected() -> None:
    with pytest.raises(MixedHistoryError):
        validate_event_chronology([ev("a", 0), ev("b", 1, student_id="s2")])


def test_mixed_branches_rejected() -> None:
    with pytest.raises(MixedHistoryError):
        validate_event_chronology([ev("a", 0), ev("b", 1, branch_id="fork-1")])


def test_require_observed_rejects_pre_response_events() -> None:
    pending = ev("a", 0, response=None, duration_seconds=None)
    validate_event_chronology([pending])
    with pytest.raises(IncompleteEventError):
        validate_event_chronology([pending], require_observed=True)


def test_errors_share_a_base_class() -> None:
    for exc in (ChronologyError, DuplicateEventError, MixedHistoryError, IncompleteEventError):
        assert issubclass(exc, HistoryIntegrityError)


# --- isolation ---------------------------------------------------------------


def interleaved() -> list[StudentEvent]:
    """Two students x two branches, interleaved in time, same ids reused on purpose."""
    out: list[StudentEvent] = []
    minute = 0
    for student in ("s1", "s2"):
        for branch in ("main", "fork-1"):
            for i in range(2):
                out.append(
                    make_event(
                        student_id=student,
                        branch_id=branch,
                        event_id=f"e{i}",
                        lesson_id=f"l{i}",
                        exercise_id=f"x{i}",
                        timestamp=at(minute),
                    )
                )
                minute += 1
    # Interleave: take round-robin across the four histories.
    return sorted(out, key=lambda e: (e.event_id, e.student_id, e.branch_id))


def test_group_by_history_separates_students_and_branches() -> None:
    events = interleaved()
    groups = group_by_history(events)
    assert set(groups) == {("s1", "main"), ("s1", "fork-1"), ("s2", "main"), ("s2", "fork-1")}
    for key, group in groups.items():
        assert len(group) == 2
        assert all(e.history_key == key for e in group)
    assert sum(len(g) for g in groups.values()) == len(events)


def test_same_event_ids_in_different_histories_do_not_collide() -> None:
    groups = group_by_history(interleaved())  # every history reuses e0/e1
    assert {e.event_id for e in groups[key("s1", "main")]} == {"e0", "e1"}
    assert {e.event_id for e in groups[key("s2", "fork-1")]} == {"e0", "e1"}


def test_group_by_history_validates_each_group() -> None:
    bad = [ev("a", 5), ev("b", 1), ev("c", 0, student_id="s2")]
    with pytest.raises(ChronologyError):
        group_by_history(bad)


def test_group_by_history_preserves_group_order_and_is_pure() -> None:
    events = [ev("a", 0), ev("x", 0, student_id="s2"), ev("b", 1)]
    snapshot = list(events)
    groups = group_by_history(events)
    assert [e.event_id for e in groups[key("s1", "main")]] == ["a", "b"]
    assert events == snapshot
    assert group_by_history([]) == {}
