"""Shared domain contracts (M0).

Pure data contracts and pure validation functions. No persistence, no event store,
no replay engine and no model code live here. See ``docs/schemas.md``.
"""

from buildarticle.schemas.branch import Branch, ForkPoint
from buildarticle.schemas.common import (
    AttributionKind,
    ContractModel,
    ErrorLabel,
    ModelFamily,
    SlotType,
    SourceActor,
)
from buildarticle.schemas.errors import (
    ChronologyError,
    DuplicateEventError,
    FutureInformationError,
    HistoryIntegrityError,
    IncompleteEventError,
    MixedHistoryError,
)
from buildarticle.schemas.event import EventProvenance, HistoryKey, IdempotencyKey, StudentEvent
from buildarticle.schemas.history import (
    event_sort_key,
    group_by_history,
    sort_events,
    validate_event_chronology,
)
from buildarticle.schemas.ids import (
    DEFAULT_BRANCH_ID,
    BranchId,
    EventId,
    ExerciseId,
    LanguageCode,
    LessonId,
    ModelId,
    ModelRunId,
    SnapshotId,
    StudentId,
    Subject,
    VersionTag,
)
from buildarticle.schemas.lesson import Lesson, LessonAttempt
from buildarticle.schemas.model_run import EnvironmentInfo, ModelRun, compute_config_hash
from buildarticle.schemas.question import (
    DataSource,
    ExerciseType,
    Question,
    QuestionProvenance,
    TagConfidence,
    ValidationStatus,
)
from buildarticle.schemas.snapshot import (
    InferenceMetadata,
    PredictionSnapshot,
    assert_no_future_information,
)

__all__ = [
    "DEFAULT_BRANCH_ID",
    "AttributionKind",
    "Branch",
    "BranchId",
    "ChronologyError",
    "ContractModel",
    "DataSource",
    "DuplicateEventError",
    "EnvironmentInfo",
    "ErrorLabel",
    "EventId",
    "EventProvenance",
    "ExerciseId",
    "ExerciseType",
    "ForkPoint",
    "FutureInformationError",
    "HistoryIntegrityError",
    "HistoryKey",
    "IdempotencyKey",
    "IncompleteEventError",
    "InferenceMetadata",
    "LanguageCode",
    "Lesson",
    "LessonAttempt",
    "LessonId",
    "MixedHistoryError",
    "ModelFamily",
    "ModelId",
    "ModelRun",
    "ModelRunId",
    "PredictionSnapshot",
    "Question",
    "QuestionProvenance",
    "SlotType",
    "SnapshotId",
    "SourceActor",
    "StudentEvent",
    "StudentId",
    "Subject",
    "TagConfidence",
    "ValidationStatus",
    "VersionTag",
    "assert_no_future_information",
    "compute_config_hash",
    "event_sort_key",
    "group_by_history",
    "sort_events",
    "validate_event_chronology",
]
