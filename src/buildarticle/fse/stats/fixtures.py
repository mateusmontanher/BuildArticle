"""Synthetic FSE-shaped studies for validating the statistics package.

These fixtures are NOT FSE data and carry no scientific meaning. They exist so that the pipeline can
be
exercised end to end (joins, milestones, aggregation, bootstrap, Holm, C4, economics) before any
real
trajectory exists. Seeds follow :func:`buildarticle.fse.contracts.derive_seed`: agendas and
irregular
calendars are shared within a replica, and outcome draws are separated by profile and calendar.
"""

from __future__ import annotations

import random
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Final

from buildarticle.fse import contracts as c
from buildarticle.fse.stats.records import OutcomeRecord, PredictionRecord

SUBJECT_POOL: Final[int] = c.SUBJECT_POOL_SIZE
DEFAULT_MODELS: Final[tuple[str, ...]] = ("P_FULL", "B2", "DEEPSEEK_PROB", "JEV_V2_1")
PROBABILISTIC: Final[frozenset[str]] = frozenset({"P_FULL", "B2", "DEEPSEEK_PROB"})
_BASE_RATE: Final[Mapping[str, float]] = {"A": 0.25, "D": 0.35, "E": 0.30}


@dataclass(frozen=True, slots=True)
class SyntheticStudy:
    trajectory_ids: tuple[str, ...]
    lessons: Mapping[str, tuple[tuple[int, int], ...]]
    """trajectory_id -> ((lesson_index, elapsed_day), ...) in lesson order."""
    predictions: tuple[PredictionRecord, ...]
    outcomes: tuple[OutcomeRecord, ...]


def subject_id(index: int) -> str:
    return f"S{index:02d}"


def lesson_days(replica: int, calendar: str, n_lessons: int) -> list[int]:
    """Elapsed days d_1..d_n. Daily: d_k = k. Irregular: gaps drawn from the frozen gap law."""
    if calendar == "daily":
        return list(range(1, n_lessons + 1))
    rng = random.Random(c.derive_seed("calendar_irregular", replica=replica))
    gaps = sorted(c.IRREGULAR_GAP_WEIGHTS.items())
    cumulative: list[tuple[int, int]] = []
    running = 0
    for gap, weight in gaps:
        running += weight
        cumulative.append((running, gap))
    days = [1]
    for _ in range(n_lessons - 1):
        u = rng.random() * c.GAP_WEIGHT_TOTAL
        gap = next(g for bound, g in cumulative if u < bound)
        days.append(days[-1] + gap)
    return days


def _check_calendar(days: Sequence[int], calendar: str, n_lessons: int) -> None:
    """Full contract validation at the study length; structural rules at other lengths."""
    if n_lessons == c.N_LESSONS:
        c.validate_elapsed_days(days, calendar)
        return
    if days[0] != 1 or any(b - a < 1 for a, b in zip(days, days[1:], strict=False)):
        raise ValueError("calendar must start at day 1 with increasing days")
    if calendar == "daily" and list(days) != list(range(1, n_lessons + 1)):
        raise ValueError("daily calendar must be d_k = k")


def agenda(replica: int, n_lessons: int) -> list[tuple[str, ...]]:
    """Subjects of each lesson (shared by every profile and calendar within the replica)."""
    rng = random.Random(c.derive_seed("agenda", replica=replica))
    return [
        tuple(subject_id(i) for i in sorted(rng.sample(range(SUBJECT_POOL), c.SUBJECTS_PER_LESSON)))
        for _ in range(n_lessons)
    ]


def _subject_risk(profile: str, index: int) -> float:
    offset = ((index * 37) % 11 - 5) * 0.02
    return min(0.9, max(0.05, _BASE_RATE[profile] + offset))


def make_study(
    seed: int,
    *,
    n_lessons: int = c.N_LESSONS,
    replicas: Sequence[int] = c.REPLICAS,
    cells: Sequence[str] = c.CELLS,
    models: Sequence[str] = DEFAULT_MODELS,
    missing_rate: float = 0.02,
    score_grid: float | None = None,
    unknown_cost_models: Sequence[str] = (),
) -> SyntheticStudy:
    """Build a complete synthetic study over the requested cells and replicas.

    ``score_grid`` rounds scores to a grid, which creates prediction ties on purpose.
    ``missing_rate``
    is the probability that one exercise is not assessable. ``unknown_cost_models`` get null costs.
    """
    if not 0.0 <= missing_rate < 1.0:
        raise ValueError("missing_rate must be in [0, 1)")
    key_of_cell = {cell: key for key, cell in c.CELL_OF.items()}
    keys = sorted({key_of_cell[cell] for cell in cells})
    trajectory_ids: list[str] = []
    lessons: dict[str, tuple[tuple[int, int], ...]] = {}
    predictions: list[PredictionRecord] = []
    outcomes: list[OutcomeRecord] = []
    for replica in replicas:
        agenda_r = agenda(replica, n_lessons)
        for profile, calendar in keys:
            tid = c.trajectory_id(profile, calendar, replica)
            trajectory_ids.append(tid)
            days = lesson_days(replica, calendar, n_lessons)
            _check_calendar(days, calendar, n_lessons)
            lessons[tid] = tuple((k + 1, d) for k, d in enumerate(days))
            _outcomes_for(tid, profile, calendar, replica, agenda_r, days, missing_rate, outcomes)
            _predictions_for(
                tid,
                profile,
                replica,
                agenda_r,
                days,
                models,
                score_grid,
                unknown_cost_models,
                seed,
                predictions,
            )
    return SyntheticStudy(
        trajectory_ids=tuple(trajectory_ids),
        lessons=lessons,
        predictions=tuple(predictions),
        outcomes=tuple(outcomes),
    )


def _outcomes_for(
    tid: str,
    profile: str,
    calendar: str,
    replica: int,
    agenda_r: Sequence[tuple[str, ...]],
    days: Sequence[int],
    missing_rate: float,
    out: list[OutcomeRecord],
) -> None:
    rng = random.Random(
        c.derive_seed("outcome_draw", replica=replica, profile=profile, calendar=calendar)
    )
    for k, subjects in enumerate(agenda_r, start=1):
        for sid in subjects:
            risk = _subject_risk(profile, int(sid[1:]))
            errors = 0
            count = 0
            for _ in range(c.EXERCISES_PER_SUBJECT):
                if rng.random() < missing_rate:
                    continue
                count += 1
                errors += 1 if rng.random() < risk else 0
            out.append(
                OutcomeRecord(
                    trajectory_id=tid,
                    lesson_index=k,
                    elapsed_day=days[k - 1],
                    subject_id=sid,
                    errors=errors,
                    count=count,
                )
            )


def _predictions_for(
    tid: str,
    profile: str,
    replica: int,
    agenda_r: Sequence[tuple[str, ...]],
    days: Sequence[int],
    models: Sequence[str],
    score_grid: float | None,
    unknown_cost_models: Sequence[str],
    seed: int,
    out: list[PredictionRecord],
) -> None:
    for model in models:
        rng = random.Random(f"{seed}|{model}|{tid}")
        for k, subjects in enumerate(agenda_r, start=1):
            call_cost, basis = _call_cost(model, rng, unknown_cost_models)
            latency = (
                0.001 + rng.random() * 0.002
                if basis == "MEASURED_LOCAL_CPU"
                else 1.0 + rng.random()
            )
            for sid in subjects:
                risk = _subject_risk(profile, int(sid[1:]))
                noisy = risk + rng.uniform(-0.05, 0.05)
                if model == "JEV_V2_1":
                    score = float(round(noisy * 10))  # ordinal, ties on purpose
                    probability = None
                else:
                    score = min(1.0, max(0.0, noisy))
                    if score_grid is not None:
                        score = min(1.0, max(0.0, round(score / score_grid) * score_grid))
                    probability = score
                out.append(
                    PredictionRecord(
                        trajectory_id=tid,
                        lesson_index=k,
                        elapsed_day=days[k - 1],
                        subject_id=sid,
                        model_key=model,
                        score=score,
                        probability=probability,
                        cost=call_cost,
                        cost_basis=basis,
                        latency_s=latency,
                    )
                )


def _call_cost(
    model: str, rng: random.Random, unknown_cost_models: Sequence[str]
) -> tuple[float | None, str]:
    if model in unknown_cost_models:
        return None, "UNKNOWN"
    if model in ("P_FULL", "B2"):
        return 0.002 + rng.random() * 0.001, "MEASURED_LOCAL_CPU"
    return 0.01 + rng.random() * 0.01, "API_OBSERVED_USD"
