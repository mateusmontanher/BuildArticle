"""Write G6 Phase I closure aggregates: pilot population and evidence extraction.

Reads only the guarded, fingerprint-verified training projection. Writes aggregate
JSON (no identifiers, text, masks or per-pattern rows). No external call is made.
"""

from __future__ import annotations

import json
from pathlib import Path

from buildarticle.data.c064.g6 import population

ROOT = Path(__file__).resolve().parents[1]
OUTPUTS = {
    "population": ROOT / "data/reports/c064_g6_pilot_population_aggregate.json",
    "evidence": ROOT / "data/reports/c064_g6_evidence_extraction_aggregate.json",
}


def main() -> None:
    population_report, evidence_report = population.run()
    for key, report in (("population", population_report), ("evidence", evidence_report)):
        OUTPUTS[key].write_text(
            json.dumps(report, indent=2, sort_keys=True, ensure_ascii=False) + "\n",
            encoding="utf-8",
        )
    print(
        json.dumps(
            {
                "unique_error_patterns": population_report["unique_error_patterns"],
                "population_fingerprint": population_report["population_fingerprint"],
                "neighborhoods": evidence_report["counts"]["neighborhoods"],
            }
        )
    )


if __name__ == "__main__":
    main()
