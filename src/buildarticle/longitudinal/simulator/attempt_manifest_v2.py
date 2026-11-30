"""Validate externally supplied simulator attempt records, without assuming completeness.

The operator must record every attempt at its source. A declaration of completeness
is provenance, not independent proof; V2 paid execution remains gated on reconciliation.
"""

from __future__ import annotations

import json
import math
from datetime import datetime
from pathlib import Path
from typing import Any

from buildarticle.longitudinal.contracts import fingerprint


def validate_attempt_manifest(path: Path, *, request_sha256: str, response_sha256: str) -> str:
    """Validate ordered attempts and their binding to the accepted response; return digest."""

    def unique_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
        result: dict[str, Any] = {}
        for key, value in pairs:
            if key in result:
                raise ValueError("duplicate JSON key")
            result[key] = value
        return result

    try:
        doc: Any = json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=unique_keys)
    except (OSError, ValueError) as exc:
        raise ValueError("simulator attempt manifest missing or invalid") from exc
    if not isinstance(doc, dict) or set(doc) != {
        "version",
        "request_sha256",
        "complete",
        "attempts",
    }:
        raise ValueError("invalid simulator attempt manifest schema")
    if doc["version"] != "lp-simulator-attempts-v2" or doc["complete"] is not True:
        raise ValueError("complete V2 attempt manifest required")
    if doc["request_sha256"] != request_sha256:
        raise ValueError("attempt manifest request mismatch")
    rows = doc["attempts"]
    if not isinstance(rows, list) or not rows:
        raise ValueError("at least one simulator attempt is required")
    previous: datetime | None = None
    ids: set[str] = set()
    keys = {
        "number",
        "provider",
        "model",
        "request_id",
        "started_at",
        "status",
        "response_sha256",
        "input_tokens",
        "output_tokens",
        "cost_usd",
    }
    for number, row in enumerate(rows, 1):
        if (
            not isinstance(row, dict)
            or set(row) != keys
            or type(row["number"]) is not int
            or row["number"] != number
        ):
            raise ValueError("invalid or nonconsecutive attempt")
        if (
            any(
                not isinstance(row[k], str) or not row[k].strip()
                for k in ("provider", "model", "request_id")
            )
            or row["request_id"] in ids
        ):
            raise ValueError("missing or duplicate provider attempt identity")
        ids.add(row["request_id"])
        try:
            timestamp = datetime.fromisoformat(row["started_at"])
            if timestamp.utcoffset() is None or (previous is not None and timestamp < previous):
                raise ValueError
        except (TypeError, ValueError) as exc:
            raise ValueError("invalid attempt timestamp") from exc
        previous = timestamp
        if row["status"] not in ("accepted", "schema_error", "transport_error", "rejected"):
            raise ValueError("invalid attempt status")
        if (row["status"] == "accepted") != (number == len(rows)):
            raise ValueError("exactly the final attempt must be accepted")
        if row["status"] == "accepted" and row["response_sha256"] != response_sha256:
            raise ValueError("accepted response mismatch")
        if row["response_sha256"] is not None and (
            not isinstance(row["response_sha256"], str)
            or len(row["response_sha256"]) != 64
            or any(c not in "0123456789abcdef" for c in row["response_sha256"])
        ):
            raise ValueError("invalid response fingerprint")
        for key in ("input_tokens", "output_tokens"):
            value = row[key]
            if value is not None and (type(value) is not int or value < 0):
                raise ValueError("invalid token count")
        cost = row["cost_usd"]
        if cost is not None and (
            type(cost) not in (int, float) or not math.isfinite(cost) or cost < 0
        ):
            raise ValueError("invalid cost")
    return fingerprint(doc)
