"""LP-R scientific metrics on plain prediction-outcome records (development, not frozen).

Pure functions only: nothing here reads or writes files. Every metric states its population
and tie rule. Choices remain LP-R candidates until a V2 evaluation freeze adopts them.

Conventions shared by every function:

* ``score`` is risk-oriented (higher = more predicted error risk). Ordinal models (Jev) and
  emitted strict rankings use their raw ordinal scores; they are never converted to
  probabilities. ``probability`` is ``None`` for every non-probabilistic model.
* Ties in predicted scores receive credit 0.5 (or the expected value under uniformly random
  tie-breaking). Ties are never broken by subject ID or alphabetical order.
* One row is one exercise outcome. The exercises of one subject in one lesson share the same
  pre-lesson prediction; rows contradicting that fail loudly.
* The population of every ranking metric is the set of subjects *observed* on a lesson (the
  sampled subjects with at least one assessable outcome). Nothing here infers the true ranking
  of all eligible subjects from the observed subjects.
* ``y is None`` (NOT_ASSESSABLE) is never treated as correct: such rows are excluded from all
  outcome-based metrics and from historical depth.
* Aggregation never substitutes an average of profile metrics for the pooled (micro) value.
"""

from __future__ import annotations

import math
from collections import Counter, defaultdict
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from itertools import combinations
from statistics import median
from typing import Any, Final

from buildarticle.longitudinal.contracts import HistoricalEvent
from buildarticle.longitudinal.evaluation_v2 import (
    TrajectoryConcordance,
    aggregate_concordance,
    concordance,
)

SCIENTIFIC_RULES_VERSION: Final = "lp-scientific-v2-dev"
LOG_LOSS_EPSILON: Final = 1e-6
N_CALIBRATION_BINS: Final = 10
DEFAULT_K: Final = 2
MIN_SUBJECTS_CORRELATION: Final = 3
DEPTH_BUCKETS: Final[tuple[tuple[str, int, int | None], ...]] = (
    ("0", 0, 0),
    ("1-2", 1, 2),
    ("3-5", 3, 5),
    ("6+", 6, None),
)
NOT_APPLICABLE: Final = "NOT_APPLICABLE"
EVALUABLE: Final = "EVALUABLE"

DayKey = tuple[str, int]
"""(trajectory_id, lesson_index)."""
DepthKey = tuple[str, int, str]
"""(trajectory_id, lesson_index, subject_id)."""


@dataclass(frozen=True, slots=True)
class ScoredOutcome:
    """One prediction-outcome association (one exercise of one subject in one lesson)."""

    trajectory_id: str
    profile_id: str
    model_key: str
    lesson_index: int
    elapsed_day: int
    subject_id: str
    score: float
    """Raw risk-oriented score: higher means more predicted error risk."""
    probability: float | None
    """Probability of error; ``None`` for ordinal models and direct-ranking LLMs."""
    y: int | None
    """1 error, 0 correct, ``None`` NOT_ASSESSABLE."""

    def __post_init__(self) -> None:
        if not (self.trajectory_id and self.profile_id and self.model_key and self.subject_id):
            raise ValueError("identifiers must be non-empty")
        if type(self.lesson_index) is not int or self.lesson_index < 1:
            raise ValueError("lesson_index must be a positive int")
        if type(self.elapsed_day) is not int or self.elapsed_day < 1:
            raise ValueError("elapsed_day must be a positive int")
        if isinstance(self.score, bool) or not math.isfinite(self.score):
            raise ValueError("score must be finite")
        if self.probability is not None and not (
            math.isfinite(self.probability) and 0.0 <= self.probability <= 1.0
        ):
            raise ValueError("probability must be a finite value in [0, 1]")
        if self.y is not None and (type(self.y) is not int or self.y not in (0, 1)):
            raise ValueError("y must be 0, 1 or None")


@dataclass(frozen=True, slots=True)
class ModelDayScores:
    """Scores of one model for ALL eligible subjects of one lesson (diagnostics only)."""

    trajectory_id: str
    profile_id: str
    model_key: str
    lesson_index: int
    scores: Mapping[str, float]


@dataclass(frozen=True, slots=True)
class DayConcordance:
    """Subject-day concordance of one model on one trajectory-lesson."""

    trajectory_id: str
    profile_id: str
    lesson_index: int
    elapsed_day: int
    n_observed_subjects: int
    credit: float
    pairs: int
    prediction_ties: int
    observed_ties: int

    @property
    def value(self) -> float | None:
        return self.credit / self.pairs if self.pairs else None


@dataclass(frozen=True, slots=True)
class _SubjectDay:
    subject_id: str
    score: float
    probability: float | None
    outcomes: tuple[int | None, ...]

    @property
    def observed(self) -> tuple[int, ...]:
        return tuple(y for y in self.outcomes if y is not None)

    @property
    def rate(self) -> float | None:
        obs = self.observed
        return sum(obs) / len(obs) if obs else None


@dataclass(frozen=True, slots=True)
class _Day:
    trajectory_id: str
    profile_id: str
    lesson_index: int
    elapsed_day: int
    subjects: tuple[_SubjectDay, ...]
    rows: tuple[ScoredOutcome, ...]

    @property
    def observed_subjects(self) -> tuple[_SubjectDay, ...]:
        return tuple(s for s in self.subjects if s.observed)


# --------------------------------------------------------------------------------------------
# Grouping and validation
# --------------------------------------------------------------------------------------------


def _ratio(num: float, den: float) -> float | None:
    return num / den if den else None


def _mean(values: Sequence[float]) -> float | None:
    return math.fsum(values) / len(values) if values else None


def single_model(rows: Sequence[ScoredOutcome]) -> str:
    """Return the only ``model_key`` of ``rows``; mixing models is an error."""
    models = {r.model_key for r in rows}
    if len(models) != 1:
        raise ValueError(f"expected rows of exactly one model, got {sorted(models)}")
    return next(iter(models))


def _days(rows: Sequence[ScoredOutcome]) -> list[_Day]:
    """Group one model's rows by (trajectory, lesson), validating prediction consistency."""
    single_model(rows)
    grouped: dict[DayKey, list[ScoredOutcome]] = defaultdict(list)
    profiles: dict[str, str] = {}
    for r in rows:
        if profiles.setdefault(r.trajectory_id, r.profile_id) != r.profile_id:
            raise ValueError(f"trajectory {r.trajectory_id} has more than one profile")
        grouped[(r.trajectory_id, r.lesson_index)].append(r)
    out: list[_Day] = []
    for (tid, lesson), members in sorted(grouped.items()):
        elapsed = {m.elapsed_day for m in members}
        if len(elapsed) != 1:
            raise ValueError(f"lesson {tid}/{lesson} has several elapsed days")
        by_subject: dict[str, list[ScoredOutcome]] = defaultdict(list)
        for m in members:
            by_subject[m.subject_id].append(m)
        subjects = []
        for sid in sorted(by_subject):
            srows = by_subject[sid]
            if len({s.score for s in srows}) != 1 or len({s.probability for s in srows}) != 1:
                raise ValueError(f"inconsistent pre-lesson prediction for {tid}/{lesson}/{sid}")
            subjects.append(
                _SubjectDay(sid, srows[0].score, srows[0].probability, tuple(s.y for s in srows))
            )
        out.append(_Day(tid, profiles[tid], lesson, elapsed.pop(), tuple(subjects), tuple(members)))
    return out


def _comparable_pairs(day: _Day) -> list[tuple[str, str, float]]:
    """(higher-error subject, lower-error subject, credit) for distinct observed rates."""
    obs = {s.subject_id: s for s in day.observed_subjects}
    pairs: list[tuple[str, str, float]] = []
    for a, b in combinations(sorted(obs), 2):
        ra, rb = obs[a].rate, obs[b].rate
        assert ra is not None and rb is not None
        if ra == rb:
            continue
        hi, lo = (a, b) if ra > rb else (b, a)
        sh, sl = obs[hi].score, obs[lo].score
        pairs.append((hi, lo, 0.5 if sh == sl else (1.0 if sh > sl else 0.0)))
    return pairs


# --------------------------------------------------------------------------------------------
# Primary: per subject-day concordance
# --------------------------------------------------------------------------------------------


def _day_concordance(day: _Day) -> DayConcordance:
    outcomes = {s.subject_id: list(s.outcomes) for s in day.subjects}
    scores = {s.subject_id: s.score for s in day.subjects}
    c = concordance(outcomes, scores)
    return DayConcordance(
        day.trajectory_id,
        day.profile_id,
        day.lesson_index,
        day.elapsed_day,
        len(day.observed_subjects),
        c.credit,
        c.pairs,
        c.prediction_ties,
        c.observed_ties,
    )


def day_concordances(rows: Sequence[ScoredOutcome]) -> list[DayConcordance]:
    """Subject-day concordance per trajectory-lesson of one model.

    Population: subjects observed on the lesson. A subject's observed rate is the mean of its
    assessable outcomes that lesson. Only pairs with distinct observed rates are comparable;
    equal predicted scores earn 0.5 (``evaluation_v2.concordance``). Lessons without a
    comparable pair are kept with ``pairs == 0``.
    """
    return [_day_concordance(d) for d in _days(rows)]


# --------------------------------------------------------------------------------------------
# Secondary ranking metrics
# --------------------------------------------------------------------------------------------


def within_day_auc(rows: Sequence[ScoredOutcome]) -> dict[str, Any]:
    """Exercise-level AUC computed within each trajectory-lesson, pooled pair-weighted.

    Population: every (error exercise, correct exercise) pair from the SAME trajectory and the
    SAME lesson; the error exercise scoring higher earns 1, equal scores 0.5. Pooled value =
    sum of credits / number of such pairs over all lessons (Mann-Whitney per lesson, weighted
    by its pair count). Exercises from different lessons are never compared, which avoids the
    cross-day mixing of LP1 finding M5. Pairs of two exercises of the same subject are always
    prediction ties (shared pre-lesson score); they are included and counted separately.
    """
    credit, pairs, ties, same_subject, days_with, days_without = 0.0, 0, 0, 0, 0, 0
    for day in _days(rows):
        scored = [(r.subject_id, r.score, r.y) for r in day.rows if r.y is not None]
        errors = [(s, sc) for s, sc, y in scored if y == 1]
        corrects = [(s, sc) for s, sc, y in scored if y == 0]
        n = len(errors) * len(corrects)
        if n == 0:
            days_without += 1
            continue
        days_with += 1
        pairs += n
        for se, e in errors:
            for sc_id, c in corrects:
                if e == c:
                    credit += 0.5
                    ties += 1
                elif e > c:
                    credit += 1.0
                if se == sc_id:
                    same_subject += 1
    return {
        "value": _ratio(credit, pairs),
        "credit": credit,
        "pairs": pairs,
        "tied_pairs": ties,
        "same_subject_pairs": same_subject,
        "days_with_pairs": days_with,
        "days_without_pairs": days_without,
        "population": "(error, correct) exercise pairs within the same trajectory-lesson",
        "tie_rule": "equal scores credit 0.5",
    }


def average_ranks(values: Sequence[float]) -> list[float]:
    """1-based ranks with ties sharing their average rank."""
    order = sorted(range(len(values)), key=lambda i: values[i])
    ranks = [0.0] * len(values)
    i = 0
    while i < len(order):
        j = i
        while j + 1 < len(order) and values[order[j + 1]] == values[order[i]]:
            j += 1
        avg = (i + j) / 2.0 + 1.0
        for k in range(i, j + 1):
            ranks[order[k]] = avg
        i = j + 1
    return ranks


def _pearson(x: Sequence[float], y: Sequence[float]) -> float | None:
    mx, my = math.fsum(x) / len(x), math.fsum(y) / len(y)
    sxy = math.fsum((a - mx) * (b - my) for a, b in zip(x, y, strict=True))
    sxx = math.fsum((a - mx) ** 2 for a in x)
    syy = math.fsum((b - my) ** 2 for b in y)
    if sxx == 0 or syy == 0:
        return None
    return sxy / math.sqrt(sxx * syy)


def spearman_rho(x: Sequence[float], y: Sequence[float]) -> float | None:
    """Pearson on average ranks; ``None`` when either side is constant."""
    if len(x) != len(y) or len(x) < 2:
        raise ValueError("need two equally long sequences of length >= 2")
    return _pearson(average_ranks(x), average_ranks(y))


def kendall_tau_b(x: Sequence[float], y: Sequence[float]) -> float | None:
    """Kendall tau-b; ``None`` when either side is constant."""
    if len(x) != len(y) or len(x) < 2:
        raise ValueError("need two equally long sequences of length >= 2")
    nc = nd = tx = ty = 0
    for i, j in combinations(range(len(x)), 2):
        dx, dy = x[i] - x[j], y[i] - y[j]
        if dx == 0 and dy == 0:
            tx += 1
            ty += 1
        elif dx == 0:
            tx += 1
        elif dy == 0:
            ty += 1
        elif (dx > 0) == (dy > 0):
            nc += 1
        else:
            nd += 1
    n0 = len(x) * (len(x) - 1) // 2
    den = (n0 - tx) * (n0 - ty)
    return (nc - nd) / math.sqrt(den) if den else None


def rank_correlations(
    rows: Sequence[ScoredOutcome], *, min_subjects: int = MIN_SUBJECTS_CORRELATION
) -> dict[str, Any]:
    """Day-averaged Kendall tau-b and Spearman rho of scores vs observed subject-day rates.

    Population per lesson: observed subjects. A lesson is used when it has ``>= min_subjects``
    observed subjects and non-constant observed rates. If the model's scores are constant over
    those subjects the correlation is undefined; such a lesson contributes 0.0 (no ranking
    information, the analogue of tie credit 0.5) and is counted in ``constant_score_days``.
    Values are the unweighted mean over used lessons.
    """
    taus: list[float] = []
    rhos: list[float] = []
    constant_scores, too_few, constant_rates = 0, 0, 0
    for day in _days(rows):
        obs = day.observed_subjects
        if len(obs) < min_subjects:
            too_few += 1
            continue
        rates = [s.rate for s in obs]
        rates_f = [r for r in rates if r is not None]
        if len(set(rates_f)) == 1:
            constant_rates += 1
            continue
        scores = [s.score for s in obs]
        tau, rho = kendall_tau_b(scores, rates_f), spearman_rho(scores, rates_f)
        if tau is None or rho is None:
            constant_scores += 1
            tau, rho = 0.0, 0.0
        taus.append(tau)
        rhos.append(rho)
    return {
        "kendall_tau_b_mean": _mean(taus),
        "spearman_rho_mean": _mean(rhos),
        "n_days_used": len(taus),
        "constant_score_days": constant_scores,
        "days_excluded_too_few_subjects": too_few,
        "days_excluded_constant_rates": constant_rates,
        "min_subjects": min_subjects,
        "population": "observed subjects of each trajectory-lesson",
    }


def expected_top_k_inclusion(scores: Mapping[str, float], k: int) -> dict[str, float]:
    """Probability that each subject lands in the top ``k`` under uniform random tie-breaking."""
    if k < 0:
        raise ValueError("k must be non-negative")
    groups: dict[float, list[str]] = defaultdict(list)
    for subject, score in scores.items():
        groups[score].append(subject)
    remaining = float(k)
    out: dict[str, float] = {}
    for score in sorted(groups, reverse=True):
        members = groups[score]
        share = min(1.0, remaining / len(members)) if remaining > 0 else 0.0
        for subject in members:
            out[subject] = share
        remaining = max(0.0, remaining - len(members))
    return out


def precision_recall_at_k(rows: Sequence[ScoredOutcome], *, k: int = DEFAULT_K) -> dict[str, Any]:
    """Expected Precision@K / Recall@K over the observed subjects of each lesson.

    Relevant = observed subject-day error rate > 0. Ties at the K boundary receive fractional
    credit equal to the expected value under uniformly random tie-breaking (never ID order).
    A lesson is evaluable when it has more than K observed subjects and both relevant and
    non-relevant subjects. This ranks only the observed subjects; it does not estimate the
    ranking quality over all eligible subjects.
    """
    precisions: list[float] = []
    recalls: list[float] = []
    hits_total, relevant_total, too_few, one_class = 0.0, 0, 0, 0
    for day in _days(rows):
        obs = day.observed_subjects
        relevant = {s.subject_id for s in obs if (s.rate or 0.0) > 0}
        if len(obs) <= k:
            too_few += 1
            continue
        if not relevant or len(relevant) == len(obs):
            one_class += 1
            continue
        inclusion = expected_top_k_inclusion({s.subject_id: s.score for s in obs}, k)
        hits = math.fsum(inclusion[s] for s in relevant)
        precisions.append(hits / k)
        recalls.append(hits / len(relevant))
        hits_total += hits
        relevant_total += len(relevant)
    n = len(precisions)
    return {
        "k": k,
        "precision_mean": _mean(precisions),
        "recall_mean": _mean(recalls),
        "precision_pooled": _ratio(hits_total, k * n),
        "recall_pooled": _ratio(hits_total, relevant_total),
        "n_days_used": n,
        "days_excluded_too_few_subjects": too_few,
        "days_excluded_one_class": one_class,
        "population": "observed subjects of each trajectory-lesson; relevant = rate > 0",
        "tie_rule": "expected value under uniform random tie-breaking at the K boundary",
        "limitation": "true ranking of all eligible subjects is not inferred",
    }


# --------------------------------------------------------------------------------------------
# Probabilistic metrics
# --------------------------------------------------------------------------------------------


def _probability_rows(rows: Sequence[ScoredOutcome]) -> list[tuple[float, int]] | str:
    """(p, y) over assessable rows, or a NOT_APPLICABLE reason string."""
    if not rows:
        return "no rows"
    has = {r.probability is not None for r in rows}
    if has == {False}:
        return "model emits no probabilities (ordinal or direct ranking)"
    if has != {True}:
        raise ValueError("model mixes probabilistic and non-probabilistic rows")
    pts = [(r.probability, r.y) for r in rows if r.y is not None and r.probability is not None]
    return pts if pts else "no assessable outcomes"


def log_loss_term(p: float, y: int, epsilon: float = LOG_LOSS_EPSILON) -> float:
    """``-y log q - (1-y) log(1-q)`` with ``q = clip(p, eps, 1-eps)``; ``p`` itself is kept."""
    q = min(1.0 - epsilon, max(epsilon, p))
    return -math.log(q) if y == 1 else -math.log1p(-q)


def calibration_table(
    points: Sequence[tuple[float, int]], n_bins: int = N_CALIBRATION_BINS
) -> list[dict[str, Any]]:
    """Equal-width bins, index ``min(floor(n_bins*p), n_bins-1)``; empty bins kept."""
    bins: list[list[tuple[float, int]]] = [[] for _ in range(n_bins)]
    for p, y in points:
        bins[min(int(math.floor(p * n_bins)), n_bins - 1)].append((p, y))
    return [
        {
            "bin": i,
            "lower": i / n_bins,
            "upper": (i + 1) / n_bins,
            "count": len(b),
            "mean_p": _mean([p for p, _ in b]),
            "observed_rate": _mean([float(y) for _, y in b]),
        }
        for i, b in enumerate(bins)
    ]


def probabilistic_metrics(
    rows: Sequence[ScoredOutcome],
    *,
    epsilon: float = LOG_LOSS_EPSILON,
    n_bins: int = N_CALIBRATION_BINS,
) -> dict[str, Any]:
    """Log loss (clipped at ``epsilon``), Brier (unclipped), calibration and ECE.

    Population: assessable exercise rows. Returns ``status = NOT_APPLICABLE`` with a reason when
    the model has no probabilities.
    """
    pts = _probability_rows(rows)
    if isinstance(pts, str):
        return {"status": NOT_APPLICABLE, "reason": pts}
    n = len(pts)
    table = calibration_table(pts, n_bins)
    ece = math.fsum(
        b["count"] / n * abs(b["mean_p"] - b["observed_rate"]) for b in table if b["count"]
    )
    return {
        "status": EVALUABLE,
        "n": n,
        "log_loss": math.fsum(log_loss_term(p, y, epsilon) for p, y in pts) / n,
        "log_loss_epsilon": epsilon,
        "n_clipped": sum(1 for p, _ in pts if p < epsilon or p > 1 - epsilon),
        "brier": math.fsum((p - y) ** 2 for p, y in pts) / n,
        "mean_predicted_probability": math.fsum(p for p, _ in pts) / n,
        "observed_prevalence": sum(y for _, y in pts) / n,
        "calibration": table,
        "ece": ece,
    }


# --------------------------------------------------------------------------------------------
# Score diagnostics
# --------------------------------------------------------------------------------------------


def value_share(day_scores: Sequence[ModelDayScores], value: float) -> float | None:
    """Share of all (lesson, eligible subject) scores exactly equal to ``value``."""
    scores = [s for d in day_scores for s in d.scores.values()]
    return _ratio(sum(1 for s in scores if s == value), len(scores))


def score_diagnostics(
    rows: Sequence[ScoredOutcome], day_scores: Sequence[ModelDayScores] = ()
) -> dict[str, Any]:
    """Tie and degeneracy diagnostics of one model.

    Pair-level figures use the comparable subject-day pairs of :func:`day_concordances`.
    Score-distribution figures use ``day_scores`` (all eligible subjects per lesson); the mode
    is the most frequent score, ties between candidate modes resolved by the smaller value
    (reporting only, never used for ranking).
    """
    model = single_model(rows)
    days = day_concordances(rows)
    pairs = sum(d.pairs for d in days)
    tied = sum(d.prediction_ties for d in days)
    out: dict[str, Any] = {
        "comparable_pairs": pairs,
        "tied_comparable_pairs": tied,
        "tied_pair_fraction": _ratio(tied, pairs),
    }
    if day_scores:
        if {d.model_key for d in day_scores} != {model}:
            raise ValueError("day_scores must belong to the same model as rows")
        distinct = [len(set(d.scores.values())) for d in day_scores]
        degenerate = sorted(
            (d.trajectory_id, d.lesson_index)
            for d in day_scores
            if len(d.scores) > 1 and len(set(d.scores.values())) == 1
        )
        counts = Counter(s for d in day_scores for s in d.scores.values())
        total = sum(counts.values())
        mode, mode_n = min(counts.items(), key=lambda kv: (-kv[1], kv[0]))
        out.update(
            {
                "model_days": len(day_scores),
                "subject_scores": total,
                "distinct_scores_per_model_day": {
                    "min": min(distinct),
                    "median": median(distinct),
                    "mean": math.fsum(distinct) / len(distinct),
                    "max": max(distinct),
                },
                "all_subject_degenerate_model_days": len(degenerate),
                "all_subject_degenerate_days": [f"{t}/{d:02d}" for t, d in degenerate],
                "mode_score": mode,
                "mode_score_share": mode_n / total,
            }
        )
    return out


# --------------------------------------------------------------------------------------------
# Aggregation
# --------------------------------------------------------------------------------------------


def aggregate_day_concordances(days: Sequence[DayConcordance]) -> dict[str, Any]:
    """Individual (per trajectory), equal-profile macro and pooled micro concordance.

    Micro = sum of credits / sum of comparable pairs over all trajectory-lessons. Macro = mean
    of trajectory values within each profile, then equal weight per profile. Each profile's
    effective contribution to micro (pairs, share of the micro denominator) is reported.
    """
    per_traj: dict[str, list[DayConcordance]] = defaultdict(list)
    for d in days:
        per_traj[d.trajectory_id].append(d)
    traj_rows = []
    for tid in sorted(per_traj):
        members = per_traj[tid]
        profiles = {m.profile_id for m in members}
        if len(profiles) != 1:
            raise ValueError(f"trajectory {tid} has more than one profile")
        traj_rows.append(
            TrajectoryConcordance(
                profiles.pop(),
                tid,
                math.fsum(m.credit for m in members),
                sum(m.pairs for m in members),
            )
        )
    base = aggregate_concordance(traj_rows)
    total_pairs = sum(r.pairs for r in traj_rows)
    contributions: dict[str, dict[str, Any]] = {}
    for profile in sorted({r.profile for r in traj_rows}):
        prow = [r for r in traj_rows if r.profile == profile]
        p_pairs = sum(r.pairs for r in prow)
        p_credit = math.fsum(r.credit for r in prow)
        contributions[profile] = {
            "trajectories": len(prow),
            "pairs": p_pairs,
            "credit": p_credit,
            "pooled_within_profile": _ratio(p_credit, p_pairs),
            "share_of_micro_pairs": _ratio(p_pairs, total_pairs),
        }
    return {
        **base,
        "credit": math.fsum(r.credit for r in traj_rows),
        "prediction_ties": sum(d.prediction_ties for d in days),
        "observed_ties": sum(d.observed_ties for d in days),
        "trajectory_days": len(days),
        "trajectory_days_without_pairs": sum(1 for d in days if d.pairs == 0),
        "profile_contributions": contributions,
    }


def aggregate_probabilistic(
    rows: Sequence[ScoredOutcome], *, epsilon: float = LOG_LOSS_EPSILON
) -> dict[str, Any]:
    """Individual, equal-profile macro and micro (per outcome) log loss and Brier."""
    pts = _probability_rows(rows)
    if isinstance(pts, str):
        return {"status": NOT_APPLICABLE, "reason": pts}
    per_traj: dict[str, list[tuple[float, int]]] = defaultdict(list)
    profile_of: dict[str, str] = {}
    for r in rows:
        if r.y is not None and r.probability is not None:
            per_traj[r.trajectory_id].append((r.probability, r.y))
            profile_of[r.trajectory_id] = r.profile_id
    individual: dict[str, dict[str, Any]] = {}
    for tid in sorted(per_traj):
        tp = per_traj[tid]
        individual[tid] = {
            "profile": profile_of[tid],
            "n": len(tp),
            "log_loss": math.fsum(log_loss_term(p, y, epsilon) for p, y in tp) / len(tp),
            "brier": math.fsum((p - y) ** 2 for p, y in tp) / len(tp),
        }
    profiles = sorted(set(profile_of.values()))
    profile_macro: dict[str, dict[str, float | None]] = {}
    contributions: dict[str, dict[str, Any]] = {}
    for prof in profiles:
        members = [v for v in individual.values() if v["profile"] == prof]
        profile_macro[prof] = {
            "log_loss": _mean([m["log_loss"] for m in members]),
            "brier": _mean([m["brier"] for m in members]),
        }
        n_prof = sum(m["n"] for m in members)
        contributions[prof] = {"outcomes": n_prof, "share_of_micro_outcomes": n_prof / len(pts)}
    macro_ll = [v["log_loss"] for v in profile_macro.values() if v["log_loss"] is not None]
    macro_br = [v["brier"] for v in profile_macro.values() if v["brier"] is not None]
    return {
        "status": EVALUABLE,
        "individual": individual,
        "profile_macro": profile_macro,
        "macro": {"log_loss": _mean(macro_ll), "brier": _mean(macro_br)},
        "micro": {
            "n": len(pts),
            "log_loss": math.fsum(log_loss_term(p, y, epsilon) for p, y in pts) / len(pts),
            "brier": math.fsum((p - y) ** 2 for p, y in pts) / len(pts),
        },
        "profile_contributions": contributions,
    }


# --------------------------------------------------------------------------------------------
# Longitudinal series
# --------------------------------------------------------------------------------------------


def target_depths_from_events(events: Sequence[HistoricalEvent]) -> dict[DepthKey, int]:
    """Prior assessable TARGET observations of each subject before each lesson.

    ``HistoricalEvent.day`` is the lesson index. For every lesson present in ``events`` and
    every subject targeted in it, the depth is the number of events with ``y is not None`` and
    that target subject in strictly earlier lessons of the same trajectory (co-tags and
    NOT_ASSESSABLE events never count).
    """
    by_traj: dict[str, list[HistoricalEvent]] = defaultdict(list)
    for e in events:
        by_traj[e.trajectory_id].append(e)
    out: dict[DepthKey, int] = {}
    for tid, evs in by_traj.items():
        counts: Counter[str] = Counter()
        for lesson in sorted({e.day for e in evs}):
            today = [e for e in evs if e.day == lesson]
            for subject in {e.target_subject for e in today}:
                out[(tid, lesson, subject)] = counts[subject]
            counts.update(e.target_subject for e in today if e.y is not None)
    return out


def depth_bucket(depth: int) -> str:
    for label, lo, hi in DEPTH_BUCKETS:
        if depth >= lo and (hi is None or depth <= hi):
            return label
    raise ValueError("depth must be non-negative")


def _split_pair_shares(
    days: Sequence[_Day], key: Callable[[_Day, str], str]
) -> dict[str, dict[str, float | None]]:
    """Each comparable pair gives half its weight and half its credit to each subject."""
    acc: dict[str, dict[str, float]] = defaultdict(lambda: {"pairs": 0.0, "credit": 0.0})
    for day in days:
        for hi, lo, credit in _comparable_pairs(day):
            for subject in (hi, lo):
                label = key(day, subject)
                acc[label]["pairs"] += 0.5
                acc[label]["credit"] += credit / 2.0
    return {
        label: {**v, "concordance": _ratio(v["credit"], v["pairs"])}
        for label, v in sorted(acc.items())
    }


def longitudinal_series(
    rows: Sequence[ScoredOutcome],
    *,
    depths: Mapping[DepthKey, int],
    split_after: int = 20,
    epsilon: float = LOG_LOSS_EPSILON,
) -> dict[str, Any]:
    """Daily and cumulative micro series, period split, historical depth and subjects.

    Series are keyed by ``lesson_index`` and pooled over trajectories (micro). Periods are
    ``lesson_index <= split_after`` versus later lessons. Depth buckets (0, 1-2, 3-5, 6+) and
    per-subject contributions split each comparable pair half to each of its two subjects
    (credit and weight); log loss / Brier by depth are per outcome. ``depths`` must cover every
    observed (trajectory, lesson, subject).
    """
    days = _days(rows)
    probabilistic = not isinstance(_probability_rows(rows), str)
    concs = {(d.trajectory_id, d.lesson_index): _day_concordance(d) for d in days}

    def prob_stats(selected: Sequence[ScoredOutcome]) -> dict[str, Any]:
        pts = [(r.probability, r.y) for r in selected if r.y is not None]
        pts_f = [(p, y) for p, y in pts if p is not None]
        if not probabilistic or not pts_f:
            return {"n": len(pts_f), "log_loss": None, "brier": None}
        return {
            "n": len(pts_f),
            "log_loss": math.fsum(log_loss_term(p, y, epsilon) for p, y in pts_f) / len(pts_f),
            "brier": math.fsum((p - y) ** 2 for p, y in pts_f) / len(pts_f),
        }

    def conc_stats(selected: Sequence[_Day]) -> dict[str, Any]:
        cs = [concs[(d.trajectory_id, d.lesson_index)] for d in selected]
        credit, pairs = math.fsum(c.credit for c in cs), sum(c.pairs for c in cs)
        return {"credit": credit, "pairs": pairs, "concordance": _ratio(credit, pairs)}

    lessons = sorted({d.lesson_index for d in days})
    daily: list[dict[str, Any]] = []
    for lesson in lessons:
        today = [d for d in days if d.lesson_index == lesson]
        upto = [d for d in days if d.lesson_index <= lesson]
        daily.append(
            {
                "lesson_index": lesson,
                "daily": {
                    **conc_stats(today),
                    **prob_stats([r for d in today for r in d.rows]),
                },
                "cumulative": {
                    **conc_stats(upto),
                    **prob_stats([r for d in upto for r in d.rows]),
                },
            }
        )
    periods: dict[str, dict[str, Any]] = {}
    for label, sel in (
        (f"lessons_1_{split_after}", [d for d in days if d.lesson_index <= split_after]),
        (f"lessons_gt_{split_after}", [d for d in days if d.lesson_index > split_after]),
    ):
        periods[label] = {**conc_stats(sel), **prob_stats([r for d in sel for r in d.rows])}

    def depth_of(day: _Day, subject: str) -> int:
        key = (day.trajectory_id, day.lesson_index, subject)
        if key not in depths:
            raise ValueError(f"missing historical depth for {key}")
        return depths[key]

    by_depth = _split_pair_shares(days, lambda d, s: depth_bucket(depth_of(d, s)))
    depth_out: dict[str, Any] = {}
    for label, _, _ in DEPTH_BUCKETS:
        in_bucket = [
            r for d in days for r in d.rows if depth_bucket(depth_of(d, r.subject_id)) == label
        ]
        conc = by_depth.get(label, {"pairs": 0.0, "credit": 0.0, "concordance": None})
        depth_out[label] = {
            "pair_weight": conc["pairs"],
            "credit": conc["credit"],
            "concordance": conc["concordance"],
            **prob_stats(in_bucket),
        }
    total_pairs = sum(c.pairs for c in concs.values())
    per_subject = _split_pair_shares(days, lambda d, s: s)
    for v in per_subject.values():
        weight = v["pairs"] or 0.0
        v["share_of_pairs"] = weight / total_pairs if total_pairs else 0.0
    return {
        "series_key": "lesson_index",
        "daily": daily,
        "periods": periods,
        "historical_depth": depth_out,
        "historical_depth_rule": (
            "prior assessable target observations of the subject in earlier lessons; each "
            "comparable pair split half to each subject's bucket"
        ),
        "per_subject": per_subject,
    }


# --------------------------------------------------------------------------------------------
# Convenience
# --------------------------------------------------------------------------------------------


def evaluate_model(
    rows: Sequence[ScoredOutcome],
    *,
    day_scores: Sequence[ModelDayScores] = (),
    depths: Mapping[DepthKey, int] | None = None,
    k: int = DEFAULT_K,
    epsilon: float = LOG_LOSS_EPSILON,
) -> dict[str, Any]:
    """Every metric of this module for one model's rows."""
    days = day_concordances(rows)
    out: dict[str, Any] = {
        "model_key": single_model(rows),
        "rules_version": SCIENTIFIC_RULES_VERSION,
        "concordance": aggregate_day_concordances(days),
        "auc_within_day": within_day_auc(rows),
        "rank_correlations": rank_correlations(rows),
        "at_k": precision_recall_at_k(rows, k=k),
        "probabilistic": probabilistic_metrics(rows, epsilon=epsilon),
        "probabilistic_aggregation": aggregate_probabilistic(rows, epsilon=epsilon),
        "score_diagnostics": score_diagnostics(rows, day_scores),
    }
    if depths is not None:
        out["longitudinal"] = longitudinal_series(rows, depths=depths, epsilon=epsilon)
    return out
