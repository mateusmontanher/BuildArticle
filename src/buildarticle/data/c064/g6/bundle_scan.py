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
    # Index fixed-width candidate substrings once rather than scanning the bundle
    # millions of times. Unknown widths retain the exact original search behavior.
    windows = {
        size: {haystack[i : i + size] for i in range(len(haystack) - size + 1)}
        for size in (8, 12, 23, 32)
    }
    text_cache: dict[bytes, bool] = {}

    def contains(value: str, *, cache: bool = False) -> bool:
        needle = value.encode("utf-8")
        if len(needle) in windows:
            return needle in windows[len(needle)]
        if cache:
            if needle not in text_cache:
                text_cache[needle] = needle in haystack
            return text_cache[needle]
        return needle in haystack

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
        if native_user and contains(native_user):
            violations["native_users"] += 1
        for label, value in (("event_ids", event_id), ("student_refs", student_ref)):
            if value and contains(value):
                violations[label] += 1
        for token in payload["tokens"]:
            if contains(token["token_id"]):
                violations["token_ids"] += 1
        # Long exact strings reduce accidental matches against ordinary prose.
        for label, value in (
            ("source_prompts", payload.get("prompt") or ""),
            ("reference_strings", " ".join(t["surface"] for t in payload["tokens"])),
        ):
            if len(value) >= 16 and contains(value, cache=True):
                violations[label] += 1
    return checked, violations
