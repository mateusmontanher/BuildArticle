"""Synthetic-compatible evidence and classifier-independent attribution contracts.

Positions are zero-based; head is None for the single root. Invalid graphs are
rejected, not repaired. This representation awaits mapping to the audited source.
"""

from dataclasses import dataclass
from enum import StrEnum
from typing import Protocol

from buildarticle.data.c064.g6.policies import State


@dataclass(frozen=True)
class Token:
    position: int
    surface: str
    pos: str | None
    morphology: tuple[tuple[str, str], ...]
    relation: str | None
    head: int | None


@dataclass(frozen=True)
class Neighborhood:
    incorrect: Token
    governor: Token | None
    dependents: tuple[Token, ...]
    siblings: tuple[Token, ...]


def extract(tokens: tuple[Token, ...], mask: tuple[int, ...]) -> tuple[Neighborhood, ...]:
    """Extract direct neighborhoods after validating a single connected dependency tree."""
    n = len(tokens)
    if not n or len(mask) != n or any(x not in (0, 1) for x in mask):
        raise ValueError("invalid token sequence or mask")
    if any(t.position != i for i, t in enumerate(tokens)):
        raise ValueError("positions must be contiguous and ordered")
    if sum(t.head is None for t in tokens) != 1:
        raise ValueError("expected exactly one root")
    for token in tokens:
        seen: set[int] = set()
        cursor: int | None = token.position
        while cursor is not None:
            if cursor < 0 or cursor >= n or cursor in seen:
                raise ValueError("invalid head or dependency cycle")
            seen.add(cursor)
            cursor = tokens[cursor].head
    result = []
    for token, error in zip(tokens, mask, strict=True):
        if error:
            result.append(
                Neighborhood(
                    incorrect=token,
                    governor=tokens[token.head] if token.head is not None else None,
                    dependents=tuple(t for t in tokens if t.head == token.position),
                    siblings=tuple(
                        t
                        for t in tokens
                        if token.head is not None
                        and t.head == token.head
                        and t.position != token.position
                    ),
                )
            )
    return tuple(result)


class Outcome(StrEnum):
    SUCCESS = "SUCCESS"
    TECHNICAL_FAILURE = "TECHNICAL_FAILURE"


@dataclass(frozen=True)
class AttributionInput:
    tokens: tuple[Token, ...]
    error_mask: tuple[int, ...]
    source_prompt: str
    candidate_subjects: tuple[str, ...]
    alignment_evidence: str | None
    protocol_version: str


@dataclass(frozen=True)
class SubjectEvidence:
    subject_id: str
    direct_positions: tuple[int, ...]
    relational_positions: tuple[int, ...]
    assessable: bool | None
    interpretation: str
    state: State


@dataclass(frozen=True)
class AttributionResult:
    outcome: Outcome
    evidence: tuple[SubjectEvidence, ...]
    competing_interpretations: tuple[str, ...]
    insufficient_evidence: bool
    outside_taxonomy: bool
    unattributable_errors: bool
    possible_annotation_defect: bool
    model_provenance: str
    protocol_version: str
    failure_detail: str | None = None

    def __post_init__(self) -> None:
        if self.outcome is Outcome.TECHNICAL_FAILURE and self.evidence:
            raise ValueError("technical failure cannot carry semantic outcomes")
        if self.outcome is Outcome.TECHNICAL_FAILURE and (
            self.competing_interpretations
            or self.insufficient_evidence
            or self.outside_taxonomy
            or self.unattributable_errors
            or self.possible_annotation_defect
        ):
            raise ValueError("technical failure cannot carry semantic conclusions")
        if (self.outcome is Outcome.TECHNICAL_FAILURE) != (self.failure_detail is not None):
            raise ValueError("failure detail must accompany technical failure only")


class Attributor(Protocol):
    def attribute(self, request: AttributionInput) -> AttributionResult: ...


def validate_result(request: AttributionInput, result: AttributionResult) -> None:
    """Validate semantic references without turning failures into observations."""
    if request.protocol_version != result.protocol_version:
        raise ValueError("protocol version mismatch")
    n = len(request.tokens)
    candidates = set(request.candidate_subjects)
    if len(candidates) != len(request.candidate_subjects) or any(not c for c in candidates):
        raise ValueError("invalid candidate set")
    if len(request.error_mask) != n or any(x not in (0, 1) for x in request.error_mask):
        raise ValueError("invalid error mask")
    if result.outcome is Outcome.SUCCESS:
        extract(request.tokens, request.error_mask)
    for evidence in result.evidence:
        if evidence.subject_id not in candidates:
            raise ValueError("subject outside candidate set")
        if any(p < 0 or p >= n for p in evidence.direct_positions + evidence.relational_positions):
            raise ValueError("evidence position outside reference")
        if evidence.state in (State.ERROR_SUPPORTED, State.CORRECT_SUPPORTED) and (
            evidence.assessable is not True
            or not (evidence.direct_positions or evidence.relational_positions)
        ):
            raise ValueError("supported state requires assessability and evidence")
        if evidence.state is State.ERROR_SUPPORTED and any(
            request.error_mask[p] != 1 for p in evidence.direct_positions
        ):
            raise ValueError("direct error evidence must identify an incorrect token")
        if evidence.state is State.CORRECT_SUPPORTED and any(
            request.error_mask[p] != 0 for p in evidence.direct_positions
        ):
            raise ValueError("direct correctness evidence must identify a correct token")


@dataclass(frozen=True)
class HistoricalProbability:
    position: int
    correct_count: int
    incorrect_count: int
    probability_correct: float
    representation: str
    normalization_version: str
    temporal_provenance: str

    def __post_init__(self) -> None:
        if self.position < 0 or self.correct_count < 0 or self.incorrect_count < 0:
            raise ValueError("invalid position or support")
        if self.representation not in ("S0", "S1"):
            raise ValueError("unsupported ranking representation")
        if not self.normalization_version or not self.temporal_provenance:
            raise ValueError("normalization and temporal provenance required")
        expected = (self.correct_count + 1) / (self.correct_count + self.incorrect_count + 2)
        if abs(self.probability_correct - expected) > 1e-12:
            raise ValueError("probability inconsistent with common beta prior")


@dataclass(frozen=True)
class ReconciliationEvidence:
    """Local inputs kept separate; no formula or final label is implied."""

    semantic_result: AttributionResult
    history: tuple[HistoricalProbability, ...]
    experimental_estimate: float | None = None
    estimate_method: str | None = None

    def __post_init__(self) -> None:
        if self.semantic_result.outcome is Outcome.TECHNICAL_FAILURE:
            raise ValueError("technical failure is not reconcilable evidence")
        if (self.experimental_estimate is None) != (self.estimate_method is None):
            raise ValueError("experimental estimate and method must appear together")
        if self.experimental_estimate is not None and not 0 <= self.experimental_estimate <= 1:
            raise ValueError("experimental estimate must be a probability")


class Reconciler(Protocol):
    """Local only: historical probabilities cannot overwrite direct evidence."""

    def reconcile(
        self, semantic_result: AttributionResult, history: tuple[HistoricalProbability, ...]
    ) -> ReconciliationEvidence: ...
