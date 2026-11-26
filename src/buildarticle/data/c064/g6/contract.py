"""G6.3 common semantic classifier contract (input payload and structured output).

Both candidate classifiers (Haiku and Jev) receive the same minimized linguistic payload
and are normalized into the same output contract, which maps losslessly onto the Phase I
``AttributionResult``. The payload is student-independent so that one inference can be
reused across every event that shares the exact semantic pattern.

Nothing here sends data anywhere. Building a payload is local; transmitting it requires
the researcher's Gate A approval recorded in the Phase II orchestration manifest.
"""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Mapping
from dataclasses import dataclass
from enum import StrEnum
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from buildarticle.data.c064.g6.evidence import (
    AttributionInput,
    AttributionResult,
    Outcome,
    SubjectEvidence,
    extract,
    validate_result,
)
from buildarticle.data.c064.g6.policies import State

INPUT_SCHEMA_VERSION = "g6-attribution-input-v1"
OUTPUT_SCHEMA_VERSION = "g6-attribution-output-v1"
PROTOCOL_VERSION = "g6.3-attribution-protocol-v1-PROPOSED"


class Assessability(StrEnum):
    """Subject-level correspondence between the source subject and the English reference."""

    ASSESSABLE = "ASSESSABLE"  # corresponding construction verifiably present in the reference
    PARTIAL = "PARTIAL"  # construction present but correspondence is lossy or ambiguous
    NOT_PRESERVED = "NOT_PRESERVED"  # source-language property absent from the reference
    INSUFFICIENT_EVIDENCE = "INSUFFICIENT_EVIDENCE"  # correspondence cannot be established


ASSESSABLE_FOR_SUPPORT = frozenset({Assessability.ASSESSABLE, Assessability.PARTIAL})


class EvidenceKind(StrEnum):
    DIRECT = "DIRECT"  # evidence token is itself the construction / the incorrect token
    RELATIONAL = "RELATIONAL"  # evidence via the extracted dependency neighbourhood only
    NONE = "NONE"


# --------------------------------------------------------------------------- input payload

# Fields the semantic classifier may receive. Anything else is a minimization violation.
ALLOWED_PAYLOAD_KEYS = frozenset(
    {
        "schema",
        "protocol_version",
        "taxonomy_version",
        "taxonomy_sha256",
        "task",
        "source_language",
        "reference_language",
        "exercise_format",
        "source_prompt",
        "reference_tokens",
        "error_mask",
        "incorrect_positions",
        "neighbourhoods",
        "candidate_subjects",
        "i",
        "form",
        "pos",
        "morph",
        "rel",
        "head",
        "incorrect",
        "governor",
        "dependents",
        "siblings",
        "subject_id",
        "name",
        "definition",
        "english_criteria",
        "spanish_criteria",
        "equivalence_status",
        "limitations",
        "correspondence_prior",
        "detector_positions",
    }
)

# Key-name words that must never appear in a semantic payload (student-specific, temporal,
# statistical or reserved information). Matched case-insensitively against the
# underscore-separated words of each key (whole words, so "candidate" never matches "date").
FORBIDDEN_KEY_WORDS = frozenset(
    {
        "student",
        "students",
        "user",
        "learner",
        "session",
        "time",
        "timestamp",
        "date",
        "day",
        "days",
        "history",
        "historical",
        "probability",
        "prob",
        "rank",
        "ranking",
        "s0",
        "s1",
        "multiplicity",
        "frequency",
        "count",
        "event",
        "client",
        "country",
        "countries",
        "split",
        "partition",
        "validation",
        "test",
    }
)


@dataclass(frozen=True)
class SubjectDefinition:
    """Frozen taxonomy content for one subject (C0.6.4 v2.1); never edited here."""

    subject_id: str
    name: str
    definition: str
    english_criteria: str
    spanish_criteria: str
    equivalence_status: str
    limitations: str

    def __post_init__(self) -> None:
        for name in ("subject_id", "name", "definition", "english_criteria", "spanish_criteria",
                     "equivalence_status", "limitations"):
            if not isinstance(getattr(self, name), str):
                raise TypeError(f"SubjectDefinition.{name} must be text")


def _criteria_text(criteria: Any) -> str:
    if isinstance(criteria, str):
        return criteria
    if isinstance(criteria, Mapping) and set(criteria) == {"assign_when", "do_not_assign_when"}:
        return (
            f"Assign when: {criteria['assign_when']} "
            f"Do not assign when: {criteria['do_not_assign_when']}"
        )
    raise ValueError("unexpected identification-criteria structure in the frozen taxonomy")


def load_definitions(taxonomy: Mapping[str, Any]) -> dict[str, SubjectDefinition]:
    """Render the frozen C0.6.4 v2.1 taxonomy into payload definitions (read-only)."""
    out: dict[str, SubjectDefinition] = {}
    for domain in taxonomy["domains"]:
        for s in domain["subjects"]:
            out[s["subject_id"]] = SubjectDefinition(
                s["subject_id"],
                s["name"],
                s["shared_concept_definition"],
                _criteria_text(s["english_identification_criteria"]),
                _criteria_text(s["spanish_identification_criteria"]),
                s["cross_language_equivalence_status"],
                s["remaining_limitations"],
            )
    return out


def _check_keys(node: Any, path: str = "") -> None:
    if isinstance(node, Mapping):
        for key, value in node.items():
            words = set(re.split(r"[_\W]+", str(key).lower()))
            if key not in ALLOWED_PAYLOAD_KEYS:
                raise ValueError(f"payload key not allowed: {path}{key}")
            if words & FORBIDDEN_KEY_WORDS:
                raise ValueError(f"forbidden payload key: {path}{key}")
            _check_keys(value, f"{path}{key}.")
    elif isinstance(node, (list, tuple)):
        for item in node:
            _check_keys(item, path)


def assert_minimized(payload: Mapping[str, Any]) -> None:
    """Fail closed if a payload carries any non-allowlisted or forbidden field."""
    _check_keys(payload)


def build_payload(
    request: AttributionInput,
    *,
    exercise_format: str,
    definitions: Mapping[str, SubjectDefinition],
    correspondence_priors: Mapping[str, str],
    detector_positions: Mapping[str, tuple[int, ...]],
    taxonomy_version: str,
    taxonomy_sha256: str,
) -> dict[str, Any]:
    """Minimum linguistic evidence for one exact semantic pattern; no student data."""
    neighbourhoods = extract(request.tokens, request.error_mask)
    missing = [s for s in request.candidate_subjects if s not in definitions]
    if missing:
        raise ValueError(f"candidate subjects without frozen definition: {missing}")
    payload: dict[str, Any] = {
        "schema": INPUT_SCHEMA_VERSION,
        "protocol_version": request.protocol_version,
        "taxonomy_version": taxonomy_version,
        "taxonomy_sha256": taxonomy_sha256,
        "task": "token_level_subject_attribution",
        "source_language": "es",
        "reference_language": "en",
        "exercise_format": exercise_format,
        "source_prompt": request.source_prompt,
        "reference_tokens": [
            {
                "i": t.position,
                "form": t.surface,
                "pos": t.pos,
                "morph": "|".join(f"{k}={v}" for k, v in t.morphology),
                "rel": t.relation,
                "head": t.head,
            }
            for t in request.tokens
        ],
        "error_mask": list(request.error_mask),
        "incorrect_positions": [i for i, x in enumerate(request.error_mask) if x],
        "neighbourhoods": [
            {
                "incorrect": nb.incorrect.position,
                "governor": None if nb.governor is None else nb.governor.position,
                "dependents": [d.position for d in nb.dependents],
                "siblings": [s.position for s in nb.siblings],
            }
            for nb in neighbourhoods
        ],
        "candidate_subjects": [
            {
                "subject_id": s,
                "name": definitions[s].name,
                "definition": definitions[s].definition,
                "english_criteria": definitions[s].english_criteria,
                "spanish_criteria": definitions[s].spanish_criteria,
                "equivalence_status": definitions[s].equivalence_status,
                "limitations": definitions[s].limitations,
                "correspondence_prior": correspondence_priors[s],
                "detector_positions": list(detector_positions.get(s, ())),
            }
            for s in request.candidate_subjects
        ],
    }
    assert_minimized(payload)
    return payload


def payload_fingerprint(payload: Mapping[str, Any]) -> str:
    """Model-independent semantic identity of a payload (cache key component)."""
    canonical = json.dumps(payload, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def inference_cache_key(
    payload_fp: str, *, provider: str, model: str, prompt_version: str, repeat_index: int = 0
) -> str:
    """Model-specific cache identity; repeat_index > 0 marks a deliberate repeated inference."""
    if not (payload_fp and provider and model and prompt_version) or repeat_index < 0:
        raise ValueError("incomplete inference identity")
    raw = json.dumps(
        ["g6-attribution-cache-v1", payload_fp, provider, model, prompt_version, repeat_index],
        separators=(",", ":"),
    )
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


# -------------------------------------------------------------------------- output contract

_STRICT = ConfigDict(extra="forbid", frozen=True, strict=True)


class SubjectJudgement(BaseModel):
    model_config = _STRICT
    subject_id: str = Field(min_length=1)
    assessability: Assessability
    state: State
    evidence_kind: EvidenceKind
    direct_positions: tuple[int, ...] = ()
    relational_positions: tuple[int, ...] = ()
    correspondence: str = Field(min_length=1, max_length=600)
    competing_interpretations: tuple[str, ...] = ()
    justification: str = Field(min_length=1, max_length=1200)


class EventDiagnostics(BaseModel):
    model_config = _STRICT
    error_outside_taxonomy: bool
    unattributable_error: bool
    insufficient_evidence: bool
    possible_annotation_defect: bool
    annotation_defect_note: str | None = Field(default=None, max_length=600)


class ClassifierOutput(BaseModel):
    model_config = _STRICT
    schema_version: Literal["g6-attribution-output-v1"]
    subjects: tuple[SubjectJudgement, ...]
    event: EventDiagnostics


class ContractViolation(ValueError):
    """Structured output that cannot be accepted; never converted into an observation."""

    def __init__(self, code: str, detail: str = "") -> None:
        super().__init__(f"{code}: {detail}" if detail else code)
        self.code = code


# Phrases asserting (or speculating about) the unavailable student production. Heuristic:
# it narrows, but cannot exclude, fabricated explanations; blinded review measures the rest.
_WHO = r"(?:student|learner|user|pupil|estudiante|alumn[oa]|alun[oa])"
_ACT = (
    r"(?:wrote|written|writes|write|typed|answered|answers|produced|produces|"
    r"submitted|submits|said|says|entered|enters|put|used|chose|"
    r"escribi[oó]|escreveu|digitou|respondeu|puso|usou|us[oó])"
)
_FABRICATION = re.compile(
    rf"(?:\b{_WHO}\b(?:'s)?[\s\W]+(?:\w+[\s\W]+){{0,3}}?{_ACT}\b"
    rf"|\b{_WHO}'?s?[\s\W]+(?:actual[\s\W]+)?(?:answer|response|submission|input|production)"
    rf"[\s\W]+(?:was|is|read|reads|said|says|contained|contains)\b"
    r"(?![\s\W]+(?:not|never|unavailable|unknown|unobserved|absent|missing)\b)"
    r"|\bmust have (?:written|typed|entered|produced)\b"
    r"|\binstead of writing\b"
    r"|\bthe (?:student|learner) probably\b)",
    re.IGNORECASE,
)


# v2 (G6.3 development refinement, protocol v3.1): a match is exempt when the same clause,
# shortly before it, negates or questions the knowledge of the production ("does not identify
# what the learner actually wrote", "not whether the learner produced it"). v1 rejected these
# explicit statements of unobservability as fabrications (6/35 development outputs, all false
# positives). The match itself is never exempt: "the student did not write X" is still caught.
FABRICATION_FILTER_VERSION = "g6-fabrication-filter-v2-negation-context"
_NEGATED_CONTEXT = re.compile(
    r"(?:\b(?:not|never|cannot|unknown|whether|without)\b|n't\b)[^.;:!?]{0,60}$", re.IGNORECASE
)


def fabricated_submission(text: str) -> bool:
    for match in _FABRICATION.finditer(text):
        before = text[max(0, match.start() - 80):match.start()]
        if not _NEGATED_CONTEXT.search(before):
            return True
    return False


def parse_output(raw: str | bytes) -> ClassifierOutput:
    try:
        return ClassifierOutput.model_validate_json(raw)
    except ValidationError as error:
        raise ContractViolation("invalid_schema", str(error.errors()[:3])) from None


def validate_output(request: AttributionInput, output: ClassifierOutput) -> None:
    """Contract rules beyond the JSON schema. Raises ContractViolation with a stable code."""
    n = len(request.tokens)
    mask = request.error_mask
    has_errors = any(mask)
    ids = [s.subject_id for s in output.subjects]
    if len(ids) != len(set(ids)):
        raise ContractViolation("duplicate_subject")
    if set(ids) - set(request.candidate_subjects):
        raise ContractViolation("invalid_subject_id", ",".join(sorted(set(ids) - set(request.candidate_subjects))))
    if set(request.candidate_subjects) - set(ids):
        raise ContractViolation("missing_subject", ",".join(sorted(set(request.candidate_subjects) - set(ids))))
    for s in output.subjects:
        positions = s.direct_positions + s.relational_positions
        if any(p < 0 or p >= n for p in positions):
            raise ContractViolation("invalid_token_reference", s.subject_id)
        if len(set(s.direct_positions)) != len(s.direct_positions) or len(
            set(s.relational_positions)
        ) != len(s.relational_positions):
            raise ContractViolation("duplicate_token_reference", s.subject_id)
        supported = s.state in (State.ERROR_SUPPORTED, State.CORRECT_SUPPORTED)
        if supported and s.assessability not in ASSESSABLE_FOR_SUPPORT:
            raise ContractViolation("supported_state_not_assessable", s.subject_id)
        if supported and not positions:
            raise ContractViolation("supported_state_without_evidence", s.subject_id)
        if supported and s.evidence_kind is EvidenceKind.NONE:
            raise ContractViolation("supported_state_without_evidence_kind", s.subject_id)
        if s.evidence_kind is EvidenceKind.DIRECT and not s.direct_positions:
            raise ContractViolation("direct_kind_without_direct_positions", s.subject_id)
        if s.state is State.ERROR_SUPPORTED:
            if not has_errors:
                raise ContractViolation("error_in_fully_correct_event", s.subject_id)
            if any(mask[p] != 1 for p in s.direct_positions):
                raise ContractViolation("error_evidence_on_correct_token", s.subject_id)
            if not s.direct_positions and not any(mask[p] for p in s.relational_positions):
                # relational-only error evidence must still touch an incorrect token
                raise ContractViolation("error_evidence_not_linked_to_incorrect_token", s.subject_id)
        if s.state is State.CORRECT_SUPPORTED and any(mask[p] != 0 for p in positions):
            # correctness may not rest on any incorrect token, directly or relationally
            raise ContractViolation("correct_evidence_on_incorrect_token", s.subject_id)
        texts = (s.justification, s.correspondence, *s.competing_interpretations)
        if any(fabricated_submission(t) for t in texts):
            raise ContractViolation("fabricated_submission", s.subject_id)
    event = output.event
    if not has_errors and (event.unattributable_error or event.error_outside_taxonomy):
        raise ContractViolation("error_flag_in_fully_correct_event")
    any_error = any(s.state is State.ERROR_SUPPORTED for s in output.subjects)
    if has_errors and not any_error and not (
        event.unattributable_error or event.error_outside_taxonomy or event.insufficient_evidence
    ):
        raise ContractViolation("unexplained_error_without_attribution")
    if event.possible_annotation_defect != (event.annotation_defect_note is not None):
        raise ContractViolation("annotation_defect_note_mismatch")
    if event.annotation_defect_note and fabricated_submission(event.annotation_defect_note):
        raise ContractViolation("fabricated_submission", "event")


def to_attribution_result(
    request: AttributionInput, output: ClassifierOutput, *, model_provenance: str
) -> AttributionResult:
    """Lossless mapping onto the Phase I raw record; validated by both rule sets."""
    validate_output(request, output)
    competing = tuple(
        f"{s.subject_id}: {c}" for s in output.subjects for c in s.competing_interpretations
    )
    result = AttributionResult(
        outcome=Outcome.SUCCESS,
        evidence=tuple(
            SubjectEvidence(
                subject_id=s.subject_id,
                direct_positions=s.direct_positions,
                relational_positions=s.relational_positions,
                assessable=s.assessability in ASSESSABLE_FOR_SUPPORT,
                interpretation=json.dumps(
                    {
                        "assessability": s.assessability.value,
                        "evidence_kind": s.evidence_kind.value,
                        "correspondence": s.correspondence,
                        "justification": s.justification,
                    },
                    ensure_ascii=False,
                    sort_keys=True,
                ),
                state=s.state,
            )
            for s in output.subjects
        ),
        competing_interpretations=competing,
        insufficient_evidence=output.event.insufficient_evidence,
        outside_taxonomy=output.event.error_outside_taxonomy,
        unattributable_errors=output.event.unattributable_error,
        possible_annotation_defect=output.event.possible_annotation_defect,
        model_provenance=model_provenance,
        protocol_version=request.protocol_version,
    )
    validate_result(request, result)
    return result


def technical_failure(
    request: AttributionInput, *, model_provenance: str, code: str
) -> AttributionResult:
    """A failure record: carries no linguistic content and never becomes an outcome."""
    return AttributionResult(
        outcome=Outcome.TECHNICAL_FAILURE,
        evidence=(),
        competing_interpretations=(),
        insufficient_evidence=False,
        outside_taxonomy=False,
        unattributable_errors=False,
        possible_annotation_defect=False,
        model_provenance=model_provenance,
        protocol_version=request.protocol_version,
        failure_detail=code,
    )
