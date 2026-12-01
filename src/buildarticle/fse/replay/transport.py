"""Bound HTTPS transport for the FSE paid runner.

No credentials are read until a ledger-reserved request is sent. Only the two exact, pinned
provider endpoints are supported. This module does not establish researcher approval, and is not
an alternative to the replay freeze gate and budget ledger.
"""

from __future__ import annotations

import http.client
import math
import os
import re
import threading
import time
from collections.abc import Mapping

from buildarticle.fse.adapters.cache import TransportReply, _check_integrity
from buildarticle.fse.adapters.requests import PreparedRequest
from buildarticle.fse.ledger.ledger import FseBudgetLedger

ENDPOINTS = {
    "typesafe_jev": (
        "https://api.typesafe.ai/v1/systemone",
        "api.typesafe.ai",
        "/v1/systemone",
        "JEV_API_KEY",
    ),
    "openrouter_deepseek": (
        "https://openrouter.ai/api/v1/chat/completions",
        "openrouter.ai",
        "/api/v1/chat/completions",
        "OPENROUTER_API_KEY",
    ),
}
MAX_RESPONSE_BYTES = 2_000_000


class HttpTransportError(RuntimeError):
    """A safe, non-secret diagnostic for a failed HTTPS request."""


class LedgerBoundHttpsTransport:
    """Sends only exact bound requests with an open reservation in the supplied ledger."""

    def __init__(self, ledger: FseBudgetLedger, *, timeout_s: float = 60.0) -> None:
        if isinstance(timeout_s, bool) or not math.isfinite(timeout_s) or not 0 < timeout_s <= 300:
            raise ValueError("timeout_s must be finite, positive and no more than 300")
        self.ledger = ledger
        self.timeout_s = float(timeout_s)
        self._bound: dict[tuple[str, bytes], PreparedRequest] = {}
        self._attempted: set[str] = set()
        self._lock = threading.Lock()
        self.observations: dict[str, dict[str, object]] = {}

    def bind(self, request: PreparedRequest) -> None:
        _check_integrity(request)
        endpoint = ENDPOINTS.get(request.route)
        if endpoint is None or request.url != endpoint[0]:
            raise HttpTransportError("route or endpoint not allowed")
        key = (request.url, request.body)
        previous = self._bound.get(key)
        if previous is not None and previous.request_key != request.request_key:
            raise HttpTransportError("ambiguous body bound to multiple request keys")
        self._bound[key] = request

    def post(self, url: str, body: bytes, headers: Mapping[str, str]) -> TransportReply:
        request = self._bound.get((url, body))
        if request is None or dict(headers) != dict(request.headers):
            raise HttpTransportError("request does not match a bound body and headers")
        entry = self.ledger.lookup(request.request_key)
        if (
            entry is None
            or entry.get("status") != "RESERVED"
            or entry.get("route") != request.route
            or entry.get("run_id") != self.ledger.run_id
        ):
            raise HttpTransportError("no open ledger reservation for this request")
        _, host, path, env_name = ENDPOINTS[request.route]
        key = os.environ.get(env_name, "")
        if not key or re.search(r"\s", key):
            raise HttpTransportError(f"{env_name} missing or malformed")
        if any(k.lower() not in {"content-type", "accept"} for k in headers):
            raise HttpTransportError("unsupported request header")
        with self._lock:
            if request.request_key in self._attempted:
                raise HttpTransportError("request was already attempted by this transport")
            self._attempted.add(request.request_key)
        client = http.client.HTTPSConnection(host, timeout=self.timeout_s)
        started = time.perf_counter_ns()
        response_status: int | None = None
        try:
            client.request("POST", path, body, {**dict(headers), "Authorization": f"Bearer {key}"})
            response = client.getresponse()
            response_status = int(response.status)
            content = response.read(MAX_RESPONSE_BYTES + 1)
            if len(content) > MAX_RESPONSE_BYTES:
                raise HttpTransportError("response exceeds size limit")
            if key.encode("utf-8") in content:
                raise HttpTransportError("response contains credential material")
            return TransportReply(status=response_status, body=content)
        except HttpTransportError:
            raise
        except (OSError, http.client.HTTPException, ValueError) as exc:
            raise HttpTransportError(f"HTTPS request failed: {type(exc).__name__}") from None
        finally:
            client.close()
            self.observations[request.request_key] = {
                "wall_seconds": (time.perf_counter_ns() - started) / 1_000_000_000,
                "http_status": response_status,
                "measurement": "live_https_wall",
            }
