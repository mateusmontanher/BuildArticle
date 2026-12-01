"""Command line of the FSE-3 analysis (``scripts/fse_analysis.py``)."""

from __future__ import annotations

import argparse
from pathlib import Path

from buildarticle.fse.analysis.pipeline import (
    DEFAULT_DESIGN,
    DEFAULT_PROVIDERS,
    AnalysisConfig,
    run_analysis,
)
from buildarticle.fse.stats import paired


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        description="FSE-3 analysis: outcomes, performance, longitudinal, retention, economics, "
        "figures and results.json (offline; no network, no model call)."
    )
    p.add_argument(
        "--trajectories-dir",
        type=Path,
        required=True,
        help="FSE-1 run directory holding generation/ and private/",
    )
    p.add_argument(
        "--replay-dir",
        type=Path,
        required=True,
        help="FSE-2 replay output (tables/predictions_long.csv and/or commit JSON)",
    )
    p.add_argument("--out", type=Path, required=True, help="output directory (FSE-3)")
    p.add_argument(
        "--benchmark-json",
        type=Path,
        default=None,
        help="scripts/fse_benchmark.py output (local P/B2 compute)",
    )
    p.add_argument(
        "--design-json",
        type=Path,
        default=DEFAULT_DESIGN,
        help="design with n_lessons per trajectory; 'none' to use committed lessons",
    )
    p.add_argument("--providers-json", type=Path, default=DEFAULT_PROVIDERS)
    p.add_argument("--bootstrap-replicates", type=int, default=paired.BOOTSTRAP_REPLICATES)
    p.add_argument("--figure-format", choices=("auto", "png", "svg"), default="auto")
    p.add_argument("--predictions-source", choices=("auto", "csv", "commits"), default="auto")
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    design = None if str(args.design_json).lower() == "none" else args.design_json
    results = run_analysis(
        AnalysisConfig(
            trajectories_dir=args.trajectories_dir,
            replay_dir=args.replay_dir,
            out_dir=args.out,
            benchmark_json=args.benchmark_json,
            design_json=design,
            providers_json=args.providers_json,
            bootstrap_replicates=args.bootstrap_replicates,
            figure_format=args.figure_format,
            predictions_source=args.predictions_source,
        )
    )
    a = results["analysis_A"]
    print(
        f"trajectories={len(results['design']['trajectories_found'])} "
        f"anchors={results['design']['committed_anchors']}/{results['design']['expected_anchors']} "
        f"models={','.join(a['models_present'])} "
        f"intersection={a['common_intersection_anchors']} "
        f"figures={results['analysis_E']['figure_backend']} "
        f"outputs={len(results['outputs']) + 1}"
    )
    for row in results["analysis_B"]["primary_report"]["contrasts"]:
        print(
            f"{row['name']}: {row['status']} estimate={row.get('estimate')} "
            f"interval=[{row.get('ci_low')}, {row.get('ci_high')}]"
        )
    return 0
