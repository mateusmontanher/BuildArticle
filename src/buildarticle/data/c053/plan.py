# ruff: noqa: E501
"""Offline financial plan for Stage B (paid V4 inference). Nothing here sends a request.

The plan is a dry run: exact V4 request sizes, a pessimistic reservation bound (the same rule as
C0.5.2: min(65536, ceil(0.4 x bytes) + 300) tokens per request at US$42 per billion input tokens), an expected
cost calibrated on the real V3 spend for the same items, and a cost curve for alternative
ceilings. ``paid_calls_enabled`` is false and ``authorization_status`` is NOT_AUTHORIZED; the
proposed ceiling is a proposal only. Earlier authorizations (C0.5, C0.5.1, C0.5.2) do not transfer.
"""

import hashlib
import json
import math
import sqlite3
from pathlib import Path
from typing import Any

from buildarticle.data.c052 import plan as plan3
from buildarticle.data.c052 import protocol as p
from buildarticle.data.c052.taxonomy import Taxonomy
from buildarticle.data.c053 import state as st
from buildarticle.data.identity.canonicalization import canonical_json, sha256

PLAN_VERSION = "c0.5.3-plan-v1"
TIER_ORDER = {
    "forced:anchor": 0,
    "forced:out_of_taxonomy": 1,
    "forced:staple": 2,
    "stratified_round_robin": 3,
}
RULE = (
    "Blocks (one item = domain request + optional subdomain request) are added in the fixed order "
    "anchors, out_of_taxonomy, STAPLE, stratified round robin (SHA-256 order inside each tier) "
    "while the cumulative pessimistic bound stays within the ceiling; the first block that would "
    "exceed it stops the fill. No V4 output, outcome or score is used. Zero retries."
)
CEILING_STEP_NANO_USD = 50_000_000  # proposals are rounded up to US$ 0.05
CURVE = (100_000_000, 150_000_000, 200_000_000, 250_000_000, 300_000_000, 400_000_000)


def lf_sha256(path: Path) -> str:
    """SHA-256 of the file with CRLF normalised to LF (stable across Windows/Git checkouts)."""
    return hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def _entry(stage: str, wire: bytes) -> dict[str, Any]:
    return {
        "stage": stage,
        "request_sha256": sha256(wire.decode("utf-8")),
        "request_bytes": len(wire),
        "reserve_nano_usd": p.reserve_nano_usd(wire),
    }


def block(
    item: dict[str, Any],
    payload: str,
    state_v4: dict[str, Any],
    tax: Taxonomy,
    v3_actual: dict[str, Any],
) -> dict[str, Any]:
    key = item["item_hash"]
    v3_state = st.v3_view(state_v4)
    v3_domain = p.domain_request(v3_state, tax, key)
    v4_domain = st.domain_request(state_v4, tax, key)
    st.assert_controlled(v3_domain, v4_domain)
    v3_worst = plan3.stage2_worst(tax, v3_state, key)
    v4_worst = plan3.stage2_worst(tax, state_v4, key)
    st.assert_controlled(v3_worst, v4_worst)
    delta_bytes = len(v4_domain) - len(v3_domain)
    requests = [_entry("domain", v4_domain), _entry("subdomain", v4_worst)]
    # expected: V3 actual input tokens for the same item + the extra state bytes per request
    v3_requests = v3_actual["requests"]
    expected = v3_actual["input_tokens"] + round(
        v3_requests * delta_bytes * plan3.EXPECTED_TOKENS_PER_BYTE
    )
    return {
        "item_hash": key,
        "dataset": item["dataset"],
        "track": item["track"],
        "v3_status": item["v3_status"],
        "inclusion": item["inclusion"],
        "payload_sha256": sha256(payload),
        "requests": requests,
        "state_extra_bytes_per_request": delta_bytes,
        "core_reserve_nano_usd": sum(r["reserve_nano_usd"] for r in requests),
        "v3_actual_requests": v3_requests,
        "v3_actual_input_tokens": v3_actual["input_tokens"],
        "expected_input_tokens": expected,
    }


def v3_actual_usage(db: sqlite3.Connection) -> dict[str, dict[str, int]]:
    out: dict[str, dict[str, int]] = {}
    rows = db.execute(
        "SELECT item_hash, count(*) n, sum(input_tokens) t FROM c052_requests "
        "WHERE status='success' AND protocol=? GROUP BY item_hash",
        (p.PROTOCOL_V3,),
    ).fetchall()
    for r in rows:
        out[r["item_hash"]] = {"requests": r["n"], "input_tokens": r["t"]}
    return out


def build_plan(
    sample: dict[str, Any],
    payloads: dict[str, str],
    states: dict[str, dict[str, Any]],
    tax: Taxonomy,
    usage: dict[str, dict[str, int]],
    *,
    cached_v4: set[str],
    ceiling_nano_usd: int | None = None,
) -> dict[str, Any]:
    order = sorted(
        sample["items"],
        key=lambda r: (TIER_ORDER[r["inclusion"]], sha256(f"c053-plan|{r['item_hash']}")),
    )
    blocks = [
        block(r, payloads[r["item_hash"]], states[r["item_hash"]], tax, usage[r["item_hash"]])
        for r in order
        if r["item_hash"] not in cached_v4
    ]
    pessimistic_all = sum(b["core_reserve_nano_usd"] for b in blocks)
    proposed = (
        ceiling_nano_usd
        or math.ceil(pessimistic_all / CEILING_STEP_NANO_USD) * CEILING_STEP_NANO_USD
    )
    spent = 0
    taken = 0
    stopped: dict[str, Any] | None = None
    for b in blocks:
        if spent + b["core_reserve_nano_usd"] > proposed:
            stopped = {"after_blocks": taken, "item_hash": b["item_hash"]}
            break
        spent += b["core_reserve_nano_usd"]
        taken += 1
    selected = blocks[:taken]
    expected_tokens = sum(b["expected_input_tokens"] for b in selected)
    curve = {}
    for ceiling in CURVE:
        running = 0
        count = 0
        for b in blocks:
            if running + b["core_reserve_nano_usd"] > ceiling:
                break
            running += b["core_reserve_nano_usd"]
            count += 1
        curve[f"{ceiling / 1e9:.2f}"] = {
            "blocks": count,
            "pessimistic_usd": round(running / 1e9, 6),
        }
    return {
        "plan_version": PLAN_VERSION,
        "protocol": st.PROTOCOL_V4,
        "paid_calls_enabled": False,
        "authorization_status": "NOT_AUTHORIZED: C0.5, C0.5.1 and C0.5.2 authorizations do not transfer",
        "ceiling_is_proposal_only": True,
        "rule": RULE,
        "price_nano_usd_per_input_token": p.PRICE_NANO_USD_PER_INPUT_TOKEN,
        "reservation_rule": (
            f"min(65536, ceil({p.RESERVE_TOKENS_PER_BYTE} x request_bytes) + 300) input tokens per "
            "request; the run stops if a response bills more than reserved"
        ),
        "sample_items": len(sample["items"]),
        "v4_cache_hits_excluded": len(sample["items"]) - len(blocks),
        "blocks": selected,
        "blocks_selected": len(selected),
        "proposed_ceiling_nano_usd": proposed,
        "max_requests": 2 * len(selected),
        "pessimistic_total_nano_usd": spent,
        "expected_input_tokens": expected_tokens,
        "expected_nano_usd": expected_tokens * p.PRICE_NANO_USD_PER_INPUT_TOKEN,
        "expected_basis": "real V3 input tokens for the same items + extra V4 state bytes x 0.30 tokens/byte per request (assumes the same stage-2 gating as V3)",
        "v3_actual_input_tokens_same_items": sum(b["v3_actual_input_tokens"] for b in selected),
        "v3_actual_nano_usd_same_items": sum(b["v3_actual_input_tokens"] for b in selected)
        * p.PRICE_NANO_USD_PER_INPUT_TOKEN,
        "median_state_extra_bytes": sorted(b["state_extra_bytes_per_request"] for b in selected)[
            len(selected) // 2
        ]
        if selected
        else 0,
        "cost_curve": curve,
        "stopped_at": stopped,
        "output_cost": "output tokens are free at jev-1.14.0 (verified in C0.5.2 pricing)",
    }


def fingerprint(plan: dict[str, Any], digests: dict[str, str]) -> str:
    return sha256(
        canonical_json(
            {
                "plan": plan,
                "digests": digests,
                "protocol": st.PROTOCOL_V4,
                "thresholds": [p.POSITIVE, p.NEGATIVE, p.CHOICE_CANDIDATE, p.MAX_CANDIDATES],
                "model": p.MODEL,
            }
        )
    )


def baseline_digest(v3: dict[str, dict[str, Any]], keys: list[str]) -> str:
    return sha256(canonical_json({k: v3[k]["decision"] for k in sorted(keys)}))


__all__ = ["PLAN_VERSION", "block", "build_plan", "fingerprint", "json", "lf_sha256"]
