"""Exceptions raised by the history-integrity functions."""


class HistoryIntegrityError(ValueError):
    """Base class: a collection of events or a snapshot violates a history rule."""


class ChronologyError(HistoryIntegrityError):
    """Events are not in canonical chronological order."""


class MixedHistoryError(HistoryIntegrityError):
    """A stream mixes events of more than one (student_id, branch_id) history."""


class DuplicateEventError(HistoryIntegrityError):
    """Two events share an event_id or an idempotency key."""


class IncompleteEventError(HistoryIntegrityError):
    """A pre-response event appears where only observed events are allowed."""


class FutureInformationError(HistoryIntegrityError):
    """A snapshot's input history contains information it could not have had."""
