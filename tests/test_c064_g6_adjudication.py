from fractions import Fraction

import pytest

from buildarticle.data.c064.g6 import adjudication as adj


def test_classifier_accounting_matches_protocol_v1_numbers() -> None:
    acc = adj.classifier_accounting()
    assert acc["per_model"]["nominal_inferences"] == 431
    assert acc["per_model"]["retry_allowance"] == 44
    assert acc["per_model"]["attempt_cap"] == 475
    assert acc["nominal_inferences_total"] == 862
    assert acc["attempt_cap_total"] == 950


def test_jev_questions_are_counted_inside_one_request() -> None:
    assert adj.jev_questions(0, False) == 2
    assert adj.jev_questions(4, False) == 10
    assert adj.jev_questions(10, True) == 34
    with pytest.raises(ValueError):
        adj.jev_questions(-1, True)


def test_adjudication_accounting_separates_request_types() -> None:
    acc = adj.adjudication_accounting()
    assert acc["total_units"] == 349
    assert acc["primary_requests"] == 698
    assert acc["request_types"]["medium_escalation_requests_cap"] == 2 * 53
    assert acc["request_types"]["retry_allowance"] == 70
    assert acc["request_upper_bound"] == 698 + 106 + 70
    assert acc["observation_family"]["s0_changed_statistical_assisted"] == (
        "statistical_assisted_separate"
    )
    assert acc["expected"]["api_usd"] < acc["worst_case"]["api_usd"]


def test_stage2_resends_stage1_and_worst_uses_max_tokens() -> None:
    s1, s2 = adj.unit_requests(adj.Effort.LOW, worst=True)
    assert s1.output_tokens == s2.output_tokens == adj.MAX_TOKENS[adj.Effort.LOW]
    assert s2.input_tokens > s1.input_tokens + s1.output_tokens
    e1, _ = adj.unit_requests(adj.Effort.LOW, worst=False)
    m1, _ = adj.unit_requests(adj.Effort.MEDIUM, worst=False)
    assert m1.output_tokens > e1.output_tokens


def test_quota_gate_reserve_band_and_decision() -> None:
    ok = adj.quota_gate(40, 100, 100)
    assert ok["decision"] == "PROCEED"
    stop = adj.quota_gate(80, 100, 100)
    assert stop["decision"] == "STOP_AND_PROPOSE_REDUCTION"
    with pytest.raises(ValueError):
        adj.quota_gate(1, 100, 100, reserve=Fraction(1, 10))


def test_minimum_units_floor() -> None:
    assert adj.minimum_probability_units() == 146


def _cells() -> list[adj.Cell]:
    return [
        adj.Cell("error|a", "agree", 90), adj.Cell("error|a", "disagree", 30),
        adj.Cell("error|b", "agree", 50), adj.Cell("error|b", "disagree", 10),
        adj.Cell("correct", "agree", 50), adj.Cell("correct", "disagree", 10),
    ]


def test_reduced_allocation_keeps_disagreement_and_agreement() -> None:
    out = adj.reduced_allocation(_cells(), 160)
    assert out["selected"] == 160
    by = {(c["stratum"], c["agreement"]): c for c in out["cells"]}
    for c in out["cells"]:
        assert c["n"] >= 2
    assert by[("error|a", "disagree")]["n"] == 30
    assert by[("correct", "disagree")]["n"] == 10
    assert by[("error|a", "agree")]["phase2_inclusion_probability"] != "1"


def test_reduced_allocation_full_and_floor() -> None:
    full = adj.reduced_allocation(_cells(), 1000)
    assert full["selected"] == 240
    with pytest.raises(ValueError):
        adj.reduced_allocation(_cells(), 100)


def test_checkpoint_key_is_stable_and_distinct() -> None:
    a = adj.checkpoint_key("fp", "u1", 1, adj.Effort.LOW, 1)
    assert a == adj.checkpoint_key("fp", "u1", 1, adj.Effort.LOW, 1)
    assert a != adj.checkpoint_key("fp", "u1", 2, adj.Effort.LOW, 1)
    assert a != adj.checkpoint_key("fp", "u1", 1, adj.Effort.MEDIUM, 1)
    with pytest.raises(ValueError):
        adj.checkpoint_key("fp", "u1", 3, adj.Effort.LOW, 1)
