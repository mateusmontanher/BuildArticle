"""Economics tables: per call, per lesson, per trajectory, cumulative to each milestone; latency.

Rules:

* A call is one model invocation on one lesson. Its cost and latency are call-level fields carried
  on
  every subject row of the call; :func:`call_rows` checks that the subject rows agree and collapses
  them.
* Every cost carries its basis (``COST_BASES`` in :mod:`buildarticle.fse.stats.records`), its kind
  (observed invoice, measured local, estimate, unknown, not applicable) and its unit. Totals are
  never
  formed across bases or units: a mixture raises ``ValueError``.
* A null cost is UNKNOWN, never zero. A total over a set that contains an unknown cost is ``None``,
  and the number of unknown calls is reported next to it.
* Latency statistics use only measured per-call latencies: mean, median, p95 (linear interpolation
  between order statistics), maximum and throughput (calls per second of summed call latency).
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Final

from buildarticle.fse.stats.milestones import MilestoneSpec, axis_value
from buildarticle.fse.stats.records import CALENDAR_OF_CELL, PredictionRecord, parse_trajectory_id

COST_KIND: Final[Mapping[str, str]] = {
    "MEASURED_LOCAL_CPU": "MEASURED_LOCAL",
    "API_OBSERVED_USD": "OBSERVED_INVOICE",
    "API_DECLARED_PRICE_ESTIMATE": "ESTIMATE",
    "SUBSCRIPTION_UNKNOWN": "UNKNOWN",
    "UNKNOWN": "UNKNOWN",
    "NOT_APPLICABLE": "NOT_APPLICABLE",
}
COST_UNIT: Final[Mapping[str, str]] = {
    "MEASURED_LOCAL_CPU": "cpu_seconds",
    "API_OBSERVED_USD": "usd",
    "API_DECLARED_PRICE_ESTIMATE": "usd_estimate",
    "SUBSCRIPTION_UNKNOWN": "none",
    "UNKNOWN": "none",
    "NOT_APPLICABLE": "none",
}


@dataclass(frozen=True, slots=True)
class CallRow:
    model_key: str
    trajectory_id: str
    cell: str
    calendar: str
    lesson_index: int
    elapsed_day: int
    subject_scores: int
    cost: float | None
    cost_basis: str
    cost_kind: str
    cost_unit: str
    latency_s: float | None


def call_rows(predictions: Sequence[PredictionRecord]) -> list[CallRow]:
    """One row per (model, trajectory, lesson) call; subject rows must agree on call-level
    fields."""
    groups: dict[tuple[str, str, int], list[PredictionRecord]] = {}
    for p in predictions:
        groups.setdefault((p.model_key, p.trajectory_id, p.lesson_index), []).append(p)
    rows: list[CallRow] = []
    for (model, tid, lesson), members in sorted(groups.items()):
        signatures = {(m.elapsed_day, m.cost, m.cost_basis, m.latency_s) for m in members}
        if len(signatures) != 1:
            raise ValueError(f"call fields differ between subjects for {model}/{tid}/{lesson}")
        elapsed, cost, basis, latency = next(iter(signatures))
        cell, _ = parse_trajectory_id(tid)
        rows.append(
            CallRow(
                model_key=model,
                trajectory_id=tid,
                cell=cell,
                calendar=CALENDAR_OF_CELL[cell],
                lesson_index=lesson,
                elapsed_day=elapsed,
                subject_scores=len(members),
                cost=cost,
                cost_basis=basis,
                cost_kind=COST_KIND[basis],
                cost_unit=COST_UNIT[basis],
                latency_s=latency,
            )
        )
    return rows


@dataclass(frozen=True, slots=True)
class CostSummary:
    model_key: str
    scope: str
    calls: int
    unknown_calls: int
    total: float | None
    """Sum of known costs, or None when any call has an unknown cost."""
    cost_basis: str | None
    cost_kind: str | None
    cost_unit: str | None


def summarize(rows: Sequence[CallRow], *, model_key: str, scope: str) -> CostSummary:
    """Total cost of calls that share one basis; raises when the calls mix bases or units."""
    bases = {r.cost_basis for r in rows}
    if len(bases) > 1:
        raise ValueError(f"refusing to total mixed cost bases {sorted(bases)} in {scope}")
    if not rows:
        return CostSummary(model_key, scope, 0, 0, 0.0, None, None, None)
    basis = next(iter(bases))
    known = [r.cost for r in rows if r.cost is not None]
    unknown = len(rows) - len(known)
    total = None if unknown else math.fsum(known)
    return CostSummary(
        model_key=model_key,
        scope=scope,
        calls=len(rows),
        unknown_calls=unknown,
        total=total,
        cost_basis=basis,
        cost_kind=COST_KIND[basis],
        cost_unit=COST_UNIT[basis],
    )


def per_trajectory(rows: Sequence[CallRow], model_key: str) -> list[CostSummary]:
    """Cost of each trajectory of one model, over all its lessons."""
    by_tid: dict[str, list[CallRow]] = {}
    for r in rows:
        if r.model_key == model_key:
            by_tid.setdefault(r.trajectory_id, []).append(r)
    return [
        summarize(by_tid[tid], model_key=model_key, scope=f"trajectory:{tid}")
        for tid in sorted(by_tid)
    ]


def per_lesson_index(rows: Sequence[CallRow], model_key: str) -> list[CostSummary]:
    """Cost of one model on each lesson index k, summed over the trajectories that have lesson k."""
    own = [r for r in rows if r.model_key == model_key]
    by_lesson: dict[int, list[CallRow]] = {}
    for r in own:
        by_lesson.setdefault(r.lesson_index, []).append(r)
    return [
        summarize(by_lesson[k], model_key=model_key, scope=f"lesson_index:{k}")
        for k in sorted(by_lesson)
    ]


def cumulative_to_milestones(
    rows: Sequence[CallRow], model_key: str, specs: Sequence[MilestoneSpec]
) -> list[CostSummary]:
    """Cost of one model's calls inside each milestone (cumulative milestones add up over time)."""
    own = [r for r in rows if r.model_key == model_key]
    out: list[CostSummary] = []
    for spec in specs:
        members = [
            r
            for r in own
            if spec.contains(
                axis_value(spec.axis, lesson_index=r.lesson_index, elapsed_day=r.elapsed_day)
            )
        ]
        out.append(summarize(members, model_key=model_key, scope=f"milestone:{spec.label}"))
    return out


def _percentile(sorted_values: Sequence[float], q: float) -> float:
    """Linear interpolation between order statistics (type 7)."""
    if not sorted_values:
        raise ValueError("percentile of an empty sample")
    h = (len(sorted_values) - 1) * q
    lo = math.floor(h)
    hi = min(lo + 1, len(sorted_values) - 1)
    return sorted_values[lo] + (h - lo) * (sorted_values[hi] - sorted_values[lo])


def latency_summary(latencies_s: Sequence[float]) -> dict[str, float | int | None]:
    """Mean, median, p95, maximum and throughput of measured per-call latencies (seconds)."""
    values = [float(v) for v in latencies_s]
    if any(not math.isfinite(v) or v < 0 for v in values):
        raise ValueError("latencies must be finite and >= 0")
    if not values:
        return {
            "n": 0,
            "mean_s": None,
            "median_s": None,
            "p95_s": None,
            "max_s": None,
            "throughput_calls_per_s": None,
        }
    ordered = sorted(values)
    total = math.fsum(values)
    return {
        "n": len(values),
        "mean_s": total / len(values),
        "median_s": _percentile(ordered, 0.5),
        "p95_s": _percentile(ordered, 0.95),
        "max_s": ordered[-1],
        "throughput_calls_per_s": len(values) / total if total > 0 else None,
    }


def tabulate_latency(rows: Sequence[CallRow]) -> dict[str, dict[str, float | int | None]]:
    """Latency summary per model over its calls."""
    models = sorted({r.model_key for r in rows})
    return {
        m: latency_summary(
            [r.latency_s for r in rows if r.model_key == m and r.latency_s is not None]
        )
        for m in models
    }
