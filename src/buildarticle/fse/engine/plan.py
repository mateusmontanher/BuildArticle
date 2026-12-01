"""Exogenous agenda of an FSE trajectory (T2.1): lessons without outcomes or predictions.

The agenda comes from T1 (``buildarticle.fse.agenda``) and is shared by every profile and calendar
of one replica. The engine validates it and turns each lesson into a frozen ``LessonPlan`` whose
identifier is ``<trajectory>/L<kkk>`` (the frozen identifier is limited to 50 days). In the frozen
``LessonPlan`` the field ``day`` holds the lesson index.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Collection, Sequence
from dataclasses import dataclass
from typing import Any

from buildarticle.fse import contracts as fse
from buildarticle.fse.engine.errors import TrajectorySpecError
from buildarticle.longitudinal.contracts import ExerciseSlot, LessonPlan


@dataclass(frozen=True, slots=True)
class AgendaLesson:
    """One lesson of the agenda: 4 sampled subjects and 8 slots (2 exercises per subject)."""

    lesson_index: int
    sampled_subjects: tuple[str, ...]
    slots: tuple[ExerciseSlot, ...]


def validate_agenda(
    agenda: Sequence[AgendaLesson],
    *,
    n_lessons: int,
    eligible_subjects: Sequence[str],
    exercise_ids: Collection[str],
) -> None:
    """Raise ``TrajectorySpecError`` unless the agenda has the exact design shape."""
    if len(agenda) != n_lessons:
        raise TrajectorySpecError(f"agenda has {len(agenda)} lessons, expected {n_lessons}")
    eligible = set(eligible_subjects)
    known = set(exercise_ids)
    for index, lesson in enumerate(agenda, start=1):
        where = f"agenda lesson {index}"
        if lesson.lesson_index != index:
            raise TrajectorySpecError(f"{where}: lesson_index must be {index}")
        sampled = lesson.sampled_subjects
        if len(sampled) != fse.SUBJECTS_PER_LESSON or len(set(sampled)) != len(sampled):
            raise TrajectorySpecError(f"{where}: needs {fse.SUBJECTS_PER_LESSON} distinct subjects")
        if not set(sampled) <= eligible:
            raise TrajectorySpecError(f"{where}: subject outside the eligible pool")
        if len(lesson.slots) != fse.OUTCOMES_PER_LESSON:
            raise TrajectorySpecError(
                f"{where}: {len(lesson.slots)} outcomes, expected {fse.OUTCOMES_PER_LESSON}"
            )
        if [slot.position for slot in lesson.slots] != list(range(fse.OUTCOMES_PER_LESSON)):
            last = fse.OUTCOMES_PER_LESSON - 1
            raise TrajectorySpecError(f"{where}: positions must be 0..{last}")
        per_subject = Counter(slot.target_subject for slot in lesson.slots)
        if set(per_subject) != set(sampled) or any(
            count != fse.EXERCISES_PER_SUBJECT for count in per_subject.values()
        ):
            raise TrajectorySpecError(
                f"{where}: each sampled subject needs exactly {fse.EXERCISES_PER_SUBJECT} exercises"
            )
        ids = [slot.exercise_id for slot in lesson.slots]
        if len(set(ids)) != len(ids):
            raise TrajectorySpecError(f"{where}: an exercise repeats inside the lesson")
        for slot in lesson.slots:
            if slot.exercise_id not in known:
                raise TrajectorySpecError(f"{where}: exercise {slot.exercise_id[:12]} not in bank")
            if slot.target_subject not in slot.all_tags:
                raise TrajectorySpecError(f"{where}: target subject missing from all_tags")
            if list(slot.all_tags) != sorted(set(slot.all_tags)):
                raise TrajectorySpecError(f"{where}: all_tags must be sorted and unique")


def lesson_id_for(trajectory_id: str, lesson_index: int) -> str:
    if lesson_index < 1:
        raise ValueError("lesson_index must be >= 1")
    return f"{trajectory_id}/L{lesson_index:03d}"


def exposure_id(lesson_id: str, position: int) -> str:
    if position < 0:
        raise ValueError("negative position")
    return f"{lesson_id}/p{position:02d}"


def build_lesson_plan(trajectory_id: str, lesson: AgendaLesson) -> LessonPlan:
    """Frozen ``LessonPlan`` for one agenda lesson (``day`` is the lesson index)."""
    return LessonPlan(
        trajectory_id=trajectory_id,
        day=lesson.lesson_index,
        lesson_id=lesson_id_for(trajectory_id, lesson.lesson_index),
        sampled_subjects=lesson.sampled_subjects,
        slots=lesson.slots,
    )


def agenda_to_document(agenda: Sequence[AgendaLesson]) -> list[dict[str, Any]]:
    return [
        {
            "lesson_index": lesson.lesson_index,
            "sampled_subjects": list(lesson.sampled_subjects),
            "slots": [
                {
                    "position": slot.position,
                    "target_subject": slot.target_subject,
                    "exercise_id": slot.exercise_id,
                    "all_tags": list(slot.all_tags),
                }
                for slot in lesson.slots
            ],
        }
        for lesson in agenda
    ]


def agenda_from_document(document: Sequence[Any]) -> tuple[AgendaLesson, ...]:
    lessons: list[AgendaLesson] = []
    for raw in document:
        slots = tuple(
            ExerciseSlot(
                position=int(slot["position"]),
                target_subject=str(slot["target_subject"]),
                exercise_id=str(slot["exercise_id"]),
                all_tags=tuple(str(tag) for tag in slot["all_tags"]),
            )
            for slot in raw["slots"]
        )
        lessons.append(
            AgendaLesson(
                lesson_index=int(raw["lesson_index"]),
                sampled_subjects=tuple(str(s) for s in raw["sampled_subjects"]),
                slots=slots,
            )
        )
    return tuple(lessons)
