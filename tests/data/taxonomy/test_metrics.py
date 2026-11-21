"""Metrics against hand-computed values."""

from __future__ import annotations

import math

import pytest

from buildarticle.data.taxonomy import metrics as M

REF: dict[str, M.LabelSet] = {
    "i1": frozenset({"a", "b"}),
    "i2": frozenset({"a"}),
    "i3": frozenset(),
    "i4": frozenset({"c"}),
}
PRED: dict[str, M.LabelSet] = {
    "i1": frozenset({"a"}),  # tp a, fn b
    "i2": frozenset({"a", "c"}),  # tp a, fp c
    "i3": frozenset(),  # both unclassifiable: exact match, no pairs
    "i4": frozenset({"b"}),  # fp b, fn c
}


def test_pair_counts_and_micro_f1() -> None:
    c = M.pair_counts(REF, PRED)
    assert (c.tp, c.fp, c.fn) == (2, 2, 2)
    assert c.precision == pytest.approx(0.5)
    assert c.recall == pytest.approx(0.5)
    assert c.f1 == pytest.approx(0.5)  # 2*2 / (2*2 + 2 + 2)


def test_exact_match_counts_empty_empty_as_match() -> None:
    assert M.exact_match(REF, PRED) == pytest.approx(0.25)  # only i3
    assert M.exact_match(REF, REF) == 1.0
    assert M.exact_match({}, {}) is None


def test_weighted_counts() -> None:
    w = {"i1": 2.0, "i2": 1.0, "i3": 1.0, "i4": 1.0}
    c = M.pair_counts(REF, PRED, weights=w)
    assert (c.tp, c.fp, c.fn) == (3.0, 2.0, 3.0)  # i1 doubled: tp 2, fn 2
    assert M.exact_match(REF, PRED, weights=w) == pytest.approx(1 / 5)


def test_counts_degenerate_cases() -> None:
    assert M.Counts(0, 0, 0).f1 is None
    assert M.Counts(0, 3, 0).precision == 0.0 and M.Counts(0, 3, 0).recall is None


def test_per_subject_statistics_and_non_estimable() -> None:
    stats = {s.subject: s for s in M.per_subject(REF, PRED, ["a", "b", "c"], min_support=1)}
    a, b, c = stats["a"], stats["b"], stats["c"]
    assert (a.support, a.predicted, a.tp) == (2, 2, 2)
    assert a.precision == 1.0 and a.recall == 1.0 and a.f1 == 1.0
    assert (b.support, b.predicted, b.tp) == (1, 1, 0)
    assert b.precision == 0.0 and b.recall == 0.0 and b.f1 is None
    assert (c.support, c.predicted, c.tp) == (1, 1, 0)
    assert a.prevalence_reference == pytest.approx(0.5)
    default = {s.subject: s for s in M.per_subject(REF, PRED, ["a"])}
    assert default["a"].precision is None and default["a"].estimable is False  # 2 < MIN_SUPPORT


def test_per_subject_respects_applicability() -> None:
    def applicable(subject: str, key: str) -> bool:
        return not (subject == "a" and key == "i2")

    s = M.per_subject(REF, PRED, ["a"], applicable, min_support=1)[0]
    assert (s.support, s.predicted, s.tp) == (1, 1, 1)


def test_cohens_kappa() -> None:
    assert M.cohens_kappa([True, True, False, False], [True, True, False, False]) == 1.0
    # observed 0.5, expected 0.5 -> 0
    assert M.cohens_kappa([True, True, False, False], [True, False, True, False]) == pytest.approx(
        0
    )
    # hand computed: 10 items, a=[1]*5+[0]*5, b=[1]*4+[0]*1+[1]*1+[0]*4 -> agree 0.8, pe 0.5
    a = [True] * 5 + [False] * 5
    b = [True] * 4 + [False] + [True] + [False] * 4
    assert M.cohens_kappa(a, b) == pytest.approx(0.6)
    assert M.cohens_kappa([True, True], [True, True]) is None  # chance agreement is 1
    assert M.cohens_kappa([], []) is None
    with pytest.raises(ValueError):
        M.cohens_kappa([True], [True, False])


def test_kappa_per_subject() -> None:
    a = {"x": frozenset({"s"}), "y": frozenset(), "z": frozenset({"s"}), "w": frozenset()}
    b = {"x": frozenset({"s"}), "y": frozenset(), "z": frozenset(), "w": frozenset({"s"})}
    k = M.kappa_per_subject(a, b, ["s"])
    assert k["s"] == pytest.approx(0.0)


def test_bootstrap_is_seeded_and_covers_the_point_estimate() -> None:
    keys = sorted(REF)
    stat = M.micro_f1_resampled(REF, PRED)
    r1 = M.bootstrap(keys, stat, seed=7, resamples=200)
    r2 = M.bootstrap(keys, stat, seed=7, resamples=200)
    r3 = M.bootstrap(keys, stat, seed=8, resamples=200)
    assert r1 == r2
    assert r1.point == pytest.approx(0.5)
    assert r1.point is not None and r1.low is not None and r1.high is not None
    assert r1.low <= r1.point <= r1.high
    assert r3.point == r1.point  # the point estimate never depends on the seed
    perfect = M.bootstrap(keys, M.micro_f1_resampled(REF, REF), seed=1, resamples=50)
    assert perfect.point == 1.0 and perfect.low == 1.0 and perfect.high == 1.0
    empty = M.bootstrap([], stat, seed=1)
    assert empty.low is None and empty.high is None


def test_rate_and_exact_resampled() -> None:
    assert M.rate([True, False, True, True]) == 0.75
    assert M.rate([]) is None
    f = M.exact_resampled(REF, PRED)
    assert f(["i3"]) == 1.0 and f(["i1", "i3"]) == 0.5
    assert math.isclose(M.micro_f1_resampled(REF, PRED)(["i2"]) or 0, 2 * 1 / (2 * 1 + 1 + 0))
