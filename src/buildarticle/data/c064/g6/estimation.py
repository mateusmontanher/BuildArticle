"""Design-based estimators and agreement metrics for the G6 pilot (synthetic-tested).

Only probability-sample patterns (``SampledPattern.selection == "probability"`` with an
inclusion numerator/denominator) may enter an estimator; directed patterns carry no
inclusion probability and raise ``DirectedSampleError``. They can only be summarized by
``descriptive_summary``, which never produces an interval or a population estimate.

Strata are the ``(split, stratum)`` cells of ``pilot.sample``: within each cell, selection
is equal-probability without replacement with ``n_h`` of ``N_h`` patterns. Every sampled
pattern of a cell must be present (nonresponse/quarantine must be resolved first).
Agreement metrics are unweighted descriptive statistics over matched patterns; for a
design-based version feed ``exact_agreement_indicators`` to ``stratified_proportion``.
"""

from __future__ import annotations

import math
import random
from collections import Counter, defaultdict
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Literal, TypeVar

from buildarticle.data.c064.g6.pilot import SampledPattern
from buildarticle.data.c064.g6.policies import State

ESTIMATION_VERSION = "g6-pilot-design-estimation-v1"
Z_95 = 1.959963984540054
SMALL_STRATUM_N = 5
PROBABILITY_SELECTION = "probability"
Weighting = Literal["pattern", "event"]
T = TypeVar("T")


class DirectedSampleError(ValueError):
    """A non-probability (directed) pattern reached a design-based estimator."""


@dataclass(frozen=True)
class PatternValue:
    pattern: SampledPattern
    value: int  # binary indicator for the pattern
    event_multiplicity: int = 1  # events sharing the exact pattern (local count)

    def __post_init__(self) -> None:
        if self.value not in (0, 1) or self.event_multiplicity < 1:
            raise ValueError("value must be binary and multiplicity positive")


@dataclass(frozen=True)
class PairedValue:
    pattern: SampledPattern
    first: int
    second: int

    def __post_init__(self) -> None:
        if self.first not in (0, 1) or self.second not in (0, 1):
            raise ValueError("paired indicators must be binary")


def require_probability_sample(patterns: Iterable[SampledPattern]) -> None:
    for p in patterns:
        if (
            p.selection != PROBABILITY_SELECTION
            or p.inclusion_numerator is None
            or p.inclusion_denominator is None
        ):
            raise DirectedSampleError(
                "directed / non-probability pattern has no inclusion probability; "
                "report it descriptively only"
            )
        if not 0 < p.inclusion_numerator <= p.inclusion_denominator:
            raise ValueError("invalid inclusion probability")


# ------------------------------------------------------------------ binomial intervals


def wilson_interval(successes: int, n: int, z: float = Z_95) -> tuple[float, float]:
    if n <= 0 or not 0 <= successes <= n:
        raise ValueError("invalid binomial counts")
    p = successes / n
    denom = 1 + z * z / n
    centre = (p + z * z / (2 * n)) / denom
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / denom
    return max(0.0, centre - half), min(1.0, centre + half)


def _binomial_cdf(k: int, n: int, p: float) -> float:
    if k < 0:
        return 0.0
    if k >= n or p <= 0:
        return 1.0
    if p >= 1:
        return 0.0
    lp, lq = math.log(p), math.log1p(-p)
    base = math.lgamma(n + 1)
    total = sum(
        math.exp(base - math.lgamma(i + 1) - math.lgamma(n - i + 1) + i * lp + (n - i) * lq)
        for i in range(k + 1)
    )
    return min(1.0, total)


def _bisect(f: Callable[[float], float], target: float, increasing: bool) -> float:
    lo, hi = 0.0, 1.0
    for _ in range(200):
        mid = (lo + hi) / 2
        if (f(mid) < target) == increasing:
            lo = mid
        else:
            hi = mid
    return (lo + hi) / 2


def clopper_pearson_interval(
    successes: int, n: int, alpha: float = 0.05
) -> tuple[float, float]:
    if n <= 0 or not 0 <= successes <= n or not 0 < alpha < 1:
        raise ValueError("invalid binomial counts or alpha")
    k = successes
    lower = 0.0 if k == 0 else _bisect(lambda p: 1 - _binomial_cdf(k - 1, n, p), alpha / 2, True)
    upper = 1.0 if k == n else _bisect(lambda p: _binomial_cdf(k, n, p), alpha / 2, False)
    return lower, upper


# ---------------------------------------------------------------- stratified estimation


@dataclass(frozen=True)
class StratumSummary:
    split: str
    stratum: str
    population: int  # N_h (patterns)
    sample: int  # n_h
    mean: float  # pattern mean, or event-weighted mean for weighting="event"
    variance_contribution: float
    variance_method: str
    small_stratum: bool
    wilson: tuple[float, float] | None
    clopper_pearson: tuple[float, float] | None


@dataclass(frozen=True)
class StratifiedEstimate:
    weighting: Weighting
    estimate: float
    variance: float
    standard_error: float
    ci_lower: float
    ci_upper: float
    population_patterns: int
    sample_patterns: int
    strata: tuple[StratumSummary, ...]
    version: str = ESTIMATION_VERSION


def _cells(patterns: Sequence[SampledPattern]) -> dict[tuple[str, str], list[int]]:
    require_probability_sample(patterns)
    ids = [p.pattern_id for p in patterns]
    if len(set(ids)) != len(ids):
        raise ValueError("duplicate probability-sample pattern")
    cells: dict[tuple[str, str], list[int]] = defaultdict(list)
    for index, p in enumerate(patterns):
        cells[(p.split, p.stratum)].append(index)
    for indices in cells.values():
        designs = {(patterns[i].inclusion_numerator, patterns[i].inclusion_denominator)
                   for i in indices}
        if len(designs) != 1:
            raise ValueError("inconsistent inclusion probability within a stratum")
        n_h, _ = next(iter(designs))
        if len(indices) != n_h:
            raise ValueError("incomplete stratum sample; resolve nonresponse before estimation")
    if not cells:
        raise ValueError("empty sample")
    return dict(sorted(cells.items()))


def _sample_variance(values: Sequence[float]) -> float:
    mean = sum(values) / len(values)
    return sum((v - mean) ** 2 for v in values) / (len(values) - 1)


def _interval(estimate: float, variance: float, lo: float, hi: float) -> tuple[float, float]:
    half = Z_95 * math.sqrt(variance)
    return max(lo, estimate - half), min(hi, estimate + half)


def stratified_proportion(
    values: Sequence[PatternValue], weighting: Weighting = "pattern"
) -> StratifiedEstimate:
    """Stratified estimator with expansion weights N_h/n_h and FPC.

    ``pattern``: proportion of population patterns, sum_h W_h ybar_h with W_h = N_h/N and
    Var = sum_h W_h^2 (1 - n_h/N_h) s_h^2 / n_h.
    ``event``: proportion of population events, the ratio of weighted sums
    sum w m y / sum w m (each pattern counted by its event multiplicity); variance by
    Taylor linearization with z_i = m_i (y_i - R) / X_hat.
    Fallback: strata with n_h < SMALL_STRATUM_N or a degenerate (all-0/all-1) sample use
    a conservative variance (Wilson half-width for pattern weighting; a bound for event
    weighting when s_h^2 is undefined). A census stratum (n_h == N_h) contributes zero.
    """
    if weighting not in ("pattern", "event"):
        raise ValueError("weighting must be 'pattern' or 'event'")
    cells = _cells([v.pattern for v in values])
    population = 0
    for indices in cells.values():
        den = values[indices[0]].pattern.inclusion_denominator
        assert den is not None
        population += den
    summaries: list[StratumSummary] = []
    if weighting == "pattern":
        estimate, variance = 0.0, 0.0
        for (split, stratum), indices in cells.items():
            n_h, big_n = len(indices), values[indices[0]].pattern.inclusion_denominator
            assert big_n is not None
            ys = [float(values[i].value) for i in indices]
            k = int(sum(ys))
            ybar, w_h, fpc = k / n_h, big_n / population, 1 - n_h / big_n
            small = n_h < SMALL_STRATUM_N
            wilson = wilson_interval(k, n_h)
            if fpc == 0:
                var_mean, method = 0.0, "census"
            elif small or k in (0, n_h):
                var_mean = fpc * ((wilson[1] - wilson[0]) / (2 * Z_95)) ** 2
                method = "wilson_fallback"
            else:
                var_mean, method = fpc * _sample_variance(ys) / n_h, "stratified"
            estimate += w_h * ybar
            variance += w_h * w_h * var_mean
            summaries.append(StratumSummary(split, stratum, big_n, n_h, ybar, w_h * w_h * var_mean,
                                            method, small, wilson, clopper_pearson_interval(k, n_h)))
    else:
        x_hat = y_hat = 0.0
        for indices in cells.values():
            n_h, big_n = len(indices), values[indices[0]].pattern.inclusion_denominator
            assert big_n is not None
            w = big_n / n_h
            x_hat += w * sum(values[i].event_multiplicity for i in indices)
            y_hat += w * sum(values[i].event_multiplicity * values[i].value for i in indices)
        estimate, variance = y_hat / x_hat, 0.0
        for (split, stratum), indices in cells.items():
            n_h, big_n = len(indices), values[indices[0]].pattern.inclusion_denominator
            assert big_n is not None
            fpc = 1 - n_h / big_n
            ms = [values[i].event_multiplicity for i in indices]
            zs = [m * (values[i].value - estimate) / x_hat for m, i in zip(ms, indices, strict=True)]
            small = n_h < SMALL_STRATUM_N
            if fpc == 0:
                contribution, method = 0.0, "census"
            elif n_h < 2:
                contribution = big_n**2 * fpc * (max(ms) / x_hat) ** 2 / n_h
                method = "bound_fallback"
            else:
                contribution = big_n**2 * fpc * _sample_variance(zs) / n_h
                method = "linearized"
            variance += contribution
            mean_h = sum(m * values[i].value for m, i in zip(ms, indices, strict=True)) / sum(ms)
            summaries.append(StratumSummary(split, stratum, big_n, n_h, mean_h, contribution,
                                            method, small, None, None))
    lower, upper = _interval(estimate, variance, 0.0, 1.0)
    return StratifiedEstimate(weighting, estimate, variance, math.sqrt(variance), lower, upper,
                              population, len(values), tuple(summaries))


def descriptive_summary(values: Sequence[PatternValue]) -> dict[str, object]:
    """Counts only, split by selection kind; no interval, weight or population claim."""
    by_kind: dict[str, Counter[str]] = defaultdict(Counter)
    for v in values:
        by_kind[v.pattern.selection]["patterns"] += 1
        by_kind[v.pattern.selection]["positives"] += v.value
        by_kind[v.pattern.selection]["events"] += v.event_multiplicity
    return {
        "status": "DESCRIPTIVE_ONLY_NO_INFERENCE",
        "by_selection": {
            kind: {
                "patterns": c["patterns"],
                "positives": c["positives"],
                "events": c["events"],
                "raw_pattern_share": c["positives"] / c["patterns"],
            }
            for kind, c in sorted(by_kind.items())
        },
    }


# --------------------------------------------------------------------- cluster bootstrap


@dataclass(frozen=True)
class BootstrapResult:
    estimate: float
    lower: float
    upper: float
    replicates: int
    degenerate_replicates: int
    seed: int
    clusters: int
    strata: int


def _quantile(sorted_values: Sequence[float], q: float) -> float:
    position = q * (len(sorted_values) - 1)
    low = math.floor(position)
    high = min(low + 1, len(sorted_values) - 1)
    return sorted_values[low] + (sorted_values[high] - sorted_values[low]) * (position - low)


def cluster_bootstrap(
    units: Sequence[T],
    *,
    cluster: Callable[[T], str],
    stratum: Callable[[T], str],
    statistic: Callable[[Sequence[T]], float | None],
    seed: int,
    replicates: int = 1000,
    alpha: float = 0.05,
) -> BootstrapResult:
    """Percentile bootstrap resampling whole clusters (e.g. students) within strata.

    Cluster keys are opaque and never returned. Clusters must be nested in strata.
    Resamples where ``statistic`` returns None are counted as degenerate and excluded.
    """
    if replicates < 1 or not 0 < alpha < 1 or not units:
        raise ValueError("invalid bootstrap configuration")
    groups: dict[str, dict[str, list[T]]] = defaultdict(lambda: defaultdict(list))
    home: dict[str, str] = {}
    for unit in units:
        c, s = cluster(unit), stratum(unit)
        if home.setdefault(c, s) != s:
            raise ValueError("cluster spans strata; clusters must be nested in strata")
        groups[s][c].append(unit)
    point = statistic(units)
    if point is None:
        raise ValueError("statistic undefined on the observed sample")
    ordered = [(s, sorted(groups[s])) for s in sorted(groups)]
    rng = random.Random(seed)
    draws: list[float] = []
    degenerate = 0
    for _ in range(replicates):
        sample: list[T] = []
        for s, keys in ordered:
            for _ in range(len(keys)):
                sample.extend(groups[s][keys[rng.randrange(len(keys))]])
        value = statistic(sample)
        if value is None or not math.isfinite(value):
            degenerate += 1
        else:
            draws.append(value)
    if not draws:
        raise ValueError("all bootstrap replicates were degenerate")
    draws.sort()
    return BootstrapResult(point, _quantile(draws, alpha / 2), _quantile(draws, 1 - alpha / 2),
                           replicates, degenerate, seed, len(home), len(groups))


# --------------------------------------------------------------------- agreement metrics

Judgements = Mapping[str, Mapping[str, State]]  # pattern_id -> subject_id -> raw state


def cohen_kappa(table: Mapping[str, Mapping[str, int]]) -> float | None:
    """Unweighted kappa from a confusion table; None when chance agreement is 1."""
    labels = sorted(set(table) | {b for row in table.values() for b in row})
    total = sum(table.get(a, {}).get(b, 0) for a in labels for b in labels)
    if total == 0:
        return None
    observed = sum(table.get(a, {}).get(a, 0) for a in labels) / total
    rows = {a: sum(table.get(a, {}).values()) for a in labels}
    cols = {b: sum(table.get(a, {}).get(b, 0) for a in labels) for b in labels}
    expected = sum(rows[x] * cols[x] for x in labels) / (total * total)
    if expected >= 1:
        return None
    return (observed - expected) / (1 - expected)


@dataclass(frozen=True)
class SubjectAgreement:
    pairs: int
    agreement: float
    kappa: float | None


@dataclass(frozen=True)
class AgreementReport:
    label: str
    matched_patterns: int
    unmatched_first: int
    unmatched_second: int
    error_set_exact_agreement: float | None
    error_set_mean_jaccard: float | None
    jointly_empty_pairs: int
    jointly_empty_frequency: float | None
    error_set_exact_agreement_excluding_jointly_empty: float | None
    error_set_mean_jaccard_excluding_jointly_empty: float | None
    state_pairs: int
    state_observed_agreement: float | None
    state_kappa: float | None
    per_subject: dict[str, SubjectAgreement]
    confusion: dict[str, dict[str, int]]  # first-classifier state -> second-classifier state


def _matched(first: Judgements, second: Judgements) -> list[str]:
    matched = sorted(set(first) & set(second))
    for pattern in matched:
        if set(first[pattern]) != set(second[pattern]):
            raise ValueError("matched pattern has different candidate subjects")
    return matched


def _error_set(states: Mapping[str, State]) -> frozenset[str]:
    return frozenset(s for s, state in states.items() if state is State.ERROR_SUPPORTED)


def exact_agreement_indicators(first: Judgements, second: Judgements) -> dict[str, int]:
    """Per-pattern 0/1 exact ERROR_SUPPORTED-set agreement (both empty counts as 1)."""
    return {
        p: int(_error_set(first[p]) == _error_set(second[p])) for p in _matched(first, second)
    }


def _mean(values: Sequence[float]) -> float | None:
    return sum(values) / len(values) if values else None


def agreement_report(
    first: Judgements, second: Judgements, *, label: str = "between_classifiers"
) -> AgreementReport:
    """Set- and state-level agreement on matched patterns.

    Empty-set convention: two empty ERROR_SUPPORTED sets agree exactly and have Jaccard 1.
    Because that can inflate agreement, the jointly-empty frequency and the metrics
    excluding jointly-empty pairs are always reported alongside.
    """
    matched = _matched(first, second)
    exact: list[float] = []
    jaccard: list[float] = []
    exact_ne: list[float] = []
    jaccard_ne: list[float] = []
    joint_empty = 0
    confusion: dict[str, Counter[str]] = {s.value: Counter() for s in State}
    per_subject_tables: dict[str, dict[str, Counter[str]]] = defaultdict(
        lambda: {s.value: Counter() for s in State}
    )
    for pattern in matched:
        a, b = _error_set(first[pattern]), _error_set(second[pattern])
        union = a | b
        same = float(a == b)
        jac = 1.0 if not union else len(a & b) / len(union)
        exact.append(same)
        jaccard.append(jac)
        if union:
            exact_ne.append(same)
            jaccard_ne.append(jac)
        else:
            joint_empty += 1
        for subject in sorted(first[pattern]):
            x, y = first[pattern][subject].value, second[pattern][subject].value
            confusion[x][y] += 1
            per_subject_tables[subject][x][y] += 1
    state_pairs = sum(sum(row.values()) for row in confusion.values())
    agree = sum(confusion[s.value][s.value] for s in State)
    per_subject = {}
    for subject, table in sorted(per_subject_tables.items()):
        pairs = sum(sum(row.values()) for row in table.values())
        per_subject[subject] = SubjectAgreement(
            pairs, sum(table[s.value][s.value] for s in State) / pairs, cohen_kappa(table)
        )
    return AgreementReport(
        label=label,
        matched_patterns=len(matched),
        unmatched_first=len(set(first) - set(second)),
        unmatched_second=len(set(second) - set(first)),
        error_set_exact_agreement=_mean(exact),
        error_set_mean_jaccard=_mean(jaccard),
        jointly_empty_pairs=joint_empty,
        jointly_empty_frequency=joint_empty / len(matched) if matched else None,
        error_set_exact_agreement_excluding_jointly_empty=_mean(exact_ne),
        error_set_mean_jaccard_excluding_jointly_empty=_mean(jaccard_ne),
        state_pairs=state_pairs,
        state_observed_agreement=agree / state_pairs if state_pairs else None,
        state_kappa=cohen_kappa(confusion),
        per_subject=per_subject,
        confusion={a: {b: row[b] for b in (s.value for s in State)} for a, row in confusion.items()},
    )


def repeated_inference_consistency(run0: Judgements, run1: Judgements) -> AgreementReport:
    """Same metrics between two deliberate repeated inferences of one model."""
    return agreement_report(run0, run1, label="repeated_inference_consistency")


# ------------------------------------------------------------------- paired comparison


def mcnemar_exact(first_only: int, second_only: int) -> float:
    """Two-sided exact McNemar (binomial on discordant pairs, p = 0.5)."""
    if first_only < 0 or second_only < 0:
        raise ValueError("negative discordant count")
    n = first_only + second_only
    if n == 0:
        return 1.0
    tail = sum(math.comb(n, k) for k in range(min(first_only, second_only) + 1))
    return min(1.0, 2 * tail / (1 << n))


@dataclass(frozen=True)
class PairedComparison:
    patterns: int
    both_positive: int
    first_only: int
    second_only: int
    both_negative: int
    mcnemar_exact_p_unweighted: float
    difference: float  # design-based mean of (first - second) over population patterns
    variance: float
    ci_lower: float
    ci_upper: float
    strata: int
    version: str = ESTIMATION_VERSION


def paired_comparison(values: Sequence[PairedValue]) -> PairedComparison:
    """Paired binary comparison on the same probability-sample patterns.

    McNemar is computed on pooled unweighted discordant counts (a sample-level test);
    the difference and its normal CI use the stratified estimator with FPC. Strata where
    s_h^2 is undefined (n_h < 2, not a census) use the bound Var(d) <= 1.
    """
    cells = _cells([v.pattern for v in values])
    population = 0
    for indices in cells.values():
        den = values[indices[0]].pattern.inclusion_denominator
        assert den is not None
        population += den
    difference = variance = 0.0
    for indices in cells.values():
        n_h, big_n = len(indices), values[indices[0]].pattern.inclusion_denominator
        assert big_n is not None
        ds = [float(values[i].first - values[i].second) for i in indices]
        w_h, fpc = big_n / population, 1 - n_h / big_n
        difference += w_h * sum(ds) / n_h
        if fpc > 0:
            s2 = _sample_variance(ds) if n_h >= 2 else 1.0
            variance += w_h * w_h * fpc * s2 / n_h
    counts = Counter((v.first, v.second) for v in values)
    lower, upper = _interval(difference, variance, -1.0, 1.0)
    return PairedComparison(
        patterns=len(values),
        both_positive=counts[(1, 1)],
        first_only=counts[(1, 0)],
        second_only=counts[(0, 1)],
        both_negative=counts[(0, 0)],
        mcnemar_exact_p_unweighted=mcnemar_exact(counts[(1, 0)], counts[(0, 1)]),
        difference=difference,
        variance=variance,
        ci_lower=lower,
        ci_upper=upper,
        strata=len(cells),
    )
