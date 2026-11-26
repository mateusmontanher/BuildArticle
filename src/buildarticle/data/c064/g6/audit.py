"""Aggregate-only audit of the restricted, verified G6 training projection.

No raw token, prompt, identifier, or individual mask is returned. Graph diagnostics
interpret provider heads as one-based token positions, with zero denoting root.
"""

import json
from collections import Counter
from collections.abc import Iterable, Mapping
from pathlib import Path
from typing import Any

from buildarticle.data.c064 import outcome_guard
from buildarticle.data.c064.g6.graph_audit import graph_status
from buildarticle.data.c064.g6.store import STORE

SCHEMA = "c064-g6-token-aggregate-audit-v1"


def summarize(payloads: Iterable[Mapping[str, Any]]) -> dict[str, Any]:
    counts: Counter[str] = Counter()
    errors: Counter[int] = Counter()
    lengths: Counter[int] = Counter()
    for event in payloads:
        tokens = event["tokens"]
        n = len(tokens)
        counts["events"] += 1
        counts["tokens"] += n
        lengths[n] += 1
        mask = [t["outcome"] for t in tokens]
        if any(type(x) is not int or x not in (0, 1) for x in mask):
            counts["invalid_binary_events"] += 1
        else:
            k = sum(mask)
            errors[k] += 1
            counts["incorrect_tokens"] += k
            counts["error_events" if k else "fully_correct_events"] += 1
        for token in tokens:
            for field in ("surface", "pos", "morph", "dependency", "head"):
                if token.get(field) in (None, "", "_"):
                    counts[f"missing_{field}_tokens"] += 1
        if len({t["token_id"] for t in tokens}) != n:
            counts["duplicate_token_id_events"] += 1
        graph = graph_status(tokens)
        if "self_head" in graph:
            counts["self_head_events"] += 1
        if "cycle" in graph:
            counts["cycle_events"] += 1
        try:
            heads = [int(t["head"]) for t in tokens]
        except (ValueError, TypeError):
            counts["noninteger_head_events"] += 1
            continue
        if any(h < 0 or h > n for h in heads):
            counts["out_of_range_head_events"] += 1
            continue
        if sum(h == 0 for h in heads) != 1:
            counts["non_single_root_events"] += 1
        cyclic = False
        for i in range(1, n + 1):
            seen: set[int] = set()
            cursor = i
            while cursor:
                if cursor in seen:
                    cyclic = True
                    break
                seen.add(cursor)
                cursor = heads[cursor - 1]
        if n and not cyclic and sum(h == 0 for h in heads) == 1:
            counts["valid_tree_events"] += 1
    return {"schema": SCHEMA, "counts": dict(sorted(counts.items())),
            "errors_per_event": dict(sorted(errors.items())),
            "sentence_length": dict(sorted(lengths.items())),
            "head_convention": "provider token ID final two digits; 0 is root"}


def audit_store(path: Path = STORE) -> dict[str, Any]:
    """Read only the registered training projection and return aggregate counts."""
    with outcome_guard.outcome_audit(), outcome_guard._g6_store_connection(path) as conn:
        payloads = (json.loads(row[0]) for row in conn.execute("SELECT payload FROM events"))
        return summarize(payloads)
