"""C2 causal state engine: synthetic mathematics, atomicity and leakage invariants.

The reference oracle here rescans the whole admissible prefix for every target and shares no
code with :mod:`buildarticle.data.c2.engine` (only the formulas' published definitions).
"""

from __future__ import annotations

import math
import random
from collections import defaultdict
from dataclasses import replace
from decimal import Decimal
from fractions import Fraction

import pytest

from buildarticle.data.c2.contract import AlphaStatus, EStatus, TStatus, VStatus
from buildarticle.data.c2.engine import Exposure, IntegrityError, Snapshot, replay_student
from buildarticle.data.c2.features import alpha, e_star, t_raw, v_raw

PRIOR = 0.1
M = 5.0
H = 7.0


def ex(
    event: str,
    subject: str,
    days: str | None,
    y: int | None = None,
    duration: float | None = 10.0,
    imputed: bool = False,
) -> Exposure:
    return Exposure(event, subject, None if days is None else Decimal(days), duration, imputed, y)


def by_key(snaps: list[Snapshot]) -> dict[tuple[str, str], Snapshot]:
    return {(s.event_id, s.subject_id): s for s in snaps}


def feats(s: Snapshot) -> tuple[object, ...]:
    f = s.features(prior=PRIOR, m=M, h=H)
    return (f.alpha, f.e_star, f.v, f.t, f.v_status, f.t_status, f.e_status, f.alpha_status)


# --------------------------------------------------------------------------- reference oracle


def reference(exposures: list[Exposure], event: str, subject: str) -> dict[str, object]:
    """Recompute one target from scratch by scanning the strictly earlier prefix."""
    target = next(e for e in exposures if e.event_id == event and e.subject_id == subject)
    assert target.days is not None
    prefix = [
        e
        for e in exposures
        if e.subject_id == subject and e.days is not None and e.days < target.days
    ]
    groups: dict[Decimal, list[int]] = defaultdict(list)
    for e in prefix:
        if e.y is not None:
            groups[e.days].append(e.y)  # type: ignore[index]
    seq = [groups[d] for d in sorted(groups)]
    trans = alts = 0
    for a, b in zip(seq, seq[1:], strict=False):
        if len(a) == 1 and len(b) == 1:
            trans += 1
            alts += a[0] != b[0]
    ys = [y for g in seq for y in g]
    n, err = len(ys), sum(ys)
    durations = [Fraction(e.duration) for e in prefix if e.duration is not None]
    last = max((e.days for e in prefix), default=None)  # type: ignore[type-var]
    expected_v: float | None
    if n < 2:
        expected_v = 0.0
    elif trans == 0:
        expected_v = None
    else:
        expected_v = alts / trans
    return {
        "alpha": (err + M * PRIOR) / (n + M),
        "e_star": 0.0 if last is None else 1 - 2 ** (-float(target.days - last) / H),
        "v": expected_v,
        "t": float(sum(durations) / len(durations)) if durations else None,
        "n": n,
        "transitions": trans,
        "exposures": len(prefix),
    }


def assert_matches_reference(exposures: list[Exposure]) -> int:
    out = replay_student(exposures)
    for s in out.snapshots:
        ref = reference(exposures, s.event_id, s.subject_id)
        f = s.features(prior=PRIOR, m=M, h=H)
        assert f.alpha == pytest.approx(ref["alpha"], abs=1e-15)
        assert f.e_star == pytest.approx(ref["e_star"], abs=1e-15)
        assert (f.v is None) == (ref["v"] is None)
        if f.v is not None:
            assert f.v == pytest.approx(ref["v"], abs=1e-15)
        assert (f.t is None) == (ref["t"] is None)
        if f.t is not None:
            assert f.t == pytest.approx(ref["t"], rel=1e-15)
        assert (s.n_outcomes, s.n_valid_transitions, s.n_exposures) == (
            ref["n"],
            ref["transitions"],
            ref["exposures"],
        )
    return len(out.snapshots)


# --------------------------------------------------------------------------- formulas


def test_formula_edge_cases() -> None:
    assert alpha(0, 0, 0.2, 5) == 0.2
    assert alpha(2, 3, 0.1, 5) == pytest.approx((2 + 0.5) / 8)
    assert e_star(None, 7) == 0.0
    assert e_star(0.0, 7) == 0.0
    assert e_star(7.0, 7) == pytest.approx(0.5)
    with pytest.raises(ValueError):
        e_star(-1e-9, 7)
    assert v_raw(0, 0, 0) == (0.0, VStatus.COLD_START_N_LT_2)
    assert v_raw(1, 0, 0) == (0.0, VStatus.COLD_START_N_LT_2)
    assert v_raw(4, 0, 0) == (None, VStatus.UNAVAILABLE_NO_TRANSITION)
    assert v_raw(4, 3, 3) == (1.0, VStatus.AVAILABLE)
    with pytest.raises(ValueError):
        v_raw(3, 3, 0)  # more transitions than n - 1
    assert t_raw(0, Fraction(0)) == (None, TStatus.UNAVAILABLE_NO_PRIOR_DURATION)
    assert t_raw(2, Fraction(30)) == (15.0, TStatus.AVAILABLE)


@pytest.mark.parametrize(
    ("outcomes", "n", "trans", "switches", "v", "sens"),
    [
        ("0000", 4, 3, 0, 0.0, 0.0),
        ("1111", 4, 3, 0, 0.0, 0.0),
        ("0101", 4, 3, 3, 1.0, 0.5),
        ("0011", 4, 3, 1, 1 / 3, -1 / 6),
        ("0", 1, 0, 0, 0.0, 0.0),
        ("01", 2, 1, 1, 1.0, 0.5),
    ],
)
def test_c1_approval_table_ordered_histories(
    outcomes: str, n: int, trans: int, switches: int, v: float, sens: float
) -> None:
    history = [ex(f"e{i}", "A", str(i), int(c)) for i, c in enumerate(outcomes)]
    target = ex("target", "A", "99", 0)
    snap = by_key(replay_student([*history, target]).snapshots)[("target", "A")]
    assert (snap.n_outcomes, snap.n_valid_transitions, snap.n_alternations) == (n, trans, switches)
    f = snap.features(prior=PRIOR, m=M, h=H)
    assert f.v == pytest.approx(v)
    assert f.v_corrected == pytest.approx(sens)


def test_c1_approval_table_grouped_histories() -> None:
    # 0 -> {0,1} -> 1 : n=4, m=0 -> unavailable
    hist = [ex("a", "A", "1", 0), ex("b", "A", "2", 0), ex("c", "A", "2", 1), ex("d", "A", "3", 1)]
    snap = by_key(replay_student([*hist, ex("t", "A", "9", 0)]).snapshots)[("t", "A")]
    f = snap.features(prior=PRIOR, m=M, h=H)
    assert (snap.n_outcomes, snap.n_valid_transitions) == (4, 0)
    assert f.v is None and f.v_status is VStatus.UNAVAILABLE_NO_TRANSITION
    assert f.v_corrected is None
    assert snap.n_tie_excluded_boundaries == 2 and snap.n_internal_tied_outcomes == 1
    # 0 -> 1 -> {0,1} -> 0 : n=5, m=1, V=1, sensitivity 1 - 2*0.4*0.6 = 0.52
    hist = [
        ex("a", "A", "1", 0),
        ex("b", "A", "2", 1),
        ex("c", "A", "3", 0),
        ex("d", "A", "3", 1),
        ex("e", "A", "4", 0),
    ]
    snap = by_key(replay_student([*hist, ex("t", "A", "9", 0)]).snapshots)[("t", "A")]
    f = snap.features(prior=PRIOR, m=M, h=H)
    assert (snap.n_outcomes, snap.n_valid_transitions, snap.n_alternations) == (5, 1, 1)
    assert f.v == 1.0 and f.v_corrected == pytest.approx(0.52)
    # identity: n - 1 = valid + tie-excluded boundaries + internal tied outcomes
    assert snap.n_outcomes - 1 == (
        snap.n_valid_transitions + snap.n_tie_excluded_boundaries + snap.n_internal_tied_outcomes
    )


# --------------------------------------------------------------------------- cold start


def test_empty_history_and_first_supervised_observation() -> None:
    snap = replay_student([ex("e1", "A", "0.5", 1, 12.0)]).snapshots[0]
    f = snap.features(prior=PRIOR, m=M, h=H)
    assert f.alpha == PRIOR and f.alpha_status is AlphaStatus.COLD_START_PRIOR
    assert f.e_star == 0.0 and f.e_status is EStatus.FIRST_EXPOSURE and snap.delta_days is None
    assert f.v == 0.0 and f.v_status is VStatus.COLD_START_N_LT_2
    assert f.t is None and f.t_status is TStatus.UNAVAILABLE_NO_PRIOR_DURATION
    assert snap.y == 1  # target kept as label, never in its own features


def test_first_exposure_distinct_from_zero_elapsed_time() -> None:
    first = replay_student([ex("e1", "A", "1", 0)]).snapshots[0]
    assert first.delta_days is None and first.n_exposures == 0
    f = first.features(prior=PRIOR, m=M, h=H)
    assert f.e_status is EStatus.FIRST_EXPOSURE


def test_repeated_correct_and_incorrect_outcomes() -> None:
    for value in (0, 1):
        hist = [ex(f"e{i}", "A", str(i), value) for i in range(4)]
        snaps = by_key(replay_student(hist).snapshots)
        last = snaps[("e3", "A")].features(prior=PRIOR, m=M, h=H)
        assert last.alpha == pytest.approx((3 * value + M * PRIOR) / (3 + M))
        assert last.v == 0.0 and last.v_status is VStatus.AVAILABLE


# --------------------------------------------------------------------------- exposure vs outcome


def test_exposure_without_outcome_updates_recency_and_duration_only() -> None:
    hist = [ex("e1", "C", "1", None, 8.0), ex("e2", "C", "3", 1, 15.0)]
    snap = by_key(replay_student(hist).snapshots)[("e2", "C")]
    f = snap.features(prior=PRIOR, m=M, h=H)
    assert snap.n_exposures == 1 and snap.delta_days == 2.0
    assert f.e_star == pytest.approx(1 - 2 ** (-2 / 7))
    assert f.t == 8.0 and snap.n_response_times == 1
    assert snap.n_outcomes == 0 and f.alpha == PRIOR and f.v == 0.0


def test_missing_duration_and_imputed_negative_duration() -> None:
    hist = [
        ex("e1", "A", "1", 0, None),
        ex("e2", "A", "2", 0, 27.5, imputed=True),
        ex("e3", "A", "3", 1, 10.0),
        ex("e4", "A", "4", 0),
    ]
    snaps = by_key(replay_student(hist).snapshots)
    s2 = snaps[("e2", "A")]
    assert s2.n_response_times == 0 and s2.features(prior=PRIOR, m=M, h=H).t is None
    assert s2.n_exposures == 1  # missing duration still updates exposure
    s4 = snaps[("e4", "A")]
    assert (s4.n_response_times, s4.n_imputed_response_times) == (2, 1)
    assert s4.features(prior=PRIOR, m=M, h=H).t == pytest.approx((27.5 + 10.0) / 2)


# --------------------------------------------------------------------------- multilabel


def test_spec_multilabel_example_shared_snapshot_and_duration() -> None:
    """C2 spec §3.2: e1 {A=0,B=1} 12 s; e2 {A=1, C=no y} 8 s; e3 {B=0, C=1} 15 s."""
    hist = [
        ex("e1", "A", "1", 0, 12.0),
        ex("e1", "B", "1", 1, 12.0),
        ex("e2", "A", "2", 1, 8.0),
        ex("e2", "C", "2", None, 8.0),
        ex("e3", "B", "3", 0, 15.0),
        ex("e3", "C", "3", 1, 15.0),
    ]
    snaps = by_key(replay_student(hist).snapshots)
    assert set(snaps) == {("e1", "A"), ("e1", "B"), ("e2", "A"), ("e3", "B"), ("e3", "C")}
    # e1 does not update A before producing B's snapshot (and vice versa)
    for subject in ("A", "B"):
        s = snaps[("e1", subject)]
        assert (s.n_outcomes, s.n_exposures, s.n_response_times) == (0, 0, 0)
    a2 = snaps[("e2", "A")]
    assert (a2.n_outcomes, a2.n_errors, a2.features(prior=PRIOR, m=M, h=H).t) == (1, 0, 12.0)
    c3 = snaps[("e3", "C")].features(prior=PRIOR, m=M, h=H)
    assert c3.alpha == PRIOR and c3.v == 0.0  # no prior outcome of C
    assert c3.e_star == pytest.approx(1 - 2 ** (-1 / 7)) and c3.t == 8.0  # informed by e2
    b3 = snaps[("e3", "B")]
    assert b3.features(prior=PRIOR, m=M, h=H).t == 12.0  # 12 s not divided among siblings


def test_sibling_outcomes_cannot_contaminate_each_other() -> None:
    base = [ex("e0", "A", "0", 1), ex("e1", "A", "1", 0), ex("e1", "B", "1", 1)]
    flipped = [ex("e0", "A", "0", 1), ex("e1", "A", "1", 0), ex("e1", "B", "1", 0, 99.0)]
    a = by_key(replay_student(base).snapshots)
    b = by_key(replay_student(flipped).snapshots)
    assert feats(a[("e1", "A")]) == feats(b[("e1", "A")])


# --------------------------------------------------------------------------- temporal order


def test_same_time_attempts_share_the_pre_batch_state() -> None:
    hist = [ex("e1", "A", "1", 1), ex("e2", "A", "2", 0), ex("e3", "A", "2", 1)]
    snaps = by_key(replay_student(hist).snapshots)
    assert feats(snaps[("e2", "A")]) == feats(snaps[("e3", "A")])
    assert snaps[("e2", "A")].n_outcomes == 1 and snaps[("e2", "A")].batch_index == 2


def test_strictly_later_days_establish_precedence_within_a_session() -> None:
    # Two attempts of one session at different exact coordinates are ordered by days only.
    hist = [ex("s1-01", "A", "1.001", 1), ex("s1-02", "A", "1.002", 0)]
    snaps = by_key(replay_student(hist).snapshots)
    assert snaps[("s1-02", "A")].n_outcomes == 1
    assert snaps[("s1-02", "A")].delta_days == pytest.approx(0.001)


def test_stable_ids_never_create_precedence() -> None:
    hist = [ex("a", "A", "5", 1), ex("b", "A", "5", 0), ex("c", "A", "5", 1)]
    snaps = replay_student(hist).snapshots
    assert {s.n_outcomes for s in snaps} == {0}


def test_unplaced_events_stay_in_inventory_without_history() -> None:
    hist = [ex("u", "A", None, 1), ex("e1", "A", "1", 0)]
    out = replay_student(hist)
    assert [e.event_id for e in out.unplaced] == ["u"]
    assert [s.event_id for s in out.snapshots] == ["e1"]
    assert out.states["A"].n_exposures == 1


def test_repeated_exercise_item_attempts_are_distinct_events() -> None:
    # Same item, two attempts (distinct event ids) with their own durations.
    hist = [ex("item1-try1", "A", "1", 1, 30.0), ex("item1-try2", "A", "2", 0, 5.0)]
    snaps = by_key(replay_student(hist).snapshots)
    assert snaps[("item1-try2", "A")].features(prior=PRIOR, m=M, h=H).t == 30.0


def test_integrity_violations_fail_closed() -> None:
    with pytest.raises(IntegrityError):
        replay_student([ex("e", "A", "1", 0), ex("e", "A", "2", 1)])
    with pytest.raises(IntegrityError):
        replay_student([ex("e", "A", "1", 2)])
    with pytest.raises(IntegrityError):
        replay_student([ex("e", "A", "1", 0, -3.0)])


# --------------------------------------------------------------------------- isolation


def test_subject_isolation() -> None:
    base = [ex("e1", "A", "1", 1), ex("e2", "B", "2", 0)]
    alt = [ex("e1", "A", "1", 0, 50.0), ex("e2", "B", "2", 0)]
    s1 = by_key(replay_student(base).snapshots)[("e2", "B")]
    s2 = by_key(replay_student(alt).snapshots)[("e2", "B")]
    assert feats(s1) == feats(s2) and s1.n_exposures == 0


def test_student_isolation_by_construction() -> None:
    # The engine replays one student at a time: another learner's history is never an input.
    mine = [ex("e1", "A", "1", 1), ex("e2", "A", "2", 0)]
    other = [ex("x1", "A", "1.5", 0), ex("x2", "A", "1.7", 0)]
    alone = by_key(replay_student(mine).snapshots)
    replay_student(other)
    again = by_key(replay_student(mine).snapshots)
    assert {k: feats(v) for k, v in alone.items()} == {k: feats(v) for k, v in again.items()}


# --------------------------------------------------------------------------- leakage


def random_history(rng: random.Random, n_events: int = 40) -> list[Exposure]:
    out: list[Exposure] = []
    day = Decimal(0)
    for i in range(n_events):
        if rng.random() < 0.6:
            day += Decimal(rng.randint(1, 4000)) / 1000
        subjects = rng.sample(["A", "B", "C"], rng.randint(1, 3))
        duration = rng.choice([None, float(rng.randint(0, 60)), 27.4284246988])
        imputed = duration == 27.4284246988
        for s in subjects:
            y = rng.choice([None, 0, 0, 1])
            out.append(Exposure(f"e{i:03d}", s, day, duration, imputed, y))
    return out


@pytest.mark.parametrize("seed", range(40))
def test_engine_matches_prefix_scan_reference(seed: int) -> None:
    assert assert_matches_reference(random_history(random.Random(seed))) > 0


@pytest.mark.parametrize("seed", range(20))
def test_future_changes_never_alter_earlier_snapshots(seed: int) -> None:
    rng = random.Random(1000 + seed)
    hist = random_history(rng)
    days = sorted({e.days for e in hist if e.days is not None})
    cut = days[len(days) // 2]
    mutated = [
        replace(e, y=None if e.y is None else 1 - e.y, duration=7.0, duration_imputed=False)
        if e.days is not None and e.days >= cut
        else e
        for e in hist
    ]
    a = by_key(replay_student(hist).snapshots)
    b = by_key(replay_student(mutated).snapshots)
    for key, snap in a.items():
        if snap.days < cut:
            assert feats(snap) == feats(b[key])
        if snap.days <= cut and key in b:
            # the target (and its batch siblings) never feed their own features
            assert feats(snap) == feats(b[key])


@pytest.mark.parametrize("seed", range(20))
def test_permuting_serialisation_inside_batches_is_invariant(seed: int) -> None:
    rng = random.Random(2000 + seed)
    hist = random_history(rng)
    shuffled = hist[:]
    rng.shuffle(shuffled)
    a = replay_student(hist).snapshots
    b = replay_student(shuffled).snapshots
    assert a == b  # identical values and identical canonical serialisation order


def test_changing_target_outcome_does_not_change_its_features() -> None:
    hist = [ex("e1", "A", "1", 0), ex("e2", "A", "2", 1)]
    flipped = [ex("e1", "A", "1", 0), ex("e2", "A", "2", 0, 99.0)]
    a = by_key(replay_student(hist).snapshots)[("e2", "A")]
    b = by_key(replay_student(flipped).snapshots)[("e2", "A")]
    assert feats(a) == feats(b) and (a.y, b.y) == (1, 0)


def test_bounds_on_random_histories() -> None:
    for seed in range(30):
        for s in replay_student(random_history(random.Random(3000 + seed))).snapshots:
            f = s.features(prior=PRIOR, m=M, h=H)
            assert 0 <= f.alpha <= 1 and 0 <= f.e_star <= 1
            assert f.v is None or 0 <= f.v <= 1
            assert f.t is None or (f.t >= 0 and math.isfinite(f.t))
