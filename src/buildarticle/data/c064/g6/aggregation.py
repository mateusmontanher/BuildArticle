"""Experimental event-subject aggregation; raw evidence is never discarded.

This is a candidate error-precedence policy, not a validated semantic classifier.
An event is one attempt regardless of how many subject observations it produces.
"""

from dataclasses import dataclass
from typing import Literal

from buildarticle.data.c064.g6.evidence import (
    AttributionInput,
    AttributionResult,
    Outcome,
    validate_result,
)
from buildarticle.data.c064.g6.policies import Observation, Policy, State, project

AGGREGATION_VERSION = "g6-event-subject-error-precedence-candidate-v1"


@dataclass(frozen=True)
class Occurrence:
    subject_id: str
    state: State
    assessable: bool
    direct_positions: tuple[int, ...] = ()
    relational_positions: tuple[int, ...] = ()
    interpretation: str = ""
    provenance: str = ""


@dataclass(frozen=True)
class EventSubject:
    event_id: str
    subject_id: str
    exposed: bool
    state: State
    assessable: bool
    occurrences: tuple[Occurrence, ...]
    has_conflicting_states: bool
    aggregation_version: str = AGGREGATION_VERSION


@dataclass(frozen=True)
class ProjectedObservation:
    event_id: str
    subject_id: str
    policy: Policy
    value: Literal[0, 1] | None
    raw: EventSubject


def aggregate(
    event_id: str,
    candidate_subjects: tuple[str, ...],
    occurrences: tuple[Occurrence, ...],
    *,
    token_count: int,
    technical_failure: bool = False,
) -> tuple[EventSubject, ...]:
    """Produce one raw observation per exposed subject or fail on technical failure.

    Supported errors take precedence; absent errors, ambiguity takes precedence over
    supported correctness. All underlying occurrences survive for alternative policies.
    """
    if technical_failure:
        raise ValueError("technical failure cannot become a semantic observation")
    if (
        not event_id
        or token_count < 0
        or any(not subject for subject in candidate_subjects)
        or len(set(candidate_subjects)) != len(candidate_subjects)
    ):
        raise ValueError("invalid event, token count, or duplicate candidate")
    candidates = set(candidate_subjects)
    if any(not x or x not in candidates for x in (o.subject_id for o in occurrences)):
        raise ValueError("occurrence subject outside candidate set")
    for occurrence in occurrences:
        if not isinstance(occurrence.state, State):
            raise ValueError("invalid semantic state")
        positions = occurrence.direct_positions + occurrence.relational_positions
        if any(p < 0 or p >= token_count for p in positions):
            raise ValueError("evidence token position outside reference")
        if occurrence.state in (State.ERROR_SUPPORTED, State.CORRECT_SUPPORTED) and (
            not occurrence.assessable or not positions or not occurrence.provenance
        ):
            raise ValueError("supported occurrence requires assessability, evidence and provenance")
    output: list[EventSubject] = []
    for subject in candidate_subjects:
        subject_occurrences = tuple(o for o in occurrences if o.subject_id == subject)
        states = {o.state for o in subject_occurrences}
        if State.ERROR_SUPPORTED in states:
            state = State.ERROR_SUPPORTED
        elif State.AMBIGUOUS in states:
            state = State.AMBIGUOUS
        elif State.CORRECT_SUPPORTED in states:
            state = State.CORRECT_SUPPORTED
        else:
            state = State.UNOBSERVED
        output.append(
            EventSubject(
                event_id,
                subject,
                True,
                state,
                any(o.assessable for o in subject_occurrences),
                subject_occurrences,
                len(states - {State.UNOBSERVED}) > 1,
            )
        )
    return tuple(output)


@dataclass(frozen=True)
class EventAttribution:
    """Raw event-level record: subject rows plus event-level flags and provenance.

    The pattern fingerprint links the event to a student-independent semantic result;
    applying one cached result to many events never merges the events themselves.
    """

    event_id: str
    pattern_fingerprint: str
    subjects: tuple[EventSubject, ...]
    competing_interpretations: tuple[str, ...]
    insufficient_evidence: bool
    outside_taxonomy: bool
    unattributable_errors: bool
    possible_annotation_defect: bool
    model_provenance: str
    protocol_version: str
    aggregation_version: str = AGGREGATION_VERSION


def occurrences_from_result(result: AttributionResult) -> tuple[Occurrence, ...]:
    """Map validated per-subject evidence to aggregation occurrences without loss."""
    if result.outcome is not Outcome.SUCCESS:
        raise ValueError("technical failure cannot become a semantic observation")
    provenance = f"{result.model_provenance}|{result.protocol_version}"
    return tuple(
        Occurrence(
            e.subject_id,
            e.state,
            e.assessable is True,
            e.direct_positions,
            e.relational_positions,
            e.interpretation,
            provenance,
        )
        for e in result.evidence
    )


def attribute_event(
    event_id: str,
    pattern_fingerprint: str,
    request: AttributionInput,
    result: AttributionResult,
) -> EventAttribution:
    """Validate a (possibly cached) pattern result and aggregate it for one event.

    Candidates are the complete source-only labels L_e, before any eligibility filter.
    A technical failure raises and must be retried or quarantined by the caller.
    """
    if not pattern_fingerprint:
        raise ValueError("pattern fingerprint required")
    if result.outcome is not Outcome.SUCCESS:
        raise ValueError("technical failure cannot become a semantic observation")
    validate_result(request, result)
    subjects = aggregate(
        event_id,
        request.candidate_subjects,
        occurrences_from_result(result),
        token_count=len(request.tokens),
    )
    return EventAttribution(
        event_id,
        pattern_fingerprint,
        subjects,
        result.competing_interpretations,
        result.insufficient_evidence,
        result.outside_taxonomy,
        result.unattributable_errors,
        result.possible_annotation_defect,
        result.model_provenance,
        result.protocol_version,
    )


def project_event(
    subjects: tuple[EventSubject, ...], policy: Policy, *, event_has_errors: bool
) -> tuple[ProjectedObservation, ...]:
    """Emit at most one observation for each event-subject-policy combination."""
    identities = [(s.event_id, s.subject_id) for s in subjects]
    if len(set(identities)) != len(identities):
        raise ValueError("duplicate event-subject observation")
    return tuple(
        ProjectedObservation(
            s.event_id,
            s.subject_id,
            policy,
            project(
                Observation(s.subject_id, s.state, s.assessable),
                policy,
                event_has_errors=event_has_errors,
            ),
            s,
        )
        for s in subjects
    )
