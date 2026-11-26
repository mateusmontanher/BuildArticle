"""G6 Phase II: one bounded statistical-assisted reconciliation rule over S0 (PROPOSED).

The rule reads the *raw* aggregated event-subject state and the causal, pre-event S0
history of the reference tokens that the subject's own evidence cites. It never replaces
the raw state, never changes a projected observation, never multiplies or averages token
probabilities, and never feeds anything back into S0. Its only outputs are a separate
``AuxiliaryRecord`` per event-subject and aggregate comparison counts.

S0 is the Beta(1,1)-smoothed historical correctness of a (student, NFC surface) key. It
is *not* a calibrated probability that a subject was correctly realized; ``s0_min_p`` is a
conservative descriptive summary of the hardest cited token, not a subject probability.
The reference is selected after the response, so S0 attached to it is not a prospective
pre-response feature. S1 is a historical control and is rejected here.

Refinements relative to the proposal (documented in
``docs/g6_phase2_s0_reconciliation_spec.md``):

* positions are taken only from occurrences whose state equals the aggregated raw state
  (so, e.g., the easy history of a token cited for a minority CORRECT occurrence cannot
  "contradict" a precedence-winning ERROR occurrence);
* temporal provenance must bind to the event (``pre_event:<event_id>[|detail]``) and one
  event must use a single snapshot;
* the frequency breakdown uses fixed pre-registered support bands aligned with the G6.1-S
  diagnostics thresholds (1, 3, 5, 10, 20) instead of data-dependent quantiles.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from collections.abc import Iterable
from dataclasses import dataclass
from enum import StrEnum
from typing import Any, Literal

from buildarticle.data.c064.g6.aggregation import EventSubject
from buildarticle.data.c064.g6.evidence import HistoricalProbability
from buildarticle.data.c064.g6.policies import Observation, Policy, State, project
from buildarticle.data.c064.g6.ranking import NORMALIZATION_VERSION

RECONCILIATION_VERSION = "g6-s0-reconciliation-v1-PROPOSED"
SOFT_LABEL_METHOD = "g6-s0-one-minus-min-p-v1-EXPERIMENTAL"
PROVENANCE_PREFIX = "pre_event:"

# Pre-registered constants (fixed before any evaluation).
K_MIN = 5
P_LOW = 0.5
P_HIGH = 0.9
SENSITIVITY_K_MIN = (3, 5, 10)
# (lower, upper inclusive or None, label); aligned with the G6.1-S support thresholds.
SUPPORT_BANDS: tuple[tuple[int, int | None, str], ...] = (
    (0, 0, "n=0"),
    (1, 2, "n=1-2"),
    (3, 4, "n=3-4"),
    (5, 9, "n=5-9"),
    (10, 19, "n=10-19"),
    (20, None, "n>=20"),
)
NO_POSITIONS_BAND = "no_positions"
_TOLERANCE = 1e-12
_SUPPORTED = (State.ERROR_SUPPORTED, State.CORRECT_SUPPORTED)


class Signal(StrEnum):
    NONE = "NONE"
    HISTORICALLY_DIFFICULT = "HISTORICALLY_DIFFICULT"
    HISTORICALLY_EASY = "HISTORICALLY_EASY"
    MIXED = "MIXED"


class EvidenceBasis(StrEnum):
    DIRECT = "DIRECT"
    RELATIONAL = "RELATIONAL"
    NONE = "NONE"


class Condition(StrEnum):
    A = "A_SEMANTIC_ONLY"
    B = "B_ABSTAIN_PARTIAL"
    C = "C_STATISTICAL_ASSISTED"


@dataclass(frozen=True)
class Parameters:
    k_min: int = K_MIN
    p_low: float = P_LOW
    p_high: float = P_HIGH

    def __post_init__(self) -> None:
        if self.k_min < 1 or not 0 <= self.p_low < self.p_high <= 1:
            raise ValueError("invalid reconciliation parameters")


@dataclass(frozen=True)
class AuxiliaryRecord:
    """Statistical side-record; never a semantic state and never a projected observation."""

    event_id: str
    subject_id: str
    raw_state: State
    assessable: bool
    evidence_basis: EvidenceBasis
    evidence_positions_used: tuple[int, ...]
    support_min_n: int | None
    cold_start: bool
    s0_min_p: float | None  # conservative summary of cited tokens, NOT a subject probability
    s0_signal: Signal
    signal_reason: str
    contradiction: bool
    contradiction_kind: str | None
    experimental_soft_label: float | None
    soft_label_method: str | None
    parameters: Parameters
    rule_version: str = RECONCILIATION_VERSION

    def __post_init__(self) -> None:
        if (self.experimental_soft_label is None) != (self.soft_label_method is None):
            raise ValueError("soft label and method must appear together")
        if self.experimental_soft_label is not None and (
            self.raw_state is not State.AMBIGUOUS
            or not self.assessable
            or self.s0_signal is Signal.NONE
            or not 0 <= self.experimental_soft_label <= 1
        ):
            raise ValueError("soft label only for assessable AMBIGUOUS rows with a signal")
        if self.contradiction != (self.contradiction_kind is not None):
            raise ValueError("contradiction flag and kind must appear together")
        if self.contradiction and self.raw_state not in _SUPPORTED:
            raise ValueError("contradiction applies only to supported raw states")
        if bool(self.evidence_positions_used) == (self.evidence_basis is EvidenceBasis.NONE):
            raise ValueError("evidence basis inconsistent with positions")


def assert_causal_history(
    history: tuple[HistoricalProbability, ...], *, event_id: str | None = None
) -> None:
    """Fail closed unless every record is a pre-event S0 snapshot with the common prior.

    With ``event_id`` the provenance must be ``pre_event:<event_id>`` optionally followed by
    ``|detail``, and all records of the event must share one snapshot.
    """
    positions = [h.position for h in history]
    if len(set(positions)) != len(positions):
        raise ValueError("duplicate history position")
    for record in history:
        if record.representation != "S0":
            raise ValueError("only S0 may enter reconciliation; S1 is a historical control")
        if record.normalization_version != NORMALIZATION_VERSION:
            raise ValueError("history normalization differs from the approved S0 key")
        provenance = record.temporal_provenance
        if not provenance.startswith(PROVENANCE_PREFIX):
            raise ValueError("non-causal temporal provenance (pre_event snapshot required)")
        if event_id is not None:
            bound = f"{PROVENANCE_PREFIX}{event_id}"
            if provenance != bound and not provenance.startswith(bound + "|"):
                raise ValueError("history snapshot not bound to this event")
        c, f = record.correct_count, record.incorrect_count
        if c < 0 or f < 0:
            raise ValueError("negative support")
        if abs(record.probability_correct - (c + 1) / (c + f + 2)) > _TOLERANCE:
            raise ValueError("probability differs from (C+1)/(C+F+2)")
    if event_id is not None and len({h.temporal_provenance for h in history}) > 1:
        raise ValueError("one event must use a single pre-event snapshot")


def _positions(subject: EventSubject) -> tuple[EvidenceBasis, tuple[int, ...]]:
    winning = [o for o in subject.occurrences if o.state is subject.state]
    direct = sorted({p for o in winning for p in o.direct_positions})
    if direct:
        return EvidenceBasis.DIRECT, tuple(direct)
    relational = sorted({p for o in winning for p in o.relational_positions})
    if relational:
        return EvidenceBasis.RELATIONAL, tuple(relational)
    return EvidenceBasis.NONE, ()


def _record(
    subject: EventSubject, history: dict[int, HistoricalProbability], params: Parameters
) -> AuxiliaryRecord:
    basis, used = _positions(subject)
    missing = [p for p in used if p not in history]
    if missing:
        raise ValueError(f"no S0 history for evidence positions {missing}")
    records = [history[p] for p in used]
    support = min((h.correct_count + h.incorrect_count for h in records), default=None)
    cold = any(h.correct_count + h.incorrect_count == 0 for h in records)
    min_p = min((h.probability_correct for h in records), default=None)
    if not used:
        signal, reason = Signal.NONE, "no_evidence_positions"
    elif cold:
        signal, reason = Signal.NONE, "cold_start"
    elif support is not None and support < params.k_min:
        signal, reason = Signal.NONE, "support_below_k_min"
    elif min_p is not None and min_p <= params.p_low:
        signal, reason = Signal.HISTORICALLY_DIFFICULT, "min_p_at_or_below_p_low"
    elif min_p is not None and min_p >= params.p_high:
        signal, reason = Signal.HISTORICALLY_EASY, "all_p_at_or_above_p_high"
    else:
        signal, reason = Signal.MIXED, "between_thresholds"
    kind: str | None = None
    if subject.state is State.ERROR_SUPPORTED and signal is Signal.HISTORICALLY_EASY:
        kind = "ERROR_SUPPORTED_ON_HISTORICALLY_EASY"
    elif subject.state is State.CORRECT_SUPPORTED and signal is Signal.HISTORICALLY_DIFFICULT:
        kind = "CORRECT_SUPPORTED_ON_HISTORICALLY_DIFFICULT"
    soft: float | None = None
    if (
        subject.state is State.AMBIGUOUS
        and subject.assessable
        and signal is not Signal.NONE
        and min_p is not None
    ):
        soft = min(1.0, max(0.0, 1.0 - min_p))
    return AuxiliaryRecord(
        event_id=subject.event_id,
        subject_id=subject.subject_id,
        raw_state=subject.state,
        assessable=subject.assessable,
        evidence_basis=basis,
        evidence_positions_used=used,
        support_min_n=support,
        cold_start=cold,
        s0_min_p=min_p,
        s0_signal=signal,
        signal_reason=reason,
        contradiction=kind is not None,
        contradiction_kind=kind,
        experimental_soft_label=soft,
        soft_label_method=SOFT_LABEL_METHOD if soft is not None else None,
        parameters=params,
    )


def reconcile_event(
    subjects: tuple[EventSubject, ...],
    history: tuple[HistoricalProbability, ...],
    params: Parameters | None = None,
) -> tuple[AuxiliaryRecord, ...]:
    """One auxiliary record per raw event-subject; raw states are returned untouched."""
    params = params or Parameters()
    if not subjects:
        return ()
    event_ids = {s.event_id for s in subjects}
    if len(event_ids) != 1:
        raise ValueError("subjects must belong to exactly one event")
    ids = [s.subject_id for s in subjects]
    if len(set(ids)) != len(ids):
        raise ValueError("duplicate subject in event")
    assert_causal_history(history, event_id=next(iter(event_ids)))
    by_position = {h.position: h for h in history}
    return tuple(_record(s, by_position, params) for s in subjects)


# ------------------------------------------------------------------- condition comparison


@dataclass(frozen=True)
class EventInput:
    subjects: tuple[EventSubject, ...]
    history: tuple[HistoricalProbability, ...]
    event_has_errors: bool


@dataclass(frozen=True)
class ConditionRow:
    subject: EventSubject
    event_has_errors: bool
    auxiliary: AuxiliaryRecord

    def __post_init__(self) -> None:
        aux, raw = self.auxiliary, self.subject
        if (aux.event_id, aux.subject_id, aux.raw_state, aux.assessable) != (
            raw.event_id,
            raw.subject_id,
            raw.state,
            raw.assessable,
        ):
            raise ValueError("auxiliary record does not match its raw event-subject")


def condition_rows(
    events: Iterable[EventInput], params: Parameters | None = None
) -> tuple[ConditionRow, ...]:
    rows: list[ConditionRow] = []
    for event in events:
        records = reconcile_event(event.subjects, event.history, params)
        rows.extend(
            ConditionRow(s, event.event_has_errors, r)
            for s, r in zip(event.subjects, records, strict=True)
        )
    return tuple(rows)


def support_band(support_min_n: int | None) -> str:
    if support_min_n is None:
        return NO_POSITIONS_BAND
    for lower, upper, label in SUPPORT_BANDS:
        if support_min_n >= lower and (upper is None or support_min_n <= upper):
            return label
    raise ValueError("negative support")


def _semantic_only(state: State) -> Literal[0, 1] | None:
    return 1 if state is State.ERROR_SUPPORTED else 0 if state is State.CORRECT_SUPPORTED else None


class _Cell:
    def __init__(self) -> None:
        self.counts: Counter[str] = Counter()
        self.signals: Counter[str] = Counter()
        self.soft_sum = 0.0

    def add(self, row: ConditionRow) -> None:
        raw, aux = row.subject, row.auxiliary
        a = _semantic_only(raw.state)
        b = project(
            Observation(raw.subject_id, raw.state, raw.assessable),
            Policy.ABSTAIN_PARTIAL,
            event_has_errors=row.event_has_errors,
        )
        c_hard = project(
            Observation(raw.subject_id, raw.state, raw.assessable),
            Policy.ABSTAIN,
            event_has_errors=row.event_has_errors,
        )
        if c_hard != a:  # invariant: statistics never alter a hard outcome
            raise AssertionError("condition C hard projection diverged from semantic states")
        self.counts["rows"] += 1
        self.counts["a_decided"] += a is not None
        self.counts["b_observed"] += b is not None
        self.counts["c_hard_observed"] += c_hard is not None
        self.counts["ambiguous_assessable"] += raw.state is State.AMBIGUOUS and raw.assessable
        self.counts["cold_start"] += aux.cold_start
        self.counts["contradictions"] += aux.contradiction
        self.signals[aux.s0_signal.value] += 1
        if aux.experimental_soft_label is not None:
            if c_hard is not None:
                raise AssertionError("soft label attached to a row with a hard outcome")
            self.counts["c_soft_labelled"] += 1
            self.soft_sum += aux.experimental_soft_label

    def finish(self) -> dict[str, Any]:
        k = self.counts
        rows = k["rows"]

        def rate(x: int) -> float | None:
            return x / rows if rows else None

        cov_a, cov_b = rate(k["a_decided"]), rate(k["b_observed"])
        cov_c = rate(k["c_hard_observed"])
        cov_aug = rate(k["c_hard_observed"] + k["c_soft_labelled"])
        amb = k["ambiguous_assessable"]
        return {
            "rows": rows,
            "A_semantic_only": {"decided": k["a_decided"], "coverage": cov_a},
            "B_abstain_partial": {"observed": k["b_observed"], "coverage": cov_b},
            "C_statistical_assisted": {
                "hard_observed_abstain": k["c_hard_observed"],
                "hard_coverage": cov_c,
                "hard_outcome_changes_due_to_statistics": 0,
                "soft_labelled_rows_reported_separately": k["c_soft_labelled"],
                "soft_label_mean": (
                    self.soft_sum / k["c_soft_labelled"] if k["c_soft_labelled"] else None
                ),
                "augmented_coverage_not_observations": cov_aug,
                "soft_label_eligibility_among_ambiguous_assessable": (
                    k["c_soft_labelled"] / amb if amb else None
                ),
            },
            "coverage_delta": {
                "B_minus_A": None if cov_a is None or cov_b is None else cov_b - cov_a,
                "C_augmented_minus_A": None if cov_a is None or cov_aug is None else cov_aug - cov_a,
                "C_augmented_minus_B": None if cov_b is None or cov_aug is None else cov_aug - cov_b,
            },
            "signals": {s.value: self.signals[s.value] for s in Signal},
            "cold_start_rows": k["cold_start"],
            "contradiction_rows_flagged_for_review": k["contradictions"],
        }


def compare_conditions(rows: Iterable[ConditionRow]) -> dict[str, Any]:
    """Matched A/B/C counts over the same raw rows; aggregate only, no event identifiers."""
    materialized = list(rows)
    identities = [(r.subject.event_id, r.subject.subject_id) for r in materialized]
    if len(set(identities)) != len(identities):
        raise ValueError("duplicate event-subject row")
    params = {r.auxiliary.parameters for r in materialized}
    if len(params) > 1:
        raise ValueError("rows mix reconciliation parameters")
    overall = _Cell()
    by_band: dict[str, _Cell] = defaultdict(_Cell)
    by_subject: dict[str, _Cell] = defaultdict(_Cell)
    contradiction_kinds: Counter[str] = Counter()
    for row in materialized:
        overall.add(row)
        by_band[support_band(row.auxiliary.support_min_n)].add(row)
        by_subject[row.subject.subject_id].add(row)
        if row.auxiliary.contradiction_kind:
            contradiction_kinds[row.auxiliary.contradiction_kind] += 1
    band_order = [label for _, _, label in SUPPORT_BANDS] + [NO_POSITIONS_BAND]
    used = next(iter(params)) if params else Parameters()
    return {
        "version": RECONCILIATION_VERSION,
        "status": "EXPERIMENTAL_NOT_A_POLICY_DECISION",
        "parameters": {"k_min": used.k_min, "p_low": used.p_low, "p_high": used.p_high},
        "conditions": [c.value for c in Condition],
        "overall": overall.finish(),
        "contradiction_kinds": dict(sorted(contradiction_kinds.items())),
        "by_support_band": {b: by_band[b].finish() for b in band_order if b in by_band},
        "by_subject": {s: c.finish() for s, c in sorted(by_subject.items())},
    }


def sensitivity_analysis(
    events: Iterable[EventInput], k_values: tuple[int, ...] = SENSITIVITY_K_MIN
) -> dict[str, Any]:
    """Minimal pre-registered sensitivity: k_min only, p_low/p_high fixed."""
    if not k_values or any(k not in SENSITIVITY_K_MIN for k in k_values):
        raise ValueError("sensitivity grid is restricted to k_min in {3, 5, 10}")
    materialized = list(events)
    result: dict[str, Any] = {}
    for k in k_values:
        summary = compare_conditions(condition_rows(materialized, Parameters(k_min=k)))
        result[f"k_min={k}"] = {
            "overall": summary["overall"],
            "by_support_band": summary["by_support_band"],
        }
    return {"version": RECONCILIATION_VERSION, "grid": result}
