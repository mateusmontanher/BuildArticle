"""G2/G3 evaluation: freeze the routing policy, then compare against cached Jev V3 only.

Order of operations is enforced in code: ``compare_with_jev`` refuses to run unless the frozen
policy file exists and its hash equals the in-code configuration hash, so the router cannot be
tuned after Jev outputs have been seen. Cache-only: this module has no network or Jev client.
"""

import csv
import json
from collections import Counter, defaultdict
from datetime import UTC, datetime
from pathlib import Path
from statistics import mean
from typing import Any

from buildarticle.data.c061 import routing as rt
from buildarticle.data.c061.stability import jaccard

POLICY_FILE = "routing_policy.json"


def routed(units: list[dict[str, Any]]) -> list[dict[str, Any]]:
    decisions = rt.route(units)
    by_key = {u["unit_id"]: u for u in units}
    for d in decisions:
        d["unit_id"] = next(u["unit_id"] for u in units if u["content_key"] == d["content_key"])
        d["population"] = by_key[d["unit_id"]]["population"]
    return decisions


def freeze(
    prod: list[dict[str, Any]], pilot: list[dict[str, Any]], out_dir: Path
) -> dict[str, Any]:
    out_dir.mkdir(parents=True, exist_ok=True)
    existing = out_dir / POLICY_FILE
    if (
        existing.exists()
        and json.loads(existing.read_text("utf-8"))["config_sha256"] == rt.CONFIG_SHA256
    ):
        decisions = {"production": routed(prod), "pilot": routed(pilot)}
        return {"config_sha256": rt.CONFIG_SHA256, "decisions": decisions, "already_frozen": True}
    policy = {
        "config": rt.CONFIG,
        "config_sha256": rt.CONFIG_SHA256,
        "frozen_at_utc": datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "frozen_before_jev_comparison": True,
        "inputs_used": [
            "Haiku v2 pass-1 record",
            "Haiku v2 pass-2 record",
            "item prompt and reference text",
        ],
        "inputs_never_used": [
            "Jev output",
            "student outcome",
            "future interactions",
            "V3/V4 labels",
        ],
    }
    (out_dir / POLICY_FILE).write_text(json.dumps(policy, indent=1) + "\n", encoding="utf-8")
    decisions = {"production": routed(prod), "pilot": routed(pilot)}
    for name, d in decisions.items():
        with (out_dir / f"routing_decisions_{name}.csv").open(
            "w", encoding="utf-8", newline=""
        ) as fh:
            w = csv.writer(fh)
            w.writerow(
                [
                    "item_id",
                    "unit_id",
                    "dataset",
                    "track",
                    "tier",
                    "priority_score",
                    "flags",
                    "selected_for_review",
                    "selection_reason",
                    "inclusion_probability",
                ]
            )
            for r in sorted(d, key=lambda x: x["item_id"]):
                w.writerow(
                    [
                        r["item_id"],
                        r["unit_id"],
                        r["dataset"],
                        r["track"],
                        r["tier"],
                        r["priority_score"],
                        "|".join(r["flags"]),
                        r["selected_for_review"],
                        r["selection_reason"],
                        r["inclusion_probability"],
                    ]
                )
    summary = {
        name: {
            "units": len(d),
            "tiers": dict(Counter(r["tier"] for r in d)),
            "selected_for_review": sum(r["selected_for_review"] for r in d),
            "flag_counts": dict(Counter(f for r in d for f in r["flags"])),
            "controls": [
                {"stratum": s, **{k: v for k, v in c.items() if k != "stratum"}}
                for s, c in sorted(
                    {r["control"]["stratum"]: r["control"] for r in d if r["control"]}.items()
                )
            ],
        }
        for name, d in decisions.items()
    }
    return {"config_sha256": rt.CONFIG_SHA256, "decisions": decisions, "summary": summary}


def _require_frozen(out_dir: Path) -> None:
    path = out_dir / POLICY_FILE
    if (
        not path.exists()
        or json.loads(path.read_text("utf-8"))["config_sha256"] != rt.CONFIG_SHA256
    ):
        raise RuntimeError("routing policy is not frozen (or changed): refuse to compare with Jev")


def _cmp(h: dict[str, Any], j: dict[str, Any]) -> dict[str, Any]:
    hs, js = set(h["tags"]), set(j["tags"])
    both = h["status"] == "classified" and j["status"] == "classified"
    return {
        "jev_status": j["status"],
        "haiku_status": h["status"],
        "both_classified": both,
        "status_class_match": (h["status"] == "classified") == (j["status"] == "classified"),
        "exact_tags": both and hs == js,
        "shared": sorted(hs & js),
        "haiku_only": sorted(hs - js),
        "jev_only": sorted(js - hs),
        "jaccard": jaccard(hs, js) if both else None,
        "no_shared_tag": both and not (hs & js),
    }


def _hstat(rec: dict[str, Any]) -> dict[str, Any]:
    return {
        "status": rec["classification_status"],
        "tags": [t["subject_id"] for t in rec["all_tags"]],
    }


def compare_with_jev(
    units: list[dict[str, Any]],
    decisions: list[dict[str, Any]],
    v3: dict[str, dict[str, Any]],
    out_dir: Path,
) -> list[dict[str, Any]]:
    """One paired row per (unit, cached Jev V3 hash). Units without cached V3 are not invented."""
    _require_frozen(out_dir)
    dec = {d["unit_id"]: d for d in decisions}
    rows = []
    for u in units:
        for h in u["hashes"]:
            if h not in v3:
                continue
            d = dec[u["unit_id"]]
            j = v3[h]
            c1 = _cmp(_hstat(u["rec1"]), j)
            c2 = _cmp(_hstat(u["rec2"]), j)
            rows.append(
                {
                    "population": u["population"],
                    "item_id": u["item"]["item_id"],
                    "unit_id": u["unit_id"],
                    "jev_hash": h,
                    "dataset": u["dataset"],
                    "track": u["track"],
                    "tier": d["tier"],
                    "selected_for_review": d["selected_for_review"],
                    "flags": d["flags"],
                    "prompt": u["item"]["prompt"],
                    "target_reference": u["item"]["target_reference"]["text"],
                    "tags_pass1": sorted(t["subject_id"] for t in u["rec1"]["all_tags"]),
                    "tags_pass2": sorted(t["subject_id"] for t in u["rec2"]["all_tags"]),
                    "jev_status": j["status"],
                    "jev_tags": j["tags"],
                    "cmp_pass1": c1,
                    "cmp_pass2": c2,
                }
            )
    return rows


def _rate(rows: list[dict[str, Any]], pred: Any) -> dict[str, Any]:
    n = len(rows)
    k = sum(1 for r in rows if pred(r))
    return {"n": n, "events": k, "rate": round(k / n, 3) if n else None}


def effectiveness(rows: list[dict[str, Any]]) -> dict[str, Any]:
    """Routed vs low-risk disagreement with Jev V3, per population (agreement, not accuracy)."""
    out: dict[str, Any] = {}
    for pop in sorted({r["population"] for r in rows}):
        sub = [r for r in rows if r["population"] == pop]
        groups = {
            "hard": [r for r in sub if r["tier"] == "hard"],
            "soft": [r for r in sub if r["tier"] == "soft"],
            "low_risk": [r for r in sub if r["tier"] == "low_risk"],
        }
        preds = {
            "status_class_mismatch": lambda r: not r["cmp_pass1"]["status_class_match"],
            "both_classified_inexact": lambda r: (
                r["cmp_pass1"]["both_classified"] and not r["cmp_pass1"]["exact_tags"]
            ),
            "both_classified_no_shared_tag": lambda r: r["cmp_pass1"]["no_shared_tag"],
            "any_disagreement": lambda r: (
                not r["cmp_pass1"]["status_class_match"]
                or (r["cmp_pass1"]["both_classified"] and not r["cmp_pass1"]["exact_tags"])
            ),
        }
        out[pop] = {
            "n_paired": len(sub),
            "by_tier": {
                tier: {name: _rate(g, f) for name, f in preds.items()} for tier, g in groups.items()
            },
            "mean_jaccard_both_classified": {
                tier: round(
                    mean(
                        r["cmp_pass1"]["jaccard"]
                        for r in g
                        if r["cmp_pass1"]["jaccard"] is not None
                    ),
                    3,
                )
                if any(r["cmp_pass1"]["jaccard"] is not None for r in g)
                else None
                for tier, g in groups.items()
            },
        }
    return out


def per_tag(rows: list[dict[str, Any]]) -> dict[str, dict[str, int]]:
    t: dict[str, Counter[str]] = defaultdict(Counter)
    for r in rows:
        c = r["cmp_pass1"]
        if not c["both_classified"]:
            continue
        for s in c["shared"]:
            t[s]["both"] += 1
        for s in c["haiku_only"]:
            t[s]["haiku_only"] += 1
        for s in c["jev_only"]:
            t[s]["jev_only"] += 1
    return {k: dict(v) for k, v in sorted(t.items(), key=lambda kv: -sum(kv[1].values()))}
