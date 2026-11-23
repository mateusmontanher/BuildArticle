"""Gate G1 metrics: agreement between two independent Haiku v2 passes (agreement, not accuracy)."""

import csv
import json
import sqlite3
from collections import Counter, defaultdict
from statistics import mean
from typing import Any

from buildarticle.data.c061.passes import PASS1, PASS2


def jaccard(a: set[str], b: set[str]) -> float:
    return 1.0 if not a and not b else len(a & b) / len(a | b)


def load_runs(db: sqlite3.Connection, pass_id: str) -> dict[str, dict[str, Any]]:
    out: dict[str, dict[str, Any]] = {}
    for r in db.execute("SELECT item_hash, record_json FROM results WHERE pass_id=?", (pass_id,)):
        rec = json.loads(r[1])
        rec["tags"] = {t["subject_id"]: t for t in rec["all_tags"]}
        out[r[0]] = rec
    return out


def paired(db: sqlite3.Connection) -> list[dict[str, Any]]:
    p1, p2 = load_runs(db, PASS1), load_runs(db, PASS2)
    meta = {
        r["key_sha"]: r
        for r in db.execute("SELECT key_sha, item_id, dataset, track, input_json FROM content_keys")
    }
    rows = []
    for key in sorted(set(p1) & set(p2)):
        a, b = p1[key], p2[key]
        sa, sb = set(a["tags"]), set(b["tags"])
        inp = json.loads(meta[key]["input_json"])
        rows.append(
            {
                "content_key": key,
                "item_id": meta[key]["item_id"],
                "dataset": meta[key]["dataset"],
                "track": meta[key]["track"],
                "direction": f"{inp['source_language']}>{inp['target_language']}",
                "exercise_type_shown": inp["exercise_type"],
                "prompt": inp["prompt"],
                "target_reference": inp["target_reference"]["text"],
                "ref_words": len(inp["target_reference"]["text"].split()),
                "status_pass1": a["classification_status"],
                "status_pass2": b["classification_status"],
                "tags_pass1": sorted(sa),
                "tags_pass2": sorted(sb),
                "common": sorted(sa & sb),
                "only_pass1": sorted(sa - sb),
                "only_pass2": sorted(sb - sa),
                "jaccard": jaccard(sa, sb),
                "status_agree": a["classification_status"] == b["classification_status"],
                "exact_tags": sa == sb,
                "exact_status_and_tags": sa == sb
                and a["classification_status"] == b["classification_status"],
                "any_shared_tag": bool(sa & sb),
                "rec1": a,
                "rec2": b,
            }
        )
    return rows


def _summ(rows: list[dict[str, Any]]) -> dict[str, Any]:
    n = len(rows)
    cl = [
        r for r in rows if r["status_pass1"] == "classified" and r["status_pass2"] == "classified"
    ]
    return {
        "n": n,
        "status_agree": sum(r["status_agree"] for r in rows),
        "exact_status_and_tags": sum(r["exact_status_and_tags"] for r in rows),
        "exact_tags": sum(r["exact_tags"] for r in rows),
        "mean_jaccard_all": round(mean(r["jaccard"] for r in rows), 4) if n else None,
        "n_classified_both": len(cl),
        "exact_tags_classified_both": sum(r["exact_tags"] for r in cl),
        "mean_jaccard_classified_both": round(mean(r["jaccard"] for r in cl), 4) if cl else None,
        "any_shared_tag_classified_both": sum(r["any_shared_tag"] for r in cl),
        "mean_tags_pass1": round(mean(len(r["tags_pass1"]) for r in rows), 3) if n else None,
        "mean_tags_pass2": round(mean(len(r["tags_pass2"]) for r in rows), 3) if n else None,
    }


def metrics(rows: list[dict[str, Any]]) -> dict[str, Any]:
    out: dict[str, Any] = {"overall": _summ(rows)}
    for field in ("dataset", "track", "direction", "exercise_type_shown"):
        groups: dict[str, list[dict[str, Any]]] = defaultdict(list)
        for r in rows:
            groups[r[field]].append(r)
        out[f"by_{field}"] = {k: _summ(v) for k, v in sorted(groups.items())}
    bands = {"<=4 words": (0, 4), "5-6 words": (5, 6), "7+ words": (7, 99)}
    out["by_length"] = {
        name: _summ([r for r in rows if lo <= r["ref_words"] <= hi])
        for name, (lo, hi) in bands.items()
    }
    out["status_transitions"] = dict(
        Counter(f"{r['status_pass1']} -> {r['status_pass2']}" for r in rows)
    )
    # per-subdomain reproducibility: of tags seen in either pass, how many in both
    per: dict[str, Counter[str]] = defaultdict(Counter)
    for r in rows:
        for t in r["common"]:
            per[t]["both"] += 1
        for t in r["only_pass1"]:
            per[t]["only_pass1"] += 1
        for t in r["only_pass2"]:
            per[t]["only_pass2"] += 1
    out["per_subdomain"] = {
        t: {
            **dict(c),
            "both": c["both"],
            "seen_total": sum(c.values()),
            "reproducibility": round(c["both"] / sum(c.values()), 3),
        }
        for t, c in sorted(per.items(), key=lambda kv: -sum(kv[1].values()))
    }
    n_common = sum(len(r["common"]) for r in rows)
    n1 = sum(len(r["tags_pass1"]) for r in rows)
    n2 = sum(len(r["tags_pass2"]) for r in rows)
    out["tag_volume"] = {
        "tags_pass1": n1,
        "tags_pass2": n2,
        "common_tags": n_common,
        "only_pass1": sum(len(r["only_pass1"]) for r in rows),
        "only_pass2": sum(len(r["only_pass2"]) for r in rows),
        "tag_level_jaccard_micro": round(n_common / (n1 + n2 - n_common), 4),
        "strength_pass1": dict(
            Counter(t["evidence_strength"] for r in rows for t in r["rec1"]["all_tags"])
        ),
        "strength_pass2": dict(
            Counter(t["evidence_strength"] for r in rows for t in r["rec2"]["all_tags"])
        ),
        "pass2_more_tags_items": sum(len(r["tags_pass2"]) > len(r["tags_pass1"]) for r in rows),
        "pass1_more_tags_items": sum(len(r["tags_pass1"]) > len(r["tags_pass2"]) for r in rows),
        "equal_tag_count_items": sum(len(r["tags_pass2"]) == len(r["tags_pass1"]) for r in rows),
    }
    # common tags whose pass-1 / pass-2 evidence spans differ
    diff_span = 0
    for r in rows:
        for t in r["common"]:
            if (
                r["rec1"]["tags"][t]["evidence_text"].casefold()
                != r["rec2"]["tags"][t]["evidence_text"].casefold()
            ):
                diff_span += 1
    out["evidence"] = {
        "common_tags_with_different_evidence_span": diff_span,
        "common_tags": n_common,
        "note": "every tag already passed verbatim-span validation at ingestion; invalid spans are "
        "rejected, so 0 invalid spans exist in stored results",
    }
    return out


def write_csv(rows: list[dict[str, Any]], path: Any) -> None:
    cols = [
        "item_id",
        "content_key",
        "dataset",
        "track",
        "direction",
        "exercise_type_shown",
        "prompt",
        "target_reference",
        "status_pass1",
        "status_pass2",
        "tags_pass1",
        "tags_pass2",
        "common",
        "only_pass1",
        "only_pass2",
        "jaccard",
        "exact_tags",
        "stability_tier",
    ]
    with open(path, "w", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(cols)
        for r in sorted(rows, key=lambda x: x["item_id"]):
            tier = (
                "interpass_stable"
                if r["exact_status_and_tags"] and r["tags_pass1"]
                else ("partially_stable" if r["common"] else "no_shared_tag")
            )
            w.writerow(
                [
                    r["item_id"],
                    r["content_key"],
                    r["dataset"],
                    r["track"],
                    r["direction"],
                    r["exercise_type_shown"],
                    r["prompt"],
                    r["target_reference"],
                    r["status_pass1"],
                    r["status_pass2"],
                    "|".join(r["tags_pass1"]),
                    "|".join(r["tags_pass2"]),
                    "|".join(r["common"]),
                    "|".join(r["only_pass1"]),
                    "|".join(r["only_pass2"]),
                    round(r["jaccard"], 4),
                    r["exact_tags"],
                    tier,
                ]
            )
