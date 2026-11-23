"""Offline plan, pessimistic cost bound and predetermined sample-reduction rule for C0.5.2."""

import json
import sqlite3
from collections import defaultdict
from typing import Any

from buildarticle.data import c051_protocol as v2
from buildarticle.data import jev_adapter as jev
from buildarticle.data.c052 import protocol as p
from buildarticle.data.c052.sampling import interleave
from buildarticle.data.c052.taxonomy import Taxonomy
from buildarticle.data.identity.canonicalization import canonical_json, sha256

PLAN_VERSION = "c0.5.2-plan-v2"
CEILING_NANO_USD = 250_000_000  # proposed ceiling US$ 0.25; NOT an authorization
TERMINAL = ("classified", "abstained", "needs_review")
EXPECTED_TOKENS_PER_BYTE = 0.30  # largest ratio measured in C0.5/C0.5.1
RULE = (
    "Tiers are filled in this fixed order: (1) STAPLE V3, (2) anchors V3 plus flat ablation "
    "(V1 and V2 already cached), (3) new-cohort V3 in stratified hash order. Whole item blocks "
    "are added while the cumulative pessimistic bound stays within the ceiling; the first block "
    "that would exceed it stops the fill. No outcome, label or score is used."
)


def cached(db: sqlite3.Connection, item_hash: str, versions: Any) -> bool:
    row = db.execute(
        "SELECT status FROM label_cache WHERE classification_key=?", (versions.key(item_hash),)
    ).fetchone()
    return bool(row and row["status"] in TERMINAL)


def stage2_worst(tax: Taxonomy, state: dict[str, Any], item_hash: str) -> bytes:
    """Largest possible stage-2 request: the three domains with the most subdomains."""
    language = p.target_language(state)
    domains = sorted(
        tax.domains_for(language),
        key=lambda d: (-len(tax.subdomains_for(d.domain_id, language)), d.domain_id),
    )[: p.MAX_CANDIDATES]
    return p.subdomain_request(state, tax, item_hash, [d.domain_id for d in domains])


def stage2_typical_tokens(tax: Taxonomy, state: dict[str, Any], item_hash: str) -> int:
    """Expected stage-2 size in tokens: 1.5 domains of average size."""
    language = p.target_language(state)
    sizes = [
        len(p.subdomain_request(state, tax, item_hash, [d.domain_id]))
        for d in tax.domains_for(language)
    ]
    return round(1.5 * sum(sizes) / len(sizes) * EXPECTED_TOKENS_PER_BYTE)


def _entry(protocol: str, stage: str, wire: bytes, kind: str) -> dict[str, Any]:
    return {
        "protocol": protocol,
        "stage": stage,
        "kind": kind,
        "request_sha256": sha256(wire.decode("utf-8")),
        "request_bytes": len(wire),
        "reserve_nano_usd": p.reserve_nano_usd(wire),
    }


def block(
    db: sqlite3.Connection,
    item_hash: str,
    payload: str,
    dataset: str,
    tier: str,
    tax: Taxonomy,
    old_tax: jev.Taxonomy,
) -> dict[str, Any]:
    state = p.evidence_state(payload, dataset)  # type: ignore[arg-type]
    first = p.domain_request(state, tax, item_hash)
    second = stage2_worst(tax, state, item_hash)
    requests = [_entry("v3", "domain", first, "exact"), _entry("v3", "subdomain", second, "worst")]
    expected = round(len(first) * EXPECTED_TOKENS_PER_BYTE) + stage2_typical_tokens(
        tax, state, item_hash
    )
    baseline: dict[str, str] = {"v1": "not_applicable", "v2": "not_applicable"}
    completion = 0
    if dataset == "slam":
        for name, builder, versions in (
            ("v1", jev.request_body, jev.VERSIONS),
            ("v2", v2.request_body, v2.V2),
        ):
            if cached(db, item_hash, versions):
                baseline[name] = "cached"
            else:
                baseline[name] = "missing_not_requested"
                completion += p.reserve_nano_usd(builder(payload, old_tax))
    flat = None
    if tier == "anchor":
        if baseline != {"v1": "cached", "v2": "cached"}:
            raise ValueError("anchors must already carry V1 and V2")
        flat = _entry("flat", "flat", p.flat_request(state, tax, item_hash), "exact")
    return {
        "item_hash": item_hash,
        "dataset": dataset,
        "tier": tier,
        "baseline": baseline,
        "requests": requests,
        "flat": flat,
        "core_reserve_nano_usd": sum(r["reserve_nano_usd"] for r in requests),
        "core_expected_tokens": expected,
        "flat_expected_tokens": round(flat["request_bytes"] * EXPECTED_TOKENS_PER_BYTE)
        if flat
        else 0,
        "baseline_completion_reserve_nano_usd": completion,
    }


def build_plan(
    db: sqlite3.Connection,
    tax: Taxonomy,
    old_tax: jev.Taxonomy,
    *,
    staple: list[dict[str, Any]],
    anchors: dict[str, str],
    cohort_items: dict[str, str],
    cohort_tracks: dict[str, str],
    ceiling_nano_usd: int = CEILING_NANO_USD,
) -> dict[str, Any]:
    order: list[tuple[str, str, str, str]] = []  # (tier, dataset, hash, payload)
    for x in staple:
        order.append(("staple", "staple", x["canonical_item_hash"], x["payload"]))
    groups: dict[str, list[str]] = defaultdict(list)
    for key, payload in anchors.items():
        groups[f"{json.loads(payload)['target_language']}:{v2.short(payload)}"].append(key)
    taken: set[str] = set()
    for key in interleave(groups, "anchor"):
        order.append(("anchor", "slam", key, anchors[key]))
        taken.add(key)
    new_groups: dict[str, list[str]] = defaultdict(list)
    for key, payload in cohort_items.items():
        if key not in taken:
            kind = json.loads(payload)["exercise_type"]
            new_groups[f"{cohort_tracks[key]}:{kind}:{v2.short(payload)}"].append(key)
    for key in interleave(new_groups, "new-paired"):
        order.append(("new_cohort", "slam", key, cohort_items[key]))
    blocks: list[dict[str, Any]] = []
    spent = 0
    stopped_at: dict[str, Any] | None = None
    for tier, dataset, key, payload in order:
        candidate = block(db, key, payload, dataset, tier, tax, old_tax)
        cost = candidate["core_reserve_nano_usd"] + (
            candidate["flat"]["reserve_nano_usd"] if candidate["flat"] else 0
        )
        if spent + cost > ceiling_nano_usd:
            stopped_at = {"tier": tier, "item_hash": key, "selected_so_far": len(blocks)}
            break
        spent += cost
        blocks.append(candidate)
    expected_tokens = sum(b["core_expected_tokens"] + b["flat_expected_tokens"] for b in blocks)
    tiers = {
        tier: {
            "available": sum(t == tier for t, *_ in order),
            "selected": sum(b["tier"] == tier for b in blocks),
        }
        for tier in ("staple", "anchor", "new_cohort")
    }
    return {
        "plan_version": PLAN_VERSION,
        "rule": RULE,
        "ceiling_nano_usd": ceiling_nano_usd,
        "price_nano_usd_per_input_token": p.PRICE_NANO_USD_PER_INPUT_TOKEN,
        "reservation_rule": (
            f"min(65536, ceil({p.RESERVE_TOKENS_PER_BYTE} * request_bytes) + 300) input tokens "
            "per request; the run stops if a response bills more"
        ),
        "blocks": blocks,
        "tiers": tiers,
        "pessimistic_total_nano_usd": spent,
        "expected_input_tokens": expected_tokens,
        "expected_nano_usd": expected_tokens * p.PRICE_NANO_USD_PER_INPUT_TOKEN,
        "max_requests": sum(len(b["requests"]) + bool(b["flat"]) for b in blocks),
        "flat_ablation_items": sum(bool(b["flat"]) for b in blocks),
        "baseline_completion_not_requested_nano_usd": sum(
            b["baseline_completion_reserve_nano_usd"] for b in blocks
        ),
        "stopped_at": stopped_at,
    }


def fingerprint(plan: dict[str, Any], digests: dict[str, str]) -> str:
    return sha256(
        canonical_json(
            {
                "plan": plan,
                "digests": digests,
                "protocols": [p.PROTOCOL_V3, p.PROTOCOL_FLAT, jev.PROTOCOL, v2.V2.protocol],
                "thresholds": [p.POSITIVE, p.NEGATIVE, p.CHOICE_CANDIDATE, p.MAX_CANDIDATES],
                "model": p.MODEL,
            }
        )
    )
