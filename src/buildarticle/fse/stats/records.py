"""Record schemas of the FSE statistical pipeline.

The field-level contract is documented in the module docstring of
:mod:`buildarticle.fse.stats.milestones`.
Constructors validate every field, so malformed records fail at the boundary, never inside a metric.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Final

from buildarticle.fse import contracts as c

COST_BASES: Final[frozenset[str]] = frozenset(
    {
        # Local CPU time of a process run by us. Never an API charge; unit: CPU seconds.
        "MEASURED_LOCAL_CPU",
        # Provider-reported charge (invoice-grade); unit: USD.
        "API_OBSERVED_USD",
        # Tokens multiplied by a declared price; an estimate; unit: USD (estimate).
        "API_DECLARED_PRICE_ESTIMATE",
        # Subscription route: no observable charge. Cost stored as null, never zero.
        "SUBSCRIPTION_UNKNOWN",
        # Provider call whose cost was not reported. Cost stored as null, never zero.
        "UNKNOWN",
        # No call cost exists for this record (for example, a frozen baseline without a call).
        "NOT_APPLICABLE",
    }
)
"""Allowed values of :attr:`PredictionRecord.cost_basis`."""

COST_BASES_WITHOUT_VALUE: Final[frozenset[str]] = frozenset(
    {"SUBSCRIPTION_UNKNOWN", "UNKNOWN", "NOT_APPLICABLE"}
)
COST_BASES_WITH_VALUE: Final[frozenset[str]] = COST_BASES - COST_BASES_WITHOUT_VALUE

PROFILE_OF_CELL: Final[dict[str, str]] = {cell: profile for (profile, _), cell in c.CELL_OF.items()}
CALENDAR_OF_CELL: Final[dict[str, str]] = {cell: cal for (_, cal), cell in c.CELL_OF.items()}


def parse_trajectory_id(trajectory_id: str) -> tuple[str, int]:
    """Return ``(cell, replica)`` for an identifier such as ``"A1-R1"``; raise on anything else."""
    cell, sep, replica_text = trajectory_id.partition("-R")
    if sep != "-R" or cell not in c.CELLS:
        raise ValueError(f"malformed trajectory id {trajectory_id!r}")
    try:
        replica = int(replica_text)
    except ValueError as exc:
        raise ValueError(f"malformed replica in {trajectory_id!r}") from exc
    if replica not in c.REPLICAS:
        raise ValueError(f"replica must be one of {c.REPLICAS} in {trajectory_id!r}")
    return cell, replica


def _check_positive_int(name: str, value: object) -> None:
    if type(value) is not int or value < 1:
        raise ValueError(f"{name} must be a positive int, got {value!r}")


def _check_identifiers(trajectory_id: str, subject_id: str) -> None:
    parse_trajectory_id(trajectory_id)
    if not subject_id:
        raise ValueError("subject_id must be non-empty")


@dataclass(frozen=True, slots=True)
class PredictionRecord:
    """One subject's pre-lesson prediction from one model, on one lesson.

    ``score`` is risk-oriented: a higher score means a higher predicted error risk. Probabilistic
    models set ``probability`` equal to ``score``; ordinal or direct-ranking models set it to
    ``None``.

    ``cost`` and ``latency_s`` describe the CALL that produced the prediction, not the subject. The
    same values are repeated on every subject row of that call; :mod:`economics` deduplicates them.
    """

    trajectory_id: str
    lesson_index: int
    elapsed_day: int
    subject_id: str
    model_key: str
    score: float
    probability: float | None
    cost: float | None
    cost_basis: str
    latency_s: float | None

    def __post_init__(self) -> None:
        _check_identifiers(self.trajectory_id, self.subject_id)
        _check_positive_int("lesson_index", self.lesson_index)
        _check_positive_int("elapsed_day", self.elapsed_day)
        if not self.model_key:
            raise ValueError("model_key must be non-empty")
        if isinstance(self.score, bool) or not math.isfinite(self.score):
            raise ValueError("score must be finite")
        if self.probability is not None and (
            isinstance(self.probability, bool)
            or not math.isfinite(self.probability)
            or not 0.0 <= self.probability <= 1.0
        ):
            raise ValueError("probability must be None or a finite value in [0, 1]")
        if self.cost_basis not in COST_BASES:
            raise ValueError(f"unknown cost_basis {self.cost_basis!r}")
        if self.cost_basis in COST_BASES_WITH_VALUE:
            if self.cost is None or not math.isfinite(self.cost) or self.cost < 0:
                raise ValueError(f"cost_basis {self.cost_basis} requires a finite cost >= 0")
        elif self.cost is not None:
            raise ValueError(f"cost_basis {self.cost_basis} must carry cost None, never zero")
        if self.latency_s is not None and (not math.isfinite(self.latency_s) or self.latency_s < 0):
            raise ValueError("latency_s must be None or finite and >= 0")

    @property
    def cell(self) -> str:
        return parse_trajectory_id(self.trajectory_id)[0]

    @property
    def replica(self) -> int:
        return parse_trajectory_id(self.trajectory_id)[1]

    @property
    def key(self) -> tuple[str, int, str]:
        """Join key: (trajectory_id, lesson_index, subject_id)."""
        return (self.trajectory_id, self.lesson_index, self.subject_id)


@dataclass(frozen=True, slots=True)
class OutcomeRecord:
    """Observed outcomes of one subject on one lesson.

    ``count`` is the number of ASSESSABLE exercises (0 to ``EXERCISES_PER_SUBJECT``); ``errors``
    counts
    the assessable exercises with error (y = 1, INCORRECT). The observed rate is ``errors / count``
    and is ``None`` when ``count == 0``: such a subject is not observed on that lesson and is never
    counted as correct.
    """

    trajectory_id: str
    lesson_index: int
    elapsed_day: int
    subject_id: str
    errors: int
    count: int

    def __post_init__(self) -> None:
        _check_identifiers(self.trajectory_id, self.subject_id)
        _check_positive_int("lesson_index", self.lesson_index)
        _check_positive_int("elapsed_day", self.elapsed_day)
        if type(self.count) is not int or not 0 <= self.count <= c.EXERCISES_PER_SUBJECT:
            raise ValueError(f"count must be in 0..{c.EXERCISES_PER_SUBJECT}")
        if type(self.errors) is not int or not 0 <= self.errors <= self.count:
            raise ValueError("errors must be in 0..count")

    @property
    def observed_rate(self) -> float | None:
        return None if self.count == 0 else self.errors / self.count

    @property
    def cell(self) -> str:
        return parse_trajectory_id(self.trajectory_id)[0]

    @property
    def replica(self) -> int:
        return parse_trajectory_id(self.trajectory_id)[1]

    @property
    def key(self) -> tuple[str, int, str]:
        """Join key: (trajectory_id, lesson_index, subject_id)."""
        return (self.trajectory_id, self.lesson_index, self.subject_id)
