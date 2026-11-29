"""V0 CLI: materialize (or reproduce) the restricted validation snapshot stores.

Usage::

    uv run python scripts/v0_materialize.py materialize [REVISION]

A first run publishes ``data/processed/m2_validation/restricted/<REVISION>/``; a later run with
the same revision rebuilds in staging and only verifies the logical fingerprints (nothing is
written). Prints aggregate counts and fingerprints only (no identifiers, no outcomes).
"""

from __future__ import annotations

import json
import sys
import time

from buildarticle.data.v0.materialize import materialize


def main(argv: list[str]) -> int:
    if not argv or argv[0] != "materialize":
        print(__doc__)
        return 2
    revision = argv[1] if len(argv) > 1 else "v1"
    started = time.perf_counter()
    result = materialize(revision)
    print(
        json.dumps(
            {
                "revision": result.revision,
                "status": result.status,
                "reproduced_existing_revision": result.reproduced,
                "seconds": round(time.perf_counter() - started, 1),
                "counts": result.counts,
                "fingerprints": result.fingerprints,
            },
            indent=1,
            sort_keys=True,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
