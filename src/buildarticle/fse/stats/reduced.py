"""Active 100-day four-cell statistical entry points; historical helpers remain available."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import replace

from buildarticle.fse import contracts as c
from buildarticle.fse.stats import aggregate, milestones, paired


def primary_milestone() -> milestones.MilestoneSpec:
    return milestones.MilestoneSpec(axis=milestones.AXIS_CALENDAR_DAYS, milestone=100)


def milestone_specs() -> tuple[milestones.MilestoneSpec, ...]:
    return milestones.standard_milestones(values=(50, 100), blocks=((1, 50), (51, 100)))


def macro_micro(aggregates):
    expected = {f"{cell}-R{replica}" for cell in c.ACTIVE_CELLS for replica in c.ACTIVE_REPLICAS}
    if set(aggregates) != expected:
        raise ValueError("active aggregation requires exactly the eight frozen trajectories")
    for tid, row in aggregates.items():
        if row.trajectory_id != tid or f"{row.cell}-R{row.replica}" != tid:
            raise ValueError("trajectory aggregate identity mismatch")
    result = aggregate.macro_micro(aggregates, cells=c.ACTIVE_CELLS)
    if any(s.supported_replicas != 2 for s in result.cells):
        return replace(result, macro=None, complete=False)
    return result


def primary_contrasts(
    values_by_model: Mapping,
    plan: paired.BootstrapPlan,
    members: Mapping[str, Sequence[str]],
    *,
    axis: str,
    milestone: str,
):
    if set(plan.cells) != set(c.ACTIVE_CELLS) or any(size != 2 for size in plan.sizes):
        raise ValueError("active FSE requires four cells and two paired replicas")
    if set(members) != set(c.ACTIVE_CELLS) or any(
        set(members[cell]) != {f"{cell}-R{r}" for r in c.ACTIVE_REPLICAS} or len(members[cell]) != 2
        for cell in c.ACTIVE_CELLS
    ):
        raise ValueError("active FSE requires exactly replicas 1 and 2 in every cell")
    if axis != "calendar_days" or str(milestone) != "100":
        raise ValueError("active primary endpoint is 100 elapsed days")
    return paired.primary_contrasts(values_by_model, plan, members, axis=axis, milestone=milestone)
