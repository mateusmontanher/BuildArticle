"""LP-R development primitives; choices here are candidates until the V2 freeze.

These pure functions do not change LP1 evaluation or read trajectories from disk.
Scores passed to concordance must increase with predicted error risk. An emitted
strict ranking can be represented by negative rank positions, never by an ID tie-break.
"""

from __future__ import annotations

import math
from collections import defaultdict
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from itertools import combinations

from buildarticle.longitudinal.contracts import HistoricalEvent


@dataclass(frozen=True, slots=True)
class Concordance:
    credit: float
    pairs: int
    prediction_ties: int
    observed_ties: int

    @property
    def value(self) -> float | None:
        return self.credit / self.pairs if self.pairs else None


def emitted_ranking_scores(ranking: Sequence[str], eligible: Sequence[str]) -> dict[str, float]:
    """Convert an explicitly emitted strict permutation to risk-oriented ordinal scores."""
    if len(set(eligible)) != len(eligible) or len(ranking) != len(eligible):
        raise ValueError("ranking must be a complete permutation of unique eligible subjects")
    if len(set(ranking)) != len(ranking) or set(ranking) != set(eligible):
        raise ValueError("ranking must be a complete permutation of unique eligible subjects")
    return {subject: -float(index) for index, subject in enumerate(ranking)}


def concordance(
    outcomes: Mapping[str, Sequence[int | None]], scores: Mapping[str, float]
) -> Concordance:
    """Compare subject-day error rates; exclude observed ties, award prediction ties 0.5.

    Scores are required for every assessable subject, and must be finite. Subjects with
    only missing outcomes are excluded. A subject must occur only once in each mapping.
    """
    rates: dict[str, float] = {}
    for subject, values in outcomes.items():
        if any(y is not None and (type(y) is not int or y not in (0, 1)) for y in values):
            raise ValueError("outcomes must be 0, 1, or None")
        observed = [y for y in values if y is not None]
        if observed:
            if subject not in scores or not math.isfinite(scores[subject]):
                raise ValueError(f"missing or non-finite score for {subject}")
            rates[subject] = sum(observed) / len(observed)
    credit, pairs, pred_ties, obs_ties = 0.0, 0, 0, 0
    for a, b in combinations(sorted(rates), 2):
        if rates[a] == rates[b]:
            obs_ties += 1
            continue
        pairs += 1
        high, low = (a, b) if rates[a] > rates[b] else (b, a)
        if scores[high] == scores[low]:
            credit += 0.5
            pred_ties += 1
        elif scores[high] > scores[low]:
            credit += 1.0
    return Concordance(credit, pairs, pred_ties, obs_ties)


@dataclass(frozen=True, slots=True)
class Baselines:
    null: Mapping[str, float]
    prevalence: Mapping[str, float]
    frequency: Mapping[str, float]
    alpha: Mapping[str, float]


def prequential_baselines(
    events: Sequence[HistoricalEvent],
    subjects: Sequence[str],
    *,
    trajectory_id: str,
    prediction_t_seconds: int,
    prediction_lesson_index: int,
    prior: float,
    frequency_strength: float,
    alpha_strength: float = 10.0,
) -> Baselines:
    """Predict from one strictly prior, target-only prefix.

    Laplace prevalence is (errors+1)/(n+2); frequency shrinks each subject's
    errors towards that prevalence; alpha shrinks towards the frozen P prior.
    Strengths and prior must be recorded in the experimental freeze. Rejecting
    non-prefix input is intentional: silently filtering it hides causal leakage.
    """
    if len(set(subjects)) != len(subjects):
        raise ValueError("subjects must be unique")
    if not math.isfinite(prior) or not 0 <= prior <= 1:
        raise ValueError("prior must be a finite probability")
    if not all(math.isfinite(x) and x > 0 for x in (frequency_strength, alpha_strength)):
        raise ValueError("strengths must be positive and finite")
    counts: dict[str, list[int]] = defaultdict(lambda: [0, 0])
    n, errors = 0, 0
    seen_ids: set[str] = set()
    for event in events:
        if event.event_id in seen_ids:
            raise ValueError("duplicate historical event ID")
        seen_ids.add(event.event_id)
        if (
            event.trajectory_id != trajectory_id
            or event.t_seconds >= prediction_t_seconds
            or event.day >= prediction_lesson_index
        ):
            raise ValueError("event outside the trajectory's pre-lesson prefix")
        if event.y is None:
            continue
        if type(event.y) is not int or event.y not in (0, 1):
            raise ValueError("invalid outcome")
        n += 1
        errors += event.y
        counts[event.target_subject][0] += 1
        counts[event.target_subject][1] += event.y
    prevalence = (errors + 1) / (n + 2)
    null = dict.fromkeys(subjects, 0.0)
    current = dict.fromkeys(subjects, prevalence)
    frequency = {
        s: (counts[s][1] + frequency_strength * prevalence) / (counts[s][0] + frequency_strength)
        for s in subjects
    }
    alpha = {
        s: (counts[s][1] + alpha_strength * prior) / (counts[s][0] + alpha_strength)
        for s in subjects
    }
    return Baselines(null, current, frequency, alpha)


@dataclass(frozen=True, slots=True)
class TrajectoryConcordance:
    profile: str
    trajectory: str
    credit: float
    pairs: int


def aggregate_concordance(rows: Sequence[TrajectoryConcordance]) -> dict[str, object]:
    """Return individual, equal-profile macro and pooled-pair micro estimates.

    Unsupported trajectories are retained with value None and excluded from macro;
    a profile with no supported trajectory is excluded and explicitly reported.
    """
    seen: set[str] = set()
    profiles: dict[str, list[float]] = defaultdict(list)
    individuals: dict[str, float | None] = {}
    for row in rows:
        if (
            not row.trajectory
            or not row.profile
            or row.trajectory in seen
            or row.pairs < 0
            or not math.isfinite(row.credit)
            or not 0 <= row.credit <= row.pairs
        ):
            raise ValueError("invalid or duplicate trajectory aggregate")
        seen.add(row.trajectory)
        profiles[row.profile]  # retain unsupported profiles
        value = row.credit / row.pairs if row.pairs else None
        individuals[row.trajectory] = value
        if value is not None:
            profiles[row.profile].append(value)
    profile_means = {p: sum(v) / len(v) if v else None for p, v in profiles.items()}
    supported = [v for v in profile_means.values() if v is not None]
    pairs = sum(row.pairs for row in rows)
    return {
        "individual": individuals,
        "profile_macro": profile_means,
        "macro": sum(supported) / len(supported) if supported else None,
        "micro": math.fsum(row.credit for row in rows) / pairs if pairs else None,
        "pairs": pairs,
        "unsupported_profiles": sorted(p for p, values in profiles.items() if not values),
    }
