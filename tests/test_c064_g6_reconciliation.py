"""Synthetic checks for the proposed S0 reconciliation rule; no real student data."""

from __future__ import annotations

import pytest

from buildarticle.data.c064.g6.aggregation import EventSubject, Occurrence, aggregate
from buildarticle.data.c064.g6.evidence import HistoricalProbability
from buildarticle.data.c064.g6.policies import State
from buildarticle.data.c064.g6.ranking import NORMALIZATION_VERSION
from buildarticle.data.c064.g6.reconciliation import (
    RECONCILIATION_VERSION,
    AuxiliaryRecord,
    ConditionRow,
    EventInput,
    EvidenceBasis,
    Parameters,
    Signal,
    assert_causal_history,
    compare_conditions,
    condition_rows,
    reconcile_event,
    sensitivity_analysis,
    support_band,
)

EVENT = "evt-synthetic-001"


def hist(position: int, correct: int, incorrect: int, event: str = EVENT) -> HistoricalProbability:
    return HistoricalProbability(
        position,
        correct,
        incorrect,
        (correct + 1) / (correct + incorrect + 2),
        "S0",
        NORMALIZATION_VERSION,
        f"pre_event:{event}",
    )


def occ(subject: str, state: State, direct: tuple[int, ...] = (), relational: tuple[int, ...] = (),
        assessable: bool = True) -> Occurrence:
    return Occurrence(subject, state, assessable, direct, relational, "", "synthetic|v1")


def subjects(*occurrences: Occurrence, extra: tuple[str, ...] = ()) -> tuple[EventSubject, ...]:
    names = tuple(dict.fromkeys(o.subject_id for o in occurrences)) + extra
    return aggregate(EVENT, names, occurrences, token_count=4)


# Position 0: hard (n=10, p=0.25); 1: easy (n=20, p=21/22); 2: cold; 3: thin support (n=2).
HISTORY = (hist(0, 2, 8), hist(1, 20, 0), hist(2, 0, 0), hist(3, 2, 0))


def test_supported_states_never_changed_and_contradiction_flagged() -> None:
    rows = subjects(
        occ("err", State.ERROR_SUPPORTED, (1,)),
        occ("cor", State.CORRECT_SUPPORTED, (0,)),
    )
    records = reconcile_event(rows, HISTORY)
    assert [r.raw_state for r in records] == [s.state for s in rows]
    err, cor = records
    assert err.s0_signal is Signal.HISTORICALLY_EASY and err.contradiction
    assert err.contradiction_kind == "ERROR_SUPPORTED_ON_HISTORICALLY_EASY"
    assert cor.s0_signal is Signal.HISTORICALLY_DIFFICULT and cor.contradiction
    assert err.experimental_soft_label is None and cor.experimental_soft_label is None
    assert err.rule_version == RECONCILIATION_VERSION
    summary = compare_conditions(condition_rows((EventInput(rows, HISTORY, True),)))
    c = summary["overall"]["C_statistical_assisted"]
    assert c["hard_outcome_changes_due_to_statistics"] == 0
    assert c["hard_observed_abstain"] == summary["overall"]["A_semantic_only"]["decided"] == 2
    assert summary["overall"]["contradiction_rows_flagged_for_review"] == 2


def test_no_contradiction_when_signal_agrees() -> None:
    rows = subjects(occ("err", State.ERROR_SUPPORTED, (0,)), occ("cor", State.CORRECT_SUPPORTED, (1,)))
    assert not any(r.contradiction for r in reconcile_event(rows, HISTORY))


def test_cold_start_gives_none_and_no_soft_label() -> None:
    (record,) = reconcile_event(subjects(occ("amb", State.AMBIGUOUS, (2, 0))), HISTORY)
    assert record.cold_start and record.s0_signal is Signal.NONE
    assert record.signal_reason == "cold_start" and record.experimental_soft_label is None
    assert record.support_min_n == 0


def test_support_below_k_min_gives_none_and_sensitivity_changes() -> None:
    rows = subjects(occ("amb", State.AMBIGUOUS, (3,)))
    (default,) = reconcile_event(rows, HISTORY)
    assert default.s0_signal is Signal.NONE and default.signal_reason == "support_below_k_min"
    (relaxed,) = reconcile_event(rows, HISTORY, Parameters(k_min=2))
    assert relaxed.s0_signal is Signal.MIXED  # p = 3/4 between thresholds
    grid = sensitivity_analysis((EventInput(rows, HISTORY, False),))["grid"]
    assert set(grid) == {"k_min=3", "k_min=5", "k_min=10"}
    with pytest.raises(ValueError, match="restricted"):
        sensitivity_analysis((EventInput(rows, HISTORY, False),), k_values=(4,))


def test_only_subject_evidence_positions_are_used() -> None:
    # The hard token at position 0 is elsewhere in the sentence; it must not matter.
    (record,) = reconcile_event(subjects(occ("amb", State.AMBIGUOUS, (1,))), HISTORY)
    assert record.evidence_positions_used == (1,)
    assert record.s0_min_p == pytest.approx(21 / 22)
    assert record.s0_signal is Signal.HISTORICALLY_EASY
    assert record.experimental_soft_label == pytest.approx(1 - 21 / 22)
    # Direct positions take priority over relational ones.
    (direct,) = reconcile_event(subjects(occ("amb", State.AMBIGUOUS, (1,), (0,))), HISTORY)
    assert direct.evidence_basis is EvidenceBasis.DIRECT and direct.evidence_positions_used == (1,)
    (rel,) = reconcile_event(subjects(occ("amb", State.AMBIGUOUS, (), (0,))), HISTORY)
    assert rel.evidence_basis is EvidenceBasis.RELATIONAL and rel.s0_min_p == pytest.approx(0.25)


def test_positions_come_only_from_occurrences_of_the_winning_state() -> None:
    rows = subjects(
        occ("s", State.ERROR_SUPPORTED, (0,)),
        occ("s", State.CORRECT_SUPPORTED, (1,)),
    )
    (record,) = reconcile_event(rows, HISTORY)
    assert record.raw_state is State.ERROR_SUPPORTED
    assert record.evidence_positions_used == (0,) and not record.contradiction


def test_soft_label_only_for_assessable_ambiguous() -> None:
    rows = subjects(
        occ("amb", State.AMBIGUOUS, (0,)),
        occ("na", State.AMBIGUOUS, (0,), assessable=False),
        occ("cor", State.CORRECT_SUPPORTED, (0,)),
        extra=("unobs",),
    )
    amb, na, cor, unobs = reconcile_event(rows, HISTORY)
    assert amb.experimental_soft_label == pytest.approx(0.75)
    assert amb.soft_label_method is not None
    assert na.experimental_soft_label is None and cor.experimental_soft_label is None
    assert unobs.evidence_basis is EvidenceBasis.NONE and unobs.s0_signal is Signal.NONE
    with pytest.raises(ValueError, match="soft label only"):
        AuxiliaryRecord(
            EVENT, "cor", State.CORRECT_SUPPORTED, True, EvidenceBasis.DIRECT, (0,), 10, False,
            0.25, Signal.HISTORICALLY_DIFFICULT, "x", False, None, 0.75, "m", Parameters(),
        )


def test_non_causal_or_foreign_history_rejected() -> None:
    rows = subjects(occ("amb", State.AMBIGUOUS, (0,)))
    post = HistoricalProbability(0, 2, 8, 0.25, "S0", NORMALIZATION_VERSION, f"post_event:{EVENT}")
    with pytest.raises(ValueError, match="non-causal"):
        reconcile_event(rows, (post,))
    with pytest.raises(ValueError, match="bound"):
        reconcile_event(rows, (hist(0, 2, 8, event="other"),))
    mixed = HistoricalProbability(
        1, 20, 0, 21 / 22, "S0", NORMALIZATION_VERSION, f"pre_event:{EVENT}|b"
    )
    with pytest.raises(ValueError, match="single"):
        reconcile_event(rows, (hist(0, 2, 8), mixed))
    s1 = HistoricalProbability(0, 2, 8, 0.25, "S1", NORMALIZATION_VERSION, f"pre_event:{EVENT}")
    with pytest.raises(ValueError, match="S1"):
        reconcile_event(rows, (s1,))
    with pytest.raises(ValueError, match="no S0 history"):
        reconcile_event(rows, (hist(1, 20, 0),))
    assert_causal_history(HISTORY, event_id=EVENT)


def test_probability_mismatch_rejected() -> None:
    tampered = hist(0, 2, 8)
    object.__setattr__(tampered, "probability_correct", 0.3)
    with pytest.raises(ValueError, match=r"\(C\+1\)"):
        assert_causal_history((tampered,))


def test_condition_comparison_counts_and_breakdowns() -> None:
    rows = subjects(
        occ("s1", State.ERROR_SUPPORTED, (1,)),
        occ("s2", State.AMBIGUOUS, (0,)),
        occ("s3", State.CORRECT_SUPPORTED, (2,)),
        extra=("s4",),
    )
    summary = compare_conditions(condition_rows((EventInput(rows, HISTORY, True),)))
    overall = summary["overall"]
    assert overall["rows"] == 4
    assert overall["A_semantic_only"]["coverage"] == 0.5
    assert overall["B_abstain_partial"]["coverage"] == 0.25
    c = overall["C_statistical_assisted"]
    assert c["soft_labelled_rows_reported_separately"] == 1
    assert c["soft_label_mean"] == pytest.approx(0.75)
    assert c["augmented_coverage_not_observations"] == 0.75
    assert overall["coverage_delta"]["B_minus_A"] == pytest.approx(-0.25)
    assert overall["coverage_delta"]["C_augmented_minus_A"] == pytest.approx(0.25)
    assert set(summary["by_support_band"]) == {"n>=20", "n=10-19", "n=0", "no_positions"}
    assert summary["by_subject"]["s2"]["C_statistical_assisted"][
        "soft_labelled_rows_reported_separately"
    ] == 1
    assert EVENT not in repr(summary)
    with pytest.raises(ValueError, match="duplicate"):
        rec = reconcile_event(rows, HISTORY)
        compare_conditions((ConditionRow(rows[0], True, rec[0]),) * 2)
    with pytest.raises(ValueError, match="does not match"):
        ConditionRow(rows[1], True, rec[0])


def test_support_band_labels() -> None:
    assert [support_band(n) for n in (None, 0, 2, 3, 5, 10, 25)] == [
        "no_positions", "n=0", "n=1-2", "n=3-4", "n=5-9", "n=10-19", "n>=20",
    ]
