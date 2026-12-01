"""FSE generation round driver (T2.4): one round of lesson generation by Claude subagents.

    python scripts/fse_gen_step.py --run-dir runs/fse-v1 --trajectories A1-R1,A2-R1 --round 3

For round k and each trajectory the driver ingests the response of the open attempt (if the
subagent has written it), validates it, commits lesson k, and writes the next blinded request
under ``generation/<tid>/requests/``. The integrator dispatches the ``lp-student-simulator``
subagent for every request reported as WAITING, then runs the same command again.

Optional:
  --transport-failure TID[,TID]   record that the open attempt of TID produced no response
  --profiles-config PATH          frozen profile file (A and D only); default: T1 loader
Prepare state-0/specifications separately with scripts/fse_prepare_specs.py before freezing.

This script calls no model API. Output is one compact line per trajectory.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from buildarticle.fse.generation.driver import format_reports, run_round
from buildarticle.fse.generation.t1_bridge import load_profiles
from buildarticle.longitudinal.simulator.profiles import load_profiles as load_frozen_profiles


def _split(value: str) -> list[str]:
    return [item.strip() for item in value.split(",") if item.strip()]


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--run-dir", type=Path, required=True)
    parser.add_argument("--trajectories", required=True)
    parser.add_argument("--round", type=int, required=True)
    parser.add_argument("--transport-failure", default="")
    parser.add_argument("--profiles-config", type=Path, default=None)
    parser.add_argument("--freeze-manifest", type=Path, required=True)
    parser.add_argument("--freeze-sha256", required=True)
    parser.add_argument("--design-path", type=Path, required=True)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    run_dir = args.run_dir.resolve()
    trajectories = _split(args.trajectories)
    from buildarticle.fse.generation.freeze import verify_freeze

    verify_freeze(args.freeze_manifest, args.freeze_sha256, args.design_path)
    profiles = (
        load_frozen_profiles(args.profiles_config)
        if args.profiles_config is not None
        else load_profiles()
    )
    reports = run_round(
        run_dir,
        trajectories,
        args.round,
        profiles=profiles,
        freeze_manifest=args.freeze_manifest,
        freeze_sha256=args.freeze_sha256,
        design_path=args.design_path,
        transport_failures=_split(args.transport_failure),
    )
    for line in format_reports(reports):
        print(line)
    return 0


if __name__ == "__main__":
    sys.exit(main())
