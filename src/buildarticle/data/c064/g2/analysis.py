"""Build the bundle-safe metrics input from raw pilot results and write the analysis tables.

The exported per-unit records contain subject IDs, offsets and lengths but never prompt or evidence text, so the
same metrics can be recomputed offline from the review bundle.
"""

import csv
import json
from pathlib import Path
from typing import Any

from buildarticle.data.c064.g2 import metrics as mt
from buildarticle.data.c064.g2 import reference as rf
from buildarticle.data.c064.g2 import runs as rn
from buildarticle.data.c064.g2 import taxonomy as tx

ANALYSIS = rn.OUT / "analysis"


def _jl(path: Path) -> list[dict[str, Any]]:
    return [json.loads(x) for x in path.read_text(encoding="utf-8").splitlines() if x.strip()]


def export_pass(pass_no: int, units: dict[str, dict[str, Any]]) -> list[dict[str, Any]]:
    initial = {
        r["unit_id"]: r for r in rn._results("results_initial.jsonl") if r["pass"] == pass_no
    }
    rows = []
    for r in rn.assemble_pass(pass_no):
        rec = r["record"]
        ev = []
        if r["valid"] and rec:
            for s in rec["subjects"]:
                for e in s["evidence"]:
                    ev.append(
                        {
                            "subject_id": s["subject_id"],
                            "start": e["start"],
                            "end": e["end"],
                            "text_length": len(e["text"]),
                            "occurrences_in_prompt": e["occurrences_in_prompt"],
                        }
                    )
        ini = initial.get(r["unit_id"])
        rows.append(
            {
                "unit_id": r["unit_id"],
                "kind": r["kind"],
                "dataset": r["dataset"],
                "prompt_key": r["prompt_key"],
                "language": r["language"],
                "outcome": r["outcome"],
                "valid": r["valid"],
                "attempt": r["attempt"],
                "subjects": sorted(s["subject_id"] for s in rec["subjects"])
                if r["valid"] and rec
                else None,
                "evidence": ev,
                "invalid_evidence_strings": sum(
                    1 for e in (r["errors"] or []) if "not found verbatim" in e
                ),
                "initial_outcome": ini["outcome"] if ini else "execution_failure",
                "initial_valid": bool(ini and ini["valid"]),
                "prompt_length": len(units[r["unit_id"]]["original_prompt"]),
            }
        )
    return rows


def reference_export() -> list[dict[str, Any]]:
    return [
        {
            "pilot_id": uid,
            "valid": r["valid"],
            "status": r["status"],
            "subjects": [
                {"subject_id": s["subject_id"], "certainty": s["certainty"]}
                for s in r["candidate_reference_subjects"]
            ],
            "uncertainties_count": len(r["uncertainties"]),
        }
        for uid, r in sorted(rf.load_reference().items())
    ]


def metrics_input(
    pass1: list[dict[str, Any]],
    pass2: list[dict[str, Any]],
    reference: list[dict[str, Any]],
    diag_expected: list[dict[str, Any]],
    taxonomy_rows: list[dict[str, Any]],
) -> dict[str, Any]:
    """Assemble the dict consumed by ``metrics`` from exported rows (shared with offline reproduction)."""
    units = {
        r["unit_id"]: {
            "kind": r["kind"],
            "dataset": r["dataset"],
            "language": r["language"],
            "prompt_key": r["prompt_key"],
            "prompt_length": r["prompt_length"],
        }
        for r in pass1
    }
    return {
        "units": units,
        "passes": {"1": {r["unit_id"]: r for r in pass1}, "2": {r["unit_id"]: r for r in pass2}},
        "initial_valid": {
            "1": {r["unit_id"]: r["initial_valid"] for r in pass1},
            "2": {r["unit_id"]: r["initial_valid"] for r in pass2},
        },
        "initial_outcome": {
            "1": {r["unit_id"]: r["initial_outcome"] for r in pass1},
            "2": {r["unit_id"]: r["initial_outcome"] for r in pass2},
        },
        "reference": {r["pilot_id"]: r for r in reference},
        "diagnostics_expected": {
            r["diagnostic_id"]: {
                "pair_id": r["pair_id"],
                "language": r["prompt_language"],
                "core": r["expected_core"],
                "absent": r["expected_absent"],
            }
            for r in diag_expected
        },
        "taxonomy_status": {r["subject_id"]: r["equivalence_status"] for r in taxonomy_rows},
        "subject_languages": {r["subject_id"]: r["languages"] for r in taxonomy_rows},
    }


def taxonomy_rows() -> list[dict[str, Any]]:
    tax = tx.load_frozen()
    return [
        {
            "subject_id": s["subject_id"],
            "equivalence_status": s["cross_language_equivalence_status"],
            "languages": s["applicable_languages"],
        }
        for s in tx.all_subjects(tax)
    ]


def flatten(row: dict[str, Any]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for k, v in row.items():
        if isinstance(v, dict) and set(v) == {"numerator", "denominator", "value"}:
            out[f"{k}_num"], out[f"{k}_den"], out[f"{k}"] = (
                v["numerator"],
                v["denominator"],
                v["value"],
            )
        elif isinstance(v, (list, dict)):
            out[k] = json.dumps(v, ensure_ascii=False, sort_keys=True)
        else:
            out[k] = v
    return out


def write_csv(path: Path, rows: list[dict[str, Any]]) -> None:
    flat = [flatten(r) for r in rows]
    cols: list[str] = []
    for r in flat:
        for k in r:
            if k not in cols:
                cols.append(k)
    with path.open("w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=cols, lineterminator="\n")
        w.writeheader()
        w.writerows(flat)


def run(out: Path = ANALYSIS) -> dict[str, Any]:
    out.mkdir(parents=True, exist_ok=True)
    units = {u["unit_id"]: u for u in rn.load_units()}
    p1, p2 = export_pass(1, units), export_pass(2, units)
    ref = reference_export()
    diag = _jl(rn.PILOT / "diagnostics/diagnostic_expected_labels.jsonl")
    data = metrics_input(p1, p2, ref, diag, taxonomy_rows())
    tables = mt.compute_all(data)
    names = {
        "agreement_by_language": "agreement_by_language.csv",
        "agreement_by_subject": "agreement_by_subject.csv",
        "coverage": "coverage.csv",
        "label_density": "label_density.csv",
        "subject_frequencies": "subject_frequencies.csv",
        "evidence_integrity": "evidence_integrity.csv",
        "bilingual_diagnostics": "bilingual_diagnostics.csv",
        "provisional_reference_comparison": "provisional_reference_comparison.csv",
        "disputed_labels": "disputed_labels.csv",
    }
    for key, name in names.items():
        write_csv(out / name, tables[key])
    for n, rows in ((1, p1), (2, p2)):
        (out / f"pass_{n}_export.jsonl").write_text(
            "".join(json.dumps(r, ensure_ascii=False, sort_keys=True) + "\n" for r in rows),
            encoding="utf-8",
            newline="\n",
        )
    (out / "reference_export.jsonl").write_text(
        "".join(json.dumps(r, ensure_ascii=False, sort_keys=True) + "\n" for r in ref),
        encoding="utf-8",
        newline="\n",
    )
    summary = {
        "diagnostic_summary": tables["diagnostic_summary"],
        "agreement_by_language": tables["agreement_by_language"],
        "coverage": tables["coverage"],
        "label_density": tables["label_density"],
        "provisional_reference_comparison": tables["provisional_reference_comparison"],
    }
    (out / "quantitative_summary.json").write_text(
        json.dumps(summary, indent=1, ensure_ascii=False, sort_keys=True) + "\n",
        encoding="utf-8",
        newline="\n",
    )
    return summary
