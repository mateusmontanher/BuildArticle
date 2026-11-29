"""C2 command line: materialize, reproduce, export one student x subject dataset.

Usage (repository root):
    .venv\\Scripts\\python.exe -B scripts/c2_materialize.py materialize [--factual-only]
        [--target PATH]
    .venv\\Scripts\\python.exe -B scripts/c2_materialize.py export STUDENT SUBJECT OUT.csv

``materialize`` verifies every pinned input, reads only the PROJECT_TRAIN G6.7 store, and
publishes atomically; a re-run with the same inputs must reproduce the published logical
fingerprint (otherwise it fails). Only aggregate counts are printed.
"""

from __future__ import annotations

import argparse
import json
import time
from pathlib import Path

from buildarticle.data.c2 import contract as c2
from buildarticle.data.c2.access import ROOT
from buildarticle.data.c2.decisions import DECISIONS_PATH, load_decisions
from buildarticle.data.c2.materialize import materialize
from buildarticle.data.c2.store import C2Store


def main() -> None:
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest="command", required=True)
    mat = sub.add_parser("materialize")
    mat.add_argument("--target", type=Path, default=ROOT / c2.OUTPUT_DB)
    mat.add_argument("--factual-only", action="store_true")
    exp = sub.add_parser("export")
    exp.add_argument("student")
    exp.add_argument("subject")
    exp.add_argument("out", type=Path)
    args = parser.parse_args()

    if args.command == "materialize":
        decisions = None if args.factual_only else load_decisions(ROOT / DECISIONS_PATH)
        if decisions is None and not args.factual_only:
            raise SystemExit("no APPROVED residual decisions; use --factual-only")
        start = time.perf_counter()
        summary = materialize(args.target, decisions)
        print(
            json.dumps(
                {
                    "seconds": round(time.perf_counter() - start, 1),
                    "counts": dict(sorted(summary.counts.items())),
                    "fingerprints": summary.fingerprints,
                    "preprocessing": summary.preprocessing,
                },
                indent=2,
                sort_keys=True,
            )
        )
    else:
        with C2Store() as store:
            print(store.export_pair_csv(args.student, args.subject, args.out), "rows written")


if __name__ == "__main__":
    main()
