"""G6 Phase II cost/workload model: integer nano-USD arithmetic, no provider calls."""

from fractions import Fraction
from typing import Any

import pytest

from buildarticle.data import jev_adapter
from buildarticle.data.c064.g6 import economics as econ

PAYLOAD = econ.PayloadSizes(mean_bytes=12 * 1024, p90_bytes=20 * 1024, max_bytes=40 * 1024)
SCENARIOS = (
    econ.RoutingScenario("R1_exact_pattern_cache", 22079, 134980, "PRINCIPAL"),
    econ.RoutingScenario("R2_exact_cache_labelled_patterns_only", 21748, 128219, "SENSITIVITY"),
    econ.RoutingScenario("R3_exact_cache_preliminary_candidates_only", 21744, 128212,
                         "SENSITIVITY_ONLY_NOT_RECOMMENDED"),
)


def _projection(**overrides: Any) -> dict[str, Any]:
    kwargs: dict[str, Any] = {
        "correct_patterns": 7434,
        "usable_correct_events": 387754,
        "correct_semantic_fraction": Fraction(1, 2),
        "second_opinion_fraction": Fraction(1, 5),
        "payload": PAYLOAD,
        "throughput_requests_per_hour": {"jev": 600, "haiku_claude_code_agent": 120},
        "requests_per_quota_window": 400,
    }
    kwargs.update(overrides)
    return econ.production_projection(SCENARIOS, **kwargs)


def test_token_estimation_and_nano_usd_cost() -> None:
    assert econ.JEV.input_price_nano_usd_per_token == jev_adapter.PRICE_NANO_USD_PER_INPUT_TOKEN
    assert econ.tokens_for_bytes(12 * 1024) == 3072
    assert econ.tokens_for_bytes(10, Fraction(7, 20)) == 4  # ceil(3.5)
    assert econ.request_cost_nano(econ.JEV, 3072) == 3072 * 42 == 129_024
    assert econ.request_cost_nano(econ.JEV, 3072, 999) == 129_024  # output is free
    assert econ.request_cost_nano(econ.HAIKU, 10**6, 10**6) == 0
    assert econ.usd(58_576_896) == "0.058576896"
    assert econ.usd(3 * 10**9 + 7) == "3.000000007"


def test_request_plan_retries_and_successes() -> None:
    plan = econ.RequestPlan(100, Fraction(1, 10), Fraction(1, 20))
    assert plan.retry_allowance == 10
    assert plan.expected_attempts == 105
    assert plan.upper_bound_attempts == 110
    assert plan.expected_successes == 99  # floor(105 * 0.95)
    tight = econ.RequestPlan(100, Fraction(1, 50), Fraction(1, 10))
    assert tight.expected_attempts == 102  # retries limited by the allowance
    with pytest.raises(ValueError):
        econ.RequestPlan(-1)


def test_pilot_cost_arithmetic_and_ordering() -> None:
    plan = econ.RequestPlan(431)
    cost = econ.pilot_cost(plan, PAYLOAD, econ.JEV)
    expected_attempts = 431 + 22
    assert cost["expected"]["attempts"] == expected_attempts
    assert cost["expected"]["nano_usd"] == expected_attempts * 3072 * 42
    worst_tokens = econ.tokens_for_bytes(40 * 1024, Fraction(7, 20))
    assert cost["worst_case"]["nano_usd"] == (431 + 44) * worst_tokens * 42
    assert cost["worst_case"]["nano_usd"] >= cost["conservative"]["nano_usd"] >= (
        cost["expected"]["nano_usd"]
    )
    assert cost["ledger_reservation_upper_bound_nano_usd"] == 475 * jev_adapter.REQUEST_RESERVE
    assert isinstance(cost["expected"]["nano_usd"], int)


def test_haiku_is_quota_accounted_at_zero_dollars() -> None:
    cost = econ.pilot_cost(econ.RequestPlan(100), PAYLOAD, econ.HAIKU)
    assert cost["accounting"] == "subscription_quota_usd_0"
    assert cost["expected"]["nano_usd"] == cost["worst_case"]["nano_usd"] == 0
    assert cost["expected"]["quota_requests"] == 105
    per = econ.HAIKU.harness_overhead_tokens_per_request + 3072 + (
        econ.HAIKU.output_tokens_per_request
    )
    assert cost["expected"]["quota_harness_tokens"] == 105 * per
    assert cost["worst_case"]["quota_harness_tokens"] >= cost["expected"]["quota_harness_tokens"]
    with pytest.raises(ValueError):
        econ.ProviderSpec("bad", 5, monetary=False)


def test_production_volumes_match_routing_inputs() -> None:
    projection = _projection()
    correct_items = 3717
    for scenario in SCENARIOS:
        block = projection["scenarios"][scenario.name]
        assert block["error_pattern_calls"] == scenario.calls
        assert block["error_events_represented"] == scenario.events_covered
        assert block["items_total"] == scenario.calls + correct_items
        assert block["correct_events_represented_assumed_proportional"] == 387754 // 2
        strategies = block["strategies"]
        assert strategies["haiku_only"]["expected_nano_usd"] == 0
        assert strategies["jev_only"]["requests_total"] == scenario.calls + correct_items
        jev_leg = strategies["selective_second_opinion"]["legs"][1]
        assert jev_leg["requests"] == -(-(scenario.calls + correct_items) // 5)
        assert strategies["recommended_placeholder"]["status"].startswith("PLACEHOLDER")
        for s in strategies.values():
            assert s["worst_case_nano_usd"] >= s["conservative_upper_bound_nano_usd"] >= (
                s["expected_nano_usd"]
            )


def test_jev_only_cost_matches_hand_arithmetic() -> None:
    block = _projection()["scenarios"]["R1_exact_pattern_cache"]
    items = 22079 + 3717
    expected_attempts = items + -(-items // 20)
    assert block["strategies"]["jev_only"]["expected_nano_usd"] == expected_attempts * 3072 * 42


def test_budget_arithmetic_is_monotonic() -> None:
    def r1_expected(**overrides: Any) -> int:
        block = _projection(**overrides)["scenarios"]["R1_exact_pattern_cache"]
        return int(block["strategies"]["selective_second_opinion"]["expected_nano_usd"])

    fractions = [Fraction(0), Fraction(1, 10), Fraction(1, 5), Fraction(1, 2), Fraction(1)]
    costs = [r1_expected(second_opinion_fraction=f) for f in fractions]
    assert costs == sorted(costs) and costs[0] == 0 < costs[-1]
    by_correct = [r1_expected(correct_semantic_fraction=f) for f in fractions]
    assert by_correct == sorted(by_correct)
    bigger = econ.PayloadSizes(24 * 1024, 40 * 1024, 80 * 1024)
    assert r1_expected(payload=bigger) > r1_expected()
    plans = [econ.pilot_cost(econ.RequestPlan(n), PAYLOAD, econ.JEV)["expected"]["nano_usd"]
             for n in (0, 10, 100, 1000)]
    assert plans == sorted(plans)
    assert econ.max_attempts_within_budget(10**9, econ.JEV, 3072) == 10**9 // 129_024
    small = econ.max_attempts_within_budget(10**8, econ.JEV, 3072)
    assert small <= econ.max_attempts_within_budget(10**9, econ.JEV, 3072)
    with pytest.raises(ValueError):
        econ.max_attempts_within_budget(10**9, econ.HAIKU, 3072)


def test_quota_windows_and_extrapolated_hours() -> None:
    block = _projection()["scenarios"]["R1_exact_pattern_cache"]
    leg = block["strategies"]["haiku_only"]["legs"][0]
    assert leg["quota_windows_upper_bound"] == -(-leg["upper_bound_attempts"] // 400)
    assert leg["quota_wall_clock_floor_hours"] == (leg["quota_windows_upper_bound"] - 1) * 5
    assert leg["expected_hours_extrapolated"] == round(leg["expected_attempts"] / 120, 3)
    assert "not a guarantee" in _projection()["execution_time_note"]


def test_cost_per_unit_functions() -> None:
    assert econ.cost_per_accepted_attribution(1000, 100, Fraction(1, 2)) == Fraction(20)
    assert econ.cost_per_event_represented(1000, 300) == Fraction(10, 3)
    assert econ.cost_per_usable_observation(1200, 100, Fraction(1, 2), Fraction(3, 2)) == 16
    with pytest.raises(ValueError):
        econ.cost_per_accepted_attribution(1000, 100, Fraction(0))
    with pytest.raises(ValueError):
        econ.cost_per_event_represented(1000, 0)
