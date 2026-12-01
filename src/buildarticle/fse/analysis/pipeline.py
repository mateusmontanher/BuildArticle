"""FSE-3 analysis orchestration: reads FSE-1/FSE-2 outputs, writes tables, figures, results.json.

Deterministic and re-runnable: no clock, no randomness beyond the frozen bootstrap seed, sorted
iteration everywhere; identical inputs give byte-identical outputs. Writes only under ``out_dir``
and refuses an output directory inside either input directory.
"""

from __future__ import annotations

import hashlib
import math
import platform
import subprocess
from collections import defaultdict
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Final

from buildarticle.fse import contracts as c
from buildarticle.fse.analysis import costs, longitudinal, performance, retention
from buildarticle.fse.analysis.figures import Plot, backend, write_plots
from buildarticle.fse.analysis.inputs import (
    MODELS,
    PAID_MODELS,
    PROBABILISTIC_MODELS,
    Exposure,
    InputLog,
    PredRow,
    expected_lessons,
    frozen_rates,
    load_json,
    load_paid_calls_csv,
    load_predictions_csv,
    load_replay_json,
    load_trajectories,
)
from buildarticle.fse.analysis.io import OutputWriter, csv_text, json_text, sha256_bytes
from buildarticle.fse.stats import paired, reduced
from buildarticle.fse.stats.milestones import AXIS_CALENDAR_DAYS, AXIS_LESSON_INDEX
from buildarticle.longitudinal import scientific_v2 as s2

SCHEMA: Final = "fse3-analysis-results-v1"
REPO_ROOT: Final = Path(__file__).resolve().parents[4]
DEFAULT_PROVIDERS: Final = REPO_ROOT / "configs" / "fse" / "providers_v1.json"
DEFAULT_DESIGN: Final = REPO_ROOT / "configs" / "fse" / "design_100day_v1.json"
CODE_FILES: Final[tuple[str, ...]] = (
    "src/buildarticle/fse/analysis/__init__.py",
    "src/buildarticle/fse/analysis/io.py",
    "src/buildarticle/fse/analysis/inputs.py",
    "src/buildarticle/fse/analysis/performance.py",
    "src/buildarticle/fse/analysis/longitudinal.py",
    "src/buildarticle/fse/analysis/retention.py",
    "src/buildarticle/fse/analysis/costs.py",
    "src/buildarticle/fse/analysis/figures.py",
    "src/buildarticle/fse/analysis/pipeline.py",
    "src/buildarticle/fse/analysis/cli.py",
    "scripts/fse_analysis.py",
    "src/buildarticle/fse/contracts.py",
    "src/buildarticle/fse/stats/records.py",
    "src/buildarticle/fse/stats/metrics.py",
    "src/buildarticle/fse/stats/milestones.py",
    "src/buildarticle/fse/stats/aggregate.py",
    "src/buildarticle/fse/stats/paired.py",
    "src/buildarticle/fse/stats/reduced.py",
    "src/buildarticle/fse/stats/c4_fse.py",
    "src/buildarticle/fse/stats/economics.py",
    "src/buildarticle/fse/stats/pareto.py",
    "src/buildarticle/fse/replay/local.py",
    "src/buildarticle/longitudinal/scientific_v2.py",
    "src/buildarticle/longitudinal/evaluation_v2.py",
    "src/buildarticle/longitudinal/simulator/c4_diagnostics_v2.py",
    "src/buildarticle/longitudinal/figures.py",
)
ACTIVE_TRAJECTORIES: Final[frozenset[str]] = frozenset(
    f"{cell}-R{r}" for cell in c.ACTIVE_CELLS for r in c.ACTIVE_REPLICAS
)


@dataclass(frozen=True)
class AnalysisConfig:
    trajectories_dir: Path
    replay_dir: Path
    out_dir: Path
    benchmark_json: Path | None = None
    design_json: Path | None = None
    providers_json: Path = DEFAULT_PROVIDERS
    bootstrap_replicates: int = paired.BOOTSTRAP_REPLICATES
    figure_format: str = "auto"
    predictions_source: str = "auto"


def _git_head() -> str | None:
    try:
        done = subprocess.run(
            ["git", "rev-parse", "HEAD"],
            cwd=REPO_ROOT,
            capture_output=True,
            text=True,
            check=False,
            timeout=30,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    head = done.stdout.strip()
    return head if done.returncode == 0 and head else None


def _code_hashes() -> dict[str, str | None]:
    out: dict[str, str | None] = {}
    for rel in CODE_FILES:
        path = REPO_ROOT / rel
        out[rel] = hashlib.sha256(path.read_bytes()).hexdigest() if path.is_file() else None
    return out


def _check_dirs(cfg: AnalysisConfig) -> None:
    out = cfg.out_dir.resolve()
    for label, path in (("trajectories", cfg.trajectories_dir), ("replay", cfg.replay_dir)):
        if not path.is_dir():
            raise FileNotFoundError(f"{label} directory not found: {path}")
        if out.is_relative_to(path.resolve()):
            raise ValueError(f"--out must not lie inside the {label} directory")
    if cfg.bootstrap_replicates < 1:
        raise ValueError("bootstrap replicates must be >= 1")
    if cfg.predictions_source not in ("auto", "csv", "commits"):
        raise ValueError("predictions_source must be auto, csv or commits")


# --------------------------------------------------------------------------------------------
# Outcome tables
# --------------------------------------------------------------------------------------------

OUTCOME_FIELDS: Final[tuple[str, ...]] = (
    "trajectory",
    "cell",
    "profile",
    "calendar",
    "replicate",
    "lesson_index",
    "elapsed_day",
    "position",
    "subject",
    "intended_y",
    "observed_y",
    "observed_status",
    "divergence",
    "target_gap",
    "usage_gap",
)


def _outcome_rows(exposures: Sequence[Exposure]) -> list[dict[str, Any]]:
    return [
        {
            "trajectory": e.trajectory_id,
            "cell": e.cell,
            "profile": e.profile,
            "calendar": e.calendar,
            "replicate": e.replicate,
            "lesson_index": e.lesson_index,
            "elapsed_day": e.elapsed_day,
            "position": e.position,
            "subject": e.subject_id,
            "intended_y": e.intended_y,
            "observed_y": e.observed_y,
            "observed_status": e.observed_status,
            "divergence": e.divergence,
            "target_gap": e.target_gap,
            "usage_gap": e.usage_gap,
        }
        for e in exposures
    ]


def _divergence_rows(exposures: Sequence[Exposure]) -> list[dict[str, Any]]:
    groups: dict[tuple[str, str], list[Exposure]] = defaultdict(list)
    for e in exposures:
        groups[("trajectory", e.trajectory_id)].append(e)
        groups[("cell", e.cell)].append(e)
        groups[("profile", e.profile)].append(e)
        groups[("calendar", e.calendar)].append(e)
        groups[("all", "ALL")].append(e)
    order = {"trajectory": 0, "cell": 1, "profile": 2, "calendar": 3, "all": 4}
    rows: list[dict[str, Any]] = []
    for (level, group), members in sorted(groups.items(), key=lambda kv: (order[kv[0][0]], kv[0])):
        observed = [e.observed_y for e in members if e.observed_y is not None]
        intended = [e.intended_y for e in members]
        n = len(members)
        rows.append(
            {
                "level": level,
                "group": group,
                "lessons": len({(e.trajectory_id, e.lesson_index) for e in members}),
                "exposures": n,
                "divergent": sum(e.divergence for e in members),
                "divergence_rate": sum(e.divergence for e in members) / n if n else None,
                "intended_correct_observed_incorrect": sum(
                    1 for e in members if e.intended_y == 0 and e.observed_y == 1
                ),
                "intended_incorrect_observed_correct": sum(
                    1 for e in members if e.intended_y == 1 and e.observed_y == 0
                ),
                "not_assessable": sum(1 for e in members if e.observed_y is None),
                "intended_error_rate": sum(intended) / n if n else None,
                "observed_error_rate": sum(observed) / len(observed) if observed else None,
                "assessable": len(observed),
            }
        )
    return rows


# --------------------------------------------------------------------------------------------
# Predictions source
# --------------------------------------------------------------------------------------------


def _cross_check(a: Sequence[PredRow], b: Sequence[PredRow]) -> dict[str, Any]:
    left = {(r.model, r.trajectory_id, r.lesson_index, r.subject_id): r for r in a}
    right = {(r.model, r.trajectory_id, r.lesson_index, r.subject_id): r for r in b}
    common = sorted(set(left) & set(right))
    score_mismatch = [k for k in common if left[k].score != right[k].score]
    prob_mismatch = [
        k
        for k in common
        if k[0] in PROBABILISTIC_MODELS and left[k].probability != right[k].probability
    ]
    return {
        "csv_rows": len(left),
        "commit_rows": len(right),
        "common_keys": len(common),
        "only_csv": len(set(left) - set(right)),
        "only_commits": len(set(right) - set(left)),
        "score_mismatches": len(score_mismatch),
        "probability_mismatches": len(prob_mismatch),
        "first_mismatches": [list(k) for k in (score_mismatch + prob_mismatch)[:10]],
    }


# --------------------------------------------------------------------------------------------
# Main
# --------------------------------------------------------------------------------------------


def run_analysis(cfg: AnalysisConfig) -> dict[str, Any]:
    _check_dirs(cfg)
    log = InputLog()
    writer = OutputWriter(cfg.out_dir)
    traj = load_trajectories(cfg.trajectories_dir, log)
    if not traj.exposures:
        raise ValueError("no committed lesson found under the trajectories directory")
    design = expected_lessons(cfg.design_json, log)
    expected_by_tid = (
        design
        if design is not None
        else {tid: len(traj.lessons_of(tid)) for tid in traj.trajectories}
    )
    expected_anchors = {
        (tid, k): True for tid, n in sorted(expected_by_tid.items()) for k in range(1, n + 1)
    }
    extra_lessons = sorted(a for a in traj.lesson_days if a not in expected_anchors)
    if extra_lessons:
        raise ValueError(f"committed lessons outside the design: {extra_lessons[:5]}")
    trajectories = sorted(traj.trajectories)
    complete = set(trajectories) == ACTIVE_TRAJECTORIES

    # ---------------- predictions
    csv_path = cfg.replay_dir / "tables" / "predictions_long.csv"
    commits = load_replay_json(cfg.replay_dir, log)
    pred_qa: dict[str, Any] = {"replay_json": commits.qa}
    csv_rows: list[PredRow] | None = None
    if cfg.predictions_source in ("auto", "csv") and csv_path.is_file():
        csv_rows, pred_qa["predictions_csv"] = load_predictions_csv(csv_path, cfg.replay_dir, log)
    if cfg.predictions_source == "csv" and csv_rows is None:
        raise FileNotFoundError(f"predictions CSV not found: {csv_path}")
    if csv_rows is not None:
        rows, source = csv_rows, "predictions_long.csv"
        if commits.predictions:
            pred_qa["csv_vs_commits"] = _cross_check(csv_rows, commits.predictions)
    else:
        rows, source = commits.predictions, "commit_json"
    pred_qa["source"] = source
    models_present = [m for m in MODELS if any(r.model == m for r in rows)]
    models_absent = [m for m in MODELS if m not in models_present]
    index, index_qa = performance.index_predictions(
        rows,
        targets=traj.targets,
        lesson_days=traj.lesson_days,
        expected=expected_anchors,
        models=models_present,
    )
    pred_qa["index"] = index_qa
    outcomes = performance.outcome_records(traj.exposures)
    intersection = performance.common_intersection(index, models_present)

    # ---------------- Analysis A
    perf_rows: list[dict[str, Any]] = []
    lesson_rows: list[dict[str, Any]] = []
    calib_rows: list[dict[str, Any]] = []
    days_inter: dict[str, list[s2.DayConcordance]] = {}
    prob_inter: dict[str, dict[str, Any]] = {}
    days_own: dict[str, list[s2.DayConcordance]] = {}
    inter_set = set(intersection)
    for model in models_present:
        own = performance.valid_anchors(index[model])
        for population, anchors in (("common_intersection", intersection), ("own_coverage", own)):
            row, days, prob = performance.model_summary(
                model,
                population,
                anchors,
                index[model],
                outcomes,
                traj.targets,
                trajectories=trajectories,
                complete=complete,
                n_expected=len(expected_anchors),
            )
            perf_rows.append(row)
            if population == "common_intersection":
                days_inter[model] = days
                if prob is not None:
                    prob_inter[model] = prob
            else:
                days_own[model] = days
            if prob is not None:
                for b in prob["calibration"]:
                    calib_rows.append({"model": model, "population": population, **b})
        for d in days_own[model]:
            lesson_rows.append(
                {
                    "model": model,
                    "trajectory": d.trajectory_id,
                    "lesson_index": d.lesson_index,
                    "elapsed_day": d.elapsed_day,
                    "n_observed_subjects": d.n_observed_subjects,
                    "credit": d.credit,
                    "pairs": d.pairs,
                    "prediction_ties": d.prediction_ties,
                    "observed_ties": d.observed_ties,
                    "value": d.value,
                    "in_common_intersection": (d.trajectory_id, d.lesson_index) in inter_set,
                }
            )
    coverage_rows = [
        {
            "model": model,
            "trajectory": tid,
            "lesson_index": k,
            "status": index[model][(tid, k)].status,
            "in_common_intersection": (tid, k) in inter_set,
        }
        for model in models_present
        for (tid, k) in sorted(expected_anchors)
    ]

    # ---------------- Analysis B
    lessons_per_traj = {tid: len(traj.lessons_of(tid)) for tid in trajectories}
    support = longitudinal.common_lesson_support(lessons_per_traj)
    specs = longitudinal.analysis_specs(support)
    plan = (
        paired.make_bootstrap_plan(
            {cell: len(c.ACTIVE_REPLICAS) for cell in c.ACTIVE_CELLS},
            replicates=cfg.bootstrap_replicates,
        )
        if complete
        else None
    )
    spec_rows: list[dict[str, Any]] = []
    group_rows: list[dict[str, Any]] = []
    contrast_rows: list[dict[str, Any]] = []
    diff_rows: list[dict[str, Any]] = []
    headline_b: dict[str, Any] = {}
    for spec, status in specs:
        spec_rows.append(
            {
                "axis": spec.axis,
                "spec": spec.label,
                "kind": spec.kind,
                "status": status,
                "common_lesson_support": support,
                "primary": longitudinal.is_primary(spec),
            }
        )
        if status != longitudinal.SUPPORTED:
            continue
        values_by_model: dict[str, dict[str, float | None]] = {}
        macro_by_model: dict[str, Any] = {}
        for model in models_present:
            aggs, mm = performance.macro_micro(days_inter[model], spec, trajectories, complete)
            group_rows.extend(longitudinal.group_rows(model, spec, aggs, mm))
            values_by_model[model] = {tid: a.value for tid, a in aggs.items()}
            macro_by_model[model] = {"macro": mm.macro, "micro": mm.micro, "pairs": mm.pairs}
        results = longitudinal.contrast_results(
            values_by_model, spec, trajectories=trajectories, complete=complete, plan=plan
        )
        contrast_rows.extend(results)
        diff_rows.extend(longitudinal.trajectory_differences(values_by_model, spec, trajectories))
        headline_b[spec.label] = {"models": macro_by_model, "contrasts": results}
    curve_day = longitudinal.cumulative_curve(
        days_inter,
        trajectories,
        axis=AXIS_CALENDAR_DAYS,
        upto=c.ACTIVE_HORIZON_DAYS,
        complete=complete,
    )
    curve_lesson = longitudinal.cumulative_curve(
        days_inter, trajectories, axis=AXIS_LESSON_INDEX, upto=support, complete=complete
    )

    # ---------------- Analysis C
    c4 = retention.c4_analysis(traj.exposures, bool(traj.qa["latent_available"]))
    gap_rows = retention.gap_bin_rows(traj.exposures)
    gap_check = retention.gap_consistency(traj.exposures)

    # ---------------- Analysis D
    paid_csv = cfg.replay_dir / "tables" / "paid_calls.csv"
    if paid_csv.is_file():
        paid_calls, paid_qa = load_paid_calls_csv(paid_csv, cfg.replay_dir, log)
        paid_qa["source"] = "paid_calls.csv"
    else:
        paid_calls, paid_qa = commits.paid_calls, {"source": "commit_json"}
    providers = load_json("providers", cfg.providers_json, log)
    rates = frozen_rates(providers)
    benchmark = load_json("benchmark", cfg.benchmark_json, log) if cfg.benchmark_json else None
    call_rows = costs.call_rows(paid_calls, traj.lesson_days, rates)
    effective = {m: len(performance.valid_anchors(index[m])) for m in models_present}
    econ_summary, econ_milestones, econ_growth = costs.summaries(call_rows, effective)
    local_rows = costs.local_rows(benchmark, commits.local_timings)
    perf_day100 = {
        r["model"]: r.get("macro_day100")
        for r in perf_rows
        if r["population"] == "common_intersection"
    }
    pareto_rows, fronts = costs.pareto_rows(perf_day100, prob_inter, econ_summary, local_rows)

    # ---------------- cross-check with evaluate_primary documents
    eval_check = _evaluation_check(commits.evaluations, days_own)

    # ---------------- tables
    writer.csv("tables/outcomes_long.csv", OUTCOME_FIELDS, _outcome_rows(traj.exposures))
    div_rows = _divergence_rows(traj.exposures)
    writer.csv("tables/divergence_summary.csv", list(div_rows[0]), div_rows)
    writer.csv(
        "tables/anchor_coverage.csv",
        list(coverage_rows[0]) if coverage_rows else ["model"],
        coverage_rows,
    )
    _write_rows(writer, "tables/performance_models.csv", perf_rows)
    _write_rows(writer, "tables/concordance_by_lesson.csv", lesson_rows)
    _write_rows(writer, "tables/calibration_bins.csv", calib_rows)
    _write_rows(writer, "tables/milestone_specs.csv", spec_rows)
    _write_rows(writer, "tables/longitudinal_groups.csv", group_rows)
    _write_rows(writer, "tables/paired_contrasts.csv", contrast_rows)
    _write_rows(writer, "tables/paired_trajectory_differences.csv", diff_rows)
    _write_rows(writer, "tables/cumulative_by_elapsed_day.csv", curve_day)
    _write_rows(writer, "tables/cumulative_by_lesson_index.csv", curve_lesson)
    _write_rows(writer, "tables/c4_verdicts.csv", c4["verdicts"])
    _write_rows(writer, "tables/c4_support.csv", c4["support"])
    _write_rows(writer, "tables/c4_latent.csv", c4["latent"])
    _write_rows(writer, "tables/retention_gap_bins.csv", gap_rows)
    _write_rows(writer, "tables/economics_calls.csv", call_rows)
    summary_fields = list(costs.SUMMARY_KEYS_FIXED) + sorted(
        {k for r in econ_summary for k in r} - set(costs.SUMMARY_KEYS_FIXED)
    )
    writer.csv("tables/economics_summary.csv", summary_fields, econ_summary)
    _write_rows(writer, "tables/economics_milestones.csv", econ_milestones)
    _write_rows(writer, "tables/economics_context_growth.csv", econ_growth)
    _write_rows(writer, "tables/economics_local.csv", local_rows)
    _write_rows(writer, "tables/pareto_points.csv", pareto_rows)

    # ---------------- figures
    fmt = backend(cfg.figure_format)
    plots = _plots(
        models_present,
        specs,
        group_rows,
        curve_day,
        curve_lesson,
        support,
        gap_rows,
        econ_growth,
        econ_summary,
        local_rows,
        calib_rows,
        pareto_rows,
    )
    figure_status = write_plots(plots, writer, fmt)

    # ---------------- results.json
    input_files = log.sorted_files()
    writer.text(
        "tables/input_manifest.csv",
        csv_text(("root", "path", "sha256", "bytes"), input_files),
    )
    primary = headline_b.get(reduced.primary_milestone().label, {})
    results: dict[str, Any] = {
        "schema": SCHEMA,
        "scope_notes": [
            "Primary endpoint: macro tie-aware pairwise ranking concordance at 100 elapsed days "
            "(equal weight of A1, A2, D1, D2; replicate mean within cell), common intersection.",
            paired.INTERVAL_NOTE,
            "Two replicas per cell: intervals are descriptive; no significance is claimed and no "
            "p-value is computed (assume_sign_symmetry=False).",
            "Probabilistic metrics only for P_FULL, B1, B2, B3, DEEPSEEK_PROB; never for JEV_V2_1 "
            "(ordinal) or B0 (constant null score 0.0).",
            "Costs: observed (provider-reported) and estimated (tokens x frozen rates) are kept "
            "in separate columns; local CPU seconds are compute estimates, never invoices.",
        ],
        "design": {
            "trajectories_found": trajectories,
            "design_complete_eight_trajectories": complete,
            "expected_lessons": expected_by_tid,
            "expected_lessons_source": "design_json" if design is not None else "observed",
            "committed_lessons": lessons_per_traj,
            "expected_anchors": len(expected_anchors),
            "committed_anchors": len(traj.lesson_days),
            "exposures": len(traj.exposures),
            "common_lesson_index_support": support,
        },
        "outcomes": {"divergence": div_rows[-1], "qa": traj.qa, "target_gap_check": gap_check},
        "analysis_A": {
            "prediction_source": source,
            "models_present": models_present,
            "models_absent": models_absent,
            "common_intersection_anchors": len(intersection),
            "common_intersection_coverage": len(intersection) / len(expected_anchors)
            if expected_anchors
            else None,
            "per_model": perf_rows,
            "evaluate_primary_crosscheck": eval_check,
        },
        "analysis_B": {
            "primary_spec": reduced.primary_milestone().label,
            "primary": primary,
            "primary_report": _primary_report(contrast_rows, plan),
            "specs": spec_rows,
            "by_spec": headline_b,
        },
        "analysis_C": {
            "config": c4["config"],
            "verdicts": c4["verdicts"],
            "support": c4["support"],
            "latent_descriptive": c4["latent"],
        },
        "analysis_D": {
            "rates_usd_per_mtok": rates,
            "paid_calls": paid_qa,
            "summary": econ_summary,
            "local": local_rows,
            "pareto_fronts": fronts,
        },
        "analysis_E": {"figure_backend": fmt, "figures": figure_status},
        "qa": {"predictions": pred_qa},
    }
    results["outputs"] = dict(sorted(writer.written.items()))
    results["analysis_manifest"] = {
        "git_head": _git_head(),
        "code_sha256": _code_hashes(),
        "python": platform.python_version(),
        "bootstrap": {
            "replicates": cfg.bootstrap_replicates,
            "seed": paired.bootstrap_seed(),
            "seed_derivation": "derive_seed('bootstrap', replica=1)",
        },
        "input_roots": dict(sorted(log.roots.items())),
        "inputs": input_files,
        "inputs_digest": sha256_bytes(
            "".join(f"{f['root']}\t{f['path']}\t{f['sha256']}\n" for f in input_files).encode()
        ),
    }
    writer.text("results.json", json_text(results))
    return results


def _write_rows(writer: OutputWriter, rel: str, rows: Sequence[Mapping[str, Any]]) -> None:
    fields: list[str] = []
    for r in rows:
        for k in r:
            if k not in fields:
                fields.append(k)
    writer.csv(rel, fields or ["empty"], rows)


def _primary_report(
    contrast_rows: Sequence[Mapping[str, Any]], plan: paired.BootstrapPlan | None
) -> dict[str, Any]:
    label = reduced.primary_milestone().label
    rows = [r for r in contrast_rows if r["spec"] == label and r.get("primary")]
    return {
        "family": "P_minus_B2, P_minus_DEEPSEEK_PROB, P_minus_JEV_V2_1 at 100 elapsed days",
        "bootstrap_seed": None if plan is None else plan.seed,
        "bootstrap_replicates": None if plan is None else plan.replicates,
        "interval_note": paired.INTERVAL_NOTE,
        "significance_claimed": False,
        "contrasts": rows,
    }


def _evaluation_check(
    evaluations: Sequence[Mapping[str, Any]], days_own: Mapping[str, Sequence[s2.DayConcordance]]
) -> dict[str, Any]:
    mine = {(m, d.trajectory_id, d.lesson_index): d for m, days in days_own.items() for d in days}
    compared = 0
    not_comparable = 0
    mismatches: list[list[Any]] = []
    for doc in evaluations:
        for model, value in sorted(doc["concordance"].items()):
            d = mine.get((model, doc["trajectory_id"], int(doc["lesson_index"])))
            if d is None:
                not_comparable += 1
                continue
            compared += 1
            if (
                not math.isclose(float(value["credit"]), d.credit, abs_tol=1e-12)
                or int(value["pairs"]) != d.pairs
                or int(value["prediction_ties"]) != d.prediction_ties
                or int(value["observed_ties"]) != d.observed_ties
            ):
                mismatches.append([model, doc["trajectory_id"], doc["lesson_index"]])
    return {
        "documents": len(evaluations),
        "model_lessons_compared": compared,
        "not_comparable": not_comparable,
        "mismatches": len(mismatches),
        "first_mismatches": mismatches[:10],
    }


# --------------------------------------------------------------------------------------------
# Figures
# --------------------------------------------------------------------------------------------


def _plots(
    models: Sequence[str],
    specs: Sequence[tuple[Any, str]],
    group_rows: Sequence[Mapping[str, Any]],
    curve_day: Sequence[Mapping[str, Any]],
    curve_lesson: Sequence[Mapping[str, Any]],
    support: int,
    gap_rows: Sequence[Mapping[str, Any]],
    growth: Sequence[Mapping[str, Any]],
    summary: Sequence[Mapping[str, Any]],
    local: Sequence[Mapping[str, Any]],
    calib: Sequence[Mapping[str, Any]],
    pareto_rows: Sequence[Mapping[str, Any]],
) -> list[Plot]:
    plots: list[Plot] = []
    labels = [s.label for s, status in specs if status == longitudinal.SUPPORTED]
    macro = {(r["model"], r["spec"]): r["value"] for r in group_rows if r["level"] == "macro"}
    plots.append(
        Plot(
            1,
            "concordance_by_milestone",
            "Macro concordance by milestone and block",
            "bar",
            "milestone / block",
            "macro concordance",
            [
                (m, [(float(i), macro.get((m, lab))) for i, lab in enumerate(labels)])
                for m in models
            ],
            categories=labels,
            ref_y=0.5,
            notes=[f"common intersection; lesson-index axis limited to common support S={support}"],
        )
    )
    by_day: dict[str, list[tuple[float, float | None]]] = defaultdict(list)
    for r in curve_day:
        by_day[r["model"]].append((float(r["milestone"]), r["macro"]))
    plots.append(
        Plot(
            2,
            "cumulative_concordance_by_day",
            "Cumulative macro concordance by elapsed day",
            "line",
            "elapsed day (cumulative)",
            "macro concordance",
            [(m, by_day[m]) for m in models if m in by_day],
            ref_y=0.5,
        )
    )
    diffs = []
    for name, a, b in longitudinal.CONTRASTS:
        if a in by_day and b in by_day:
            pa, pb = dict(by_day[a]), dict(by_day[b])
            diffs.append(
                (
                    name,
                    [
                        (x, None if pa[x] is None or pb.get(x) is None else pa[x] - pb[x])
                        for x in sorted(pa)
                    ],
                )
            )
    plots.append(
        Plot(
            3,
            "paired_differences_by_day",
            "Macro difference P minus competitor by elapsed day",
            "line",
            "elapsed day (cumulative)",
            "macro concordance difference",
            diffs,
            ref_y=0.0,
            notes=[
                "descriptive; macro(A)-macro(B) equals the paired estimate when all replicas "
                "are supported"
            ],
        )
    )
    cell_vals = {
        (r["model"], r["group"]): r["value"]
        for r in group_rows
        if r["level"] == "cell" and r["spec"] == reduced.primary_milestone().label
    }
    plots.append(
        Plot(
            4,
            "cells_day100",
            "Concordance by profile x calendar cell at 100 elapsed days",
            "bar",
            "cell",
            "cell concordance (replicate mean)",
            [
                (m, [(float(i), cell_vals.get((m, cell))) for i, cell in enumerate(c.ACTIVE_CELLS)])
                for m in models
            ],
            categories=list(c.ACTIVE_CELLS),
            ref_y=0.5,
        )
    )
    by_lesson: dict[str, list[tuple[float, float | None]]] = defaultdict(list)
    for r in curve_lesson:
        by_lesson[r["model"]].append((float(r["milestone"]), r["macro"]))
    plots.append(
        Plot(
            5,
            "cumulative_concordance_by_lesson_index",
            f"Cumulative macro concordance by lesson index (common support S={support})",
            "line",
            "lesson index (cumulative)",
            "macro concordance",
            [(m, by_lesson[m]) for m in models if m in by_lesson],
            ref_y=0.5,
        )
    )
    bins = list(retention.GAP_BINS)
    gap_series = []
    for profile in ("A", "D"):
        rows = {
            r["gap_bin"]: r for r in gap_rows if r["scope"] == "profile" and r["group"] == profile
        }
        for source, key in (
            ("observed", "observed_error_rate"),
            ("intended", "intended_error_rate"),
            ("latent", "latent_error_rate"),
        ):
            gap_series.append(
                (
                    f"{profile} {source}",
                    [(float(i), rows.get(b, {}).get(key)) for i, b in enumerate(bins)],
                )
            )
    plots.append(
        Plot(
            6,
            "error_by_target_gap",
            "Error rate by target gap (C4 support)",
            "bar",
            "target gap (days since last assessable practice)",
            "error rate",
            gap_series,
            categories=bins,
        )
    )
    tok: dict[str, list[tuple[float, float | None]]] = defaultdict(list)
    cost: dict[str, list[tuple[float, float | None]]] = defaultdict(list)
    for r in growth:
        tok[r["model"]].append((float(r["lesson_index"]), r["input_tokens_mean"]))
        cost[r["model"]].append((float(r["lesson_index"]), r["estimated_usd_per_call"]))
    plots.append(
        Plot(
            7,
            "context_tokens_by_lesson",
            "Mean input (context) tokens per call by lesson",
            "line",
            "lesson index",
            "input tokens (mean over trajectories)",
            [(m, tok[m]) for m in PAID_MODELS if m in tok],
        )
    )
    plots.append(
        Plot(
            8,
            "marginal_cost_by_lesson",
            "Estimated USD per call by lesson (tokens x rates)",
            "line",
            "lesson index",
            "estimated USD per call (not an invoice)",
            [(m, cost[m]) for m in PAID_MODELS if m in cost],
        )
    )
    lat_names: list[str] = []
    med: list[tuple[float, float | None]] = []
    p95: list[tuple[float, float | None]] = []
    for r in local:
        if r["per_call_latency_median_s"] is not None:
            lat_names.append(f"{r['model']} (local)")
            med.append((float(len(med)), r["per_call_latency_median_s"]))
            p95.append((float(len(p95)), r["per_call_latency_p95_s"]))
    for r in summary:
        if r["latency_median_s"] is not None:
            lat_names.append(f"{r['model']} (live)")
            med.append((float(len(med)), r["latency_median_s"]))
            p95.append((float(len(p95)), r["latency_p95_s"]))
    plots.append(
        Plot(
            9,
            "latency",
            "Per-call latency (median and p95)",
            "bar",
            "model",
            "seconds",
            [("median", med), ("p95", p95)],
            categories=lat_names,
            notes=["local = benchmark on this machine; live = HTTPS wall time"],
        )
    )
    cal_series = []
    for m in models:
        pts = [
            (r["mean_p"], r["observed_rate"])
            for r in calib
            if r["model"] == m and r["population"] == "common_intersection" and r["count"]
        ]
        if pts:
            cal_series.append((m, sorted(pts)))
    plots.append(
        Plot(
            10,
            "calibration",
            "Calibration (probabilistic models only; Jev and B0 excluded)",
            "scatter",
            "mean predicted probability",
            "observed error rate",
            cal_series,
            diagonal=True,
        )
    )
    for number, front, x_label in (
        (
            11,
            "concordance_vs_api_usd_estimated_per_inference",
            "estimated API USD per inference (local models: 0, compute excluded)",
        ),
        (12, "concordance_vs_median_latency_s", "median latency per call (s)"),
    ):
        pts = [r for r in pareto_rows if r["front"] == front and r["x"] is not None]
        series = [(f"{r['model']}{' *' if r['on_front'] else ''}", [(r["x"], r["y"])]) for r in pts]
        plots.append(
            Plot(
                number,
                f"pareto_{front}",
                f"Pareto: {front} (* = on front)",
                "scatter",
                x_label,
                "macro concordance at day 100",
                series,
            )
        )
    return plots


__all__ = ["DEFAULT_DESIGN", "DEFAULT_PROVIDERS", "AnalysisConfig", "run_analysis"]
