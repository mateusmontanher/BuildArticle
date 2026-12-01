"""Authorization gate for paid FSE calls (DECISION_LOG D-09, D-14, D-16).

The default state is ABSENT: without ``configs/fse/budget_authorization.json`` every paid call is
refused. This module reads that record and never creates it; the researcher signs it outside the
code. A record is accepted only when all of the following hold:

- the JSON has exactly the required keys and no duplicate keys, NaN or Infinity;
- its ``fingerprint`` equals the SHA-256 of the canonical JSON of the document without that field;
- ``status`` is ``AUTHORIZED``;
- the route is a paid route, is listed, has a ceiling greater than zero, and has a non-empty
  data-governance statement;
- the BLK-1 decision is non-empty.

Amounts are decimal strings. Floats are never accepted.
"""

from __future__ import annotations

import json
import re
from collections.abc import Mapping
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any, Final

from buildarticle.fse.contracts import PAID_ROUTES, sha256_of_json

REPO_ROOT: Final[Path] = Path(__file__).resolve().parents[4]
DEFAULT_AUTHORIZATION_PATH: Final[Path] = (
    REPO_ROOT / "configs" / "fse" / "budget_authorization.json"
)
AUTHORIZED: Final[str] = "AUTHORIZED"
MAX_DECIMALS: Final[int] = 9

_TOP_KEYS: Final[frozenset[str]] = frozenset(
    {"status", "researcher", "approved_at_utc", "routes", "blk_1_decision", "fingerprint"}
)
_ROUTE_KEYS: Final[frozenset[str]] = frozenset({"ceiling_usd", "data_governance"})
_SHA256_HEX: Final = re.compile(r"[0-9a-f]{64}")


class AuthorizationError(RuntimeError):
    """A paid call is not covered by a valid authorization record."""


@dataclass(frozen=True, slots=True)
class RouteAuthorization:
    ceiling_usd: str
    data_governance: str


@dataclass(frozen=True, slots=True)
class AuthorizationRecord:
    status: str
    researcher: str
    approved_at_utc: str
    routes: Mapping[str, RouteAuthorization]
    blk_1_decision: str
    fingerprint: str
    source: str

    def as_document(self) -> dict[str, Any]:
        return {
            "status": self.status,
            "researcher": self.researcher,
            "approved_at_utc": self.approved_at_utc,
            "routes": {
                route: {"ceiling_usd": entry.ceiling_usd, "data_governance": entry.data_governance}
                for route, entry in self.routes.items()
            },
            "blk_1_decision": self.blk_1_decision,
            "fingerprint": self.fingerprint,
        }


def compute_fingerprint(document: Mapping[str, Any]) -> str:
    """SHA-256 of the canonical JSON of ``document`` without its ``fingerprint`` field."""
    return sha256_of_json({key: value for key, value in document.items() if key != "fingerprint"})


def parse_ceiling_usd(value: object) -> Decimal:
    """Parse a ceiling given as a decimal string with at most ``MAX_DECIMALS`` decimals."""
    if not isinstance(value, str) or not value or value != value.strip():
        raise AuthorizationError("ceiling_usd must be a non-empty decimal string")
    try:
        amount = Decimal(value)
    except InvalidOperation as exc:
        raise AuthorizationError(f"ceiling_usd {value!r} is not a decimal number") from exc
    if not amount.is_finite():
        raise AuthorizationError("ceiling_usd must be finite")
    exponent = amount.as_tuple().exponent
    if not isinstance(exponent, int) or exponent < -MAX_DECIMALS:
        raise AuthorizationError(f"ceiling_usd may have at most {MAX_DECIMALS} decimals")
    return amount


def _reject_duplicate_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise AuthorizationError(f"duplicate key {key!r} in authorization file")
        result[key] = value
    return result


def _reject_constant(name: str) -> Any:
    raise AuthorizationError(f"non-finite JSON constant {name!r} is not allowed")


def _text(document: Mapping[str, Any], key: str) -> str:
    value = document[key]
    if not isinstance(value, str):
        raise AuthorizationError(f"{key} must be a string")
    return value


def record_from_document(document: object, *, source: str) -> AuthorizationRecord:
    """Build a record from a parsed JSON document, verifying shape and fingerprint."""
    if not isinstance(document, dict):
        raise AuthorizationError("authorization document must be a JSON object")
    if set(document) != _TOP_KEYS:
        raise AuthorizationError(f"authorization keys must be exactly {sorted(_TOP_KEYS)}")
    fingerprint = _text(document, "fingerprint")
    if not _SHA256_HEX.fullmatch(fingerprint):
        raise AuthorizationError("fingerprint must be 64 lowercase hexadecimal characters")
    raw_routes = document["routes"]
    if not isinstance(raw_routes, dict):
        raise AuthorizationError("routes must be a JSON object")
    routes: dict[str, RouteAuthorization] = {}
    for route, entry in raw_routes.items():
        if route not in PAID_ROUTES:
            raise AuthorizationError(f"{route!r} is not a paid route")
        if not isinstance(entry, dict) or set(entry) != _ROUTE_KEYS:
            raise AuthorizationError(f"route {route!r} must have exactly {sorted(_ROUTE_KEYS)}")
        parse_ceiling_usd(entry["ceiling_usd"])
        governance = entry["data_governance"]
        if not isinstance(governance, str):
            raise AuthorizationError(f"route {route!r} data_governance must be a string")
        routes[route] = RouteAuthorization(
            ceiling_usd=entry["ceiling_usd"], data_governance=governance
        )
    if compute_fingerprint(document) != fingerprint:
        raise AuthorizationError("authorization fingerprint does not match its content")
    return AuthorizationRecord(
        status=_text(document, "status"),
        researcher=_text(document, "researcher"),
        approved_at_utc=_text(document, "approved_at_utc"),
        routes=routes,
        blk_1_decision=_text(document, "blk_1_decision"),
        fingerprint=fingerprint,
        source=source,
    )


def load_authorization(path: Path = DEFAULT_AUTHORIZATION_PATH) -> AuthorizationRecord | None:
    """Return the verified record, or ``None`` when the file is absent (refuses paid calls)."""
    if not path.exists():
        return None
    try:
        text = path.read_text(encoding="utf-8")
    except OSError as exc:
        raise AuthorizationError(f"authorization file unreadable: {exc}") from exc
    try:
        document = json.loads(
            text, object_pairs_hook=_reject_duplicate_keys, parse_constant=_reject_constant
        )
    except json.JSONDecodeError as exc:
        raise AuthorizationError(f"authorization file is not valid JSON: {exc}") from exc
    return record_from_document(document, source=str(path))


def verify_record(record: AuthorizationRecord) -> None:
    """Re-check an in-memory record: status, identity fields and fingerprint."""
    if record.status != AUTHORIZED:
        raise AuthorizationError(f"authorization status is {record.status!r}, not AUTHORIZED")
    if not record.researcher.strip() or not record.approved_at_utc.strip():
        raise AuthorizationError("authorization lacks researcher or approval timestamp")
    if compute_fingerprint(record.as_document()) != record.fingerprint:
        raise AuthorizationError("authorization fingerprint does not match its content")


def require_route(route: str, record: AuthorizationRecord | None) -> RouteAuthorization:
    """Return the route entry, or raise ``AuthorizationError`` (the only paid-call gate)."""
    if record is None:
        raise AuthorizationError("no budget authorization record: every paid call is refused")
    if route not in PAID_ROUTES:
        raise AuthorizationError(f"{route!r} is not a paid route")
    verify_record(record)
    entry = record.routes.get(route)
    if entry is None:
        raise AuthorizationError(f"route {route!r} is not listed in the authorization record")
    if parse_ceiling_usd(entry.ceiling_usd) <= 0:
        raise AuthorizationError(f"route {route!r} has a zero or negative ceiling")
    if not entry.data_governance.strip():
        raise AuthorizationError(f"route {route!r} has no data-governance statement")
    if not record.blk_1_decision.strip():
        raise AuthorizationError("the BLK-1 decision is empty")
    return entry
