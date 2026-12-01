"""Strict validation of one lesson rendering (T2.4 validation rules).

A rendering must be exactly one JSON object ``{"responses": [...]}`` with one entry per planned
exercise, in plan order, with exactly the keys ``position``, ``exercise_id``, ``response_text``.
It must not contain a byte-order mark, duplicate keys, NaN, control characters, an empty or
over-long answer, or any internal label or field name (intended outcome, outcome label, private
state marker). The rules mirror ``simulator.external.ExternalFileSimulator.parse_response_text``
(verified by a differential test) and add the leak rules.
"""

from __future__ import annotations

import json
import re
from collections.abc import Sequence
from typing import Any, Final

MAX_RESPONSE_CHARS: Final = 600
"""Same bound as the frozen simulator (``simulator.external.MAX_RESPONSE_CHARS``)."""

RESPONSE_KEYS: Final = frozenset({"position", "exercise_id", "response_text"})
_UPPER_LABEL: Final = re.compile(r"\b(?:CORRECT|INCORRECT|ERROR|NOT_ASSESSABLE)\b")
_LEAK_FRAGMENTS: Final = (
    "intended_outcome",
    "reference_translation",
    "response_text",
    "exercise_id",
    "trajectory_id",
    "p_correct",
    "SIMULATOR_PRIVATE",
    "lp-simulator-state",
)


class ResponseInvalid(ValueError):
    """The rendering violates the strict output contract (counts as one failed attempt)."""


def _reject_constant(name: str) -> Any:
    raise ResponseInvalid(f"non-standard JSON constant {name}")


def _no_duplicate_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    keys = [key for key, _ in pairs]
    if len(keys) != len(set(keys)):
        raise ResponseInvalid("duplicate JSON keys")
    return dict(pairs)


def parse_rendering(
    text: str, expected: Sequence[tuple[int, str]]
) -> tuple[tuple[int, str, str], ...]:
    """Return ``(position, exercise_id, response_text)`` rows or raise ``ResponseInvalid``."""
    if text.startswith("﻿"):
        raise ResponseInvalid("response starts with a byte-order mark")
    if "�" in text:
        raise ResponseInvalid("response contains the replacement character")
    try:
        document = json.loads(
            text, object_pairs_hook=_no_duplicate_keys, parse_constant=_reject_constant
        )
    except json.JSONDecodeError as exc:
        raise ResponseInvalid(f"response is not a single JSON object: {exc.msg}") from exc
    if not isinstance(document, dict) or set(document) != {"responses"}:
        raise ResponseInvalid("top level must be exactly {'responses': [...]}")
    rows = document["responses"]
    if not isinstance(rows, list) or len(rows) != len(expected):
        raise ResponseInvalid(f"expected exactly {len(expected)} responses")
    out: list[tuple[int, str, str]] = []
    for (want_position, want_id), row in zip(expected, rows, strict=True):
        if not isinstance(row, dict) or set(row) != RESPONSE_KEYS:
            raise ResponseInvalid(f"entry keys must be exactly {sorted(RESPONSE_KEYS)}")
        position = row["position"]
        exercise_id = row["exercise_id"]
        response = row["response_text"]
        if isinstance(position, bool) or not isinstance(position, int):
            raise ResponseInvalid("position must be an integer")
        if position != want_position:
            raise ResponseInvalid(f"expected position {want_position} in plan order")
        if exercise_id != want_id:
            raise ResponseInvalid(f"position {position}: exercise_id mismatch")
        if not isinstance(response, str) or not response.strip():
            raise ResponseInvalid(f"position {position}: response_text must be non-empty")
        if len(response) > MAX_RESPONSE_CHARS:
            raise ResponseInvalid(f"position {position}: response_text too long")
        if any(ord(ch) < 32 or ord(ch) == 127 for ch in response):
            raise ResponseInvalid(f"position {position}: control character in response")
        if _UPPER_LABEL.search(response):
            raise ResponseInvalid(f"position {position}: outcome label leaked into the answer")
        for fragment in _LEAK_FRAGMENTS:
            if fragment in response:
                raise ResponseInvalid(f"position {position}: internal field leaked ({fragment})")
        out.append((position, exercise_id, response))
    return tuple(out)
