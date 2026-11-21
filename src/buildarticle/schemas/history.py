"""Pure validation of event sequences. This is not an event store: nothing is persisted.

Canonical order of one history (spec sections 11.2 and 14.4, ADR-0011)::

    (timestamp, sequence_index, session_index, exercise_id, event_id)

with a missing ``sequence_index`` or ``session_index`` sorting before any present one.
``sequence_index`` is the position in the source order (it breaks ties in ``timestamp`` by
SOURCE ORDER, not by random ids); ``event_id`` makes the order total, so equal timestamps never
leave the order ambiguous. ``sequence_index`` is unique inside one history when present.
"""

from collections.abc import Iterable, Sequence
from datetime import datetime

from buildarticle.schemas.errors import (
    ChronologyError,
    DuplicateEventError,
    IncompleteEventError,
    MixedHistoryError,
)
from buildarticle.schemas.event import HistoryKey, StudentEvent

SortKey = tuple[datetime, int, int, str, str]


def event_sort_key(event: StudentEvent) -> SortKey:
    """Total order used for chronology checks; see the module docstring."""
    return (
        event.timestamp,
        event.sequence_index if event.sequence_index is not None else -1,
        event.session_index if event.session_index is not None else 0,
        event.exercise_id,
        event.event_id,
    )


def sort_events(events: Iterable[StudentEvent]) -> tuple[StudentEvent, ...]:
    """Return the events in canonical order (does not validate anything else)."""
    return tuple(sorted(events, key=event_sort_key))


def validate_event_chronology(
    events: Sequence[StudentEvent], *, require_observed: bool = False
) -> None:
    """Check that ``events`` form one valid history stream, in canonical order.

    Raises, all subclasses of ``HistoryIntegrityError``:

    * ``MixedHistoryError``: events of more than one (student_id, branch_id);
    * ``DuplicateEventError``: a repeated ``event_id``, a repeated ``sequence_index`` (when
      present: it is the unique source-order position), or a repeated idempotency key.
      The only allowed repeat is one pending (pre-response) record followed by one
      observed record for the same attempt (completion is a new append-only record)
      with the same attributed subject; observed+any, pending+pending and
      observed+pending are rejected. The key is only checked when ``lesson_id`` is
      set: offline records may have no lesson and rely on ``event_id``;
    * ``ChronologyError``: the sequence is not non-decreasing in the canonical key;
    * ``IncompleteEventError``: ``require_observed`` is set and an event has no response.

    An empty sequence is valid.
    """
    if not events:
        return
    stream = events[0].history_key
    event_ids: set[str] = set()
    sequence_indexes: set[int] = set()
    first_seen: dict[tuple[str, str, str], StudentEvent] = {}
    completed: set[tuple[str, str, str]] = set()
    previous: StudentEvent | None = None
    for event in events:
        if event.history_key != stream:
            raise MixedHistoryError(
                f"stream mixes histories {stream} and {event.history_key}; "
                "use group_by_history to split them"
            )
        if require_observed and not event.is_observed:
            raise IncompleteEventError(f"event {event.event_id!r} has no response yet")
        if event.event_id in event_ids:
            raise DuplicateEventError(f"duplicate event_id {event.event_id!r}")
        event_ids.add(event.event_id)
        if event.sequence_index is not None:
            if event.sequence_index in sequence_indexes:
                raise DuplicateEventError(f"duplicate sequence_index {event.sequence_index}")
            sequence_indexes.add(event.sequence_index)
        if event.lesson_id is not None:
            key = (event.branch_id, event.lesson_id, event.exercise_id)
            earlier = first_seen.get(key)
            if earlier is None:
                first_seen[key] = event
            elif earlier.is_observed or not event.is_observed or key in completed:
                # Only "one pending, then one observed" may share a key.
                raise DuplicateEventError(f"duplicate idempotency key {key}")
            elif earlier.attributed_subject != event.attributed_subject:
                raise DuplicateEventError(f"completion changes the attributed subject of {key}")
            else:
                completed.add(key)
        if previous is not None and event_sort_key(event) < event_sort_key(previous):
            raise ChronologyError(
                f"event {event.event_id!r} precedes {previous.event_id!r} in canonical order "
                "(timestamp, sequence_index, session_index, exercise_id, event_id)"
            )
        previous = event


def group_by_history(
    events: Iterable[StudentEvent], *, require_observed: bool = False
) -> dict[HistoryKey, tuple[StudentEvent, ...]]:
    """Split interleaved events into one validated stream per (student_id, branch_id).

    Relative input order is preserved inside each group and each group is checked
    with ``validate_event_chronology``; events never cross groups, so two students
    (or two branches of one student) cannot contaminate each other.
    """
    groups: dict[HistoryKey, list[StudentEvent]] = {}
    for event in events:
        groups.setdefault(event.history_key, []).append(event)
    result = {key: tuple(group) for key, group in groups.items()}
    for group in result.values():
        validate_event_chronology(group, require_observed=require_observed)
    return result
