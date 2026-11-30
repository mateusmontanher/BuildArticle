"""Development transport wrapper for reserved simulator calls; live runner remains gated."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from buildarticle.longitudinal.contracts import UsageRecord, sha256_text
from buildarticle.longitudinal.ledger_v2 import SQLiteBudgetLedger


@dataclass(frozen=True, slots=True)
class TransportResponse:
    text: str
    usage: UsageRecord


def guarded_attempt(
    ledger: SQLiteBudgetLedger,
    *,
    key: str,
    reservation_usd: float,
    request_text: str,
    transport: Callable[[str], TransportResponse],
) -> TransportResponse:
    """Reserve before transport; preserve unknown charge on every failed attempt.

    This wrapper cannot constrain calls that bypass it and is not an authorization
    for live inference. Process death leaves the outstanding reservation intact.
    """
    ledger.reserve(
        "SIMULATOR", reservation_usd, key=key, simulator_request_sha256=sha256_text(request_text)
    )
    settled = False
    try:
        response = transport(request_text)
        if response.usage.component != "SIMULATOR" or response.usage.category != "SHARED":
            raise ValueError("invalid simulator usage")
        ledger.settle(key, response.usage)
        settled = True
        ledger.record_simulator_attempt(
            key, "transport_succeeded", {"response_sha256": sha256_text(response.text)}
        )
        return response
    except BaseException as exc:
        # An unknown bill is charged conservatively at the reservation, including
        # transport errors and malformed responses. A process crash retains it too.
        try:
            if not settled:
                ledger.settle(
                    key,
                    UsageRecord(component="SIMULATOR", category="SHARED", requests=1),
                )
        finally:
            ledger.record_simulator_attempt(
                key, "transport_failed", {"error_type": type(exc).__name__}
            )
        raise
