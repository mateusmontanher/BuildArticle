"""Tag-audit metrics (spec 11.2): multilabel micro-F1, exact match, per-subject statistics,
inter-reviewer agreement (Cohen's kappa), bootstrap confidence intervals.

All functions are pure and stdlib-only. A *label set* is a frozenset of subject ids; an item with
an empty set is an unclassifiable item. Micro-F1 counts (item, subject) pairs; items whose
reference and prediction are both empty contribute nothing to micro-F1 but count as exact matches.
Bootstrap resamples *items* (not item-subject pairs) with a seeded ``random.Random``.
"""

from __future__ import annotations

import random
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass

LabelSet = frozenset[str]

MIN_SUPPORT = 10
"""Minimum number of reference (or predicted) positives for a per-subject statistic to be
reported as estimable; below it the statistic is ``None`` (non-estimable)."""
BOOTSTRAP_RESAMPLES = 2000


@dataclass(frozen=True)
class Counts:
    tp: float
    fp: float
    fn: float

    @property
    def precision(self) -> float | None:
        d = self.tp + self.fp
        return self.tp / d if d > 0 else None

    @property
    def recall(self) -> float | None:
        d = self.tp + self.fn
        return self.tp / d if d > 0 else None

    @property
    def f1(self) -> float | None:
        d = 2 * self.tp + self.fp + self.fn
        return 2 * self.tp / d if d > 0 else None


def pair_counts(
    reference: Mapping[str, LabelSet],
    predicted: Mapping[str, LabelSet],
    keys: Sequence[str] | None = None,
    weights: Mapping[str, float] | None = None,
) -> Counts:
    """Micro counts over (item, subject) pairs for the items present in both mappings."""
    use = list(keys) if keys is not None else sorted(set(reference) & set(predicted))
    tp = fp = fn = 0.0
    for k in use:
        w = weights[k] if weights is not None else 1.0
        ref, pred = reference[k], predicted[k]
        tp += w * len(ref & pred)
        fp += w * len(pred - ref)
        fn += w * len(ref - pred)
    return Counts(tp, fp, fn)


def exact_match(
    reference: Mapping[str, LabelSet],
    predicted: Mapping[str, LabelSet],
    keys: Sequence[str] | None = None,
    weights: Mapping[str, float] | None = None,
) -> float | None:
    use = list(keys) if keys is not None else sorted(set(reference) & set(predicted))
    num = den = 0.0
    for k in use:
        w = weights[k] if weights is not None else 1.0
        den += w
        if reference[k] == predicted[k]:
            num += w
    return num / den if den > 0 else None


@dataclass(frozen=True)
class SubjectStats:
    subject: str
    support: int  # reference positives
    predicted: int
    tp: int
    precision: float | None
    recall: float | None
    f1: float | None
    estimable: bool
    prevalence_reference: float | None


def per_subject(
    reference: Mapping[str, LabelSet],
    predicted: Mapping[str, LabelSet],
    subjects: Sequence[str],
    applicable: Callable[[str, str], bool] | None = None,
    min_support: int = MIN_SUPPORT,
) -> list[SubjectStats]:
    """Per-subject coverage, precision, recall, F1 over the items where the subject applies.

    ``applicable(subject, item_key)`` restricts the universe (a subject outside the item's
    language scope can be neither predicted nor assigned). A statistic is ``None`` when its
    denominator has fewer than ``min_support`` items (non-estimable).
    """
    keys = sorted(set(reference) & set(predicted))
    out: list[SubjectStats] = []
    for s in subjects:
        universe = [k for k in keys if applicable is None or applicable(s, k)]
        ref_pos = [k for k in universe if s in reference[k]]
        pred_pos = [k for k in universe if s in predicted[k]]
        tp = len(set(ref_pos) & set(pred_pos))
        prec = tp / len(pred_pos) if len(pred_pos) >= min_support else None
        rec = tp / len(ref_pos) if len(ref_pos) >= min_support else None
        f1 = (
            2 * prec * rec / (prec + rec)
            if prec is not None and rec is not None and (prec + rec) > 0
            else None
        )
        out.append(
            SubjectStats(
                subject=s,
                support=len(ref_pos),
                predicted=len(pred_pos),
                tp=tp,
                precision=prec,
                recall=rec,
                f1=f1,
                estimable=len(ref_pos) >= min_support and len(pred_pos) >= min_support,
                prevalence_reference=len(ref_pos) / len(universe) if universe else None,
            )
        )
    return out


def cohens_kappa(a: Sequence[bool], b: Sequence[bool]) -> float | None:
    """Binary Cohen's kappa. ``None`` when undefined (no items, or chance agreement is 1)."""
    if len(a) != len(b):
        raise ValueError("rating sequences must have the same length")
    n = len(a)
    if n == 0:
        return None
    agree = sum(1 for x, y in zip(a, b, strict=True) if x == y) / n
    pa, pb = sum(a) / n, sum(b) / n
    expected = pa * pb + (1 - pa) * (1 - pb)
    if expected >= 1.0:
        return None
    return (agree - expected) / (1 - expected)


def kappa_per_subject(
    a: Mapping[str, LabelSet],
    b: Mapping[str, LabelSet],
    subjects: Sequence[str],
    applicable: Callable[[str, str], bool] | None = None,
) -> dict[str, float | None]:
    keys = sorted(set(a) & set(b))
    out: dict[str, float | None] = {}
    for s in subjects:
        universe = [k for k in keys if applicable is None or applicable(s, k)]
        out[s] = cohens_kappa([s in a[k] for k in universe], [s in b[k] for k in universe])
    return out


@dataclass(frozen=True)
class Interval:
    point: float | None
    low: float | None
    high: float | None


def bootstrap(
    keys: Sequence[str],
    statistic: Callable[[Sequence[str]], float | None],
    *,
    seed: int,
    resamples: int = BOOTSTRAP_RESAMPLES,
) -> Interval:
    """Percentile bootstrap (2.5 / 97.5) over items; the statistic gets a resampled key list."""
    point = statistic(list(keys))
    if not keys:
        return Interval(point, None, None)
    rng = random.Random(seed)
    n = len(keys)
    values: list[float] = []
    for _ in range(resamples):
        sample = [keys[rng.randrange(n)] for _ in range(n)]
        v = statistic(sample)
        if v is not None:
            values.append(v)
    if not values:
        return Interval(point, None, None)
    values.sort()
    lo = values[int(0.025 * (len(values) - 1))]
    hi = values[int(round(0.975 * (len(values) - 1)))]
    return Interval(point, lo, hi)


def micro_f1_resampled(
    reference: Mapping[str, LabelSet],
    predicted: Mapping[str, LabelSet],
    weights: Mapping[str, float] | None = None,
) -> Callable[[Sequence[str]], float | None]:
    def stat(keys: Sequence[str]) -> float | None:
        return pair_counts(reference, predicted, keys, weights).f1

    return stat


def exact_resampled(
    reference: Mapping[str, LabelSet],
    predicted: Mapping[str, LabelSet],
    weights: Mapping[str, float] | None = None,
) -> Callable[[Sequence[str]], float | None]:
    def stat(keys: Sequence[str]) -> float | None:
        return exact_match(reference, predicted, keys, weights)

    return stat


def rate(flags: Sequence[bool]) -> float | None:
    return sum(flags) / len(flags) if flags else None
