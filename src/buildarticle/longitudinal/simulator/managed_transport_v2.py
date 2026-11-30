"""Fail-closed development simulator route with reserved mockable transport.

Not wired for live LP2. One transport call is permitted per lesson invocation;
failures require explicit recovery and a new attempt policy, not silent retries.
"""

from __future__ import annotations

import json
import re
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path

from buildarticle.longitudinal.contracts import (
    LessonSimulationRequest,
    LessonSimulationResult,
    canonical_json,
    fingerprint,
    sha256_text,
)
from buildarticle.longitudinal.ledger_v2 import SQLiteBudgetLedger
from buildarticle.longitudinal.simulator.external import ExternalFileSimulator, response_filename
from buildarticle.longitudinal.simulator.guarded_transport_v2 import (
    TransportResponse,
    guarded_attempt,
)


class ManagedTransportSimulator:
    """Adapt an in-process transport to the existing correction and state transition path."""

    def __init__(
        self,
        simulator: ExternalFileSimulator,
        ledger: SQLiteBudgetLedger,
        directory: Path,
        transport: Callable[[str], TransportResponse],
        *,
        provider: str,
        model: str,
        reservation_usd: float,
    ) -> None:
        if simulator.attribution_version != "target-only-v2":
            raise ValueError("managed simulator requires target-only V2")
        if not provider or not model or reservation_usd <= 0:
            raise ValueError("provider, model and positive reservation are required")
        self.simulator, self.ledger, self.directory, self.transport = (
            simulator,
            ledger,
            directory,
            transport,
        )
        self.provider, self.model, self.reservation_usd = provider, model, reservation_usd

    def simulate(self, request: LessonSimulationRequest) -> LessonSimulationResult:
        # A collision, including an incomplete prior attempt, fails closed.
        if re.fullmatch(r"[A-Za-z0-9_-]+", request.trajectory_id) is None:
            raise ValueError("unsafe trajectory identifier")
        directory = self.directory / request.trajectory_id / f"d{request.day:02d}"
        directory.mkdir(parents=True, exist_ok=False)
        core = self.simulator.request_core(request)
        self.simulator.write_request(request, directory)
        key = f"simulator:{request.trajectory_id}:{request.day}:1"
        started_at = datetime.now(UTC).isoformat()
        response = guarded_attempt(
            self.ledger,
            key=key,
            reservation_usd=self.reservation_usd,
            request_text=canonical_json(core),
            transport=self.transport,
        )
        response_path = directory / response_filename(request.day)
        response_path.write_text(response.text, encoding="utf-8", newline="")
        try:
            self.simulator.parse_response_text(response.text, request)
        except ValueError as exc:
            self.ledger.record_simulator_attempt(
                key, "schema_rejected", {"error_type": type(exc).__name__}
            )
            raise
        usage = response.usage
        manifest = {
            "version": "lp-simulator-attempts-v2",
            "request_sha256": fingerprint(core),
            "complete": True,
            "attempts": [
                {
                    "number": 1,
                    "provider": self.provider,
                    "model": self.model,
                    "request_id": key,
                    "started_at": started_at,
                    "status": "accepted",
                    "response_sha256": sha256_text(response.text),
                    "input_tokens": usage.input_tokens,
                    "output_tokens": usage.output_tokens,
                    "cost_usd": usage.cost_usd_observed,
                }
            ],
        }
        (directory / f"d{request.day:02d}_attempts.json").write_text(
            json.dumps(manifest, ensure_ascii=False), encoding="utf-8"
        )
        try:
            result = self.simulator.read_response(response_path, request)
        except ValueError as exc:
            self.ledger.record_simulator_attempt(
                key, "schema_rejected", {"error_type": type(exc).__name__}
            )
            raise
        self.ledger.record_simulator_attempt(key, "schema_accepted", {})
        # Preserve measured usage instead of the file route's unknown placeholder.
        from dataclasses import replace

        provenance = dict(result.provenance)
        provenance.update(
            {
                "simulator": "MANAGED_TRANSPORT_V2",
                "provider": self.provider,
                "model_claimed": self.model,
                "subagent": None,
            }
        )
        return replace(result, usage=usage, provenance=provenance)
