"""Source-only classification protocol: input contract, output schema and deterministic validator.

The classifier receives only ``{prompt_language, original_prompt}`` plus an opaque run-local ``item_id``. The model
returns subject IDs with verbatim evidence strings; the orchestrator derives character offsets so that the offset
convention is exact and independent of the model's counting ability.

Offset convention: Unicode code points of the NFC-normalized prompt string, ``start`` inclusive, ``end`` exclusive,
so that ``prompt[start:end] == evidence_text``. Several evidence items per subject represent noncontiguous support;
each item is a verbatim contiguous slice and no text is ever joined or invented.
"""

import json
import unicodedata
from dataclasses import dataclass, field
from typing import Any

PROTOCOL_VERSION = "c064-source-only-haiku-v1"
OUTPUT_SCHEMA_VERSION = "c064-source-only-output-v1"
CACHE_SCHEMA_VERSION = "source-label-cache-v1"
SUPPORTED_LANGUAGES = ("es", "en")

# Model-visible record: the ONLY keys a classifier input may contain.
INPUT_KEYS = frozenset({"item_id", "prompt_language", "original_prompt"})
# Fields that must never reach the classifier (checked by name, defence in depth).
FORBIDDEN_INPUT_KEYS = frozenset(
    {
        "reference_answer",
        "designated_reference",
        "accepted_translations",
        "student_answer",
        "student_id",
        "exercise_outcome",
        "outcome",
        "student_history",
        "historical_target_tags",
        "exercise_error_rate",
        "future_outcomes",
        "dataset",
        "prompt_key",
        "event_id",
        "canonical_item_hash",
        "label",
        "split",
        "direction",
    }
)

MODEL_STATUSES = ("classified", "none")
FAILURE_STATUSES = (
    "missing_input",
    "unsupported_language",
    "invalid_schema",
    "invalid_evidence",
    "execution_failure",
)
ALL_STATUSES = (*MODEL_STATUSES, *FAILURE_STATUSES)

_RECORD_KEYS = {"item_id", "status", "subjects"}
_SUBJECT_KEYS = {"subject_id", "evidence"}
_EVIDENCE_KEYS = {"text"}


def nfc(text: str) -> str:
    return unicodedata.normalize("NFC", text)


def build_input(prompt_language: str, original_prompt: str) -> dict[str, str]:
    """The conceptual classifier input (no opaque id)."""
    return {"prompt_language": prompt_language, "original_prompt": original_prompt}


def worker_item(item_id: str, prompt_language: str, original_prompt: str) -> dict[str, str]:
    return {
        "item_id": item_id,
        "prompt_language": prompt_language,
        "original_prompt": original_prompt,
    }


def assert_clean_input(record: dict[str, Any]) -> None:
    """Raise if a classifier input record has any key beyond the contract."""
    extra = set(record) - INPUT_KEYS
    if extra:
        raise ValueError(f"classifier input has fields outside the contract: {sorted(extra)}")
    leaked = set(record) & FORBIDDEN_INPUT_KEYS
    if leaked:
        raise ValueError(f"forbidden fields in classifier input: {sorted(leaked)}")


def input_problem(prompt_language: Any, original_prompt: Any) -> str | None:
    """Return the failure status that blocks sending this input, if any."""
    if not isinstance(original_prompt, str) or not original_prompt.strip():
        return "missing_input"
    if prompt_language not in SUPPORTED_LANGUAGES:
        return "unsupported_language"
    return None


@dataclass(frozen=True)
class Validated:
    ok: bool
    kind: str | None  # one of FAILURE_STATUSES when not ok
    errors: tuple[str, ...]
    record: dict[str, Any] | None = field(default=None)


def _locate(prompt: str, text: str, used: list[tuple[int, int]]) -> tuple[int, int, int]:
    """Leftmost occurrence of ``text`` not already used; returns (start, end, occurrences)."""
    n = 0
    first_free = -1
    pos = prompt.find(text)
    while pos != -1:
        n += 1
        span = (pos, pos + len(text))
        if first_free < 0 and span not in used:
            first_free = pos
        pos = prompt.find(text, pos + 1)
    if first_free < 0 and n:
        first_free = prompt.find(text)
    return first_free, first_free + len(text), n


def validate_item(
    raw: Any,
    item: dict[str, str],
    allowed_ids: frozenset[str],
    all_ids: frozenset[str],
    *,
    taxonomy_version: str,
    taxonomy_sha256: str,
) -> Validated:
    """Deterministic schema + evidence validation for one model record against its input item.

    Structural validity only: a verbatim span can exist and still fail to justify the subject.
    """
    schema_errors: list[str] = []
    evidence_errors: list[str] = []
    if not isinstance(raw, dict):
        return Validated(False, "invalid_schema", ("record is not a JSON object",))
    if extra := set(raw) - _RECORD_KEYS:
        schema_errors.append(f"unsupported fields: {sorted(extra)}")
    if raw.get("item_id") != item["item_id"]:
        schema_errors.append(f"item_id mismatch: {raw.get('item_id')!r} != {item['item_id']!r}")
    status = raw.get("status")
    if status not in MODEL_STATUSES:
        schema_errors.append(f"invalid status: {status!r}")
    subjects = raw.get("subjects")
    if not isinstance(subjects, list):
        schema_errors.append("subjects must be a list")
        subjects = []
    prompt = nfc(item["original_prompt"])
    seen: set[str] = set()
    out_subjects: list[dict[str, Any]] = []
    for i, sub in enumerate(subjects):
        if not isinstance(sub, dict):
            schema_errors.append(f"subjects[{i}] is not an object")
            continue
        if extra := set(sub) - _SUBJECT_KEYS:
            schema_errors.append(f"subjects[{i}] unsupported fields: {sorted(extra)}")
        sid = sub.get("subject_id")
        if not isinstance(sid, str) or sid not in all_ids:
            schema_errors.append(f"subjects[{i}] unknown subject_id: {sid!r}")
            continue
        if sid not in allowed_ids:
            schema_errors.append(
                f"subjects[{i}] {sid} is not applicable to language {item['prompt_language']!r}"
            )
            continue
        if sid in seen:
            schema_errors.append(f"subjects[{i}] duplicate subject_id: {sid}")
            continue
        seen.add(sid)
        ev = sub.get("evidence")
        if not isinstance(ev, list) or not ev:
            schema_errors.append(f"subjects[{i}] {sid}: evidence must be a non-empty list")
            continue
        used: list[tuple[int, int]] = []
        spans: list[dict[str, Any]] = []
        for j, e in enumerate(ev):
            if not isinstance(e, dict) or set(e) - _EVIDENCE_KEYS:
                schema_errors.append(
                    f"subjects[{i}].evidence[{j}] must be an object with only 'text'"
                )
                continue
            text = e.get("text")
            if not isinstance(text, str) or not text.strip():
                schema_errors.append(f"subjects[{i}].evidence[{j}] text must be a non-empty string")
                continue
            t = nfc(text)
            start, end, n = _locate(prompt, t, used)
            if n == 0:
                evidence_errors.append(
                    f"{sid}: evidence text not found verbatim in the prompt: {text!r}"
                )
                continue
            used.append((start, end))
            spans.append({"text": t, "start": start, "end": end, "occurrences_in_prompt": n})
        out_subjects.append({"subject_id": sid, "evidence": spans})
    if status == "classified" and not out_subjects and not (schema_errors or evidence_errors):
        schema_errors.append("status 'classified' requires at least one subject")
    if status == "none" and subjects:
        schema_errors.append("status 'none' requires an empty subjects list")
    if schema_errors:
        return Validated(False, "invalid_schema", tuple([*schema_errors, *evidence_errors]))
    if evidence_errors:
        return Validated(False, "invalid_evidence", tuple(evidence_errors))
    record = {
        "item_id": item["item_id"],
        "status": status,
        "subjects": sorted(out_subjects, key=lambda s: s["subject_id"]),
        "taxonomy_version": taxonomy_version,
        "taxonomy_sha256": taxonomy_sha256,
        "protocol_version": PROTOCOL_VERSION,
        "output_schema_version": OUTPUT_SCHEMA_VERSION,
    }
    return Validated(True, None, (), record)


def subject_set(record: dict[str, Any] | None) -> frozenset[str] | None:
    """Subject-ID set of a validated record, or ``None`` when the output is not a valid classification."""
    if record is None or record.get("status") not in MODEL_STATUSES:
        return None
    return frozenset(s["subject_id"] for s in record["subjects"])


def output_schema() -> dict[str, Any]:
    """JSON Schema (draft 2020-12) of the model output line and of the validated record."""
    return {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        "$id": f"urn:buildarticle:{OUTPUT_SCHEMA_VERSION}",
        "title": "Source-only classification output",
        "offset_convention": "Unicode code points of the NFC-normalized prompt; start inclusive, end exclusive; prompt[start:end] == text. Offsets are derived by the orchestrator, not asserted by the model.",
        "$defs": {
            "model_output_line": {
                "description": "One JSON object per input item, as returned by the classifier.",
                "type": "object",
                "additionalProperties": False,
                "required": ["item_id", "status", "subjects"],
                "properties": {
                    "item_id": {"type": "string"},
                    "status": {"enum": list(MODEL_STATUSES)},
                    "subjects": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "additionalProperties": False,
                            "required": ["subject_id", "evidence"],
                            "properties": {
                                "subject_id": {"type": "string"},
                                "evidence": {
                                    "type": "array",
                                    "minItems": 1,
                                    "items": {
                                        "type": "object",
                                        "additionalProperties": False,
                                        "required": ["text"],
                                        "properties": {"text": {"type": "string", "minLength": 1}},
                                    },
                                },
                            },
                        },
                    },
                },
                "allOf": [
                    {
                        "if": {"properties": {"status": {"const": "none"}}},
                        "then": {"properties": {"subjects": {"maxItems": 0}}},
                    },
                    {
                        "if": {"properties": {"status": {"const": "classified"}}},
                        "then": {"properties": {"subjects": {"minItems": 1}}},
                    },
                ],
            },
            "validated_record": {
                "type": "object",
                "required": [
                    "item_id",
                    "status",
                    "subjects",
                    "taxonomy_version",
                    "taxonomy_sha256",
                    "protocol_version",
                    "output_schema_version",
                ],
                "properties": {
                    "status": {"enum": list(MODEL_STATUSES)},
                    "subjects": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "required": ["subject_id", "evidence"],
                            "properties": {
                                "subject_id": {"type": "string"},
                                "evidence": {
                                    "type": "array",
                                    "items": {
                                        "type": "object",
                                        "required": [
                                            "text",
                                            "start",
                                            "end",
                                            "occurrences_in_prompt",
                                        ],
                                    },
                                },
                            },
                        },
                    },
                },
            },
            "failure_statuses": {"enum": list(FAILURE_STATUSES)},
        },
    }


def schema_text() -> str:
    return json.dumps(output_schema(), indent=2, ensure_ascii=False, sort_keys=True) + "\n"
