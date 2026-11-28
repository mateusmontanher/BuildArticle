"""Materialize G6.7 locally or regenerate its sanitized QA reports."""

import argparse
import json
import time
from pathlib import Path

from g6_g67_independent_check import reconcile

from buildarticle.data.c064.g6.g67 import TARGET, materialize


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("materialize", "audit"))
    args = parser.parse_args()
    if args.command == "materialize":
        started = time.perf_counter()
        fingerprint = materialize()
        print(
            json.dumps(
                {
                    "logical_sha256": fingerprint,
                    "elapsed_seconds": round(time.perf_counter() - started, 3),
                    "database_bytes": TARGET.stat().st_size,
                }
            )
        )
    else:
        reconcile(Path(TARGET))


if __name__ == "__main__":
    main()
