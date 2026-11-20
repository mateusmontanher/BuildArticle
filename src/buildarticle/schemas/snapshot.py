"""``PredictionSnapshot``: an immutable pre-response prediction (spec sections 6, 14.4, 14.6).

A snapshot is written *before* the response. It therefore has no outcome-like field,
and because the model forbids unknown fields, ``response``, ``y``, ``outcome``,
``future_events`` ... cannot be smuggled in. It is bound to exactly one
``model_run_id``, so scores of different models never overwrite one another.

The model-specific feature vector z_i (spec section 4 step 5) deliberately has no
field here: it is model-specific and a free-form field would defeat the no-outcome
guarantee. Open item for M3.

Counts follow spec section 6: ``n_prior_observations`` is n_{u,c,t} (earlier
attempts of this subject) and ``n_prior_total_student`` is n_{u,t}^total (the whole
history of this student in this branch). ``history_cutoff`` is the timestamp of the
last observed event of that whole history and is strictly earlier than ``issued_at``
(spec section 10 item 4), so it is ``None`` iff
``n_prior_total_student == 0`` (not iff ``n_prior_observations == 0``: a student can
have history on other subjects and none on this one).
"""

from collections.abc import Sequence
from typing import Self

from pydantic import model_validator

from buildarticle.schemas.common import (
    AwareTimestamp,
    ContractModel,
    NonNegativeFloat,
    NonNegativeInt,
    Probability,
    UniqueSubjects,
)
from buildarticle.schemas.errors import FutureInformationError
from buildarticle.schemas.event import StudentEvent
from buildarticle.schemas.history import validate_event_chronology
from buildarticle.schemas.ids import (
    DEFAULT_BRANCH_ID,
    BranchId,
    ExerciseId,
    LessonId,
    ModelRunId,
    SnapshotId,
    StudentId,
    Subject,
)


class InferenceMetadata(ContractModel):
    latency_ms: NonNegativeFloat | None = None
    input_tokens: NonNegativeInt | None = None
    output_tokens: NonNegativeInt | None = None
    valid_output: bool = True
    """False when the model output could not be parsed/validated (relevant for the LLM)."""


class PredictionSnapshot(ContractModel):
    snapshot_id: SnapshotId
    model_run_id: ModelRunId
    student_id: StudentId
    branch_id: BranchId = DEFAULT_BRANCH_ID
    lesson_id: LessonId | None = None
    exercise_id: ExerciseId | None = None
    subject: Subject
    eligible_subjects: UniqueSubjects
    issued_at: AwareTimestamp
    history_cutoff: AwareTimestamp | None = None
    n_prior_observations: NonNegativeInt
    n_prior_total_student: NonNegativeInt
    score: Probability
    inference: InferenceMetadata = InferenceMetadata()

    @model_validator(mode="after")
    def _check_snapshot(self) -> Self:
        if self.subject not in self.eligible_subjects:
            raise ValueError(f"subject {self.subject!r} is not in eligible_subjects")
        if self.n_prior_total_student < self.n_prior_observations:
            raise ValueError("n_prior_total_student cannot be smaller than n_prior_observations")
        if (self.history_cutoff is None) != (self.n_prior_total_student == 0):
            raise ValueError("history_cutoff is None if and only if n_prior_total_student == 0")
        if self.history_cutoff is not None and self.history_cutoff >= self.issued_at:
            raise ValueError("history_cutoff must be strictly earlier than issued_at")
        return self


def assert_no_future_information(
    snapshot: PredictionSnapshot, history: Sequence[StudentEvent]
) -> None:
    """Check that ``history`` (the events given to the model) may precede ``snapshot``.

    Raises ``FutureInformationError`` (or a ``HistoryIntegrityError`` subclass for
    stream/order problems) if any event is from another (student_id, branch_id), is
    not observed, is later than ``history_cutoff`` or not strictly earlier than
    ``issued_at`` (spec section 10 item 4: strictly before), or is the
    snapshot's own target attempt (same ``lesson_id`` and ``exercise_id``).
    """
    validate_event_chronology(history, require_observed=True)
    for event in history:
        if event.history_key != (snapshot.student_id, snapshot.branch_id):
            raise FutureInformationError(
                f"event {event.event_id!r} belongs to another history {event.history_key}"
            )
        if event.timestamp >= snapshot.issued_at:
            raise FutureInformationError(
                f"event {event.event_id!r} is not strictly earlier than issued_at"
            )
        if snapshot.history_cutoff is None or event.timestamp > snapshot.history_cutoff:
            raise FutureInformationError(f"event {event.event_id!r} is later than history_cutoff")
        if (
            snapshot.exercise_id is not None
            and event.exercise_id == snapshot.exercise_id
            and event.lesson_id == snapshot.lesson_id
        ):
            raise FutureInformationError(
                f"event {event.event_id!r} is the snapshot's own target attempt"
            )
