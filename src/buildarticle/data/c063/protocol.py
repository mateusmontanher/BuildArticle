"""C0.6.3 presence protocol: output schema, validator and arm definitions.

Arms (same worker input bytes for every arm):
  A  old Haiku v2 instructions (`c0.6-haiku-direct-v2`, frozen, max 5 tags) + old taxonomy
  B  presence instructions (`c0.6.3-haiku-presence-v1`) + old taxonomy
  C  presence instructions + presence taxonomy (`linguistic-presence-c063-v1`)
"""

import re
import unicodedata
from pathlib import Path
from typing import Any

from buildarticle.data.c06 import protocol as c06p
from buildarticle.data.c063 import taxonomy as tx

PROTOCOL_VERSION = "c0.6.3-haiku-presence-v1"
OLD_PROTOCOL_VERSION = c06p.PROTOCOL_V2
SCHEMA_VERSION = "c063-output-schema-v1"
STATUSES = ("classified", "none", "ambiguous_requires_review", "insufficient_source_evidence")
ROOT = Path(__file__).resolve().parents[4]
INSTRUCTIONS_PRESENCE = ROOT / "configs/c063/worker-instructions-presence-v1.md"
INSTRUCTIONS_OLD = ROOT / "configs/c06/worker-instructions-v2.md"

ARMS: dict[str, dict[str, str]] = {
    "A": {"protocol": OLD_PROTOCOL_VERSION, "taxonomy": tx.OLD_VERSION},
    "B": {"protocol": PROTOCOL_VERSION, "taxonomy": tx.OLD_VERSION},
    "C": {"protocol": PROTOCOL_VERSION, "taxonomy": tx.PRESENCE_VERSION},
}

_TAG_KEYS = {
    "subject_id",
    "evidence_role",
    "evidence_text",
    "presence_justification",
    "context_text",
}
_REC_KEYS = {
    "item_id",
    "classification_status",
    "all_tags",
    "candidate_subject_ids",
    "uncertainties",
    "protocol_version",
    "taxonomy_version",
    "notes",
}


def _norm(text: str) -> str:
    folded = unicodedata.normalize("NFC", text).casefold()
    return re.sub(r"\s+", " ", folded).strip()


def validate_record(
    raw: Any,
    item: dict[str, Any],
    subject_ids: frozenset[str],
    taxonomy_version: str,
) -> c06p.Validated:
    """Strict presence-schema validation with verbatim target-reference evidence. No max tag count."""
    errors: list[str] = []
    if not isinstance(raw, dict):
        return c06p.Validated(False, ("record is not a JSON object",), None)
    if extra := set(raw) - _REC_KEYS:
        errors.append(f"unknown fields: {sorted(extra)}")
    if raw.get("item_id") != item["item_id"]:
        errors.append(f"item_id mismatch: {raw.get('item_id')!r} != {item['item_id']!r}")
    status = raw.get("classification_status")
    if status not in STATUSES:
        errors.append(f"invalid classification_status: {status!r}")
    if raw.get("protocol_version") != PROTOCOL_VERSION:
        errors.append(f"protocol_version must be {PROTOCOL_VERSION!r}")
    if raw.get("taxonomy_version") != taxonomy_version:
        errors.append(f"taxonomy_version must be {taxonomy_version!r}")
    tags = raw.get("all_tags")
    if not isinstance(tags, list):
        errors.append("all_tags must be a list")
        tags = []
    seen: set[str] = set()
    target_text = item["target_reference"]["text"]
    for i, tag in enumerate(tags):
        if not isinstance(tag, dict):
            errors.append(f"all_tags[{i}] is not an object")
            continue
        if extra_tag := set(tag) - _TAG_KEYS:
            errors.append(f"all_tags[{i}] unknown fields: {sorted(extra_tag)}")
        sid = tag.get("subject_id")
        if sid not in subject_ids:
            errors.append(f"all_tags[{i}] unknown subject_id: {sid!r}")
        elif sid in seen:
            errors.append(f"all_tags[{i}] duplicate subject_id: {sid}")
        else:
            seen.add(sid)
        if tag.get("evidence_role") != "target_reference":
            errors.append(f"all_tags[{i}] evidence_role must be 'target_reference'")
        text = tag.get("evidence_text")
        if not isinstance(text, str) or not _norm(text):
            errors.append(f"all_tags[{i}] missing evidence_text")
        elif _norm(text) not in _norm(target_text):
            errors.append(f"all_tags[{i}] evidence_text not found in target_reference: {text!r}")
        just = tag.get("presence_justification")
        if not isinstance(just, str) or len(just.strip()) < 5:
            errors.append(f"all_tags[{i}] missing presence_justification")
        ctx = tag.get("context_text")
        if ctx is not None and (
            not isinstance(ctx, str) or not _norm(ctx) or _norm(ctx) not in _norm(item["prompt"])
        ):
            errors.append(f"all_tags[{i}] context_text not found in prompt: {ctx!r}")
    candidates = raw.get("candidate_subject_ids", [])
    if not isinstance(candidates, list) or any(c not in subject_ids for c in candidates):
        errors.append("candidate_subject_ids must be a list of valid subject IDs")
    uncertainties = raw.get("uncertainties", [])
    if not isinstance(uncertainties, list) or not all(isinstance(u, str) for u in uncertainties):
        errors.append("uncertainties must be a list of strings")
    if status == "classified" and not tags:
        errors.append("classified requires at least one tag")
    if status in STATUSES[1:] and tags:
        errors.append(f"{status} must have empty all_tags")
    if status == "ambiguous_requires_review" and not uncertainties:
        errors.append("ambiguous_requires_review requires uncertainties")
    if errors:
        return c06p.Validated(False, tuple(errors), None)
    record = {
        "item_id": raw["item_id"],
        "classification_status": status,
        "all_tags": tags,
        "candidate_subject_ids": list(candidates),
        "uncertainties": list(uncertainties),
        "protocol_version": PROTOCOL_VERSION,
        "taxonomy_version": taxonomy_version,
        "notes": raw.get("notes") if isinstance(raw.get("notes"), str) else None,
    }
    return c06p.Validated(True, (), record)


def validator_for_arm(arm: str, subject_ids: frozenset[str]) -> Any:
    """Callable(raw, item) -> Validated for the arm's protocol (A keeps the frozen C0.6 v2 validator)."""
    cfg = ARMS[arm]
    if cfg["protocol"] == OLD_PROTOCOL_VERSION:
        return lambda raw, item: c06p.validate_record(raw, item, subject_ids, OLD_PROTOCOL_VERSION)
    return lambda raw, item: validate_record(raw, item, subject_ids, cfg["taxonomy"])
