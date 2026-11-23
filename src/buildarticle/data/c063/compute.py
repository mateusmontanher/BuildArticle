"""Deterministic recomputation of every C0.6.3 comparison from the raw normalised outputs.

Standard library only (+ ``metrics_core``): this file is shipped in the bundle as ``code/compute.py`` and
run by ``code/reproduce_offline.py`` with zero network access.
"""

import csv
import json
from collections import Counter
from pathlib import Path
from typing import Any

if __package__:
    from buildarticle.data.c063 import metrics_core as mc
else:  # shipped in the review bundle next to metrics_core.py
    import metrics_core as mc  # type: ignore[import-not-found,no-redef,unused-ignore]

STAGE1_ARMS = ("A", "B", "C")
STAGE2_ARMS = ("A", "C")

OUTPUT_FILES = {
    ("s1", "A"): ["stage1_A_cached.jsonl"],
    ("s1", "B"): ["stage1_B_pass1.jsonl", "stage1_B_pass2.jsonl"],
    ("s1", "C"): ["stage1_C_pass1.jsonl", "stage1_C_pass2.jsonl"],
    ("s2", "A"): ["stage2_A_pass1.jsonl", "stage2_A_pass2.jsonl"],
    ("s2", "C"): ["stage2_C_pass1.jsonl", "stage2_C_pass2.jsonl"],
}


def load_csv(path: Path) -> list[dict[str, str]]:
    return mc.load_csv(path)


def load_outputs(root: Path) -> dict[tuple[str, str], tuple[dict[str, Any], dict[str, Any]]]:
    out: dict[tuple[str, str], tuple[dict[str, Any], dict[str, Any]]] = {}
    for key, files in OUTPUT_FILES.items():
        passes: dict[int, dict[str, Any]] = {1: {}, 2: {}}
        for f in files:
            for rec in mc.load_jsonl(root / "outputs" / f):
                passes[int(rec["pass"])][rec["item_id"]] = rec
        out[key] = (passes[1], passes[2])
    return out


def write_csv(path: Path, rows: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    cols: list[str] = []
    for r in rows:
        for k in r:
            if k not in cols:
                cols.append(k)
    with path.open("w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=cols)
        w.writeheader()
        w.writerows(rows)


def _round(obj: Any) -> Any:
    if isinstance(obj, float):
        return round(obj, 6)
    if isinstance(obj, dict):
        return {k: _round(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [_round(v) for v in obj]
    return obj


def compute_all(root: Path, out_root: Path) -> dict[str, Any]:
    outs = load_outputs(root)
    m1 = {r["item_id"]: r for r in mc.load_csv(root / "samples" / "historical_20_manifest.csv")}
    m2 = {r["item_id"]: r for r in mc.load_csv(root / "samples" / "new_80_manifest.csv")}
    meta = {**m1, **m2}
    ids1 = sorted(m1)
    ids2 = sorted(m2)

    def direction(i: str) -> str:
        return str(meta[i]["direction"])

    def length(i: str) -> str:
        return mc.length_bucket(int(meta[i]["n_target_tokens"]))

    def dataset(i: str) -> str:
        return str(meta[i]["dataset"])

    metrics: dict[str, Any] = {"stage1": {}, "stage2": {}}
    lang_rows: list[dict[str, Any]] = []
    ev_rows: list[dict[str, Any]] = []
    subj_rows: list[dict[str, Any]] = []
    for stage, ids, arms in (("s1", ids1, STAGE1_ARMS), ("s2", ids2, STAGE2_ARMS)):
        for arm in arms:
            p1, p2 = outs[(stage, arm)]
            stats = mc.arm_stats(ids, p1, p2)
            ev = mc.evidence_variation(ids, p1, p2)
            by_dir = mc.grouped(ids, p1, p2, direction)
            by_len = mc.grouped(ids, p1, p2, length)
            by_ds = mc.grouped(ids, p1, p2, dataset)
            subj = mc.per_subject(ids, p1, p2)
            metrics["stage1" if stage == "s1" else "stage2"][arm] = {
                "overall": stats,
                "evidence": ev,
                "by_direction": by_dir,
                "by_length_bucket": by_len,
                "by_dataset": by_ds,
            }
            for d, s in by_dir.items():
                lang_rows.append({"stage": stage, "arm": arm, "direction": d, **s})
            ev_rows.append(
                {
                    "stage": stage,
                    "arm": arm,
                    **ev,
                    "evidence_role_counts": json.dumps(ev["evidence_role_counts"], sort_keys=True),
                }
            )
            for sid, s in subj.items():
                subj_rows.append(
                    {
                        "stage": stage,
                        "arm": arm,
                        "subject_id": sid,
                        "domain_id": sid.split(".")[0],
                        **s,
                    }
                )

    # sensitivity: projection onto subsets of subjects ----------------------------------------------
    tax = json.loads((root / "protocols" / "taxonomy_presence.json").read_text(encoding="utf-8"))
    all_subjects = frozenset(s["subject_id"] for d in tax["domains"] for s in d["subdomains"])
    flagged = frozenset(
        s["subject_id"]
        for d in tax["domains"]
        for s in d["subdomains"]
        if s["representability_status"] == "requires_definition_decision"
    )
    subsets = {
        "all_38": all_subjects,
        "excluding_6_requires_definition_decision": all_subjects - flagged,
        "excluding_person_number_agreement_only": all_subjects
        - {"verb_forms.person_number_agreement"},
        "excluding_person_number_and_subject_pronouns": all_subjects
        - {"verb_forms.person_number_agreement", "pronouns.subject_pronouns"},
    }
    metrics["sensitivity"] = {"flagged_subjects": sorted(flagged)}
    for stage, ids, arms in (("s2", ids2, STAGE2_ARMS), ("s1", ids1, STAGE1_ARMS)):
        metrics["sensitivity"][stage] = {
            name: {arm: mc.restricted_stats(ids, *outs[(stage, arm)], allowed) for arm in arms}
            for name, allowed in subsets.items()
        }

    # paired comparisons -------------------------------------------------------------------------
    arms1 = {a: outs[("s1", a)] for a in STAGE1_ARMS}
    rows1 = mc.paired_item_rows(ids1, arms1)
    for r in rows1:
        r.update(
            {
                "direction": direction(r["item_id"]),
                "dataset": dataset(r["item_id"]),
                "n_target_tokens": meta[r["item_id"]]["n_target_tokens"],
                "historical_stability_class": meta[r["item_id"]].get(
                    "historical_stability_class", ""
                ),
            }
        )
    metrics["stage1"]["paired"] = {
        "B_vs_A": mc.paired_summary(rows1, "A", "B"),
        "C_vs_B": mc.paired_summary(rows1, "B", "C"),
        "C_vs_A": mc.paired_summary(rows1, "A", "C"),
    }
    arms2 = {a: outs[("s2", a)] for a in STAGE2_ARMS}
    rows2 = mc.paired_item_rows(ids2, arms2)
    for r in rows2:
        r.update(
            {
                "direction": direction(r["item_id"]),
                "dataset": dataset(r["item_id"]),
                "n_target_tokens": meta[r["item_id"]]["n_target_tokens"],
                "exercise_type": meta[r["item_id"]]["exercise_type"],
                "length_bucket": length(r["item_id"]),
                "cue_class": meta[r["item_id"]]["cue_class"],
                "prompt": meta[r["item_id"]]["prompt"],
                "target_reference": meta[r["item_id"]]["target_reference"],
            }
        )
    metrics["stage2"]["paired"] = {"C_vs_A": mc.paired_summary(rows2, "A", "C")}
    paired_by_dir: dict[str, Any] = {}
    for d in sorted({direction(i) for i in ids2}):
        paired_by_dir[d] = mc.paired_summary([r for r in rows2 if r["direction"] == d], "A", "C")
    metrics["stage2"]["paired_by_direction"] = paired_by_dir

    # tag density ----------------------------------------------------------------------------------
    dens2 = mc.tag_density(ids2, arms2)
    dens1 = mc.tag_density(ids1, arms1)
    metrics["stage1"]["tag_density"] = dens1
    metrics["stage2"]["tag_density"] = dens2
    subjects = sorted(
        set(dens2["A"]["subject_counts_total_over_passes"])
        | set(dens2["C"]["subject_counts_total_over_passes"])
    )
    density_rows = []
    for sid in subjects:
        a = dens2["A"]["subject_counts_total_over_passes"].get(sid, 0)
        c = dens2["C"]["subject_counts_total_over_passes"].get(sid, 0)
        density_rows.append(
            {
                "stage": "s2",
                "subject_id": sid,
                "domain_id": sid.split(".")[0],
                "A_assignments_two_passes": a,
                "C_assignments_two_passes": c,
                "C_minus_A": c - a,
                "A_items_mean": a / 2,
                "C_items_mean": c / 2,
            }
        )
    for sid in sorted(
        set(dens1["A"]["subject_counts_total_over_passes"])
        | set(dens1["B"]["subject_counts_total_over_passes"])
        | set(dens1["C"]["subject_counts_total_over_passes"])
    ):
        row = {"stage": "s1", "subject_id": sid, "domain_id": sid.split(".")[0]}
        for arm in STAGE1_ARMS:
            row[f"{arm}_assignments_two_passes"] = dens1[arm][
                "subject_counts_total_over_passes"
            ].get(sid, 0)
        row["C_minus_A"] = row["C_assignments_two_passes"] - row["A_assignments_two_passes"]
        density_rows.append(row)

    # cross-arm union overlap ------------------------------------------------------------------
    def union_of(arm: str, stage: str, i: str) -> frozenset[str]:
        p1, p2 = outs[(stage, arm)]
        return mc.tagset(p1[i]) | mc.tagset(p2[i])

    cross: dict[str, Any] = {}
    for x, y, stage, ids in (
        ("A", "C", "s2", ids2),
        ("A", "B", "s1", ids1),
        ("B", "C", "s1", ids1),
        ("A", "C", "s1", ids1),
    ):
        shared = only_x = only_y = 0
        for i in ids:
            ux, uy = union_of(x, stage, i), union_of(y, stage, i)
            shared += len(ux & uy)
            only_x += len(ux - uy)
            only_y += len(uy - ux)
        cross[f"{stage}_{x}_vs_{y}"] = {
            "shared_subject_assignments": shared,
            f"only_{x}": only_x,
            f"only_{y}": only_y,
            "micro_jaccard": mc.rate(shared, shared + only_x + only_y),
            "mean_item_jaccard_of_unions": mc.mean(
                mc.jaccard(union_of(x, stage, i), union_of(y, stage, i)) for i in ids
            ),
        }
    metrics["cross_arm_union_overlap"] = cross
    metrics["denominators"] = {
        "stage1_items": len(ids1),
        "stage2_items": len(ids2),
        "outputs": {f"{s}_{a}": [len(outs[(s, a)][0]), len(outs[(s, a)][1])] for (s, a) in outs},
    }

    metrics = _round(metrics)
    write_csv(out_root / "comparisons" / "stage1_ablation.csv", rows1)
    write_csv(out_root / "comparisons" / "stage2_paired_item_results.csv", rows2)
    write_csv(out_root / "comparisons" / "per_subject_stability.csv", subj_rows)
    write_csv(out_root / "comparisons" / "per_language_results.csv", lang_rows)
    write_csv(out_root / "comparisons" / "evidence_span_comparison.csv", ev_rows)
    write_csv(out_root / "comparisons" / "tag_density_analysis.csv", density_rows)
    (out_root / "analysis").mkdir(parents=True, exist_ok=True)
    (out_root / "analysis" / "metrics.json").write_text(
        json.dumps(metrics, ensure_ascii=False, indent=1, sort_keys=True) + "\n", encoding="utf-8"
    )
    return metrics


def count_statuses(root: Path) -> dict[str, dict[str, int]]:
    outs = load_outputs(root)
    return {
        f"{s}_{a}_p{p}": dict(
            Counter(r["classification_status"] for r in outs[(s, a)][p - 1].values())
        )
        for (s, a) in outs
        for p in (1, 2)
    }
