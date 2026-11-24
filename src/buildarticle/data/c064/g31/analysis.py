"""Offline analysis of the G3.1-FC targeted revalidation: builds ``analysis_input.json`` and runs the pure metrics."""

import csv
import io
import json
from pathlib import Path
from typing import Any

from buildarticle.data.c064.g2 import taxonomy as tx
from buildarticle.data.c064.g31 import common as c
from buildarticle.data.c064.g31 import design, runs
from buildarticle.data.c064.g31 import metrics as m
from buildarticle.data.c064.g31 import taxonomy_v21 as t21

ANALYSIS = c.OUT / "analysis"
FINDINGS = ("N1", "N2", "N3", "N4", "D1", "D2", "D3", "D4")


def build_input() -> dict[str, Any]:
    tax = t21.load_frozen()
    units = {u["unit_id"]: u for u in design.all_units()}
    passes: dict[str, dict[str, Any]] = {"1": {}, "2": {}}
    for p in (1, 2):
        for row in runs.assemble_pass(p):
            rec = row["record"]
            passes[str(p)][row["unit_id"]] = {
                "valid": row["valid"],
                "strict_valid": row["strict_valid"],
                "subjects": sorted(s["subject_id"] for s in rec["subjects"]) if rec else None,
            }
    initial = [
        {
            "unit_id": r["unit_id"],
            "pass": r["pass"],
            "strict_valid": r["strict_valid"],
            "valid": r["valid"],
            "canonicalized": r["canonicalized"],
        }
        for r in c.jl_read(runs.VAL / "results_initial.jsonl")
    ]
    g3 = json.loads((c.G3_OUT / "analysis/analysis_input.json").read_text(encoding="utf-8"))
    hist = []
    for uid, u in units.items():
        if u["source_type"] != "slam_real_training_present":
            continue
        gid = f"tgt:{u['source_id']}"
        ok = gid in g3["passes"]["1"] and all(g3["passes"][p][gid]["valid"] for p in ("1", "2"))
        truth = g3["targeted_truth"].get(u["source_id"])
        hist.append(
            {
                "unit_id": uid,
                "passes": [g3["passes"][p][gid]["subjects"] for p in ("1", "2")] if ok else None,
                "reference_subjects": truth["assigned"] if truth else [],
            }
        )
    exp = design.expectation_rows()
    exp_by_unit = {e["unit_id"]: e["expectations"] for e in exp}
    ledger = runs.load_ledger()
    return {
        "taxonomy": {"version": tax["taxonomy_version"], "sha256": tx.taxonomy_sha256(tax)},
        "units": {
            uid: {"language": u["language"], "source_type": u["source_type"]}
            for uid, u in units.items()
        },
        "passes": passes,
        "initial_results": initial,
        "ledger": [
            {
                k: r[k]
                for k in (
                    "run_id",
                    "pass",
                    "attempt",
                    "language",
                    "batch_size",
                    "outputs_valid",
                    "outputs_strict_valid",
                )
            }
            for r in ledger
        ],
        "all_subject_ids": sorted(s["subject_id"] for s in tx.all_subjects(tax)),
        "subject_ids_by_language": {
            lang: sorted(tx.subject_ids_for(tax, lang)) for lang in ("es", "en")
        },
        "expectations": exp,
        "expectations_by_unit": exp_by_unit,
        "gna_units": ["G31-R05", "G31-R06", "G31-F09"],
        "finding_ids": list(FINDINGS),
        "historical": hist,
        "criteria": json.loads((c.CONFIG / "acceptance_criteria.json").read_text(encoding="utf-8")),
    }


def _csv(rows: list[dict[str, Any]], cols: list[str] | None = None) -> str:
    buf = io.StringIO()
    cols = cols or (list(rows[0]) if rows else [])
    w = csv.DictWriter(buf, fieldnames=cols, lineterminator="\n", extrasaction="ignore")
    w.writeheader()
    for r in rows:
        w.writerow(
            {k: (json.dumps(v) if isinstance(v, (list, dict, bool)) else v) for k, v in r.items()}
        )
    return buf.getvalue()


def run(out: Path = ANALYSIS) -> dict[str, Any]:
    data = build_input()
    res = m.compute_all(data)
    c.write_json(out / "analysis_input.json", data)
    c.write_json(out / "quantitative_summary.json", res)
    flat = []
    for sect in ("structural",):
        for k, v in res[sect].items():
            flat.append({"section": sect, "metric": k, "value": v})
    st = res["stability"]
    for k in (
        "prompts_compared",
        "exact_set_agreement",
        "exact_set_agreement_value",
        "mean_jaccard",
    ):
        flat.append({"section": "stability", "metric": k, "value": st[k]})
    for k in (
        "critical_expectations",
        "critical_expectation_compliance",
        "control_expectations",
        "control_regression_count",
        "gender_number_agreement_inter_pass_disagreements",
    ):
        flat.append({"section": "semantic", "metric": k, "value": res["semantic"][k]})
    flat.append(
        {
            "section": "semantic",
            "metric": "unresolved_ambiguities",
            "value": len(res["semantic"]["unresolved_ambiguities"]),
        }
    )
    for subj, d in st["per_subject_agreement"].items():
        flat.append(
            {
                "section": "per_subject_agreement",
                "metric": subj,
                "value": f"{d['assigned_in_both_passes']}/{d['assigned_in_either_pass']}",
            }
        )
    c.write_text(out / "targeted_metrics.csv", _csv(flat, ["section", "metric", "value"]))
    c.write_text(out / "finding_resolution_results.csv", _csv(res["per_finding"]))
    ctrl_rows = [
        *(
            {"kind": "stable_regression", **r}
            for r in res["semantic"]["control_stable_regressions"]
        ),
        *(
            {"kind": "single_pass_deviation", **r}
            for r in res["semantic"]["control_single_pass_deviations"]
        ),
        *({"kind": "paired_history", **r} for r in res["paired_history"]["rows"]),
    ]
    c.write_text(
        out / "regression_controls.csv",
        _csv(
            ctrl_rows,
            [
                "kind",
                "unit_id",
                "subject_id",
                "class",
                "expect",
                "met_pass_1",
                "met_pass_2",
                "historical_v2_met_both_passes",
                "v21_met_both_passes",
                "category",
            ],
        )
        if ctrl_rows
        else "kind,unit_id,subject_id\n",
    )
    return res


if __name__ == "__main__":
    r = run()
    print(
        json.dumps(
            {k: r[k] for k in ("structural", "all_operational_criteria_met", "acceptance_checks")},
            indent=1,
        )[:2500]
    )
    print(json.dumps(r["semantic"]["critical_failures"], indent=1))
    print(
        json.dumps(r["semantic"]["control_stable_regressions"]),
        json.dumps(r["semantic"]["control_single_pass_deviations"]),
    )
    print(json.dumps(r["stability"]["exact_set_agreement"]), r["stability"]["mean_jaccard"])
    print(json.dumps(r["paired_history"]["counts"]))
    for f in r["per_finding"]:
        print(f["finding_id"], f["number_of_test_cases"], f["compliance"], f["remaining_issue"])
