"""S1 tests: FSE statistical pipeline, validated with synthetic fixtures only (no FSE data exists
yet)."""

from __future__ import annotations

import importlib.util
import json
import math
import random
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

from buildarticle.fse import contracts as c
from buildarticle.fse.stats import (
    aggregate,
    c4_fse,
    economics,
    fixtures,
    metrics,
    milestones,
    paired,
    pareto,
)
from buildarticle.fse.stats.records import OutcomeRecord, PredictionRecord
from buildarticle.longitudinal import scientific_v2 as s2
from buildarticle.longitudinal.contracts import HistoricalEvent

ROOT = Path(__file__).resolve().parents[2]
DESIGN = ROOT / "configs" / "fse" / "design_v1.json"
LP2_SCRIPT = ROOT / "scripts" / "lp2_analysis.py"


def _design() -> dict[str, Any]:
    loaded: dict[str, Any] = json.loads(DESIGN.read_text(encoding="utf-8"))
    return loaded


# ---------------------------------------------------------------------------------------------
# Records
# ---------------------------------------------------------------------------------------------


def test_trajectory_ids_accept_only_study_identifiers() -> None:
    from buildarticle.fse.stats.records import parse_trajectory_id

    assert parse_trajectory_id("A1-R1") == ("A1", 1)
    assert parse_trajectory_id("E2-R3") == ("E2", 3)
    for bad in ("A3-R1", "A1-R4", "A1", "A1-R0", "A1-Rx", "a1-R1"):
        with pytest.raises(ValueError):
            parse_trajectory_id(bad)


def _pred(**overrides: Any) -> PredictionRecord:
    base: dict[str, Any] = {
        "trajectory_id": "A1-R1",
        "lesson_index": 1,
        "elapsed_day": 1,
        "subject_id": "S00",
        "model_key": "P_FULL",
        "score": 0.4,
        "probability": 0.4,
        "cost": 0.01,
        "cost_basis": "MEASURED_LOCAL_CPU",
        "latency_s": 0.002,
    }
    base.update(overrides)
    return PredictionRecord(**base)


def test_prediction_record_rejects_invalid_fields() -> None:
    assert _pred().cell == "A1"
    with pytest.raises(ValueError):
        _pred(probability=1.2)
    with pytest.raises(ValueError):
        _pred(score=float("nan"))
    with pytest.raises(ValueError):
        _pred(cost_basis="MADE_UP")
    with pytest.raises(ValueError):
        _pred(cost=None)  # a measured cost cannot be null
    with pytest.raises(ValueError):
        _pred(cost_basis="UNKNOWN", cost=0.0)  # unknown is null, never zero
    with pytest.raises(ValueError):
        _pred(lesson_index=0)
    with pytest.raises(ValueError):
        _pred(trajectory_id="Z9-R1")


def test_outcome_record_rate_and_count_rules() -> None:
    rec = OutcomeRecord("A1-R1", 3, 3, "S01", errors=1, count=2)
    assert rec.observed_rate == 0.5
    empty = OutcomeRecord("A1-R1", 3, 3, "S02", errors=0, count=0)
    assert empty.observed_rate is None
    with pytest.raises(ValueError):
        OutcomeRecord("A1-R1", 3, 3, "S01", errors=3, count=2)
    with pytest.raises(ValueError):
        OutcomeRecord("A1-R1", 3, 3, "S01", errors=0, count=3)


# ---------------------------------------------------------------------------------------------
# Milestones (both axes, cumulative and disjoint blocks, irregular calendar)
# ---------------------------------------------------------------------------------------------


def test_milestone_and_block_values_match_design_file() -> None:
    design = _design()
    assert list(c.MILESTONES) == design["milestones"]["values"]
    assert [list(b) for b in c.BLOCKS] == design["milestones"]["disjoint_blocks"]
    assert list(milestones.AXES) == design["milestones"]["axes"]
    assert milestones.primary_milestone().milestone == design["primary_endpoint"]["milestone"]
    assert milestones.primary_milestone().axis == "calendar_days"


def test_irregular_calendar_has_fewer_lessons_than_days_by_day_50() -> None:
    days = fixtures.lesson_days(replica=1, calendar="irregular", n_lessons=200)
    c.validate_elapsed_days(days, "irregular")
    spec = milestones.MilestoneSpec(axis="calendar_days", milestone=50)
    members = c.cumulative_members(days, 50)
    assert len(members) < 50
    assert members == list(range(len(members)))  # a prefix, no lesson skipped
    assert all(days[i] <= 50 for i in members)
    assert all(spec.contains(d) == (d <= 50) for d in days)


def test_lesson_axis_membership_is_independent_of_the_calendar() -> None:
    days = fixtures.lesson_days(replica=2, calendar="irregular", n_lessons=200)
    lesson_members = c.cumulative_members(list(range(1, 201)), 50)
    assert lesson_members == list(range(50))  # exactly lessons 1..50 on the lesson axis
    calendar_members = milestones.member_positions(days, milestone=50)
    assert len(calendar_members) < len(lesson_members)


def test_blocks_are_disjoint_on_the_lesson_axis_and_cover_the_horizon() -> None:
    lessons = list(range(1, 201))
    blocks = [set(milestones.member_positions(lessons, block=b)) for b in c.BLOCKS]
    assert sum(len(b) for b in blocks) == 200
    assert set().union(*blocks) == set(range(200))


def test_calendar_blocks_stop_at_day_200_so_late_irregular_lessons_belong_to_no_block() -> None:
    days = fixtures.lesson_days(replica=3, calendar="irregular", n_lessons=200)
    blocks = [set(milestones.member_positions(days, block=b)) for b in c.BLOCKS]
    assert sum(len(b) for b in blocks) == len([d for d in days if d <= 200])
    assert (
        sum(len(b) for b in blocks) < 200
    )  # the irregular calendar reaches day 200 with fewer lessons
    assert all(days[i] <= 200 for b in blocks for i in b)


def test_scalar_and_list_membership_agree_with_contracts() -> None:
    rng = random.Random(5)
    values = sorted(rng.randint(1, 260) for _ in range(120))
    for spec in milestones.standard_milestones():
        listed = set(milestones.member_positions(values, **_spec_kwargs(spec)))
        scalar = {i for i, v in enumerate(values) if spec.contains(v)}
        assert listed == scalar


def _spec_kwargs(spec: milestones.MilestoneSpec) -> dict[str, Any]:
    return {"milestone": spec.milestone} if spec.milestone is not None else {"block": spec.block}


def test_milestone_spec_validation() -> None:
    with pytest.raises(ValueError):
        milestones.MilestoneSpec(axis="weeks", milestone=50)
    with pytest.raises(ValueError):
        milestones.MilestoneSpec(axis="calendar_days")
    with pytest.raises(ValueError):
        milestones.MilestoneSpec(axis="calendar_days", milestone=50, block=(1, 50))
    with pytest.raises(ValueError):
        milestones.MilestoneSpec(axis="calendar_days", block=(50, 1))


# ---------------------------------------------------------------------------------------------
# Metrics wrappers around scientific_v2 (tie rules and joins)
# ---------------------------------------------------------------------------------------------


def _lesson_predictions(scores: dict[str, float], model: str = "P_FULL") -> list[PredictionRecord]:
    return [
        PredictionRecord(
            trajectory_id="A1-R1",
            lesson_index=1,
            elapsed_day=1,
            subject_id=sid,
            model_key=model,
            score=score,
            probability=score,
            cost=None,
            cost_basis="NOT_APPLICABLE",
            latency_s=None,
        )
        for sid, score in scores.items()
    ]


def _lesson_outcomes(errors_by_subject: dict[str, tuple[int, int]]) -> list[OutcomeRecord]:
    return [
        OutcomeRecord("A1-R1", 1, 1, sid, errors=e, count=n)
        for sid, (e, n) in errors_by_subject.items()
    ]


def test_tie_aware_concordance_excludes_observed_ties_and_halves_prediction_ties() -> None:
    # Observed rates: a=1.0, b=0.5, c=0.0, d=0.5 (b and d tie and are excluded).
    # Scores: a=b=0.9 (prediction tie), c=0.1, d=0.2.
    preds = _lesson_predictions({"a": 0.9, "b": 0.9, "c": 0.1, "d": 0.2})
    outs = _lesson_outcomes({"a": (2, 2), "b": (1, 2), "c": (0, 2), "d": (1, 2)})
    (day,) = metrics.day_concordances(preds, outs, model_key="P_FULL")
    assert day.observed_ties == 1
    assert day.prediction_ties == 1
    assert day.pairs == 5
    assert day.credit == pytest.approx(4.5)
    assert day.value == pytest.approx(0.9)


def test_join_requires_exact_key_coverage() -> None:
    preds = _lesson_predictions({"a": 0.5, "b": 0.4})
    outs = _lesson_outcomes({"a": (1, 2)})
    with pytest.raises(ValueError):
        metrics.day_concordances(preds, outs, model_key="P_FULL")
    with pytest.raises(ValueError):
        metrics.expand_to_scored_rows(preds, outs + outs, model_key="P_FULL")


def test_expansion_creates_exercise_rows_and_keeps_unobserved_subjects_out() -> None:
    preds = _lesson_predictions({"a": 0.5, "b": 0.4})
    outs = _lesson_outcomes({"a": (1, 2), "b": (0, 0)})
    rows = metrics.expand_to_scored_rows(preds, outs, model_key="P_FULL")
    ys_a = sorted(r.y for r in rows if r.subject_id == "a")
    assert ys_a == [0, 1]
    ys_b = [r.y for r in rows if r.subject_id == "b"]
    assert ys_b == [None]
    (day,) = s2.day_concordances(rows)
    assert day.n_observed_subjects == 1
    assert day.pairs == 0


def test_secondary_metrics_mark_ordinal_models_not_applicable() -> None:
    ordinal = [
        PredictionRecord(
            trajectory_id="A1-R1",
            lesson_index=1,
            elapsed_day=1,
            subject_id=sid,
            model_key="JEV_V2_1",
            score=score,
            probability=None,
            cost=0.1,
            cost_basis="API_OBSERVED_USD",
            latency_s=1.0,
        )
        for sid, score in (("a", 2.0), ("b", 1.0))
    ]
    outs = _lesson_outcomes({"a": (1, 2), "b": (0, 2)})
    rows = metrics.expand_to_scored_rows(ordinal, outs, model_key="JEV_V2_1")
    result = metrics.secondary_metrics(rows)
    assert result["probabilistic"]["status"] == "NOT_APPLICABLE"
    # Exercise pairs: error a(2.0) vs correct a(2.0) is a tie (0.5); vs correct b(1.0) twice wins
    # (2.0).
    assert result["within_day_auc"]["credit"] == pytest.approx(2.5)
    assert result["within_day_auc"]["pairs"] == 3
    assert result["within_day_auc"]["value"] == pytest.approx(2.5 / 3)


def test_secondary_metrics_probabilistic_block_is_evaluable_for_probabilities() -> None:
    preds = _lesson_predictions({"a": 0.8, "b": 0.2})
    outs = _lesson_outcomes({"a": (2, 2), "b": (0, 2)})
    rows = metrics.expand_to_scored_rows(preds, outs, model_key="P_FULL")
    probabilistic = metrics.secondary_metrics(rows)["probabilistic"]
    assert probabilistic["status"] == "EVALUABLE"
    assert probabilistic["brier"] == pytest.approx((0.2**2 * 2 + 0.2**2 * 2) / 4)


# ---------------------------------------------------------------------------------------------
# Aggregation: trajectory, cell, macro (equal weight per cell), micro (pooled pairs)
# ---------------------------------------------------------------------------------------------


def _agg(tid: str, credit: float, pairs: int) -> aggregate.TrajectoryAggregate:
    cell, replica = tid.split("-R")
    return aggregate.TrajectoryAggregate(
        trajectory_id=tid,
        cell=cell,
        replica=int(replica),
        lessons=10,
        lessons_with_pairs=10 if pairs else 0,
        credit=credit,
        pairs=pairs,
    )


def _all_cells(values: dict[str, tuple[float, int]]) -> dict[str, aggregate.TrajectoryAggregate]:
    out: dict[str, aggregate.TrajectoryAggregate] = {}
    for tid, (credit, pairs) in values.items():
        out[tid] = _agg(tid, credit, pairs)
    return out


def test_macro_gives_equal_weight_to_each_cell_and_micro_pools_pairs() -> None:
    values: dict[str, tuple[float, int]] = {}
    # A1 has many pairs; every other cell has one pair. Each cell is one replica.
    values["A1-R1"] = (900.0, 1000)  # value 0.9
    for cell, value in (("A2", 0.5), ("D1", 0.5), ("D2", 0.5), ("E1", 0.5), ("E2", 0.5)):
        values[f"{cell}-R1"] = (value, 1)
    mm = aggregate.macro_micro(_all_cells(values))
    cell_means = [0.9, 0.5, 0.5, 0.5, 0.5, 0.5]
    assert mm.macro is not None
    assert mm.macro == pytest.approx(sum(cell_means) / 6)  # equal weight per cell, not per pair
    assert mm.micro == pytest.approx((900.0 + 2.5) / 1005)  # pooled over pairs
    assert mm.micro is not None and mm.micro > mm.macro


def test_cell_value_is_the_mean_of_its_replicas_not_their_pooled_value() -> None:
    values = {
        "A1-R1": (0.2 * 1000, 1000),
        "A1-R2": (0.4, 1),
        "A1-R3": (0.6, 1),
    }
    for cell in ("A2", "D1", "D2", "E1", "E2"):
        for r in (1, 2, 3):
            values[f"{cell}-R{r}"] = (0.5, 1)
    mm = aggregate.macro_micro(_all_cells(values))
    a1 = next(s for s in mm.cells if s.cell == "A1")
    assert a1.value == pytest.approx((0.2 + 0.4 + 0.6) / 3)
    assert a1.pooled_value == pytest.approx((200.0 + 0.4 + 0.6) / 1002)
    assert mm.complete is True


def test_missing_cell_yields_no_macro_and_incomplete_flag() -> None:
    values = {f"{cell}-R{r}": (0.5, 1) for cell in c.CELLS for r in (1, 2, 3)}
    for r in (1, 2, 3):
        values.pop(f"E2-R{r}")
    mm = aggregate.macro_micro(_all_cells(values))
    assert mm.macro is None
    assert mm.complete is False


def test_unsupported_replica_keeps_the_cell_but_marks_incomplete() -> None:
    values = {f"{cell}-R{r}": (0.5, 1) for cell in c.CELLS for r in (1, 2, 3)}
    values["D1-R2"] = (0.0, 0)
    mm = aggregate.macro_micro(_all_cells(values))
    d1 = next(s for s in mm.cells if s.cell == "D1")
    assert d1.supported_replicas == 2
    assert mm.macro is not None
    assert mm.complete is False


def test_trajectory_aggregates_pool_lessons_inside_the_milestone_only() -> None:
    preds: list[PredictionRecord] = []
    outs: list[OutcomeRecord] = []
    for k in range(1, 6):
        for sid in ("a", "b"):
            preds.append(
                PredictionRecord(
                    trajectory_id="A1-R1",
                    lesson_index=k,
                    elapsed_day=k,
                    subject_id=sid,
                    model_key="P_FULL",
                    score=0.9 if sid == "a" else 0.1,
                    probability=0.9 if sid == "a" else 0.1,
                    cost=None,
                    cost_basis="NOT_APPLICABLE",
                    latency_s=None,
                )
            )
            outs.append(OutcomeRecord("A1-R1", k, k, sid, errors=2 if sid == "a" else 0, count=2))
    days = metrics.day_concordances(preds, outs, model_key="P_FULL")
    ids = [f"{cell}-R{r}" for cell in c.CELLS for r in (1, 2, 3)]
    aggs = aggregate.trajectory_aggregates(
        days, milestones.MilestoneSpec(axis="lesson_index", milestone=3), ids
    )
    assert aggs["A1-R1"].lessons == 3
    assert aggs["A1-R1"].pairs == 3
    assert aggs["A1-R1"].value == pytest.approx(1.0)
    assert aggs["A2-R1"].value is None
    with pytest.raises(ValueError):
        aggregate.trajectory_aggregates(
            days, milestones.MilestoneSpec(axis="lesson_index", milestone=3), ids[1:]
        )


# ---------------------------------------------------------------------------------------------
# Holm, bootstrap plan, percentile intervals, paired contrasts
# ---------------------------------------------------------------------------------------------


def test_holm_adjustment_on_known_p_values() -> None:
    assert paired.holm_adjust([0.01, 0.04, 0.03]) == pytest.approx([0.03, 0.06, 0.06])
    assert paired.holm_adjust([0.04, 0.03, 0.01, 0.5]) == pytest.approx([0.09, 0.09, 0.04, 0.5])
    assert paired.holm_adjust([0.9, 0.95]) == pytest.approx([1.0, 1.0])
    assert paired.holm_adjust([]) == []


def test_holm_rejects_invalid_p_values() -> None:
    with pytest.raises(ValueError):
        paired.holm_adjust([0.5, 1.5])
    with pytest.raises(ValueError):
        paired.holm_adjust([float("nan")])


def test_bootstrap_plan_is_deterministic_for_a_fixed_seed() -> None:
    sizes = {cell: 3 for cell in c.CELLS}
    first = paired.make_bootstrap_plan(sizes, replicates=500, seed=11)
    second = paired.make_bootstrap_plan(sizes, replicates=500, seed=11)
    other = paired.make_bootstrap_plan(sizes, replicates=500, seed=12)
    assert first == second
    assert first != other


def test_bootstrap_seed_is_the_declared_derivation() -> None:
    assert paired.bootstrap_seed() == c.derive_seed("bootstrap", replica=1)
    assert paired.bootstrap_seed() != c.derive_seed("agenda", replica=1)
    assert paired.bootstrap_seed() != c.derive_seed("calendar_irregular", replica=1)


def test_bootstrap_resamples_the_same_blocks_across_cells() -> None:
    sizes = {cell: 3 for cell in c.CELLS}
    plan = paired.make_bootstrap_plan(sizes, replicates=300, seed=3)
    assert plan.cells == c.CELLS
    assert plan.sizes == (3,) * 6
    assert all(draws == plan.draws[0] for draws in plan.draws)
    for per_cell in plan.draws:
        assert len(per_cell) == 300
        for idx in per_cell:
            assert len(idx) == 3
            assert all(0 <= i < 3 for i in idx)


def test_stratified_bootstrap_keeps_cell_structure_for_constant_cells() -> None:
    members = {cell: (f"{cell}-R1", f"{cell}-R2", f"{cell}-R3") for cell in c.CELLS}
    sizes = {cell: 3 for cell in c.CELLS}
    plan = paired.make_bootstrap_plan(sizes, replicates=400, seed=7)
    minuend = {
        tid: (1.0 if tid.startswith("A1") else 0.0) for ids in members.values() for tid in ids
    }
    subtrahend = {tid: 0.0 for ids in members.values() for tid in ids}
    result = paired.paired_contrast(
        "toy",
        "M",
        "S",
        {"M": minuend, "S": subtrahend},
        plan,
        members,
        axis="lesson_index",
        milestone="x",
    )
    assert result.status == "EVALUABLE"
    assert result.estimate == pytest.approx(1.0 / 6)
    # Each cell resamples only its own replicas: the macro is the same in every replicate.
    assert result.ci_low == pytest.approx(1.0 / 6)
    assert result.ci_high == pytest.approx(1.0 / 6)
    assert result.p_two_sided is None


def test_percentile_interval_uses_order_statistics() -> None:
    dist = [float(i) for i in range(10_000)]
    assert paired.percentile_interval(dist) == (250.0, 9749.0)
    with pytest.raises(ValueError):
        paired.percentile_interval([])


def test_exact_block_sign_flip_p_value() -> None:
    assert paired.exact_block_sign_flip_p([1.0, 1.0, 1.0]) == pytest.approx(0.25)
    assert paired.exact_block_sign_flip_p([0.0, 0.0, 0.0]) == pytest.approx(1.0)


def test_opposing_cell_effects_cancel_within_each_shared_block() -> None:
    members = {cell: tuple(f"{cell}-R{r}" for r in (3, 1, 2)) for cell in c.CELLS}
    plan = paired.make_bootstrap_plan({cell: 3 for cell in c.CELLS}, replicates=400, seed=7)
    values = {
        tid: (1 if cell in c.CELLS[:3] else -1) * (int(tid[-1]) - 2)
        for cell, tids in members.items()
        for tid in tids
    }
    zero = {tid: 0.0 for tid in values}
    result = paired.paired_contrast(
        "x",
        "a",
        "b",
        {"a": values, "b": zero},
        plan,
        members,
        axis="calendar_days",
        milestone="200",
        assume_sign_symmetry=True,
    )
    assert result.estimate == pytest.approx(0.0)
    assert result.ci_low == pytest.approx(0.0)
    assert result.ci_high == pytest.approx(0.0)
    assert result.p_two_sided == pytest.approx(1.0)


def test_replica_block_membership_must_match_across_cells() -> None:
    members = {cell: tuple(f"{cell}-R{r}" for r in (1, 2, 3)) for cell in c.CELLS}
    plan = paired.make_bootstrap_plan({cell: 3 for cell in c.CELLS}, replicates=5, seed=7)
    values = {tid: 0.0 for tids in members.values() for tid in tids}
    members["A1"] = ("A1-R1", "A1-R1", "A1-R3")
    with pytest.raises(ValueError, match="unique replica"):
        paired.paired_contrast(
            "x",
            "a",
            "b",
            {"a": values, "b": values},
            plan,
            members,
            axis="calendar_days",
            milestone="200",
        )
    with pytest.raises(ValueError, match="same positive number"):
        paired.make_bootstrap_plan({"A1": 2, "A2": 3})


def test_reordering_members_does_not_change_replica_pairing() -> None:
    ordered = {cell: tuple(f"{cell}-R{r}" for r in (1, 2, 3)) for cell in c.CELLS}
    reordered = {
        cell: tuple(reversed(ids)) if i % 2 else ids
        for i, (cell, ids) in enumerate(ordered.items())
    }
    values = {tid: (int(tid[-1]) - 2) / 2 for ids in ordered.values() for tid in ids}
    zeros = {tid: 0.0 for tid in values}
    plan = paired.make_bootstrap_plan({cell: 3 for cell in c.CELLS}, replicates=100, seed=11)
    args = ("x", "a", "b", {"a": values, "b": zeros}, plan)
    one = paired.paired_contrast(*args, ordered, axis="lesson_index", milestone="200")
    two = paired.paired_contrast(*args, reordered, axis="lesson_index", milestone="200")
    assert (one.estimate, one.ci_low, one.ci_high) == (two.estimate, two.ci_low, two.ci_high)


def test_inference_is_not_evaluable_without_explicit_null_symmetry() -> None:
    members = {cell: tuple(f"{cell}-R{r}" for r in (1, 2, 3)) for cell in c.CELLS}
    values = {tid: 0.2 for tids in members.values() for tid in tids}
    zeros = {tid: 0.0 for tid in values}
    plan = paired.make_bootstrap_plan({cell: 3 for cell in c.CELLS}, replicates=20, seed=1)
    result = paired.paired_contrast(
        "x",
        "a",
        "b",
        {"a": values, "b": zeros},
        plan,
        members,
        axis="calendar_days",
        milestone="200",
    )
    assert result.estimate == pytest.approx(0.2)
    assert result.p_two_sided is None
    assert result.p_holm is None and result.holm_rejects is None
    assert result.adjusted is False


def test_absent_paid_arms_are_not_evaluable_and_remain_in_holm_family() -> None:
    members = {cell: tuple(f"{cell}-R{r}" for r in (1, 2, 3)) for cell in c.CELLS}
    tids = [tid for ids in members.values() for tid in ids]
    values = {"P_FULL": dict.fromkeys(tids, 0.2), "B2": dict.fromkeys(tids, 0.0)}
    plan = paired.make_bootstrap_plan({cell: 3 for cell in c.CELLS}, replicates=20, seed=1)
    results = paired.primary_contrasts(
        values, plan, members, axis="calendar_days", milestone="200", assume_sign_symmetry=True
    )
    first, deepseek, jev = results
    assert first.status == paired.EVALUABLE
    assert first.p_two_sided == pytest.approx(0.25)
    assert first.p_holm == pytest.approx(0.75)  # three planned tests, unavailable arms count as 1
    assert first.adjusted is True
    for result, model in ((deepseek, "DEEPSEEK_PROB"), (jev, "JEV_V2_1")):
        assert result.status == paired.NOT_EVALUABLE
        assert model in (result.reason or "")
        assert result.estimate is None and result.p_two_sided is None
        assert result.p_holm is None and result.holm_rejects is None
        assert result.adjusted is False


def test_primary_without_assumptions_has_no_adjusted_results() -> None:
    members = {cell: tuple(f"{cell}-R{r}" for r in (1, 2, 3)) for cell in c.CELLS}
    tids = [tid for ids in members.values() for tid in ids]
    values = {
        model: dict.fromkeys(tids, 0.1) for model in ("P_FULL", "B2", "DEEPSEEK_PROB", "JEV_V2_1")
    }
    plan = paired.make_bootstrap_plan({cell: 3 for cell in c.CELLS}, replicates=10, seed=2)
    results = paired.primary_contrasts(values, plan, members, axis="calendar_days", milestone="200")
    assert all(not r.adjusted and r.p_holm is None and r.holm_rejects is None for r in results)


def _synthetic_values(
    seed: int,
) -> tuple[
    fixtures.SyntheticStudy,
    dict[str, dict[str, float | None]],
    dict[str, tuple[str, ...]],
    dict[str, dict[str, float]],
]:
    study = fixtures.make_study(seed, models=("P_FULL", "B2", "DEEPSEEK_PROB", "JEV_V2_1"))
    spec = milestones.primary_milestone()
    values: dict[str, dict[str, float | None]] = {}
    macros: dict[str, dict[str, float]] = {}
    for model in ("P_FULL", "B2", "DEEPSEEK_PROB", "JEV_V2_1"):
        days = metrics.day_concordances(study.predictions, study.outcomes, model_key=model)
        aggs = aggregate.trajectory_aggregates(days, spec, study.trajectory_ids)
        values[model] = {tid: a.value for tid, a in aggs.items()}
        mm = aggregate.macro_micro(aggs)
        assert mm.macro is not None
        macros[model] = {"macro": mm.macro}
    members = aggregate.replica_members(study.trajectory_ids)
    return study, values, members, macros


def test_paired_estimate_equals_difference_of_macros_when_complete() -> None:
    _, values, members, macros = _synthetic_values(21)
    plan = paired.make_bootstrap_plan(
        {k: len(v) for k, v in members.items()}, replicates=200, seed=1
    )
    result = paired.paired_contrast(
        "P_minus_B2", "P_FULL", "B2", values, plan, members, axis="calendar_days", milestone="200"
    )
    assert result.status == "EVALUABLE"
    assert result.estimate is not None
    assert result.estimate == pytest.approx(
        macros["P_FULL"]["macro"] - macros["B2"]["macro"], abs=1e-12
    )


def test_primary_contrasts_use_holm_across_the_family() -> None:
    _, values, members, _ = _synthetic_values(22)
    plan = paired.make_bootstrap_plan(
        {k: len(v) for k, v in members.items()}, replicates=1000, seed=2
    )
    results = paired.primary_contrasts(
        values, plan, members, axis="calendar_days", milestone="200", assume_sign_symmetry=True
    )
    assert [r.name for r in results] == list(paired.PRIMARY_CONTRAST_NAMES)
    raw = [r.p_two_sided for r in results]
    assert all(r.p_holm is not None and r.p_two_sided is not None for r in results)
    expected = paired.holm_adjust([float(p) for p in raw if p is not None])
    assert [r.p_holm for r in results] == pytest.approx(expected)
    assert all(r.adjusted for r in results)
    assert all(
        r.holm_rejects == (r.p_holm is not None and r.p_holm <= paired.HOLM_ALPHA) for r in results
    )


def test_primary_contrast_is_not_evaluable_when_a_trajectory_is_missing() -> None:
    _, values, members, _ = _synthetic_values(23)
    values["P_FULL"] = {tid: v for tid, v in values["P_FULL"].items() if tid != "A2-R1"}
    plan = paired.make_bootstrap_plan(
        {k: len(v) for k, v in members.items()}, replicates=100, seed=2
    )
    result = paired.paired_contrast(
        "P_minus_B2", "P_FULL", "B2", values, plan, members, axis="calendar_days", milestone="200"
    )
    assert result.status == "NOT_EVALUABLE"
    assert result.estimate is None
    assert result.reason is not None and "A2-R1" in result.reason


def test_primary_design_constants_match_the_design_file() -> None:
    design = _design()
    assert design["uncertainty"]["replicates"] == paired.BOOTSTRAP_REPLICATES
    assert design["primary_endpoint"]["contrasts"] == list(paired.PRIMARY_CONTRAST_NAMES)
    assert "paired replica blocks" in design["uncertainty"]["method"]
    assert design["competitors"]["B2"]["label"].startswith("smoothed frequency")
    keys = {"P_FULL", "B2", "DEEPSEEK_PROB", "JEV_V2_1"}
    assert keys <= set(design["competitors"])
    assert paired.PRIMARY_CONTRASTS == (
        ("P_FULL", "B2"),
        ("P_FULL", "DEEPSEEK_PROB"),
        ("P_FULL", "JEV_V2_1"),
    )


# ---------------------------------------------------------------------------------------------
# C4-V2 for the FSE: every verdict branch and boundary
# ---------------------------------------------------------------------------------------------

CFG = c4_fse.C4Config()


@pytest.mark.parametrize(
    ("support_ok", "interaction", "f_d", "stratified", "expected"),
    [
        (False, 0.5, 0.5, 0.5, ("NOT_EVALUABLE", "NOT_EVALUABLE_SUPPORT")),
        (True, None, None, None, ("NOT_EVALUABLE", "NOT_EVALUABLE_UNDEFINED")),
        (True, 0.05, 0.03, 0.001, ("MET", "MET")),  # both minima reached exactly
        (True, 0.2, 0.4, 0.2, ("MET", "MET")),
        (
            True,
            0.2,
            0.4,
            0.0,
            ("INCONCLUSIVE", "INCONCLUSIVE_NOT_STRATIFIED"),
        ),  # stratified not > 0
        (True, 0.2, 0.4, None, ("INCONCLUSIVE", "INCONCLUSIVE_NOT_STRATIFIED")),
        (True, 0.2, 0.029, 0.1, ("INCONCLUSIVE", "INCONCLUSIVE_BELOW_MINIMUM")),  # F_D below 0.03
        (True, 0.049, 0.4, 0.1, ("INCONCLUSIVE", "INCONCLUSIVE_BELOW_MINIMUM")),  # I below 0.05
        (True, -0.01, 0.4, 0.1, ("NOT_MET", "NOT_MET_INTERACTION_NEGATIVE")),
        (True, 0.2, 0.0, 0.1, ("NOT_MET", "NOT_MET_F_D_NONPOSITIVE")),
        (True, 0.0, -0.1, 0.1, ("NOT_MET", "NOT_MET_F_D_NONPOSITIVE")),
        (True, 0.0, 0.01, 0.0, ("INCONCLUSIVE", "INCONCLUSIVE_BELOW_MINIMUM")),
    ],
)
def test_decision_rule_covers_every_branch_and_boundary(
    support_ok: bool,
    interaction: float | None,
    f_d: float | None,
    stratified: float | None,
    expected: tuple[str, str],
) -> None:
    got = c4_fse.decide(
        support_ok=support_ok,
        interaction=interaction,
        f_d=f_d,
        stratified=stratified,
        config=CFG,
    )
    assert got == expected


def _frozen_verdict(
    support_ok: bool,
    interaction: float | None,
    fd: float | None,
    stratified: float | None,
    thr: float = 0.05,
    fd_min: float = 0.03,
) -> str:
    """Literal transcription of scripts/lp2_analysis.py lines 328-335 (kept as text, not
    imported)."""
    if not support_ok or interaction is None:
        verdict = "NOT_EVALUABLE"
    elif interaction >= thr and fd is not None and fd >= fd_min and (stratified or 0) > 0:
        verdict = "MET"
    elif interaction < 0 or (fd is not None and fd <= 0):
        verdict = "NOT_MET"
    else:
        verdict = "INCONCLUSIVE"
    return verdict


def test_decision_rule_matches_the_frozen_lp2_lines_on_a_dense_grid() -> None:
    values = (-0.1, 0.0, 0.029, 0.03, 0.049, 0.05, 0.2, 0.4)
    stratified_values: tuple[float | None, ...] = (None, -0.1, 0.0, 0.1)
    checked = 0
    for support_ok in (True, False):
        for interaction in (None, *values):
            for fd in (None, *values):
                for stratified in stratified_values:
                    mine = c4_fse.decide(
                        support_ok=support_ok,
                        interaction=interaction,
                        f_d=fd,
                        stratified=stratified,
                        config=CFG,
                    )[0]
                    assert mine == _frozen_verdict(support_ok, interaction, fd, stratified)
                    checked += 1
    assert checked == 2 * 9 * 9 * 4


def test_not_evaluable_takes_precedence_over_not_met() -> None:
    got = c4_fse.decide(support_ok=False, interaction=-0.5, f_d=-0.5, stratified=-0.5, config=CFG)
    assert got == ("NOT_EVALUABLE", "NOT_EVALUABLE_SUPPORT")


def _gap_driven_records(
    cell: str,
    p_short: float,
    p_long: float,
    p_first: float,
    *,
    replicas: tuple[int, ...] = (1, 2, 3),
    n_lessons: int = 50,
    seed: int = 0,
) -> list[OutcomeRecord]:
    """Daily records whose error probability depends on the target gap (scripted, seeded)."""
    rng = random.Random(seed)
    out: list[OutcomeRecord] = []
    for replica in replicas:
        last: dict[str, int] = {}
        agenda = fixtures.agenda(replica, n_lessons)
        for k, subjects in enumerate(agenda, start=1):
            for sid in subjects:
                if sid not in last:
                    p = p_first
                else:
                    gap = k - last[sid]
                    p = p_short if 1 <= gap <= 3 else p_long
                errors = sum(1 for _ in range(2) if rng.random() < p)
                out.append(OutcomeRecord(f"{cell}-R{replica}", k, k, sid, errors=errors, count=2))
                last[sid] = k
    return out


def test_c4_met_on_a_scripted_interaction() -> None:
    a = _gap_driven_records("A1", p_short=0.10, p_long=0.30, p_first=0.2, seed=1)
    d = _gap_driven_records("D1", p_short=0.10, p_long=0.50, p_first=0.2, seed=2)
    result = c4_fse.c4_fse_verdict(a, d, horizon_lessons=50)
    assert result.verdict == "MET"
    assert result.branch == "MET"
    assert result.period_split == 25
    assert result.interaction is not None and result.interaction > 0.05


def test_c4_not_met_when_the_interaction_is_negative() -> None:
    a = _gap_driven_records("A1", p_short=0.10, p_long=0.60, p_first=0.2, seed=3)
    d = _gap_driven_records("D1", p_short=0.10, p_long=0.30, p_first=0.2, seed=4)
    result = c4_fse.c4_fse_verdict(a, d, horizon_lessons=50)
    assert result.verdict == "NOT_MET"
    assert result.branch == "NOT_MET_INTERACTION_NEGATIVE"


def test_c4_not_met_when_f_d_is_nonpositive_and_interaction_is_not_negative() -> None:
    a = _gap_driven_records("A1", p_short=0.50, p_long=0.10, p_first=0.2, seed=5)
    d = _gap_driven_records("D1", p_short=0.50, p_long=0.30, p_first=0.2, seed=6)
    result = c4_fse.c4_fse_verdict(a, d, horizon_lessons=50)
    assert result.f_d is not None and result.f_d < 0
    assert result.verdict == "NOT_MET"
    assert result.branch == "NOT_MET_F_D_NONPOSITIVE"


def test_c4_not_evaluable_when_a_gap_cell_is_short() -> None:
    a = _gap_driven_records(
        "A1", p_short=0.1, p_long=0.3, p_first=0.2, replicas=(1,), n_lessons=6, seed=7
    )
    d = _gap_driven_records(
        "D1", p_short=0.1, p_long=0.5, p_first=0.2, replicas=(1,), n_lessons=6, seed=8
    )
    result = c4_fse.c4_fse_verdict(a, d, horizon_lessons=6)
    assert result.verdict == "NOT_EVALUABLE"
    assert result.branch == "NOT_EVALUABLE_SUPPORT"
    assert result.support_ok is False


def test_c4_support_boundary_is_at_the_configured_minimum() -> None:
    a = _gap_driven_records("A1", p_short=0.1, p_long=0.3, p_first=0.2, seed=9)
    d = _gap_driven_records("D1", p_short=0.1, p_long=0.5, p_first=0.2, seed=10)
    measured = c4_fse.c4_fse_verdict(a, d, horizon_lessons=50)
    smallest = min(min(s.short_outcomes, s.long_outcomes) for s in measured.support)
    at_minimum = c4_fse.c4_fse_verdict(
        a, d, horizon_lessons=50, config=c4_fse.C4Config(min_outcomes=smallest)
    )
    above_minimum = c4_fse.c4_fse_verdict(
        a, d, horizon_lessons=50, config=c4_fse.C4Config(min_outcomes=smallest + 1)
    )
    assert at_minimum.support_ok is True
    assert above_minimum.support_ok is False
    assert above_minimum.branch == "NOT_EVALUABLE_SUPPORT"


def test_c4_undefined_interaction_is_not_evaluable() -> None:
    a = [OutcomeRecord("A1-R1", k, k, "S00", errors=1, count=2) for k in range(1, 6)]
    d = [OutcomeRecord("D1-R1", k, k, "S00", errors=1, count=2) for k in range(1, 6)]
    result = c4_fse.c4_fse_verdict(a, d, horizon_lessons=5, config=c4_fse.C4Config(min_outcomes=0))
    assert result.interaction is None
    assert result.branch == "NOT_EVALUABLE_UNDEFINED"


def test_c4_rejects_duplicate_and_one_sided_inputs() -> None:
    a = _gap_driven_records(
        "A1", p_short=0.1, p_long=0.3, p_first=0.2, replicas=(1,), n_lessons=10, seed=12
    )
    with pytest.raises(ValueError):
        c4_fse.c4_fse_verdict(a + a[:1], a, horizon_lessons=10)
    with pytest.raises(ValueError):
        c4_fse.c4_fse_verdict(a, [], horizon_lessons=10)


def _load_frozen_lp2() -> ModuleType:
    spec = importlib.util.spec_from_file_location("lp2_analysis_readonly", LP2_SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _as_frozen_events(records: list[OutcomeRecord]) -> list[HistoricalEvent]:
    """Exercise events in the frozen schema; expansion written independently of the port."""
    events: list[HistoricalEvent] = []
    for rec in sorted(records, key=lambda r: (r.lesson_index, r.subject_id)):
        ys: list[int | None] = [1] * rec.errors + [0] * (rec.count - rec.errors)
        ys += [None] * (c.EXERCISES_PER_SUBJECT - rec.count)
        for pos, y in enumerate(ys):
            status = {1: "INCORRECT", 0: "CORRECT", None: "NOT_ASSESSABLE"}[y]
            events.append(
                HistoricalEvent(
                    event_id=f"{rec.trajectory_id}|{rec.lesson_index}|{rec.subject_id}|{pos}",
                    trajectory_id=rec.trajectory_id,
                    lesson_id=f"{rec.trajectory_id}|L{rec.lesson_index}",
                    day=rec.lesson_index,
                    position=pos,
                    t_seconds=(rec.elapsed_day - 1) * c.DAY_S + c.LESSON_TIME_OFFSET_S + pos * 60,
                    target_subject=rec.subject_id,
                    all_tags=(rec.subject_id,),
                    exercise_id=f"{rec.subject_id}-{pos}",
                    y=y,
                    outcome_status=status,  # type: ignore[arg-type]
                    duration_s=60.0,
                )
            )
    return events


@pytest.mark.parametrize("case", range(40))
def test_c4_port_reproduces_the_frozen_lp2_verdict_on_synthetic_cases(case: int) -> None:
    """Read-only cross-check against scripts/lp2_analysis.py:c4_analysis (same inputs, same
    outputs).

    The frozen strata are hard-wired to lessons 1-25 and 26-50, so the stratified value is compared
    only at the 50-lesson horizon. Shorter cases compare the verdict, support and F/I values, which
    do not depend on the strata.
    """
    lp2 = _load_frozen_lp2()
    rng = random.Random(1000 + case)
    p_short = rng.choice([0.05, 0.15, 0.3, 0.5])
    p_long_a = rng.choice([0.05, 0.2, 0.35, 0.6])
    p_long_d = rng.choice([0.05, 0.2, 0.35, 0.6])
    replicas = (1, 2, 3) if case % 2 == 0 else (1,)
    n_lessons = 50 if case % 5 else 8  # some cases are too short to be supported
    records_a = _gap_driven_records(
        "A1", p_short, p_long_a, 0.2, replicas=replicas, n_lessons=n_lessons, seed=case
    )
    records_d = _gap_driven_records(
        "D1", p_short, p_long_d, 0.2, replicas=replicas, n_lessons=n_lessons, seed=case + 500
    )
    mine = c4_fse.c4_fse_verdict(records_a, records_d, horizon_lessons=n_lessons)

    all_records = records_a + records_d
    events_by_tid: dict[str, list[HistoricalEvent]] = {}
    profile_of: dict[str, str] = {}
    for tid in sorted({r.trajectory_id for r in all_records}):
        events_by_tid[tid] = _as_frozen_events([r for r in all_records if r.trajectory_id == tid])
        profile_of[tid] = "A" if tid.startswith("A") else "D"
    rule: dict[str, Any] = {
        "short_gap_days": [1, 3],
        "long_gap_min_days": 4,
        "min_assessable_per_cell": 60,
        "min_relevant_interaction": 0.05,
        "min_F_D": 0.03,
        "bootstrap_seed": 1,
        "bootstrap_replicates": 0,  # the descriptive bootstrap is not part of the verdict
    }
    frozen = lp2.c4_analysis(events_by_tid, profile_of, {}, rule)

    assert frozen["verdict"] == mine.verdict
    assert frozen["support_ok"] == mine.support_ok
    assert _close(frozen["F_A"], mine.f_a)
    assert _close(frozen["F_D"], mine.f_d)
    assert _close(frozen["I_forgetting"], mine.interaction)
    if n_lessons == 50:
        assert _close(frozen["I_stratified_period_x_depth"], mine.stratified_interaction)


def _close(a: float | None, b: float | None) -> bool:
    if a is None or b is None:
        return a is None and b is None
    return math.isclose(a, b, rel_tol=0.0, abs_tol=1e-12)


# ---------------------------------------------------------------------------------------------
# Pareto frontiers
# ---------------------------------------------------------------------------------------------


def test_dominance_requires_no_worse_on_both_axes_and_one_strict() -> None:
    a = pareto.Point("a", x=1.0, y=0.8)
    b = pareto.Point("b", x=2.0, y=0.7)
    tie = pareto.Point("t", x=1.0, y=0.8)
    assert pareto.dominates(a, b) is True
    assert pareto.dominates(b, a) is False
    assert pareto.dominates(a, tie) is False  # identical points do not dominate each other
    assert pareto.dominates(tie, a) is False
    assert pareto.dominates(pareto.Point("c", x=1.0, y=0.9), a) is True


def test_performance_cost_front_keeps_the_non_dominated_points() -> None:
    points = [
        pareto.Point("cheap_weak", x=0.1, y=0.55),
        pareto.Point("mid", x=1.0, y=0.70),
        pareto.Point("dominated", x=1.2, y=0.65),  # worse than mid on both axes
        pareto.Point("costly_strong", x=3.0, y=0.80),
        pareto.Point("costly_tie", x=3.0, y=0.80),
    ]
    front = [p.label for p in pareto.performance_cost_front(points)]
    assert front == ["cheap_weak", "mid", "costly_strong", "costly_tie"]
    explained = pareto.dominated_by(points, x_sense="min", y_sense="max")
    assert explained == {"dominated": ["mid"]}


def test_performance_latency_front_uses_latency_as_the_minimised_axis() -> None:
    points = [
        pareto.Point("fast", x=0.01, y=0.60),
        pareto.Point("slow_good", x=5.0, y=0.80),
        pareto.Point("slow_bad", x=6.0, y=0.70),
    ]
    assert [p.label for p in pareto.performance_latency_front(points)] == ["fast", "slow_good"]


def test_loss_cost_front_minimises_loss_and_cost() -> None:
    points = [
        pareto.Point("p", x=1.0, y=0.50),
        pareto.Point("b2", x=2.0, y=0.60),
        pareto.Point("b1", x=0.5, y=0.70),
    ]
    assert [p.label for p in pareto.loss_cost_front(points)] == ["p", "b1"]


def test_frontier_refuses_mixed_cost_units_and_bad_points() -> None:
    with pytest.raises(ValueError):
        pareto.performance_cost_front(
            [
                pareto.Point("cpu", x=0.01, y=0.6, x_unit="cpu_seconds"),
                pareto.Point("usd", x=0.02, y=0.7, x_unit="usd"),
            ]
        )
    with pytest.raises(ValueError):
        pareto.pareto_front([pareto.Point("a", x=1.0, y=1.0), pareto.Point("a", x=2.0, y=2.0)])
    with pytest.raises(ValueError):
        pareto.pareto_front([pareto.Point("a", x=float("nan"), y=1.0)])


def test_probabilistic_points_exclude_ordinal_models() -> None:
    entries: dict[str, dict[str, object]] = {
        "P_FULL": {
            "status": "EVALUABLE",
            "log_loss": 0.5,
            "brier": 0.2,
            "cost_cpu": 0.002,
            "cost_unit": "cpu_seconds",
        },
        "JEV_V2_1": {
            "status": "NOT_APPLICABLE",
            "log_loss": None,
            "brier": None,
            "cost_cpu": 0.1,
            "cost_unit": "usd",
        },
    }
    points, excluded = pareto.probabilistic_points(
        entries, loss_key="log_loss", cost_key="cost_cpu"
    )
    assert [p.label for p in points] == ["P_FULL"]
    assert excluded == ["JEV_V2_1"]


# ---------------------------------------------------------------------------------------------
# Economics
# ---------------------------------------------------------------------------------------------


def test_call_rows_collapse_subject_rows_and_reject_disagreement() -> None:
    base = dict(trajectory_id="A1-R1", lesson_index=1, elapsed_day=1, model_key="P_FULL")
    same = [
        _pred(subject_id="S00", cost=0.02, latency_s=0.5, **base),
        _pred(subject_id="S01", cost=0.02, latency_s=0.5, **base),
    ]
    rows = economics.call_rows(same)
    assert len(rows) == 1
    assert rows[0].subject_scores == 2
    differing = [
        _pred(subject_id="S00", cost=0.02, latency_s=0.5, **base),
        _pred(subject_id="S01", cost=0.03, latency_s=0.5, **base),
    ]
    with pytest.raises(ValueError):
        economics.call_rows(differing)


def test_costs_of_different_bases_are_never_totalled_together() -> None:
    cpu = economics.call_rows([_pred(subject_id="S00", cost=0.01, latency_s=0.1)])
    usd = economics.call_rows(
        [
            _pred(
                subject_id="S00",
                cost=0.5,
                cost_basis="API_OBSERVED_USD",
                latency_s=1.0,
                model_key="JEV_V2_1",
            )
        ]
    )
    with pytest.raises(ValueError):
        economics.summarize([*cpu, *usd], model_key="X", scope="mixed")
    assert economics.summarize(cpu, model_key="P_FULL", scope="cpu").cost_unit == "cpu_seconds"
    assert (
        economics.summarize(usd, model_key="JEV_V2_1", scope="usd").cost_kind == "OBSERVED_INVOICE"
    )


def test_unknown_cost_is_never_summed_as_zero() -> None:
    rows = economics.call_rows(
        [
            _pred(
                lesson_index=1,
                elapsed_day=1,
                subject_id="S00",
                cost=None,
                cost_basis="SUBSCRIPTION_UNKNOWN",
                latency_s=2.0,
                model_key="HAIKU",
            ),
            _pred(
                lesson_index=2,
                elapsed_day=2,
                subject_id="S00",
                cost=None,
                cost_basis="SUBSCRIPTION_UNKNOWN",
                latency_s=2.0,
                model_key="HAIKU",
            ),
        ]
    )
    summary = economics.summarize(rows, model_key="HAIKU", scope="all")
    assert summary.total is None
    assert summary.unknown_calls == 2
    assert summary.cost_kind == "UNKNOWN"


def test_latency_summary_on_a_known_sample() -> None:
    summary = economics.latency_summary([float(v) for v in range(1, 11)])
    assert summary["n"] == 10
    assert summary["mean_s"] == pytest.approx(5.5)
    assert summary["median_s"] == pytest.approx(5.5)
    assert summary["p95_s"] == pytest.approx(9.55)
    assert summary["max_s"] == 10.0
    assert summary["throughput_calls_per_s"] == pytest.approx(10 / 55)
    empty = economics.latency_summary([])
    assert empty["n"] == 0 and empty["p95_s"] is None


def test_primary_report_carries_seed_convention_and_width_note() -> None:
    _, values, members, _ = _synthetic_values(24)
    plan = paired.make_bootstrap_plan({k: len(v) for k, v in members.items()}, replicates=100)
    results = paired.primary_contrasts(values, plan, members, axis="calendar_days", milestone="200")
    report = paired.primary_report(results, plan)
    assert report["bootstrap"]["seed"] == c.derive_seed("bootstrap", replica=1)
    assert report["bootstrap"]["replicates"] == 100
    assert "degenerate" in report["note"]
    assert [row["name"] for row in report["contrasts"]] == list(paired.PRIMARY_CONTRAST_NAMES)


def test_per_lesson_index_sums_over_trajectories() -> None:
    study = fixtures.make_study(
        33, replicas=(1,), cells=("A1", "D1"), models=("P_FULL",), n_lessons=5
    )
    rows = economics.call_rows(study.predictions)
    per_k = economics.per_lesson_index(rows, "P_FULL")
    assert [s.calls for s in per_k] == [2, 2, 2, 2, 2]  # one call per trajectory per lesson index
    assert sum(s.total or 0.0 for s in per_k) == pytest.approx(sum(r.cost or 0.0 for r in rows))


def test_cumulative_costs_grow_with_each_milestone() -> None:
    study = fixtures.make_study(31, replicas=(1,), cells=("A1", "A2"), models=("P_FULL",))
    rows = economics.call_rows(study.predictions)
    specs = [
        milestones.MilestoneSpec(axis="lesson_index", milestone=m) for m in (50, 100, 150, 200)
    ]
    cumulative = economics.cumulative_to_milestones(rows, "P_FULL", specs)
    calls = [s.calls for s in cumulative]
    assert calls == sorted(calls)
    assert calls[-1] == len(rows)
    totals = [s.total for s in cumulative]
    assert all(t is not None for t in totals)
    assert totals == sorted(t for t in totals if t is not None)
