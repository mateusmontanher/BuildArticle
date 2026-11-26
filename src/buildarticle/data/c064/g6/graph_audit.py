"""Aggregate-only validation of SLAM head references against token-ID positions."""

from __future__ import annotations

import json
from collections import Counter
from collections.abc import Iterable, Mapping
from typing import Any

from buildarticle.data.c064 import outcome_guard
from buildarticle.data.c064.g6.store import STORE


def graph_status(tokens: list[dict[str, Any]]) -> set[str]:
    """Return all anomalies; never infer or correct a missing edge."""
    result: set[str] = set()
    if not tokens:
        return {"empty_sequence"}
    try:
        positions = [int(t["token_id"][-2:]) for t in tokens]
    except (KeyError, ValueError, TypeError):
        return {"invalid_token_position"}
    if len(set(positions)) != len(positions):
        result.add("duplicate_positions")
    if positions != list(range(1, len(tokens) + 1)):
        result.add("noncontiguous_or_unordered_positions")
    position_set = set(positions)
    heads: dict[int, int] = {}
    for position, token in zip(positions, tokens, strict=True):
        try:
            head = int(token["head"])
        except (KeyError, TypeError, ValueError):
            result.add("missing_or_noninteger_head")
            continue
        heads[position] = head
        if head != 0 and head not in position_set:
            result.add("head_references_absent_position")
        if head == position:
            result.add("self_head")
        if (head == 0) != (str(token.get("dependency", "")).lower() == "root"):
            result.add("root_relation_mismatch")
    if sum(h == 0 for h in heads.values()) != 1:
        result.add("not_exactly_one_root")
    cycle = False
    for pos in positions:
        seen: set[int] = set()
        current = pos
        while current != 0 and current in heads:
            if current in seen:
                cycle = True
                break
            seen.add(current)
            current = heads[current]
    if cycle:
        result.add("cycle")
    return result


def summarize(payloads: Iterable[Mapping[str, Any]]) -> dict[str, Any]:
    reasons: Counter[str] = Counter()
    combinations: Counter[str] = Counter()
    bad_by_format: Counter[str] = Counter()
    totals: Counter[str] = Counter()
    for payload in payloads:
        tokens = payload["tokens"]
        reasons_set = graph_status(tokens)
        totals["events"] += 1
        totals["tokens"] += len(tokens)
        totals["quarantined_events" if reasons_set else "valid_events"] += 1
        if reasons_set:
            totals["quarantined_error_events" if any(t["outcome"] for t in tokens)
                   else "quarantined_correct_events"] += 1
            bad_by_format[str(payload["header"].get("format", "missing"))] += 1
            reasons.update(reasons_set)
            combinations[" + ".join(sorted(reasons_set))] += 1
    return {"schema": "g6-provider-head-positions-v1", "totals": dict(totals),
            "overlapping_reasons": dict(sorted(reasons.items())),
            "exclusive_combinations": dict(sorted(combinations.items())),
            "quarantined_by_format": dict(sorted(bad_by_format.items()))}


def run() -> dict[str, Any]:
    with outcome_guard.outcome_audit(), outcome_guard._g6_store_connection(STORE) as conn:
        return summarize(json.loads(row[0]) for row in conn.execute("SELECT payload FROM events"))
