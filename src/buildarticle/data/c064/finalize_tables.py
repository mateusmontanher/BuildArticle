"""Second build stage: master comparison, rankings, summaries, A1 deliverables, narrative docs.

    python -m buildarticle.data.c064.finalize_tables --root . --out data/processed/m1_1_c064
"""

from __future__ import annotations

import argparse
import json
import shutil
from pathlib import Path

from buildarticle.data.c064 import docs_build as db
from buildarticle.data.c064 import docs_decision as dd
from buildarticle.data.c064 import master as ms
from buildarticle.data.c064 import provenance as pv
from buildarticle.data.c064.build_tables import write_csv, write_json


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", type=Path, default=Path("."))
    ap.add_argument("--out", type=Path, default=Path("data/processed/m1_1_c064"))
    args = ap.parse_args()
    root = args.root.resolve()
    out = args.out if args.out.is_absolute() else (root / args.out).resolve()

    # A1
    write_csv(out / "provenance/dataset_inventory.csv", pv.inventory_rows(root, out))
    write_csv(out / "provenance/track_semantics.csv", pv.track_semantics_rows(out))
    write_csv(out / "provenance/prompt_lineage.csv", pv.lineage_rows())
    ex = pv.example_rows(root / "datasets")
    (out / "provenance").mkdir(parents=True, exist_ok=True)
    with (out / "provenance/provenance_examples.jsonl").open("w", encoding="utf-8", newline="\n") as fh:
        for row in ex:
            fh.write(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n")
    db.write(out / "provenance/raw_schema_report.md", db.raw_schema_report(out))
    db.write(out / "provenance/outcome_semantics.md", db.outcome_semantics(out))
    # A2 / A3
    db.write(out / "slam/slam_quantity_report.md", db.slam_quantity_report(out))
    db.write(out / "longitudinal/longitudinal_audit.md", db.longitudinal_audit(out))
    db.write(out / "longitudinal/split_integrity_report.md", db.split_integrity_report(out))
    # A4: keep the agent's own report and append the supervisor addendum
    a4 = out / "staple/exercise_bank_report_a4.md"
    if not a4.exists():
        shutil.copyfile(out / "staple/exercise_bank_report.md", a4)
    db.write(
        out / "staple/exercise_bank_report.md",
        a4.read_text(encoding="utf-8") + dd.staple_addendum(out),
    )
    # supervisor
    master = ms.master_rows(out)
    write_csv(out / "analysis/master_direction_comparison.csv", master)
    write_csv(out / "analysis/candidate_rankings.csv", ms.ranking_rows(master, out))
    write_json(out / "analysis/quantitative_summary.json", ms.quantitative_summary(out))
    db.write(out / "analysis/decision_support.md", dd.decision_support(out))
    db.write(out / "analysis/limitations.md", dd.limitations(out))
    print("finalize ok")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
