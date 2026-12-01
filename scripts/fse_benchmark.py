"""Run the local P and B2 benchmark and write its JSON (no network, no API call, no cost).

Usage (from the repository root):

    .venv\\Scripts\\python.exe scripts\\fse_benchmark.py

The default output is runs\\fse-v1\\benchmark\\benchmark_p_b2.json. The output must lie inside
runs\\fse-v1;
the script refuses any other location, so nothing can be written under runs\\longitudinal-*.
The LP1 inputs are read only.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FSE_RUN_DIR = ROOT / "runs" / "fse-v1"
DEFAULT_OUT = FSE_RUN_DIR / "benchmark" / "benchmark_p_b2.json"


def output_path_allowed(path: Path) -> bool:
    """True only for a path inside runs/fse-v1 (after resolving relative segments)."""
    resolved = path.resolve()
    return resolved.is_relative_to(FSE_RUN_DIR.resolve()) and resolved.suffix == ".json"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Local benchmark of P and B2 (no network, no API)."
    )
    parser.add_argument(
        "--out", type=Path, default=DEFAULT_OUT, help="JSON output inside runs/fse-v1"
    )
    parser.add_argument(
        "--repetitions", type=int, default=7, help="recorded batches per model (>= 5)"
    )
    parser.add_argument("--warmup", type=int, default=2, help="discarded batches per model")
    parser.add_argument("--min-batch-seconds", type=float, default=0.05)
    parser.add_argument(
        "--max-day", type=int, default=50, help="snapshots per trajectory: days 1..N"
    )
    args = parser.parse_args(argv)

    out = args.out if args.out.is_absolute() else ROOT / args.out
    if not output_path_allowed(out):
        parser.error(f"output must be a .json file inside {FSE_RUN_DIR.relative_to(ROOT)}")
    if args.repetitions < 5:
        parser.error("at least 5 recorded repetitions are required")

    from buildarticle.fse.benchmark.p_b2 import run_benchmark

    doc = run_benchmark(
        days=tuple(range(1, args.max_day + 1)),
        repetitions=args.repetitions,
        warmup=args.warmup,
        min_batch_seconds=args.min_batch_seconds,
    )
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(doc, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    for key in ("P_FULL", "B2"):
        block = doc["models"][key]
        median_ms = block["per_prediction_wall_ms"]["median"]
        print(
            f"{key}: reps/batch={block['reps_per_batch']} "
            f"predictions/batch={block['predictions_per_batch']} "
            f"median wall per prediction={median_ms:.4f} ms "
            f"exceeds_clock={block['batch_exceeds_clock_resolution']}"
        )
    print(
        f"wrote {out.relative_to(ROOT)} "
        f"(clock resolution used {doc['clock_resolution_used_s']:.6f} s)"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
