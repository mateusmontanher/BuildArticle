"""``Branch``: a trajectory of one student (spec 14.4, 14.5 mode C).

A history is keyed by (student_id, branch_id). ``main`` is the root branch. A
forked branch records its parent and a fork point (the prefix of the parent history
it copies) so the relationship to the original history is preserved. Forking copies
*events*, never model state: weights of P are not shared between branches.
"""

from typing import Self

from pydantic import model_validator

from buildarticle.schemas.common import AwareTimestamp, ContractModel, PositiveInt, Text
from buildarticle.schemas.ids import BranchId, EventId, LessonId, ModelId, StudentId


class ForkPoint(ContractModel):
    """Last included point of the parent history; at least one locator is required.

    ``last_event_id`` is the exact boundary; ``day_index``/``lesson_id`` are the
    user-facing "fork from this day" form.
    """

    day_index: PositiveInt | None = None
    lesson_id: LessonId | None = None
    last_event_id: EventId | None = None

    @model_validator(mode="after")
    def _has_locator(self) -> Self:
        if self.day_index is None and self.lesson_id is None and self.last_event_id is None:
            raise ValueError("fork point needs day_index, lesson_id or last_event_id")
        return self


class Branch(ContractModel):
    branch_id: BranchId
    student_id: StudentId
    parent_branch_id: BranchId | None = None
    fork_point: ForkPoint | None = None
    created_at: AwareTimestamp
    active_model_id: ModelId | None = None
    label: Text | None = None

    @model_validator(mode="after")
    def _check_lineage(self) -> Self:
        if self.parent_branch_id == self.branch_id:
            raise ValueError("a branch cannot be its own parent")
        if self.parent_branch_id is None and self.fork_point is not None:
            raise ValueError("a root branch (no parent) cannot have a fork_point")
        if self.parent_branch_id is not None and self.fork_point is None:
            raise ValueError("a forked branch requires a fork_point")
        return self

    @property
    def is_root(self) -> bool:
        return self.parent_branch_id is None
