"""``Question``: one entry of the question bank (spec sections 2 and 14.3).

Correctness is binary and defined by ``accepted_answers`` (documented alternatives);
no semantic claim is made. ``all_tags`` is the *permanent* tag set; which tag is the
target of an attempt is decided at runtime and recorded on the attempt, not here.

Interface tokens (``tokens``, ``distractors``) are the UI word-bank pieces and are
not necessarily the tokenisation behind SLAM token-level error labels (spec 14.3).
"""

from enum import StrEnum
from typing import Self

from pydantic import model_validator

from buildarticle.schemas.common import (
    ContractModel,
    NonNegativeFloat,
    Probability,
    Text,
    UniqueSubjects,
)
from buildarticle.schemas.ids import ExerciseId, LanguageCode, Subject, VersionTag


class DataSource(StrEnum):
    SLAM = "slam"
    STAPLE = "staple"
    SYNTHETIC = "synthetic"
    OTHER = "other"


class ExerciseType(StrEnum):
    WORD_BANK_REORDER = "word_bank_reorder"
    TRANSLATION = "translation"
    OTHER = "other"


class ValidationStatus(StrEnum):
    """QA state; new or transformed items do not inherit validity from their source."""

    UNREVIEWED = "unreviewed"
    AUTO_CHECKED = "auto_checked"
    HUMAN_REVIEWED = "human_reviewed"
    REJECTED = "rejected"


class TagConfidence(ContractModel):
    subject: Subject
    confidence: Probability


class QuestionProvenance(ContractModel):
    """How the item and its tags were produced (spec 11.2: classifier and version)."""

    source_record_ref: Text | None = None
    classifier_name: Text | None = None
    classifier_version: VersionTag | None = None

    @model_validator(mode="after")
    def _version_needs_classifier(self) -> Self:
        if self.classifier_version is not None and self.classifier_name is None:
            raise ValueError("classifier_version requires classifier_name")
        return self


class Question(ContractModel):
    exercise_id: ExerciseId
    source: DataSource
    source_language: LanguageCode
    target_language: LanguageCode
    exercise_type: ExerciseType
    prompt: Text
    accepted_answers: tuple[Text, ...]
    tokens: tuple[Text, ...] | None = None
    distractors: tuple[Text, ...] = ()
    all_tags: UniqueSubjects
    tag_confidences: tuple[TagConfidence, ...] = ()
    difficulty_estimate: NonNegativeFloat | None = None
    """Optional, >= 0. The spec fixes no scale, so none is imposed (e.g. no upper bound)."""
    taxonomy_version: VersionTag
    curriculum_unlock: Text | None = None
    provenance: QuestionProvenance
    validation_status: ValidationStatus = ValidationStatus.UNREVIEWED

    @model_validator(mode="after")
    def _check_content(self) -> Self:
        if not self.accepted_answers:
            raise ValueError("accepted_answers must contain at least one answer")
        if len(set(self.accepted_answers)) != len(self.accepted_answers):
            raise ValueError("accepted_answers must not repeat an answer")
        if self.tokens is not None and not self.tokens:
            raise ValueError("tokens, when given, must not be empty")
        if self.exercise_type is ExerciseType.WORD_BANK_REORDER and self.tokens is None:
            raise ValueError("word_bank_reorder exercises require tokens")
        if self.distractors and self.tokens is None:
            raise ValueError("distractors require tokens")
        return self

    @model_validator(mode="after")
    def _check_tag_confidences(self) -> Self:
        subjects = [item.subject for item in self.tag_confidences]
        if len(set(subjects)) != len(subjects):
            raise ValueError("tag_confidences must not repeat a subject")
        unknown = set(subjects) - set(self.all_tags)
        if unknown:
            raise ValueError(f"tag_confidences for subjects not in all_tags: {sorted(unknown)}")
        return self
