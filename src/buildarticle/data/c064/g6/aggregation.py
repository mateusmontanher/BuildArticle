"""Experimental event-subject aggregation; raw evidence is never discarded.

This is a candidate error-precedence policy, not a validated semantic classifier.
An event is one attempt regardless of how many subject observations it produces.
"""

from dataclasses import dataclass
from typing import Literal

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
