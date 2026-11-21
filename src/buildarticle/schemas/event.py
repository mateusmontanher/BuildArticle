"""``StudentEvent``: one entry of a student's factual history (spec sections 4, 11.2, 12.2, 14.4).

An event is *either* a runtime attempt *or* an offline SLAM-derived record:

====================  =====================  ==========================================
kind                  subject field          other consequences
====================  =====================  ==========================================
``runtime_target``    ``target_content``     ``source_actor`` is human or synthetic; may
                                             carry selection metadata (model, snapshot,
                                             score); may be pre-response (incomplete)
``offline_training``  ``offline_training_    ``source_actor`` is dataset; provenance is
                      subject``              required; has a response; no selection
                                             metadata; ``offline_low_confidence`` set
====================  =====================  ==========================================

``target_content`` is the single subject the policy chose for one runtime attempt.
``offline_training_subject`` is a data-preparation annotation (highest-confidence
tag, stable tie-break, independent of the outcome) and is never a decision of P.
Both must be members of ``all_tags``, the permanent tag set of the exercise.

An event with ``response is None`` is *incomplete*: it was recorded before the
answer. Incomplete events carry no duration and no invented defaults; they are not
part of the observed history (see ``validate_event_chronology(require_observed=True)``).
Records are append-only: completing an attempt is a NEW record, never a mutation.
``validate_event_chronology`` accepts one pending record followed by one observed
record per idempotency key.

Runtime events require ``lesson_id``; offline records may omit it and cannot carry
runtime-only fields (selection metadata, ``slot_type``, ``day_index``).
"""

from typing import Literal, Self

from pydantic import model_validator

from buildarticle.schemas.common import (
    AttributionKind,
    AwareTimestamp,
    ContractModel,
    ErrorLabel,
    NonNegativeFloat,
    NonNegativeInt,
    PositiveInt,
    Probability,
    SlotType,
    SourceActor,
    Text,
    UniqueSubjects,
)
from buildarticle.schemas.ids import (
    DEFAULT_BRANCH_ID,
    BranchId,
    EventId,
    ExerciseId,
    LessonId,
    ModelId,
    SnapshotId,
    StudentId,
    Subject,
    VersionTag,
)

HistoryKey = tuple[StudentId, BranchId]
"""A history is identified by (student_id, branch_id); never by student alone."""
IdempotencyKey = tuple[BranchId, LessonId | None, ExerciseId]
"""Spec section 14.6: (branch_id, lesson_id, exercise_id). Scoped to one history."""


class EventProvenance(ContractModel):
    """Where a dataset-derived event came from."""

    dataset: Text
    record_ref: Text | None = None


class StudentEvent(ContractModel):
    student_id: StudentId
    branch_id: BranchId = DEFAULT_BRANCH_ID
    event_id: EventId
    lesson_id: LessonId | None = None
    exercise_id: ExerciseId
    all_tags: UniqueSubjects

    # Attribution: exactly one of the two subject fields is set.
    target_content: Subject | None = None
    offline_training_subject: Subject | None = None
    offline_low_confidence: bool | None = None

    timestamp: AwareTimestamp
    response: ErrorLabel | None = None
    duration_seconds: NonNegativeFloat | None = None
    source_actor: SourceActor
    provenance: EventProvenance | None = None
    taxonomy_version: VersionTag | None = None
    clock_kind: Literal["virtual", "real", "relative_synthetic_anchor"] | None = None
    """What ``timestamp`` means (spec 14.2); None = unrecorded.

    ``virtual``: simulated time. ``real``: observed wall-clock time.
    ``relative_synthetic_anchor``: a dataset gave only RELATIVE time (SLAM ``days``); the
    timestamp is a configured synthetic anchor plus ``relative_days`` and is NOT an observed
    date. Requires ``relative_days`` (ADR-0010).
    """
    relative_days: NonNegativeFloat | None = None
    """Raw relative time in days since the learner's start; present iff
    ``clock_kind == "relative_synthetic_anchor"`` (the observed quantity behind the timestamp)."""
    sequence_index: NonNegativeInt | None = None
    """0-based position of the record in the source order of its history. Resolves ties in
    ``timestamp`` by SOURCE ORDER (ADR-0011); unique inside one history when present."""

    # Optional log metadata (spec section 14.4).
    day_index: PositiveInt | None = None
    session_index: PositiveInt | None = None
    slot_type: SlotType | None = None
    model_id: ModelId | None = None
    model_version: VersionTag | None = None
    curriculum_version: VersionTag | None = None
    selection_policy_version: VersionTag | None = None
    prediction_snapshot_id: SnapshotId | None = None
    score_when_selected: Probability | None = None
    rng_seed: NonNegativeInt | None = None

    @model_validator(mode="after")
    def _check_attribution(self) -> Self:
        runtime = self.target_content is not None
        offline = self.offline_training_subject is not None
        if runtime == offline:
            raise ValueError(
                "exactly one of target_content (runtime) and offline_training_subject "
                "(offline) must be set"
            )
        subject = self.target_content if runtime else self.offline_training_subject
        if subject not in self.all_tags:
            raise ValueError(f"attributed subject {subject!r} is not in all_tags")
        if offline != (self.offline_low_confidence is not None):
            raise ValueError("offline_low_confidence must be set iff the event is offline")
        return self

    @model_validator(mode="after")
    def _check_actor_and_provenance(self) -> Self:
        offline = self.offline_training_subject is not None
        if offline != (self.source_actor is SourceActor.DATASET):
            raise ValueError("source_actor is 'dataset' iff the event is an offline record")
        if offline and self.provenance is None:
            raise ValueError("offline (dataset) events require provenance")
        if offline:
            runtime_only = {
                "model_id": self.model_id,
                "model_version": self.model_version,
                "selection_policy_version": self.selection_policy_version,
                "prediction_snapshot_id": self.prediction_snapshot_id,
                "score_when_selected": self.score_when_selected,
                "slot_type": self.slot_type,
                "day_index": self.day_index,
            }
            present = [name for name, value in runtime_only.items() if value is not None]
            if present:
                raise ValueError(f"offline records cannot carry runtime-only fields: {present}")
            if self.response is None:
                raise ValueError("offline records are observed outcomes; response is required")
        elif self.lesson_id is None:
            raise ValueError("runtime events require lesson_id (spec 14.4)")
        if self.model_version is not None and self.model_id is None:
            raise ValueError("model_version requires model_id")
        return self

    @model_validator(mode="after")
    def _check_relative_clock(self) -> Self:
        relative = self.clock_kind == "relative_synthetic_anchor"
        if relative != (self.relative_days is not None):
            raise ValueError(
                "relative_days must be set iff clock_kind is 'relative_synthetic_anchor'"
            )
        return self

    @model_validator(mode="after")
    def _check_incomplete(self) -> Self:
        if self.response is None and self.duration_seconds is not None:
            raise ValueError("an incomplete event (response=None) cannot carry duration_seconds")
        return self

    @property
    def is_observed(self) -> bool:
        """True once the outcome is known; False for a pre-response record."""
        return self.response is not None

    @property
    def attribution_kind(self) -> AttributionKind:
        if self.target_content is not None:
            return AttributionKind.RUNTIME_TARGET
        return AttributionKind.OFFLINE_TRAINING

    @property
    def attributed_subject(self) -> Subject:
        """The one subject this event attributes its outcome to."""
        subject = self.target_content or self.offline_training_subject
        assert subject is not None  # guaranteed by the attribution validator
        return subject

    @property
    def history_key(self) -> HistoryKey:
        return (self.student_id, self.branch_id)

    @property
    def idempotency_key(self) -> IdempotencyKey:
        return (self.branch_id, self.lesson_id, self.exercise_id)
