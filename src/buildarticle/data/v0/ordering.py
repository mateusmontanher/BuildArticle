"""Decision D2: audit of the provider session exercise index, used ONLY to order green windows.

The native attempt id is ``<session (8 chars)><exercise index (2 digits)>``. Within one provider
session the index numbers the exercises in presentation order. Before that index may order two
outcomes that share an exact ``days`` value, every session is audited against the source
chronology that IS observable:

* the session belongs to exactly one student;
* every attempt of the session has a temporal position;
* indices are unique inside the session;
* along increasing index, ``days`` never decreases (the index never contradicts the clock);
* along increasing index, the provider file order (G1 ``original_event_order``) strictly
  increases (the index never contradicts the source serialization of the provider).

A session failing any check is UNTRUSTED: its attempts stay unordered inside a batch (the
conservative rule applies to them).

Finding (revision v1): ``days`` is constant inside every provider session (57,870/57,870), so the
clock check is non-informative; the substantive evidence is the provider definition of the id
(sharedtask.duolingo.com/2018: "the next 2 digits denote the index of this exercise within the
session") and the 100 % agreement of the index with the provider file serialization.

Feature reconstruction never uses this order (C1-E): it is consumed only by the evaluation outcome
index for H > 1.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from collections.abc import Mapping
from dataclasses import dataclass

from buildarticle.data.v0.observations import LedgerEvent


@dataclass(frozen=True, slots=True)
class SessionVerdict:
    student_id: str
    session_id: str
    trusted: bool
    reason: str
    n_events: int
    n_tied_pairs: int
    """Consecutive (by index) attempt pairs sharing an exact ``days`` (where the index matters)."""
    n_clock_ordered_pairs: int
    """Consecutive pairs whose ``days`` strictly increase (verifiable against the index)."""


@dataclass(frozen=True, slots=True)
class SessionAudit:
    verdicts: dict[str, SessionVerdict]
    counts: dict[str, int]

    def chain(self, event: LedgerEvent) -> tuple[str, int]:
        """(chain, position) of an attempt; ('', 0) when its session order is not verified."""
        verdict = self.verdicts.get(event.session_id)
        if verdict is None or not verdict.trusted:
            return "", 0
        return "s:" + event.session_id, event.exercise_index


def audit_sessions(ledger: Mapping[str, LedgerEvent]) -> SessionAudit:
    sessions: dict[str, list[LedgerEvent]] = defaultdict(list)
    for event in ledger.values():
        sessions[event.session_id].append(event)
    verdicts: dict[str, SessionVerdict] = {}
    counts: Counter[str] = Counter()
    for sid, events in sorted(sessions.items()):
        events.sort(key=lambda e: (e.exercise_index, e.event_id))
        students = {e.student_id for e in events}
        indices = [e.exercise_index for e in events]
        tied = ordered = 0
        reason = "VERIFIED"
        if len(students) != 1:
            reason = "SESSION_SHARED_BY_STUDENTS"
        elif any(e.clock is None for e in events):
            reason = "UNPLACED_ATTEMPT"
        elif len(set(indices)) != len(indices):
            reason = "DUPLICATE_INDEX"
        else:
            for a, b in zip(events, events[1:], strict=False):
                assert a.clock is not None and b.clock is not None
                if b.clock < a.clock:
                    reason = "INDEX_CONTRADICTS_DAYS"
                    break
                if b.source_order <= a.source_order:
                    reason = "INDEX_CONTRADICTS_PROVIDER_ORDER"
                    break
                tied += b.clock == a.clock
                ordered += b.clock > a.clock
        trusted = reason == "VERIFIED"
        verdicts[sid] = SessionVerdict(
            min(students), sid, trusted, reason, len(events), tied, ordered
        )
        counts["sessions"] += 1
        counts[f"sessions:{reason}"] += 1
        counts["events_in_trusted_sessions"] += len(events) if trusted else 0
        counts["consecutive_pairs_tied"] += tied
        counts["consecutive_pairs_clock_ordered"] += ordered
        counts["sessions_with_index_gaps"] += trusted and indices[-1] - indices[0] + 1 != len(
            indices
        )
    return SessionAudit(verdicts, dict(sorted(counts.items())))
