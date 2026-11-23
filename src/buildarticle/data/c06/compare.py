"""Agreement / coverage / stability metrics between C0.6 Haiku labels and cached V3/V4 labels.

These are AGREEMENT statistics only. V3 and V4 are not ground truth, so nothing here is precision,
recall or F1 against truth, and none of it measures pedagogical validity.
"""

import csv
import json
import sqlite3
from collections import Counter
from pathlib import Path
from typing import Any


def _domains(subject_ids: list[str]) -> set[str]:
    return {s.split(".", 1)[0] for s in subject_ids}


def jaccard(a: set[str], b: set[str]) -> float | None:
    if not a and not b:
        return None
    return len(a & b) / len(a | b)


def load_rows(
    queue_db: Path, manifest_path: Path, reference_path: Path, pass_id: str
) -> list[dict[str, Any]]:
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    ref = json.loads(reference_path.read_text(encoding="utf-8"))
    db = sqlite3.connect(f"file:{queue_db.as_posix()}?mode=ro", uri=True)
    db.row_factory = sqlite3.Row
    res = {
        r["item_hash"]: r for r in db.execute("SELECT * FROM results WHERE pass_id=?", (pass_id,))
    }
    rows = []
    for m in manifest["items"]:
        h = m["item_hash"]
        r = res.get(h)
        rec = json.loads(r["record_json"]) if r else None
        rows.append(
            {
                **{
                    k: m[k]
                    for k in (
                        "item_id",
                        "item_hash",
                        "dataset",
                        "track",
                        "cell",
                        "weight",
                        "language_direction",
                        "exercise_type",
                    )
                },
                "haiku_status": rec["classification_status"] if rec else "NOT_COMPLETED",
                "haiku_subjects": sorted(t["subject_id"] for t in rec["all_tags"]) if rec else [],
                "haiku_strengths": [t["evidence_strength"] for t in rec["all_tags"]] if rec else [],
                "haiku_candidates": rec["candidate_subject_ids"] if rec else [],
                "v3_status": ref[h]["v3"]["status"],
                "v3_subjects": ref[h]["v3"]["subject_ids"],
                "v4_status": ref[h]["v4"]["status"],
                "v4_subjects": ref[h]["v4"]["subject_ids"],
            }
        )
    return rows


def summarize(rows: list[dict[str, Any]]) -> dict[str, Any]:
    n = len(rows)

    def block(sel: list[dict[str, Any]]) -> dict[str, Any]:
        k = len(sel)
        out: dict[str, Any] = {"n": k}
        for name in ("haiku", "v3", "v4"):
            st = Counter(r[f"{name}_status"] for r in sel)
            tags = [r[f"{name}_subjects"] for r in sel]
            classified = [
                t for t, r in zip(tags, sel, strict=True) if r[f"{name}_status"] == "classified"
            ]
            out[name] = {
                "status": dict(st),
                "classified_rate": round(st.get("classified", 0) / k, 4) if k else None,
                "multilabel_items": sum(len(t) > 1 for t in classified),
                "mean_tags_per_classified": round(sum(map(len, classified)) / len(classified), 3)
                if classified
                else None,
            }
        for other in ("v3", "v4"):
            both = [
                r
                for r in sel
                if r["haiku_status"] == "classified" and r[f"{other}_status"] == "classified"
            ]
            sub = [
                x
                for r in both
                if (x := jaccard(set(r["haiku_subjects"]), set(r[f"{other}_subjects"]))) is not None
            ]
            dom = [
                x
                for r in both
                if (x := jaccard(_domains(r["haiku_subjects"]), _domains(r[f"{other}_subjects"])))
                is not None
            ]
            out[f"haiku_vs_{other}"] = {
                "both_classified": len(both),
                "exact_subdomain_set_match": sum(
                    set(r["haiku_subjects"]) == set(r[f"{other}_subjects"]) for r in both
                ),
                "exact_domain_set_match": sum(
                    _domains(r["haiku_subjects"]) == _domains(r[f"{other}_subjects"]) for r in both
                ),
                "any_subdomain_overlap": sum(
                    bool(set(r["haiku_subjects"]) & set(r[f"{other}_subjects"])) for r in both
                ),
                "any_domain_overlap": sum(
                    bool(_domains(r["haiku_subjects"]) & _domains(r[f"{other}_subjects"]))
                    for r in both
                ),
                "mean_subdomain_jaccard": round(sum(sub) / len(sub), 4) if sub else None,
                "mean_domain_jaccard": round(sum(dom) / len(dom), 4) if dom else None,
                "status_matrix": {
                    f"{other}:{a}->haiku:{b}": c
                    for (a, b), c in sorted(
                        Counter((r[f"{other}_status"], r["haiku_status"]) for r in sel).items()
                    )
                },
            }
        return out

    result: dict[str, Any] = {"overall": block(rows)}
    for key in ("dataset", "track"):
        result[f"by_{key}"] = {
            v: block([r for r in rows if r[key] == v]) for v in sorted({r[key] for r in rows})
        }
    freq: dict[str, Any] = {}
    for name in ("haiku", "v3", "v4"):
        c: Counter[str] = Counter()
        for r in rows:
            c.update(r[f"{name}_subjects"])
        freq[name] = dict(c.most_common())
    result["subdomain_frequency"] = freq
    result["haiku_strength_distribution"] = dict(
        Counter(s for r in rows for s in r["haiku_strengths"])
    )
    result["n_items"] = n
    return result


def write_item_csv(rows: list[dict[str, Any]], path: Path) -> None:
    fields = [
        "item_id",
        "item_hash",
        "dataset",
        "track",
        "language_direction",
        "exercise_type",
        "cell",
        "haiku_status",
        "haiku_subjects",
        "haiku_strengths",
        "haiku_candidates",
        "v3_status",
        "v3_subjects",
        "v4_status",
        "v4_subjects",
    ]
    with path.open("w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=fields)
        w.writeheader()
        for r in rows:
            w.writerow({k: ("|".join(r[k]) if isinstance(r[k], list) else r[k]) for k in fields})
