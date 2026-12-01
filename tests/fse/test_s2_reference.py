"""S2: independent reference implementation and cross-check of the S1 statistics (synthetic
fixtures).

The reference below is deliberately simple and shares no code with ``buildarticle.fse.stats`` or
with the
frozen ``scientific_v2`` / ``evaluation_v2`` modules. It works from the raw records with nested
loops:
the concordance enumerates ORDERED pairs (instead of unordered combinations), the milestone
membership is
an explicit comparison, and the bootstrap plan is regenerated here with its own loops. Only the
shared
contract constants (cells, replicas, milestones, blocks, gap law) are imported.

Agreement required: 1e-12 on every compared number, over 200 seeded random cases.
"""

from __future__ import annotations

import math
import random
from collections.abc import Sequence
from fractions import Fraction
from typing import Any

import pytest

from buildarticle.fse import contracts as c
from buildarticle.fse.stats import aggregate, fixtures, metrics, milestones, paired
from buildarticle.fse.stats.records import OutcomeRecord, PredictionRecord

TOL = 1e-12
CASES = 200
BOOTSTRAP_B = 200


# ---------------------------------------------------------------------------------------------
# Reference implementation (independent code path)
# ---------------------------------------------------------------------------------------------


def ref_cell_of(tid: str) -> tuple[str, int]:
    head, _, tail = tid.partition("-R")
    return head, int(tail)


def ref_in_spec(spec: dict[str, Any], lesson: int, elapsed: int) -> bool:
    value = elapsed if spec["axis"] == "calendar_days" else lesson
    if spec["kind"] == "cumulative":
        return value <= spec["value"]
    return spec["value"][0] <= value <= spec["value"][1]


def ref_lesson_concordance(
    subject_scores: dict[str, float], subject_rates: dict[str, float | None]
) -> tuple[float, int]:
    """Tie-aware credit and comparable pair count of one lesson, by enumerating ordered pairs."""
    observed = [s for s in sorted(subject_scores) if subject_rates[s] is not None]
    credit = 0.0
    pairs = 0
    for high in observed:
        for low in observed:
            rate_high = subject_rates[high]
            rate_low = subject_rates[low]
            assert rate_high is not None and rate_low is not None
            if not rate_high > rate_low:
                continue  # count each comparable pair once, from its higher-rate side
            pairs += 1
            if subject_scores[high] > subject_scores[low]:
                credit += 1.0
            elif subject_scores[high] == subject_scores[low]:
                credit += 0.5
    return credit, pairs


def ref_trajectory_values(
    predictions: Sequence[PredictionRecord],
    outcomes: Sequence[OutcomeRecord],
    model: str,
    spec: dict[str, Any],
    trajectory_ids: Sequence[str],
) -> dict[str, tuple[float, int]]:
    scores: dict[tuple[str, int, str], float] = {}
    for p in predictions:
        if p.model_key == model:
            scores[(p.trajectory_id, p.lesson_index, p.subject_id)] = p.score
    lessons: dict[tuple[str, int], list[OutcomeRecord]] = {}
    for o in outcomes:
        lessons.setdefault((o.trajectory_id, o.lesson_index), []).append(o)
    totals: dict[str, list[float]] = {tid: [0.0, 0.0] for tid in trajectory_ids}
    for (tid, lesson), records in lessons.items():
        elapsed = records[0].elapsed_day
        if not ref_in_spec(spec, lesson, elapsed):
            continue
        subject_scores: dict[str, float] = {}
        subject_rates: dict[str, float | None] = {}
        for o in records:
            subject_scores[o.subject_id] = scores[(tid, lesson, o.subject_id)]
            subject_rates[o.subject_id] = None if o.count == 0 else o.errors / o.count
        credit, pairs = ref_lesson_concordance(subject_scores, subject_rates)
        totals[tid][0] += credit
        totals[tid][1] += pairs
    return {tid: (credit, int(pairs)) for tid, (credit, pairs) in totals.items()}


def ref_macro_micro(values: dict[str, tuple[float, int]]) -> tuple[float | None, float | None]:
    cell_values: list[float] = []
    for cell in c.CELLS:
        members = sorted(
            (tid for tid in values if ref_cell_of(tid)[0] == cell), key=lambda t: ref_cell_of(t)[1]
        )
        supported = [values[t][0] / values[t][1] for t in members if values[t][1] > 0]
        if not supported:
            return None, _ref_micro(values)
        total = 0.0
        for v in supported:
            total += v
        cell_values.append(total / len(supported))
    macro_total = 0.0
    for v in cell_values:
        macro_total += v
    return macro_total / len(cell_values), _ref_micro(values)


def _ref_micro(values: dict[str, tuple[float, int]]) -> float | None:
    credit = 0.0
    pairs = 0
    for cr, pr in values.values():
        credit += cr
        pairs += pr
    return credit / pairs if pairs else None


def ref_paired_estimate(
    a: dict[str, tuple[float, int]], b: dict[str, tuple[float, int]]
) -> tuple[float | None, dict[str, list[float]]]:
    """Macro difference of paired trajectory values, and the per-cell replica differences."""
    cell_diffs: dict[str, list[float]] = {cell: [] for cell in c.CELLS}
    for tid in sorted(a, key=lambda t: (ref_cell_of(t)[0], ref_cell_of(t)[1])):
        ca, pa = a[tid]
        cb, pb = b[tid]
        if pa == 0 or pb == 0:
            return None, cell_diffs
        cell_diffs[ref_cell_of(tid)[0]].append(ca / pa - cb / pb)
    cell_means = []
    for cell in c.CELLS:
        total = 0.0
        for d in cell_diffs[cell]:
            total += d
        cell_means.append(total / len(cell_diffs[cell]))
    macro_total = 0.0
    for m in cell_means:
        macro_total += m
    return macro_total / len(cell_means), cell_diffs


def ref_bootstrap_ci(
    cell_diffs: dict[str, list[float]], seed: int, replicates: int
) -> tuple[float, float]:
    """Block-bootstrap percentile interval, independently regenerated."""
    rng = random.Random(seed)
    n = len(cell_diffs[c.CELLS[0]])
    draws_for_cell: list[list[int]] = []
    for _ in range(replicates):
        indices = []
        for _ in range(n):
            indices.append(min(int(rng.random() * n), n - 1))
        draws_for_cell.append(indices)
    distribution: list[float] = []
    for b in range(replicates):
        cell_means = []
        for cell in c.CELLS:
            picked = draws_for_cell[b]
            total = 0.0
            for i in picked:
                total += cell_diffs[cell][i]
            cell_means.append(total / len(picked))
        grand = 0.0
        for m in cell_means:
            grand += m
        distribution.append(grand / len(cell_means))
    distribution.sort()
    lo = math.floor(Fraction(25, 1000) * replicates)
    hi = math.ceil(Fraction(975, 1000) * replicates) - 1
    return distribution[lo], distribution[hi]


# ---------------------------------------------------------------------------------------------
# Random cases
# ---------------------------------------------------------------------------------------------


def _random_case(case: int) -> dict[str, Any]:
    rng = random.Random(90_000 + case)
    spec_choice = rng.random()
    if spec_choice < 0.5:
        spec = {
            "axis": rng.choice(["calendar_days", "lesson_index"]),
            "kind": "cumulative",
            "value": rng.choice([50, 100, 150, 200]),
        }
    else:
        lo, hi = rng.choice(c.BLOCKS)
        spec = {
            "axis": rng.choice(["calendar_days", "lesson_index"]),
            "kind": "block",
            "value": (lo, hi),
        }
    return {
        "seed": case,
        "n_lessons": rng.choice([12, 30, 60, 90]),
        "score_grid": rng.choice([None, 0.1, 0.25]),
        "missing_rate": rng.choice([0.0, 0.2, 0.5]),
        "spec": spec,
    }


def _spec_object(spec: dict[str, Any]) -> milestones.MilestoneSpec:
    if spec["kind"] == "cumulative":
        return milestones.MilestoneSpec(axis=spec["axis"], milestone=spec["value"])
    return milestones.MilestoneSpec(axis=spec["axis"], block=spec["value"])


def _close(a: float | None, b: float | None) -> bool:
    if a is None or b is None:
        return a is None and b is None
    return abs(a - b) <= TOL


# ---------------------------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------------------------


def test_reference_reproduces_a_hand_computed_tie_example() -> None:
    # a: rate 1.0, score 0.9; b: rate 0.5, score 0.9; c: rate 0.0, score 0.1; d: rate 0.5, score 0.2
    credit, pairs = ref_lesson_concordance(
        {"a": 0.9, "b": 0.9, "c": 0.1, "d": 0.2},
        {"a": 1.0, "b": 0.5, "c": 0.0, "d": 0.5},
    )
    assert pairs == 5
    assert credit == pytest.approx(4.5)


@pytest.mark.parametrize("case", range(CASES))
def test_s1_matches_the_reference_on_random_cases(case: int) -> None:
    params = _random_case(case)
    study = fixtures.make_study(
        params["seed"],
        n_lessons=params["n_lessons"],
        models=("P_FULL", "B2"),
        missing_rate=params["missing_rate"],
        score_grid=params["score_grid"],
    )
    spec = _spec_object(params["spec"])
    ref_spec = params["spec"]
    tids = list(study.trajectory_ids)

    # Trajectory-level pooled concordance for each model.
    s1_values: dict[str, dict[str, tuple[float, int]]] = {}
    for model in ("P_FULL", "B2"):
        days = metrics.day_concordances(study.predictions, study.outcomes, model_key=model)
        aggs = aggregate.trajectory_aggregates(days, spec, tids)
        s1_values[model] = {t: (a.credit, a.pairs) for t, a in aggs.items()}
        ref_values = ref_trajectory_values(study.predictions, study.outcomes, model, ref_spec, tids)
        for tid in tids:
            assert abs(s1_values[model][tid][0] - ref_values[tid][0]) <= TOL
            assert s1_values[model][tid][1] == ref_values[tid][1]

        # Macro (equal weight per cell) and micro (pooled pairs).
        mm = aggregate.macro_micro(aggs)
        ref_macro, ref_micro = ref_macro_micro(ref_values)
        assert _close(mm.macro, ref_macro)
        assert _close(mm.micro, ref_micro)

    # Paired macro difference, stratified bootstrap interval and two-sided p.
    ref_estimate, ref_cell_diffs = ref_paired_estimate(s1_values["P_FULL"], s1_values["B2"])
    values_by_model = {
        m: {t: (v[0] / v[1] if v[1] else None) for t, v in s1_values[m].items()} for m in s1_values
    }
    members = aggregate.replica_members(tids)
    plan = paired.make_bootstrap_plan(
        {cell: len(members[cell]) for cell in members}, replicates=BOOTSTRAP_B, seed=params["seed"]
    )
    result = paired.paired_contrast(
        "P_minus_B2", "P_FULL", "B2", values_by_model, plan, members, axis=spec.axis, milestone="x"
    )
    assert _close(result.estimate, ref_estimate)
    if ref_estimate is not None:
        ref_low, ref_high = ref_bootstrap_ci(ref_cell_diffs, params["seed"], BOOTSTRAP_B)
        assert _close(result.ci_low, ref_low)
        assert _close(result.ci_high, ref_high)
        assert result.p_two_sided is None  # null symmetry was not established
    else:
        assert result.status == "NOT_EVALUABLE"


def test_random_cases_exercise_both_evaluable_and_not_evaluable_contrasts() -> None:
    """Across the 200 cases both an evaluable and a not-evaluable paired estimate must occur."""
    evaluable = 0
    not_evaluable = 0
    for case in range(CASES):
        params = _random_case(case)
        study = fixtures.make_study(
            params["seed"],
            n_lessons=params["n_lessons"],
            models=("P_FULL", "B2"),
            missing_rate=params["missing_rate"],
            score_grid=params["score_grid"],
        )
        tids = list(study.trajectory_ids)
        values: dict[str, dict[str, tuple[float, int]]] = {}
        for model in ("P_FULL", "B2"):
            values[model] = ref_trajectory_values(
                study.predictions, study.outcomes, model, params["spec"], tids
            )
        estimate, _ = ref_paired_estimate(values["P_FULL"], values["B2"])
        if estimate is None:
            not_evaluable += 1
        else:
            evaluable += 1
    assert evaluable > 0
    assert not_evaluable > 0
