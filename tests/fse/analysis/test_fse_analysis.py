"""FSE-3 analysis pipeline on synthetic fixtures (tests/fse/analysis/synthetic.py)."""

from __future__ import annotations

import csv
import math
from pathlib import Path
from typing import Any

import pytest

from buildarticle.fse import contracts as c
from buildarticle.fse.analysis import costs, longitudinal
from buildarticle.fse.analysis.cli import main
from buildarticle.fse.analysis.pipeline import AnalysisConfig, run_analysis
from buildarticle.fse.stats import metrics, paired, reduced
from buildarticle.fse.stats.records import OutcomeRecord, PredictionRecord
from buildarticle.longitudinal.evaluation_v2 import concordance
from tests.fse.analysis.synthetic import SPECIAL, SPECIAL_OUTCOMES, SPECIAL_P, build_fixture

REPLICATES = 200
PRIMARY = "calendar_days<=100"


def _cfg(paths: dict[str, Path], out: Path, **kw: Any) -> AnalysisConfig:
    return AnalysisConfig(
        trajectories_dir=paths["trajectories"],
        replay_dir=paths["replay"],
        out_dir=out,
        benchmark_json=paths["benchmark"],
        design_json=paths["design"],
        bootstrap_replicates=REPLICATES,
        figure_format="svg",
        **kw,
    )


def _rows(path: Path) -> list[dict[str, str]]:
    with path.open(encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


@pytest.fixture(scope="module")
def study(tmp_path_factory: pytest.TempPathFactory) -> dict[str, Any]:
    root = tmp_path_factory.mktemp("fse3")
    paths = build_fixture(root)
    out = root / "out1"
    results = run_analysis(_cfg(paths, out))
    return {"root": root, "paths": paths, "out": out, "results": results}


def test_concordance_equals_library_and_hand_value(study: dict[str, Any]) -> None:
    out = study["out"]
    tid, k = SPECIAL
    row = next(
        r
        for r in _rows(out / "tables" / "concordance_by_lesson.csv")
        if r["model"] == "P_FULL" and r["trajectory"] == tid and r["lesson_index"] == str(k)
    )
    # Hand value: pairs (1,0.5) (1,0) (1,0) (0.5,0) (0.5,0); tie at 0.5 vs 0.5 earns 0.5.
    assert float(row["credit"]) == 4.5
    assert int(row["pairs"]) == 5
    assert int(row["prediction_ties"]) == 1
    assert int(row["observed_ties"]) == 1
    assert float(row["value"]) == pytest.approx(0.9)

    exposures = [
        r
        for r in _rows(out / "tables" / "outcomes_long.csv")
        if r["trajectory"] == tid and r["lesson_index"] == str(k)
    ]
    subjects = sorted({r["subject"] for r in exposures})
    day = int(exposures[0]["elapsed_day"])
    outs = [
        OutcomeRecord(tid, k, day, s, sum(ys), len(ys))
        for s, ys in zip(subjects, SPECIAL_OUTCOMES, strict=True)
    ]
    preds = [
        PredictionRecord(tid, k, day, s, "P_FULL", p, p, None, "NOT_APPLICABLE", None)
        for s, p in zip(subjects, SPECIAL_P, strict=True)
    ]
    library = metrics.day_concordances(preds, outs, model_key="P_FULL")[0]
    assert library.value == pytest.approx(0.9)
    direct = concordance(
        {s: list(ys) for s, ys in zip(subjects, SPECIAL_OUTCOMES, strict=True)},
        dict(zip(subjects, SPECIAL_P, strict=True)),
    )
    assert direct.value == pytest.approx(0.9)
    check = study["results"]["analysis_A"]["evaluate_primary_crosscheck"]
    assert check["model_lessons_compared"] == 42 * 7
    assert check["mismatches"] == 0


def test_jev_and_b0_never_get_probabilistic_metrics(study: dict[str, Any]) -> None:
    out = study["out"]
    perf = _rows(out / "tables" / "performance_models.csv")
    for r in perf:
        if r["model"] in ("JEV_V2_1", "B0"):
            assert r["probabilistic_status"] == "NOT_APPLICABLE"
            assert r["log_loss"] == "" and r["brier"] == "" and r["ece"] == ""
        else:
            assert r["probabilistic_status"] == "EVALUABLE"
            assert float(r["log_loss"]) > 0
    calib_models = {r["model"] for r in _rows(out / "tables" / "calibration_bins.csv")}
    assert calib_models == {"P_FULL", "B1", "B2", "B3", "DEEPSEEK_PROB"}
    pareto_rows = _rows(out / "tables" / "pareto_points.csv")
    for r in pareto_rows:
        if r["front"].startswith(("log_loss", "brier")) and r["model"] in ("JEV_V2_1", "B0"):
            assert r["x"] == "" and "not a probabilistic model" in r["excluded_reason"]
    ignored = study["results"]["qa"]["predictions"]["index"][
        "probability_ignored_non_probabilistic"
    ]
    assert ignored == {"B0": 42, "JEV_V2_1": 42}
    csv_qa = study["results"]["qa"]["predictions"]["predictions_csv"]
    assert csv_qa["score_semantics_column"] and csv_qa["score_semantics_disagreements"] == {}


def test_macro_is_mean_of_cell_means_and_micro_pools_pairs(study: dict[str, Any]) -> None:
    rows = [
        r
        for r in _rows(study["out"] / "tables" / "longitudinal_groups.csv")
        if r["model"] == "P_FULL" and r["spec"] == PRIMARY
    ]
    traj = {r["group"]: r for r in rows if r["level"] == "trajectory"}
    cells = {}
    for cell in c.ACTIVE_CELLS:
        values = [float(traj[f"{cell}-R{rep}"]["value"]) for rep in c.ACTIVE_REPLICAS]
        cells[cell] = sum(values) / len(values)
        cell_row = next(r for r in rows if r["level"] == "cell" and r["group"] == cell)
        assert float(cell_row["value"]) == pytest.approx(cells[cell], abs=1e-15)
    macro = next(r for r in rows if r["level"] == "macro")
    assert float(macro["value"]) == pytest.approx(sum(cells.values()) / 4, abs=1e-15)
    micro = next(r for r in rows if r["level"] == "micro")
    credit = math.fsum(float(t["credit"]) for t in traj.values())
    pairs = sum(int(t["pairs"]) for t in traj.values())
    assert float(micro["value"]) == pytest.approx(credit / pairs, abs=1e-15)
    profile_a = next(r for r in rows if r["level"] == "profile" and r["group"] == "A")
    assert float(profile_a["value"]) == pytest.approx((cells["A1"] + cells["A2"]) / 2)
    daily = next(r for r in rows if r["level"] == "calendar" and r["group"] == "daily")
    assert float(daily["value"]) == pytest.approx((cells["A1"] + cells["D1"]) / 2)


def test_milestones_filter_on_elapsed_day(study: dict[str, Any]) -> None:
    rows = _rows(study["out"] / "tables" / "longitudinal_groups.csv")

    def lessons(tid: str, spec: str) -> int:
        return next(
            int(r["lessons"])
            for r in rows
            if r["model"] == "P_FULL"
            and r["level"] == "trajectory"
            and r["group"] == tid
            and r["spec"] == spec
        )

    # A2-R1 lessons fall on days 1, 30, 55, 90; A2-R2 on days 1, 10, 49, 51, 100.
    assert lessons("A2-R1", "calendar_days<=50") == 2
    assert lessons("A2-R1", "calendar_days in [51,100]") == 2
    assert lessons("A2-R2", "calendar_days<=50") == 3
    assert lessons("A2-R2", "calendar_days in [51,100]") == 2
    assert lessons("A1-R1", "calendar_days<=50") == 6
    assert lessons("A1-R1", "calendar_days in [51,100]") == 0


def test_lesson_axis_truncated_to_common_support(study: dict[str, Any]) -> None:
    out, results = study["out"], study["results"]
    assert results["design"]["common_lesson_index_support"] == 4
    specs = {r["spec"]: r["status"] for r in _rows(out / "tables" / "milestone_specs.csv")}
    for label in ("lesson_index<=50", "lesson_index<=100", "lesson_index in [1,50]"):
        assert specs[label] == longitudinal.NOT_SUPPORTED
    assert specs["lesson_index<=4"] == longitudinal.SUPPORTED
    rows = _rows(out / "tables" / "longitudinal_groups.csv")
    assert not any(r["spec"] == "lesson_index<=50" for r in rows)
    traj = [r for r in rows if r["spec"] == "lesson_index<=4" and r["level"] == "trajectory"]
    assert traj and all(int(r["lessons"]) == 4 for r in traj)
    curve = _rows(out / "tables" / "cumulative_by_lesson_index.csv")
    assert max(int(r["milestone"]) for r in curve) == 4


def test_paired_difference_sign_and_magnitude() -> None:
    tids = [f"{cell}-R{r}" for cell in c.ACTIVE_CELLS for r in c.ACTIVE_REPLICAS]
    b2 = {
        "A1-R1": 0.7,
        "A1-R2": 0.5,
        "A2-R1": 0.7,
        "A2-R2": 0.7,
        "D1-R1": 0.5,
        "D1-R2": 0.5,
        "D2-R1": 0.6,
        "D2-R2": 0.6,
    }
    values = {
        "P_FULL": dict.fromkeys(tids, 0.8),
        "B2": b2,
        "DEEPSEEK_PROB": dict.fromkeys(tids, 0.9),
    }
    plan = paired.make_bootstrap_plan(dict.fromkeys(c.ACTIVE_CELLS, 2), replicates=500)
    rows = {
        r["name"]: r
        for r in longitudinal.contrast_results(
            values, reduced.primary_milestone(), trajectories=tids, complete=True, plan=plan
        )
    }
    p_b2 = rows["P_minus_B2"]
    # Cell means of P - B2: A1 (0.1+0.3)/2, A2 0.1, D1 0.3, D2 0.2 -> macro 0.2.
    assert p_b2["status"] == paired.EVALUABLE and p_b2["primary"]
    assert p_b2["estimate"] == pytest.approx(0.2)
    assert 0.175 - 1e-12 <= p_b2["ci_low"] <= 0.2 <= p_b2["ci_high"] <= 0.225 + 1e-12
    assert p_b2["p_two_sided"] is None
    p_ds = rows["P_minus_DEEPSEEK_PROB"]
    assert p_ds["estimate"] == pytest.approx(-0.1)
    assert p_ds["ci_low"] == pytest.approx(-0.1) and p_ds["ci_high"] == pytest.approx(-0.1)
    assert rows["P_minus_JEV_V2_1"]["status"] == paired.NOT_EVALUABLE
    assert (
        rows["P_minus_B3"]["status"] == paired.NOT_EVALUABLE and not rows["P_minus_B3"]["primary"]
    )
    incomplete = longitudinal.contrast_results(
        values, reduced.primary_milestone(), trajectories=tids[:-1], complete=False, plan=None
    )
    assert {r["status"] for r in incomplete} == {paired.NOT_EVALUABLE}


def test_pareto_dominance_constructed_case() -> None:
    performance = {"P_FULL": 0.7, "B0": 0.5, "B2": 0.6, "JEV_V2_1": 0.65, "DEEPSEEK_PROB": 0.75}
    summary = [
        {
            "model": "JEV_V2_1",
            "estimated_usd_per_call": 0.001,
            "observed_usd_per_call": None,
            "latency_median_s": 0.5,
        },
        {
            "model": "DEEPSEEK_PROB",
            "estimated_usd_per_call": 0.002,
            "observed_usd_per_call": 0.0015,
            "latency_median_s": 1.0,
        },
    ]
    local = [
        {"model": "P_FULL", "cpu_seconds_per_prediction_median": 0.004,
         "per_call_latency_median_s": 0.004},
        {"model": "B2", "cpu_seconds_per_prediction_median": 0.0002,
         "per_call_latency_median_s": 0.0002},
    ]  # fmt: skip
    prob = {
        "P_FULL": {"log_loss": 0.4, "brier": 0.12},
        "B2": {"log_loss": 0.5, "brier": 0.16},
        "DEEPSEEK_PROB": {"log_loss": 0.35, "brier": 0.11},
    }
    rows, fronts = costs.pareto_rows(performance, prob, summary, local)
    assert set(fronts["concordance_vs_api_usd_estimated_per_inference"]) == {
        "P_FULL",
        "DEEPSEEK_PROB",
    }
    b2 = next(
        r
        for r in rows
        if r["front"] == "concordance_vs_api_usd_estimated_per_inference" and r["model"] == "B2"
    )
    assert b2["on_front"] is False and b2["dominated_by"] == "P_FULL" and b2["x"] == 0.0
    assert set(fronts["concordance_vs_local_cpu_seconds_per_prediction"]) == {"P_FULL", "B2"}
    assert set(fronts["concordance_vs_median_latency_s"]) == {"B2", "P_FULL", "DEEPSEEK_PROB"}
    assert set(fronts["log_loss_vs_api_usd_estimated_per_inference"]) == {
        "P_FULL",
        "DEEPSEEK_PROB",
    }
    observed = {r["model"]: r for r in rows if r["front"].endswith("observed_per_inference")}
    assert observed["JEV_V2_1"]["x"] is None and observed["JEV_V2_1"]["excluded_reason"]


def test_rerun_is_byte_identical_via_cli(study: dict[str, Any]) -> None:
    paths, out1 = study["paths"], study["out"]
    out2 = study["root"] / "out2"
    argv = [
        "--trajectories-dir", str(paths["trajectories"]),
        "--replay-dir", str(paths["replay"]),
        "--out", str(out2),
        "--benchmark-json", str(paths["benchmark"]),
        "--design-json", str(paths["design"]),
        "--bootstrap-replicates", str(REPLICATES),
        "--figure-format", "svg",
    ]  # fmt: skip
    assert main(argv) == 0
    files1 = sorted(p.relative_to(out1).as_posix() for p in out1.rglob("*") if p.is_file())
    files2 = sorted(p.relative_to(out2).as_posix() for p in out2.rglob("*") if p.is_file())
    assert files1 == files2 and "results.json" in files1 and len(files1) > 30
    for rel in files1:
        assert (out1 / rel).read_bytes() == (out2 / rel).read_bytes(), rel


def test_coverage_and_intersection_never_reward_missing(tmp_path: Path) -> None:
    paths = build_fixture(tmp_path, write_commits=False, drop=("DEEPSEEK_PROB", "D1-R2", 3))
    out = tmp_path / "out"
    results = run_analysis(_cfg(paths, out))
    assert results["analysis_A"]["common_intersection_anchors"] == 41
    perf = {
        (r["model"], r["population"]): r for r in _rows(out / "tables" / "performance_models.csv")
    }
    ds = perf[("DEEPSEEK_PROB", "own_coverage")]
    assert int(ds["valid_anchors_model"]) == 41 and int(ds["failures_missing"]) == 1
    assert float(ds["coverage_model"]) == pytest.approx(41 / 42)
    assert int(perf[("P_FULL", "own_coverage")]["anchors_evaluated"]) == 42
    for model in ("P_FULL", "B2", "JEV_V2_1", "DEEPSEEK_PROB"):
        assert int(perf[(model, "common_intersection")]["anchors_evaluated"]) == 41
    status = next(
        r
        for r in _rows(out / "tables" / "anchor_coverage.csv")
        if r["model"] == "DEEPSEEK_PROB" and r["trajectory"] == "D1-R2" and r["lesson_index"] == "3"
    )
    assert status["status"] == "MISSING" and status["in_common_intersection"] == "false"


def test_commit_source_matches_csv_source(study: dict[str, Any]) -> None:
    out3 = study["root"] / "out_commits"
    results = run_analysis(_cfg(study["paths"], out3, predictions_source="commits"))
    assert results["qa"]["predictions"]["source"] == "commit_json"
    cross = study["results"]["qa"]["predictions"]["csv_vs_commits"]
    assert cross["score_mismatches"] == 0 and cross["only_csv"] == 0 and cross["only_commits"] == 0
    for table in ("performance_models.csv", "longitudinal_groups.csv", "paired_contrasts.csv"):
        assert (out3 / "tables" / table).read_bytes() == (
            study["out"] / "tables" / table
        ).read_bytes()


def test_retention_uses_frozen_c4_and_reports_support(study: dict[str, Any]) -> None:
    out, results = study["out"], study["results"]
    verdicts = {(r["run"], r["source"]): r for r in _rows(out / "tables" / "c4_verdicts.csv")}
    assert verdicts[("daily_H50", "observed")]["verdict"] == "NOT_EVALUABLE"
    assert verdicts[("daily_H50", "observed")]["branch"] == "NOT_EVALUABLE_SUPPORT"
    assert ("daily_H50", "intended") in verdicts and ("irregular_all_R2", "observed") in verdicts
    support = _rows(out / "tables" / "c4_support.csv")
    assert support and all(r["min_outcomes_required"] == "60" for r in support)
    assert results["outcomes"]["target_gap_check"]["target_gap_mismatches"] == 0
    assert results["outcomes"]["qa"]["latent_available"] is True
    gap = _rows(out / "tables" / "retention_gap_bins.csv")
    assert {r["scope"] for r in gap} >= {"profile", "calendar", "cell"}


def test_economics_keeps_observed_and_estimated_apart(study: dict[str, Any]) -> None:
    rows = {r["model"]: r for r in _rows(study["out"] / "tables" / "economics_summary.csv")}
    jev, ds = rows["JEV_V2_1"], rows["DEEPSEEK_PROB"]
    assert jev["observed_usd"] == "" and int(jev["observed_unknown_calls"]) == 42
    # Jev: input tokens 1000 + 50k at 0.042 USD per million, output free.
    expected = sum(
        (1000 + 50 * k) * 0.042 / 1e6 for n in (6, 6, 4, 5, 6, 6, 4, 5) for k in range(1, n + 1)
    )
    assert float(jev["estimated_usd"]) == pytest.approx(expected)
    assert float(ds["observed_usd"]) > 0 and float(ds["estimated_usd"]) > 0
    paid_qa = study["results"]["analysis_D"]["paid_calls"]
    assert paid_qa["resolved_columns"]["cost_usd"] == "cost_usd_reported"
    assert paid_qa["resolved_columns"]["lesson_index"] == "lesson"
    assert paid_qa["unresolved_columns"] == []
    local = {r["model"]: r for r in _rows(study["out"] / "tables" / "economics_local.csv")}
    assert local["P_FULL"]["cost_nature"] == "LOCAL_COMPUTE_ESTIMATE"
    assert local["P_FULL"]["cost_usd"] == "" and local["B0"]["cost_nature"] == "UNKNOWN"


def test_refuses_output_inside_inputs(study: dict[str, Any]) -> None:
    paths = study["paths"]
    with pytest.raises(ValueError, match="must not lie inside"):
        run_analysis(_cfg(paths, paths["trajectories"] / "fse3"))
