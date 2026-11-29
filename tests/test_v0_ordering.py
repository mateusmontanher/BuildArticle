"""Decision D2 (synthetic): session exercise-index partial order for H > 1 windows only."""

from __future__ import annotations

from decimal import Decimal

from buildarticle.data.c2.contract import DurationStatus
from buildarticle.data.v0.contract import HorizonStatus, MemberRole, TargetStatus
from buildarticle.data.v0.observations import LedgerEvent
from buildarticle.data.v0.ordering import audit_sessions
from buildarticle.data.v0.snapshots import AnchorRef, build_window

C = HorizonStatus.COMPLETE
A = HorizonStatus.ORDER_AMBIGUOUS
I = HorizonStatus.INCOMPLETE_HORIZON  # noqa: E741
P = HorizonStatus.ATTRIBUTION_PENDING
E = TargetStatus.ELIGIBLE
PD = TargetStatus.ATTRIBUTION_PENDING


def ref(key: int, batch: int, chain: str = "", pos: int = 0, status: TargetStatus = E) -> AnchorRef:
    return AnchorRef(key, batch, status, chain, pos)


def test_single_session_chain_resolves_a_tied_batch() -> None:
    # batch 2 holds three outcomes of one verified session: indices order them.
    refs = [ref(1, 1, "s:a", 1), ref(2, 2, "s:b", 3), ref(3, 2, "s:b", 1), ref(4, 2, "s:b", 2)]
    ordered = build_window(refs[0], refs)
    plain = build_window(AnchorRef(1, 1, E), [AnchorRef(r.key, r.batch, E) for r in refs])
    assert ordered.statuses[:4] == (C, C, C, C)
    assert plain.statuses[:4] == (C, A, A, C)  # conservative control
    positions = {m.member_key: (m.pos_lo, m.pos_hi) for m in ordered.members}
    assert positions == {1: (1, 1), 3: (2, 2), 4: (3, 3), 2: (4, 4)}


def test_anchor_batch_successors_predecessors_and_other_sessions() -> None:
    refs = [
        ref(1, 1, "s:a", 1),
        ref(2, 1, "s:a", 2),  # anchor
        ref(3, 1, "s:a", 3),  # verified successor
        ref(4, 1, "s:z", 1),  # other session: no established precedence
        ref(5, 2, "s:a", 4),
    ]
    window = build_window(refs[1], refs)
    roles = {m.member_key: m.role for m in window.members}
    assert roles == {
        2: MemberRole.ANCHOR,
        1: MemberRole.ANCHOR_BATCH_PREDECESSOR,
        3: MemberRole.ANCHOR_BATCH_SUCCESSOR,
        4: MemberRole.ANCHOR_BATCH_TIE,
        5: MemberRole.SUBSEQUENT,
    }
    assert window.statuses[:4] == (C, C, C, I)
    assert window.n_anchor_batch_ties == 1


def test_multi_session_batch_stays_ambiguous_inside() -> None:
    refs = [ref(1, 1, "s:a", 1), ref(2, 2, "s:b", 1), ref(3, 2, "s:b", 2), ref(4, 2, "s:c", 1)]
    window = build_window(refs[0], refs)
    assert window.statuses[:5] == (C, A, A, C, I)


def test_untrusted_events_are_unordered() -> None:
    refs = [ref(1, 1), ref(2, 2), ref(3, 2), ref(4, 3)]
    assert build_window(refs[0], refs).statuses[:5] == (C, A, C, C, I)


def test_pending_inside_a_chain_blocks_only_later_horizons() -> None:
    refs = [ref(1, 1, "s:a", 1), ref(2, 2, "s:b", 1), ref(3, 2, "s:b", 2, PD), ref(4, 3, "s:b", 3)]
    window = build_window(refs[0], refs)
    assert window.statuses[:2] == (C, C) and window.statuses[2:] == (P,) * 8


def test_order_never_changes_the_anchor_or_h1() -> None:
    refs = [ref(1, 1, "s:a", 2), ref(2, 1, "s:a", 1)]
    for anchor in refs:
        assert build_window(anchor, refs).statuses[0] is C


# --------------------------------------------------------------------------- session audit


def ledger_event(
    event: str, student: str, session: str, index: int, day: str, order: int
) -> LedgerEvent:  # noqa: E501
    return LedgerEvent(
        event, student, "item", "prompt", session, index, "train", order, order, float(day),
        day, Decimal(day), 0, "lesson", "reverse_tap", 3, "FULLY_CORRECT_DETERMINISTIC", "fp",
        None, 5.0, "5.0", 5.0, DurationStatus.VALID,
    )  # fmt: skip


def test_session_audit_verifies_index_against_clock_and_provider_order() -> None:
    ledger = {
        e.event_id: e
        for e in (
            ledger_event("a1", "u", "S1", 1, "1.0", 1),
            ledger_event("a2", "u", "S1", 2, "1.0", 2),
            ledger_event("a3", "u", "S1", 4, "1.5", 3),  # gap allowed
            ledger_event("b1", "u", "S2", 1, "2.0", 4),
            ledger_event("b2", "u", "S2", 2, "1.9", 5),  # index contradicts the clock
            ledger_event("c1", "u", "S3", 1, "3.0", 7),
            ledger_event("c2", "u", "S3", 2, "3.0", 6),  # index contradicts provider order
            ledger_event("d1", "u", "S4", 1, "4.0", 8),
            ledger_event("d2", "v", "S4", 2, "4.0", 1),  # session shared by two students
        )
    }
    audit = audit_sessions(ledger)
    verdict = {s: (v.trusted, v.reason) for s, v in audit.verdicts.items()}
    assert verdict == {
        "S1": (True, "VERIFIED"),
        "S2": (False, "INDEX_CONTRADICTS_DAYS"),
        "S3": (False, "INDEX_CONTRADICTS_PROVIDER_ORDER"),
        "S4": (False, "SESSION_SHARED_BY_STUDENTS"),
    }
    assert audit.chain(ledger["a2"]) == ("s:S1", 2)
    assert audit.chain(ledger["b1"]) == ("", 0)
    assert (
        audit.verdicts["S1"].n_tied_pairs == 1 and audit.verdicts["S1"].n_clock_ordered_pairs == 1
    )
