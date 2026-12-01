"""Analysis B: milestones, group levels and paired contrasts on the common intersection.

* Primary axis: elapsed calendar days (``reduced.milestone_specs``: cumulative 50 and 100, blocks
  [1,50] and [51,100]). Membership is by ``elapsed_day`` (``milestones.MilestoneSpec.contains``).
* Secondary axis: lesson index, restricted to the COMMON observed support S (the smallest number of
  committed lessons over the trajectories; 45 for the frozen design). A lesson-axis milestone or
  block whose upper bound exceeds S is reported NOT_SUPPORTED and never computed, so no
  irregular trajectory is credited with lessons it never had. A cumulative milestone at S is added.
* Levels: trajectory, cell (mean of replicas), profile and calendar (equal weight of their two
  cells), macro (equal weight of the four cells, ``reduced.macro_micro``) and micro (pooled pairs).
* Contrasts P-B2, P-DeepSeek, P-Jev (the primary family, ``reduced.primary_contrasts`` at 100
  elapsed days) and P-B3 (exploratory) use ``paired`` replica-block bootstrap intervals. With two
  replicas per cell these are descriptive: no p-value or significance is computed
  (``assume_sign_symmetry`` stays False).
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from typing import Any, Final

from buildarticle.fse import contracts as c
from buildarticle.fse.analysis.performance import macro_micro
from buildarticle.fse.stats import aggregate, paired, reduced
from buildarticle.fse.stats.milestones import AXIS_CALENDAR_DAYS, AXIS_LESSON_INDEX, MilestoneSpec
from buildarticle.fse.stats.records import CALENDAR_OF_CELL, PROFILE_OF_CELL
from buildarticle.longitudinal import scientific_v2 as s2

CONTRASTS: Final[tuple[tuple[str, str, str], ...]] = (
    *(
        (name, a, b)
        for name, (a, b) in zip(
            paired.PRIMARY_CONTRAST_NAMES, paired.PRIMARY_CONTRASTS, strict=True
        )
    ),
    ("P_minus_B3", "P_FULL", "B3"),
)
SUPPORTED: Final = "SUPPORTED"
NOT_SUPPORTED: Final = "NOT_SUPPORTED_BEYOND_COMMON_LESSON_SUPPORT"


def spec_upper(spec: MilestoneSpec) -> int:
    if spec.milestone is not None:
        return spec.milestone
    assert spec.block is not None
    return spec.block[1]


def is_primary(spec: MilestoneSpec) -> bool:
    return spec == reduced.primary_milestone()


def analysis_specs(common_support: int) -> list[tuple[MilestoneSpec, str]]:
    """Calendar specs (always), lesson specs within support, a cumulative spec at the support."""
    out: list[tuple[MilestoneSpec, str]] = []
    for spec in reduced.milestone_specs():
        if spec.axis == AXIS_CALENDAR_DAYS:
            out.append((spec, SUPPORTED))
        else:
            out.append((spec, SUPPORTED if spec_upper(spec) <= common_support else NOT_SUPPORTED))
    if common_support >= 1 and common_support not in c.ACTIVE_MILESTONES:
        out.append((MilestoneSpec(axis=AXIS_LESSON_INDEX, milestone=common_support), SUPPORTED))
    return out


def common_lesson_support(lessons_per_trajectory: Mapping[str, int]) -> int:
    return min(lessons_per_trajectory.values()) if lessons_per_trajectory else 0


def _mean(values: Sequence[float | None]) -> float | None:
    if not values or any(v is None for v in values):
        return None
    return math.fsum(v for v in values if v is not None) / len(values)


def group_rows(
    model: str,
    spec: MilestoneSpec,
    aggs: Mapping[str, aggregate.TrajectoryAggregate],
    mm: aggregate.MacroMicro,
) -> list[dict[str, Any]]:
    base = {"model": model, "axis": spec.axis, "spec": spec.label, "kind": spec.kind}
    rows: list[dict[str, Any]] = []
    for tid in sorted(aggs):
        a = aggs[tid]
        rows.append(
            {
                **base,
                "level": "trajectory",
                "group": tid,
                "value": a.value,
                "credit": a.credit,
                "pairs": a.pairs,
                "lessons": a.lessons,
                "lessons_with_pairs": a.lessons_with_pairs,
                "supported_replicas": None,
                "complete": None,
            }
        )
    cell_values = {s.cell: s for s in mm.cells}
    for s in mm.cells:
        rows.append(
            {
                **base,
                "level": "cell",
                "group": s.cell,
                "value": s.value,
                "credit": s.credit,
                "pairs": s.pairs,
                "lessons": sum(a.lessons for a in aggs.values() if a.cell == s.cell),
                "lessons_with_pairs": sum(
                    a.lessons_with_pairs for a in aggs.values() if a.cell == s.cell
                ),
                "supported_replicas": s.supported_replicas,
                "complete": s.supported_replicas == s.replicas and s.replicas > 0,
            }
        )
    for level, key_of in (("profile", PROFILE_OF_CELL), ("calendar", CALENDAR_OF_CELL)):
        for group in sorted({key_of[cell] for cell in c.ACTIVE_CELLS}):
            cells = [cell for cell in c.ACTIVE_CELLS if key_of[cell] == group]
            members = [cell_values[cell] for cell in cells if cell in cell_values]
            credit = math.fsum(m.credit for m in members)
            pairs = sum(m.pairs for m in members)
            rows.append(
                {
                    **base,
                    "level": level,
                    "group": group,
                    "value": _mean([m.value for m in members]) if len(members) == 2 else None,
                    "credit": credit,
                    "pairs": pairs,
                    "lessons": sum(a.lessons for a in aggs.values() if a.cell in cells),
                    "lessons_with_pairs": sum(
                        a.lessons_with_pairs for a in aggs.values() if a.cell in cells
                    ),
                    "supported_replicas": sum(m.supported_replicas for m in members),
                    "complete": len(members) == 2
                    and all(m.supported_replicas == m.replicas > 0 for m in members),
                }
            )
    common = {
        "credit": mm.credit,
        "pairs": mm.pairs,
        "lessons": mm.lessons,
        "lessons_with_pairs": mm.lessons_with_pairs,
        "supported_replicas": sum(s.supported_replicas for s in mm.cells),
        "complete": mm.complete,
    }
    rows.append({**base, "level": "macro", "group": "ALL", "value": mm.macro, **common})
    rows.append({**base, "level": "micro", "group": "ALL", "value": mm.micro, **common})
    for row in rows:
        row["pooled_value"] = row["credit"] / row["pairs"] if row["pairs"] else None
    return rows


def contrast_results(
    values_by_model: Mapping[str, Mapping[str, float | None]],
    spec: MilestoneSpec,
    *,
    trajectories: Sequence[str],
    complete: bool,
    plan: paired.BootstrapPlan | None,
) -> list[dict[str, Any]]:
    """Paired contrasts of one spec; NOT_EVALUABLE rows when the design is incomplete."""
    base = {"axis": spec.axis, "spec": spec.label, "kind": spec.kind}
    if not complete or plan is None:
        return [
            {
                **base,
                "name": name,
                "minuend": a,
                "subtrahend": b,
                "primary": is_primary(spec) and name != "P_minus_B3",
                "status": paired.NOT_EVALUABLE,
                "reason": "design incomplete: requires the eight frozen trajectories",
            }
            for name, a, b in CONTRASTS
        ]
    members = aggregate.replica_members(trajectories)
    results: list[paired.ContrastResult] = []
    if is_primary(spec):
        results.extend(
            reduced.primary_contrasts(
                values_by_model, plan, members, axis=spec.axis, milestone="100"
            )
        )
        rest = [x for x in CONTRASTS if x[0] not in paired.PRIMARY_CONTRAST_NAMES]
    else:
        rest = list(CONTRASTS)
    for name, a, b in rest:
        results.append(
            paired.paired_contrast(
                name, a, b, values_by_model, plan, members, axis=spec.axis, milestone=spec.label
            )
        )
    return [
        {
            **base,
            "name": r.name,
            "minuend": r.minuend,
            "subtrahend": r.subtrahend,
            "primary": r.primary,
            "status": r.status,
            "reason": r.reason,
            "estimate": r.estimate,
            "ci_low": r.ci_low,
            "ci_high": r.ci_high,
            "interval_level": 1.0 - paired.BOOTSTRAP_ALPHA,
            "bootstrap_replicates": r.replicates,
            "inference_status": r.inference_status,
            "p_two_sided": r.p_two_sided,
        }
        for r in results
    ]


def trajectory_differences(
    values_by_model: Mapping[str, Mapping[str, float | None]],
    spec: MilestoneSpec,
    trajectories: Sequence[str],
) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for name, a, b in CONTRASTS:
        for tid in trajectories:
            va = values_by_model.get(a, {}).get(tid)
            vb = values_by_model.get(b, {}).get(tid)
            rows.append(
                {
                    "name": name,
                    "axis": spec.axis,
                    "spec": spec.label,
                    "trajectory": tid,
                    "minuend_value": va,
                    "subtrahend_value": vb,
                    "difference": None if va is None or vb is None else va - vb,
                }
            )
    return rows


def cumulative_curve(
    days_by_model: Mapping[str, Sequence[s2.DayConcordance]],
    trajectories: Sequence[str],
    *,
    axis: str,
    upto: int,
    complete: bool,
) -> list[dict[str, Any]]:
    """Macro and micro cumulative concordance at every integer milestone 1..upto of one axis."""
    rows: list[dict[str, Any]] = []
    for model in sorted(days_by_model):
        for m in range(1, upto + 1):
            spec = MilestoneSpec(axis=axis, milestone=m)
            _, mm = macro_micro(days_by_model[model], spec, trajectories, complete)
            rows.append(
                {
                    "model": model,
                    "axis": axis,
                    "milestone": m,
                    "macro": mm.macro,
                    "micro": mm.micro,
                    "pairs": mm.pairs,
                }
            )
    return rows
