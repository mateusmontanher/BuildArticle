"""V0.2 + V0.3 for one student: immutable input snapshots and the future outcome index.

Both products come from ONE replay of the student's confirmed P30 exposures through the frozen
C2 engine (:func:`buildarticle.data.c2.engine.replay_student`, ``emit_all=True``):

* input snapshot  - the frozen pre-batch state of every placed P30 exposure (the blue window),
                    projected to the four C1 features with the frozen PROJECT_TRAIN parameters;
* evaluation side - the anchor's own primary outcome (H = 1) and references to the admissible
                    outcomes of the same student x subject in causally LATER batches (the green
                    window), with horizon status for H = 1..10.

Horizon rule ``ANCHOR_INCLUSIVE_SUBSEQUENT_BATCHES_V1`` (PROPOSED, pending researcher approval):
position 1 is the anchor outcome; other same-subject outcomes of the anchor's exact-time batch
are recorded as ``ANCHOR_BATCH_TIE`` and are not treated as subsequent; each later batch with
``k`` outcomes occupies ``k`` unordered positions. A horizon whose boundary cuts a batch with
several outcomes is ``ORDER_AMBIGUOUS``; fewer admissible outcomes give ``INCOMPLETE_HORIZON``;
a pending attribution before the boundary gives ``ATTRIBUTION_PENDING``. Stable ids never create
precedence. Members carry batch and position ranges, so a different approved rule can be applied
later without replaying features.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from decimal import Decimal
from typing import Any

from buildarticle.data.c2.contract import DurationStatus, VStatus
from buildarticle.data.c2.engine import Exposure, Snapshot, replay_student
from buildarticle.data.v0 import contract as v0
from buildarticle.data.v0.contract import HorizonStatus, MemberRole, TargetStatus

HISTORY_COMPLETE = "COMPLETE"
HISTORY_PROVISIONAL = "PROVISIONAL_PENDING_ATTRIBUTION"


@dataclass(frozen=True, slots=True)
class ExposureInput:
    """One confirmed P30 observation of one validation attempt (observation-store view)."""

    event_id: str
    subject_id: str
    clock: Decimal | None
    duration: float | None
    duration_status: DurationStatus
    y: int | None
    pending: bool


@dataclass(frozen=True, slots=True)
class AnchorRef:
    key: int
    batch: int
    status: TargetStatus
    chain: str = ""
    """Verified ordered chain inside the batch (provider session); '' = unordered."""
    pos: int = 0
    """Position inside ``chain`` (provider exercise index); ignored when ``chain`` is ''."""


@dataclass(frozen=True, slots=True)
class StudentProducts:
    snapshots: list[Snapshot]
    """Canonical order: subject, causal batch, event (all placed P30 exposures)."""
    history_pending: list[int]
    """Pending-attribution P30 exposures in the strictly earlier batches of the same subject."""
    unplaced: int


def replay(exposures: Sequence[ExposureInput], ranks: Mapping[Decimal, int]) -> StudentProducts:
    engine_input = [
        Exposure(
            e.event_id,
            e.subject_id,
            e.clock,
            e.duration,
            e.duration_status is DurationStatus.IMPUTED_NEGATIVE,
            e.y,
        )
        for e in exposures
    ]
    result = replay_student(engine_input, ranks, emit_all=True)
    snaps = sorted(result.snapshots, key=lambda s: (s.subject_id, s.batch_index, s.event_id))
    pending_batches: dict[str, list[int]] = defaultdict(list)
    for e in exposures:
        if e.pending and e.clock is not None:
            pending_batches[e.subject_id].append(ranks[e.clock])
    history = [
        sum(1 for b in pending_batches.get(s.subject_id, ()) if b < s.batch_index) for s in snaps
    ]
    return StudentProducts(snaps, history, len(result.unplaced))


def input_values(
    s: Snapshot, prior: float, m: float, h: float, v_fill: float, t_fill: float
) -> tuple[dict[str, Any], tuple[float, float, float, float, int, int]]:
    """Factual feature values and the numeric projection (C1 order) of one snapshot."""
    f = s.features(prior=prior, m=m, h=h)
    factual = {
        "alpha": f.alpha,
        "alpha_status": f.alpha_status.value,
        "e_star": f.e_star,
        "e_status": f.e_status.value,
        "v_raw": f.v,
        "v_availability_reason": f.v_status.value,
        "v_corrected": f.v_corrected,
        "t_raw": f.t,
        "t_availability_reason": f.t_status.value,
    }
    v_missing = f.v is None
    t_missing = f.t is None
    numeric = (
        f.alpha,
        f.e_star,
        v_fill if f.v is None else f.v,
        t_fill if f.t is None else f.t,
        int(v_missing),
        int(t_missing),
    )
    if v_missing != (f.v_status is VStatus.UNAVAILABLE_NO_TRANSITION):
        raise ValueError("V availability inconsistent with its status")
    return factual, numeric


@dataclass(frozen=True, slots=True)
class Member:
    member_key: int
    role: MemberRole
    batch_index: int
    batch_rank: int | None
    pos_lo: int | None
    pos_hi: int | None


@dataclass(frozen=True, slots=True)
class Window:
    statuses: tuple[HorizonStatus, ...]
    """Status for H = 1..10 (index H - 1)."""
    members: tuple[Member, ...]
    n_anchor_batch_ties: int
    n_anchor_batch_pending: int
    n_subsequent_outcomes: int
    n_subsequent_batches: int
    n_subsequent_pending: int


def _chain(ref: AnchorRef) -> str:
    """Ordered chain of a reference inside its exact-time batch ('' = unordered singleton)."""
    return ref.chain or f"#{ref.key}"


def build_window(anchor: AnchorRef, subject_refs: Sequence[AnchorRef]) -> Window:
    """Green window of one anchor from the same student x subject references.

    ``subject_refs`` are every placed P30 exposure of the pair (any target status). Only
    ``ELIGIBLE`` references are outcomes; ``ATTRIBUTION_PENDING`` ones may become outcomes.

    Ordering is a partial order: batches (exact ``days``) are totally ordered; inside a batch,
    references sharing a non-empty ``chain`` are ordered by ``pos`` (verified provider session
    and exercise index, rule ``SESSION_INDEX_PARTIAL_ORDER_V1``); anything else is unordered.
    With every ``chain`` empty this is exactly the conservative rule
    ``ANCHOR_INCLUSIVE_SUBSEQUENT_BATCHES_V1``. Anchor-batch references without established
    precedence relative to the anchor are recorded but never treated as subsequent.
    """
    same_batch = [r for r in subject_refs if r.batch == anchor.batch and r.key != anchor.key]
    own = _chain(anchor)
    successors = sorted(
        (
            r
            for r in same_batch
            if _chain(r) == own
            and r.pos > anchor.pos
            and r.status is not TargetStatus.NO_PRIMARY_OUTCOME
        ),
        key=lambda r: (r.pos, r.key),
    )
    predecessors = [
        r
        for r in same_batch
        if _chain(r) == own and r.pos < anchor.pos and r.status is TargetStatus.ELIGIBLE
    ]
    ties = [r for r in same_batch if _chain(r) != own and r.status is TargetStatus.ELIGIBLE]
    tie_pending = sum(
        1 for r in same_batch if _chain(r) != own and r.status is TargetStatus.ATTRIBUTION_PENDING
    )
    later: dict[int, list[AnchorRef]] = defaultdict(list)
    for r in subject_refs:
        if r.batch > anchor.batch and r.status is not TargetStatus.NO_PRIMARY_OUTCOME:
            later[r.batch].append(r)
    steps: list[tuple[int, list[AnchorRef]]] = [(anchor.batch, [r]) for r in successors]
    for batch in sorted(later):
        refs = sorted(later[batch], key=lambda r: (r.pos, r.key))
        if len({_chain(r) for r in refs}) == 1:
            steps.extend((batch, [r]) for r in refs)  # one verified chain: totally ordered
        else:
            steps.append((batch, refs))  # unordered block
    pool = [r for _, refs in steps for r in refs]
    total_known = sum(1 for r in pool if r.status is TargetStatus.ELIGIBLE)
    total_pending = len(pool) - total_known
    n_batches = len(
        {b for b, refs in steps if any(r.status is TargetStatus.ELIGIBLE for r in refs)}
    )
    if anchor.status is not TargetStatus.ELIGIBLE:
        status = (
            HorizonStatus.ATTRIBUTION_PENDING
            if anchor.status is TargetStatus.ATTRIBUTION_PENDING
            else HorizonStatus.NOT_ELIGIBLE_ANCHOR
        )
        return Window(
            (status,) * v0.MAX_HORIZON, (), len(ties), tie_pending, total_known, n_batches,
            total_pending,
        )  # fmt: skip
    members: list[Member] = [Member(anchor.key, MemberRole.ANCHOR, anchor.batch, None, 1, 1)]
    members += [
        Member(r.key, MemberRole.ANCHOR_BATCH_PREDECESSOR, r.batch, None, None, None)
        for r in sorted(predecessors, key=lambda r: r.key)
    ]
    members += [
        Member(r.key, MemberRole.ANCHOR_BATCH_TIE, r.batch, None, None, None)
        for r in sorted(ties, key=lambda r: r.key)
    ]
    statuses: dict[int, HorizonStatus] = {1: HorizonStatus.COMPLETE}
    known = 0
    blocked = False
    rank = 0
    last_batch: int | None = None
    for batch, refs in steps:
        if known >= v0.MAX_HORIZON - 1:
            break
        k = sum(1 for r in refs if r.status is TargetStatus.ELIGIBLE)
        p = len(refs) - k
        if k and batch != last_batch:
            rank += 1
            last_batch = batch
        lo, hi = known + 2, known + 1 + k
        role = MemberRole.ANCHOR_BATCH_SUCCESSOR if batch == anchor.batch else MemberRole.SUBSEQUENT
        for r in refs:
            if r.status is TargetStatus.ELIGIBLE:
                members.append(Member(r.key, role, batch, rank, lo, hi))
            else:
                members.append(
                    Member(r.key, MemberRole.SUBSEQUENT_PENDING, batch, None, None, None)
                )
        for horizon in range(2, v0.MAX_HORIZON + 1):
            if horizon in statuses:
                continue
            need = horizon - 1
            if blocked or p:
                statuses[horizon] = HorizonStatus.ATTRIBUTION_PENDING
            elif need == known + k:
                statuses[horizon] = HorizonStatus.COMPLETE
            elif known < need < known + k:
                statuses[horizon] = HorizonStatus.ORDER_AMBIGUOUS
        blocked = blocked or p > 0
        known += k
    for horizon in range(2, v0.MAX_HORIZON + 1):
        statuses.setdefault(horizon, HorizonStatus.INCOMPLETE_HORIZON)
    return Window(
        tuple(statuses[h] for h in range(1, v0.MAX_HORIZON + 1)),
        tuple(members),
        len(ties),
        tie_pending,
        total_known,
        n_batches,
        total_pending,
    )
