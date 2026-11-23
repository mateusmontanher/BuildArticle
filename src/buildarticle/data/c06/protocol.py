"""C0.6 direct-LLM pedagogical labeling protocol (Haiku workers, Sonnet supervisor).

Independent of the Jev V1-V4 pipelines: nothing here calls Jev, spaCy or any paid API. Workers read
a frozen instruction file, a frozen taxonomy view and a shard of canonical items, and write one JSON
object per item. This module owns the schema, the validator and the rendering of worker inputs.
"""

import hashlib
import json
import re
import unicodedata
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

from buildarticle.data.c052 import protocol as c052p
from buildarticle.data.c052.taxonomy import TAXONOMY_VERSION, Taxonomy
from buildarticle.data.c053 import linguistics as lg

PROTOCOL_VERSION = "c0.6-haiku-direct-v1"
PROTOCOL_V2 = "c0.6-haiku-direct-v2"
SCHEMA_VERSION = "c06-output-schema-v1"
# Version-specific output constraints (same schema; v2 adds a salience cap and drops weak tags).
RULES: dict[str, dict[str, Any]] = {
    PROTOCOL_VERSION: {"max_tags": None, "strengths": ("strong", "moderate", "weak")},
    PROTOCOL_V2: {"max_tags": 5, "strengths": ("strong", "moderate")},
}
STATUSES = (
    "classified",
    "ambiguous_requires_review",
    "out_of_taxonomy",
    "insufficient_source_evidence",
)
STRENGTHS = ("strong", "moderate", "weak")
ROLES = ("source_prompt", "target_reference")
PROVENANCES = ("haiku_primary", "haiku_independent_review", "sonnet_adjudication", "human_gold")
# human_gold must never be written by this code: no independent human annotation exists.
WRITABLE_PROVENANCES = ("haiku_primary", "haiku_independent_review", "sonnet_adjudication")
Status = Literal[
    "classified", "ambiguous_requires_review", "out_of_taxonomy", "insufficient_source_evidence"
]


# ---------------------------------------------------------------------------------- worker input


def worker_item(item_id: str, payload: str, dataset: str) -> dict[str, Any]:
    """Evidence the worker may see. Never labels, outcomes, student data or spaCy output."""
    item = json.loads(payload)
    state = c052p.evidence_state(payload, dataset)  # type: ignore[arg-type]  # same eligibility
    task = state["task"]
    reference: dict[str, Any]
    if dataset == "slam":
        reference = {
            "form": "ordered_words_joined",
            "text": " ".join(item["reference_material_normalized"]),
        }
    else:
        translations = item["reference_material_normalized"]
        _, designated = lg.designated_reference(translations)
        reference = {
            "form": "one_designated_accepted_translation",
            "text": designated,
            "accepted_translation_count": len(translations),
        }
    return {
        "item_id": item_id,
        "source_language": task["source_language"],
        "target_language": task["target_language"],
        "exercise_type": item["exercise_type"],
        "learner_activity": task["learner_activity"],
        "prompt": state["prompt"],
        "target_reference": reference,
    }


def render_taxonomy(taxonomy: Taxonomy) -> str:
    """Compact worker-facing view of the frozen catalog (definitions come from the JSON itself)."""
    out = [
        f"# Frozen taxonomy `{taxonomy.taxonomy_version}` ({len(taxonomy.domains)} domains, "
        f"{len(taxonomy.subdomains)} subdomains)",
        "",
        f"Scope note: {taxonomy.scope_note}",
        "",
        "Labels you may assign are the **subdomain IDs** only (`domain.subdomain`).",
        "",
    ]
    for domain in taxonomy.domains:
        out += [f"## Domain `{domain.domain_id}` — {domain.name}", domain.definition, ""]
        for s in domain.subdomains:
            out += [
                f"### `{s.subject_id}` — {s.name}",
                f"- Definition: {s.definition}",
                f"- Language scope: {s.linguistic_scope}",
                f"- Applies when: {' '.join(s.inclusion_rules)}",
                f"- Does NOT apply when: {' '.join(s.exclusion_rules)}",
                f"- Positive examples: {' | '.join(s.positive_examples)}",
                f"- Negative examples: {' | '.join(s.negative_examples)}",
                "",
            ]
    return "\n".join(out)


# ---------------------------------------------------------------------------------- validation


@dataclass(frozen=True)
class Validated:
    ok: bool
    errors: tuple[str, ...]
    record: dict[str, Any] | None  # normalised record when ok


def _norm(text: str) -> str:
    folded = unicodedata.normalize("NFC", text).casefold()
    return re.sub(r"\s+", " ", folded).strip()


def evidence_present(evidence: str, item: dict[str, Any], role: str) -> bool:
    """Evidence must be a verbatim (case/space-insensitive) substring of the stated role."""
    haystacks = {
        "source_prompt": item["prompt"],
        "target_reference": item["target_reference"]["text"],
    }
    target = _norm(evidence)
    if not target:
        return False
    roles = ROLES if role == "both" else (role,)
    return any(target in _norm(haystacks[r]) for r in roles if r in haystacks)


def validate_record(
    raw: Any,
    item: dict[str, Any],
    subject_ids: frozenset[str],
    protocol_version: str = PROTOCOL_VERSION,
) -> Validated:
    """Validate one worker object against the schema and the exact item evidence."""
    rules = RULES[protocol_version]
    errors: list[str] = []
    if not isinstance(raw, dict):
        return Validated(False, ("record is not a JSON object",), None)
    allowed = {
        "item_id",
        "classification_status",
        "all_tags",
        "candidate_subject_ids",
        "uncertainties",
        "out_of_taxonomy_candidate",
        "notes",
    }
    if extra := set(raw) - allowed:
        errors.append(f"unknown fields: {sorted(extra)}")
    if raw.get("item_id") != item["item_id"]:
        errors.append(f"item_id mismatch: {raw.get('item_id')!r} != {item['item_id']!r}")
    status = raw.get("classification_status")
    if status not in STATUSES:
        errors.append(f"invalid classification_status: {status!r}")
    tags = raw.get("all_tags")
    if not isinstance(tags, list):
        errors.append("all_tags must be a list")
        tags = []
    seen: set[str] = set()
    for i, tag in enumerate(tags):
        if not isinstance(tag, dict):
            errors.append(f"all_tags[{i}] is not an object")
            continue
        if extra_tag := set(tag) - {
            "subject_id",
            "evidence_role",
            "evidence_text",
            "pedagogical_justification",
            "evidence_strength",
        }:
            errors.append(f"all_tags[{i}] unknown fields: {sorted(extra_tag)}")
        sid = tag.get("subject_id")
        if sid not in subject_ids:
            errors.append(f"all_tags[{i}] unknown subject_id: {sid!r}")
        elif sid in seen:
            errors.append(f"all_tags[{i}] duplicate subject_id: {sid}")
        else:
            seen.add(sid)
        role = tag.get("evidence_role")
        if role not in (*ROLES, "both"):
            errors.append(f"all_tags[{i}] invalid evidence_role: {role!r}")
        text = tag.get("evidence_text")
        if not isinstance(text, str) or not text.strip():
            errors.append(f"all_tags[{i}] missing evidence_text")
        elif role in (*ROLES, "both") and not evidence_present(text, item, role):
            errors.append(f"all_tags[{i}] evidence_text not found in {role}: {text!r}")
        if tag.get("evidence_strength") not in rules["strengths"]:
            errors.append(f"all_tags[{i}] invalid evidence_strength for {protocol_version}")
        just = tag.get("pedagogical_justification")
        if not isinstance(just, str) or len(just.strip()) < 10:
            errors.append(f"all_tags[{i}] missing pedagogical_justification")
    candidates = raw.get("candidate_subject_ids", [])
    if not isinstance(candidates, list) or any(c not in subject_ids for c in candidates):
        errors.append("candidate_subject_ids must be a list of valid subject IDs")
    uncertainties = raw.get("uncertainties", [])
    if not isinstance(uncertainties, list) or not all(isinstance(u, str) for u in uncertainties):
        errors.append("uncertainties must be a list of strings")
    oot = raw.get("out_of_taxonomy_candidate")
    if oot is not None and not (
        isinstance(oot, dict)
        and isinstance(oot.get("name"), str)
        and isinstance(oot.get("description"), str)
        and set(oot) <= {"name", "description"}
    ):
        errors.append("out_of_taxonomy_candidate must be null or {name, description}")
    if rules["max_tags"] is not None and len(tags) > rules["max_tags"]:
        errors.append(f"more than {rules['max_tags']} tags for {protocol_version}")
    # status <-> content coherence
    if status == "classified" and not tags:
        errors.append("classified requires at least one tag")
    if status in STATUSES[1:] and tags:
        errors.append(f"{status} must have empty all_tags")
    if status == "ambiguous_requires_review" and not uncertainties:
        errors.append("ambiguous_requires_review requires uncertainties")
    if status == "out_of_taxonomy" and not oot:
        errors.append("out_of_taxonomy requires out_of_taxonomy_candidate")
    if status == "classified" and oot is not None:
        errors.append("classified must not carry out_of_taxonomy_candidate")
    if errors:
        return Validated(False, tuple(errors), None)
    record = {
        "item_id": raw["item_id"],
        "classification_status": status,
        "all_tags": tags,
        "candidate_subject_ids": list(candidates),
        "uncertainties": list(uncertainties),
        "out_of_taxonomy_candidate": oot,
        "notes": raw.get("notes") if isinstance(raw.get("notes"), str) else None,
    }
    return Validated(True, (), record)


def load_taxonomy(path: Path) -> Taxonomy:
    taxonomy = Taxonomy.read(path)
    if taxonomy.taxonomy_version != TAXONOMY_VERSION:
        raise ValueError("unexpected taxonomy version")
    return taxonomy


def file_sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()
