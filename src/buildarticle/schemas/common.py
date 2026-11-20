"""Shared building blocks: base model, scalar types and enums.

Decisions documented here (see also ``docs/schemas.md``):

* Timestamps are *timezone-aware* ``datetime`` values. They are stored with the
  offset they were given (no silent conversion to UTC) and compared as instants,
  which is what Python's ``datetime`` comparison does. Naive datetimes and bare
  numbers (epoch seconds) are rejected.
* ``ErrorLabel`` is ``0`` (correct) or ``1`` (error), accepted only as a real
  ``int``. ``True``/``False``, ``1.0`` and ``"1"`` are rejected on purpose: a
  boolean is ambiguous about which polarity it means (spec section 4.2 item 1 and
  the roadmap fix 1 = error).
* Probabilities are finite floats in [0, 1]; ``bool`` and strings are rejected.
"""

from enum import StrEnum
from typing import Annotated, Literal

from pydantic import (
    AfterValidator,
    AwareDatetime,
    BaseModel,
    BeforeValidator,
    ConfigDict,
    Field,
    StringConstraints,
)

from buildarticle.schemas.ids import Subject


class ContractModel(BaseModel):
    """Base class for every contract: immutable, and unknown fields are errors."""

    model_config = ConfigDict(frozen=True, extra="forbid")


def _reject_numeric_timestamp(value: object) -> object:
    if isinstance(value, int | float):  # includes bool
        raise ValueError("timestamp must be an ISO-8601 string or datetime, not a number")
    return value


def _require_exact_int(value: object) -> object:
    if type(value) is not int:
        raise ValueError("label must be the integer 0 or 1 (bool, float and str are rejected)")
    return value


def _require_unique(values: tuple[str, ...]) -> tuple[str, ...]:
    if len(set(values)) != len(values):
        raise ValueError(f"duplicate entries are not allowed: {list(values)}")
    return values


AwareTimestamp = Annotated[AwareDatetime, BeforeValidator(_reject_numeric_timestamp)]
ErrorLabel = Annotated[Literal[0, 1], BeforeValidator(_require_exact_int)]
"""Binary outcome of one exercise: 1 = error, 0 = correct."""
Probability = Annotated[float, Field(strict=True, ge=0.0, le=1.0, allow_inf_nan=False)]
NonNegativeFloat = Annotated[float, Field(strict=True, ge=0.0, allow_inf_nan=False)]
PositiveInt = Annotated[int, Field(strict=True, ge=1)]
NonNegativeInt = Annotated[int, Field(strict=True, ge=0)]
Text = Annotated[str, StringConstraints(min_length=1, pattern=r"\S")]
"""Free text that is not empty and not whitespace-only."""
UniqueSubjects = Annotated[
    tuple[Subject, ...], Field(min_length=1), AfterValidator(_require_unique)
]
"""Non-empty tuple of distinct subject tags; order is preserved."""


class SlotType(StrEnum):
    """Role of an exercise slot in a lesson (spec section 14.2).

    The fixed diagnostic day is *not* a slot type: its slots are still review or
    introduction slots and the lesson carries ``is_diagnostic``.
    """

    REVIEW = "review"
    INTRODUCTION = "introduction"


class SourceActor(StrEnum):
    """Who produced the response (spec section 14.4, plus SLAM records)."""

    HUMAN = "human"
    SYNTHETIC = "synthetic"
    DATASET = "dataset"


class ModelFamily(StrEnum):
    CLASSICAL = "classical"
    TRANSFORMER = "transformer"
    LLM = "llm"


class AttributionKind(StrEnum):
    """Which kind of subject attribution an event carries."""

    RUNTIME_TARGET = "runtime_target"
    OFFLINE_TRAINING = "offline_training"
