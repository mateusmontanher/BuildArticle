"""Aggregate-only restricted-content scanner."""

import json
import re
from collections.abc import Iterable
from typing import Any

SECRET = re.compile(
    rb"(?:sk-(?:proj-)?[A-Za-z0-9_-]{24,}|-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----)"
)
ROW_VALUES = re.compile(
    rb'"(?:error_mask|token_error_labels|student_ref|student_id)"\s*:\s*(?:\[|"[^"\s]+")'
)


def scan_values(
    blobs: dict[str, bytes], rows: Iterable[tuple[str, str, str]]
) -> tuple[int, dict[str, int]]:
    """Compare against protected rows; output counts only, no matching values."""
    haystack = b"\n".join(blobs.values())
    violations = {
        "student_refs": 0,
        "native_users": 0,
        "event_ids": 0,
        "token_ids": 0,
        "source_prompts": 0,
        "reference_strings": 0,
    }
    checked = 0
    for event_id, student_ref, raw in rows:
        checked += 1
        payload: dict[str, Any] = json.loads(raw)
        native_user = payload.get("header", {}).get("user", "")
        if native_user and native_user.encode("utf-8") in haystack:
            violations["native_users"] += 1
        for label, value in (("event_ids", event_id), ("student_refs", student_ref)):
            if value and value.encode("utf-8") in haystack:
                violations[label] += 1
        for token in payload["tokens"]:
            if token["token_id"].encode("utf-8") in haystack:
                violations["token_ids"] += 1
        # Long exact strings reduce accidental matches against ordinary prose.
        for label, value in (
            ("source_prompts", payload.get("prompt") or ""),
            ("reference_strings", " ".join(t["surface"] for t in payload["tokens"])),
        ):
            if len(value) >= 16 and value.encode("utf-8") in haystack:
                violations[label] += 1
    return checked, violations
