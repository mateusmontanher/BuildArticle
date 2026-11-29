"""Deterministic causal state engine for student x subject histories (pure; no I/O).

Execution contract (C1-B, C1-E, C1-F):

* A causal batch is the set of a student's attempts at one exact ``days`` coordinate. Stable
  IDs only serialise rows inside a batch; they never establish precedence.
* For each batch, in increasing ``days``: (1) freeze the pre-batch state of every subject;
  (2) emit a snapshot for every supervised exposure of the batch from the frozen state only;
  (3) only then apply, atomically, the batch's exposures (E* recency), eligible durations (T)
  and primary outcomes (alpha counters and V transitions).
* Exposures without a primary outcome update E* and T, never alpha or V.
* V transitions: the non-empty outcome groups of one subject (outcomes at one exact
  ``days``) form a sequence; a boundary between consecutive groups is an identifiable
  transition only when both groups hold exactly one outcome. Tied outcomes enter ``n`` but
  create no transition, and no bridge skips a tied group.

All accumulators are order-independent inside a batch: durations are summed as exact
fractions and ``days`` differences use exact decimals, so permuting serialisation order
cannot change any value.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from decimal import Decimal
from fractions import Fraction

from buildarticle.data.c2 import features as fx
from buildarticle.data.c2.features import FeatureValues


class IntegrityError(ValueError):
    """Input violates the causal-history contract (duplicate key, bad outcome, time reversal)."""


@dataclass(frozen=True, slots=True)
class Exposure:
    """One confirmed P30 exposure of one attempt to one subject (the observation grain)."""

    event_id: str
    subject_id: str
    days: Decimal | None
    """Exact source coordinate; ``None`` marks an attempt without admissible position."""
    duration: float | None
    """Effective attempt duration in seconds after the C1.1 overlay; ``None`` = originally null."""
    duration_imputed: bool
    y: int | None
    """Primary outcome (1 error, 0 correct) or ``None`` when no primary outcome exists."""


@dataclass(slots=True)
class SubjectState:
    """Sufficient statistics of one student x subject causal prefix."""

    n_exposures: int = 0
    last_exposure_days: Decimal | None = None
    n_outcomes: int = 0
    n_errors: int = 0
    n_outcome_groups: int = 0
    last_group_size: int = 0
    last_group_value: int | None = None
    n_valid_transitions: int = 0
    n_alternations: int = 0
    n_tie_excluded_boundaries: int = 0
    n_response_times: int = 0
    sum_response_times: Fraction = field(default_factory=Fraction)
    n_imputed_response_times: int = 0

    def close_outcome_group(self, outcomes: list[int]) -> None:
        """Fold one exact-time group of primary outcomes into the counters."""
        size = len(outcomes)
        if size == 0:
            return
        if self.n_outcome_groups > 0:
            if self.last_group_size == 1 and size == 1:
                self.n_valid_transitions += 1
                self.n_alternations += int(self.last_group_value != outcomes[0])
            else:
                self.n_tie_excluded_boundaries += 1
        self.n_outcome_groups += 1
        self.n_outcomes += size
        self.n_errors += sum(outcomes)
        self.last_group_size = size
        self.last_group_value = outcomes[0] if size == 1 else None


@dataclass(frozen=True, slots=True)
class Snapshot:
    """Frozen pre-batch state of one supervised exposure plus its target."""

    event_id: str
    subject_id: str
    days: Decimal
    batch_index: int
    y: int | None
    """Primary outcome; ``None`` only for exposure-only snapshots (``emit_all=True``, V0)."""
    n_exposures: int
    last_exposure_days: Decimal | None
    delta_days: float | None
    n_outcomes: int
    n_errors: int
    n_outcome_groups: int
    n_valid_transitions: int
    n_alternations: int
    n_tie_excluded_boundaries: int
    n_internal_tied_outcomes: int
    n_response_times: int
    sum_response_times: Fraction
    n_imputed_response_times: int

    def features(self, *, prior: float, m: float, h: float) -> FeatureValues:
        v, v_status = fx.v_raw(self.n_outcomes, self.n_valid_transitions, self.n_alternations)
        t, t_status = fx.t_raw(self.n_response_times, self.sum_response_times)
        return FeatureValues(
            alpha=fx.alpha(self.n_errors, self.n_outcomes, prior, m),
            alpha_status=fx.alpha_status(self.n_outcomes),
            e_star=fx.e_star(self.delta_days, h),
            e_status=fx.e_status(self.n_exposures),
            v=v,
            v_status=v_status,
            v_corrected=fx.v_corrected(v, v_status, self.n_outcomes, self.n_errors),
            t=t,
            t_status=t_status,
        )


def _snapshot(state: SubjectState, exposure: Exposure, days: Decimal, batch: int) -> Snapshot:
    delta: float | None = None
    if state.last_exposure_days is not None:
        diff = days - state.last_exposure_days
        if diff < 0:
            raise IntegrityError("negative elapsed time since the last exposure")
        delta = float(diff)
    internal = state.n_outcomes - state.n_outcome_groups
    return Snapshot(
        event_id=exposure.event_id,
        subject_id=exposure.subject_id,
        days=days,
        batch_index=batch,
        y=exposure.y,
        n_exposures=state.n_exposures,
        last_exposure_days=state.last_exposure_days,
        delta_days=delta,
        n_outcomes=state.n_outcomes,
        n_errors=state.n_errors,
        n_outcome_groups=state.n_outcome_groups,
        n_valid_transitions=state.n_valid_transitions,
        n_alternations=state.n_alternations,
        n_tie_excluded_boundaries=state.n_tie_excluded_boundaries,
        n_internal_tied_outcomes=internal,
        n_response_times=state.n_response_times,
        sum_response_times=state.sum_response_times,
        n_imputed_response_times=state.n_imputed_response_times,
    )


@dataclass(frozen=True, slots=True)
class StudentReplay:
    snapshots: list[Snapshot]
    states: dict[str, SubjectState]
    unplaced: list[Exposure]
    batches: int


def replay_student(
    exposures: Iterable[Exposure],
    batch_index: Mapping[Decimal, int] | None = None,
    *,
    emit_all: bool = False,
) -> StudentReplay:
    """Replay one student's confirmed exposures through the atomic batch protocol.

    ``batch_index`` maps each exact ``days`` coordinate to the student's causal batch number
    (computed on the full attempt ledger); by default batches are ranked among ``exposures``.

    By default (C2 training) a snapshot is emitted only for supervised exposures. With
    ``emit_all=True`` (V0 validation) every placed exposure receives its frozen pre-batch
    snapshot, so the set of prediction inputs never depends on outcome availability; the
    state updates are identical in both modes.
    """
    seen: set[tuple[str, str]] = set()
    batches: dict[Decimal, list[Exposure]] = defaultdict(list)
    unplaced: list[Exposure] = []
    for item in exposures:
        key = (item.event_id, item.subject_id)
        if key in seen:
            raise IntegrityError("duplicate (event, subject) exposure")
        seen.add(key)
        if item.y not in (None, 0, 1):
            raise IntegrityError("primary outcome must be 0, 1 or None")
        if item.duration is not None and item.duration < 0:
            raise IntegrityError("negative duration must be overlaid before the engine")
        if item.duration_imputed and item.duration is None:
            raise IntegrityError("imputed duration without a value")
        if item.days is None or not item.days.is_finite():
            unplaced.append(item)
        else:
            batches[item.days].append(item)
    ordered = sorted(batches)
    ranks = batch_index or {d: i for i, d in enumerate(ordered, start=1)}
    states: dict[str, SubjectState] = {}
    snapshots: list[Snapshot] = []
    empty = SubjectState()
    for days in ordered:
        members = sorted(batches[days], key=lambda e: (e.event_id, e.subject_id))
        batch = ranks[days]
        # (1)-(2) every snapshot of the batch reads the frozen pre-batch state only.
        for item in members:
            if emit_all or item.y is not None:
                snapshots.append(_snapshot(states.get(item.subject_id, empty), item, days, batch))
        # (3) atomic post-batch update.
        outcomes: dict[str, list[int]] = defaultdict(list)
        for item in members:
            state = states.setdefault(item.subject_id, SubjectState())
            state.n_exposures += 1
            state.last_exposure_days = days
            if item.duration is not None:
                state.n_response_times += 1
                state.sum_response_times += Fraction(item.duration)
                state.n_imputed_response_times += int(item.duration_imputed)
            if item.y is not None:
                outcomes[item.subject_id].append(item.y)
        for subject in sorted(outcomes):
            states[subject].close_outcome_group(sorted(outcomes[subject]))
    return StudentReplay(snapshots, states, unplaced, len(ordered))
