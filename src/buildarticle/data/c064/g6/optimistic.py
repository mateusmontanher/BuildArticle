"""G6.6 hybrid attribution policy: optimistic deterministic correctness for fully correct events.

Researcher decision (G6.6 micropilot, 2026-11-27): when every observed token-error label of an
event is 0, every candidate subject receives the binary supervised outcome ``y = 0`` without any
external classifier. The researcher states that a correct exercise does not demonstrate mastery
of every subject; it is an operational WEAK-SUPERVISION label whose predictive usefulness is
evaluated later, during calibration/validation of P.

Semantic integrity rules implemented here:

* The projected binary outcome is kept apart from the raw semantic evidence. A deterministic
  ``y = 0`` is never represented as ``CORRECT_SUPPORTED``, as human adjudication, as verified
  mastery or as cross-language competence: its ``label_source`` is
  ``OPTIMISTIC_DETERMINISTIC_CORRECT`` and the raw semantic context (correspondence prior,
  local detector, any historical classifier/adjudicator state) is carried unchanged, with
  explicit caveats (``NOT_PRESERVED``, ``UNOBSERVED``, ``AMBIGUOUS``, partial assessability).
* Events with at least one incorrect token keep semantic attribution under ABSTAIN: only
  ``ERROR_SUPPORTED`` -> 1 and ``CORRECT_SUPPORTED`` -> 0; everything else abstains. Non-error
  subjects of an erroneous event are never made correct by default.
* Missing, non-binary or empty token labels are structurally invalid: the event is quarantined
  and nothing is inferred from it.
* Events without candidate subjects are preserved as routes but yield no subject observation.

Pure functions only: no I/O, no model call, no access to reserved outcomes.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping, Sequence
from dataclasses import asdict, dataclass
from enum import StrEnum
from typing import Literal

from buildarticle.data.c064.g6.policies import Observation, Policy, State, project

POLICY_VERSION = "g6.6-hybrid-attribution-v1-optimistic-correct"


class Route(StrEnum):
    FULLY_CORRECT_DETERMINISTIC = "FULLY_CORRECT_DETERMINISTIC"
    ERROR_SEMANTIC = "ERROR_SEMANTIC"
    NO_CANDIDATES = "NO_CANDIDATES"
    QUARANTINED_INVALID_LABELS = "QUARANTINED_INVALID_LABELS"


class LabelSource(StrEnum):
    OPTIMISTIC_DETERMINISTIC_CORRECT = "OPTIMISTIC_DETERMINISTIC_CORRECT"
    SEMANTIC_ABSTAIN_PROJECTION = "SEMANTIC_ABSTAIN_PROJECTION"


class Caveat(StrEnum):
    """Why an optimistic y=0 is weaker than a semantic CORRECT_SUPPORTED (kept, not hidden)."""

    PRIOR_NOT_PRESERVED = "PRIOR_NOT_PRESERVED"  # known cross-language non-preservation
    PRIOR_PARTIAL = "PRIOR_PARTIAL"  # lossy correspondence documented in the taxonomy
    CONSTRUCTION_NOT_DETECTED = "CONSTRUCTION_NOT_DETECTED"  # local detector found nothing
    RAW_NOT_PRESERVED = "RAW_NOT_PRESERVED"
    RAW_PARTIAL = "RAW_PARTIAL"
    RAW_INSUFFICIENT_EVIDENCE = "RAW_INSUFFICIENT_EVIDENCE"
    RAW_UNOBSERVED = "RAW_UNOBSERVED"
    RAW_AMBIGUOUS = "RAW_AMBIGUOUS"


@dataclass(frozen=True)
class SemanticContext:
    """Raw semantic metadata of one (pattern, subject); never overwritten by the projection."""

    correspondence_prior: str | None = None  # e.g. "NOT_PRESERVED: ser/estar ..."
    detector_found: bool | None = None
    raw_state: str | None = None  # historical classifier/adjudicator state, if any
    raw_assessability: str | None = None
    raw_source: str | None = None  # provenance of raw_state (e.g. "adjudicator:gpt")


@dataclass(frozen=True)
class SupervisedLabel:
    subject_id: str
    y: Literal[0, 1] | None
    label_source: LabelSource
    policy_version: str
    semantic: SemanticContext
    caveats: tuple[Caveat, ...] = ()


def route_event(labels: Sequence[object], candidate_subjects: Sequence[str]) -> Route:
    """Route one event from its observed token labels (structural check first)."""
    if len(labels) == 0:
        return Route.QUARANTINED_INVALID_LABELS
    for value in labels:
        # bool is an int subclass and None/float/str are not labels: all invalid.
        if type(value) is not int or value not in (0, 1):
            return Route.QUARANTINED_INVALID_LABELS
    if not candidate_subjects:
        return Route.NO_CANDIDATES
    if any(labels):
        return Route.ERROR_SEMANTIC
    return Route.FULLY_CORRECT_DETERMINISTIC


def _prior_kind(prior: str | None) -> str | None:
    return None if prior is None else prior.split(":", 1)[0].strip()


def caveats(context: SemanticContext) -> tuple[Caveat, ...]:
    found: list[Caveat] = []
    prior = _prior_kind(context.correspondence_prior)
    if prior == "NOT_PRESERVED":
        found.append(Caveat.PRIOR_NOT_PRESERVED)
    elif prior == "PARTIAL_CANDIDATE":
        found.append(Caveat.PRIOR_PARTIAL)
    if context.detector_found is False:
        found.append(Caveat.CONSTRUCTION_NOT_DETECTED)
    raw_assess = {
        "NOT_PRESERVED": Caveat.RAW_NOT_PRESERVED,
        "PARTIAL": Caveat.RAW_PARTIAL,
        "INSUFFICIENT_EVIDENCE": Caveat.RAW_INSUFFICIENT_EVIDENCE,
    }
    if context.raw_assessability in raw_assess:
        found.append(raw_assess[context.raw_assessability])
    if context.raw_state == State.UNOBSERVED.value:
        found.append(Caveat.RAW_UNOBSERVED)
    elif context.raw_state == State.AMBIGUOUS.value:
        found.append(Caveat.RAW_AMBIGUOUS)
    return tuple(found)


def optimistic_correct_labels(
    labels: Sequence[object],
    candidate_subjects: Sequence[str],
    semantic: Mapping[str, SemanticContext] | None = None,
) -> tuple[SupervisedLabel, ...]:
    """y=0 for every candidate of a fully correct event; refuses any other route."""
    route = route_event(labels, candidate_subjects)
    if route is not Route.FULLY_CORRECT_DETERMINISTIC:
        raise ValueError(f"optimistic correctness only applies to fully correct events ({route})")
    if len(set(candidate_subjects)) != len(candidate_subjects):
        raise ValueError("duplicate candidate subject")
    semantic = semantic or {}
    out = []
    for sid in candidate_subjects:
        context = semantic.get(sid, SemanticContext())
        out.append(
            SupervisedLabel(
                sid,
                0,
                LabelSource.OPTIMISTIC_DETERMINISTIC_CORRECT,
                POLICY_VERSION,
                context,
                caveats(context),
            )
        )
    return tuple(out)


def semantic_abstain_labels(
    labels: Sequence[object],
    candidate_subjects: Sequence[str],
    judgements: Mapping[str, tuple[str, str]],
) -> tuple[SupervisedLabel, ...]:
    """ABSTAIN projection of semantic (state, assessability) judgements for an erroneous event.

    Every candidate must have a judgement; technical failures must be excluded upstream.
    """
    route = route_event(labels, candidate_subjects)
    if route is not Route.ERROR_SEMANTIC:
        raise ValueError(f"semantic attribution route expected, got {route}")
    if set(judgements) != set(candidate_subjects):
        raise ValueError("judgements must cover exactly the candidate subjects")
    out = []
    for sid in candidate_subjects:
        state, assessability = judgements[sid]
        observation = Observation(sid, State(state), assessability in ("ASSESSABLE", "PARTIAL"))
        y = project(observation, Policy.ABSTAIN, event_has_errors=True)
        context = SemanticContext(raw_state=state, raw_assessability=assessability)
        out.append(
            SupervisedLabel(
                sid, y, LabelSource.SEMANTIC_ABSTAIN_PROJECTION, POLICY_VERSION, context
            )
        )
    return tuple(out)


def labels_fingerprint(labels: Sequence[SupervisedLabel]) -> str:
    """Order-independent fingerprint of a label set (idempotency check)."""
    rows = sorted(
        json.dumps(asdict(label), sort_keys=True, ensure_ascii=False) for label in labels
    )
    return hashlib.sha256("\n".join(rows).encode("utf-8")).hexdigest()
