"""Exact C0 identity for observed linguistic task evidence."""

import hashlib
import json
import re
import unicodedata
from dataclasses import dataclass
from typing import Literal

IDENTITY_VERSION = "item-v1"
NORMALIZER_VERSION = "normalizer-v1"
Status = Literal["classifiable", "insufficient_evidence", "ambiguous_identity", "needs_review"]


def canonical_json(value: object) -> str:
    return json.dumps(
        value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False
    )


def sha256(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def normalize(text: str) -> str:
    """Fold horizontal ASCII layout whitespace within lines, preserving internal line breaks."""
    nfc = unicodedata.normalize("NFC", text.replace("\r\n", "\n").replace("\r", "\n"))
    return "\n".join(re.sub(r"[ \t]+", " ", line).strip(" \t") for line in nfc.split("\n")).strip()


@dataclass(frozen=True)
class Evidence:
    source_language: str
    target_language: str
    exercise_type: str
    prompt: str | None
    reference: tuple[str, ...] | None
    reference_kind: Literal["ordered_reference_tokens", "accepted_translations"]
    task_context: str | None = None


@dataclass(frozen=True)
class CanonicalItem:
    payload: str
    item_hash: str
    status: Status
    reason: str


def canonicalize_item(evidence: Evidence) -> CanonicalItem:
    prompt = normalize(evidence.prompt) if evidence.prompt is not None else None
    reference = (
        tuple(normalize(text) for text in evidence.reference)
        if evidence.reference is not None
        else None
    )
    if evidence.reference_kind == "accepted_translations" and reference is not None:
        reference = tuple(sorted(set(reference)))

    payload = canonical_json(
        {
            "identity_schema_version": IDENTITY_VERSION,
            "normalizer_version": NORMALIZER_VERSION,
            "source_language": evidence.source_language,
            "target_language": evidence.target_language,
            "exercise_type": evidence.exercise_type,
            "prompt_normalized": prompt,
            "reference_material_normalized": reference,
            "reference_kind": evidence.reference_kind,
            "task_context_normalized": (
                normalize(evidence.task_context) if evidence.task_context is not None else None
            ),
        }
    )
    if not (prompt and reference and all(reference)):
        return CanonicalItem(
            payload, sha256(payload), "insufficient_evidence", "missing_prompt_or_reference"
        )
    if evidence.exercise_type not in {"reverse_translate", "reverse_tap", "translation"}:
        return CanonicalItem(payload, sha256(payload), "needs_review", "unsupported_task")
    return CanonicalItem(payload, sha256(payload), "classifiable", "observed_prompt_and_reference")
