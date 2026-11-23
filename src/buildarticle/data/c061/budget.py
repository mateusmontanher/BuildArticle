"""Financial plan for an optional Jev V3 verification pilot. Plan only: nothing here spends money.

Requests are built with the frozen C0.5.2 V3 builders so their SHA-256 digests and worst-case
reservations are exact, and the plan fingerprint changes if any request, limit or ordering rule
changes. Cache-first: hashes with a valid V3 row are excluded. There is no code path in this
module (or in the C0.6.1 package) that can issue a request; a future paid run needs a separate,
explicitly approved executor invocation and a ceiling no higher than the one approved.
"""

import json
import sqlite3
from pathlib import Path
from typing import Any

from buildarticle.data.c052 import commands as c052cmd
from buildarticle.data.c052 import plan as c052plan
from buildarticle.data.c052 import protocol as c052p
from buildarticle.data.identity.canonicalization import canonical_json, sha256

PLAN_VERSION = "c061-jev-verification-plan-v1"
ORDER_RULE = (
    "1) random-control items, 2) hard-risk items by priority_score desc, 3) soft-risk items by "
    "priority_score desc, 4) low-risk non-control items (census plans only); ties by "
    "sha256('c061-plan-order-v1|content_key') ascending. Stop-on-budget: the first item whose "
    "cumulative worst-case reservation would exceed the hard limit stops the run; no later item is "
    "tried. Cache-first: a hash with a valid V3 row is never re-requested."
)


def _tier_rank(d: dict[str, Any], census: bool) -> int | None:
    if d["selection_reason"].startswith("random_control"):
        return 0
    if d["tier"] == "hard":
        return 1
    if d["tier"] == "soft":
        return 2
    return 3 if census else None


def build(
    identity_db: Path,
    data_dir: Path,
    prod_units: list[dict[str, Any]],
    decisions: list[dict[str, Any]],
    v3: dict[str, dict[str, Any]],
    *,
    census: bool,
    hard_limit_nano_usd: int,
    observed: dict[str, float],
) -> dict[str, Any]:
    tax, _crosswalk, old_tax = c052cmd.load_catalogues(data_dir)
    db = sqlite3.connect(f"file:{identity_db.as_posix()}?mode=ro", uri=True)
    db.row_factory = sqlite3.Row
    dec = {d["unit_id"]: d for d in decisions}
    ranked = []
    for u in prod_units:
        d = dec[u["unit_id"]]
        r = _tier_rank(d, census)
        if r is None:
            continue
        ranked.append(
            (r, -d["priority_score"], sha256(f"c061-plan-order-v1|{u['content_key']}"), u)
        )
    ranked.sort(key=lambda x: x[:3])
    items: list[dict[str, Any]] = []
    cached_skipped = 0
    cumulative = 0
    stopped_at: str | None = None
    for r, _neg, _sha, u in ranked:
        hashes = sorted(u["hashes"])
        if any(h in v3 for h in hashes):
            cached_skipped += 1
            continue
        h = hashes[0]  # deterministic rule: smallest canonical hash of the content key
        payload = json.loads(
            db.execute("SELECT payload FROM canonical_items WHERE item_hash=?", (h,)).fetchone()[0]
        )
        raw = db.execute("SELECT payload FROM canonical_items WHERE item_hash=?", (h,)).fetchone()[
            0
        ]
        blk = c052plan.block(db, h, raw, u["dataset"], "verify", tax, old_tax)
        reserve = blk["core_reserve_nano_usd"]
        if cumulative + reserve > hard_limit_nano_usd:
            stopped_at = u["item"]["item_id"]
            break
        cumulative += reserve
        items.append(
            {
                "order": len(items) + 1,
                "item_id": u["item"]["item_id"],
                "content_key": u["content_key"],
                "canonical_item_hash": h,
                "exercise_type": payload["exercise_type"],
                "rank_group": ["control", "hard", "soft", "low_risk_census"][r],
                "requests": [
                    {
                        k: x[k]
                        for k in (
                            "stage",
                            "kind",
                            "request_sha256",
                            "request_bytes",
                            "reserve_nano_usd",
                        )
                    }
                    for x in blk["requests"]
                ],
                "worst_case_nano_usd": reserve,
            }
        )
    n = len(items)
    exp_requests = round(n * observed["requests_per_item"], 1)
    plan: dict[str, Any] = {
        "plan_version": PLAN_VERSION,
        "kind": "census_of_200_production_keys" if census else "router_selected_plus_controls",
        "model": c052p.MODEL,
        "protocol": c052p.PROTOCOL_V3,
        "taxonomy_version": "pedagogical-hierarchical-c0.5.2-v1",
        "authorized": False,
        "authorization_status": "NOT AUTHORIZED: no paid call until the researcher approves "
        "this plan_fingerprint and hard limit in writing",
        "selected_items": n,
        "cache_skipped_items": cached_skipped,
        "expected_requests": exp_requests,
        "maximum_requests": 2 * n,
        "estimated_input_tokens": round(n * observed["input_tokens_per_item"]),
        "estimated_output_tokens": round(n * observed["output_tokens_per_item"]),
        "expected_usd_cost": round(n * observed["nano_usd_per_item"] / 1e9, 6),
        "pessimistic_usd_cost": round(cumulative / 1e9, 6),
        "hard_usd_limit": hard_limit_nano_usd / 1e9,
        "price_nano_usd_per_input_token": c052p.PRICE_NANO_USD_PER_INPUT_TOKEN,
        "stop_on_budget": True,
        "stopped_at_item": stopped_at,
        "ordering_rule": ORDER_RULE,
        "observed_basis": {**observed, "source": "355 cached V3 items (c052_requests, billed)"},
        "items": items,
    }
    plan["plan_fingerprint"] = sha256(
        canonical_json(
            {
                "v": PLAN_VERSION,
                "kind": plan["kind"],
                "limit": hard_limit_nano_usd,
                "items": [
                    {
                        "h": i["canonical_item_hash"],
                        "r": [x["request_sha256"] for x in i["requests"]],
                    }
                    for i in items
                ],
            }
        )
    )
    return plan


def observed_costs(identity_db: Path) -> dict[str, float]:
    db = sqlite3.connect(f"file:{identity_db.as_posix()}?mode=ro", uri=True)
    rows = db.execute(
        "SELECT item_hash, COUNT(*), SUM(billed_nano_usd), SUM(input_tokens), SUM(output_tokens) "
        "FROM c052_requests WHERE status='success' AND protocol='c0.5.2-jev-hier-choice-noul-v3' "
        "GROUP BY item_hash"
    ).fetchall()
    n = len(rows)
    return {
        "items": n,
        "requests_per_item": sum(r[1] for r in rows) / n,
        "nano_usd_per_item": sum(r[2] for r in rows) / n,
        "max_nano_usd_per_item": max(r[2] for r in rows),
        "input_tokens_per_item": sum(r[3] for r in rows) / n,
        "output_tokens_per_item": sum(r[4] for r in rows) / n,
    }
