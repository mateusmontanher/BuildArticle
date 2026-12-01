"""Content-keyed cache and budget-gated runner for paid FSE requests (task B1.3).

Rules, all fail closed:

1. A stored response for the request key is returned, and the transport is never called.
2. Any other stored state for the key (an open attempt, or a transport failure) blocks a new send.
   Nothing is re-sent automatically, because a call that was billed but not recorded would be paid
   twice.
3. Before any send, in this order: the attempt marker is created with exclusive creation (a second
   caller sees FileExistsError), then ``authorize(route, key)`` runs (the strict record of agent
   B2), then ``reserve(route, key)`` must return a token. If any step refuses, the marker is removed
   and nothing is sent.
4. The transport receives exactly ``request.body``. The request bytes and the reply bytes are stored
   write-once, content-addressed. The attempt record is replaced atomically (temporary file, then
   ``os.replace``).
5. ``settle(token, usage)`` runs exactly once per reservation. ``usage`` is None when the charge is
   unknown (transport failure, or no usage in the reply). None is stored as UNKNOWN, never zero.
6. The reply is validated after storage. A rejection is recorded on the record and raised as
   :class:`ReplyRejected`.
"""

from __future__ import annotations

import contextlib
import json
import os
import re
import tempfile
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Final, Generic, Protocol, TypeVar

from buildarticle.fse.adapters.requests import PreparedRequest, request_key, sha256_hex
from buildarticle.fse.contracts import PAID_ROUTES, canonical_json

T = TypeVar("T")
T_co = TypeVar("T_co", covariant=True)

RECORD_SCHEMA: Final = "fse-call-record-v1"
STATE_OPEN: Final = "OPEN"
STATE_RESPONDED: Final = "RESPONDED"
STATE_TRANSPORT_FAILED: Final = "TRANSPORT_FAILED"
VERDICT_VALID: Final = "VALID"
VERDICT_REJECTED: Final = "REJECTED"

_KEY_PATTERN: Final = re.compile(r"[0-9a-f]{64}")


class CacheError(RuntimeError):
    """Base class for refusals of the paid-call runner."""


class AttemptBlocked(CacheError):
    """An earlier attempt for the identical request is open or failed. It is not re-sent."""


class ReservationRequired(CacheError):
    """The budget did not grant a reservation, so nothing was sent."""


class TransportFailure(CacheError):
    """The transport raised. The charge is recorded as unknown."""


class StoreIntegrityError(CacheError):
    """A stored file is unreadable, mismatched, or differs from its content address."""


class ReplyRejected(Exception):
    """A reply failed validation. ``reason`` is a short code, and the rejection is recorded."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


@dataclass(frozen=True, slots=True)
class Usage:
    """Provider usage of one call. A field is None when unknown. Unknown is never zero."""

    input_tokens: int | None
    output_tokens: int | None
    cost_usd: float | None


@dataclass(frozen=True, slots=True)
class TransportReply:
    status: int
    body: bytes


class Transport(Protocol):
    """Injected transport. The authorization header is added by the real implementation, never by
    the builders. Tests use mock transports only."""

    def post(self, url: str, body: bytes, headers: Mapping[str, str]) -> TransportReply: ...


class ReplyPolicy(Protocol[T_co]):
    """Route-specific reply handling: lenient usage extraction and strict validation."""

    def usage(self, status: int, body: bytes) -> Usage | None: ...

    def validate(self, status: int, body: bytes) -> T_co: ...


@dataclass(frozen=True, slots=True)
class CallOutcome(Generic[T]):
    request_key: str
    from_cache: bool
    status: int
    body: bytes
    usage: Usage | None
    value: T


Authorize = Callable[[str, str], None]
Reserve = Callable[[str, str], object | None]
Settle = Callable[[object, Usage | None], None]


def usage_to_doc(usage: Usage | None) -> dict[str, Any] | None:
    if usage is None:
        return None
    return {
        "input_tokens": usage.input_tokens,
        "output_tokens": usage.output_tokens,
        "cost_usd": usage.cost_usd,
    }


def usage_from_doc(doc: object) -> Usage | None:
    if doc is None:
        return None
    if not isinstance(doc, dict):
        raise StoreIntegrityError("stored usage is malformed")
    return Usage(
        input_tokens=_optional_int(doc.get("input_tokens")),
        output_tokens=_optional_int(doc.get("output_tokens")),
        cost_usd=_optional_float(doc.get("cost_usd")),
    )


def _optional_int(value: object) -> int | None:
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, int):
        raise StoreIntegrityError("stored token count is malformed")
    return value


def _optional_float(value: object) -> float | None:
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, int | float):
        raise StoreIntegrityError("stored cost is malformed")
    return float(value)


class ResponseStore:
    """Files under one root: ``calls/<key>.json`` (attempt state), and the content-addressed,
    write-once ``requests/<sha>.bin`` and ``replies/<sha>.bin``."""

    def __init__(self, root: Path, *, replace: Callable[[str, str], None] = os.replace) -> None:
        self._root = root
        self._replace = replace

    def _call_path(self, key: str) -> Path:
        if not _KEY_PATTERN.fullmatch(key):
            raise StoreIntegrityError("request key is not a SHA-256 hex digest")
        return self._root / "calls" / f"{key}.json"

    def _content_path(self, folder: str, digest: str) -> Path:
        if not _KEY_PATTERN.fullmatch(digest):
            raise StoreIntegrityError("content address is not a SHA-256 hex digest")
        return self._root / folder / f"{digest}.bin"

    def load_record(self, key: str) -> dict[str, Any] | None:
        path = self._call_path(key)
        if not path.exists():
            return None
        try:
            doc = json.loads(path.read_bytes().decode("utf-8"))
        except (OSError, ValueError) as exc:
            raise StoreIntegrityError(f"unreadable call record {key[:12]}") from exc
        if (
            not isinstance(doc, dict)
            or doc.get("schema") != RECORD_SCHEMA
            or doc.get("request_key") != key
        ):
            raise StoreIntegrityError(f"call record {key[:12]} has the wrong schema or key")
        return doc

    def open_attempt(self, key: str, record: Mapping[str, Any]) -> None:
        """Create the attempt marker with exclusive creation. Raises FileExistsError if present."""
        path = self._call_path(key)
        path.parent.mkdir(parents=True, exist_ok=True)
        data = canonical_json(dict(record)).encode("utf-8")
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0))
        try:
            with os.fdopen(fd, "wb") as handle:
                handle.write(data)
                handle.flush()
                os.fsync(handle.fileno())
        except BaseException:
            # Nothing has been sent yet, so removing our own marker is safe.
            with contextlib.suppress(OSError):
                os.unlink(path)
            raise

    def discard_open_attempt(self, key: str) -> None:
        """Remove an open marker whose call never reached the transport."""
        record = self.load_record(key)
        if record is not None and record.get("state") == STATE_OPEN:
            os.unlink(self._call_path(key))

    def mark_responded(
        self, key: str, *, status: int, reply_sha256: str, usage: Usage | None
    ) -> None:
        self._update_record(
            key,
            {
                "state": STATE_RESPONDED,
                "http_status": status,
                "reply_sha256": reply_sha256,
                "usage": usage_to_doc(usage),
            },
        )

    def mark_failed(self, key: str, *, error_class: str) -> None:
        self._update_record(key, {"state": STATE_TRANSPORT_FAILED, "error_class": error_class})

    def record_validation(self, key: str, *, verdict: str, reason: str | None) -> None:
        """Store the first validation verdict. A later, different verdict is an integrity error."""
        record = self.load_record(key)
        if record is None:
            raise StoreIntegrityError(f"call record {key[:12]} vanished before validation")
        wanted = {"verdict": verdict, "reason": reason}
        current = record.get("validation")
        if current is None:
            self._update_record(key, {"validation": wanted})
        elif current != wanted:
            raise StoreIntegrityError("stored validation verdict differs from the recomputed one")

    def write_request(self, body_sha256: str, body: bytes) -> None:
        self._write_once(self._content_path("requests", body_sha256), body, body_sha256)

    def write_reply(self, body: bytes) -> str:
        digest = sha256_hex(body)
        self._write_once(self._content_path("replies", digest), body, digest)
        return digest

    def read_reply(self, digest: str) -> bytes:
        data = self._content_path("replies", digest).read_bytes()
        if sha256_hex(data) != digest:
            raise StoreIntegrityError("stored reply differs from its content address")
        return data

    def _update_record(self, key: str, changes: Mapping[str, Any]) -> None:
        record = self.load_record(key)
        if record is None:
            raise StoreIntegrityError(f"call record {key[:12]} vanished during an update")
        record.update(changes)
        self._atomic_write(self._call_path(key), canonical_json(record).encode("utf-8"))

    def _write_once(self, path: Path, data: bytes, expected_sha256: str) -> None:
        if sha256_hex(data) != expected_sha256:
            raise StoreIntegrityError("content does not match its address")
        if path.exists():
            if sha256_hex(path.read_bytes()) != expected_sha256:
                raise StoreIntegrityError("stored content is corrupted")
            return
        self._atomic_write(path, data)

    def _atomic_write(self, path: Path, data: bytes) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        fd, temp_name = tempfile.mkstemp(dir=path.parent, prefix=".tmp-", suffix=".part")
        try:
            with os.fdopen(fd, "wb") as handle:
                handle.write(data)
                handle.flush()
                os.fsync(handle.fileno())
            self._replace(temp_name, str(path))
        except BaseException:
            with contextlib.suppress(OSError):
                os.unlink(temp_name)
            raise


def _check_integrity(request: PreparedRequest) -> None:
    if sha256_hex(request.body) != request.body_sha256:
        raise CacheError("request body bytes differ from body_sha256")
    if sha256_hex(canonical_json(request.configuration).encode("utf-8")) != (
        request.configuration_sha256
    ):
        raise CacheError("configuration differs from configuration_sha256")
    expected = request_key(
        route=request.route,
        model=request.model,
        configuration=request.configuration,
        body=request.body,
    )
    if expected != request.request_key:
        raise CacheError("request key does not match the request content")
    if request.measure.get("body_bytes") != len(request.body):
        raise CacheError("recorded body size differs from the posted bytes")


def _open_record(request: PreparedRequest) -> dict[str, Any]:
    return {
        "schema": RECORD_SCHEMA,
        "request_key": request.request_key,
        "route": request.route,
        "model": request.model,
        "state": STATE_OPEN,
        "body_sha256": request.body_sha256,
        "body_bytes": request.body_bytes,
        "measure": dict(request.measure),
        "configuration_sha256": request.configuration_sha256,
        "http_status": None,
        "reply_sha256": None,
        "usage": None,
        "error_class": None,
        "validation": None,
    }


class PaidCallRunner:
    """The only path to a paid transport. Every send is authorized, reserved and settled."""

    def __init__(
        self,
        *,
        store: ResponseStore,
        transport: Transport,
        authorize: Authorize,
        reserve: Reserve,
        settle: Settle,
        paid_routes: tuple[str, ...] = PAID_ROUTES,
    ) -> None:
        self._store = store
        self._transport = transport
        self._authorize = authorize
        self._reserve = reserve
        self._settle = settle
        self._paid_routes = paid_routes

    def call(self, request: PreparedRequest, policy: ReplyPolicy[T]) -> CallOutcome[T]:
        if request.route not in self._paid_routes:
            raise CacheError("only the paid competitor routes go through this runner")
        _check_integrity(request)
        key = request.request_key
        stored = self._store.load_record(key)
        if stored is not None:
            return self._replay(request, stored, policy)

        self._store.write_request(request.body_sha256, request.body)
        try:
            self._store.open_attempt(key, _open_record(request))
        except FileExistsError:
            stored = self._store.load_record(key)
            if stored is None:
                raise StoreIntegrityError("attempt marker vanished during open") from None
            return self._replay(request, stored, policy)

        token = self._authorize_and_reserve(request)
        reply = self._post(request, token)
        usage = _usage_or_none(policy, reply)
        try:
            reply_sha = self._store.write_reply(reply.body)
            self._store.mark_responded(
                key, status=reply.status, reply_sha256=reply_sha, usage=usage
            )
        finally:
            self._settle(token, usage)
        return self._validate_and_record(
            request,
            policy,
            status=reply.status,
            body=reply.body,
            usage=usage,
            from_cache=False,
        )

    def _replay(
        self, request: PreparedRequest, stored: Mapping[str, Any], policy: ReplyPolicy[T]
    ) -> CallOutcome[T]:
        if stored.get("body_sha256") != request.body_sha256 or stored.get("route") != request.route:
            raise StoreIntegrityError("stored record does not match the request")
        state = stored.get("state")
        if state != STATE_RESPONDED:
            raise AttemptBlocked(
                f"an earlier attempt for this request is {state}; "
                "the identical request is not re-sent"
            )
        reply_sha = stored.get("reply_sha256")
        status = stored.get("http_status")
        if (
            not isinstance(reply_sha, str)
            or isinstance(status, bool)
            or not isinstance(status, int)
        ):
            raise StoreIntegrityError("responded record lacks its reply")
        body = self._store.read_reply(reply_sha)
        usage = usage_from_doc(stored.get("usage"))
        return self._validate_and_record(
            request,
            policy,
            status=status,
            body=body,
            usage=usage,
            from_cache=True,
        )

    def _authorize_and_reserve(self, request: PreparedRequest) -> object:
        try:
            self._authorize(request.route, request.request_key)
            token = self._reserve(request.route, request.request_key)
        except BaseException:
            self._store.discard_open_attempt(request.request_key)
            raise
        if token is None:
            self._store.discard_open_attempt(request.request_key)
            raise ReservationRequired("no reservation was granted; nothing was sent")
        return token

    def _post(self, request: PreparedRequest, token: object) -> TransportReply:
        try:
            reply = self._transport.post(request.url, request.body, request.headers)
        except BaseException as exc:
            self._settle(token, None)  # billing unknown: stored as UNKNOWN, never zero
            self._store.mark_failed(request.request_key, error_class=type(exc).__name__)
            if isinstance(exc, Exception):
                raise TransportFailure(f"transport failed: {type(exc).__name__}") from None
            raise
        if not isinstance(reply, TransportReply):
            self._settle(token, None)
            self._store.mark_failed(request.request_key, error_class="BAD_REPLY_TYPE")
            raise TransportFailure("transport returned a value that is not a reply")
        return reply

    def _validate_and_record(
        self,
        request: PreparedRequest,
        policy: ReplyPolicy[T],
        *,
        status: int,
        body: bytes,
        usage: Usage | None,
        from_cache: bool,
    ) -> CallOutcome[T]:
        try:
            value = policy.validate(status, body)
        except ReplyRejected as exc:
            self._store.record_validation(
                request.request_key, verdict=VERDICT_REJECTED, reason=exc.reason
            )
            raise
        self._store.record_validation(request.request_key, verdict=VERDICT_VALID, reason=None)
        return CallOutcome(
            request_key=request.request_key,
            from_cache=from_cache,
            status=status,
            body=body,
            usage=usage,
            value=value,
        )


def _usage_or_none(policy: ReplyPolicy[T], reply: TransportReply) -> Usage | None:
    try:
        return policy.usage(reply.status, reply.body)
    except Exception:
        return None
