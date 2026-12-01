"""FSE version of the C4-V2 forgetting diagnostic (DECISION_LOG D-07; design_v1.json "c4").

Inputs: the outcome records of ONE profile (all replicas of one cell, e.g. A1 and D1 for the primary
analysis), restricted to lessons 1..H. The target gap is the frozen definition of
``buildarticle.longitudinal.simulator.c4_diagnostics_v2.annotate_gaps``: elapsed days since the last
lesson in which the same subject had an ASSESSABLE outcome in the same trajectory; both exercises of
a
subject share the pre-lesson gap; first exposures have no gap and are excluded from the verdict.

Definitions (as in ``scripts/lp2_analysis.py:c4_analysis``):

* short gap: 1 <= gap <= 3 days; long gap: gap >= 4 days.
* error rate of a gap cell = errors / assessable exercises pooled over the cell's exercises.
* F = error(long) - error(short), per profile. I = F_D - F_A (the interaction).
* support: each profile needs at least ``min_outcomes`` assessable exercises in BOTH gap cells.
* stratified interaction: mean over the strata (period x prior exposures) where both profiles have
  F, of F_D,s - F_A,s. The period split is H // 2 (equal to the frozen split at 25 for H = 50), so
  the lesson-axis strata cover the whole horizon. Prior exposures are counted in assessable exercise
  attempts, as in the frozen code, and split at 3 / 4+.

Verdict, in the frozen precedence order (scripts/lp2_analysis.py:326-335):
NOT_EVALUABLE (support, or undefined I) > MET > NOT_MET > INCONCLUSIVE.

* MET: I >= 0.05, F_D >= 0.03 and stratified I > 0 (a missing stratified value is not > 0).
* NOT_MET: I < 0, or F_D <= 0.
* INCONCLUSIVE: otherwise.

The result carries a ``branch`` label naming the rule that fired, so every branch can be tested.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Final

from buildarticle.fse import contracts as c
from buildarticle.fse.stats.records import OutcomeRecord
from buildarticle.longitudinal.simulator.c4_diagnostics_v2 import (
    GapAttempt,
    TargetAttempt,
    annotate_gaps,
)

MET: Final = "MET"
NOT_MET: Final = "NOT_MET"
INCONCLUSIVE: Final = "INCONCLUSIVE"
NOT_EVALUABLE: Final = "NOT_EVALUABLE"


@dataclass(frozen=True, slots=True)
class C4Config:
    short_min_days: int = 1
    short_max_days: int = c.C4_SHORT_GAP_MAX_DAYS
    long_min_days: int = c.C4_LONG_GAP_MIN_DAYS
    min_outcomes: int = c.C4_MIN_OUTCOMES_PER_GAP_CELL
    min_interaction: float = c.C4_MET_MIN_I
    min_f_d: float = c.C4_MET_MIN_F_D
    depth_split: int = 3
    """Prior exposures <= depth_split form the '1-3' stratum; larger values form '4+'."""


@dataclass(frozen=True, slots=True)
class GapCellSupport:
    profile: str
    short_outcomes: int
    long_outcomes: int
    first_outcomes: int
    short_rate: float | None
    long_rate: float | None
    f: float | None


@dataclass(frozen=True, slots=True)
class StratumResult:
    label: str
    f_a: float | None
    f_d: float | None
    interaction: float | None


@dataclass(frozen=True, slots=True)
class C4Result:
    verdict: str
    branch: str
    horizon_lessons: int
    period_split: int
    interaction: float | None
    f_a: float | None
    f_d: float | None
    stratified_interaction: float | None
    support_ok: bool
    support: tuple[GapCellSupport, GapCellSupport]
    strata: tuple[StratumResult, ...]
    config: C4Config


def _exercise_outcomes(record: OutcomeRecord) -> list[int | None]:
    """One entry per exercise of a subject-lesson: 1 (error), 0 (correct) or None (not
    assessable)."""
    return [
        *([1] * record.errors),
        *([0] * (record.count - record.errors)),
        *([None] * (c.EXERCISES_PER_SUBJECT - record.count)),
    ]


def _annotated_profile(
    profile: str, records: Sequence[OutcomeRecord], horizon: int
) -> list[GapAttempt]:
    seen: set[tuple[str, int, str]] = set()
    attempts: list[TargetAttempt] = []
    for rec in records:
        if rec.key in seen:
            raise ValueError(f"duplicate outcome record for {rec.key}")
        seen.add(rec.key)
        if rec.lesson_index > horizon:
            continue
        for y in _exercise_outcomes(rec):
            attempts.append(
                TargetAttempt(
                    trajectory=rec.trajectory_id,
                    profile=profile,
                    lesson_index=rec.lesson_index,
                    elapsed_day=rec.elapsed_day,
                    target=rec.subject_id,
                    outcome=y,
                )
            )
    return annotate_gaps(attempts)


def _rate(rows: Sequence[GapAttempt]) -> tuple[float | None, int]:
    ys = [r.attempt.outcome for r in rows if r.attempt.outcome is not None]
    return (sum(ys) / len(ys) if ys else None), len(ys)


def _profile_gap_cells(
    profile: str, rows: Sequence[GapAttempt], config: C4Config
) -> tuple[GapCellSupport, list[GapAttempt], list[GapAttempt]]:
    short = [
        r
        for r in rows
        if r.target_gap is not None
        and config.short_min_days <= r.target_gap <= config.short_max_days
    ]
    long_ = [r for r in rows if r.target_gap is not None and r.target_gap >= config.long_min_days]
    first = [r for r in rows if r.target_gap is None]
    rs, ns = _rate(short)
    rl, nl = _rate(long_)
    _, nf = _rate(first)
    f = None if rs is None or rl is None else rl - rs
    support = GapCellSupport(
        profile=profile,
        short_outcomes=ns,
        long_outcomes=nl,
        first_outcomes=nf,
        short_rate=rs,
        long_rate=rl,
        f=f,
    )
    return support, short, long_


def _stratum_f(
    short: Sequence[GapAttempt],
    long_: Sequence[GapAttempt],
    in_period: Callable[[GapAttempt], bool],
    in_depth: Callable[[GapAttempt], bool],
) -> float | None:
    def keep(r: GapAttempt) -> bool:
        return in_period(r) and in_depth(r)

    rs, _ = _rate([r for r in short if keep(r)])
    rl, _ = _rate([r for r in long_ if keep(r)])
    return None if rs is None or rl is None else rl - rs


def decide(
    *,
    support_ok: bool,
    interaction: float | None,
    f_d: float | None,
    stratified: float | None,
    config: C4Config,
) -> tuple[str, str]:
    """The verdict rule in the frozen precedence order; returns ``(verdict, branch)``.

    Pure function of the numbers, so every branch and boundary can be tested with explicit values.
    """
    if not support_ok:
        return NOT_EVALUABLE, "NOT_EVALUABLE_SUPPORT"
    if interaction is None:
        return NOT_EVALUABLE, "NOT_EVALUABLE_UNDEFINED"
    interaction_ok = interaction >= config.min_interaction
    f_d_ok = f_d is not None and f_d >= config.min_f_d
    if interaction_ok and f_d_ok and (stratified or 0.0) > 0.0:
        return MET, "MET"
    if interaction < 0:
        return NOT_MET, "NOT_MET_INTERACTION_NEGATIVE"
    if f_d is not None and f_d <= 0:
        return NOT_MET, "NOT_MET_F_D_NONPOSITIVE"
    if interaction_ok and f_d_ok:
        return INCONCLUSIVE, "INCONCLUSIVE_NOT_STRATIFIED"
    return INCONCLUSIVE, "INCONCLUSIVE_BELOW_MINIMUM"


def c4_fse_verdict(
    records_a: Sequence[OutcomeRecord],
    records_d: Sequence[OutcomeRecord],
    *,
    horizon_lessons: int,
    config: C4Config | None = None,
) -> C4Result:
    """C4-V2 verdict on lessons 1..``horizon_lessons`` of profiles A and D (pooled over
    replicas)."""
    cfg = C4Config() if config is None else config
    if horizon_lessons < 2:
        raise ValueError("horizon_lessons must be >= 2")
    if not records_a or not records_d:
        raise ValueError("both profiles need outcome records")
    split = horizon_lessons // 2

    supports: dict[str, GapCellSupport] = {}
    gap_sets: dict[str, tuple[list[GapAttempt], list[GapAttempt]]] = {}
    for profile, records in (("A", records_a), ("D", records_d)):
        rows = _annotated_profile(profile, records, horizon_lessons)
        support, short, long_ = _profile_gap_cells(profile, rows, cfg)
        supports[profile] = support
        gap_sets[profile] = (short, long_)

    def early(r: GapAttempt) -> bool:
        return r.attempt.lesson_index <= split

    def late(r: GapAttempt) -> bool:
        return r.attempt.lesson_index > split

    def shallow(r: GapAttempt) -> bool:
        return r.previous_exposures <= cfg.depth_split

    def deep(r: GapAttempt) -> bool:
        return r.previous_exposures > cfg.depth_split

    periods = (
        (f"period 1-{split}", early),
        (f"period {split + 1}-{horizon_lessons}", late),
    )
    depths = (
        (f"prior exposures 1-{cfg.depth_split}", shallow),
        (f"prior exposures {cfg.depth_split + 1}+", deep),
    )
    strata: list[StratumResult] = []
    for period_label, in_period in periods:
        for depth_label, in_depth in depths:
            fa = _stratum_f(*gap_sets["A"], in_period, in_depth)
            fd = _stratum_f(*gap_sets["D"], in_period, in_depth)
            interaction_s = None if fa is None or fd is None else fd - fa
            strata.append(
                StratumResult(
                    label=f"{period_label} | {depth_label}",
                    f_a=fa,
                    f_d=fd,
                    interaction=interaction_s,
                )
            )
    stratum_values = [s.interaction for s in strata if s.interaction is not None]
    stratified = math.fsum(stratum_values) / len(stratum_values) if stratum_values else None

    sup_a, sup_d = supports["A"], supports["D"]
    support_ok = all(
        min(s.short_outcomes, s.long_outcomes) >= cfg.min_outcomes for s in (sup_a, sup_d)
    )
    f_a, f_d = sup_a.f, sup_d.f
    interaction = None if f_a is None or f_d is None else f_d - f_a
    verdict, branch = decide(
        support_ok=support_ok,
        interaction=interaction,
        f_d=f_d,
        stratified=stratified,
        config=cfg,
    )
    return C4Result(
        verdict=verdict,
        branch=branch,
        horizon_lessons=horizon_lessons,
        period_split=split,
        interaction=interaction,
        f_a=f_a,
        f_d=f_d,
        stratified_interaction=stratified,
        support_ok=support_ok,
        support=(sup_a, sup_d),
        strata=tuple(strata),
        config=cfg,
    )
