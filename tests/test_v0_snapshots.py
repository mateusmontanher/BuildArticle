"""V0 synthetic tests: causal reconstruction, horizons, censoring, ambiguity and leakage."""

from __future__ import annotations

import random
from decimal import Decimal
from typing import NamedTuple

import pytest

from buildarticle.data.c2.contract import DurationStatus, TStatus, VStatus
from buildarticle.data.v0 import contract as v0
from buildarticle.data.v0.contract import HorizonStatus, MemberRole, TargetStatus
from buildarticle.data.v0.observations import clock_of, effective_duration
from buildarticle.data.v0.snapshots import (
    AnchorRef,
    ExposureInput,
    build_window,
    input_values,
    replay,
)

PRIOR = v0.PI_TRAIN
FILL = v0.NEGATIVE_DURATION_FILL
C = HorizonStatus.COMPLETE
A = HorizonStatus.ORDER_AMBIGUOUS
I = HorizonStatus.INCOMPLETE_HORIZON  # noqa: E741
P = HorizonStatus.ATTRIBUTION_PENDING


def ex(
    event: str,
    day: str,
    y: int | None,
    subject: str = "s",
    duration: float | None = 10.0,
    pending: bool = False,
    imputed: bool = False,
) -> ExposureInput:
    status = DurationStatus.IMPUTED_NEGATIVE if imputed else DurationStatus.VALID
    if duration is None:
        status = DurationStatus.MISSING_ORIGINAL
    return ExposureInput(event, subject, Decimal(day), duration, status, y, pending)


def ranks_of(items: list[ExposureInput]) -> dict[Decimal, int]:
    days = sorted({i.clock for i in items if i.clock is not None})
    return {d: n for n, d in enumerate(days, start=1)}


class Row(NamedTuple):
    x: tuple[float, float, float, float]
    v_status: str
    t_status: str
    n: int
    n_exp: int


def run(items: list[ExposureInput]) -> dict[tuple[str, str], Row]:
    products = replay(items, ranks_of(items))
    out = {}
    for s in products.snapshots:
        factual, numeric = input_values(s, PRIOR, 5.0, 7.0, v0.V_FILL, v0.T_FILL)
        out[(s.event_id, s.subject_id)] = Row(
            (numeric[0], numeric[1], numeric[2], numeric[3]),
            factual["v_availability_reason"],
            factual["t_availability_reason"],
            s.n_outcomes,
            s.n_exposures,
        )
    return out


# --------------------------------------------------------------------------- features


def test_empty_history_and_first_supervised_observation() -> None:
    got = run([ex("e1", "0.5", 1)])
    (alpha, e_star, v, t), v_status, t_status, n, n_exp = got[("e1", "s")]
    assert alpha == PRIOR and e_star == 0.0 and v == 0.0 and t == v0.T_FILL
    assert (
        v_status == VStatus.COLD_START_N_LT_2 and t_status == TStatus.UNAVAILABLE_NO_PRIOR_DURATION
    )
    assert (n, n_exp) == (0, 0)


def test_exposure_only_history_updates_recency_and_duration_only() -> None:
    got = run([ex("e1", "1", None, duration=20.0), ex("e2", "8", 0)])
    (alpha, e_star, v, t), _, t_status, n, n_exp = got[("e2", "s")]
    assert alpha == PRIOR and n == 0 and n_exp == 1
    assert e_star == pytest.approx(0.5) and t == 20.0 and t_status == TStatus.AVAILABLE
    assert v == 0.0


def test_global_prior_alpha_with_history() -> None:
    got = run([ex("e1", "1", 1), ex("e2", "2", 0), ex("e3", "3", 0)])
    alpha = got[("e3", "s")][0][0]
    assert alpha == (1 + 5 * PRIOR) / (2 + 5)


def test_multilabel_event_shares_duration_and_keeps_subjects_isolated() -> None:
    items = [
        ex("e1", "1", 1, "a", duration=12.0),
        ex("e1", "1", 0, "b", duration=12.0),
        ex("e2", "2", 0, "a"),
        ex("e2", "2", 0, "b"),
    ]
    got = run(items)
    assert got[("e2", "a")][0][0] == (1 + 5 * PRIOR) / 6
    assert got[("e2", "b")][0][0] == (0 + 5 * PRIOR) / 6
    assert got[("e2", "a")][0][3] == got[("e2", "b")][0][3] == 12.0


def test_negative_and_null_duration_policy() -> None:
    assert effective_duration("-3.0", FILL) == (-3.0, FILL, DurationStatus.IMPUTED_NEGATIVE)
    assert effective_duration(None, FILL) == (None, None, DurationStatus.MISSING_ORIGINAL)
    assert effective_duration("null", FILL)[2] is DurationStatus.MISSING_ORIGINAL
    assert effective_duration("7.5", FILL) == (7.5, 7.5, DurationStatus.VALID)
    assert FILL == 14_340_321 / 522_827
    got = run([ex("e1", "1", 0, duration=FILL, imputed=True), ex("e2", "2", 0)])
    assert got[("e2", "s")][0][3] == FILL
    replayed = replay([ex("e1", "1", 0, duration=FILL, imputed=True), ex("e2", "2", 0)],
                      {Decimal("1"): 1, Decimal("2"): 2})  # fmt: skip
    assert replayed.snapshots[1].n_imputed_response_times == 1


def test_t_unavailable_when_every_prior_duration_is_null() -> None:
    got = run([ex("e1", "1", 0, duration=None), ex("e2", "2", 0)])
    assert got[("e2", "s")][2] == TStatus.UNAVAILABLE_NO_PRIOR_DURATION
    assert got[("e2", "s")][0][3] == v0.T_FILL


def test_v_unavailable_when_only_tied_outcomes_exist() -> None:
    got = run([ex("e1", "1", 0), ex("e2", "1", 1), ex("e3", "2", 0)])
    (_, _, v, _), v_status, _, n, _ = got[("e3", "s")]
    assert n == 2 and v_status == VStatus.UNAVAILABLE_NO_TRANSITION and v == v0.V_FILL


def test_multiple_outcomes_in_first_batch_are_all_cold_start() -> None:
    got = run([ex("e1", "0.1", 1), ex("e2", "0.1", 0), ex("e3", "0.1", 1)])
    assert all(v[3] == 0 and v[0][0] == PRIOR for v in got.values())


def test_repeated_items_are_distinct_attempts() -> None:
    # Two attempts of the same exercise are separate events with their own outcomes.
    got = run([ex("e1", "1", 1), ex("e2", "2", 0), ex("e3", "3", 0)])
    assert got[("e2", "s")][0][0] != got[("e3", "s")][0][0]


def test_unplaced_exposures_never_get_a_snapshot() -> None:
    items = [ex("e1", "1", 0), ExposureInput("e2", "s", None, 5.0, DurationStatus.VALID, 1, False)]
    products = replay(items, {Decimal("1"): 1})
    assert [s.event_id for s in products.snapshots] == ["e1"] and products.unplaced == 1


def test_clock_parsing_is_exact_decimal() -> None:
    assert clock_of("0.019") == Decimal("0.019") and clock_of("nan") is None
    assert clock_of("-1") is None


def test_pending_attribution_marks_later_histories_provisional() -> None:
    items = [ex("e1", "1", None, pending=True), ex("e2", "2", 0), ex("e3", "2", None)]
    products = replay(items, ranks_of(items))
    pend = dict(
        zip([s.event_id for s in products.snapshots], products.history_pending, strict=True)
    )
    assert pend == {"e1": 0, "e2": 1, "e3": 1}


def test_every_placed_exposure_gets_exactly_one_snapshot() -> None:
    items = [ex("e1", "1", None), ex("e2", "1", 0, "b"), ex("e3", "2", 1)]
    products = replay(items, ranks_of(items))
    assert len(products.snapshots) == 3
    assert [(s.subject_id, s.batch_index) for s in products.snapshots] == sorted(
        (s.subject_id, s.batch_index) for s in products.snapshots
    )


# --------------------------------------------------------------------------- leakage


def _inputs(items: list[ExposureInput]) -> dict[tuple[str, str], Row]:
    return run(items)


def _sequence(rng: random.Random) -> list[ExposureInput]:
    items = []
    day = 0
    for i in range(40):
        if rng.random() < 0.6:
            day += 1
        y = rng.choice([0, 1, None])
        dur = rng.choice([None, 3.0, 9.5, 20.25])
        items.append(ex(f"e{i:02d}", str(day), y, rng.choice("ab"), duration=dur))
    return items


@pytest.mark.parametrize("seed", range(10))
def test_anchor_and_future_outcomes_never_change_earlier_inputs(seed: int) -> None:
    rng = random.Random(seed)
    items = _sequence(rng)
    base = _inputs(items)
    pivot = rng.randrange(len(items))
    cut = items[pivot].clock
    mutated = [
        ExposureInput(
            e.event_id, e.subject_id, e.clock, e.duration, e.duration_status,
            (None if e.y is None else 1 - e.y) if e.clock is not None and cut is not None
            and e.clock >= cut else e.y, e.pending,
        )
        for e in items
    ]  # fmt: skip
    changed = _inputs(mutated)
    for e in items:
        if cut is not None and e.clock is not None and e.clock <= cut:
            # inputs at or before the mutated batch only see strictly earlier batches
            assert changed[(e.event_id, e.subject_id)] == base[(e.event_id, e.subject_id)]


@pytest.mark.parametrize("seed", range(10))
def test_future_durations_and_exposures_never_change_earlier_t_and_e_star(seed: int) -> None:
    rng = random.Random(100 + seed)
    items = _sequence(rng)
    base = _inputs(items)
    last = max(e.clock for e in items if e.clock is not None)
    assert last is not None
    future = [
        ex("x1", str(last + 1), None, "a", duration=999.0),
        ex("x2", str(last + 1), 1, "b", duration=0.5),
    ]
    changed_dur = [
        ExposureInput(e.event_id, e.subject_id, e.clock, 77.0 if e.clock == last else e.duration,
                      DurationStatus.VALID, e.y, e.pending)
        for e in items
    ]  # fmt: skip
    for variant in (items + future, changed_dur):
        got = _inputs(variant)
        for key, value in base.items():
            assert got[key] == value


@pytest.mark.parametrize("seed", range(10))
def test_serialization_order_inside_batches_is_irrelevant(seed: int) -> None:
    rng = random.Random(200 + seed)
    items = _sequence(rng)
    shuffled = items[:]
    rng.shuffle(shuffled)
    assert _inputs(items) == _inputs(shuffled)


def test_sibling_observations_in_one_batch_do_not_contaminate() -> None:
    a = _inputs([ex("e1", "1", 1), ex("e2", "1", 1), ex("e3", "1", 1)])
    b = _inputs([ex("e1", "1", 0), ex("e2", "1", 0), ex("e3", "1", 0)])
    assert a == b


def test_student_isolation() -> None:
    one = _inputs([ex("e1", "1", 1), ex("e2", "2", 0)])
    again = _inputs([ex("e1", "1", 1), ex("e2", "2", 0)])
    assert one == again  # replay is a pure function of the student's own exposures


# --------------------------------------------------------------------------- windows


def refs(batches: list[list[TargetStatus]]) -> list[AnchorRef]:
    out = []
    key = 0
    for b, statuses in enumerate(batches, start=1):
        for status in statuses:
            key += 1
            out.append(AnchorRef(key, b, status))
    return out


E = TargetStatus.ELIGIBLE
N = TargetStatus.NO_PRIMARY_OUTCOME
PD = TargetStatus.ATTRIBUTION_PENDING


def test_fully_ordered_sequence_matches_the_specification_example() -> None:
    # outcomes 0,1,0,1,0,0,1: the snapshot before the third has H=5 window (0,1,0,0,1)
    y = [0, 1, 0, 1, 0, 0, 1]
    seq = refs([[E] for _ in y])
    window = build_window(seq[2], seq)
    assert window.statuses[0] is C and window.statuses[4] is C
    members = [m for m in window.members if m.pos_hi is not None and m.pos_hi <= 5]
    assert [y[m.member_key - 1] for m in members] == [0, 1, 0, 0, 1]
    assert [m.role for m in members][0] is MemberRole.ANCHOR
    assert window.statuses[5:] == (I,) * 5


def test_complete_windows_for_documented_horizons() -> None:
    seq = refs([[E] for _ in range(12)])
    window = build_window(seq[0], seq)
    for h in v0.FIXED_HORIZONS:
        assert window.statuses[h - 1] is C


def test_incomplete_horizon_is_not_shortened() -> None:
    seq = refs([[E], [E], [N], [E]])
    window = build_window(seq[0], seq)
    assert window.statuses[:3] == (C, C, C)
    assert window.statuses[3:] == (I,) * 7
    assert window.n_subsequent_outcomes == 2


def test_boundary_inside_unordered_batch_is_order_ambiguous() -> None:
    seq = refs([[E], [E, E, E], [E]])
    window = build_window(seq[0], seq)
    # positions: anchor 1, batch 2 occupies 2..4 unordered, batch 3 is 5
    assert window.statuses[:5] == (C, A, A, C, C)
    assert window.statuses[5] is I


def test_anchor_batch_ties_are_not_subsequent() -> None:
    seq = refs([[E, E], [E]])
    window = build_window(seq[0], seq)
    roles = {m.member_key: m.role for m in window.members}
    assert roles[2] is MemberRole.ANCHOR_BATCH_TIE and roles[3] is MemberRole.SUBSEQUENT
    assert window.statuses[:3] == (C, C, I)
    assert window.n_anchor_batch_ties == 1


def test_pending_attribution_blocks_later_horizons_only() -> None:
    seq = refs([[E], [E], [PD], [E]])
    window = build_window(seq[0], seq)
    assert window.statuses[:2] == (C, C)
    assert window.statuses[2:] == (P,) * 8


def test_non_eligible_and_pending_anchors() -> None:
    seq = refs([[N], [PD], [E]])
    assert build_window(seq[0], seq).statuses == (HorizonStatus.NOT_ELIGIBLE_ANCHOR,) * 10
    assert build_window(seq[1], seq).statuses == (P,) * 10


def test_same_snapshot_supports_every_horizon_without_mutation() -> None:
    seq = refs([[E] for _ in range(11)])
    first = build_window(seq[0], seq)
    again = build_window(seq[0], seq)
    assert first == again
    assert {m.pos_hi for m in first.members if m.pos_hi} == set(range(1, 11))


def test_windows_only_use_the_same_subject_references() -> None:
    # The caller passes only the pair's references; another subject cannot enter the window.
    seq = refs([[E], [E]])
    other = [AnchorRef(99, 2, E)]
    window = build_window(seq[0], seq)
    assert 99 not in {m.member_key for m in window.members}
    assert build_window(seq[0], seq + other).statuses[1] is A  # mixing would change it


def test_no_duplicate_members() -> None:
    rng = random.Random(5)
    batches = [[rng.choice([E, E, N, PD]) for _ in range(rng.randint(1, 3))] for _ in range(15)]
    seq = refs(batches)
    for anchor in seq:
        keys = [m.member_key for m in build_window(anchor, seq).members]
        assert len(keys) == len(set(keys))


def test_adaptive_horizon_documented_examples() -> None:
    assert [v0.adaptive_horizon(p) for p in (0.5, 0.25, 0.75, 0.1, 0.9, 0.0, 1.0)] == [
        5, 6, 6, 8, 8, 10, 10,
    ]  # fmt: skip
    with pytest.raises(ValueError):
        v0.adaptive_horizon(1.5)
