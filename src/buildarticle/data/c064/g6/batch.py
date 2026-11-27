"""G6.6 batched Haiku attribution: shared instructions + one compact item per pattern.

The semantic task, constraints, state definitions, output schema and every validation rule are
those of the individual G6.3 contract (``adapters.render_haiku_task`` / ``contract``). What the
batch changes is packaging only:

* shared text (task, constraints, schema, the frozen definitions of the subjects present in the
  batch) is written once per batch in ``instructions.md``;
* each pattern is one ``input.jsonl`` line: the minimized payload with candidate subjects
  reduced to ``subject_id`` + ``correspondence_prior`` + ``detector_positions`` (their
  definitions are referenced by ID from the shared section; nothing pattern-specific is
  removed);
* the worker writes one ``output.jsonl`` line per item: ``{"item_id": ..., <ClassifierOutput>}``;
  free-text fields are requested concise (still within the contract's length limits).

Each output line is validated independently against the item's own ``AttributionInput``
(``parse_output`` + ``validate_output``); an item can never borrow another item's subjects or
positions without failing validation (cross-pattern contamination check). Pure functions; no
model call, no file I/O.
"""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from buildarticle.data.c064.g6.adapters import (
    _ASSESSABILITY_TEXT,
    _CONSTRAINTS,
    _STATE_TEXT,
    output_schema_text,
)
from buildarticle.data.c064.g6.contract import (
    INPUT_SCHEMA_VERSION,
    OUTPUT_SCHEMA_VERSION,
    ClassifierOutput,
    ContractViolation,
    assert_minimized,
    parse_output,
    validate_output,
)
from buildarticle.data.c064.g6.evidence import AttributionInput

PROMPT_VERSION = "g6.6-haiku-batch-prompt-v1"
SHARED_SUBJECT_FIELDS = (
    "name",
    "definition",
    "english_criteria",
    "spanish_criteria",
    "equivalence_status",
    "limitations",
)
ITEM_SUBJECT_FIELDS = ("subject_id", "correspondence_prior", "detector_positions")
ITEM_FIELDS = (
    "source_prompt",
    "reference_tokens",
    "error_mask",
    "incorrect_positions",
    "neighbourhoods",
)
TASK_MESSAGE = (
    "Read {d}/instructions.md and follow it exactly. Your only input is {d}/input.jsonl. "
    "Write your complete answer, one JSON object per input line, to {d}/output.jsonl in a "
    "single Write call. Do not open, search or modify any other file and do not run code. "
    "Reply with only: the output path, the number of lines written and the exact model "
    "name/ID you are running as, if you know it."
)


def item_line(item_id: str, payload: Mapping[str, Any]) -> dict[str, Any]:
    """Compact batch item from one minimized G6.3 payload (no evidence removed)."""
    assert_minimized(payload)
    if payload.get("schema") != INPUT_SCHEMA_VERSION:
        raise ValueError("payload schema is not " + INPUT_SCHEMA_VERSION)
    item: dict[str, Any] = {"item_id": item_id}
    item.update({k: payload[k] for k in ITEM_FIELDS})
    item["candidate_subjects"] = [
        {k: s[k] for k in ITEM_SUBJECT_FIELDS} for s in payload["candidate_subjects"]
    ]
    return item


def shared_definitions(payloads: Sequence[Mapping[str, Any]]) -> dict[str, dict[str, Any]]:
    out: dict[str, dict[str, Any]] = {}
    for payload in payloads:
        for s in payload["candidate_subjects"]:
            entry = {k: s[k] for k in SHARED_SUBJECT_FIELDS}
            if out.setdefault(s["subject_id"], entry) != entry:
                raise ValueError(f"inconsistent frozen definition for {s['subject_id']}")
    return dict(sorted(out.items()))


def render_instructions(payloads: Sequence[Mapping[str, Any]]) -> str:
    versions = {(p["taxonomy_version"], p["taxonomy_sha256"], p["protocol_version"]) for p in payloads}
    if len(versions) != 1:
        raise ValueError("a batch must share one taxonomy and protocol version")
    taxonomy_version, taxonomy_sha, protocol = versions.pop()
    assessability = "\n".join(f"- {k.value}: {v}" for k, v in _ASSESSABILITY_TEXT.items())
    states = "\n".join(f"- {k.value}: {v}" for k, v in _STATE_TEXT.items())
    constraints = "\n".join(f"{i}. {c}" for i, c in enumerate(_CONSTRAINTS, start=1))
    definitions = json.dumps(
        shared_definitions(payloads), indent=1, sort_keys=True, ensure_ascii=False
    )
    return f"""# G6.6 batched token-level subject attribution ({PROMPT_VERSION})

Taxonomy {taxonomy_version} (sha256 {taxonomy_sha}); attribution protocol {protocol}.

## Task
`input.jsonl` holds several INDEPENDENT items, one JSON object per line. In each item a
learner translated the Spanish `source_prompt` into English. You receive the English
reference as `reference_tokens` (fields `i`, `form`, `pos`, `morph`, `rel`, `head`), the
observed binary error mask `error_mask` (1 = token marked incorrect, 0 = marked correct),
`incorrect_positions`, the dependency `neighbourhoods` of each incorrect token, and the item's
`candidate_subjects` (derived from the source prompt only), each with its
`correspondence_prior` and `detector_positions`. The frozen definition and criteria of every
subject are in the section "Subject definitions" below, keyed by `subject_id`.
For EVERY candidate subject of EVERY item, attribute the item's observed error mask at token
level: decide the subject's assessability in that item's reference and its raw state, citing
that item's token positions. Judge each item only from its own line: never use tokens,
positions or subjects of another item.

## Assessability (one value per subject)
{assessability}

## Raw states (one value per subject)
{states}

## Evidence kind
- DIRECT: `direct_positions` are the tokens realising the construction (for an error: the
  incorrect tokens themselves).
- RELATIONAL: evidence only through the extracted dependency neighbourhood
  (`relational_positions`); for an error it must include an incorrect token.
- NONE: no evidence (only with AMBIGUOUS or UNOBSERVED).

## Scientific constraints (mandatory)
{constraints}

## Event-level diagnostics (per item)
- error_outside_taxonomy: an incorrect token reflects a phenomenon outside every candidate.
- unattributable_error: an incorrect token cannot be attributed to any subject.
- insufficient_evidence: the evidence does not allow a decision.
- possible_annotation_defect: a candidate subject seems missing or wrong; explain only in
  annotation_defect_note (null when false).
If the item has incorrect tokens and no subject is ERROR_SUPPORTED, at least one of
error_outside_taxonomy, unattributable_error or insufficient_evidence must be true. When the
item has no incorrect token, error_outside_taxonomy and unattributable_error must be false.

## Subject definitions (frozen; referenced by `subject_id`)
```json
{definitions}
```

## Output
Write exactly one JSON object per input item, one per line, in the same order, to
`output.jsonl`. Each object is `{{"item_id": <the item's item_id>, ...}}` plus the fields of the
schema below: `schema_version` must be "{OUTPUT_SCHEMA_VERSION}"; include every candidate
subject of that item exactly once, using its exact subject_id; positions are the `i` values of
that item's `reference_tokens`. Keep `correspondence` and `justification` to one concise
sentence each (at most 300 characters), citing the positions and mask values used. JSON Schema
of each object (without `item_id`):
```json
{output_schema_text()}
```
"""


@dataclass(frozen=True)
class ItemResult:
    item_id: str
    ok: bool
    code: str | None
    output: ClassifierOutput | None
    raw: str | None


def parse_lines(
    raw_lines: Sequence[str], requests: Mapping[str, AttributionInput]
) -> tuple[dict[str, ItemResult], dict[str, int]]:
    """Validate every planned item independently; unknown/duplicate lines are contamination.

    Returns per-item results (missing items are failures with code ``missing_item``) and
    structural counters.
    """
    counters = {"lines": 0, "unparsable": 0, "unknown_item": 0, "duplicate_item": 0}
    seen: dict[str, str] = {}
    for line in raw_lines:
        if not line.strip():
            continue
        counters["lines"] += 1
        try:
            obj = json.loads(line)
        except json.JSONDecodeError:
            counters["unparsable"] += 1
            continue
        if not isinstance(obj, dict) or not isinstance(obj.get("item_id"), str):
            counters["unparsable"] += 1
            continue
        item_id = obj["item_id"]
        if item_id not in requests:
            counters["unknown_item"] += 1
            continue
        if item_id in seen:
            counters["duplicate_item"] += 1  # first answer wins, never overwritten
            continue
        seen[item_id] = line
    results: dict[str, ItemResult] = {}
    for item_id, request in requests.items():
        if item_id not in seen:
            results[item_id] = ItemResult(item_id, False, "missing_item", None, None)
            continue
        obj = json.loads(seen[item_id])
        body = {k: v for k, v in obj.items() if k != "item_id"}
        try:
            output = parse_output(json.dumps(body, ensure_ascii=False))
            validate_output(request, output)
        except ContractViolation as violation:
            results[item_id] = ItemResult(item_id, False, violation.code, None, seen[item_id])
            continue
        results[item_id] = ItemResult(item_id, True, None, output, seen[item_id])
    return results, counters
