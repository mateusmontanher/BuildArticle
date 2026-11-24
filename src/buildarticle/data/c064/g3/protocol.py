"""Source-only classification protocol v2 (G3): G2 validator + deterministic duplicate-subject canonicalization.

G2 reported four ``invalid_schema`` outputs, all caused by the *same* ``subject_id`` appearing in two separate
subject entries (each with its own evidence). No label was contradictory. G3 therefore (1) adds an explicit prompt
instruction and (2) canonicalizes such outputs deterministically: entries sharing a ``subject_id`` are merged and
their evidence lists concatenated in order, with exact duplicate evidence strings dropped. Nothing else is repaired:
unknown IDs, inapplicable subjects, unsupported fields and unverifiable evidence still invalidate the record.

Validity is always reported twice: *strict* (the model output as returned, G2 rule) and *canonical* (after the rule).
Offsets, NFC convention and the model-visible input contract are unchanged from G2.
"""

import copy
from dataclasses import dataclass
from typing import Any

from buildarticle.data.c064.g2 import protocol as p2

PROTOCOL_VERSION = "c064-source-only-haiku-v2"
OUTPUT_SCHEMA_VERSION = (
    p2.OUTPUT_SCHEMA_VERSION
)  # schema unchanged: same bytes as G2 output_schema.json
CACHE_SCHEMA_VERSION = p2.CACHE_SCHEMA_VERSION
INPUT_KEYS = p2.INPUT_KEYS
MODEL_STATUSES = p2.MODEL_STATUSES
FAILURE_STATUSES = p2.FAILURE_STATUSES
worker_item = p2.worker_item
assert_clean_input = p2.assert_clean_input
subject_set = p2.subject_set
schema_text = p2.schema_text
CANONICALIZATION_RULE = (
    "duplicate-subject-merge-v1: entries with the same subject_id are merged in first-occurrence position; "
    "their evidence arrays are concatenated in order and exact duplicate evidence texts are dropped; "
    "no other field or entry is modified"
)


@dataclass(frozen=True)
class Validated:
    ok: bool  # canonical validity (after the rule)
    strict_ok: bool  # validity of the output exactly as returned (G2 rule)
    kind: str | None
    errors: tuple[str, ...]
    strict_errors: tuple[str, ...]
    canonicalized: bool
    merged_subjects: tuple[str, ...]
    record: dict[str, Any] | None
    strict_kind: str | None = None


def canonicalize_duplicates(raw: Any) -> tuple[Any, tuple[str, ...]]:
    """Return (possibly merged copy of raw, merged subject IDs). Non-dict or malformed raw is returned unchanged."""
    if not isinstance(raw, dict) or not isinstance(raw.get("subjects"), list):
        return raw, ()
    seen: dict[str, dict[str, Any]] = {}
    out: list[Any] = []
    merged: list[str] = []
    for sub in raw["subjects"]:
        sid = sub.get("subject_id") if isinstance(sub, dict) else None
        ev = sub.get("evidence") if isinstance(sub, dict) else None
        if not isinstance(sid, str) or not isinstance(ev, list):
            out.append(sub)
            continue
        if sid not in seen:
            clone = copy.deepcopy(sub)
            seen[sid] = clone
            out.append(clone)
            continue
        target = seen[sid]
        if not isinstance(target.get("evidence"), list):
            out.append(sub)
            continue
        texts = [e.get("text") if isinstance(e, dict) else e for e in target["evidence"]]
        for e in ev:
            t = e.get("text") if isinstance(e, dict) else e
            if t not in texts:
                target["evidence"].append(copy.deepcopy(e))
                texts.append(t)
        if sid not in merged:
            merged.append(sid)
    if not merged:
        return raw, ()
    clone_raw = dict(raw)
    clone_raw["subjects"] = out
    return clone_raw, tuple(merged)


def validate_item(
    raw: Any,
    item: dict[str, str],
    allowed_ids: frozenset[str],
    all_ids: frozenset[str],
    *,
    taxonomy_version: str,
    taxonomy_sha256: str,
    canonicalize: bool = True,
) -> Validated:
    strict = p2.validate_item(
        raw,
        item,
        allowed_ids,
        all_ids,
        taxonomy_version=taxonomy_version,
        taxonomy_sha256=taxonomy_sha256,
    )
    if strict.ok or not canonicalize:
        rec = _stamp(strict.record)
        return Validated(
            strict.ok,
            strict.ok,
            strict.kind,
            strict.errors,
            strict.errors,
            False,
            (),
            rec,
            strict.kind,
        )
    fixed, merged = canonicalize_duplicates(raw)
    if not merged:
        return Validated(
            False, False, strict.kind, strict.errors, strict.errors, False, (), None, strict.kind
        )
    again = p2.validate_item(
        fixed,
        item,
        allowed_ids,
        all_ids,
        taxonomy_version=taxonomy_version,
        taxonomy_sha256=taxonomy_sha256,
    )
    rec = _stamp(again.record)
    if rec is not None:
        rec["canonicalization"] = {
            "rule": CANONICALIZATION_RULE,
            "merged_subject_ids": list(merged),
        }
    return Validated(
        again.ok, False, again.kind, again.errors, strict.errors, True, merged, rec, strict.kind
    )


def _stamp(record: dict[str, Any] | None) -> dict[str, Any] | None:
    if record is None:
        return None
    rec = dict(record)
    rec["protocol_version"] = PROTOCOL_VERSION
    rec["output_schema_version"] = OUTPUT_SCHEMA_VERSION
    return rec
