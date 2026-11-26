"""G6 Phase II cost and workload model; planning arithmetic only, nothing is called.

Money is integer nano-USD throughout (1 USD = 10**9 nano-USD); ratios are exact fractions.
Jev bills input tokens only (price from :mod:`buildarticle.data.jev_adapter`; output free).
Haiku runs through the Claude Code Agent tool on a subscription: incremental monetary cost
is US$0, but every request consumes subscription quota (5-hour windows, HTTP 429 when
exhausted), so it is accounted in requests and harness tokens instead of dollars.

Input tokens are estimated from request payload bytes (default 0.25 tokens/byte, observed
historically for Jev requests; 0.35 tokens/byte as a conservative ratio). All payload sizes,
failure rates, harness overheads and throughputs are caller-supplied assumptions; every
execution-time figure is an extrapolation, not a guarantee.
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from fractions import Fraction
from typing import Any

from buildarticle.data import jev_adapter

ECONOMICS_VERSION = "g6-phase2-economics-v1"
NANO_PER_USD = 1_000_000_000
DEFAULT_TOKENS_PER_BYTE = Fraction(1, 4)
CONSERVATIVE_TOKENS_PER_BYTE = Fraction(7, 20)
EXTRAPOLATION_NOTE = (
    "execution time is an extrapolation from an assumed throughput, not a guarantee; "
    "subscription quota windows, HTTP 429 back-off and provider latency can lengthen it"
)


@dataclass(frozen=True, slots=True)
class ProviderSpec:
    name: str
    input_price_nano_usd_per_token: int
    output_price_nano_usd_per_token: int = 0
    monetary: bool = True
    quota_window_hours: int | None = None
    harness_overhead_tokens_per_request: int = 0
    output_tokens_per_request: int = 0

    def __post_init__(self) -> None:
        if min(self.input_price_nano_usd_per_token, self.output_price_nano_usd_per_token,
               self.harness_overhead_tokens_per_request, self.output_tokens_per_request) < 0:
            raise ValueError("provider prices and token counts must be non-negative")
        if not self.monetary and (
            self.input_price_nano_usd_per_token or self.output_price_nano_usd_per_token
        ):
            raise ValueError("a quota-accounted provider carries no monetary price")


JEV = ProviderSpec("jev", jev_adapter.PRICE_NANO_USD_PER_INPUT_TOKEN, 0, monetary=True)
# Harness overhead and output size are ASSUMED_PRE_PILOT placeholders for an Agent-tool call.
HAIKU = ProviderSpec(
    "haiku_claude_code_agent", 0, 0, monetary=False, quota_window_hours=5,
    harness_overhead_tokens_per_request=20_000, output_tokens_per_request=2_000,
)
ADJUDICATOR = ProviderSpec(
    "independent_adjudicator_subscription", 0, 0, monetary=False, quota_window_hours=5,
    harness_overhead_tokens_per_request=20_000, output_tokens_per_request=2_000,
)
JEV_RESERVE_TOKENS_PER_REQUEST = jev_adapter.DEFAULT_CONTEXT_BOUND


@dataclass(frozen=True, slots=True)
class PayloadSizes:
    mean_bytes: int
    p90_bytes: int
    max_bytes: int

    def __post_init__(self) -> None:
        if min(self.mean_bytes, self.p90_bytes) <= 0:
            raise ValueError("payload sizes must be positive")
        if self.mean_bytes > self.max_bytes or self.p90_bytes > self.max_bytes:
            raise ValueError("the maximum must bound mean and p90")


@dataclass(frozen=True, slots=True)
class RequestPlan:
    base_requests: int
    retry_allowance_fraction: Fraction = Fraction(1, 10)
    expected_failure_rate: Fraction = Fraction(1, 20)

    def __post_init__(self) -> None:
        if self.base_requests < 0:
            raise ValueError("request count must be non-negative")
        if not 0 <= self.retry_allowance_fraction <= 1 or not 0 <= self.expected_failure_rate < 1:
            raise ValueError("fractions must lie in [0, 1)")

    @property
    def retry_allowance(self) -> int:
        return _ceil(self.base_requests * self.retry_allowance_fraction)

    @property
    def expected_attempts(self) -> int:
        return self.base_requests + min(
            self.retry_allowance, _ceil(self.base_requests * self.expected_failure_rate)
        )

    @property
    def upper_bound_attempts(self) -> int:
        return self.base_requests + self.retry_allowance

    @property
    def expected_successes(self) -> int:
        """requests x (1 - failure rate), using expected attempts; never above base."""
        raw = math.floor(self.expected_attempts * (1 - self.expected_failure_rate))
        return min(self.base_requests, raw)


def _ceil(x: Fraction | int) -> int:
    return math.ceil(Fraction(x))


def usd(nano: int) -> str:
    """Exact decimal USD string for an integer nano-USD amount."""
    sign = "-" if nano < 0 else ""
    nano = abs(nano)
    return f"{sign}{nano // NANO_PER_USD}.{nano % NANO_PER_USD:09d}"


def tokens_for_bytes(n_bytes: int, tokens_per_byte: Fraction = DEFAULT_TOKENS_PER_BYTE) -> int:
    if n_bytes < 0 or tokens_per_byte <= 0:
        raise ValueError("invalid byte count or ratio")
    return _ceil(n_bytes * tokens_per_byte)


def request_cost_nano(provider: ProviderSpec, input_tokens: int, output_tokens: int = 0) -> int:
    if input_tokens < 0 or output_tokens < 0:
        raise ValueError("token counts must be non-negative")
    return (input_tokens * provider.input_price_nano_usd_per_token
            + output_tokens * provider.output_price_nano_usd_per_token)


def harness_tokens_per_request(provider: ProviderSpec, input_tokens: int) -> int:
    return provider.harness_overhead_tokens_per_request + input_tokens + (
        provider.output_tokens_per_request
    )


def max_attempts_within_budget(budget_nano: int, provider: ProviderSpec, input_tokens: int) -> int:
    """How many attempts of a given size a nano-USD budget covers (unbounded if free)."""
    per = request_cost_nano(provider, input_tokens, provider.output_tokens_per_request)
    if budget_nano < 0:
        raise ValueError("budget must be non-negative")
    if per == 0:
        raise ValueError("free provider: the budget does not bound attempts; use quota")
    return budget_nano // per


def _case(provider: ProviderSpec, attempts: int, n_bytes: int, ratio: Fraction) -> dict[str, Any]:
    tokens = tokens_for_bytes(n_bytes, ratio)
    nano = attempts * request_cost_nano(provider, tokens, provider.output_tokens_per_request)
    case: dict[str, Any] = {
        "attempts": attempts,
        "payload_bytes": n_bytes,
        "tokens_per_byte": str(ratio),
        "input_tokens_per_request": tokens,
        "input_tokens_total": attempts * tokens,
        "nano_usd": nano,
        "usd": usd(nano),
    }
    if not provider.monetary:
        case["quota_requests"] = attempts
        case["quota_harness_tokens"] = attempts * harness_tokens_per_request(provider, tokens)
    return case


def pilot_cost(
    plan: RequestPlan,
    payload: PayloadSizes,
    provider: ProviderSpec,
    *,
    expected_ratio: Fraction = DEFAULT_TOKENS_PER_BYTE,
    conservative_ratio: Fraction = CONSERVATIVE_TOKENS_PER_BYTE,
) -> dict[str, Any]:
    """Expected (mean bytes, default ratio, expected retries), conservative (p90, conservative
    ratio, full retry allowance) and worst case (max bytes, conservative ratio, full allowance)."""
    if conservative_ratio < expected_ratio:
        raise ValueError("the conservative ratio cannot be below the expected ratio")
    result: dict[str, Any] = {
        "provider": provider.name,
        "accounting": "nano_usd" if provider.monetary else "subscription_quota_usd_0",
        "base_requests": plan.base_requests,
        "retry_allowance": plan.retry_allowance,
        "expected_failure_rate": str(plan.expected_failure_rate),
        "expected_successes": plan.expected_successes,
        "expected": _case(provider, plan.expected_attempts, payload.mean_bytes, expected_ratio),
        "conservative": _case(
            provider, plan.upper_bound_attempts, payload.p90_bytes, conservative_ratio
        ),
        "worst_case": _case(
            provider, plan.upper_bound_attempts, payload.max_bytes, conservative_ratio
        ),
    }
    if provider.monetary and provider.name == JEV.name:
        reserve = plan.upper_bound_attempts * request_cost_nano(
            provider, JEV_RESERVE_TOKENS_PER_REQUEST
        )
        result["ledger_reservation_upper_bound_nano_usd"] = reserve
        result["ledger_reservation_upper_bound_usd"] = usd(reserve)
        result["ledger_reservation_note"] = (
            "every attempt charged at the full context-bound reservation, as the existing "
            "ledger does for failed or uncertain calls; budget authorization ceiling"
        )
    return result


@dataclass(frozen=True, slots=True)
class RoutingScenario:
    name: str
    calls: int
    events_covered: int
    role: str

    def __post_init__(self) -> None:
        if self.calls < 0 or self.events_covered < self.calls:
            raise ValueError("scenario calls must be non-negative and cover their events")


@dataclass(frozen=True, slots=True)
class Strategy:
    name: str
    legs: tuple[tuple[ProviderSpec, Fraction], ...]
    status: str = "SCENARIO"


def strategies(
    second_opinion_fraction: Fraction,
    recommended_second_opinion_fraction: Fraction | None = None,
    *,
    primary: ProviderSpec = HAIKU,
    secondary: ProviderSpec = JEV,
) -> tuple[Strategy, ...]:
    if not 0 <= second_opinion_fraction <= 1:
        raise ValueError("second-opinion fraction must lie in [0, 1]")
    recommended = (second_opinion_fraction if recommended_second_opinion_fraction is None
                   else recommended_second_opinion_fraction)
    return (
        Strategy("haiku_only", ((HAIKU, Fraction(1)),)),
        Strategy("jev_only", ((JEV, Fraction(1)),)),
        Strategy("selective_second_opinion",
                 ((primary, Fraction(1)), (secondary, second_opinion_fraction))),
        Strategy("recommended_placeholder",
                 ((primary, Fraction(1)), (secondary, recommended)),
                 "PLACEHOLDER_PENDING_PILOT_MEASUREMENTS_NOT_A_RECOMMENDATION"),
    )


def _leg(
    provider: ProviderSpec,
    share: Fraction,
    items: int,
    payload: PayloadSizes,
    retry_fraction: Fraction,
    failure_rate: Fraction,
    throughput: Mapping[str, int],
    requests_per_quota_window: int | None,
) -> dict[str, Any]:
    plan = RequestPlan(_ceil(items * share), retry_fraction, failure_rate)
    cost = pilot_cost(plan, payload, provider)
    rate = throughput.get(provider.name)
    leg: dict[str, Any] = {
        "provider": provider.name,
        "share_of_items": str(share),
        "requests": plan.base_requests,
        "retry_allowance": plan.retry_allowance,
        "expected_attempts": plan.expected_attempts,
        "upper_bound_attempts": plan.upper_bound_attempts,
        "expected_successes": plan.expected_successes,
        "expected_nano_usd": cost["expected"]["nano_usd"],
        "conservative_upper_bound_nano_usd": cost["conservative"]["nano_usd"],
        "worst_case_nano_usd": cost["worst_case"]["nano_usd"],
        "throughput_requests_per_hour": rate,
        "expected_hours_extrapolated": (
            None if not rate else float(round(Fraction(plan.expected_attempts, rate), 3))
        ),
        "upper_bound_hours_extrapolated": (
            None if not rate else float(round(Fraction(plan.upper_bound_attempts, rate), 3))
        ),
    }
    if not provider.monetary:
        leg["quota_requests_expected"] = plan.expected_attempts
        leg["quota_requests_upper_bound"] = plan.upper_bound_attempts
        leg["quota_harness_tokens_expected"] = cost["expected"]["quota_harness_tokens"]
        leg["quota_harness_tokens_conservative"] = cost["conservative"]["quota_harness_tokens"]
        if requests_per_quota_window and provider.quota_window_hours:
            windows = _ceil(Fraction(plan.upper_bound_attempts, requests_per_quota_window))
            leg["quota_windows_upper_bound"] = windows
            leg["quota_wall_clock_floor_hours"] = max(windows - 1, 0) * provider.quota_window_hours
    return leg


def production_projection(
    scenarios: Sequence[RoutingScenario],
    *,
    correct_patterns: int,
    usable_correct_events: int,
    correct_semantic_fraction: Fraction,
    second_opinion_fraction: Fraction,
    payload: PayloadSizes,
    retry_allowance_fraction: Fraction = Fraction(1, 10),
    failure_rate: Fraction = Fraction(1, 20),
    throughput_requests_per_hour: Mapping[str, int] | None = None,
    requests_per_quota_window: int | None = None,
    recommended_second_opinion_fraction: Fraction | None = None,
) -> dict[str, Any]:
    """Production workload and cost per routing scenario x strategy (planning only)."""
    if not 0 <= correct_semantic_fraction <= 1:
        raise ValueError("correct semantic fraction must lie in [0, 1]")
    if correct_patterns < 0 or usable_correct_events < correct_patterns:
        raise ValueError("invalid fully-correct population")
    throughput = dict(throughput_requests_per_hour or {})
    correct_items = _ceil(correct_patterns * correct_semantic_fraction)
    correct_events = math.floor(usable_correct_events * correct_semantic_fraction)
    out: dict[str, Any] = {}
    for scenario in scenarios:
        items = scenario.calls + correct_items
        by_strategy: dict[str, Any] = {}
        for strategy in strategies(second_opinion_fraction, recommended_second_opinion_fraction):
            legs = [
                _leg(p, s, items, payload, retry_allowance_fraction, failure_rate, throughput,
                     requests_per_quota_window)
                for p, s in strategy.legs
            ]
            expected = sum(leg["expected_nano_usd"] for leg in legs)
            conservative = sum(leg["conservative_upper_bound_nano_usd"] for leg in legs)
            worst = sum(leg["worst_case_nano_usd"] for leg in legs)
            hours = [leg["expected_hours_extrapolated"] for leg in legs]
            by_strategy[strategy.name] = {
                "status": strategy.status,
                "legs": legs,
                "requests_total": sum(leg["requests"] for leg in legs),
                "upper_bound_attempts_total": sum(leg["upper_bound_attempts"] for leg in legs),
                "expected_nano_usd": expected,
                "expected_usd": usd(expected),
                "conservative_upper_bound_nano_usd": conservative,
                "conservative_upper_bound_usd": usd(conservative),
                "worst_case_nano_usd": worst,
                "worst_case_usd": usd(worst),
                "quota_requests_upper_bound": sum(
                    leg.get("quota_requests_upper_bound", 0) for leg in legs
                ),
                "quota_harness_tokens_expected": sum(
                    leg.get("quota_harness_tokens_expected", 0) for leg in legs
                ),
                "expected_hours_sequential_extrapolated": (
                    None if any(h is None for h in hours) else round(sum(hours), 3)
                ),
            }
        out[scenario.name] = {
            "role": scenario.role,
            "error_pattern_calls": scenario.calls,
            "correct_assessability_items": correct_items,
            "items_total": items,
            "error_events_represented": scenario.events_covered,
            "correct_events_represented_assumed_proportional": correct_events,
            "events_represented": scenario.events_covered + correct_events,
            "strategies": by_strategy,
        }
    return {
        "schema": ECONOMICS_VERSION,
        "assumptions": {
            "correct_semantic_fraction": str(correct_semantic_fraction),
            "second_opinion_fraction": str(second_opinion_fraction),
            "retry_allowance_fraction": str(retry_allowance_fraction),
            "failure_rate": str(failure_rate),
            "throughput_requests_per_hour": dict(sorted(throughput.items())),
            "requests_per_quota_window": requests_per_quota_window,
            "payload_bytes": {"mean": payload.mean_bytes, "p90": payload.p90_bytes,
                              "max": payload.max_bytes},
            "correct_events_represented": "ASSUMED_PROPORTIONAL to the pattern fraction; the "
            "event distribution over fully-correct patterns is not used here",
        },
        "scenarios": out,
        "execution_time_note": EXTRAPOLATION_NOTE,
    }


def _positive(x: Fraction | int, what: str) -> Fraction:
    value = Fraction(x)
    if value <= 0:
        raise ValueError(f"{what} must be positive")
    return value


def cost_per_accepted_attribution(
    total_nano: int, successful_requests: int, acceptance_rate: Fraction
) -> Fraction:
    """nano-USD per accepted attribution = total / (successes x measured acceptance rate)."""
    return Fraction(total_nano) / _positive(
        successful_requests * _positive(acceptance_rate, "acceptance rate"), "accepted count"
    )


def cost_per_event_represented(total_nano: int, events_represented: int) -> Fraction:
    return Fraction(total_nano) / _positive(events_represented, "events represented")


def cost_per_usable_observation(
    total_nano: int,
    events_represented: int,
    usable_rate: Fraction,
    subjects_per_event: Fraction,
) -> Fraction:
    """nano-USD per usable event-subject observation, from measured rates."""
    observations = (
        events_represented
        * _positive(usable_rate, "usable rate")
        * _positive(subjects_per_event, "subjects per event")
    )
    return Fraction(total_nano) / _positive(observations, "usable observations")
