"""Pure projections of semantic observations; no policy is production-approved."""

from dataclasses import dataclass
from enum import StrEnum
from typing import Literal


class State(StrEnum):
    ERROR_SUPPORTED = "ERROR_SUPPORTED"
    CORRECT_SUPPORTED = "CORRECT_SUPPORTED"
    AMBIGUOUS = "AMBIGUOUS"
    UNOBSERVED = "UNOBSERVED"


class Policy(StrEnum):
    O_FULL = "O_FULL"
    O_EVAL = "O_EVAL"
    ABSTAIN = "ABSTAIN"
    PESSIMISTIC = "PESSIMISTIC"
    ABSTAIN_PARTIAL = "ABSTAIN_PARTIAL"


@dataclass(frozen=True)
class Observation:
    subject_id: str
    state: State
    assessable: bool
    evidence_positions: tuple[int, ...] = ()


def project(
    observation: Observation, policy: Policy, *, event_has_errors: bool
) -> Literal[0, 1] | None:
    """Project one semantic state; technical failures must never enter this function."""
    if not isinstance(policy, Policy) or not isinstance(observation.state, State):
        raise ValueError("invalid policy or semantic state")
    state = observation.state
    if policy is Policy.ABSTAIN_PARTIAL:
        if event_has_errors:
            return 1 if state is State.ERROR_SUPPORTED else None
        return 0 if state is State.CORRECT_SUPPORTED and observation.assessable else None
    if state is State.ERROR_SUPPORTED:
        return 1
    if state is State.CORRECT_SUPPORTED:
        return 0
    if policy is Policy.O_FULL:
        return 0
    if state is State.AMBIGUOUS and observation.assessable:
        if policy is Policy.O_EVAL:
            return 0
        if policy is Policy.PESSIMISTIC:
            return 1
    return None
