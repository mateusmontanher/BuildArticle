"""Tiny synthetic factories with fixed timestamps. No real or dataset data.

Every factory takes keyword overrides, so a test states only what it changes.
"""

from datetime import UTC, datetime, timedelta
from typing import Any

from buildarticle.schemas import (
    Branch,
    ForkPoint,
    Lesson,
    LessonAttempt,
    ModelRun,
    PredictionSnapshot,
    Question,
    StudentEvent,
    compute_config_hash,
)

T0 = datetime(2026, 1, 5, 12, 0, 0, tzinfo=UTC)
"""Fixed reference instant used by every factory."""

CONFIG: dict[str, Any] = {"alpha_prior_strength": 5, "half_life_days": 7, "nested": {"k": [1, 2]}}


def at(minutes: float = 0.0) -> datetime:
    """``T0`` shifted by a number of minutes."""
    return T0 + timedelta(minutes=minutes)


def make_event(**overrides: Any) -> StudentEvent:
    """A valid runtime attempt (target A of tags A, B), answered wrongly in 3.5 s."""
    fields: dict[str, Any] = {
        "student_id": "s1",
        "event_id": "e1",
        "lesson_id": "l1",
        "exercise_id": "x1",
        "all_tags": ("A", "B"),
        "target_content": "A",
        "timestamp": at(0),
        "response": 1,
        "duration_seconds": 3.5,
        "source_actor": "human",
    }
    fields.update(overrides)
    return StudentEvent(**fields)


def make_offline_event(**overrides: Any) -> StudentEvent:
    """A valid offline (dataset-derived) record with an offline training subject."""
    fields: dict[str, Any] = {
        "student_id": "s1",
        "event_id": "o1",
        "exercise_id": "x1",
        "all_tags": ("A", "B"),
        "offline_training_subject": "B",
        "offline_low_confidence": False,
        "timestamp": at(0),
        "response": 0,
        "source_actor": "dataset",
        "provenance": {"dataset": "synthetic-slam-like", "record_ref": "r1"},
    }
    fields.update(overrides)
    return StudentEvent(**fields)


def make_question(**overrides: Any) -> Question:
    fields: dict[str, Any] = {
        "exercise_id": "x1",
        "source": "synthetic",
        "source_language": "en",
        "target_language": "pt-BR",
        "exercise_type": "word_bank_reorder",
        "prompt": "Reorder the words.",
        "accepted_answers": ("the cat sleeps",),
        "tokens": ("the", "cat", "sleeps"),
        "distractors": ("dog",),
        "all_tags": ("A", "B"),
        "tag_confidences": ({"subject": "A", "confidence": 0.9},),
        "difficulty_estimate": 1.5,
        "taxonomy_version": "tax-0",
        "provenance": {"source_record_ref": "q1", "classifier_name": "stub"},
    }
    fields.update(overrides)
    return Question(**fields)


def make_attempt(**overrides: Any) -> LessonAttempt:
    fields: dict[str, Any] = {
        "exercise_id": "x1",
        "slot_type": "review",
        "all_tags": ("A", "B"),
        "target_content": "A",
    }
    fields.update(overrides)
    return LessonAttempt(**fields)


def make_lesson(**overrides: Any) -> Lesson:
    fields: dict[str, Any] = {
        "student_id": "s1",
        "lesson_id": "l1",
        "day_index": 2,
        "started_at": at(0),
        "attempts": (
            make_attempt(exercise_id="x1"),
            make_attempt(exercise_id="x2", slot_type="introduction", target_content="B"),
        ),
    }
    fields.update(overrides)
    return Lesson(**fields)


def make_snapshot(**overrides: Any) -> PredictionSnapshot:
    """A snapshot for (s1, main, l1, x9, subject A) issued at T0+60 with a T0+30 cutoff."""
    fields: dict[str, Any] = {
        "snapshot_id": "snap1",
        "model_run_id": "run1",
        "student_id": "s1",
        "lesson_id": "l1",
        "exercise_id": "x9",
        "subject": "A",
        "eligible_subjects": ("A", "B"),
        "issued_at": at(60),
        "history_cutoff": at(30),
        "n_prior_observations": 2,
        "n_prior_total_student": 5,
        "score": 0.4,
    }
    fields.update(overrides)
    return PredictionSnapshot(**fields)


def make_model_run(**overrides: Any) -> ModelRun:
    fields: dict[str, Any] = {
        "model_run_id": "run1",
        "model_id": "classical_p_q",
        "family": "classical",
        "model_version": "0.0.0-unversioned",
        "created_at": at(0),
        "config_hash": compute_config_hash(CONFIG),
        "config_snapshot": CONFIG,
        "seed": 20261119,
        "environment": {"python_version": "3.12.0", "platform": "test", "libraries": {"x": "1"}},
    }
    fields.update(overrides)
    return ModelRun(**fields)


def make_branch(**overrides: Any) -> Branch:
    """A root branch named ``main``; pass parent_branch_id and fork_point to fork."""
    fields: dict[str, Any] = {"branch_id": "main", "student_id": "s1", "created_at": at(0)}
    fields.update(overrides)
    return Branch(**fields)


def make_fork_point(**overrides: Any) -> ForkPoint:
    fields: dict[str, Any] = {"day_index": 3}
    fields.update(overrides)
    return ForkPoint(**fields)
