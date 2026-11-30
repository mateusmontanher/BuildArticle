"""W5 - Qwen (~9B) via OpenRouter as the third competitor of the longitudinal pilot.

Information parity: the prompt carries ``contracts.serialize_history(snapshot)`` verbatim (the
same compact public history Jev receives) plus the shared subject glossary (owned by W4,
``jev_adapter.subject_glossary``; injectable here so W5 does not block on W4).

Output contract: a strict JSON schema ``{"predictions": [{"subject_id": <enum of eligible ids>,
"error_probability": <number 0..1>}]}``. Scores are the raw, model-stated probabilities
(``score_semantics = "PROBABILITY"``); no calibration is claimed or applied.

Safety: no request is sent unless (a) the transport is ready (the live HTTP transport needs an
explicit ``live_calls_authorized=True`` *and* ``OPENROUTER_API_KEY`` in the environment), (b)
the measured prompt fits the frozen context budget (no silent truncation), and (c)
``BudgetLedger.reserve()`` accepted the worst-case cost of that attempt. Every reservation is
settled exactly once with the provider-reported usage (or a documented conservative estimate).

Retry policy (bounded, documented, counted): at most ``max_attempts`` attempts per snapshot.
Retryable: network errors, HTTP 408/429/500/502/503/504, 200-with-error-body, empty choices and
(when ``retry_on_invalid_output``) schema-invalid content. The retried request is byte-identical
(no corrective follow-up message). Terminal immediately: 401/403 (NOT_AUTHORIZED), 402
(BUDGET_EXCEEDED, provider credits), other 4xx (FAILED), ``finish_reason == "length"``
(INVALID_OUTPUT, truncation), provider mismatch (FAILED). No fallback values are ever produced.
"""

from __future__ import annotations

import hashlib
import importlib
import json
import math
import os
import random
import threading
import time
import urllib.error
import urllib.request
import uuid
from collections.abc import Callable, Mapping, Sequence
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Literal, Protocol

from buildarticle.longitudinal.contracts import (
    CONTRACT_VERSION,
    HISTORY_SERIALIZATION_VERSION,
    BudgetExceeded,
    BudgetLedger,
    HistoricalEvent,
    HistorySnapshot,
    ModelKey,
    OutcomeStatus,
    PredictionRecord,
    PredictionStatus,
    UsageRecord,
    canonical_json,
    fingerprint,
    lesson_start_seconds,
    order_by_risk,
    serialize_history,
    serialize_history_calendar_v2,
)

ADAPTER_VERSION = "lp-qwen-adapter-v1"
PROMPT_VERSION = "lp-qwen-prompt-v2"
OPENROUTER_CHAT_URL = "https://openrouter.ai/api/v1/chat/completions"
API_KEY_ENV = "OPENROUTER_API_KEY"
DEFAULT_RAW_DIR = Path("runs/longitudinal-pilot-v1/raw/QWEN")
SCHEMA_NAME = "subject_error_probabilities"

RETRYABLE_HTTP = frozenset({408, 429, 500, 502, 503, 504})
NOT_AUTHORIZED_HTTP = frozenset({401, 403})
PROVIDER_CREDIT_HTTP = 402

SYSTEM_PROMPT = (
    "You are a forecasting component in a controlled research comparison of learner models.\n"
    "You receive (1) a glossary of the grammar subjects and (2) the complete observed practice "
    "history of one simulated language learner, as compact JSON whose fields are explained in "
    "its 'legend'.\n"
    "The history writes subjects as short codes; its 'subject_codes' mapping gives the subject "
    "id of every code, and 'lessons' lists every completed lesson, oldest first.\n"
    "Task: for EACH subject id whose code starts with 'S' in 'subject_codes', state the "
    "probability that the learner answers incorrectly (outcome 1 = error) an eligible exercise "
    "of that subject in the next lesson, held on day 'prediction_day'.\n"
    "Base every estimate exclusively on the observed history and the glossary. Do not assume "
    "any information that is not present. Outcome NA means not assessable: it is neither an "
    "error nor a correct answer. A subject with little or no history still needs your best "
    "probability estimate.\n"
    "Answer with a single JSON object that matches the provided schema: "
    '{"predictions": [{"subject_id": "<id>", "error_probability": <number from 0 to 1>}]}, '
    "with exactly one entry per listed subject and no other subject. Do not include "
    "explanations, reasoning, comments, markdown or any text outside the JSON object."
)


# --------------------------------------------------------------------------------------------
# Frozen inference configuration
# --------------------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class QwenInferenceConfig:
    """Frozen, fingerprinted inference configuration (proposal; see report DECISION NEEDED).

    Provider facts (2026-11-30, public catalog ``/api/v1/models/qwen/qwen3.5-9b/endpoints``):
    endpoint ``deepinfra/bf16`` serves ``qwen/qwen3.5-9b-20260310`` in bf16, 262,144 context,
    81,920 max completion tokens, US$0.10/US$0.15 per Mtok, supports seed, reasoning,
    response_format and structured_outputs, listed in the public ZDR endpoint list.
    """

    model_id: str = "qwen/qwen3.5-9b"
    calendar_serialization_v2: bool = False
    canonical_slug: str = "qwen/qwen3.5-9b-20260310"
    provider_order: tuple[str, ...] = ("deepinfra/bf16",)
    expected_provider_name: str = "DeepInfra"
    allow_fallbacks: bool = False
    require_parameters: bool = True
    data_collection: Literal["allow", "deny"] = "deny"
    zdr: bool = True
    quantizations: tuple[str, ...] = ("bf16",)
    temperature: float = 0.0
    top_p: float = 1.0
    seed: int = 1
    reasoning_effort: Literal["none", "minimal", "low", "medium", "high"] = "none"
    max_tokens: int = 2048
    context_budget_tokens: int = 200_000
    """Strict byte upper bound; L2 smoke (2026-11-30) measured ~72.6k upper-bound tokens at day 50
    on the real bank (dense co-tags), so 65,536 rejected late days. 200,000 + max_tokens still
    fits the 262,144 window, so no truncation is ever needed (coordinator pre-freeze change)."""
    """Frozen budget on the UPPER-BOUND prompt-token measure (UTF-8 bytes + per-message
    overhead); far below the 262,144-token window so no truncation can occur."""
    per_message_overhead_tokens: int = 32
    endpoint_price_prompt_usd_per_mtok: float = 0.10
    endpoint_price_completion_usd_per_mtok: float = 0.15
    price_ceiling_prompt_usd_per_mtok: float = 0.20
    """Reservation price (2x the pinned endpoint price: catalog prices were observed to drift
    within minutes and the ``deepinfra/bf16`` tag may also match the priority tier)."""
    price_ceiling_completion_usd_per_mtok: float = 0.30
    max_attempts: int = 3
    retry_on_invalid_output: bool = True
    backoff_base_s: float = 2.0
    backoff_cap_s: float = 60.0
    request_timeout_s: float = 120.0
    system_prompt: str = SYSTEM_PROMPT
    prompt_version: str = PROMPT_VERSION
    schema_name: str = SCHEMA_NAME
    glossary_source: str = (
        "buildarticle.longitudinal.adapters.jev_adapter.history_glossary"
        "@lp-subject-glossary-v1/c064-shared-es-en-v2.1"
    )
    """Identity of the shared glossary; each request's sha256 (requests/<sha>.json) binds the
    exact glossary text actually sent."""

    def __post_init__(self) -> None:
        if not 1 <= self.max_attempts <= 5:
            raise ValueError("max_attempts must be within 1..5")
        if self.max_tokens < 1 or self.context_budget_tokens < 1:
            raise ValueError("token limits must be positive")
        if not (0.0 <= self.temperature <= 2.0 and 0.0 < self.top_p <= 1.0):
            raise ValueError("invalid sampling parameters")
        if self.price_ceiling_prompt_usd_per_mtok < self.endpoint_price_prompt_usd_per_mtok:
            raise ValueError("prompt price ceiling below endpoint price")
        if self.price_ceiling_completion_usd_per_mtok < self.endpoint_price_completion_usd_per_mtok:
            raise ValueError("completion price ceiling below endpoint price")

    @property
    def model_version(self) -> str:
        return f"{self.canonical_slug}@{'+'.join(self.provider_order)}"

    def provider_routing(self) -> dict[str, Any]:
        return {
            "order": list(self.provider_order),
            "allow_fallbacks": self.allow_fallbacks,
            "require_parameters": self.require_parameters,
            "data_collection": self.data_collection,
            "zdr": self.zdr,
            "quantizations": list(self.quantizations),
        }

    def document(self) -> dict[str, Any]:
        doc = asdict(self)
        if not self.calendar_serialization_v2:
            doc.pop("calendar_serialization_v2")
        doc.update(
            {
                "adapter_version": ADAPTER_VERSION,
                "contract_version": CONTRACT_VERSION,
                "history_serialization_version": HISTORY_SERIALIZATION_VERSION,
                "system_prompt_sha256": hashlib.sha256(
                    self.system_prompt.encode("utf-8")
                ).hexdigest(),
                "score_semantics": "PROBABILITY",
            }
        )
        if self.calendar_serialization_v2:
            doc["history_serialization_version"] = "lp-history-calendar-v2"
        return doc

    def fingerprint(self) -> str:
        return fingerprint(self.document())

    def worst_case_usd(self, prompt_tokens_upper: int) -> float:
        return (
            prompt_tokens_upper * self.price_ceiling_prompt_usd_per_mtok
            + self.max_tokens * self.price_ceiling_completion_usd_per_mtok
        ) / 1e6

    def prompt_only_worst_case_usd(self, prompt_tokens_upper: int) -> float:
        return prompt_tokens_upper * self.price_ceiling_prompt_usd_per_mtok / 1e6

    def endpoint_cost_usd(self, prompt_tokens: int, completion_tokens: int) -> float:
        return (
            prompt_tokens * self.endpoint_price_prompt_usd_per_mtok
            + completion_tokens * self.endpoint_price_completion_usd_per_mtok
        ) / 1e6


# --------------------------------------------------------------------------------------------
# Glossary (shared with W4 / Jev)
# --------------------------------------------------------------------------------------------

GlossaryProvider = Callable[[HistorySnapshot], Mapping[str, str]]
"""Snapshot -> glossary (every eligible subject; may add co-tag subjects, as Jev's does)."""


class GlossaryUnavailable(RuntimeError):
    """The shared subject glossary cannot be loaded (no fallback text is invented)."""


def default_glossary_provider(snapshot: HistorySnapshot) -> Mapping[str, str]:
    """W4's shared glossary: ``jev_adapter.history_glossary(snapshot)`` (eligible subjects plus
    known co-tags, frozen taxonomy ``c064-shared-es-en-v2.1``), i.e. exactly what Jev receives.
    Falls back to ``jev_adapter.subject_glossary(eligible ids)`` only if the former is absent."""
    try:
        module = importlib.import_module("buildarticle.longitudinal.adapters.jev_adapter")
    except Exception as exc:  # noqa: BLE001 - any import failure means "unavailable"
        raise GlossaryUnavailable(f"jev_adapter not importable: {exc!r}") from exc
    history_fn = getattr(module, "history_glossary", None)
    subject_fn = getattr(module, "subject_glossary", None)
    try:
        if callable(history_fn):
            value = history_fn(snapshot)
        elif callable(subject_fn):
            value = subject_fn(tuple(snapshot.eligible_subject_ids))
        else:
            raise GlossaryUnavailable("jev_adapter exposes no glossary function")
    except GlossaryUnavailable:
        raise
    except Exception as exc:  # noqa: BLE001 - e.g. KeyError (unknown id), taxonomy sha drift
        raise GlossaryUnavailable(f"shared glossary failed: {exc!r}") from exc
    if not isinstance(value, Mapping):
        raise GlossaryUnavailable("glossary function did not produce a mapping")
    return {str(k): str(v) for k, v in value.items()}


# --------------------------------------------------------------------------------------------
# Prompt, schema, payload and token measurement
# --------------------------------------------------------------------------------------------


def output_schema(eligible_subject_ids: Sequence[str]) -> dict[str, Any]:
    return {
        "type": "object",
        "additionalProperties": False,
        "required": ["predictions"],
        "properties": {
            "predictions": {
                "type": "array",
                "items": {
                    "type": "object",
                    "additionalProperties": False,
                    "required": ["subject_id", "error_probability"],
                    "properties": {
                        "subject_id": {"type": "string", "enum": list(eligible_subject_ids)},
                        "error_probability": {"type": "number", "minimum": 0, "maximum": 1},
                    },
                },
            }
        },
    }


def render_user_message(history_json: str, glossary: Mapping[str, str]) -> str:
    return (
        "SUBJECT GLOSSARY (JSON object, subject_id -> description):\n"
        f"{canonical_json(dict(glossary))}\n\n"
        f"OBSERVED HISTORY (JSON, format {HISTORY_SERIALIZATION_VERSION}):\n"
        f"{history_json}\n\n"
        "Return the predictions JSON object now."
    )


def build_request_payload(
    config: QwenInferenceConfig, snapshot: HistorySnapshot, glossary: Mapping[str, str]
) -> dict[str, Any]:
    """The exact OpenRouter chat-completions body (deterministic; hashed for provenance).

    The glossary is rendered in full (eligible subjects plus any co-tag subjects it carries)."""
    eligible = snapshot.eligible_subject_ids
    missing = [s for s in eligible if not str(glossary.get(s, "")).strip()]
    if missing:
        raise GlossaryUnavailable(f"glossary missing subjects {missing}")
    return {
        "model": config.model_id,
        "messages": [
            {
                "role": "system",
                "content": (
                    config.system_prompt.replace("prediction_day", "prediction_elapsed_day")
                    + "\nLesson indices and elapsed days are distinct; outcomes and practice "
                    "belong only to the target, secondary tags are metadata."
                    if config.calendar_serialization_v2
                    else config.system_prompt
                ),
            },
            {
                "role": "user",
                "content": render_user_message(
                    serialize_history_calendar_v2(snapshot)
                    if config.calendar_serialization_v2
                    else serialize_history(snapshot),
                    glossary,
                ),
            },
        ],
        "temperature": config.temperature,
        "top_p": config.top_p,
        "seed": config.seed,
        "max_tokens": config.max_tokens,
        "reasoning": {"effort": config.reasoning_effort},
        "response_format": {
            "type": "json_schema",
            "json_schema": {
                "name": config.schema_name,
                "strict": True,
                "schema": output_schema(eligible),
            },
        },
        "provider": config.provider_routing(),
        "stream": False,
    }


def upper_bound_tokens(text: str) -> int:
    """Rigorous upper bound for byte-level BPE tokenizers (Qwen3): every token >= 1 byte."""
    return len(text.encode("utf-8"))


def heuristic_tokens(text: str) -> int:
    """UNCALIBRATED central estimate: Qwen pre-tokenization splits digits individually;
    other characters assumed ~3 per token. Calibrate against reported ``prompt_tokens``."""
    digits = sum(1 for c in text if c.isdigit())
    return digits + math.ceil((len(text) - digits) / 3.0)


def prompt_tokens_upper(payload: Mapping[str, Any], overhead_per_message: int) -> int:
    messages: Sequence[Mapping[str, Any]] = payload["messages"]
    return sum(upper_bound_tokens(str(m["content"])) + overhead_per_message for m in messages)


def prompt_tokens_heuristic(payload: Mapping[str, Any], overhead_per_message: int) -> int:
    messages: Sequence[Mapping[str, Any]] = payload["messages"]
    return sum(heuristic_tokens(str(m["content"])) + overhead_per_message for m in messages)


# --------------------------------------------------------------------------------------------
# Output validation
# --------------------------------------------------------------------------------------------


class OutputInvalid(ValueError):
    """Model content violates the output contract (reason in ``args[0]``)."""


def _reject_constant(name: str) -> float:
    raise OutputInvalid(f"NON_FINITE_LITERAL:{name}")


def parse_predictions(content: str, eligible_subject_ids: Sequence[str]) -> dict[str, float]:
    """Strict validation: JSON object, exact keys, exact coverage, no duplicates, no unknown
    ids, real finite numbers within [0, 1]. No repair (no fence stripping, no coercion)."""
    try:
        doc = json.loads(content, parse_constant=_reject_constant)
    except OutputInvalid:
        raise
    except (json.JSONDecodeError, TypeError) as exc:
        raise OutputInvalid(f"NOT_JSON:{exc.__class__.__name__}") from exc
    if not isinstance(doc, dict) or set(doc) != {"predictions"}:
        raise OutputInvalid("TOP_LEVEL_SHAPE")
    items = doc["predictions"]
    if not isinstance(items, list):
        raise OutputInvalid("PREDICTIONS_NOT_ARRAY")
    eligible = set(eligible_subject_ids)
    out: dict[str, float] = {}
    for item in items:
        if not isinstance(item, dict) or set(item) != {"subject_id", "error_probability"}:
            raise OutputInvalid("ITEM_SHAPE")
        sid = item["subject_id"]
        p = item["error_probability"]
        if not isinstance(sid, str) or sid not in eligible:
            raise OutputInvalid("UNKNOWN_SUBJECT")
        if sid in out:
            raise OutputInvalid("DUPLICATE_SUBJECT")
        if isinstance(p, bool) or not isinstance(p, int | float):
            raise OutputInvalid("PROBABILITY_NOT_NUMBER")
        value = float(p)
        if not math.isfinite(value):
            raise OutputInvalid("PROBABILITY_NOT_FINITE")
        if not 0.0 <= value <= 1.0:
            raise OutputInvalid("PROBABILITY_OUT_OF_RANGE")
        out[sid] = value
    if set(out) != eligible:
        raise OutputInvalid("MISSING_SUBJECTS")
    return out


# --------------------------------------------------------------------------------------------
# Transports
# --------------------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class TransportResponse:
    status: int
    body: bytes
    headers: Mapping[str, str] = field(default_factory=dict)


class TransportError(RuntimeError):
    """Network-level failure with no HTTP response (charge unknown)."""

    def __init__(self, message: str, *, retryable: bool = True) -> None:
        super().__init__(message)
        self.retryable = retryable


class Transport(Protocol):
    name: str

    def ready(self) -> str | None:
        """``None`` when requests may be sent; otherwise the reason they may not."""
        ...

    def post(self, payload: Mapping[str, Any], *, timeout_s: float) -> TransportResponse: ...


class OpenRouterHttpTransport:
    """Real OpenRouter transport (stdlib only). Refuses unless explicitly authorized."""

    name = "openrouter-http"

    def __init__(
        self,
        *,
        live_calls_authorized: bool = False,
        url: str = OPENROUTER_CHAT_URL,
        environ: Mapping[str, str] | None = None,
    ) -> None:
        self._authorized = live_calls_authorized
        self._url = url
        self._environ = os.environ if environ is None else environ

    def _key(self) -> str | None:
        key = self._environ.get(API_KEY_ENV, "").strip()
        return key or None

    def ready(self) -> str | None:
        if not self._authorized:
            return "LIVE_CALLS_NOT_AUTHORIZED: paid OpenRouter calls require explicit approval"
        if self._key() is None:
            return f"MISSING_CREDENTIALS: {API_KEY_ENV} not set"
        return None

    def post(self, payload: Mapping[str, Any], *, timeout_s: float) -> TransportResponse:
        reason = self.ready()
        if reason is not None:
            raise TransportError(reason, retryable=False)
        request = urllib.request.Request(
            self._url,
            data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
            headers={
                "Authorization": f"Bearer {self._key()}",
                "Content-Type": "application/json",
            },
            method="POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=timeout_s) as resp:
                return TransportResponse(
                    status=int(resp.status), body=resp.read(), headers=dict(resp.headers.items())
                )
        except urllib.error.HTTPError as exc:
            return TransportResponse(
                status=int(exc.code), body=exc.read(), headers=dict(exc.headers.items())
            )
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            raise TransportError(f"NETWORK:{exc.__class__.__name__}:{exc}") from exc


def openrouter_body(
    content: str | None,
    *,
    prompt_tokens: int | None = 1000,
    completion_tokens: int | None = 200,
    reasoning_tokens: int | None = 0,
    cached_tokens: int | None = 0,
    cost: float | None = 0.00013,
    finish_reason: str = "stop",
    provider: str | None = "DeepInfra",
    model: str = "qwen/qwen3.5-9b-20260310",
) -> bytes:
    """An OpenRouter-shaped chat-completions body (for the mock transport and tests)."""
    usage: dict[str, Any] = {
        "prompt_tokens": prompt_tokens,
        "completion_tokens": completion_tokens,
        "total_tokens": (prompt_tokens or 0) + (completion_tokens or 0),
        "cost": cost,
        "prompt_tokens_details": {"cached_tokens": cached_tokens},
        "completion_tokens_details": {"reasoning_tokens": reasoning_tokens},
    }
    body: dict[str, Any] = {
        "id": "gen-mock",
        "object": "chat.completion",
        "model": model,
        "choices": [
            {
                "index": 0,
                "finish_reason": finish_reason,
                "message": {"role": "assistant", "content": content},
            }
        ],
        "usage": usage,
    }
    if provider is not None:
        body["provider"] = provider
    return json.dumps(body).encode("utf-8")


def deterministic_mock_reply(payload: Mapping[str, Any]) -> TransportResponse:
    """Valid, deterministic reply: p(subject) = hash(subject, user message) in [0, 1]."""
    schema = payload["response_format"]["json_schema"]["schema"]
    eligible: list[str] = schema["properties"]["predictions"]["items"]["properties"]["subject_id"][
        "enum"
    ]
    user = str(payload["messages"][-1]["content"])
    user_sha = hashlib.sha256(user.encode("utf-8")).hexdigest()
    preds = []
    for sid in eligible:
        h = hashlib.sha256(f"{sid}|{user_sha}".encode()).hexdigest()
        preds.append(
            {"subject_id": sid, "error_probability": round(int(h[:8], 16) / 0xFFFFFFFF, 4)}
        )
    content = json.dumps({"predictions": preds})
    prompt = sum(heuristic_tokens(str(m["content"])) for m in payload["messages"])
    completion = heuristic_tokens(content)
    cost = (prompt * 0.10 + completion * 0.15) / 1e6
    return TransportResponse(
        200,
        openrouter_body(
            content, prompt_tokens=prompt, completion_tokens=completion, cost=round(cost, 10)
        ),
    )


MockStep = TransportResponse | TransportError | Callable[[Mapping[str, Any]], TransportResponse]


class MockTransport:
    """Deterministic offline transport. Plays ``script`` in order, then ``default``."""

    name = "mock"

    def __init__(
        self,
        script: Sequence[MockStep] = (),
        *,
        default: Callable[[Mapping[str, Any]], TransportResponse] | None = (
            deterministic_mock_reply
        ),
        ready_reason: str | None = None,
    ) -> None:
        self._script = list(script)
        self._default = default
        self._ready_reason = ready_reason
        self.requests: list[dict[str, Any]] = []

    def ready(self) -> str | None:
        return self._ready_reason

    def post(self, payload: Mapping[str, Any], *, timeout_s: float) -> TransportResponse:
        self.requests.append(json.loads(json.dumps(payload)))
        step: MockStep | None = self._script.pop(0) if self._script else self._default
        if step is None:
            raise TransportError("MOCK_SCRIPT_EXHAUSTED", retryable=False)
        if isinstance(step, TransportError):
            raise step
        if isinstance(step, TransportResponse):
            return step
        return step(payload)


# --------------------------------------------------------------------------------------------
# Adapter
# --------------------------------------------------------------------------------------------


@dataclass(slots=True)
class _Attempt:
    """Outcome of interpreting one transport attempt."""

    kind: Literal["OK", "RETRY", "TERMINAL"]
    status: PredictionStatus
    detail: str | None
    usage: UsageRecord
    probabilities: dict[str, float] | None = None
    retry_after_s: float | None = None
    warnings: tuple[str, ...] = ()


def _int_or_none(value: object) -> int | None:
    if isinstance(value, bool) or not isinstance(value, int | float):
        return None
    return int(value)


def _sum_optional(values: Sequence[int | None]) -> int | None:
    present = [v for v in values if v is not None]
    return sum(present) if present else None


def _sum_optional_f(values: Sequence[float | None]) -> float | None:
    present = [v for v in values if v is not None]
    return sum(present) if present else None


class QwenAdapter:
    """``PredictorAdapter`` for Qwen3.5-9B on OpenRouter (never raises for provider failures)."""

    model_key: ModelKey = "QWEN"

    def __init__(
        self,
        *,
        transport: Transport,
        ledger: BudgetLedger,
        config: QwenInferenceConfig | None = None,
        glossary: GlossaryProvider = default_glossary_provider,
        raw_dir: Path = DEFAULT_RAW_DIR,
        sleep: Callable[[float], None] = time.sleep,
        clock: Callable[[], float] = time.perf_counter,
    ) -> None:
        self.config = config if config is not None else QwenInferenceConfig()
        self.model_id = self.config.model_id
        self.model_version = self.config.model_version
        self._transport = transport
        self._ledger = ledger
        self._glossary = glossary
        self._raw_dir = Path(raw_dir)
        self._sleep = sleep
        self._clock = clock
        self._fingerprint = self.config.fingerprint()
        self._lock = threading.Lock()

    def config_fingerprint(self) -> str:
        return self._fingerprint

    # -- public ---------------------------------------------------------------------------

    def build_payload(self, snapshot: HistorySnapshot) -> dict[str, Any]:
        glossary = self._load_glossary(snapshot)
        return build_request_payload(self.config, snapshot, glossary)

    def predict(self, snapshot: HistorySnapshot) -> PredictionRecord:
        started = self._clock()
        eligible = snapshot.eligible_subject_ids
        if not eligible:
            return self._record(snapshot, "FAILED", started, [], "NO_ELIGIBLE_SUBJECTS")
        reason = self._transport.ready()
        if reason is not None:
            return self._record(snapshot, "NOT_AUTHORIZED", started, [], reason)
        try:
            payload = self.build_payload(snapshot)
        except GlossaryUnavailable as exc:
            return self._record(snapshot, "FAILED", started, [], f"GLOSSARY_UNAVAILABLE:{exc}")
        request_sha = fingerprint(payload)
        upper = prompt_tokens_upper(payload, self.config.per_message_overhead_tokens)
        if upper > self.config.context_budget_tokens:
            return self._record(
                snapshot,
                "CONTEXT_EXCEEDED",
                started,
                [],
                f"PROMPT_UPPER_BOUND_TOKENS={upper}>BUDGET={self.config.context_budget_tokens}",
            )
        self._write_once(self._raw_dir / "requests" / f"{request_sha}.json", payload)
        reservation = self.config.worst_case_usd(upper)
        usages: list[UsageRecord] = []
        raw_shas: list[str] = []
        last_status: PredictionStatus = "FAILED"
        last_detail: str | None = None
        retry_after: float | None = None
        call = uuid.uuid4().hex[:12]  # re-running a snapshot never collides with old ledger keys
        for attempt in range(1, self.config.max_attempts + 1):
            if attempt > 1:
                self._sleep(self._backoff(attempt, retry_after))
            key = (
                f"QWEN/{snapshot.trajectory_id}/d{snapshot.as_of_day:02d}"
                f"/{snapshot.snapshot_id[:16]}/c{call}/a{attempt}"
            )
            try:
                self._ledger.reserve("QWEN", reservation, key=key)
            except BudgetExceeded as exc:
                detail = f"BUDGET_EXCEEDED at attempt {attempt}: {exc}"
                if last_detail:
                    detail += f" (previous: {last_detail})"
                return self._record(snapshot, "BUDGET_EXCEEDED", started, usages, detail, raw_shas)
            t0 = self._clock()
            try:
                response = self._transport.post(payload, timeout_s=self.config.request_timeout_s)
            except Exception as exc:  # noqa: BLE001 - provider failures never propagate
                retryable = isinstance(exc, TransportError) and exc.retryable
                usage = self._usage_unknown_charge(reservation, (self._clock() - t0) * 1e3)
                self._ledger.settle(key, usage)
                usages.append(usage)
                last_status, last_detail = "FAILED", f"TRANSPORT:{exc}"
                retry_after = None
                self._log_attempt(key, request_sha, None, None, usage, last_detail, ())
                if not retryable:
                    break
                continue
            latency_ms = (self._clock() - t0) * 1e3
            outcome = self._interpret(response, eligible, upper, latency_ms)
            self._ledger.settle(key, outcome.usage)
            usages.append(outcome.usage)
            raw_sha = self._save_raw(response.body)
            raw_shas.append(raw_sha)
            self._log_attempt(
                key,
                request_sha,
                raw_sha,
                response.status,
                outcome.usage,
                outcome.detail,
                outcome.warnings,
            )
            if outcome.kind == "OK" and outcome.probabilities is not None:
                return self._record(
                    snapshot, "OK", started, usages, None, raw_shas, outcome.probabilities
                )
            last_status, last_detail = outcome.status, outcome.detail
            retry_after = outcome.retry_after_s
            if outcome.kind == "TERMINAL":
                break
        detail = f"{last_detail} after {len(usages)} attempt(s)"
        return self._record(snapshot, last_status, started, usages, detail, raw_shas)

    # -- interpretation ----------------------------------------------------------------------

    def _interpret(
        self,
        response: TransportResponse,
        eligible: Sequence[str],
        upper: int,
        latency_ms: float,
    ) -> _Attempt:
        cfg = self.config
        retry_after = _parse_retry_after(response.headers)
        body: Any = None
        try:
            body = json.loads(response.body.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            body = None
        usage = self._usage_from_body(body, upper, latency_ms)
        status = response.status
        if status != 200:
            if status in NOT_AUTHORIZED_HTTP:
                return _Attempt("TERMINAL", "NOT_AUTHORIZED", f"HTTP_{status}", usage)
            if status == PROVIDER_CREDIT_HTTP:
                return _Attempt("TERMINAL", "BUDGET_EXCEEDED", "HTTP_402_PROVIDER_CREDITS", usage)
            if status in RETRYABLE_HTTP:
                return _Attempt("RETRY", "FAILED", f"HTTP_{status}", usage, None, retry_after)
            return _Attempt("TERMINAL", "FAILED", f"HTTP_{status}", usage)
        if not isinstance(body, dict):
            return _Attempt("RETRY", "FAILED", "NON_JSON_BODY", usage)
        error = body.get("error")
        if error is not None:
            code = _int_or_none(error.get("code")) if isinstance(error, dict) else None
            if code in NOT_AUTHORIZED_HTTP:
                return _Attempt("TERMINAL", "NOT_AUTHORIZED", f"BODY_ERROR_{code}", usage)
            if code == PROVIDER_CREDIT_HTTP:
                return _Attempt("TERMINAL", "BUDGET_EXCEEDED", "BODY_ERROR_402", usage)
            return _Attempt("RETRY", "FAILED", f"BODY_ERROR_{code}", usage, None, retry_after)
        provider = body.get("provider")
        if isinstance(provider, str) and provider != cfg.expected_provider_name:
            return _Attempt("TERMINAL", "FAILED", f"PROVIDER_MISMATCH:{provider}", usage)
        if usage.input_tokens is not None and usage.input_tokens > cfg.context_budget_tokens:
            return _Attempt(
                "TERMINAL",
                "CONTEXT_EXCEEDED",
                f"REPORTED_PROMPT_TOKENS={usage.input_tokens}>BUDGET={cfg.context_budget_tokens}",
                usage,
            )
        choices = body.get("choices")
        if not isinstance(choices, list) or not choices or not isinstance(choices[0], dict):
            return _Attempt("RETRY", "FAILED", "EMPTY_CHOICES", usage)
        warnings: list[str] = []
        if cfg.reasoning_effort == "none" and (usage.reasoning_tokens or 0) > 0:
            warnings.append(f"REASONING_TOKENS_DESPITE_DISABLED={usage.reasoning_tokens}")
        if provider is None:
            warnings.append("PROVIDER_NOT_REPORTED")
        choice = choices[0]
        finish = choice.get("finish_reason")
        message = choice.get("message")
        content = message.get("content") if isinstance(message, dict) else None
        invalid_kind: Literal["RETRY", "TERMINAL"] = (
            "RETRY" if cfg.retry_on_invalid_output else "TERMINAL"
        )
        if finish == "length":
            return _Attempt(
                "TERMINAL",
                "INVALID_OUTPUT",
                "TRUNCATED_MAX_TOKENS",
                usage,
                warnings=tuple(warnings),
            )
        if not isinstance(content, str) or not content.strip():
            return _Attempt(
                invalid_kind, "INVALID_OUTPUT", "EMPTY_CONTENT", usage, warnings=tuple(warnings)
            )
        try:
            probabilities = parse_predictions(content, eligible)
        except OutputInvalid as exc:
            return _Attempt(
                invalid_kind,
                "INVALID_OUTPUT",
                f"INVALID:{exc.args[0]}",
                usage,
                warnings=tuple(warnings),
            )
        return _Attempt("OK", "OK", None, usage, probabilities, warnings=tuple(warnings))

    def _usage_from_body(self, body: Any, upper: int, latency_ms: float) -> UsageRecord:
        usage = body.get("usage") if isinstance(body, dict) else None
        if not isinstance(usage, dict):
            return UsageRecord(
                component="QWEN",
                category="COMPETITOR",
                requests=1,
                cost_usd_estimated=self.config.prompt_only_worst_case_usd(upper),
                cost_basis="NO_USAGE_REPORTED: prompt-processing worst case at price ceiling",
                wall_ms=latency_ms,
            )
        prompt = _int_or_none(usage.get("prompt_tokens"))
        completion = _int_or_none(usage.get("completion_tokens"))
        p_details = usage.get("prompt_tokens_details")
        c_details = usage.get("completion_tokens_details")
        cached = (
            _int_or_none(p_details.get("cached_tokens")) if isinstance(p_details, dict) else None
        )
        reasoning = (
            _int_or_none(c_details.get("reasoning_tokens")) if isinstance(c_details, dict) else None
        )
        cost_raw = usage.get("cost")
        cost = (
            float(cost_raw)
            if isinstance(cost_raw, int | float) and not isinstance(cost_raw, bool)
            else None
        )
        estimated = (
            self.config.endpoint_cost_usd(prompt, completion)
            if prompt is not None and completion is not None
            else self.config.prompt_only_worst_case_usd(upper)
        )
        return UsageRecord(
            component="QWEN",
            category="COMPETITOR",
            requests=1,
            primitive_evaluations=1,
            input_tokens=prompt,
            output_tokens=completion,
            reasoning_tokens=reasoning,
            cached_tokens=cached,
            credits=cost,
            cost_usd_observed=cost,
            cost_usd_estimated=estimated,
            cost_basis=(
                "observed: OpenRouter usage.cost (credits, USD-denominated); estimated: "
                f"reported tokens x pinned endpoint price "
                f"{self.config.endpoint_price_prompt_usd_per_mtok}/"
                f"{self.config.endpoint_price_completion_usd_per_mtok} USD/Mtok"
            ),
            wall_ms=latency_ms,
        )

    def _usage_unknown_charge(self, reservation: float, latency_ms: float) -> UsageRecord:
        return UsageRecord(
            component="QWEN",
            category="COMPETITOR",
            requests=1,
            cost_usd_estimated=reservation,
            cost_basis="UNKNOWN_CHARGE: transport exception; worst-case reservation retained",
            wall_ms=latency_ms,
        )

    # -- helpers -------------------------------------------------------------------------

    def _load_glossary(self, snapshot: HistorySnapshot) -> dict[str, str]:
        try:
            glossary = self._glossary(snapshot)
        except GlossaryUnavailable:
            raise
        except Exception as exc:  # noqa: BLE001
            raise GlossaryUnavailable(f"glossary provider failed: {exc!r}") from exc
        missing = [s for s in snapshot.eligible_subject_ids if not str(glossary.get(s, "")).strip()]
        if missing:
            raise GlossaryUnavailable(f"glossary missing subjects {missing}")
        return {str(k): str(v) for k, v in sorted(glossary.items())}

    def _backoff(self, attempt: int, retry_after: float | None) -> float:
        if retry_after is not None:
            return min(max(retry_after, 0.0), self.config.backoff_cap_s)
        return min(self.config.backoff_base_s * (2.0 ** (attempt - 2)), self.config.backoff_cap_s)

    def _save_raw(self, body: bytes) -> str:
        sha = hashlib.sha256(body).hexdigest()
        path = self._raw_dir / f"{sha}.json"
        if not path.exists():
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(body)
        return sha

    def _write_once(self, path: Path, value: object) -> None:
        if not path.exists():
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(canonical_json(value), encoding="utf-8")

    def _log_attempt(
        self,
        key: str,
        request_sha: str,
        raw_sha: str | None,
        http_status: int | None,
        usage: UsageRecord,
        detail: str | None,
        warnings: Sequence[str],
    ) -> None:
        line = canonical_json(
            {
                "key": key,
                "request_sha256": request_sha,
                "raw_response_sha256": raw_sha,
                "http_status": http_status,
                "detail": detail,
                "warnings": list(warnings),
                "usage": asdict(usage),
                "adapter_config_fingerprint": self._fingerprint,
                "transport": self._transport.name,
            }
        )
        self._raw_dir.mkdir(parents=True, exist_ok=True)
        with self._lock, (self._raw_dir / "attempts.jsonl").open("a", encoding="utf-8") as fh:
            fh.write(line + "\n")

    def _record(
        self,
        snapshot: HistorySnapshot,
        status: PredictionStatus,
        started: float,
        usages: Sequence[UsageRecord],
        detail: str | None,
        raw_shas: Sequence[str] = (),
        probabilities: Mapping[str, float] | None = None,
    ) -> PredictionRecord:
        wall_ms = (self._clock() - started) * 1e3
        bases = sorted({u.cost_basis for u in usages if u.cost_basis})
        usage = UsageRecord(
            component="QWEN",
            category="COMPETITOR",
            requests=sum(u.requests for u in usages),
            primitive_evaluations=sum(u.primitive_evaluations for u in usages),
            input_tokens=_sum_optional([u.input_tokens for u in usages]),
            output_tokens=_sum_optional([u.output_tokens for u in usages]),
            reasoning_tokens=_sum_optional([u.reasoning_tokens for u in usages]),
            cached_tokens=_sum_optional([u.cached_tokens for u in usages]),
            credits=_sum_optional_f([u.credits for u in usages]),
            cost_usd_observed=_sum_optional_f([u.cost_usd_observed for u in usages]),
            cost_usd_estimated=_sum_optional_f([u.cost_usd_estimated for u in usages]),
            cost_basis=" | ".join(bases),
            retries=max(len(usages) - 1, 0),
            wall_ms=wall_ms,
        )
        ok = status == "OK" and probabilities is not None
        risk = dict(probabilities) if ok and probabilities is not None else None
        return PredictionRecord(
            snapshot_id=snapshot.snapshot_id,
            trajectory_id=snapshot.trajectory_id,
            day=snapshot.as_of_day,
            model_key=self.model_key,
            model_id=self.model_id,
            model_version=self.model_version,
            eligible_subject_ids=snapshot.eligible_subject_ids,
            status=status,
            ordered_subject_ids=order_by_risk(risk) if risk is not None else (),
            score_semantics="PROBABILITY",
            risk_by_subject=risk,
            raw_scores=dict(risk) if risk is not None else None,
            usage=usage,
            latency_ms=wall_ms,
            failure_detail=detail,
            raw_response_sha256=tuple(raw_shas),
            adapter_config_fingerprint=self._fingerprint,
        )


def _parse_retry_after(headers: Mapping[str, str]) -> float | None:
    for name, value in headers.items():
        if name.lower() == "retry-after":
            try:
                return float(value)
            except ValueError:
                return None
    return None


# --------------------------------------------------------------------------------------------
# Token-growth and pilot cost estimate (offline, synthetic)
# --------------------------------------------------------------------------------------------


def synthetic_subject_ids(n_subjects: int = 21) -> tuple[str, ...]:
    """30-character ids (the frozen taxonomy's mean id length is 30.3 characters)."""
    return tuple(sorted(f"tense_aspect.synthetic_subj_{i:02d}" for i in range(n_subjects)))


def synthetic_glossary(
    subject_ids: Sequence[str], *, chars: int = 171, n_entries: int | None = None
) -> dict[str, str]:
    """Synthetic glossary of the real length profile (taxonomy c064 v2.1: 38 subjects, mean
    entry 171 characters). ``n_entries`` > len(ids) adds co-tag-only entries (worst case 38)."""
    ids = list(subject_ids)
    extra = max((n_entries or len(ids)) - len(ids), 0)
    ids += [f"tense_aspect.synthetic_cotag_{i:02d}" for i in range(extra)]
    return {s: (f"Synthetic description of {s}. " * 10)[:chars] for s in sorted(ids)}


def synthetic_snapshot(
    n_events: int,
    *,
    n_subjects: int = 21,
    events_per_day: int = 8,
    seed: int = 0,
    trajectory: str = "lp1-A-r1",
) -> HistorySnapshot:
    """Synthetic public history of ``n_events`` attempts (``events_per_day`` per lesson)."""
    rng = random.Random(seed)
    subjects = synthetic_subject_ids(n_subjects)
    events: list[HistoricalEvent] = []
    for i in range(n_events):
        day, position = divmod(i, events_per_day)
        day += 1
        target = subjects[rng.randrange(n_subjects)]
        tags = {target}
        if rng.random() < 0.3:
            tags.add(subjects[rng.randrange(n_subjects)])
        statuses: tuple[OutcomeStatus, ...] = ("CORRECT", "INCORRECT", "NOT_ASSESSABLE")
        status = rng.choices(statuses, [0.6, 0.35, 0.05])[0]
        y = {"CORRECT": 0, "INCORRECT": 1, "NOT_ASSESSABLE": None}[status]
        events.append(
            HistoricalEvent(
                event_id=f"{trajectory}/d{day:02d}/p{position:02d}",
                trajectory_id=trajectory,
                lesson_id=f"{trajectory}/d{day:02d}",
                day=day,
                position=position,
                t_seconds=lesson_start_seconds(day) + position * 47 + rng.randrange(40),
                target_subject=target,
                all_tags=tuple(sorted(tags)),
                exercise_id=hashlib.sha256(f"{seed}:{i}".encode()).hexdigest(),
                y=y,
                outcome_status=status,
                duration_s=round(rng.uniform(4.0, 90.0), 3),
            )
        )
    as_of_day = n_events // events_per_day + 1
    return HistorySnapshot(
        trajectory_id=trajectory,
        as_of_day=as_of_day,
        prediction_t_seconds=lesson_start_seconds(as_of_day),
        eligible_subject_ids=subjects,
        events=tuple(events),
    )


def estimate_pilot_cost(
    config: QwenInferenceConfig | None = None,
    *,
    n_trajectories: int = 2,
    n_days: int = 50,
    n_subjects: int = 21,
    events_per_day: int = 8,
    retry_factor: int = 3,
    catalog_headline_prices: tuple[float, float] = (0.081, 0.118),
    n_glossary_entries: int = 38,
) -> dict[str, Any]:
    """Prompt-token growth per day and total pilot cost (synthetic histories, offline)."""
    cfg = config if config is not None else QwenInferenceConfig()
    subjects = synthetic_subject_ids(n_subjects)
    glossary = synthetic_glossary(subjects, n_entries=n_glossary_entries)
    example_output = json.dumps(
        {"predictions": [{"subject_id": s, "error_probability": 0.375} for s in subjects]}
    )
    out_upper = upper_bound_tokens(example_output)
    out_heur = heuristic_tokens(example_output)
    per_day: list[dict[str, Any]] = []
    for day in range(1, n_days + 1):
        snap = synthetic_snapshot(
            (day - 1) * events_per_day, n_subjects=n_subjects, events_per_day=events_per_day
        )
        payload = build_request_payload(cfg, snap, glossary)
        per_day.append(
            {
                "day": day,
                "events": len(snap.events),
                "prompt_tokens_upper": prompt_tokens_upper(
                    payload, cfg.per_message_overhead_tokens
                ),
                "prompt_tokens_heuristic": prompt_tokens_heuristic(
                    payload, cfg.per_message_overhead_tokens
                ),
            }
        )
    snap400 = synthetic_snapshot(400, n_subjects=n_subjects, events_per_day=events_per_day)
    p400 = build_request_payload(cfg, snap400, glossary)

    def cost(prompt: int, completion: int, prices: tuple[float, float]) -> float:
        return (prompt * prices[0] + completion * prices[1]) / 1e6

    pinned = (cfg.endpoint_price_prompt_usd_per_mtok, cfg.endpoint_price_completion_usd_per_mtok)
    ceiling = (cfg.price_ceiling_prompt_usd_per_mtok, cfg.price_ceiling_completion_usd_per_mtok)
    sum_upper = sum(d["prompt_tokens_upper"] for d in per_day) * n_trajectories
    sum_heur = sum(d["prompt_tokens_heuristic"] for d in per_day) * n_trajectories
    calls = n_days * n_trajectories
    central = cost(sum_heur, out_heur * calls, pinned)
    upper_pinned = cost(sum_upper, cfg.max_tokens * calls, pinned)
    upper_ceiling = cost(sum_upper, cfg.max_tokens * calls, ceiling)
    return {
        "assumptions": {
            "n_trajectories": n_trajectories,
            "n_days": n_days,
            "n_subjects": n_subjects,
            "events_per_day": events_per_day,
            "calls": calls,
            "retry_factor": retry_factor,
            "glossary": f"synthetic, {n_glossary_entries} entries x 171 chars (worst case: "
            "every taxonomy subject appears as eligible or co-tag)",
            "pinned_price_usd_per_mtok": pinned,
            "ceiling_price_usd_per_mtok": ceiling,
            "catalog_headline_price_usd_per_mtok": catalog_headline_prices,
            "output_tokens_heuristic": out_heur,
            "output_tokens_upper": out_upper,
            "max_tokens": cfg.max_tokens,
            "tokenizer": "none available offline; upper = UTF-8 bytes (rigorous for byte BPE), "
            "heuristic = digits + other_chars/3 (uncalibrated)",
        },
        "per_day": per_day,
        "events_400": {
            "prompt_tokens_upper": prompt_tokens_upper(p400, cfg.per_message_overhead_tokens),
            "prompt_tokens_heuristic": prompt_tokens_heuristic(
                p400, cfg.per_message_overhead_tokens
            ),
            "context_budget_tokens": cfg.context_budget_tokens,
            "context_window_tokens": 262_144,
        },
        "totals": {
            "prompt_tokens_upper": sum_upper,
            "prompt_tokens_heuristic": sum_heur,
            "cost_central_pinned_usd": central,
            "cost_central_headline_usd": cost(sum_heur, out_heur * calls, catalog_headline_prices),
            "cost_upper_pinned_usd": upper_pinned,
            "cost_upper_ceiling_usd": upper_ceiling,
            "cost_central_pinned_x_retry_usd": central * retry_factor,
            "cost_upper_ceiling_x_retry_usd": upper_ceiling * retry_factor,
        },
    }
