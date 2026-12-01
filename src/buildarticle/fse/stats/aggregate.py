"""Aggregation by trajectory, cell, macro and micro for one milestone.

Definitions (design_v1.json, D-05 and D-06):

* Trajectory value: pooled concordance of one trajectory over the lessons in the milestone,
  ``sum(credit) / sum(pairs)``. ``None`` when the trajectory has no comparable pair there.
* Cell value: the unweighted mean of the supported replicas of the cell (one value per replica).
  It is ``None`` only when no replica of the cell is supported.
* Macro: equal weight per cell, the mean of the six cell values. ``None`` unless every cell has a
  value, so a missing cell is never renormalised away silently.
* Micro: pooled over all comparable pairs, ``sum(credit) / sum(pairs)`` over every trajectory.
* ``complete``: True only when every replica of every cell is supported and macro is defined.
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from buildarticle.fse import contracts as c
from buildarticle.fse.stats.milestones import MilestoneSpec, axis_value
from buildarticle.fse.stats.records import parse_trajectory_id
from buildarticle.longitudinal import scientific_v2 as s2


@dataclass(frozen=True, slots=True)
class TrajectoryAggregate:
    trajectory_id: str
    cell: str
    replica: int
    lessons: int
    """Lessons (trajectory-lessons) in the milestone, including lessons without comparable pairs."""
    lessons_with_pairs: int
    credit: float
    pairs: int

    @property
    def value(self) -> float | None:
        return self.credit / self.pairs if self.pairs else None


@dataclass(frozen=True, slots=True)
class CellSummary:
    cell: str
    replicas: int
    supported_replicas: int
    value: float | None
    """Mean of the supported replicas' trajectory values (equal weight per replica)."""
    pooled_value: float | None
    """Descriptive only: sum of credit over sum of pairs inside the cell."""
    credit: float
    pairs: int


@dataclass(frozen=True, slots=True)
class MacroMicro:
    macro: float | None
    micro: float | None
    complete: bool
    cells: tuple[CellSummary, ...]
    lessons: int
    lessons_with_pairs: int
    credit: float
    pairs: int


def trajectory_aggregates(
    days: Sequence[s2.DayConcordance],
    spec: MilestoneSpec,
    trajectory_ids: Sequence[str],
) -> dict[str, TrajectoryAggregate]:
    """Pool the trajectory-lessons that belong to ``spec``, one entry per trajectory ID.

    Every trajectory of the study must be listed in ``trajectory_ids`` (trajectories with no lesson
    in
    the milestone are kept with ``value None``). An unknown trajectory in ``days`` raises.
    """
    known = set(trajectory_ids)
    if len(known) != len(trajectory_ids):
        raise ValueError("trajectory_ids must be unique")
    for tid in trajectory_ids:
        parse_trajectory_id(tid)
    members: dict[str, list[s2.DayConcordance]] = {tid: [] for tid in trajectory_ids}
    for d in days:
        if d.trajectory_id not in known:
            raise ValueError(f"lesson of unknown trajectory {d.trajectory_id!r}")
        value = axis_value(spec.axis, lesson_index=d.lesson_index, elapsed_day=d.elapsed_day)
        if spec.contains(value):
            members[d.trajectory_id].append(d)
    out: dict[str, TrajectoryAggregate] = {}
    for tid in trajectory_ids:
        rows = members[tid]
        cell, replica = parse_trajectory_id(tid)
        out[tid] = TrajectoryAggregate(
            trajectory_id=tid,
            cell=cell,
            replica=replica,
            lessons=len(rows),
            lessons_with_pairs=sum(1 for r in rows if r.pairs > 0),
            credit=math.fsum(r.credit for r in rows),
            pairs=sum(r.pairs for r in rows),
        )
    return out


def macro_micro(
    aggregates: Mapping[str, TrajectoryAggregate], *, cells: Sequence[str] = c.CELLS
) -> MacroMicro:
    """Equal-weight-per-cell macro and pair-pooled micro from trajectory aggregates."""
    cell_summaries: list[CellSummary] = []
    for cell in cells:
        reps = sorted((a for a in aggregates.values() if a.cell == cell), key=lambda a: a.replica)
        supported = [a for a in reps if a.value is not None]
        values = [a.value for a in supported if a.value is not None]
        cell_pairs = sum(a.pairs for a in reps)
        cell_credit = math.fsum(a.credit for a in reps)
        cell_summaries.append(
            CellSummary(
                cell=cell,
                replicas=len(reps),
                supported_replicas=len(supported),
                value=math.fsum(values) / len(values) if values else None,
                pooled_value=cell_credit / cell_pairs if cell_pairs else None,
                credit=cell_credit,
                pairs=cell_pairs,
            )
        )
    cell_values = [s.value for s in cell_summaries]
    macro: float | None = (
        math.fsum(v for v in cell_values if v is not None) / len(cell_values)
        if cell_values and all(v is not None for v in cell_values)
        else None
    )
    total_pairs = sum(a.pairs for a in aggregates.values())
    total_credit = math.fsum(a.credit for a in aggregates.values())
    complete = macro is not None and all(
        s.supported_replicas == s.replicas and s.replicas > 0 for s in cell_summaries
    )
    return MacroMicro(
        macro=macro,
        micro=total_credit / total_pairs if total_pairs else None,
        complete=complete,
        cells=tuple(cell_summaries),
        lessons=sum(a.lessons for a in aggregates.values()),
        lessons_with_pairs=sum(a.lessons_with_pairs for a in aggregates.values()),
        credit=total_credit,
        pairs=total_pairs,
    )


def replica_members(trajectory_ids: Sequence[str]) -> dict[str, tuple[str, ...]]:
    """Cell -> its trajectory IDs sorted by replica (the order used by the bootstrap plan)."""
    members: dict[str, list[str]] = {}
    for tid in trajectory_ids:
        cell, _ = parse_trajectory_id(tid)
        members.setdefault(cell, []).append(tid)
    return {
        cell: tuple(sorted(ids, key=lambda t: parse_trajectory_id(t)[1]))
        for cell, ids in members.items()
    }
