"""G3 analysis: assemble the stdlib-only analysis input, compute metrics and write the CSV/JSON/MD artefacts."""

import csv
import io
import json
from pathlib import Path
from typing import Any

from buildarticle.data.c064.g3 import adjudication as adj
from buildarticle.data.c064.g3 import blind
from buildarticle.data.c064.g3 import common as c
from buildarticle.data.c064.g3 import gna as gnam
from buildarticle.data.c064.g3 import metrics as mt
from buildarticle.data.c064.g3 import readiness as rd
from buildarticle.data.c064.g3 import runs as rn
from buildarticle.data.c064.g3 import taxonomy_v2 as t2

ANALYSIS = c.OUT / "analysis"
COPULA_V1 = adj.COPULA_V1
COPULA_V2 = adj.COPULA_V2
ADJ_V1 = adj.ADJ_V1
ADJ_V2 = adj.ADJ_V2


def _initial_rows() -> dict[tuple[int, str], dict[str, Any]]:
    out: dict[tuple[int, str], dict[str, Any]] = {}
    for r in c.jl_read(rn.VAL / "results_initial.jsonl"):
        out[(r["pass"], r["unit_id"])] = r
    return out


def build_data() -> dict[str, Any]:
    v2 = t2.load_frozen()
    vocab = rd.vocabularies(v2)
    units_full = rn.load_units()
    units = {
        u["unit_id"]: {k: u[k] for k in ("kind", "dataset", "language", "source_id", "prompt_key")}
        for u in units_full
    }
    init = _initial_rows()
    passes: dict[str, dict[str, Any]] = {}
    for p in (1, 2):
        rows = {}
        for r in rn.assemble_pass(p):
            i = init.get((p, r["unit_id"]))
            rec = r["record"]
            rows[r["unit_id"]] = {
                "valid": bool(r["valid"]),
                "strict_valid": bool(r["strict_valid"]),
                "outcome": r["outcome"],
                "attempt": r["attempt"],
                "canonicalized": bool(r["canonicalized"]),
                "subjects": sorted(s["subject_id"] for s in rec["subjects"]) if rec else None,
                "initial_strict_valid": bool(i and i["strict_valid"]),
                "initial_valid": bool(i and i["valid"]),
                "initial_strict_kind": (i["strict_kind"] if i else "execution_failure"),
                "initial_duplicate_subject": bool(
                    i and any("duplicate subject_id" in e for e in i["strict_errors"])
                ),
            }
        passes[str(p)] = rows
    ann = blind.load("a4_fresh_v2")
    fresh_ref = {
        uid: {
            "language": a["language"],
            "valid": a["valid"],
            "status": a["status"],
            "subjects": [
                {"id": s["subject_id"], "certainty": s["certainty"]}
                for s in a["reference_subjects"]
            ],
        }
        for uid, a in ann.items()
    }
    exp = {
        f"diag:{e['diagnostic_id']}": {
            "core": e["expected_core"],
            "absent": e["expected_absent"],
            "pair_id": e["pair_id"],
            "language": e["prompt_language"],
        }
        for e in c.jl_read(c.OUT / "diagnostics/diagnostic_expected_labels_v2.jsonl")
    }
    built = adj.build()
    mig = {r[1]: r for r in built["_mig_rows"]}
    gna_dec = {pid: v[0] for pid, v in adj.GNA_ADJUDICATION.items()}
    with (c.OUT / "targeted/targeted_sample_manifest.csv").open(encoding="utf-8", newline="") as fh:
        tgt_ids = [r["pilot_id"] for r in csv.DictReader(fh)]
    truth: dict[str, Any] = {}
    for pid in tgt_ids:
        if pid in mig:
            r = mig[pid]
            truth[pid] = {
                "scope": "full",
                "assigned": [x for x in r[4].split(";") if x],
                "uncertain": [x for x in r[5].split(";") if x],
                "gna": gna_dec.get(pid),
                "gna_subject": gnam.GNA,
            }
        else:
            truth[pid] = {
                "scope": "gna_only",
                "assigned": [],
                "uncertain": [],
                "gna": gna_dec[pid],
                "gna_subject": gnam.GNA,
            }
    p1, p2 = gnam.g2_passes()
    g2 = {pid: {"1": sorted(p1[pid]), "2": sorted(p2[pid])} for pid in tgt_ids}
    return {
        "taxonomy": {
            "version": v2["taxonomy_version"],
            "sha256": c.sha256_lf_file(c.V2_DIR / "shared_taxonomy.json"),
        },
        "vocab": {
            "full": vocab["full_raw_taxonomy"],
            "shared_candidate": vocab["shared_candidate_vocabulary"],
        },
        "units": units,
        "passes": passes,
        "fresh_reference": fresh_ref,
        "diagnostics_expected": exp,
        "targeted_truth": truth,
        "g2": g2,
        "gna_subject": gnam.GNA,
        "migration": {
            "renamed": {ADJ_V1: ADJ_V2},
            "not_comparable_v1_ids": [COPULA_V1],
            "semantic_pairs": {COPULA_V1: COPULA_V2},
        },
    }


def csv_text(rows: list[dict[str, Any]], cols: list[str] | None = None) -> str:
    buf = io.StringIO(newline="")
    cols = cols or (list(rows[0]) if rows else [])
    w = csv.writer(buf, lineterminator="\n")
    w.writerow(cols)
    for r in rows:
        w.writerow([r.get(k, "") for k in cols])
    return buf.getvalue()


def _flat(prefix: str, d: dict[str, Any], out: list[dict[str, Any]], scope: str) -> None:
    for k, v in d.items():
        if isinstance(v, dict) and "numerator" in v:
            out.append(
                {
                    "scope": scope,
                    "metric": f"{prefix}{k}",
                    "numerator": v["numerator"],
                    "denominator": v["denominator"],
                    "value": mt.rnd(v["value"]),
                    "ci95": "",
                }
            )
        elif isinstance(v, dict) and "point" in v:
            out.append(
                {
                    "scope": scope,
                    "metric": f"{prefix}{k}",
                    "numerator": "",
                    "denominator": "",
                    "value": v["point"],
                    "ci95": json.dumps(v["ci95"]),
                }
            )
        elif isinstance(v, dict):
            _flat(f"{prefix}{k}.", v, out, scope)
        elif isinstance(v, (int, float)) or v is None:
            out.append(
                {
                    "scope": scope,
                    "metric": f"{prefix}{k}",
                    "numerator": "",
                    "denominator": "",
                    "value": mt.rnd(v) if isinstance(v, float) else v,
                    "ci95": "",
                }
            )


def g2_baseline() -> dict[str, Any]:
    q = json.loads((c.G2_OUT / "analysis/quantitative_summary.json").read_text(encoding="utf-8"))
    by = {r["group"]: r for r in q["agreement_by_language"]}
    return {
        g: {
            "exact_agreement": by[g]["exact_agreement_incl_empty"],
            "mean_jaccard": by[g]["mean_jaccard_incl_empty"],
            "first_attempt_validity_pass1": by[g]["first_pass_structural_validity_pass1"],
            "first_attempt_validity_pass2": by[g]["first_pass_structural_validity_pass2"],
        }
        for g in ("slam_es", "staple_en", "combined_real")
    }


def run(out: Path = ANALYSIS) -> dict[str, Any]:
    data = build_data()
    res = mt.compute_all(data)
    shared = frozenset(data["vocab"]["shared_candidate"])
    fresh_uids = mt.group_units(data, "fresh", "combined")
    # per-subject tables (fresh)
    sub_rows: list[dict[str, Any]] = []
    for g, lang in (("slam_es", "es"), ("staple_en", "en"), ("combined", None)):
        uids = mt.group_units(data, "fresh", g)
        vocab = sorted(
            data["vocab"]["full"]["es"]
            if lang == "es"
            else data["vocab"]["full"]["en"]
            if lang == "en"
            else set(data["vocab"]["full"]["es"]) | set(data["vocab"]["full"]["en"])
        )
        for r in mt.per_subject_agreement(data, uids, vocab):
            sub_rows.append(
                {"group": g, "in_shared_candidate_vocabulary": int(r["subject_id"] in shared), **r}
            )
    conf_rows: list[dict[str, Any]] = []
    flags: dict[str, Any] = {}
    for g in ("slam_es", "staple_en", "combined"):
        uids = [u for u in mt.group_units(data, "fresh", g) if u in data["fresh_reference"]]
        for mode in ("strict", "aware"):
            for r in mt.per_subject_confusion(data, uids, mode):
                conf_rows.append(
                    {
                        "group": g,
                        "in_shared_candidate_vocabulary": int(r["subject_id"] in shared),
                        **r,
                    }
                )
        flags[g] = mt.flagged_subjects(
            [r for r in mt.per_subject_confusion(data, uids, "strict")], shared
        )
    tgt = mt.targeted_items(data)
    exp_changes = mt.expected_label_changes(data)
    gc = mt.gna_comparison(data)
    cats: dict[str, int] = {}
    for r in tgt:
        cats[r["item_status"]] = cats.get(r["item_status"], 0) + 1
    # known issues = the 18 disputes + gender_number_agreement items of the targeted sample
    by_item = {(r["pilot_id"], r["subject_id"]): r for r in tgt}
    known: list[dict[str, Any]] = []
    for i, d in enumerate(adj.DISPUTES, 1):
        item = by_item.get((d["pilot_id"], d["subject"]))
        if item is None:
            continue
        st = mt.issue_status(
            item["g2_correct_passes"], item["g3_correct_passes"], item["adjudicated_v2"]
        )
        known.append(
            {
                "issue": f"D{i:02d}",
                **item,
                "known_issue_status": st,
                "already_correct_in_g2": int(
                    item["g2_correct_passes"] == 2 and item["adjudicated_v2"] != "U"
                ),
            }
        )
    issue_counts: dict[str, int] = {}
    for r in known:
        issue_counts[r["known_issue_status"]] = issue_counts.get(r["known_issue_status"], 0) + 1
    diag_rows = mt.diagnostic_pairs(data)
    summary: dict[str, Any] = {
        "metrics": res,
        "per_language_material_error_flags": flags,
        "targeted": {
            "prompts": len({r["pilot_id"] for r in tgt}),
            "items": len(tgt),
            "item_status_counts": dict(sorted(cats.items())),
            "known_issue_status_counts_for_18_disputes": dict(sorted(issue_counts.items())),
            "expected_label_changes": len(
                [r for r in exp_changes if r["classification"] == "expected_label_change"]
            ),
            "note": "enriched for known problems; not representative of corpus-level performance",
        },
        "g2_historical_baseline": g2_baseline(),
        "fresh_vs_g2_note": "descriptive only: the fresh sample (30 SLAM + 30 STAPLE, different prompts, taxonomy v2) is not paired with the G2 pilot; no superiority is claimed",
        "outputs_classified": rn.outputs_used(),
        "fresh_prompts": len(fresh_uids),
    }
    # flattened fresh metrics csv
    flat: list[dict[str, Any]] = []
    for kind in ("fresh", "targeted", "diagnostic"):
        for g in ("slam_es", "staple_en", "combined"):
            key = f"{kind}:{g}"
            if key not in res["structural"]:
                continue
            _flat("structural.", res["structural"][key], flat, key)
            for vocab_name in ("full_raw_taxonomy", "shared_candidate_vocabulary"):
                _flat(f"stability.{vocab_name}.", res["stability"][key][vocab_name], flat, key)
            _flat("stability_ci.full.", res["stability"][key]["ci_full"], flat, key)
            _flat("stability_ci.shared.", res["stability"][key]["ci_shared"], flat, key)
    ref_rows: list[dict[str, Any]] = []
    for g, d in res["reference"].items():
        for mode, v in d.items():
            ref_rows.append(
                {
                    "group": g,
                    "interpretation": mode,
                    "prompts": v["prompts"],
                    "outputs": v["outputs"],
                    "tp": v["tp"],
                    "fp": v["fp"],
                    "fn": v["fn"],
                    "micro_precision": v["micro_precision"],
                    "micro_recall": v["micro_recall"],
                    "micro_f1": v["micro_f1"],
                    "micro_f1_ci95": json.dumps(v["micro_f1_ci"]["ci95"]),
                    "macro_f1": v["macro_f1"],
                    "subjects_in_macro": v["subjects_in_macro"],
                    "exact_set_agreement": f"{v['exact_set_agreement']['numerator']}/{v['exact_set_agreement']['denominator']}",
                    "exact_set_agreement_value": mt.rnd(v["exact_set_agreement"]["value"]),
                    "uncertain_reference_count": v["uncertain_reference_count"],
                }
            )
    files = {
        "targeted_regression_results.csv": csv_text(tgt),
        "expected_label_changes.csv": csv_text(
            exp_changes,
            [
                "pilot_id",
                "v1_subject",
                "v2_subject",
                "g2_pass1",
                "g2_pass2",
                "g3_pass1",
                "g3_pass2",
                "adjudicated_v2",
                "classification",
                "g3_matches_adjudicated_v2",
            ],
        ),
        "known_issue_status.csv": csv_text(known),
        "fresh_validation_metrics.csv": csv_text(
            flat, ["scope", "metric", "numerator", "denominator", "value", "ci95"]
        ),
        "diagnostic_results.csv": csv_text(diag_rows),
        "linguistic_reference_agreement.csv": csv_text(ref_rows),
        "per_subject_metrics.csv": csv_text(sub_rows),
        "per_subject_reference_confusion.csv": csv_text(conf_rows),
        "gender_number_agreement_comparison.csv": csv_text(gc["rows"]),
        "quantitative_summary.json": json.dumps(
            summary, indent=2, ensure_ascii=False, sort_keys=True
        )
        + "\n",
        "analysis_input.json": json.dumps(data, indent=1, ensure_ascii=False, sort_keys=True)
        + "\n",
    }
    for name, text in files.items():
        c.write_text(out / name, text)
    summary["files_sha256"] = {n: c.sha256_text(t) for n, t in files.items()}
    return {"summary": summary, "gna": gc["summary"], "data": data}
