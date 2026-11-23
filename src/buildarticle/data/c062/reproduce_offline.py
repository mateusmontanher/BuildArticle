"""Standalone reproduction of the C0.6.2 offline strategies from the review bundle (stdlib only).

Run from the unzipped bundle root::

    python code/reproduce_offline.py

It rebuilds every strategy record from ``inputs/`` with the bundled ``code/strategies.py``
(byte-identical
to the repository module), compares them with ``strategies/*.jsonl`` and recomputes the headline
counts of ``analysis/strategy_comparison.csv``. No network access, no repository needed.
"""

import csv
import json
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "code"))
import strategies as S  # type: ignore[import-not-found]  # noqa: E402

FILES = {
    "s0_baselines": ("S0a_haiku_pass1", "S0b_haiku_pass2", "S0c_jev_v3"),
    "s1_haiku_intersection": ("S1",),
    "s2_haiku_union": ("S2",),
    "s3_frequency_ranking": ("S3",),
    "s4_balanced_consensus": ("S4",),
    "s5_jev_first_fallback": ("S5a", "S5b", "S5c"),
    "s6_selective_routing": ("S6",),
    "s7_compatibility_review": ("S7",),
}
VIEWS = {  # view id -> (strategy id, selector)
    "S0a_haiku_pass1": ("S0a_haiku_pass1", "final"),
    "S0b_haiku_pass2": ("S0b_haiku_pass2", "final"),
    "S0c_jev_v3": ("S0c_jev_v3", "final"),
    "S1": ("S1", "final"),
    "S2": ("S2", "final"),
    "S3_t1_any_source": ("S3", "t1"),
    "S3_t2_two_of_three": ("S3", "final"),
    "S3_t3_unanimous": ("S3", "t3"),
    "S4_final": ("S4", "final"),
    "S4_final_plus_provisional": ("S4", "final+prov"),
    "S5a_jev_first_haiku_intersection": ("S5a", "final"),
    "S5b_jev_first_haiku_union": ("S5b", "final"),
    "S5c_jev_first_haiku_stable_plus_disputed": ("S5c", "final"),
    "S6_selective_routing": ("S6", "final"),
    "S7_compatibility_review": ("S7", "final"),
}


def jl(path: Path) -> list[dict[str, Any]]:
    return [json.loads(x) for x in path.read_text(encoding="utf-8").splitlines() if x.strip()]


def canon(o: object) -> str:
    return json.dumps(o, ensure_ascii=False, sort_keys=True)


def haiku(rec: dict[str, Any], name: str) -> S.Source:
    return S.Source(
        name,
        rec["classification_status"],
        frozenset(t["subject_id"] for t in rec["all_tags"]),
        {},
        frozenset(rec.get("candidate_subject_ids") or []),
    )


def main() -> int:
    items = list(
        csv.DictReader(
            (ROOT / "inputs/production_200_items.csv").open(encoding="utf-8", newline="")
        )
    )
    h1 = {r["content_key"]: r for r in jl(ROOT / "inputs/haiku_pass1.jsonl")}
    h2 = {r["content_key"]: r for r in jl(ROOT / "inputs/haiku_pass2.jsonl")}
    jv = {r["content_key"]: r for r in jl(ROOT / "inputs/jev_v3_classifications.jsonl")}
    keys = [r["content_key"] for r in items]
    assert len(keys) == len(set(keys)) == 200 and set(keys) == set(h1) == set(h2) == set(jv), (
        "the 200 items do not reconcile"
    )
    rel_doc = json.loads(
        (ROOT / "inputs/compatibility_relations_v1.json").read_text(encoding="utf-8")
    )
    relations = {S.relation_key(r["a"], r["b"]): r for r in rel_doc["relations"]}
    got: dict[str, list[dict[str, Any]]] = {}
    for it in items:
        k = it["content_key"]
        j = jv[k]
        jsrc = (
            S.Source(
                "JEV",
                j["status"],
                frozenset(j["tags"]),
                {s: v["state"] for s, v in j["subject_states"].items()},
                frozenset(j["evidence"].get("uncertain", [])),
            )
            if j["status"] != "missing"
            else S.missing("JEV")
        )
        prob = it["routing_inclusion_probability"]
        o = S.Obs(
            k,
            haiku(h1[k]["record"], "H1"),
            haiku(h2[k]["record"], "H2"),
            jsrc,
            {
                "selected_for_review": it["routing_selected_for_review"] == "True",
                "tier": it["routing_risk_level"],
                "selection_reason": it["routing_selection_reason"],
                "inclusion_probability": float(prob) if prob else None,
            },
        )
        for sid, rec in S.run_all(o, relations).items():
            got.setdefault(sid, []).append(rec)
    bad = []
    for fname, sids in FILES.items():
        expected = jl(ROOT / f"strategies/{fname}.jsonl")
        mine = [r for sid in sids for r in got[sid]]
        if [canon(x) for x in expected] != [canon(x) for x in mine]:
            bad.append(fname)
    sel = {
        "final": lambda r: set(r["final_tags"]),
        "final+prov": lambda r: set(r["final_tags"]) | set(r["provisional_tags"]),
        "t1": lambda r: set(r["aggregation_trace"]["final_tags_at_threshold_1"]),
        "t3": lambda r: set(r["aggregation_trace"]["final_tags_at_threshold_3"]),
    }
    metric_bad = []
    for row in csv.DictReader(
        (ROOT / "analysis/strategy_comparison.csv").open(encoding="utf-8", newline="")
    ):
        sid, how = VIEWS[row["view_id"]]
        sets = [sel[how](r) for r in got[sid]]
        if (int(row["items_with_tag"]), int(row["total_tags"])) != (
            sum(bool(s) for s in sets),
            sum(map(len, sets)),
        ):
            metric_bad.append(row["view_id"])
    print(
        json.dumps(
            {
                "items": len(keys),
                "strategy_files_mismatching": bad,
                "headline_metrics_mismatching": metric_bad,
                "network_calls": 0,
                "ok": not bad and not metric_bad,
            },
            indent=1,
        )
    )
    return 0 if not bad and not metric_bad else 1


if __name__ == "__main__":
    raise SystemExit(main())
