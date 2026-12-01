"""Wire FSE's content cache to its SQLite budget ledger; no network implementation.

This adapter does not authorize an experiment or establish researcher identity. The caller must
separately enforce the approved freeze, route and causal snapshot. It only connects the existing
gate and budget accounting; no provider credentials are read and no calls occur at construction.
"""

from __future__ import annotations

import json
from dataclasses import asdict
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any

from buildarticle.fse.adapters.cache import PaidCallRunner, ResponseStore, Transport, Usage
from buildarticle.fse.ledger.authorization import AuthorizationRecord, require_route
from buildarticle.fse.ledger.ledger import FseBudgetLedger, to_nano


def ledger_backed_runner(
    *,
    store_path: Path,
    transport: Transport,
    ledger: FseBudgetLedger,
    authorization: AuthorizationRecord,
    reservation_usd: dict[str, str],
) -> PaidCallRunner:
    """Create a cache runner that refuses unapproved routes and reserves before every send.

    Per-route reservation amounts are explicit conservative ceilings, not observed charges.
    The ledger must have been created with the same authorization fingerprint.
    """
    configuration: dict[str, Any] = json.loads(ledger._config_text)
    if configuration.get("authorization_fingerprint") != authorization.fingerprint:
        raise ValueError("ledger and authorization fingerprints differ")
    for route, amount in reservation_usd.items():
        require_route(route, authorization)
        if to_nano(amount) <= 0:
            raise ValueError("reservation must be strictly positive")

    def authorize(route: str, key: str) -> None:
        require_route(route, authorization)
        if not ledger.verify_chain().ok:
            raise ValueError("budget ledger integrity verification failed")
        if route not in reservation_usd:
            raise ValueError("route has no explicit per-call reservation")

    def reserve(route: str, key: str) -> str:
        ledger.reserve(route, request_key=key, usd=reservation_usd[route])
        return key

    def settle(token: object, usage: Usage | None) -> None:
        observed: str | None = None
        if usage is not None and usage.cost_usd is not None:
            try:
                value = Decimal(str(usage.cost_usd))
                if value.is_finite() and value >= 0 and value.as_tuple().exponent >= -9:
                    observed = format(value, "f")
            except (InvalidOperation, ValueError):
                pass
        ledger.settle(
            str(token), observed_usd=observed, usage=None if usage is None else asdict(usage)
        )

    return PaidCallRunner(
        store=ResponseStore(store_path),
        transport=transport,
        authorize=authorize,
        reserve=reserve,
        settle=settle,
    )
