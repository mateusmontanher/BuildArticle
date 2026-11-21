"""Frozen pydantic records of the SLAM pipeline.

``SlamExerciseRecord`` is the SLAM-specific carrier of everything that does not belong in the
shared ``StudentEvent`` contract (token labels, ``n_tokens``, ``item_key``, official partition,
raw ``time``, quality flags). Linguistic token content (word, pos, morph, dependency) is stored
ONCE per distinct item in the item table and referenced by ``item_key``: the key is a hash of
exactly that content, so repeating it in every one of ~1.7 million exercise rows would add no
information (ADR-0011).
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from buildarticle.data.slam.policy import Partition


class _Rec(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class SlamToken(_Rec):
    word: str
    pos: str
    morph: str
    dep_label: str
    dep_head: int | str


class SlamExerciseRecord(_Rec):
    """One exercise block of one learner, in source order (interim; git-ignored)."""

    attempt_id: str
    native_exercise_id: str
    student_id: str
    track: str
    partition: Partition
    track_history_complete: bool
    source_file: str
    source_sha256: str
    line_offset: int = Field(ge=1)
    """1-based line number of the first line of the block (its ``# prompt:`` or ``# user:``)."""
    sequence_index: int = Field(ge=0)
    """0-based position in the student's final order: train, dev, test, then file order."""
    session_index: int = Field(ge=1)
    """1-based ordinal of the session-id run inside the student's final order."""
    session_type: str
    client: str
    format: str
    countries: tuple[str, ...]
    days: float = Field(ge=0)
    """RAW relative time: days since the learner's start (not a date)."""
    time: int | None
    """RAW header ``time`` (integer; unit assumed to be seconds) or ``None`` for ``null``."""
    time_text: str | None = None
    """The header text of ``time`` when it is neither ``null`` nor an integer."""
    duration_seconds: float | None
    """``time`` under the ADR-0010 policy: ``None`` for null, negative or invalid values."""
    n_tokens: int = Field(ge=1)
    token_error_labels: str
    """One character per token: ``0`` correct, ``1`` error, ``?`` missing or invalid."""
    n_token_errors: int | None
    y_exercise: Literal[0, 1] | None
    """``max(token_error_labels)`` (spec 11.2); ``None`` when any label is missing."""
    item_key: str
    item_prompt: str | None
    flags: tuple[str, ...] = ()


class SlamItem(_Rec):
    """One row of the item table (contract with Agent T). Contains NO outcome information."""

    item_key: str
    track: str
    format: str
    prompt_text: str | None
    """Most frequent ``# prompt:`` text of the item (ties: smallest); ``None`` if never present."""
    n_prompt_variants: int
    tokens: tuple[SlamToken, ...]
    n_tokens: int
    n_exercises: int
    first_partition: Partition
    last_partition: Partition
    n_users: int


class SlamStudent(_Rec):
    """One row of the student index (contract with Agent V): one learner of one track."""

    student_id: str
    track: str
    user_key: str
    """SHA-256 hex of the raw user id alone; equal across tracks for the same pseudonym."""
    partitions_present: tuple[Partition, ...]
    history_complete: bool
    """False when the track lacks its train file or the learner has no train exercise."""
    n_exercises: dict[str, int]
    n_exercises_total: int
    first_days: float
    last_days: float
    n_same_days_ties: int
    n_days_decreases: int
