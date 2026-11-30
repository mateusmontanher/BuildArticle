"""Synthetic-only managed simulator wiring; never calls a model or provider."""

from __future__ import annotations

import json
from typing import TYPE_CHECKING

from buildarticle.longitudinal.contracts import UsageRecord
from buildarticle.longitudinal.ledger_v2 import SQLiteBudgetLedger
from buildarticle.longitudinal.mock_providers import FakeCorrector
from buildarticle.longitudinal.simulator.external import ExternalFileSimulator
from buildarticle.longitudinal.simulator.guarded_transport_v2 import TransportResponse
from buildarticle.longitudinal.simulator.managed_transport_v2 import ManagedTransportSimulator
from buildarticle.longitudinal.simulator.profiles import load_profiles

if TYPE_CHECKING:
    from buildarticle.longitudinal.engine import WiringContext


def _mock_transport(request_text: str) -> TransportResponse:
    expected = json.loads(request_text)["expected"]
    responses = [{**row, "response_text": "synthetic mock response"} for row in expected]
    return TransportResponse(
        json.dumps({"responses": responses}),
        UsageRecord(
            component="SIMULATOR",
            category="SHARED",
            requests=1,
            cost_usd_observed=0.0,
            cost_basis="synthetic mock",
        ),
    )


def build_managed_mock(ctx: WiringContext) -> ManagedTransportSimulator:
    if not isinstance(ctx.ledger, SQLiteBudgetLedger):
        raise ValueError("managed mock requires V2 ledger")
    if ctx.options.get("attribution_version") != "target-only-v2":
        raise ValueError("managed mock requires target-only V2")
    simulator = ExternalFileSimulator(
        load_profiles(),
        FakeCorrector(),
        model_claimed="synthetic mock (no external model)",
        attribution_version="target-only-v2",
    )
    return ManagedTransportSimulator(
        simulator,
        ctx.ledger,
        ctx.run_dir / "managed-mock-attempts",
        _mock_transport,
        provider="synthetic-mock",
        model="synthetic-mock-v1",
        reservation_usd=0.01,
    )
