"""Milestones on two axes: cumulative and disjoint-block membership.

Record schema (stable; it is the public contract of the FSE statistics package).

PredictionRecord (:mod:`buildarticle.fse.stats.records`), one row per subject, lesson and model:

* ``trajectory_id``  str, ``"<cell>-R<replica>"`` with cell in A1, A2, D1, D2, E1, E2 (e.g.
  ``"A1-R1"``)
* ``lesson_index``   int, k, 1-based
* ``elapsed_day``    int, d_k (equal to ``lesson_index`` on the daily calendar)
* ``subject_id``     str
* ``model_key``      str, design keys: P_FULL, B0, B1, B2, B3, JEV_V2_1, DEEPSEEK_PROB
* ``score``          float, risk-oriented (higher means higher predicted error risk)
* ``probability``    float in [0, 1] for probabilistic models (equal to ``score``), else ``None``
* ``cost``           float or None, CALL-level (repeated on each subject row of the call)
* ``cost_basis``     one of ``COST_BASES``; a null cost never means zero
* ``latency_s``      float or None, CALL-level wall latency in seconds

OutcomeRecord (:mod:`buildarticle.fse.stats.records`), one row per subject and lesson:

* ``trajectory_id``, ``lesson_index``, ``elapsed_day``, ``subject_id``: as above
* ``errors``         int, assessable exercises with error (y = 1, INCORRECT)
* ``count``          int, assessable exercises (0..2); observed rate ``errors / count``, ``None`` if
  0

Membership rules (values from :mod:`buildarticle.fse.contracts`):

* Axis ``calendar_days`` uses ``elapsed_day``; axis ``lesson_index`` uses ``lesson_index``.
* Cumulative milestone M contains every lesson with axis value <= M (right-closed). No lesson is
  forced
  onto a milestone date, so an irregular calendar can hold fewer lessons than M at day M.
* Disjoint blocks [lo, hi] (closed integer intervals) contain the lessons with lo <= axis value <=
  hi.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Final

from buildarticle.fse import contracts as c

AXIS_CALENDAR_DAYS: Final = "calendar_days"
AXIS_LESSON_INDEX: Final = "lesson_index"
AXES: Final[tuple[str, ...]] = (AXIS_CALENDAR_DAYS, AXIS_LESSON_INDEX)


def axis_value(axis: str, *, lesson_index: int, elapsed_day: int) -> int:
    """Value of a lesson on the requested milestone axis."""
    if axis == AXIS_CALENDAR_DAYS:
        return elapsed_day
    if axis == AXIS_LESSON_INDEX:
        return lesson_index
    raise ValueError(f"unknown milestone axis {axis!r}")


@dataclass(frozen=True, slots=True)
class MilestoneSpec:
    """One milestone: either cumulative (value <= milestone) or a closed block [lo, hi]."""

    axis: str
    milestone: int | None = None
    block: tuple[int, int] | None = None

    def __post_init__(self) -> None:
        if self.axis not in AXES:
            raise ValueError(f"unknown milestone axis {self.axis!r}")
        if (self.milestone is None) == (self.block is None):
            raise ValueError("exactly one of milestone or block must be set")
        if self.block is not None and not self.block[0] <= self.block[1]:
            raise ValueError("block must satisfy lo <= hi")

    @property
    def kind(self) -> str:
        return "cumulative" if self.milestone is not None else "block"

    @property
    def label(self) -> str:
        if self.milestone is not None:
            return f"{self.axis}<={self.milestone}"
        assert self.block is not None
        return f"{self.axis} in [{self.block[0]},{self.block[1]}]"

    def contains(self, value: int) -> bool:
        """Scalar membership; agrees with :func:`member_positions` (tested)."""
        if self.milestone is not None:
            return value <= self.milestone
        assert self.block is not None
        return self.block[0] <= value <= self.block[1]


def member_positions(
    values: Sequence[int], *, milestone: int | None = None, block: tuple[int, int] | None = None
) -> list[int]:
    """Positions whose axis values belong to the milestone, through the frozen contract helpers."""
    if (milestone is None) == (block is None):
        raise ValueError("exactly one of milestone or block must be given")
    if milestone is not None:
        return c.cumulative_members(values, milestone)
    assert block is not None
    return c.block_members(values, block)


def standard_milestones(
    axes: Sequence[str] = AXES,
    values: Sequence[int] = c.MILESTONES,
    blocks: Sequence[tuple[int, int]] = c.BLOCKS,
) -> tuple[MilestoneSpec, ...]:
    """All cumulative milestones and disjoint blocks on each requested axis, in a fixed order."""
    specs: list[MilestoneSpec] = []
    for axis in axes:
        specs.extend(MilestoneSpec(axis=axis, milestone=m) for m in values)
        specs.extend(MilestoneSpec(axis=axis, block=b) for b in blocks)
    return tuple(specs)


def primary_milestone() -> MilestoneSpec:
    """Historical primary endpoint; the reduced design uses reduced.primary_milestone."""
    return MilestoneSpec(axis=AXIS_CALENDAR_DAYS, milestone=200)
