"""Reproducible pilot / production-batch analysis for C0.6 (agreement and stability, not accuracy).

``python -m buildarticle.data.c06.analysis`` reads the queue DB and the pilot manifest read-only and
writes ``pilot-analysis.json``. Nothing here is precision/recall/F1: V3/V4 are not ground truth and
no human gold exists.
"""

import json
import sqlite3
import statistics
from collections import Counter, defaultdict
from typing import Any

from buildarticle.data.c06.cli import OUT

Rec = dict[str, Any]


def _load(db: sqlite3.Connection, pass_id: str) -> dict[str, Rec]:
    return {
        r[0]: json.loads(r[1])
        for r in db.execute(
            "SELECT item_hash, record_json FROM results WHERE pass_id=?", (pass_id,)
        )
    }


def _sig(r: Rec) -> tuple[str, frozenset[str]]:
    return r["classification_status"], frozenset(t["subject_id"] for t in r["all_tags"])


def _jac(a: frozenset[str] | set[str], b: frozenset[str] | set[str]) -> float:
    return 1.0 if not a and not b else len(a & b) / len(a | b)


def pair_stats(
    a: dict[str, Rec], b: dict[str, Rec], hashes: list[str] | None = None
) -> dict[str, Any]:
    hs = sorted(set(a) & set(b)) if hashes is None else hashes
    both = [h for h in hs if _sig(a[h])[0] == "classified" == _sig(b[h])[0]]
    sub = [_jac(_sig(a[h])[1], _sig(b[h])[1]) for h in both]
    dom = [
        _jac({s.split(".")[0] for s in _sig(a[h])[1]}, {s.split(".")[0] for s in _sig(b[h])[1]})
        for h in both
    ]
    union = sum(len(_sig(a[h])[1] | _sig(b[h])[1]) for h in hs)
    inter = sum(len(_sig(a[h])[1] & _sig(b[h])[1]) for h in hs)
    return {
        "n": len(hs),
        "same_status": sum(_sig(a[h])[0] == _sig(b[h])[0] for h in hs),
        "identical_status_and_tagset": sum(_sig(a[h]) == _sig(b[h]) for h in hs),
        "both_classified": len(both),
        "any_subdomain_overlap": sum(bool(_sig(a[h])[1] & _sig(b[h])[1]) for h in both),
        "mean_subdomain_jaccard": round(statistics.mean(sub), 4) if sub else None,
        "mean_domain_jaccard": round(statistics.mean(dom), 4) if dom else None,
        "micro_tag_agreement": round(inter / union, 4) if union else None,
    }


def tag_stats(r: dict[str, Rec], hashes: list[str]) -> dict[str, Any]:
    cls = [h for h in hashes if r[h]["classification_status"] == "classified"]
    return {
        "n": len(hashes),
        "status": dict(Counter(r[h]["classification_status"] for h in hashes)),
        "mean_tags_per_classified": round(statistics.mean(len(r[h]["all_tags"]) for h in cls), 3)
        if cls
        else None,
        "max_tags": max((len(r[h]["all_tags"]) for h in hashes), default=0),
        "strengths": dict(
            Counter(t["evidence_strength"] for h in hashes for t in r[h]["all_tags"])
        ),
    }


def versus_reference(
    r: dict[str, Rec], ref: dict[str, Any], hashes: list[str], other: str
) -> dict[str, Any]:
    both = [
        h
        for h in hashes
        if r[h]["classification_status"] == "classified" and ref[h][other]["status"] == "classified"
    ]
    j = [_jac(_sig(r[h])[1], set(ref[h][other]["subject_ids"])) for h in both]
    return {
        "both_classified": len(both),
        "exact_tagset": sum(_sig(r[h])[1] == set(ref[h][other]["subject_ids"]) for h in both),
        "mean_subdomain_jaccard": round(statistics.mean(j), 4) if j else None,
    }


def usage_by_pass(db: sqlite3.Connection) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for pass_id, n_items, usage in db.execute("SELECT pass_id, n_items, usage_json FROM batches"):
        u = json.loads(usage)
        o = out.setdefault(
            pass_id, {"worker_runs": 0, "items": 0, "subagent_tokens": 0, "duration_ms": 0}
        )
        o["worker_runs"] += 1
        o["items"] += n_items
        o["subagent_tokens"] += u.get("subagent_tokens", 0)
        o["duration_ms"] += u.get("duration_ms", 0)
    return out


def main() -> None:
    db = sqlite3.connect(f"file:{(OUT / 'c06-queue.sqlite3').as_posix()}?mode=ro", uri=True)
    man = {
        m["item_hash"]: m
        for m in json.loads((OUT / "pilot-manifest.json").read_text("utf-8"))["items"]
    }
    ref = json.loads((OUT / "reference" / "pilot-reference-v3-v4.json").read_text("utf-8"))
    inp: dict[str, Rec] = {}
    for f in (OUT / "pilot-input").glob("primary-shard-*.input.jsonl"):
        for line in f.read_text("utf-8").splitlines():
            if line.strip():
                o = json.loads(line)
                inp[o["item_id"]] = o
    prim, rev = _load(db, "pilot-primary"), _load(db, "pilot-review")
    v2, v2r = _load(db, "pilot-v2"), _load(db, "pilot-v2-retest")
    all_h = sorted(man)
    v2set = sorted(v2)
    hard = sorted(rev)
    key = {
        h: (inp[man[h]["item_id"]]["prompt"], inp[man[h]["item_id"]]["target_reference"]["text"])
        for h in man
    }
    groups: dict[Any, list[str]] = defaultdict(list)
    for h in prim:
        groups[key[h]].append(h)
    pairs = [
        (x, y) for g in groups.values() if len(g) > 1 for i, x in enumerate(g) for y in g[i + 1 :]
    ]

    def dup(name: str, r: dict[str, Rec] | None) -> dict[str, Any]:
        rows = (
            [(_sig(r[x]), _sig(r[y])) for x, y in pairs]
            if r
            else [
                (
                    (ref[x][name]["status"], frozenset(ref[x][name]["subject_ids"])),
                    (ref[y][name]["status"], frozenset(ref[y][name]["subject_ids"])),
                )
                for x, y in pairs
            ]
        )
        return {
            "pairs": len(rows),
            "same_status": sum(a[0] == b[0] for a, b in rows),
            "identical": sum(a == b for a, b in rows),
        }

    result: dict[str, Any] = {
        "note": "agreement/stability only; V3/V4 are NOT ground truth; no human gold exists",
        "v1_primary_all_201": tag_stats(prim, all_h),
        "v1_primary_vs_v3_all": versus_reference(prim, ref, all_h, "v3"),
        "v1_primary_vs_v4_all": versus_reference(prim, ref, all_h, "v4"),
        "v1_primary_by_dataset": {
            ds: tag_stats(prim, [h for h in all_h if man[h]["dataset"] == ds])
            for ds in ("slam", "staple")
        },
        "duplicate_text_pairs_different_modality_hash": {
            "haiku_v1": dup("", prim),
            "v3": dup("v3", None),
            "v4": dup("v4", None),
        },
        "v1_test_retest_40_hard": pair_stats(prim, rev, hard),
        "v2_vs_v1_on_v2set": pair_stats({h: prim[h] for h in v2set}, v2),
        "v1_on_v2set": tag_stats(prim, v2set),
        "v2_on_v2set": tag_stats(v2, v2set),
        "v2_by_dataset": {
            ds: tag_stats(v2, [h for h in v2set if man[h]["dataset"] == ds])
            for ds in ("slam", "staple")
        },
        "v1_by_dataset_on_v2set": {
            ds: tag_stats(prim, [h for h in v2set if man[h]["dataset"] == ds])
            for ds in ("slam", "staple")
        },
        "v2_test_retest_65": pair_stats(v2, v2r),
        "v2_test_retest_staple": pair_stats(
            v2, v2r, [h for h in v2set if man[h]["dataset"] == "staple"]
        ),
        "v2_test_retest_on_40_hard": pair_stats(v2, v2r, sorted(set(hard) & set(v2r))),
        "v1_vs_v3_v4_on_v2set": {o: versus_reference(prim, ref, v2set, o) for o in ("v3", "v4")},
        "v2_vs_v3_v4_on_v2set": {o: versus_reference(v2, ref, v2set, o) for o in ("v3", "v4")},
        "v2_items_with_at_least_one_stable_tag": sum(
            bool(_sig(v2[h])[1] & _sig(v2r[h])[1]) for h in v2set
        ),
        "usage_by_pass": usage_by_pass(db),
    }
    ck = {
        r[0]: (r[1], r[2], r[3], len(json.loads(r[4])))
        for r in db.execute("SELECT key_sha,item_id,dataset,track,hashes_json FROM content_keys")
    }
    full = _load(db, "full-v2-pass1")
    if full:
        fh = sorted(full)
        result["full_pass1_batch"] = {
            "content_keys": len(fh),
            "hashes_covered": sum(ck[h][3] for h in fh),
            **tag_stats(full, fh),
            "by_dataset": {
                ds: tag_stats(full, [h for h in fh if ck[h][1] == ds]) for ds in ("slam", "staple")
            },
            "by_track": {
                t: dict(Counter(full[h]["classification_status"] for h in fh if ck[h][2] == t))
                for t in ("en_es", "fr_en", "en_pt")
            },
            "subdomain_frequency": dict(
                Counter(t["subject_id"] for h in fh for t in full[h]["all_tags"]).most_common()
            ),
            "out_of_taxonomy_candidates": dict(
                Counter(
                    (full[h]["out_of_taxonomy_candidate"] or {}).get("name")
                    for h in fh
                    if full[h]["classification_status"] == "out_of_taxonomy"
                )
            ),
        }
    states = Counter(
        r[0] for r in db.execute("SELECT state FROM queue WHERE pass_id='full-v2-pass1'")
    )
    result["full_queue_states"] = dict(states)
    (OUT / "pilot-analysis.json").write_text(
        json.dumps(result, indent=1, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    print(
        json.dumps(
            {
                k: result[k]
                for k in (
                    "v1_test_retest_40_hard",
                    "v2_test_retest_65",
                    "usage_by_pass",
                    "full_queue_states",
                )
            },
            indent=1,
        )
    )


if __name__ == "__main__":
    main()
