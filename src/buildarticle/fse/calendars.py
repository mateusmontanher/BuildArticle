"""Elapsed-day calendars of the FSE (T1.1).

Two calendars exist, both with ``N_LESSONS`` = 200 lessons and ``d_1 = 1``:

* daily: ``d_k = k``;
* irregular, one per replica and shared by profiles A, D and E of that replica:
  ``d_k = d_{k-1} + g_k`` with integer gaps ``g_k >= 1`` drawn from
  ``contracts.IRREGULAR_GAP_WEIGHTS`` (weights out of ``GAP_WEIGHT_TOTAL``). Each gap uses one
  ``random.Random(seed).random()`` value, scaled to an integer bucket in ``[0, 1000)`` and looked
  up in the cumulative weight table (deterministic given the seed).

The 730-day span cap is a safety bound. It is never enforced by silent re-drawing: a draw that
would exceed it raises ``CalendarCapExceeded``. The exact probability of that event is computed by
integer dynamic programming over the gap law (``exceed_weight_exact``) and cross-checked by a
Monte Carlo run (``monte_carlo_cap_check``).

Command line (writes the offline report; no model call, no network):

    python -m buildarticle.fse.calendars --report runs/fse-v1/diagnostics/t1_calendar_report.json
"""

from __future__ import annotations

import argparse
import bisect
import json
import math
import random
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any, Final

from buildarticle.fse import contracts as c

CALENDAR_VERSION: Final = "fse-calendar-v1"
MC_SEED: Final = 20261130  # fixed seed of the Monte Carlo cross-check (offline report only)
MC_DRAWS: Final = 200_000


class CalendarCapExceeded(ValueError):
    """An irregular calendar would exceed ``IRREGULAR_MAX_SPAN_DAYS``; it is never re-drawn."""


# --------------------------------------------------------------------------------------------
# Gap law
# --------------------------------------------------------------------------------------------


def _gap_table(weights: Mapping[int, int], total: int) -> tuple[tuple[int, ...], tuple[int, ...]]:
    """Ascending gaps and their cumulative exclusive upper bounds over ``[0, total)``."""
    gaps = tuple(sorted(weights))
    if not gaps or gaps[0] < 1:
        raise ValueError("gaps must be integers >= 1")
    if any(not isinstance(g, int) or isinstance(g, bool) for g in gaps):
        raise ValueError("gaps must be integers")
    if any(weights[g] <= 0 for g in gaps):
        raise ValueError("gap weights must be positive integers")
    uppers: list[int] = []
    running = 0
    for gap in gaps:
        running += weights[gap]
        uppers.append(running)
    if running != total:
        raise ValueError(f"gap weights sum to {running}, expected {total}")
    return gaps, tuple(uppers)


def _gap_for_bucket(bucket: int, gaps: Sequence[int], uppers: Sequence[int]) -> int:
    if not 0 <= bucket < uppers[-1]:
        raise ValueError("bucket outside the weight table")
    return gaps[bisect.bisect_right(uppers, bucket)]


def _next_bucket(rng: random.Random, total: int) -> int:
    """Integer bucket in ``[0, total)`` from one ``random()`` value (stable across platforms)."""
    return int(rng.random() * total)


def irregular_days_for_seed(
    seed: int,
    *,
    n_lessons: int = c.N_LESSONS,
    weights: Mapping[int, int] = c.IRREGULAR_GAP_WEIGHTS,
    total: int = c.GAP_WEIGHT_TOTAL,
    cap: int = c.IRREGULAR_MAX_SPAN_DAYS,
) -> list[int]:
    """Irregular elapsed days for one seed. Raises ``CalendarCapExceeded`` past ``cap``."""
    if n_lessons < 1:
        raise ValueError("n_lessons must be positive")
    gaps, uppers = _gap_table(weights, total)
    rng = random.Random(seed)
    days = [1]
    while len(days) < n_lessons:
        gap = _gap_for_bucket(_next_bucket(rng, total), gaps, uppers)
        following = days[-1] + gap
        if following > cap:
            raise CalendarCapExceeded(
                f"lesson {len(days) + 1} would fall on elapsed day {following} > cap {cap}"
            )
        days.append(following)
    return days


def daily_elapsed_days() -> list[int]:
    """Daily calendar: lesson ``k`` on elapsed day ``k`` for ``k = 1..200``."""
    days = list(range(1, c.N_LESSONS + 1))
    c.validate_elapsed_days(days, "daily")
    return days


def irregular_elapsed_days(replica: int, *, master_seed: int = c.MASTER_SEED) -> list[int]:
    """Irregular calendar of one replica (seed purpose ``calendar_irregular``)."""
    seed = c.derive_seed("calendar_irregular", replica=replica, master_seed=master_seed)
    days = irregular_days_for_seed(seed)
    c.validate_elapsed_days(days, "irregular")
    return days


def calendar_for(calendar: str, replica: int, *, master_seed: int = c.MASTER_SEED) -> list[int]:
    """Elapsed days of ``calendar`` for ``replica`` (the daily calendar ignores the replica)."""
    if replica not in c.REPLICAS:
        raise ValueError(f"replica must be one of {c.REPLICAS}, got {replica!r}")
    if calendar == "daily":
        return daily_elapsed_days()
    if calendar == "irregular":
        return irregular_elapsed_days(replica, master_seed=master_seed)
    raise ValueError(f"unknown calendar {calendar!r}")


# --------------------------------------------------------------------------------------------
# Summaries and offline cap verification
# --------------------------------------------------------------------------------------------


def calendar_summary(days: Sequence[int]) -> dict[str, Any]:
    """Sequence hash, pause and long-gap counts, and lesson counts at each day milestone."""
    gaps = [later - earlier for earlier, later in zip(days, days[1:], strict=False)]
    return {
        "n_lessons": len(days),
        "first_day": days[0],
        "last_day": days[-1],
        "sequence_sha256": c.sha256_of_json(list(days)),
        "gap_counts": {str(g): gaps.count(g) for g in sorted(set(gaps))},
        "pauses_gap_ge_2": sum(1 for g in gaps if g >= 2),
        "long_gaps_gap_ge_4": sum(1 for g in gaps if g >= c.C4_LONG_GAP_MIN_DAYS),
        "lessons_with_elapsed_day_le": {
            str(m): len(c.cumulative_members(days, m)) for m in c.MILESTONES
        },
    }


def exceed_weight_exact(
    n_gaps: int,
    max_sum: int,
    *,
    weights: Mapping[int, int] = c.IRREGULAR_GAP_WEIGHTS,
    total: int = c.GAP_WEIGHT_TOTAL,
) -> int:
    """Exact weight of gap sequences of length ``n_gaps`` whose sum exceeds ``max_sum``.

    The full weight of all sequences is ``total ** n_gaps``; the returned integer divided by that
    value is the exact probability. Integer dynamic programming, no floating-point error.
    """
    gaps, _ = _gap_table(weights, total)
    max_gap = gaps[-1]
    size = n_gaps * max_gap + 1
    counts = [0] * size
    counts[0] = 1
    for step in range(n_gaps):
        new = [0] * size
        for s in range(step * max_gap + 1):
            count = counts[s]
            if count:
                for g in gaps:
                    new[s + g] += count * weights[g]
        counts = new
    if sum(counts) != total**n_gaps:
        raise AssertionError("dynamic programme lost probability mass")
    within = sum(counts[: max_sum + 1])
    exceed: int = total**n_gaps - within
    return exceed


def cap_exceedance_probability(
    *,
    n_lessons: int = c.N_LESSONS,
    cap: int = c.IRREGULAR_MAX_SPAN_DAYS,
    weights: Mapping[int, int] = c.IRREGULAR_GAP_WEIGHTS,
    total: int = c.GAP_WEIGHT_TOTAL,
) -> dict[str, Any]:
    """Exact probability that ``d_n_lessons > cap`` for the irregular gap law."""
    n_gaps = n_lessons - 1
    max_sum = cap - 1  # d_n = 1 + sum of the n - 1 gaps, so d_n <= cap iff sum <= cap - 1
    exceed = exceed_weight_exact(n_gaps, max_sum, weights=weights, total=total)
    denominator = total**n_gaps
    probability = exceed / denominator
    return {
        "method": "exact integer dynamic programming over the gap law",
        "n_gaps": n_gaps,
        "cap_days": cap,
        "max_allowed_gap_sum": max_sum,
        "exceed_weight_decimal_digits": len(str(exceed)),
        "probability": probability,
        "log10_probability": math.log10(exceed) - math.log10(denominator),
    }


def monte_carlo_cap_check(
    draws: int = MC_DRAWS,
    *,
    seed: int = MC_SEED,
    n_lessons: int = c.N_LESSONS,
    cap: int = c.IRREGULAR_MAX_SPAN_DAYS,
    weights: Mapping[int, int] = c.IRREGULAR_GAP_WEIGHTS,
    total: int = c.GAP_WEIGHT_TOTAL,
) -> dict[str, Any]:
    """Independent check: ``draws`` full calendars with a fixed seed; no re-drawing on overflow."""
    gaps, uppers = _gap_table(weights, total)
    rng = random.Random(seed)
    exceeded = 0
    longest = 0
    span_sum = 0
    for _ in range(draws):
        day = 1
        for _ in range(n_lessons - 1):
            day += _gap_for_bucket(_next_bucket(rng, total), gaps, uppers)
        span_sum += day
        longest = max(longest, day)
        if day > cap:
            exceeded += 1
    return {
        "method": "Monte Carlo, random.Random fixed seed, full calendars, no re-drawing",
        "seed": seed,
        "draws": draws,
        "exceeded": exceeded,
        "max_final_elapsed_day": longest,
        "mean_final_elapsed_day": span_sum / draws,
    }


def gap_law_summary(
    weights: Mapping[int, int] = c.IRREGULAR_GAP_WEIGHTS, total: int = c.GAP_WEIGHT_TOTAL
) -> dict[str, Any]:
    """Mean and second moment of the gap law, and the pause and long-gap shares."""
    mean = sum(g * w for g, w in weights.items()) / total
    second = sum(g * g * w for g, w in weights.items()) / total
    return {
        "mean_gap_days": mean,
        "variance_gap_days": second - mean * mean,
        "pause_share_gap_ge_2": sum(w for g, w in weights.items() if g >= 2) / total,
        "long_gap_share_gap_ge_4": sum(w for g, w in weights.items() if g >= 4) / total,
    }


def build_report(mc_draws: int = MC_DRAWS) -> dict[str, Any]:
    replicas = {str(r): calendar_summary(irregular_elapsed_days(r)) for r in c.REPLICAS}
    return {
        "format": "fse-t1-calendar-report-v1",
        "calendar_version": CALENDAR_VERSION,
        "master_seed": c.MASTER_SEED,
        "gap_weights_out_of_total": {str(g): w for g, w in c.IRREGULAR_GAP_WEIGHTS.items()},
        "gap_weight_total": c.GAP_WEIGHT_TOTAL,
        "gap_law": gap_law_summary(),
        "cap_days": c.IRREGULAR_MAX_SPAN_DAYS,
        "cap_exceedance": cap_exceedance_probability(),
        "cap_monte_carlo": monte_carlo_cap_check(mc_draws),
        "daily": calendar_summary(daily_elapsed_days()),
        "irregular_by_replica": replicas,
        "note": (
            "Calendars are offline artefacts. The cap probability is far below any "
            "practical concern; the day-milestone axis has fewer lessons on irregular calendars."
        ),
    }


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="FSE T1.1 calendar report (offline).")
    parser.add_argument("--report", type=Path, required=True, help="output JSON path")
    parser.add_argument("--mc-draws", type=int, default=MC_DRAWS)
    args = parser.parse_args(argv)
    report = build_report(args.mc_draws)
    args.report.parent.mkdir(parents=True, exist_ok=True)
    args.report.write_text(
        json.dumps(report, indent=2, sort_keys=True, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    print(json.dumps(report["cap_exceedance"], indent=2, sort_keys=True))
    print(json.dumps(report["cap_monte_carlo"], indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
