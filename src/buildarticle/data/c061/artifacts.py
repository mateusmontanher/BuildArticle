"""Build every C0.6.1 analysis artefact from the persisted queue + frozen policy + cached Jev V3."""

import csv
import json
import shutil
from collections import Counter
from pathlib import Path
from statistics import mean
from typing import Any

from buildarticle.data.c06 import queue as q
from buildarticle.data.c06.cli import IDENTITY, OUT, ROOT, TAXONOMY
from buildarticle.data.c061 import budget, consolidate, jevcache, routing, stability, units
from buildarticle.data.c061 import evaluate as ev

OUT61 = OUT.parent / "m1_1_c061"
VERDICTS = ROOT / "data/reports/m1_1_c061_adjudication_verdicts.json"
PLAN_LIMITS = {
    "router_selected_plus_controls": 100_000_000,
    "census_of_200_production_keys": 150_000_000,
}


def _csv(path: Path, header: list[str], rows: list[list[Any]]) -> None:
    with path.open("w", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(header)
        w.writerows(rows)


def build_all() -> dict[str, Any]:
    OUT61.mkdir(parents=True, exist_ok=True)
    db = q.open_readonly(OUT / "c06-queue.sqlite3")
    v3, v3info = jevcache.load_v3(IDENTITY)
    prod, pil = units.production_units(db), units.pilot_units(db)
    frozen = ev.freeze(prod, pil, OUT61)
    dec = {"production": ev.routed(prod), "pilot": ev.routed(pil)}
    # --- G1
    pairs = stability.paired(db)
    g1 = stability.metrics(pairs)
    stability.write_csv(pairs, OUT61 / "production_v2_pass1_pass2.csv")
    pilot_retest = {
        "n": len(pil),
        "exact_tags": sum(
            {t["subject_id"] for t in u["rec1"]["all_tags"]}
            == {t["subject_id"] for t in u["rec2"]["all_tags"]}
            for u in pil
        ),
        "mean_jaccard": round(
            mean(
                stability.jaccard(
                    {t["subject_id"] for t in u["rec1"]["all_tags"]},
                    {t["subject_id"] for t in u["rec2"]["all_tags"]},
                )
                for u in pil
            ),
            4,
        ),
    }
    # --- G2/G3 cache-only pairing
    rows = ev.compare_with_jev(prod, dec["production"], v3, OUT61) + ev.compare_with_jev(
        pil, dec["pilot"], v3, OUT61
    )
    eff = ev.effectiveness(rows)
    cross: dict[str, Any] = {}
    for label, key in (("haiku_pass1_vs_jev", "cmp_pass1"), ("haiku_pass2_vs_jev", "cmp_pass2")):
        both = [r for r in rows if r[key]["both_classified"]]
        cross[label] = {
            "n_pairs": len(rows),
            "n_both_classified": len(both),
            "exact_tag_sets": sum(r[key]["exact_tags"] for r in both),
            "at_least_one_shared_tag": sum(bool(r[key]["shared"]) for r in both),
            "mean_jaccard_both_classified": round(mean(r[key]["jaccard"] for r in both), 4)
            if both
            else None,
            "status_class_mismatch": sum(not r[key]["status_class_match"] for r in rows),
            "status_transitions": dict(
                Counter(
                    f"haiku:{r[key]['haiku_status']} -> jev:{r[key]['jev_status']}" for r in rows
                )
            ),
        }
    cross["per_tag_pass1"] = ev.per_tag(rows)
    _csv(
        OUT61 / "haiku_jev_paired.csv",
        [
            "population",
            "item_id",
            "jev_hash",
            "dataset",
            "track",
            "tier",
            "flags",
            "prompt",
            "target_reference",
            "haiku_pass1",
            "haiku_pass2",
            "jev_v3_status",
            "jev_v3_tags",
            "pass1_vs_jev_exact",
            "pass1_jaccard",
            "pass1_haiku_only",
            "pass1_jev_only",
            "pass1_shared",
        ],
        [
            [
                r["population"],
                r["item_id"],
                r["jev_hash"],
                r["dataset"],
                r["track"],
                r["tier"],
                "|".join(r["flags"]),
                r["prompt"],
                r["target_reference"],
                "|".join(r["tags_pass1"]),
                "|".join(r["tags_pass2"]),
                r["jev_status"],
                "|".join(r["jev_tags"]),
                r["cmp_pass1"]["exact_tags"],
                r["cmp_pass1"]["jaccard"],
                "|".join(r["cmp_pass1"]["haiku_only"]),
                "|".join(r["cmp_pass1"]["jev_only"]),
                "|".join(r["cmp_pass1"]["shared"]),
            ]
            for r in sorted(rows, key=lambda x: (x["population"], x["item_id"]))
        ],
    )
    jev_by_unit = {r["unit_id"]: r for r in rows}
    _csv(
        OUT61 / "routed_vs_random_control.csv",
        [
            "population",
            "item_id",
            "dataset",
            "track",
            "tier",
            "priority_score",
            "flags",
            "selected_for_review",
            "selection_reason",
            "inclusion_probability",
            "jev_v3_cached",
            "jev_status",
            "pass1_vs_jev_exact",
        ],
        [
            [
                d["population"],
                d["item_id"],
                d["dataset"],
                d["track"],
                d["tier"],
                d["priority_score"],
                "|".join(d["flags"]),
                d["selected_for_review"],
                d["selection_reason"],
                d["inclusion_probability"],
                d["unit_id"] in jev_by_unit,
                jev_by_unit[d["unit_id"]]["jev_status"] if d["unit_id"] in jev_by_unit else "",
                jev_by_unit[d["unit_id"]]["cmp_pass1"]["exact_tags"]
                if d["unit_id"] in jev_by_unit
                else "",
            ]
            for pop in ("production", "pilot")
            for d in sorted(dec[pop], key=lambda x: x["item_id"])
        ],
    )
    route_summary = {
        pop: {
            "units": len(d),
            "tiers": dict(Counter(r["tier"] for r in d)),
            "selected_for_review": sum(r["selected_for_review"] for r in d),
            "flag_counts": dict(Counter(f for r in d for f in r["flags"])),
            "controls": sorted(
                {r["control"]["stratum"]: r["control"] for r in d if r["control"]}.values(),
                key=lambda c: c["stratum"],
            ),
        }
        for pop, d in dec.items()
    }
    # --- consolidation
    verdicts = consolidate.load_verdicts(VERDICTS)
    all_units = prod + pil
    cons = []
    for u in all_units:
        jr = [dict(v3[h]) for h in u["hashes"] if h in v3]
        cons.append(consolidate.consolidate_unit(u, jr, verdicts))
    with (OUT61 / "consolidated_labels.jsonl").open("w", encoding="utf-8") as fh:
        for c in cons:
            fh.write(json.dumps(c, ensure_ascii=False, sort_keys=True) + "\n")
    tag_states = Counter((c["population"], t["review_status"]) for c in cons for t in c["tags"])
    item_states = Counter((c["population"], c["review_status"]) for c in cons)
    verdict_doc = json.loads(VERDICTS.read_text("utf-8"))
    _csv(
        OUT61 / "adjudication_cases.csv",
        ["item_id", "case_type", "subject_id", "verdict", "rationale"],
        [
            [v["item_id"], v["case_type"], v["subject_id"], v["verdict"], v["rationale"]]
            for v in verdict_doc["verdicts"]
        ],
    )
    # --- plans (never executed)
    obs = budget.observed_costs(IDENTITY)
    plans = {
        kind: budget.build(
            IDENTITY,
            ROOT / "data",
            prod,
            dec["production"],
            v3,
            census=census,
            hard_limit_nano_usd=PLAN_LIMITS[kind],
            observed=obs,
        )
        for kind, census in (
            ("router_selected_plus_controls", False),
            ("census_of_200_production_keys", True),
        )
    }
    (OUT61 / "budget_plan.json").write_text(
        json.dumps(
            {
                "authorized": False,
                "new_jev_requests_executed": 0,
                "new_usd_spent": 0.0,
                "context_balance_not_authorization_usd": 4.80,
                "plans": plans,
            },
            indent=1,
        )
        + "\n",
        encoding="utf-8",
    )
    (OUT61 / "jev_requests.jsonl").write_text("", encoding="utf-8")  # zero requests executed
    shutil.copyfile(TAXONOMY, OUT61 / "taxonomy_frozen.json")
    usage = {}
    for pid in ("full-v2-pass1", "full-v2-pass2"):
        tot: dict[str, float] = {}
        for (u_json,) in db.execute("SELECT usage_json FROM batches WHERE pass_id=?", (pid,)):
            for k, v in json.loads(u_json).items():
                if isinstance(v, (int, float)):
                    tot[k] = tot.get(k, 0) + v
        usage[pid] = dict(tot)
    metrics = {
        "g0_equivalence": json.loads(
            (OUT61 / "equivalence/content_key_equivalence_manifest.json").read_text("utf-8")
        )["summary"],
        "g1_production_pass1_pass2": g1,
        "g1_pilot_65_v2_retest_for_reference": pilot_retest,
        "g2_routing_summary": route_summary,
        "routing_config_sha256": routing.CONFIG_SHA256,
        "g3_jev_cache": {
            **v3info,
            "paired_observations": len(rows),
            "paired_by_population": dict(Counter(r["population"] for r in rows)),
            "production_hashes_with_v3": sum(r["population"] == "production" for r in rows),
        },
        "cross_model_agreement": cross,
        "routing_effectiveness_vs_cached_jev": eff,
        "consolidation": {
            "tag_states": {f"{a}|{b}": n for (a, b), n in sorted(tag_states.items())},
            "item_states": {f"{a}|{b}": n for (a, b), n in sorted(item_states.items())},
            "adjudicated_cases": verdict_doc["n_cases"],
            "adjudicated_tags": Counter(v["verdict"] for v in verdict_doc["verdicts"]),
        },
        "haiku_usage": usage,
        "frozen": frozen.get("already_frozen", True),
    }
    (OUT61 / "metrics.json").write_text(
        json.dumps(metrics, indent=1, ensure_ascii=False, default=dict) + "\n", encoding="utf-8"
    )
    return metrics


if __name__ == "__main__":
    m = build_all()
    print(
        json.dumps(
            {
                k: m[k]
                for k in ("g3_jev_cache", "cross_model_agreement", "consolidation", "haiku_usage")
            },
            indent=1,
            default=dict,
        )[:6000]
    )
