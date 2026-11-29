"""Record C2 reproducibility from two materialization run logs (aggregate JSON only).

    .venv\\Scripts\\python.exe -B scripts/c2_reproducibility.py RUN1.json RUN2.json

RUN1 publishes the revision; RUN2 rebuilds it from scratch in an isolated staging file and the
publisher refuses unless every logical fingerprint matches the published revision.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

from buildarticle.data.c2.access import verify_pinned

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "data/reports/c2_reproducibility.json"
KEYS = ("factual_logical_sha256", "model_logical_sha256", "logical_sha256")


def main() -> None:
    runs = [json.loads(Path(p).read_text(encoding="utf-8-sig")) for p in sys.argv[1:3]]
    first, second = runs
    same = all(first["fingerprints"][k] == second["fingerprints"][k] for k in KEYS)
    report = {
        "schema": "c2-reproducibility-v1",
        "result": "PASS"
        if same
        and second["fingerprints"].get("reproduced_existing_revision") == "true"
        and first["counts"] == second["counts"]
        and first["preprocessing"] == second["preprocessing"]
        else "FAIL",
        "runs": [
            {
                "seconds": r["seconds"],
                "fingerprints": {k: r["fingerprints"][k] for k in KEYS},
                "reproduced_existing_revision": r["fingerprints"].get(
                    "reproduced_existing_revision", "false"
                ),
            }
            for r in runs
        ],
        "counts": first["counts"],
        "immutable_inputs_after_runs": verify_pinned(ROOT),
        "precision": {
            "durations": "exact fractions, one rounding to IEEE-754 double per value",
            "days": "exact decimals of the source text; one rounding per difference",
            "priors_and_c1_1_mean": "exact rationals, one rounding",
            "fills": "math.fsum (correctly rounded) / n",
            "qa_tolerance_abs": 1e-9,
            "fingerprint_serialisation": "JSON with shortest round-trip float repr",
        },
    }
    OUT.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(report["result"])


if __name__ == "__main__":
    main()
