"""FSE competitor request builders (task B1.2): Jev (typesafe) and DeepSeek (OpenRouter).

Each builder returns a :class:`PreparedRequest` whose ``body`` is one canonical byte string. The
same bytes are hashed (``body_sha256``), keyed (``request_key``), stored and posted. Nothing
re-serializes them, which closes F3 (posted bytes differ from hashed bytes).

Request key (content key, F2): ``sha256(canonical_json({"route", "model", "configuration",
"body_sha256"}))`` where ``body_sha256 = sha256(exact body bytes)`` and ``configuration`` is the
route configuration document. An identical request therefore always maps to the same key.

Context measurement: every builder records the byte size of its body and of the parts that the
public limits apply to (``PreparedRequest.measure``). Token counts are estimated from bytes with an
explicit pre-flight ratio. A builder refuses with :class:`ContextBudgetExceeded` when the estimate
exceeds a limit. It never truncates a history. The window policy (D-17) is a researcher decision
taken from the measurements in ``docs/fse/execution_reports/FSE0_3_public_preflight.md``.

Builders take typed inputs. They read no environment variable and no secret, and they never send
anything. Every route field is explicit and required (F7): nothing is inherited from the frozen
LlmAdapterConfig or JevConfig defaults.
"""

from __future__ import annotations

import hashlib
import json
import math
from collections.abc import Mapping
from dataclasses import asdict, dataclass
from fractions import Fraction
from pathlib import Path
from typing import Any, Final

from buildarticle.fse.adapters.payload import LEGEND_SHA256, PAYLOAD_FORMAT, FsePayload
from buildarticle.fse.contracts import canonical_json
from buildarticle.longitudinal.adapters.qwen_adapter import output_schema

ADAPTER_VERSION: Final = "fse-b1-requests-v2"

JEV_ROUTE: Final = "typesafe_jev"
DEEPSEEK_ROUTE: Final = "openrouter_deepseek"

JEV_QUESTION_VERSION: Final = "fse-next-error-noul-v1"
JEV_QUESTION_PREFIX: Final = "error_next__"

JEV_REQUEST_TOKEN_LIMIT: Final = 64_000
"""Jev: tokens per request, state plus all questions. Public limit as provided by the coordinator
from the public pages on 2026-11-30. B1 did not re-verify it (no network call). The frozen
``jev_adapter.CONTEXT_TOKENS_PER_REQUEST`` is 65,536 ("64k"). B1 uses the stricter value."""

JEV_QUESTION_TOKEN_LIMIT: Final = 32_000
"""Jev: tokens per question, state plus one question. Public limit as provided by the coordinator
(see above). The frozen ``jev_adapter.CONTEXT_TOKENS_PER_QUESTION`` is 32,768. B1 uses the
stricter value. The request byte limit is not published."""

PRE_FLIGHT_TOKENS_PER_BYTE: Final = 0.4
"""DeepSeek pre-flight estimate of tokens per UTF-8 byte, not a tokenizer measurement."""

JEV_PREFLIGHT_TOKENS_PER_BYTE: Final = 0.8
"""Conservative rounded-up LP2 calibration high estimate (approximately 0.797 tokens/byte).

This is an estimate, not a verified tokenizer or a guarantee of provider acceptance.
"""

OPENROUTER_CHAT_URL: Final = "https://openrouter.ai/api/v1/chat/completions"
EXPECTED_REPLY_PROVIDER: Final = "DeepInfra"
"""Provider name the DeepSeek reply must report. Source: LP2 ``expected_provider_name`` in
``configs/longitudinal/lp2_llm_config.json``. It is not in ``providers_v1.json`` yet; the
integrator must add it before the freeze (see the B1 report)."""

USAGE_ACCOUNTING: Final = True
"""Adds ``"usage": {"include": true}`` so that the reply reports token usage and cost. Not in
``providers_v1.json``; the integrator must add it before the freeze (see the B1 report)."""

SCHEMA_NAME: Final = "subject_error_probabilities"

PROMPT_DIR: Final = Path(__file__).resolve().parent / "prompts"
DEEPSEEK_PROMPT_FILE: Final = "deepseek_prob_fse_v1.txt"
DEEPSEEK_PROMPT_SHA256: Final = "2c151cccb522dde0d12945914062e1d066b61c05ecc0314819cafff660265dbb"


class RequestError(ValueError):
    """A request cannot be built from the given inputs (fail closed)."""


class ConfigError(ValueError):
    """A route configuration or prompt file is missing, malformed, or differs from its pin."""


class ContextBudgetExceeded(RequestError):
    """The request would exceed a context limit under the pre-flight estimate. It is refused.
    The history is never truncated silently."""


def sha256_hex(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def request_key(*, route: str, model: str, configuration: Mapping[str, Any], body: bytes) -> str:
    """Content key of one exact request (see the module docstring)."""
    envelope = {
        "route": route,
        "model": model,
        "configuration": dict(configuration),
        "body_sha256": sha256_hex(body),
    }
    return sha256_hex(canonical_json(envelope).encode("utf-8"))


def estimate_tokens(byte_count: int, tokens_per_byte: float) -> int:
    """Pessimistic token estimate for ``byte_count`` UTF-8 bytes (exact rational arithmetic)."""
    if isinstance(byte_count, bool) or not isinstance(byte_count, int) or byte_count < 0:
        raise ConfigError("byte count must be a non-negative integer")
    if not (math.isfinite(tokens_per_byte) and tokens_per_byte > 0):
        raise ConfigError("tokens per byte must be positive and finite")
    return math.ceil(Fraction(str(tokens_per_byte)) * byte_count)


@dataclass(frozen=True, slots=True)
class JevRouteConfig:
    """Typesafe Jev. Ordinal output; one request per prediction (all subjects)."""

    route: str
    model: str
    endpoint_host: str
    endpoint_path: str
    score_semantics: str
    batching: str
    question_version: str
    question_prefix: str
    request_token_limit: int
    question_token_limit: int
    pre_flight_tokens_per_byte: float

    @property
    def url(self) -> str:
        return f"https://{self.endpoint_host}{self.endpoint_path}"

    def document(self) -> dict[str, Any]:
        return {
            "adapter": ADAPTER_VERSION,
            "route": self.route,
            "model": self.model,
            "endpoint": self.url,
            "score_semantics": self.score_semantics,
            "batching": self.batching,
            "question_version": self.question_version,
            "question_prefix": self.question_prefix,
            "request_token_limit": self.request_token_limit,
            "question_token_limit": self.question_token_limit,
            "pre_flight_tokens_per_byte": self.pre_flight_tokens_per_byte,
            "payload_format": PAYLOAD_FORMAT,
            "legend_sha256": LEGEND_SHA256,
        }


def fse_jev_route() -> JevRouteConfig:
    """The FSE Jev route. Values come from ``jev_adapter.py:76-78`` (tests check parity)."""
    return JevRouteConfig(
        route=JEV_ROUTE,
        model="jev-1.14.0",
        endpoint_host="api.typesafe.ai",
        endpoint_path="/v1/systemone",
        score_semantics="ORDINAL",
        batching="ONE_REQUEST_PER_PREDICTION",
        question_version=JEV_QUESTION_VERSION,
        question_prefix=JEV_QUESTION_PREFIX,
        request_token_limit=JEV_REQUEST_TOKEN_LIMIT,
        question_token_limit=JEV_QUESTION_TOKEN_LIMIT,
        pre_flight_tokens_per_byte=JEV_PREFLIGHT_TOKENS_PER_BYTE,
    )


@dataclass(frozen=True, slots=True)
class DeepSeekRouteConfig:
    """DeepSeek through OpenRouter, probability output under a strict JSON schema."""

    route: str
    variant_id: str
    model: str
    endpoint_url: str
    provider_order: tuple[str, ...]
    allow_fallbacks: bool
    require_parameters: bool
    data_collection: str
    zdr: bool
    temperature: float
    top_p: float
    seed: int
    reasoning_effort: str
    max_tokens: int
    usage_accounting: bool
    stream: bool
    schema_name: str
    output_mode: str
    expected_reply_model: str
    expected_reply_provider: str
    system_prompt_sha256: str
    public_context_limit_tokens: int
    """Prompt plus completion, from ``providers_v1.json`` ``public_facts.context_length_tokens``."""
    pre_flight_tokens_per_byte: float

    def document(self) -> dict[str, Any]:
        return {
            "adapter": ADAPTER_VERSION,
            "route": self.route,
            "variant_id": self.variant_id,
            "model": self.model,
            "endpoint": self.endpoint_url,
            "provider": {
                "order": list(self.provider_order),
                "allow_fallbacks": self.allow_fallbacks,
                "require_parameters": self.require_parameters,
                "data_collection": self.data_collection,
                "zdr": self.zdr,
            },
            "temperature": self.temperature,
            "top_p": self.top_p,
            "seed": self.seed,
            "reasoning_effort": self.reasoning_effort,
            "max_tokens": self.max_tokens,
            "usage_accounting": self.usage_accounting,
            "stream": self.stream,
            "schema_name": self.schema_name,
            "output_mode": self.output_mode,
            "expected_reply_model": self.expected_reply_model,
            "expected_reply_provider": self.expected_reply_provider,
            "system_prompt_sha256": self.system_prompt_sha256,
            "public_context_limit_tokens": self.public_context_limit_tokens,
            "pre_flight_tokens_per_byte": self.pre_flight_tokens_per_byte,
            "payload_format": PAYLOAD_FORMAT,
            "legend_sha256": LEGEND_SHA256,
        }


def deepseek_context_limit(route: DeepSeekRouteConfig) -> int:
    """Prompt plus completion limit of the route (public figure, read from the providers file)."""
    return route.public_context_limit_tokens


def _required(section: Mapping[str, Any], key: str, kinds: tuple[type, ...]) -> Any:
    if key not in section:
        raise ConfigError(f"providers_v1.json lacks required route field {key!r}")
    value = section[key]
    if isinstance(value, bool) and bool not in kinds:
        raise ConfigError(f"route field {key!r} must not be a boolean")
    if not isinstance(value, kinds):
        raise ConfigError(f"route field {key!r} has the wrong type")
    return value


def load_deepseek_route(providers_path: Path) -> DeepSeekRouteConfig:
    """Read the DeepSeek routing fields from ``providers_v1.json``. Every field is required."""
    try:
        doc = json.loads(providers_path.read_bytes().decode("utf-8"))
    except (OSError, ValueError) as exc:
        raise ConfigError(f"cannot read providers file: {exc.__class__.__name__}") from None
    routes = doc.get("routes") if isinstance(doc, dict) else None
    if not isinstance(routes, dict) or DEEPSEEK_ROUTE not in routes:
        raise ConfigError("providers file has no openrouter_deepseek route")
    section = routes[DEEPSEEK_ROUTE]
    if not isinstance(section, dict):
        raise ConfigError("openrouter_deepseek route is not an object")
    order = _required(section, "provider_order", (list,))
    if not order or not all(isinstance(item, str) for item in order):
        raise ConfigError("provider_order must be a non-empty list of strings")
    model = _required(section, "model_id", (str,))
    facts = _required(section, "public_facts", (dict,))
    context_length = _required(facts, "context_length_tokens", (int,))
    return DeepSeekRouteConfig(
        route=DEEPSEEK_ROUTE,
        variant_id=_required(section, "variant_id", (str,)),
        model=model,
        endpoint_url=OPENROUTER_CHAT_URL,
        provider_order=tuple(order),
        allow_fallbacks=_required(section, "allow_fallbacks", (bool,)),
        require_parameters=_required(section, "require_parameters", (bool,)),
        data_collection=_required(section, "data_collection", (str,)),
        zdr=_required(section, "zdr", (bool,)),
        temperature=float(_required(section, "temperature", (int, float))),
        top_p=float(_required(section, "top_p", (int, float))),
        seed=_required(section, "seed", (int,)),
        reasoning_effort=_required(section, "reasoning_effort", (str,)),
        max_tokens=_required(section, "max_tokens", (int,)),
        usage_accounting=USAGE_ACCOUNTING,
        stream=False,
        schema_name=SCHEMA_NAME,
        output_mode="PROBABILITY",
        expected_reply_model=model,
        expected_reply_provider=EXPECTED_REPLY_PROVIDER,
        system_prompt_sha256=DEEPSEEK_PROMPT_SHA256,
        public_context_limit_tokens=context_length,
        pre_flight_tokens_per_byte=PRE_FLIGHT_TOKENS_PER_BYTE,
    )


def load_deepseek_system_prompt() -> str:
    """The FSE system prompt, verified against its pinned SHA-256 before use."""
    raw = (PROMPT_DIR / DEEPSEEK_PROMPT_FILE).read_bytes()
    if sha256_hex(raw) != DEEPSEEK_PROMPT_SHA256:
        raise ConfigError("FSE system prompt differs from its pinned SHA-256")
    return raw.decode("utf-8")


@dataclass(frozen=True, slots=True)
class JevMeasure:
    """Byte sizes of one Jev body. ``largest_window_bytes`` is state plus the largest single
    question, the basis of the per-question limit."""

    body_bytes: int
    state_bytes: int
    largest_window_bytes: int


@dataclass(frozen=True, slots=True)
class DeepSeekMeasure:
    """Byte sizes of one DeepSeek body. ``prompt_bytes`` is the system plus the user message."""

    body_bytes: int
    prompt_bytes: int


def _measure_map(measure: JevMeasure | DeepSeekMeasure) -> dict[str, int]:
    return {key: int(value) for key, value in asdict(measure).items()}


@dataclass(frozen=True, slots=True)
class PreparedRequest:
    """One exact request. ``body`` is the only serialization; every use goes through it."""

    route: str
    model: str
    url: str
    headers: Mapping[str, str]
    body: bytes
    body_sha256: str
    configuration: Mapping[str, Any]
    configuration_sha256: str
    request_key: str
    subject_ids: tuple[str, ...]
    payload_sha256: str
    measure: Mapping[str, int]

    @property
    def body_bytes(self) -> int:
        return len(self.body)


def _subject_name(definition: str) -> str:
    return definition.split(":", 1)[0].strip()


def _require_glossary(glossary: Mapping[str, str], subject_ids: tuple[str, ...]) -> None:
    for sid in subject_ids:
        text = glossary.get(sid)
        if not isinstance(text, str) or not text.strip():
            raise RequestError(f"glossary lacks a description for subject {sid!r}")


def _eligible_from_payload(payload: FsePayload) -> tuple[str, ...]:
    codes = payload.doc.get("subject_codes")
    if not isinstance(codes, dict) or not codes:
        raise RequestError("payload has no subject codes")
    return tuple(sorted(str(v) for v in codes.values()))


def _next_error_question(subject_id: str, name: str) -> dict[str, Any]:
    label = f"«{name}» (`{subject_id}`, defined in `state.subject_glossary`)"
    return {
        "type": "noul",
        "instructions": (
            "`state.history` lists the provided completed lessons, oldest first, "
            "with its exercises. Subjects are written as short codes; "
            "`state.history.subject_codes` gives the subject id of each code, and "
            "`state.history.secondary_tag_codes` identifies non-target metadata tags; "
            "`state.history.legend` explains every field. "
            "An outcome of 1 is INCORRECT (an error), 0 is CORRECT, and null is NOT_ASSESSABLE; an "
            "outcome applies only to its exercise's target subject. The next lesson is on elapsed "
            "day `state.history.prediction_elapsed_day`. Judging only from "
            "`state.history`, suppose "
            f"that lesson contains an exercise whose target subject is {label}. Will the student "
            "answer that exercise incorrectly?"
        ),
        "criteria": {
            "true": (
                f"The student gets the next exercise targeting {label} wrong; its outcome would be "
                "recorded as 1 (INCORRECT)."
            ),
            "false": (
                f"The student gets the next exercise targeting {label} right; its outcome would be "
                "recorded as 0 (CORRECT)."
            ),
        },
    }


def _jev_parts(
    route: JevRouteConfig, payload: FsePayload, glossary: Mapping[str, str]
) -> tuple[bytes, JevMeasure, tuple[str, ...]]:
    subject_ids = _eligible_from_payload(payload)
    _require_glossary(glossary, subject_ids)
    state: dict[str, Any] = {
        "history": payload.doc,
        "subject_glossary": {sid: glossary[sid] for sid in subject_ids},
    }
    questions = {
        route.question_prefix + sid: _next_error_question(sid, _subject_name(glossary[sid]))
        for sid in subject_ids
    }
    body = canonical_json({"model": route.model, "state": state, "questions": questions}).encode(
        "utf-8"
    )
    state_bytes = len(canonical_json(state).encode("utf-8"))
    largest_window = max(
        len(canonical_json({"state": state, "questions": {qid: q}}).encode("utf-8"))
        for qid, q in questions.items()
    )
    measure = JevMeasure(
        body_bytes=len(body), state_bytes=state_bytes, largest_window_bytes=largest_window
    )
    return body, measure, subject_ids


def measure_jev_body(
    route: JevRouteConfig, payload: FsePayload, glossary: Mapping[str, str]
) -> JevMeasure:
    """Byte sizes of the Jev body for this history. No check is applied and nothing is sent."""
    return _jev_parts(route, payload, glossary)[1]


def check_jev_window(route: JevRouteConfig, measure: JevMeasure) -> None:
    """Refuse when the pre-flight estimate exceeds the per-question or the per-request limit."""
    per_question = estimate_tokens(measure.largest_window_bytes, route.pre_flight_tokens_per_byte)
    if per_question > route.question_token_limit:
        raise ContextBudgetExceeded(
            f"JEV_QUESTION_WINDOW: state plus one question is {measure.largest_window_bytes} "
            f"bytes, an estimated {per_question} tokens against the "
            f"{route.question_token_limit} limit"
        )
    per_request = estimate_tokens(measure.body_bytes, route.pre_flight_tokens_per_byte)
    if per_request > route.request_token_limit:
        raise ContextBudgetExceeded(
            f"JEV_REQUEST_WINDOW: the body is {measure.body_bytes} bytes, an estimated "
            f"{per_request} tokens against the {route.request_token_limit} limit"
        )


def _deepseek_parts(
    route: DeepSeekRouteConfig, payload: FsePayload, glossary: Mapping[str, str]
) -> tuple[bytes, DeepSeekMeasure, tuple[str, ...]]:
    if route.system_prompt_sha256 != DEEPSEEK_PROMPT_SHA256:
        raise ConfigError("route pins a different system prompt")
    subject_ids = _eligible_from_payload(payload)
    _require_glossary(glossary, subject_ids)
    system_prompt = load_deepseek_system_prompt()
    glossary_json = canonical_json({sid: glossary[sid] for sid in subject_ids})
    user_message = (
        "SUBJECT GLOSSARY (JSON object, subject_id -> description):\n"
        f"{glossary_json}\n\n"
        f"OBSERVED HISTORY (JSON, format {PAYLOAD_FORMAT}):\n"
        f"{payload.text}\n\n"
        "Return the predictions JSON object now."
    )
    body_obj: dict[str, Any] = {
        "model": route.model,
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_message},
        ],
        "temperature": route.temperature,
        "top_p": route.top_p,
        "seed": route.seed,
        "max_tokens": route.max_tokens,
        "reasoning": {"effort": route.reasoning_effort},
        "response_format": {
            "type": "json_schema",
            "json_schema": {
                "name": route.schema_name,
                "strict": True,
                "schema": output_schema(list(subject_ids)),
            },
        },
        "provider": {
            "order": list(route.provider_order),
            "allow_fallbacks": route.allow_fallbacks,
            "require_parameters": route.require_parameters,
            "data_collection": route.data_collection,
            "zdr": route.zdr,
        },
        "stream": route.stream,
    }
    if route.usage_accounting:
        body_obj["usage"] = {"include": True}
    body = canonical_json(body_obj).encode("utf-8")
    prompt_bytes = len(system_prompt.encode("utf-8")) + len(user_message.encode("utf-8"))
    measure = DeepSeekMeasure(body_bytes=len(body), prompt_bytes=prompt_bytes)
    return body, measure, subject_ids


def measure_deepseek_body(
    route: DeepSeekRouteConfig, payload: FsePayload, glossary: Mapping[str, str]
) -> DeepSeekMeasure:
    """Byte sizes of the DeepSeek body for this history. No check is applied and nothing is sent."""
    return _deepseek_parts(route, payload, glossary)[1]


def check_deepseek_window(route: DeepSeekRouteConfig, measure: DeepSeekMeasure) -> None:
    """Refuse when the estimated prompt plus the completion budget exceeds the stricter limit."""
    limit = deepseek_context_limit(route)
    prompt_tokens = estimate_tokens(measure.prompt_bytes, route.pre_flight_tokens_per_byte)
    if prompt_tokens + route.max_tokens > limit:
        raise ContextBudgetExceeded(
            f"DEEPSEEK_CONTEXT: the prompt is {measure.prompt_bytes} bytes, an estimated "
            f"{prompt_tokens} tokens; with max_tokens {route.max_tokens} the total exceeds the "
            f"{limit} limit"
        )


def _prepared(
    *,
    route: str,
    model: str,
    url: str,
    headers: Mapping[str, str],
    body: bytes,
    configuration: dict[str, Any],
    subject_ids: tuple[str, ...],
    payload_sha256: str,
    measure: Mapping[str, int],
) -> PreparedRequest:
    return PreparedRequest(
        route=route,
        model=model,
        url=url,
        headers=headers,
        body=body,
        body_sha256=sha256_hex(body),
        configuration=configuration,
        configuration_sha256=sha256_hex(canonical_json(configuration).encode("utf-8")),
        request_key=request_key(route=route, model=model, configuration=configuration, body=body),
        subject_ids=subject_ids,
        payload_sha256=payload_sha256,
        measure=dict(measure),
    )


def build_jev_request(
    route: JevRouteConfig, payload: FsePayload, glossary: Mapping[str, str]
) -> PreparedRequest:
    """The Jev body: ``{model, state: {history, subject_glossary}, questions}``, one question per
    eligible subject, all in one request per prediction. The history carries the FSE legend.
    Refuses with :class:`ContextBudgetExceeded` when the pre-flight estimate exceeds a limit."""
    body, measure, subject_ids = _jev_parts(route, payload, glossary)
    check_jev_window(route, measure)
    return _prepared(
        route=route.route,
        model=route.model,
        url=route.url,
        headers={"Content-Type": "application/json", "Accept": "application/json"},
        body=body,
        configuration=route.document(),
        subject_ids=subject_ids,
        payload_sha256=payload.sha256,
        measure=_measure_map(measure),
    )


def build_deepseek_request(
    route: DeepSeekRouteConfig, payload: FsePayload, glossary: Mapping[str, str]
) -> PreparedRequest:
    """The OpenRouter chat-completions body with the routing fields of ``route`` exactly.
    Refuses with :class:`ContextBudgetExceeded` when the estimate exceeds the stricter limit."""
    body, measure, subject_ids = _deepseek_parts(route, payload, glossary)
    check_deepseek_window(route, measure)
    return _prepared(
        route=route.route,
        model=route.model,
        url=route.endpoint_url,
        headers={"Content-Type": "application/json"},
        body=body,
        configuration=route.document(),
        subject_ids=subject_ids,
        payload_sha256=payload.sha256,
        measure=_measure_map(measure),
    )
