"""Synthetic contract checks; no real student data."""

import pytest

from buildarticle.data.c064.g6.aggregation import Occurrence, aggregate, project_event
from buildarticle.data.c064.g6.evidence import (
    AttributionInput,
    AttributionResult,
    HistoricalProbability,
    Outcome,
    ReconciliationEvidence,
    SubjectEvidence,
    Token,
    validate_result,
)
from buildarticle.data.c064.g6.policies import Policy, State


def test_aggregation_preserves_conflicts_and_exposure() -> None:
    occurrences = (
        Occurrence("s", State.CORRECT_SUPPORTED, True, (0,), provenance="synthetic"),
        Occurrence("s", State.ERROR_SUPPORTED, True, (1,), (0,), provenance="synthetic"),
        Occurrence("s", State.AMBIGUOUS, True, (1,), interpretation="competing"),
    )
    rows = aggregate("event", ("s", "unobserved"), occurrences, token_count=2)
    assert rows[0].state is State.ERROR_SUPPORTED and rows[0].has_conflicting_states
    assert rows[0].occurrences == occurrences
    assert rows[1].exposed and rows[1].state is State.UNOBSERVED
    result = project_event(rows, Policy.ABSTAIN, event_has_errors=True)
    assert [row.value for row in result] == [1, None]
    assert result[0].raw.occurrences == occurrences
    with pytest.raises(ValueError, match="duplicate"):
        project_event((rows[0], rows[0]), Policy.ABSTAIN, event_has_errors=True)
    with pytest.raises(ValueError, match="technical"):
        aggregate("event", ("s",), (), token_count=2, technical_failure=True)
    with pytest.raises(ValueError, match="position"):
        aggregate("event", ("s",), (Occurrence("s", State.AMBIGUOUS, True, (3,)),), token_count=2)


def test_result_validation_and_separated_reconciliation() -> None:
    tokens = (Token(0, "a", "N", (), "root", None),)
    request = AttributionInput(tokens, (1,), "p", ("s",), None, "v1")
    evidence = SubjectEvidence("s", (0,), (), True, "evidence", State.ERROR_SUPPORTED)
    result = AttributionResult(
        Outcome.SUCCESS, (evidence,), (), False, False, False, False, "synthetic", "v1"
    )
    validate_result(request, result)
    history = HistoricalProbability(0, 1, 0, 2 / 3, "S0", "nfc-v1", "pre-event")
    combined = ReconciliationEvidence(result, (history,))
    assert combined.semantic_result is result and combined.experimental_estimate is None
    with pytest.raises(ValueError, match="beta"):
        HistoricalProbability(0, 1, 0, 0.9, "S0", "nfc-v1", "pre-event")
    with pytest.raises(ValueError, match="candidate"):
        validate_result(
            request,
            AttributionResult(
                Outcome.SUCCESS,
                (SubjectEvidence("other", (0,), (), True, "", State.ERROR_SUPPORTED),),
                (),
                False,
                False,
                False,
                False,
                "synthetic",
                "v1",
            ),
        )
    failure = AttributionResult(
        Outcome.TECHNICAL_FAILURE, (), (), False, False, False, False, "synthetic", "v1", "timeout"
    )
    with pytest.raises(ValueError, match="technical"):
        ReconciliationEvidence(failure, (history,))
