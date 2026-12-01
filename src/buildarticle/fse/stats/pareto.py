"""Pareto frontiers: performance versus cost, performance versus latency, LL or Brier versus cost.

Dominance (maximise performance, minimise cost): point a dominates point b when a's cost is <= b's
cost and a's performance is >= b's performance, with at least one strict inequality. Each axis
carries
a sense ("min" or "max"); the comparison is made in a common minimisation orientation.

Guards:

* Points with the same label, or a non-finite coordinate, are rejected.
* Points on one cost axis must share one unit. CPU seconds of a local process are never compared
  with
  USD of an API invoice (see :mod:`buildarticle.fse.stats.economics`).
* Log loss and Brier are defined only for probabilistic models; ordinal models are excluded and
  listed.
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Final, Literal

Sense = Literal["min", "max"]

PERFORMANCE_SENSE: Final[Sense] = "max"
COST_SENSE: Final[Sense] = "min"
LATENCY_SENSE: Final[Sense] = "min"
LOSS_SENSE: Final[Sense] = "min"


@dataclass(frozen=True, slots=True)
class Point:
    label: str
    x: float
    """Cost or latency (the orientation is given by ``x_sense``)."""
    y: float
    """Performance or loss (the orientation is given by ``y_sense``)."""
    x_unit: str = ""
    """Unit of x; points on one frontier must share it."""


def _oriented(value: float, sense: Sense) -> float:
    return value if sense == "min" else -value


def dominates(a: Point, b: Point, *, x_sense: Sense = "min", y_sense: Sense = "max") -> bool:
    """True when ``a`` is at least as good as ``b`` on both axes and strictly better on one."""
    ax, bx = _oriented(a.x, x_sense), _oriented(b.x, x_sense)
    ay, by = _oriented(a.y, y_sense), _oriented(b.y, y_sense)
    return ax <= bx and ay <= by and (ax < bx or ay < by)


def _validate(points: Sequence[Point]) -> None:
    labels = [p.label for p in points]
    if len(set(labels)) != len(labels):
        raise ValueError("point labels must be unique")
    for p in points:
        if not (math.isfinite(p.x) and math.isfinite(p.y)):
            raise ValueError(f"non-finite coordinate for {p.label!r}")
    units = {p.x_unit for p in points}
    if len(units) > 1:
        raise ValueError(f"points on one frontier must share a unit, got {sorted(units)}")


def pareto_front(
    points: Sequence[Point], *, x_sense: Sense = "min", y_sense: Sense = "max"
) -> list[Point]:
    """Non-dominated points, in the input order. Identical coordinates do not dominate each
    other."""
    _validate(points)
    front: list[Point] = []
    for p in points:
        if not any(dominates(q, p, x_sense=x_sense, y_sense=y_sense) for q in points if q is not p):
            front.append(p)
    return front


def dominated_by(
    points: Sequence[Point], *, x_sense: Sense = "min", y_sense: Sense = "max"
) -> dict[str, list[str]]:
    """For each dominated point, the labels of the points that dominate it (explanation of the
    front)."""
    _validate(points)
    out: dict[str, list[str]] = {}
    for p in points:
        dominators = [
            q.label
            for q in points
            if q is not p and dominates(q, p, x_sense=x_sense, y_sense=y_sense)
        ]
        if dominators:
            out[p.label] = dominators
    return out


def performance_cost_front(points: Sequence[Point]) -> list[Point]:
    """Maximise performance (concordance), minimise cost."""
    return pareto_front(points, x_sense=COST_SENSE, y_sense=PERFORMANCE_SENSE)


def performance_latency_front(points: Sequence[Point]) -> list[Point]:
    """Maximise performance (concordance), minimise latency."""
    return pareto_front(points, x_sense=LATENCY_SENSE, y_sense=PERFORMANCE_SENSE)


def loss_cost_front(points: Sequence[Point]) -> list[Point]:
    """Minimise a probabilistic loss (log loss or Brier) and minimise cost."""
    return pareto_front(points, x_sense=COST_SENSE, y_sense=LOSS_SENSE)


def probabilistic_points(
    entries: Mapping[str, Mapping[str, object]],
    *,
    loss_key: Literal["log_loss", "brier"],
    cost_key: str,
    cost_unit_key: str = "cost_unit",
) -> tuple[list[Point], list[str]]:
    """Build loss-versus-cost points for probabilistic models only.

    ``entries[model]`` must carry ``status`` (``"EVALUABLE"`` or ``"NOT_APPLICABLE"``), the loss
    under
    ``loss_key`` and the cost under ``cost_key``. Models that are not evaluable (ordinal or
    direct-ranking models) are returned in the second element, not in the frontier.
    """
    points: list[Point] = []
    excluded: list[str] = []
    for model, entry in entries.items():
        if entry.get("status") != "EVALUABLE":
            excluded.append(model)
            continue
        loss = entry[loss_key]
        cost = entry[cost_key]
        if not isinstance(loss, (int, float)) or not isinstance(cost, (int, float)):
            raise ValueError(f"{model}: loss and cost must be numbers")
        unit = str(entry.get(cost_unit_key, ""))
        points.append(Point(label=model, x=float(cost), y=float(loss), x_unit=unit))
    return points, excluded
