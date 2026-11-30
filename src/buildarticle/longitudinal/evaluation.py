"""W7 - scientific evaluation and statistical aggregation of the longitudinal pilot.

Pure functions over ``EvaluationAssociation`` (one per (model, observed exercise)),
``PredictionRecord`` and ``UsageRecord`` values. No I/O, no adapters, no simulator.

Conventions reused from the P investigation:

* Log Loss clips probabilities to ``[eps, 1 - eps]`` with ``eps = 1e-6`` *inside the metric only*;
  stored probabilities are never modified. Brier uses the unclipped probability.
* Continuity split ``<=20`` vs ``>20`` (simulated days).

Scientific rules (frozen by :func:`frozen_rules`):

* Probabilistic metrics only for models whose records carry ``PROBABILITY`` semantics.
* Ranking metrics for every model, using only the subjects observed on each day (the sampled
  ones). Unsampled subjects never receive outcomes; full rankings are never inferred.
* Not-assessable outcomes (``y is None``) are excluded from metric denominators but counted in
  coverage. Unevaluable days are counted by reason, never imputed.
* Two population views are always reported side by side: ``FULL_INTENDED`` (metric over the
  model's own scored observations, with coverage/failure counts against the full intended
  population) and ``COMMON_INTERSECTION`` (observations where every model has status ``OK``).
* With one trajectory per profile, intervals are DESCRIPTIVE_WITHIN_TRAJECTORY day-block
  bootstrap intervals, never inferential.
"""

from __future__ import annotations

import hashlib
import math
import random
from collections import defaultdict
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, fields
from itertools import combinations
from typing import Any

from buildarticle.longitudinal.contracts import (
    CONTRACT_VERSION,
    MODEL_KEYS,
    EvaluationAssociation,
    ModelKey,
    PredictionRecord,
    ScoreSemantics,
    UsageRecord,
    fingerprint,
)

# --------------------------------------------------------------------------------------------
# Frozen constants
# --------------------------------------------------------------------------------------------

RULE_SET_VERSION = "lp-eval-rules-v1"
LOG_LOSS_EPSILON = 1e-6
N_RELIABILITY_BINS = 10
DAY_WINDOWS: tuple[tuple[int, int], ...] = ((1, 10), (11, 20), (21, 30), (31, 40), (41, 50))
EARLY_LATE_CUT_DAY = 20
TOP_K: tuple[int, ...] = (1, 2)
MIN_SUBJECTS_SPEARMAN = 3
LOW_SUPPORT_N = 20
BOOTSTRAP_REPLICATES = 2000
BOOTSTRAP_SEED = 20261130
BOOTSTRAP_QUANTILES = (0.025, 0.975)
INTERVAL_KIND = "DESCRIPTIVE_WITHIN_TRAJECTORY"
VIEWS: tuple[str, ...] = ("FULL_INTENDED", "COMMON_INTERSECTION")
ALL = "ALL"
MISSING = "MISSING"
"""Pseudo-status of an intended observation for which a model has no association at all."""

# Unevaluability reasons (reported as counts, never imputed).
EVALUABLE = "EVALUABLE"
MODEL_NOT_OK = "MODEL_NOT_OK"
NO_ASSESSABLE_OUTCOMES = "NO_ASSESSABLE_OUTCOMES"
NO_PAIR_WITH_DIFFERENT_RATES = "NO_PAIR_WITH_DIFFERENT_RATES"
ONE_CLASS_ONLY = "ONE_CLASS_ONLY"
TOO_FEW_SUBJECTS = "TOO_FEW_SUBJECTS"
CONSTANT_RATES = "CONSTANT_RATES"
CONSTANT_RANKS = "CONSTANT_RANKS"


def frozen_rules() -> dict[str, Any]:
    """Complete metric/aggregation rule set (JSON-serializable) plus its fingerprint."""
    rules: dict[str, Any] = {
        "rule_set_version": RULE_SET_VERSION,
        "contract_version": CONTRACT_VERSION,
        "outcomes": {
            "y": "1 error, 0 correct, None not assessable",
            "not_assessable": "excluded from every metric denominator; counted in coverage",
            "duplicate_exercises_of_subject": (
                "the two exercises of a subject in a lesson share the pre-lesson prediction; "
                "each is an observation"
            ),
        },
        "probabilistic": {
            "eligible_models": "score_semantics == PROBABILITY (from PredictionRecords)",
            "log_loss": {
                "term": "-y*log(q) - (1-y)*log1p(-q), q = clip(p, eps, 1-eps)",
                "epsilon": LOG_LOSS_EPSILON,
                "clipping_scope": "inside the metric only; stored probabilities never clipped",
                "micro": "mean over scored exercise observations",
                "macro_by_subject": ("mean over (trajectory, subject) units of the unit mean term"),
                "macro_by_subject_day": (
                    "mean over (trajectory, subject, day) units of the unit mean term"
                ),
            },
            "brier": "mean (p - y)^2 with unclipped p",
            "reliability": {
                "bins": N_RELIABILITY_BINS,
                "binning": "equal width; index = min(floor(10*p), 9); last bin closed [0.9, 1]",
                "reported": "count, mean predicted, observed rate, gap per bin (empty bins kept)",
            },
            "ece": "sum_b (n_b / N) * |mean_p_b - observed_b| over non-empty bins",
            "mean_predicted_probability": "mean p over scored observations",
            "observed_prevalence": "mean y over the same scored observations",
        },
        "ranking": {
            "eligible_models": "all models (functional output ordered_subject_ids)",
            "observable_subjects": (
                "subjects sampled on the day with >=1 assessable exercise in the view; "
                "unsampled subjects are never assigned outcomes"
            ),
            "subject_day_rate": "mean y over that subject's assessable exercises that day",
            "model_rank": "rank_position (1 = highest risk) in the model's full ranking",
            "pairwise_concordance": {
                "pairs": "pairs of observable subjects of the same day with different rates",
                "credit": "1 if higher-rate subject ranks higher; 0.5 if equal rank; else 0",
                "per_day": "credit / pairs",
                "pooled": "sum credit / sum pairs over evaluable days of the scope",
                "macro": "mean of per-day concordance over evaluable days",
                "diagnostic": "pairs whose underlying model score is tied (decided by tie-break)",
            },
            "auc": {
                "score": "-rank_position",
                "definition": "Mann-Whitney with average ranks (ties = 0.5)",
                "pooling": "all scored exercises of one trajectory within the scope",
                "multi_trajectory_scope": "mean of per-trajectory AUCs (labelled)",
                "defined_when": "both classes present",
            },
            "precision_recall_at_k": {
                "k": list(TOP_K),
                "ordering": "observable subjects by (rank_position, subject_id)",
                "positive_subject": "observed subject-day rate > 0",
                "precision": "|top-k intersect positives| / k",
                "recall": "|top-k intersect positives| / |positives|",
                "evaluable_when": "n_observable > k and 0 < n_positive < n_observable",
                "pooled": "mean over evaluable days",
            },
            "spearman": {
                "definition": "Pearson on average ranks of (-rank_position, observed rate)",
                "evaluable_when": (
                    f"n_observable >= {MIN_SUBJECTS_SPEARMAN}, rates and ranks not constant"
                ),
                "pooled": "mean over evaluable days",
            },
            "unevaluable_reasons": [
                MODEL_NOT_OK,
                NO_ASSESSABLE_OUTCOMES,
                NO_PAIR_WITH_DIFFERENT_RATES,
                ONE_CLASS_ONLY,
                TOO_FEW_SUBJECTS,
                CONSTANT_RATES,
                CONSTANT_RANKS,
            ],
            "imputation": "never",
        },
        "support": {
            "minimum": "a value is reported whenever it is mathematically defined",
            "low_support_flag_n": LOW_SUPPORT_N,
            "low_support_flag": (
                "scored observations < n (probabilistic) or evaluable pairs < n (concordance)"
            ),
        },
        "population_views": {
            "FULL_INTENDED": (
                "intended population = union of (trajectory, event) over all associations; "
                "metric over the model's OK+assessable observations; coverage and failures "
                "(incl. MISSING associations) reported against the full intended population"
            ),
            "COMMON_INTERSECTION": "observations where every compared model has status OK",
            "both_reported": True,
        },
        "aggregation": {
            "per_day": "each simulated day",
            "cumulative": "days 1..d for each d",
            "windows": [list(w) for w in DAY_WINDOWS],
            "early_late": [f"<={EARLY_LATE_CUT_DAY}", f">{EARLY_LATE_CUT_DAY}"],
            "per_profile": "each profile and ALL profiles",
            "per_subject": "(profile, subject), whole trajectory; probabilistic + coverage only",
            "all": "every observation",
        },
        "uncertainty": {
            "inferential_intervals": False,
            "reason": "one trajectory per profile",
            "interval_kind": INTERVAL_KIND,
            "method": "day-block bootstrap within a trajectory (days resampled with replacement)",
            "replicates": BOOTSTRAP_REPLICATES,
            "seed": BOOTSTRAP_SEED,
            "per_series_seed": "int(sha256('<seed>|<series key>')[:16], 16)",
            "quantiles": list(BOOTSTRAP_QUANTILES),
            "quantile_method": "linear interpolation",
            "paired_deltas": "COMMON_INTERSECTION only, days resampled jointly",
        },
        "operations": {
            "source_per_day": "PredictionRecord.usage and latency_ms",
            "cost_best_available": "cost_usd_observed, else cost_usd_estimated, else UNKNOWN",
            "unknown_cost": "never invented; counted",
            "shared_costs": "ledger SHARED category reported separately, never allocated",
            "history_events": "count of intended observations with day < d (from associations)",
            "concurrency": (
                "IDEALIZED ratio sum(latency)/max(latency) per (trajectory, day); "
                "measured overlap unavailable in lp-contracts-v1"
            ),
        },
    }
    return {"rules": rules, "fingerprint": fingerprint(rules)}


# --------------------------------------------------------------------------------------------
# Parsing (pure: dict -> contract objects)
# --------------------------------------------------------------------------------------------


def association_from_dict(doc: Mapping[str, Any]) -> EvaluationAssociation:
    names = {f.name for f in fields(EvaluationAssociation)}
    if set(doc) != names:
        raise ValueError(f"association keys mismatch: {sorted(set(doc) ^ names)}")
    return EvaluationAssociation(**dict(doc))


def usage_from_dict(doc: Mapping[str, Any]) -> UsageRecord:
    names = {f.name for f in fields(UsageRecord)}
    unknown = set(doc) - names
    if unknown:
        raise ValueError(f"unknown UsageRecord keys: {sorted(unknown)}")
    data = dict(doc)
    data["phases_ms"] = dict(data.get("phases_ms") or {})
    return UsageRecord(**data)


def prediction_from_dict(doc: Mapping[str, Any]) -> PredictionRecord:
    """Accepts a bare ``PredictionRecord.document()`` or the W6 store row
    ``{"attempt": n, "record": {...}}`` (every attempt is a separate record)."""
    if "record" in doc and isinstance(doc["record"], Mapping):
        doc = doc["record"]
    names = {f.name for f in fields(PredictionRecord)}
    unknown = set(doc) - names
    if unknown:
        raise ValueError(f"unknown PredictionRecord keys: {sorted(unknown)}")
    data = dict(doc)
    data["eligible_subject_ids"] = tuple(data["eligible_subject_ids"])
    data["ordered_subject_ids"] = tuple(data["ordered_subject_ids"])
    data["raw_response_sha256"] = tuple(data.get("raw_response_sha256") or ())
    data["usage"] = usage_from_dict(data["usage"])
    for key in ("risk_by_subject", "raw_scores"):
        if data.get(key) is not None:
            data[key] = dict(data[key])
    return PredictionRecord(**data)


LEDGER_USAGE_OPS = ("settle", "usage")


def ledger_entry_from_dict(doc: Mapping[str, Any]) -> tuple[UsageRecord, dict[str, Any]] | None:
    """Usage carried by one ledger line, or ``None`` for non-usage lines.

    Accepts the W8 ledger rows (``op`` in ``settle``/``usage`` carry ``usage``; ``open``,
    ``reserve``, ``release``, ``refused`` carry none), ``{"usage": {...}, <metadata>}`` and flat
    ``UsageRecord`` documents.
    """
    if "op" in doc and doc["op"] not in LEDGER_USAGE_OPS:
        return None
    if "usage" in doc and isinstance(doc["usage"], Mapping):
        meta = {k: v for k, v in doc.items() if k != "usage"}
        return usage_from_dict(doc["usage"]), meta
    if "op" in doc:
        raise ValueError(f"ledger {doc['op']} line without usage")
    return usage_from_dict(doc), {}


# --------------------------------------------------------------------------------------------
# Small numeric helpers (deterministic, pure Python)
# --------------------------------------------------------------------------------------------


def _mean(values: Sequence[float]) -> float | None:
    return math.fsum(values) / len(values) if values else None


def _ratio(num: float, den: float) -> float | None:
    return num / den if den else None


def quantile(sorted_values: Sequence[float], q: float) -> float:
    """Linear-interpolation quantile of already sorted values (numpy default method)."""
    if not sorted_values:
        raise ValueError("empty sample")
    h = (len(sorted_values) - 1) * q
    lo = math.floor(h)
    hi = min(lo + 1, len(sorted_values) - 1)
    return sorted_values[lo] + (h - lo) * (sorted_values[hi] - sorted_values[lo])


def average_ranks(values: Sequence[float]) -> list[float]:
    """1-based ranks; ties receive the mean of their positions."""
    order = sorted(range(len(values)), key=lambda i: values[i])
    ranks = [0.0] * len(values)
    i = 0
    while i < len(order):
        j = i
        while j + 1 < len(order) and values[order[j + 1]] == values[order[i]]:
            j += 1
        avg = (i + j) / 2.0 + 1.0
        for idx in order[i : j + 1]:
            ranks[idx] = avg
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


def spearman(x: Sequence[float], y: Sequence[float]) -> float | None:
    if len(x) != len(y) or len(x) < 2:
        return None
    return _pearson(average_ranks(x), average_ranks(y))


# --------------------------------------------------------------------------------------------
# Probabilistic metrics
# --------------------------------------------------------------------------------------------


def log_loss_term(p: float, y: int, eps: float = LOG_LOSS_EPSILON) -> float:
    if y not in (0, 1):
        raise ValueError("log loss requires y in {0, 1}")
    q = min(max(p, eps), 1.0 - eps)
    return -math.log(q) if y == 1 else -math.log1p(-q)


def brier_term(p: float, y: int) -> float:
    return (p - y) ** 2


def reliability_bin_index(p: float, n_bins: int = N_RELIABILITY_BINS) -> int:
    if not 0.0 <= p <= 1.0:
        raise ValueError("probability outside [0, 1]")
    return min(math.floor(p * n_bins), n_bins - 1)


def reliability_bins(
    points: Sequence[tuple[float, int]], n_bins: int = N_RELIABILITY_BINS
) -> list[dict[str, Any]]:
    grouped: dict[int, list[tuple[float, int]]] = defaultdict(list)
    for p, y in points:
        grouped[reliability_bin_index(p, n_bins)].append((p, y))
    out = []
    for b in range(n_bins):
        members = grouped.get(b, [])
        mean_p = _mean([p for p, _ in members])
        obs = _mean([float(y) for _, y in members])
        out.append(
            {
                "bin": b,
                "lower": b / n_bins,
                "upper": (b + 1) / n_bins,
                "n": len(members),
                "mean_predicted": mean_p,
                "observed_rate": obs,
                "gap": None if mean_p is None or obs is None else mean_p - obs,
            }
        )
    return out


def expected_calibration_error(
    points: Sequence[tuple[float, int]], n_bins: int = N_RELIABILITY_BINS
) -> float | None:
    if not points:
        return None
    total = len(points)
    return math.fsum(
        (b["n"] / total) * abs(b["gap"]) for b in reliability_bins(points, n_bins) if b["n"]
    )


@dataclass(frozen=True, slots=True)
class ScoredPoint:
    p: float
    y: int
    subject_key: str
    subject_day_key: str


def probabilistic_metrics(
    points: Sequence[ScoredPoint], *, include_bins: bool = True
) -> dict[str, Any]:
    n = len(points)
    if n == 0:
        return {"status": "NO_SCORED_OBSERVATIONS", "n": 0}
    ll = [log_loss_term(pt.p, pt.y) for pt in points]
    by_subject: dict[str, list[float]] = defaultdict(list)
    by_subject_day: dict[str, list[float]] = defaultdict(list)
    for pt, term in zip(points, ll, strict=True):
        by_subject[pt.subject_key].append(term)
        by_subject_day[pt.subject_day_key].append(term)
    pairs = [(pt.p, pt.y) for pt in points]
    result: dict[str, Any] = {
        "status": EVALUABLE,
        "n": n,
        "low_support": n < LOW_SUPPORT_N,
        "micro_log_loss": math.fsum(ll) / n,
        "macro_log_loss_by_subject": _mean([math.fsum(v) / len(v) for v in by_subject.values()]),
        "n_subject_units": len(by_subject),
        "macro_log_loss_by_subject_day": _mean(
            [math.fsum(v) / len(v) for v in by_subject_day.values()]
        ),
        "n_subject_day_units": len(by_subject_day),
        "brier": math.fsum(brier_term(p, y) for p, y in pairs) / n,
        "ece": expected_calibration_error(pairs),
        "mean_predicted_probability": math.fsum(p for p, _ in pairs) / n,
        "observed_prevalence": math.fsum(float(y) for _, y in pairs) / n,
        "log_loss_sum": math.fsum(ll),
    }
    if include_bins:
        result["reliability"] = reliability_bins(pairs)
    return result


# --------------------------------------------------------------------------------------------
# Observations, population and views
# --------------------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Observation:
    """One model's view of one intended observation (status ``MISSING`` if absent)."""

    trajectory_id: str
    profile_id: str
    day: int
    event_id: str
    subject_id: str
    y: int | None
    model_key: str
    status: str
    risk: float | None
    raw_score: float | None
    rank_position: int | None


EventKey = tuple[str, str]
"""(trajectory_id, event_id)."""


@dataclass(frozen=True, slots=True)
class Population:
    models: tuple[str, ...]
    events: Mapping[EventKey, Observation]
    """Model-independent event info (model_key/status/scores blank)."""
    by_model: Mapping[str, Mapping[EventKey, Observation]]
    intersection: frozenset[EventKey]


def build_population(
    associations: Iterable[EvaluationAssociation], models: Sequence[str] = MODEL_KEYS
) -> Population:
    """Validate associations and build the intended population with MISSING placeholders."""
    model_set = tuple(models)
    events: dict[EventKey, Observation] = {}
    by_model: dict[str, dict[EventKey, Observation]] = {m: {} for m in model_set}
    shared: dict[tuple[str, str, int, str], tuple[str, float | None, int | None]] = {}
    for a in associations:
        if a.model_key not in by_model:
            raise ValueError(f"unexpected model {a.model_key!r}")
        if a.y not in (0, 1, None):
            raise ValueError("y must be 0, 1 or None")
        if a.prediction_status == "OK":
            if a.rank_position is None or not 1 <= a.rank_position <= a.n_ranked:
                raise ValueError(f"OK association without valid rank: {a.event_id}")
        elif a.rank_position is not None or a.risk is not None:
            raise ValueError(f"failed association carries scores: {a.event_id}")
        if a.risk is not None and not (math.isfinite(a.risk) and 0.0 <= a.risk <= 1.0):
            raise ValueError("risk outside [0, 1]")
        key = (a.trajectory_id, a.event_id)
        base = Observation(
            a.trajectory_id, a.profile_id, a.day, a.event_id, a.subject_id, a.y,
            "", "", None, None, None,
        )  # fmt: skip
        if key in events and events[key] != base:
            raise ValueError(f"associations disagree on event {key}")
        events[key] = base
        if key in by_model[a.model_key]:
            raise ValueError(f"duplicate association {a.model_key} {key}")
        same = (a.model_key, a.trajectory_id, a.day, a.subject_id)
        sig = (a.prediction_status, a.risk, a.rank_position)
        if same in shared and shared[same] != sig:
            raise ValueError(f"exercises of one subject-day disagree on the prediction: {same}")
        shared[same] = sig
        by_model[a.model_key][key] = Observation(
            a.trajectory_id, a.profile_id, a.day, a.event_id, a.subject_id, a.y,
            a.model_key, a.prediction_status, a.risk, a.raw_score, a.rank_position,
        )  # fmt: skip
    for m in model_set:
        for key, ev in events.items():
            if key not in by_model[m]:
                by_model[m][key] = Observation(
                    ev.trajectory_id, ev.profile_id, ev.day, ev.event_id, ev.subject_id, ev.y,
                    m, MISSING, None, None, None,
                )  # fmt: skip
    inter = frozenset(k for k in events if all(by_model[m][k].status == "OK" for m in model_set))
    return Population(model_set, events, by_model, inter)


def score_semantics_by_model(
    predictions: Iterable[PredictionRecord],
    population: Population,
) -> dict[str, ScoreSemantics]:
    """Semantics from OK PredictionRecords; fallback to association risks when absent."""
    seen: dict[str, set[str]] = defaultdict(set)
    any_seen: dict[str, set[str]] = defaultdict(set)
    for rec in predictions:
        any_seen[rec.model_key].add(rec.score_semantics)
        if rec.status == "OK":
            seen[rec.model_key].add(rec.score_semantics)
    out: dict[str, ScoreSemantics] = {}
    for m in population.models:
        values = seen.get(m) or any_seen.get(m)
        if values:
            if len(values) > 1:
                raise ValueError(f"mixed score semantics for {m}: {sorted(values)}")
            out[m] = values.pop()  # type: ignore[assignment]
        else:
            ok = [o for o in population.by_model[m].values() if o.status == "OK"]
            out[m] = "PROBABILITY" if ok and all(o.risk is not None for o in ok) else "ORDINAL"
        if out[m] == "PROBABILITY":
            for o in population.by_model[m].values():
                if o.status == "OK" and o.risk is None:
                    raise ValueError(f"probabilistic model {m} has an OK association w/o risk")
    return out


# --------------------------------------------------------------------------------------------
# Ranking metrics
# --------------------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class SubjectDay:
    subject_id: str
    rank_position: int
    observed_rate: float
    n_assessable: int
    n_errors: int
    score: float | None
    """Underlying model score (risk, else raw score) - diagnostic for tie-break pairs."""


def pairwise_concordance(subjects: Sequence[SubjectDay]) -> tuple[float, int, int]:
    """(credit, evaluable pairs, pairs whose underlying score is tied)."""
    credit, pairs, tied = 0.0, 0, 0
    for a, b in combinations(subjects, 2):
        if a.observed_rate == b.observed_rate:
            continue
        hi, lo = (a, b) if a.observed_rate > b.observed_rate else (b, a)
        pairs += 1
        if hi.rank_position == lo.rank_position:
            credit += 0.5
        elif hi.rank_position < lo.rank_position:
            credit += 1.0
        if hi.score is not None and hi.score == lo.score:
            tied += 1
    return credit, pairs, tied


def mann_whitney_auc(scores: Sequence[float], labels: Sequence[int]) -> float | None:
    """AUC of ``scores`` for ``labels == 1`` with ties = 0.5; None unless both classes."""
    n_pos = sum(1 for y in labels if y == 1)
    n_neg = len(labels) - n_pos
    if n_pos == 0 or n_neg == 0:
        return None
    ranks = average_ranks(scores)
    r_pos = math.fsum(r for r, y in zip(ranks, labels, strict=True) if y == 1)
    return (r_pos - n_pos * (n_pos + 1) / 2.0) / (n_pos * n_neg)


def precision_recall_at_k(
    subjects: Sequence[SubjectDay], k: int
) -> tuple[float | None, float | None, str]:
    n = len(subjects)
    positives = {s.subject_id for s in subjects if s.observed_rate > 0}
    if n <= k:
        return None, None, TOO_FEW_SUBJECTS
    if not positives or len(positives) == n:
        return None, None, ONE_CLASS_ONLY
    top = [s.subject_id for s in sorted(subjects, key=lambda s: (s.rank_position, s.subject_id))]
    hits = len(set(top[:k]) & positives)
    return hits / k, hits / len(positives), EVALUABLE


@dataclass(frozen=True, slots=True)
class DayRanking:
    trajectory_id: str
    day: int
    n_intended_subjects: int
    n_observable_subjects: int
    concordance_status: str
    concordance_credit: float
    concordance_pairs: int
    score_tied_pairs: int
    auc_points: tuple[tuple[float, int], ...]
    at_k: Mapping[int, tuple[float | None, float | None, str]]
    spearman: float | None
    spearman_status: str

    @property
    def concordance(self) -> float | None:
        return _ratio(self.concordance_credit, self.concordance_pairs)


def subject_days(observations: Sequence[Observation]) -> tuple[list[SubjectDay], bool]:
    """Observable subject-days of one (model, trajectory, day); returns (subjects, model_ok)."""
    ok = [o for o in observations if o.status == "OK"]
    grouped: dict[str, list[Observation]] = defaultdict(list)
    for o in ok:
        if o.y is not None:
            grouped[o.subject_id].append(o)
    out = []
    for sid in sorted(grouped):
        members = grouped[sid]
        rank = members[0].rank_position
        assert rank is not None
        ys = [o.y for o in members if o.y is not None]
        score = members[0].risk if members[0].risk is not None else members[0].raw_score
        out.append(SubjectDay(sid, rank, math.fsum(ys) / len(ys), len(ys), sum(ys), score))
    return out, bool(ok)


def day_ranking(observations: Sequence[Observation]) -> DayRanking:
    """All ranking metrics of one (model, trajectory, day) restricted to observed subjects."""
    keys = {(o.trajectory_id, o.day) for o in observations}
    if len(keys) != 1:
        raise ValueError("day_ranking expects observations of exactly one trajectory-day")
    ((tid, day),) = keys
    subjects, model_ok = subject_days(observations)
    n_intended = len({o.subject_id for o in observations})
    if not model_ok:
        status = MODEL_NOT_OK
        return DayRanking(
            tid, day, n_intended, 0, status, 0.0, 0, 0, (),
            {k: (None, None, status) for k in TOP_K}, None, status,
        )  # fmt: skip
    credit, pairs, tied = pairwise_concordance(subjects)
    if not subjects:
        c_status = NO_ASSESSABLE_OUTCOMES
    else:
        c_status = EVALUABLE if pairs else NO_PAIR_WITH_DIFFERENT_RATES
    points = tuple(
        (-float(o.rank_position), o.y)
        for o in observations
        if o.status == "OK" and o.y is not None and o.rank_position is not None
    )
    at_k = {k: precision_recall_at_k(subjects, k) for k in TOP_K}
    if not subjects:
        at_k = {k: (None, None, NO_ASSESSABLE_OUTCOMES) for k in TOP_K}
    rho: float | None = None
    if not subjects:
        s_status = NO_ASSESSABLE_OUTCOMES
    elif len(subjects) < MIN_SUBJECTS_SPEARMAN:
        s_status = TOO_FEW_SUBJECTS
    elif len({s.observed_rate for s in subjects}) == 1:
        s_status = CONSTANT_RATES
    elif len({s.rank_position for s in subjects}) == 1:
        s_status = CONSTANT_RANKS
    else:
        rho = spearman(
            [-float(s.rank_position) for s in subjects], [s.observed_rate for s in subjects]
        )
        s_status = EVALUABLE if rho is not None else CONSTANT_RATES
    return DayRanking(
        tid,
        day,
        n_intended,
        len(subjects),
        c_status,
        credit,
        pairs,
        tied,
        points,
        at_k,
        rho,
        s_status,
    )


def _count(statuses: Iterable[str]) -> dict[str, int]:
    out: dict[str, int] = defaultdict(int)
    for s in statuses:
        out[s] += 1
    return dict(sorted(out.items()))


def pool_rankings(days: Sequence[DayRanking]) -> dict[str, Any]:
    """Pool per-day ranking results of one scope (one model, one view)."""
    evaluable = [d for d in days if d.concordance_status == EVALUABLE]
    credit = math.fsum(d.concordance_credit for d in evaluable)
    pairs = sum(d.concordance_pairs for d in evaluable)
    by_traj: dict[str, list[tuple[float, int]]] = defaultdict(list)
    for d in days:
        by_traj[d.trajectory_id].extend(d.auc_points)
    auc_by_traj: dict[str, Any] = {}
    for tid in sorted(by_traj):
        pts = by_traj[tid]
        value = mann_whitney_auc([s for s, _ in pts], [y for _, y in pts])
        auc_by_traj[tid] = {
            "auc": value,
            "n_pos": sum(1 for _, y in pts if y == 1),
            "n_neg": sum(1 for _, y in pts if y == 0),
            "status": EVALUABLE if value is not None else ONE_CLASS_ONLY,
        }
    defined = [v["auc"] for v in auc_by_traj.values() if v["auc"] is not None]
    if len(auc_by_traj) <= 1:
        auc = defined[0] if defined else None
        auc_kind = "POOLED_WITHIN_TRAJECTORY"
    else:
        auc = _mean(defined)
        auc_kind = "MEAN_OF_TRAJECTORY_AUCS"
    at_k: dict[str, Any] = {}
    for k in TOP_K:
        ev = [d.at_k[k] for d in days if d.at_k[k][2] == EVALUABLE]
        at_k[str(k)] = {
            "precision": _mean([p for p, _, _ in ev if p is not None]),
            "recall": _mean([r for _, r, _ in ev if r is not None]),
            "days_evaluable": len(ev),
            "days_unevaluable": _count(d.at_k[k][2] for d in days if d.at_k[k][2] != EVALUABLE),
        }
    sp = [d.spearman for d in days if d.spearman_status == EVALUABLE and d.spearman is not None]
    return {
        "n_days": len(days),
        "n_days_model_ok": sum(1 for d in days if d.concordance_status != MODEL_NOT_OK),
        "concordance_pooled": _ratio(credit, pairs),
        "concordance_macro_days": _mean([d.concordance or 0.0 for d in evaluable]),
        "concordance_credit": credit,
        "concordance_pairs": pairs,
        "concordance_low_support": pairs < LOW_SUPPORT_N,
        "score_tied_pairs": sum(d.score_tied_pairs for d in evaluable),
        "concordance_days_evaluable": len(evaluable),
        "concordance_days_unevaluable": _count(
            d.concordance_status for d in days if d.concordance_status != EVALUABLE
        ),
        "auc": auc,
        "auc_kind": auc_kind,
        "auc_by_trajectory": auc_by_traj,
        "at_k": at_k,
        "spearman_mean": _mean(sp),
        "spearman_days_evaluable": len(sp),
        "spearman_days_unevaluable": _count(
            d.spearman_status for d in days if d.spearman_status != EVALUABLE
        ),
    }


# --------------------------------------------------------------------------------------------
# Coverage and cells
# --------------------------------------------------------------------------------------------


def coverage(observations: Sequence[Observation]) -> dict[str, Any]:
    n = len(observations)
    assessable = [o for o in observations if o.y is not None]
    scored = [o for o in assessable if o.status == "OK"]
    return {
        "n_intended": n,
        "n_assessable": len(assessable),
        "n_not_assessable": n - len(assessable),
        "n_scored": len(scored),
        "status_counts": _count(o.status for o in observations),
        "n_failed_or_missing": sum(1 for o in observations if o.status != "OK"),
        "coverage_scored_of_assessable": _ratio(len(scored), len(assessable)),
        "coverage_ok_of_intended": _ratio(sum(1 for o in observations if o.status == "OK"), n),
        "n_days": len({(o.trajectory_id, o.day) for o in observations}),
        "n_days_model_ok": len(
            {(o.trajectory_id, o.day) for o in observations if o.status == "OK"}
        ),
    }


def _scored_points(observations: Sequence[Observation]) -> list[ScoredPoint]:
    out = []
    for o in observations:
        if o.status == "OK" and o.y is not None:
            assert o.risk is not None
            out.append(
                ScoredPoint(
                    o.risk,
                    o.y,
                    f"{o.trajectory_id}|{o.subject_id}",
                    f"{o.trajectory_id}|{o.subject_id}|d{o.day:02d}",
                )
            )
    return out


def _by_day(observations: Sequence[Observation]) -> list[list[Observation]]:
    grouped: dict[tuple[str, int], list[Observation]] = defaultdict(list)
    for o in observations:
        grouped[(o.trajectory_id, o.day)].append(o)
    return [grouped[k] for k in sorted(grouped)]


def evaluate_cell(
    observations: Sequence[Observation],
    semantics: ScoreSemantics,
    *,
    ranking: bool = True,
    include_bins: bool = True,
) -> dict[str, Any]:
    cell: dict[str, Any] = {"coverage": coverage(observations)}
    if semantics == "PROBABILITY":
        cell["probabilistic"] = probabilistic_metrics(
            _scored_points(observations), include_bins=include_bins
        )
    else:
        cell["probabilistic"] = {"status": f"NOT_APPLICABLE_{semantics}_SEMANTICS"}
    if ranking:
        cell["ranking"] = pool_rankings([day_ranking(day) for day in _by_day(observations)])
    else:
        cell["ranking"] = {"status": "NOT_APPLICABLE_SUBJECT_SCOPE"}
    return cell


@dataclass(frozen=True, slots=True)
class Scope:
    profile: str
    time: str
    subject: str | None
    predicate: Callable[[Observation], bool]
    ranking: bool
    include_bins: bool

    def key(self) -> str:
        subject = f"|subject={self.subject}" if self.subject is not None else ""
        return f"profile={self.profile}|time={self.time}{subject}"


def build_scopes(population: Population) -> list[Scope]:
    profiles = sorted({e.profile_id for e in population.events.values()})
    days = sorted({e.day for e in population.events.values()})
    scopes: list[Scope] = []
    for prof in [ALL, *profiles]:

        def in_prof(o: Observation, prof: str = prof) -> bool:
            return prof == ALL or o.profile_id == prof

        def mk(time: str, lo: int, hi: int, bins: bool, prof: str = prof) -> Scope:
            def pred(o: Observation, lo: int = lo, hi: int = hi, prof: str = prof) -> bool:
                return (prof == ALL or o.profile_id == prof) and lo <= o.day <= hi

            return Scope(prof, time, None, pred, True, bins)

        scopes.append(Scope(prof, "all", None, in_prof, True, True))
        for lo, hi in DAY_WINDOWS:
            scopes.append(mk(f"window:{lo:02d}-{hi:02d}", lo, hi, True))
        scopes.append(mk(f"half:<={EARLY_LATE_CUT_DAY}", 1, EARLY_LATE_CUT_DAY, True))
        scopes.append(mk(f"half:>{EARLY_LATE_CUT_DAY}", EARLY_LATE_CUT_DAY + 1, 10**9, True))
        for d in days:
            scopes.append(mk(f"day:{d:02d}", d, d, False))
            scopes.append(mk(f"cum:{d:02d}", 1, d, False))
        if prof != ALL:
            subjects = sorted(
                {e.subject_id for e in population.events.values() if e.profile_id == prof}
            )
            for sid in subjects:

                def spred(o: Observation, prof: str = prof, sid: str = sid) -> bool:
                    return o.profile_id == prof and o.subject_id == sid

                scopes.append(Scope(prof, "all", sid, spred, False, False))
    return scopes


def view_keys(population: Population, view: str) -> frozenset[EventKey] | None:
    if view == "FULL_INTENDED":
        return None
    if view == "COMMON_INTERSECTION":
        return population.intersection
    raise ValueError(f"unknown view {view!r}")


def _view_obs(population: Population, model: str, view: str) -> list[Observation]:
    keys = view_keys(population, view)
    obs = population.by_model[model]
    selected = obs.items() if keys is None else ((k, obs[k]) for k in keys)
    return [
        o for _, o in sorted(selected, key=lambda kv: (kv[1].trajectory_id, kv[1].day, kv[0][1]))
    ]


# --------------------------------------------------------------------------------------------
# Bootstrap (descriptive, within trajectory)
# --------------------------------------------------------------------------------------------


def series_seed(key: str, base_seed: int = BOOTSTRAP_SEED) -> int:
    return int(hashlib.sha256(f"{base_seed}|{key}".encode()).hexdigest()[:16], 16)


DayStats = Mapping[str, float]


def day_block_bootstrap(
    day_stats: Sequence[DayStats],
    statistic: Callable[[Sequence[DayStats]], float | None],
    *,
    key: str,
    replicates: int = BOOTSTRAP_REPLICATES,
) -> dict[str, Any]:
    """Percentile interval from resampling days with replacement (DESCRIPTIVE only)."""
    seed = series_seed(key)
    out: dict[str, Any] = {
        "interval_kind": INTERVAL_KIND,
        "inferential": False,
        "series": key,
        "n_days": len(day_stats),
        "replicates": replicates,
        "seed": seed,
        "point": statistic(day_stats) if day_stats else None,
        "lower": None,
        "upper": None,
        "replicates_defined": 0,
    }
    if len(day_stats) < 2 or out["point"] is None:
        out["status"] = "NOT_COMPUTED_TOO_FEW_DAYS" if len(day_stats) < 2 else "UNDEFINED_POINT"
        return out
    rng = random.Random(seed)
    n = len(day_stats)
    values: list[float] = []
    for _ in range(replicates):
        sample = [day_stats[rng.randrange(n)] for _ in range(n)]
        v = statistic(sample)
        if v is not None:
            values.append(v)
    values.sort()
    out["replicates_defined"] = len(values)
    if values:
        out["lower"] = quantile(values, BOOTSTRAP_QUANTILES[0])
        out["upper"] = quantile(values, BOOTSTRAP_QUANTILES[1])
    out["status"] = EVALUABLE if values else "UNDEFINED"
    return out


def _sum_ratio(num: str, den: str) -> Callable[[Sequence[DayStats]], float | None]:
    def stat(rows: Sequence[DayStats]) -> float | None:
        return _ratio(math.fsum(r[num] for r in rows), math.fsum(r[den] for r in rows))

    return stat


def _delta(
    num_a: str, den_a: str, num_b: str, den_b: str
) -> Callable[[Sequence[DayStats]], float | None]:
    def stat(rows: Sequence[DayStats]) -> float | None:
        a = _sum_ratio(num_a, den_a)(rows)
        b = _sum_ratio(num_b, den_b)(rows)
        return None if a is None or b is None else a - b

    return stat


def per_day_stats(
    observations: Sequence[Observation], semantics: ScoreSemantics
) -> dict[tuple[str, int], dict[str, float]]:
    out: dict[tuple[str, int], dict[str, float]] = {}
    for day_obs in _by_day(observations):
        dr = day_ranking(day_obs)
        pts = _scored_points(day_obs) if semantics == "PROBABILITY" else []
        out[(dr.trajectory_id, dr.day)] = {
            "ll_sum": math.fsum(log_loss_term(p.p, p.y) for p in pts),
            "brier_sum": math.fsum(brier_term(p.p, p.y) for p in pts),
            "n_scored": float(len(pts)),
            "conc_credit": dr.concordance_credit if dr.concordance_status == EVALUABLE else 0.0,
            "conc_pairs": float(dr.concordance_pairs if dr.concordance_status == EVALUABLE else 0),
        }
    return out


def bootstrap_summaries(
    population: Population, semantics: Mapping[str, ScoreSemantics]
) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    trajectories = sorted({e.trajectory_id for e in population.events.values()})
    for view in VIEWS:
        stats = {
            m: per_day_stats(_view_obs(population, m, view), semantics[m])
            for m in population.models
        }
        for tid in trajectories:
            for m in population.models:
                rows = [v for (t, _), v in sorted(stats[m].items()) if t == tid]
                metrics = [("concordance_pooled", _sum_ratio("conc_credit", "conc_pairs"))]
                if semantics[m] == "PROBABILITY":
                    metrics += [
                        ("micro_log_loss", _sum_ratio("ll_sum", "n_scored")),
                        ("brier", _sum_ratio("brier_sum", "n_scored")),
                    ]
                for name, fn in metrics:
                    key = f"{view}|{tid}|{m}|{name}"
                    out.append(
                        {"view": view, "trajectory_id": tid, "model": m, "metric": name}
                        | day_block_bootstrap(rows, fn, key=key)
                    )
            if view != "COMMON_INTERSECTION":
                continue
            for a, b in combinations(population.models, 2):
                days = sorted(set(stats[a]) & set(stats[b]))
                joint = [
                    {f"a_{k}": v for k, v in stats[a][d].items()}
                    | {f"b_{k}": v for k, v in stats[b][d].items()}
                    for d in days
                    if d[0] == tid
                ]
                metrics = [
                    (
                        "delta_concordance_pooled",
                        _delta("a_conc_credit", "a_conc_pairs", "b_conc_credit", "b_conc_pairs"),
                    )
                ]
                if semantics[a] == semantics[b] == "PROBABILITY":
                    metrics.append(
                        (
                            "delta_micro_log_loss",
                            _delta("a_ll_sum", "a_n_scored", "b_ll_sum", "b_n_scored"),
                        )
                    )
                for name, fn in metrics:
                    key = f"{view}|{tid}|{a}-{b}|{name}"
                    out.append(
                        {"view": view, "trajectory_id": tid, "model": f"{a}-{b}", "metric": name}
                        | day_block_bootstrap(joint, fn, key=key)
                    )
    return out


# --------------------------------------------------------------------------------------------
# Model-independent descriptive views
# --------------------------------------------------------------------------------------------


def outcome_progression(population: Population) -> list[dict[str, Any]]:
    grouped: dict[tuple[str, str, int], list[Observation]] = defaultdict(list)
    for e in population.events.values():
        grouped[(e.profile_id, e.trajectory_id, e.day)].append(e)
    rows: list[dict[str, Any]] = []
    cum: dict[str, list[int]] = defaultdict(lambda: [0, 0])
    for prof, tid, day in sorted(grouped):
        evs = grouped[(prof, tid, day)]
        ys = [e.y for e in evs if e.y is not None]
        cum[tid][0] += sum(ys)
        cum[tid][1] += len(ys)
        rows.append(
            {
                "profile_id": prof,
                "trajectory_id": tid,
                "day": day,
                "n_exercises": len(evs),
                "n_assessable": len(ys),
                "n_not_assessable": len(evs) - len(ys),
                "n_errors": sum(ys),
                "error_rate": _ratio(sum(ys), len(ys)),
                "cumulative_error_rate": _ratio(cum[tid][0], cum[tid][1]),
                "n_subjects_sampled": len({e.subject_id for e in evs}),
            }
        )
    return rows


def subject_exposure(population: Population) -> list[dict[str, Any]]:
    grouped: dict[tuple[str, str, str], list[Observation]] = defaultdict(list)
    for e in population.events.values():
        grouped[(e.profile_id, e.trajectory_id, e.subject_id)].append(e)
    rows = []
    for prof, tid, sid in sorted(grouped):
        evs = grouped[(prof, tid, sid)]
        ys = [e.y for e in evs if e.y is not None]
        days = sorted({e.day for e in evs})
        rows.append(
            {
                "profile_id": prof,
                "trajectory_id": tid,
                "subject_id": sid,
                "n_days_sampled": len(days),
                "first_day": days[0],
                "last_day": days[-1],
                "n_exercises": len(evs),
                "n_assessable": len(ys),
                "n_errors": sum(ys),
                "error_rate": _ratio(sum(ys), len(ys)),
            }
        )
    return rows


def history_events_by_day(population: Population) -> dict[tuple[str, int], int]:
    """Number of intended observations strictly before day ``d`` per trajectory."""
    per_day: dict[tuple[str, int], int] = defaultdict(int)
    for e in population.events.values():
        per_day[(e.trajectory_id, e.day)] += 1
    out: dict[tuple[str, int], int] = {}
    for tid in sorted({t for t, _ in per_day}):
        running = 0
        for day in sorted(d for t, d in per_day if t == tid):
            out[(tid, day)] = running
            running += per_day[(tid, day)]
    return out


# --------------------------------------------------------------------------------------------
# Operations: cost, latency, context, concurrency
# --------------------------------------------------------------------------------------------


def _profile_of(trajectory: str, known: Mapping[str, str]) -> str:
    if trajectory in known:
        return known[trajectory]
    parts = trajectory.split("-")
    return parts[1] if len(parts) == 3 and parts[0] == "lp1" else "UNKNOWN"


def _sum_known(values: Iterable[float | int | None]) -> tuple[float | None, int]:
    vals = list(values)
    known = [float(v) for v in vals if v is not None]
    return (math.fsum(known) if known else None), len(vals) - len(known)


def operations_views(
    predictions: Sequence[PredictionRecord],
    population: Population,
    ledger: Sequence[UsageRecord] = (),
) -> dict[str, Any]:
    profiles = {e.trajectory_id: e.profile_id for e in population.events.values()}
    history = history_events_by_day(population)
    grouped: dict[tuple[str, str, int], list[PredictionRecord]] = defaultdict(list)
    for rec in predictions:
        grouped[(rec.model_key, rec.trajectory_id, rec.day)].append(rec)
    rows: list[dict[str, Any]] = []
    cum: dict[tuple[str, str], dict[str, Any]] = {}
    for model, tid, day in sorted(grouped):
        recs = grouped[(model, tid, day)]
        obs_cost, obs_unknown = _sum_known(r.usage.cost_usd_observed for r in recs)
        est_cost, est_unknown = _sum_known(r.usage.cost_usd_estimated for r in recs)
        best = [
            r.usage.cost_usd_observed
            if r.usage.cost_usd_observed is not None
            else r.usage.cost_usd_estimated
            for r in recs
        ]
        best_cost, best_unknown = _sum_known(best)
        if all(r.usage.cost_usd_observed is not None for r in recs):
            source = "OBSERVED"
        elif best_unknown == 0:
            source = "ESTIMATED" if obs_unknown == len(recs) else "MIXED"
        else:
            source = "UNKNOWN" if best_unknown == len(recs) else "PARTIAL"
        c = cum.setdefault((model, tid), {"best": 0.0, "unknown": 0, "observed": 0.0})
        c["best"] += best_cost or 0.0
        c["unknown"] += best_unknown
        c["observed"] += obs_cost or 0.0
        in_tok, _ = _sum_known(r.usage.input_tokens for r in recs)
        out_tok, _ = _sum_known(r.usage.output_tokens for r in recs)
        wall, _ = _sum_known(r.usage.wall_ms for r in recs)
        cpu, _ = _sum_known(r.usage.cpu_ms for r in recs)
        mem = [r.usage.peak_memory_bytes for r in recs if r.usage.peak_memory_bytes is not None]
        rows.append(
            {
                "model": model,
                "trajectory_id": tid,
                "profile_id": _profile_of(tid, profiles),
                "day": day,
                "n_records": len(recs),
                "statuses": "+".join(sorted({r.status for r in recs})),
                "score_semantics": recs[0].score_semantics,
                "latency_ms": math.fsum(r.latency_ms for r in recs),
                "requests": sum(r.usage.requests for r in recs),
                "retries": sum(r.usage.retries for r in recs),
                "input_tokens": in_tok,
                "output_tokens": out_tok,
                "cost_usd_observed": obs_cost,
                "cost_usd_estimated": est_cost,
                "cost_usd_best": best_cost,
                "cost_source": source,
                "cost_basis": "|".join(sorted({r.usage.cost_basis for r in recs})),
                "cumulative_cost_usd_best": c["best"],
                "cumulative_cost_usd_observed": c["observed"],
                "cumulative_unknown_cost_records": c["unknown"],
                "wall_ms": wall,
                "cpu_ms": cpu,
                "peak_memory_bytes": max(mem) if mem else None,
                "history_events": history.get((tid, day)),
            }
        )
    lat: dict[tuple[str, int], dict[str, float]] = defaultdict(dict)
    for r in rows:
        lat[(r["trajectory_id"], r["day"])][r["model"]] = r["latency_ms"]
    concurrency = []
    for (tid, day), by_model in sorted(lat.items()):
        total, peak = math.fsum(by_model.values()), max(by_model.values())
        concurrency.append(
            {
                "trajectory_id": tid,
                "profile_id": _profile_of(tid, profiles),
                "day": day,
                "n_models": len(by_model),
                "sum_latency_ms": total,
                "max_latency_ms": peak,
                "idealized_concurrency_ratio": _ratio(total, peak),
                "kind": "IDEALIZED_SUM_OVER_MAX",
            }
        )
    ledger_rows: dict[tuple[str, str], dict[str, Any]] = {}
    for u in ledger:
        row = ledger_rows.setdefault(
            (u.component, u.category),
            {"component": u.component, "category": u.category, "_u": []},
        )
        row["_u"].append(u)
    ledger_summary = []
    for key in sorted(ledger_rows):
        us: list[UsageRecord] = ledger_rows[key].pop("_u")
        obs_cost, obs_unknown = _sum_known(u.cost_usd_observed for u in us)
        est_cost, _ = _sum_known(u.cost_usd_estimated for u in us)
        ledger_summary.append(
            ledger_rows[key]
            | {
                "n_entries": len(us),
                "requests": sum(u.requests for u in us),
                "primitive_evaluations": sum(u.primitive_evaluations for u in us),
                "input_tokens": _sum_known(u.input_tokens for u in us)[0],
                "output_tokens": _sum_known(u.output_tokens for u in us)[0],
                "cost_usd_observed": obs_cost,
                "cost_usd_estimated": est_cost,
                "n_cost_unobserved": obs_unknown,
                "wall_ms": _sum_known(u.wall_ms for u in us)[0],
            }
        )
    return {"per_day": rows, "concurrency": concurrency, "ledger_summary": ledger_summary}


# --------------------------------------------------------------------------------------------
# Top level
# --------------------------------------------------------------------------------------------


def evaluate(
    associations: Iterable[EvaluationAssociation],
    predictions: Sequence[PredictionRecord] = (),
    ledger: Sequence[UsageRecord] = (),
    *,
    models: Sequence[ModelKey | str] = MODEL_KEYS,
    bootstrap: bool = True,
) -> dict[str, Any]:
    """Full evaluation document (JSON-serializable)."""
    population = build_population(associations, models)
    semantics = score_semantics_by_model(predictions, population)
    cells: list[dict[str, Any]] = []
    obs_cache = {(m, v): _view_obs(population, m, v) for m in population.models for v in VIEWS}
    for scope in build_scopes(population):
        for view in VIEWS:
            for m in population.models:
                obs = [o for o in obs_cache[(m, view)] if scope.predicate(o)]
                if not obs and view == "COMMON_INTERSECTION":
                    cell: dict[str, Any] = {
                        "coverage": coverage(obs),
                        "probabilistic": {"status": "EMPTY_SCOPE"},
                        "ranking": {"status": "EMPTY_SCOPE"},
                    }
                else:
                    cell = evaluate_cell(
                        obs, semantics[m], ranking=scope.ranking, include_bins=scope.include_bins
                    )
                cells.append(
                    {
                        "scope": scope.key(),
                        "profile": scope.profile,
                        "time": scope.time,
                        "subject": scope.subject,
                        "view": view,
                        "model": m,
                        "score_semantics": semantics[m],
                    }
                    | cell
                )
    ops = operations_views(predictions, population, ledger)
    rules = frozen_rules()
    return {
        "rule_set": rules["rules"]["rule_set_version"],
        "rules_fingerprint": rules["fingerprint"],
        "models": {m: {"score_semantics": semantics[m]} for m in population.models},
        "population": {
            "n_intended_observations": len(population.events),
            "n_common_intersection": len(population.intersection),
            "trajectories": sorted({e.trajectory_id for e in population.events.values()}),
            "profiles": sorted({e.profile_id for e in population.events.values()}),
            "days": sorted({e.day for e in population.events.values()}),
        },
        "cells": cells,
        "bootstrap": bootstrap_summaries(population, semantics) if bootstrap else [],
        "outcome_progression": outcome_progression(population),
        "subject_exposure": subject_exposure(population),
        "operations": ops,
        "performance_cost": performance_cost_table(cells, ops["per_day"]),
    }


def find_cell(
    cells: Sequence[Mapping[str, Any]],
    *,
    model: str,
    view: str,
    profile: str = ALL,
    time: str = "all",
    subject: str | None = None,
) -> Mapping[str, Any] | None:
    for c in cells:
        if (
            c["model"] == model
            and c["view"] == view
            and c["profile"] == profile
            and c["time"] == time
            and c["subject"] == subject
        ):
            return c
    return None


def performance_cost_table(
    cells: Sequence[Mapping[str, Any]], ops_rows: Sequence[Mapping[str, Any]]
) -> list[dict[str, Any]]:
    rows = []
    for c in cells:
        if c["time"] != "all" or c["subject"] is not None:
            continue
        mine = [
            r
            for r in ops_rows
            if r["model"] == c["model"] and (c["profile"] == ALL or r["profile_id"] == c["profile"])
        ]
        cost, unknown = _sum_known(r["cost_usd_best"] for r in mine)
        latencies = [float(r["latency_ms"]) for r in mine]
        prob = c["probabilistic"]
        rank = c["ranking"]
        rows.append(
            {
                "model": c["model"],
                "profile": c["profile"],
                "view": c["view"],
                "score_semantics": c["score_semantics"],
                "n_scored": c["coverage"]["n_scored"],
                "coverage_scored_of_assessable": c["coverage"]["coverage_scored_of_assessable"],
                "n_failed_or_missing": c["coverage"]["n_failed_or_missing"],
                "micro_log_loss": prob.get("micro_log_loss"),
                "brier": prob.get("brier"),
                "ece": prob.get("ece"),
                "concordance_pooled": rank.get("concordance_pooled"),
                "auc": rank.get("auc"),
                "precision_at_1": (rank.get("at_k") or {}).get("1", {}).get("precision"),
                "spearman_mean": rank.get("spearman_mean"),
                "n_prediction_records": len(mine),
                "total_cost_usd_best": cost,
                "n_days_cost_unknown": unknown,
                "mean_latency_ms": _mean(latencies),
                "total_latency_ms": math.fsum(latencies) if latencies else None,
            }
        )
    return rows
