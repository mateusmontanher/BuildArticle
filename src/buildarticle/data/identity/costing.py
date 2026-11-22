"""Scenario-based input-only planning. Price is optional and supplied by the caller."""

import math
from dataclasses import asdict, dataclass
from typing import Any


@dataclass(frozen=True)
class Pricing:
    provider: str = "Jev"
    model: str | None = None
    price_per_million_input_tokens: float | None = None
    currency: str = "USD"
    source: str | None = None
    verified_at: str | None = None
    assumption_status: str = "unverified"


@dataclass(frozen=True)
class Scenario:
    passes: int
    retry_rate: float
    overhead: int
    bytes_per_token: float
    requests_per_second: float
    additional_exclusion_fraction: float


SCENARIOS = {
    "optimistic": Scenario(1, 0.01, 500, 5, 10, 0.10),
    "expected": Scenario(1, 0.10, 1100, 4, 4, 0),
    "conservative": Scenario(2, 0.25, 2200, 3, 1, 0),
}


def estimate(payload_sizes: list[int], pricing: Pricing) -> dict[str, Any]:
    results: dict[str, Any] = {}
    price = pricing.price_per_million_input_tokens
    if price is not None and (not math.isfinite(price) or price < 0):
        raise ValueError("invalid input token price")
    ordered = sorted(payload_sizes, reverse=True)
    for name, scenario in SCENARIOS.items():
        eligible = math.ceil(len(ordered) * (1 - scenario.additional_exclusion_fraction))
        sizes = ordered[:eligible]
        tokens = sum(
            scenario.overhead + math.ceil(size / scenario.bytes_per_token) for size in sizes
        )
        attempts = eligible * scenario.passes + math.ceil(
            eligible * scenario.passes * scenario.retry_rate
        )
        volume = math.ceil(tokens * attempts / eligible) if eligible else 0
        million = volume / 1_000_000
        results[name] = {
            **asdict(scenario),
            "eligible_items": eligible,
            "estimated_attempts": attempts,
            "mean_tokens_first_pass": round(tokens / eligible, 2) if eligible else 0,
            "estimated_input_tokens": volume,
            "input_cost_multiplier": million,
            "estimated_input_cost": million * price if price is not None else None,
            "elapsed_hours": round(attempts / scenario.requests_per_second / 3600, 4),
        }
    return {"pricing": asdict(pricing), "scenarios": results}
