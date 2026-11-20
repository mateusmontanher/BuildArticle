"""``Lesson`` and ``LessonAttempt`` (spec sections 4 steps 3-5, 8, 14.2, 14.5).

A lesson is a list of attempts. Its size is the length of that list: nothing here
hard-codes 5 review + 3 introduction slots (those are demo configuration) and there
is deliberately no horizon field (the evaluation horizon H is not the lesson size M;
spec 4.1 "H nao e M").

The fixed diagnostic day is modelled by ``Lesson.is_diagnostic`` while each attempt
keeps ``slot_type`` in {review, introduction} (spec 14.2: the five review positions
act as a fixed diagnostic block on day 1). The flag is not tied to ``day_index == 1``
because the diagnostic day is a curriculum decision, not a schema constant.
"""

from typing import Self

from pydantic import model_validator

from buildarticle.schemas.common import (
    AwareTimestamp,
    ContractModel,
    PositiveInt,
    SlotType,
    UniqueSubjects,
)
from buildarticle.schemas.ids import (
    DEFAULT_BRANCH_ID,
    BranchId,
    ExerciseId,
    LessonId,
    ModelId,
    SnapshotId,
    StudentId,
    Subject,
)


class LessonAttempt(ContractModel):
    """One planned/answered slot: exactly one ``target_content`` among the item's tags."""

    exercise_id: ExerciseId
    slot_type: SlotType
    all_tags: UniqueSubjects
    target_content: Subject
    prediction_snapshot_id: SnapshotId | None = None

    @model_validator(mode="after")
    def _target_in_tags(self) -> Self:
        if self.target_content not in self.all_tags:
            raise ValueError(f"target_content {self.target_content!r} is not in all_tags")
        return self


class Lesson(ContractModel):
    student_id: StudentId
    branch_id: BranchId = DEFAULT_BRANCH_ID
    lesson_id: LessonId
    day_index: PositiveInt
    session_index: PositiveInt | None = None
    started_at: AwareTimestamp
    completed_at: AwareTimestamp | None = None
    is_diagnostic: bool = False
    model_id: ModelId | None = None
    """Model active for this lesson (spec 14.5 mode B: record model_id per lesson)."""
    attempts: tuple[LessonAttempt, ...]

    @model_validator(mode="after")
    def _check_lesson(self) -> Self:
        if not self.attempts:
            raise ValueError("a lesson needs at least one attempt")
        ids = [attempt.exercise_id for attempt in self.attempts]
        if len(set(ids)) != len(ids):
            raise ValueError("exercise_id must be unique within a lesson")
        if self.completed_at is not None and self.completed_at < self.started_at:
            raise ValueError("completed_at must not precede started_at")
        return self

    @property
    def size(self) -> int:
        """Number of attempts; derived from data."""
        return len(self.attempts)

    def count_slots(self, slot_type: SlotType) -> int:
        return sum(1 for attempt in self.attempts if attempt.slot_type is slot_type)
