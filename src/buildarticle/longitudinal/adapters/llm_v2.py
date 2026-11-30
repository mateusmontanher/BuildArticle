"""LP-R3 configurable OpenRouter LLM adapter (development experiment; candidate until V2 freeze).

One ``PredictorAdapter`` for the replay engine with two output modes:

* ``PROBABILITY`` - the LP1 Qwen contract (``{"predictions": [{"subject_id",
  "error_probability"}]}``) under a strict JSON schema; ``score_semantics = "PROBABILITY"``.
  With the default config and ``request_usage_accounting=False`` the request body is
  byte-for-byte the LP1 Qwen control body (``qwen_adapter.build_request_payload``); the only
  intended experimental difference is the selectable history serialization (``"lp1"`` =
  ``contracts.serialize_history``, ``"calendar-v2"`` = ``contracts.serialize_history_calendar_v2``,
  target-only, distinct lesson index / elapsed day).
* ``DIRECT_RANKING`` - ``{"ordered_subject_ids": [...]}`` from greatest to least predicted error
  risk. Strict validation (exactly one occurrence of every eligible subject, no unknown ids, no
  duplicates, no extra keys, no text). Scores are ordinal (``ORDINAL_RANK`` in the config
  document; ``contracts.ScoreSemantics`` spells it ``"ORDINAL"``): ``raw_scores`` are
  ``-position`` (``evaluation_v2.emitted_ranking_scores``), never converted to probabilities, and
  ``ordered_subject_ids`` is exactly the emitted order.

Presentation diagnostics (both neutral by default): ``input_order_seed`` deterministically permutes
the order of subjects in the glossary, the schema enum and the history's subject-code listing
(``S01..`` reassigned in the permuted order; events recoded losslessly); ``subject_presentation =
"opaque_codes"`` relabels every subject id with an opaque salted-hash code (glossary descriptions
are kept) and maps the output back to the real ids.

Safety and accounting follow ``qwen_adapter``: no request unless the transport is ready, the
upper-bound prompt fits the context budget, and the ledger accepted a worst-case reservation for
that very attempt (unique key per attempt). Each reservation is settled exactly once: with the
provider-reported ``usage.cost`` when present, else an endpoint-price estimate flagged as estimated,
and with the worst-case reservation itself when the charge is unknown (transport exception).
Token counts absent from the provider response are recorded as ``None`` (never 0). Request
payloads and raw response bytes are stored write-once by sha256; every attempt appends one line
to ``attempts.jsonl``. No network call happens in tests: use ``MockTransport``.
"""

from __future__ import annotations

import hashlib
import json
import math
import os
import random
import threading
import time
import uuid
from collections.abc import Callable, Mapping, Sequence
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Literal

from buildarticle.longitudinal.adapters.qwen_adapter import (
    SYSTEM_PROMPT as LP1_SYSTEM_PROMPT,
)
from buildarticle.longitudinal.adapters.qwen_adapter import (
    GlossaryProvider,
    GlossaryUnavailable,
    MockTransport,
    OpenRouterHttpTransport,
    OutputInvalid,
    Transport,
    TransportError,
    TransportResponse,
    default_glossary_provider,
    deterministic_mock_reply,
    heuristic_tokens,
    openrouter_body,
    parse_predictions,
    prompt_tokens_heuristic,
    prompt_tokens_upper,
)
from buildarticle.longitudinal.adapters.qwen_adapter import (
    output_schema as probability_schema,
)
from buildarticle.longitudinal.contracts import (
    CONTRACT_VERSION,
    HISTORY_SERIALIZATION_VERSION_V2,
    BudgetExceeded,
    BudgetLedger,
    Component,
    HistoricalEvent,
    HistorySnapshot,
    ModelKey,
    PredictionRecord,
    PredictionStatus,
    ScoreSemantics,
    UsageRecord,
    canonical_json,
    fingerprint,
    order_by_risk,
    serialize_history,
    serialize_history_calendar_v2,
)
from buildarticle.longitudinal.contracts import (
    HISTORY_SERIALIZATION_VERSION as LP1_HISTORY_LABEL,
)
from buildarticle.longitudinal.evaluation_v2 import emitted_ranking_scores

__all__ = [
    "ADAPTER_VERSION",
    "CallCostEstimate",
    "GlossaryUnavailable",
    "LlmAdapterConfig",
    "LlmAdapterV2",
    "MockTransport",
    "OpenRouterHttpTransport",
    "OutputInvalid",
    "PreparedRequest",
    "SubjectPresentationMap",
    "TransportError",
    "TransportResponse",
    "build_presentation",
    "build_request",
    "deterministic_mock_reply_v2",
    "estimate_call_cost",
    "opaque_code",
    "openrouter_body",
    "parse_ranking",
    "ranking_schema",
]

ADAPTER_VERSION = "lp-r3-llm-adapter-v2"
USER_MESSAGE_VERSION = "lp-r3-user-message-v1"
CALENDAR_HISTORY_LABEL = "lp-history-calendar-v2"
PROBABILITY_SCHEMA_NAME = "subject_error_probabilities"
RANKING_SCHEMA_NAME = "subject_error_risk_ranking"
DEFAULT_COMPONENT: Component = "QWEN"
"""``ledger.COMPONENTS`` has no generic LLM component; LP1 charged Qwen to ``"QWEN"``."""

OutputMode = Literal["PROBABILITY", "DIRECT_RANKING"]
HistorySerialization = Literal["lp1", "calendar-v2"]
SubjectPresentation = Literal["ids", "opaque_codes"]
ReasoningEffort = Literal["none", "minimal", "low", "medium", "high"]

NOT_AUTHORIZED_HTTP = frozenset({401, 403})
PROVIDER_CREDIT_HTTP = 402

RANKING_SYSTEM_PROMPT = (
    "You are a forecasting component in a controlled research comparison of learner models.\n"
    "You receive (1) a glossary of the grammar subjects and (2) the complete observed practice "
    "history of one simulated language learner, as compact JSON whose fields are explained in "
    "its 'legend' or by their names.\n"
    "The history writes subjects as short codes; its 'subject_codes' mapping gives the subject "
    "id of every code, and 'lessons' lists every completed lesson, oldest first.\n"
    "Task: order ALL subject ids whose code starts with 'S' in 'subject_codes' from the GREATEST "
    "to the LEAST risk that the learner answers incorrectly (outcome 1 = error) an eligible "
    "exercise of that subject in the next lesson, held on day 'prediction_day'.\n"
    "Base the order exclusively on the observed history and the glossary. Do not assume any "
    "information that is not present. Outcome NA (or null) means not assessable: it is neither "
    "an error nor a correct answer. A subject with little or no history must still be placed.\n"
    "Answer with a single JSON object that matches the provided schema: "
    '{"ordered_subject_ids": ["<id with the greatest error risk>", ..., '
    '"<id with the least error risk>"]}, listing every listed subject exactly once and no other '
    "subject. Do not include explanations, reasoning, comments, markdown or any text outside the "
    "JSON object."
)


def _calendar_prompt(prompt: str) -> str:
    """The calendar-v2 system-prompt transform used by ``qwen_adapter`` (kept for parity)."""
    return (
        prompt.replace("prediction_day", "prediction_elapsed_day")
        + "\nLesson indices and elapsed days are distinct; outcomes and practice "
        "belong only to the target, secondary tags are metadata."
    )


# --------------------------------------------------------------------------------------------
# Frozen configuration
# --------------------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class LlmAdapterConfig:
    """Frozen, fingerprinted adapter configuration. Defaults = the LP1 Qwen control."""

    variant_id: str = "lp1-qwen-control"
    model_id: str = "qwen/qwen3.5-9b"
    canonical_slug: str | None = "qwen/qwen3.5-9b-20260310"
    expected_provider_name: str | None = "DeepInfra"
    """Provider name the response must report (``None`` disables the check)."""
    provider_order: tuple[str, ...] = ("deepinfra/bf16",)
    allow_fallbacks: bool = False
    require_parameters: bool = True
    data_collection: Literal["deny"] = "deny"
    zdr: bool = True
    quantizations: tuple[str, ...] = ("bf16",)
    """Empty tuple omits the ``quantizations`` routing filter."""
    temperature: float = 0.0
    top_p: float = 1.0
    seed: int | None = 1
    reasoning_effort: ReasoningEffort | None = "none"
    """``None`` omits the ``reasoning`` request parameter entirely."""
    max_tokens: int = 2048
    output_mode: OutputMode = "PROBABILITY"
    history_serialization: HistorySerialization = "lp1"
    subject_presentation: SubjectPresentation = "ids"
    input_order_seed: int | None = None
    opaque_code_salt: str = "lp-r3-opaque-v1"
    request_usage_accounting: bool = True
    """Adds ``"usage": {"include": true}`` to the body (OpenRouter usage accounting)."""
    model_key: ModelKey = "QWEN"
    context_budget_tokens: int = 200_000
    per_message_overhead_tokens: int = 32
    endpoint_price_prompt_usd_per_mtok: float = 0.10
    endpoint_price_completion_usd_per_mtok: float = 0.15
    price_ceiling_prompt_usd_per_mtok: float = 0.20
    price_ceiling_completion_usd_per_mtok: float = 0.30
    max_attempts: int = 3
    retry_on_invalid_output: bool = True
    backoff_base_s: float = 2.0
    backoff_cap_s: float = 60.0
    request_timeout_s: float = 120.0
    system_prompt: str | None = None
    """``None`` = the mode default (LP1 prompt for PROBABILITY, ranking prompt otherwise)."""
    schema_name: str | None = None
    glossary_source: str = (
        "buildarticle.longitudinal.adapters.jev_adapter.history_glossary"
        "@lp-subject-glossary-v1/c064-shared-es-en-v2.1"
    )

    def __post_init__(self) -> None:
        if not self.variant_id.strip() or not self.model_id.strip():
            raise ValueError("variant_id and model_id are required")
        if not 1 <= self.max_attempts <= 10:
            raise ValueError("max_attempts must be within 1..10")
        if self.max_tokens < 1 or self.context_budget_tokens < 1:
            raise ValueError("token limits must be positive")
        if self.per_message_overhead_tokens < 0:
            raise ValueError("negative per-message overhead")
        if not (0.0 <= self.temperature <= 2.0 and 0.0 < self.top_p <= 1.0):
            raise ValueError("invalid sampling parameters")
        if self.data_collection != "deny" or self.zdr is not True:
            raise ValueError("data_collection must be 'deny' and zdr must be True")
        prices = (
            self.endpoint_price_prompt_usd_per_mtok,
            self.endpoint_price_completion_usd_per_mtok,
            self.price_ceiling_prompt_usd_per_mtok,
            self.price_ceiling_completion_usd_per_mtok,
        )
        if not all(math.isfinite(p) and p >= 0 for p in prices):
            raise ValueError("prices must be finite and non-negative")
        if self.price_ceiling_prompt_usd_per_mtok < self.endpoint_price_prompt_usd_per_mtok:
            raise ValueError("prompt price ceiling below endpoint price")
        if self.price_ceiling_completion_usd_per_mtok < self.endpoint_price_completion_usd_per_mtok:
            raise ValueError("completion price ceiling below endpoint price")
        if not (
            self.request_timeout_s > 0 and self.backoff_base_s >= 0 and self.backoff_cap_s >= 0
        ):
            raise ValueError("invalid timeout or backoff")
        if self.output_mode not in ("PROBABILITY", "DIRECT_RANKING"):
            raise ValueError("unknown output_mode")
        if self.history_serialization not in ("lp1", "calendar-v2"):
            raise ValueError("unknown history_serialization")
        if self.subject_presentation not in ("ids", "opaque_codes"):
            raise ValueError("unknown subject_presentation")

    # -- derived ----------------------------------------------------------------------------

    @property
    def model_version(self) -> str:
        route = "+".join(self.provider_order) or "openrouter-default"
        return f"{self.canonical_slug or self.model_id}@{route}"

    @property
    def score_semantics(self) -> ScoreSemantics:
        return "PROBABILITY" if self.output_mode == "PROBABILITY" else "ORDINAL"

    @property
    def score_semantics_detail(self) -> str:
        return "PROBABILITY" if self.output_mode == "PROBABILITY" else "ORDINAL_RANK"

    @property
    def history_label(self) -> str:
        """Format label written in the user message (LP1 wire text kept for byte parity)."""
        return LP1_HISTORY_LABEL if self.history_serialization == "lp1" else CALENDAR_HISTORY_LABEL

    def effective_system_prompt(self) -> str:
        base = self.system_prompt
        if base is None:
            base = LP1_SYSTEM_PROMPT if self.output_mode == "PROBABILITY" else RANKING_SYSTEM_PROMPT
        return _calendar_prompt(base) if self.history_serialization == "calendar-v2" else base

    def effective_schema_name(self) -> str:
        if self.schema_name is not None:
            return self.schema_name
        return PROBABILITY_SCHEMA_NAME if self.output_mode == "PROBABILITY" else RANKING_SCHEMA_NAME

    def provider_routing(self) -> dict[str, Any]:
        routing: dict[str, Any] = {}
        if self.provider_order:
            routing["order"] = list(self.provider_order)
        routing.update(
            {
                "allow_fallbacks": self.allow_fallbacks,
                "require_parameters": self.require_parameters,
                "data_collection": self.data_collection,
                "zdr": self.zdr,
            }
        )
        if self.quantizations:
            routing["quantizations"] = list(self.quantizations)
        return routing

    def document(self) -> dict[str, Any]:
        doc = asdict(self)
        doc.update(
            {
                "adapter_version": ADAPTER_VERSION,
                "contract_version": CONTRACT_VERSION,
                "user_message_version": USER_MESSAGE_VERSION,
                "history_serialization_version": (
                    HISTORY_SERIALIZATION_VERSION_V2
                    if self.history_serialization == "lp1"
                    else CALENDAR_HISTORY_LABEL
                ),
                "effective_system_prompt_sha256": hashlib.sha256(
                    self.effective_system_prompt().encode("utf-8")
                ).hexdigest(),
                "effective_schema_name": self.effective_schema_name(),
                "score_semantics": self.score_semantics,
                "score_semantics_detail": self.score_semantics_detail,
                "model_version": self.model_version,
            }
        )
        return doc

    def fingerprint(self) -> str:
        return fingerprint(self.document())

    # -- cost -------------------------------------------------------------------------------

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
# Subject presentation (ids vs opaque codes; input order)
# --------------------------------------------------------------------------------------------


def opaque_code(subject_id: str, salt: str) -> str:
    """Deterministic opaque label that hides the id text and its alphabetical position."""
    return "subj_" + hashlib.sha256(f"{salt}|{subject_id}".encode()).hexdigest()[:10]


@dataclass(frozen=True, slots=True)
class SubjectPresentationMap:
    to_presented: Mapping[str, str]
    """Real subject id -> label shown to the model (identity for ``"ids"``)."""
    to_real: Mapping[str, str]
    presented_eligible: tuple[str, ...]
    """Presented eligible labels in the order shown (glossary, schema enum, subject codes)."""

    @property
    def permuted(self) -> bool:
        return list(self.presented_eligible) != sorted(self.presented_eligible)


def build_presentation(
    config: LlmAdapterConfig, eligible: Sequence[str], other_ids: Sequence[str] = ()
) -> SubjectPresentationMap:
    ids = sorted(set(eligible) | set(other_ids))
    if config.subject_presentation == "opaque_codes":
        to_presented = {s: opaque_code(s, config.opaque_code_salt) for s in ids}
        if len(set(to_presented.values())) != len(to_presented):
            raise ValueError("opaque code collision; change opaque_code_salt")
    else:
        to_presented = {s: s for s in ids}
    order = sorted(to_presented[s] for s in eligible)
    if config.input_order_seed is not None:
        random.Random(config.input_order_seed).shuffle(order)
    return SubjectPresentationMap(
        to_presented=to_presented,
        to_real={v: k for k, v in to_presented.items()},
        presented_eligible=tuple(order),
    )


def _relabel_snapshot(
    snapshot: HistorySnapshot, to_presented: Mapping[str, str]
) -> HistorySnapshot:
    events = tuple(
        HistoricalEvent(
            event_id=e.event_id,
            trajectory_id=e.trajectory_id,
            lesson_id=e.lesson_id,
            day=e.day,
            position=e.position,
            t_seconds=e.t_seconds,
            target_subject=to_presented[e.target_subject],
            all_tags=tuple(sorted(to_presented[t] for t in e.all_tags)),
            exercise_id=e.exercise_id,
            y=e.y,
            outcome_status=e.outcome_status,
            duration_s=e.duration_s,
        )
        for e in snapshot.events
    )
    return HistorySnapshot(
        trajectory_id=snapshot.trajectory_id,
        as_of_day=snapshot.as_of_day,
        prediction_t_seconds=snapshot.prediction_t_seconds,
        eligible_subject_ids=tuple(sorted(to_presented[s] for s in snapshot.eligible_subject_ids)),
        events=events,
    )


def _recode_history(history_json: str, presented_order: Sequence[str]) -> str:
    """Reassign ``S01..`` to the eligible subjects in ``presented_order`` (lossless recoding)."""
    doc = json.loads(history_json)
    old: dict[str, str] = doc["subject_codes"]
    label_to_old = {label: code for code, label in old.items()}
    remap = {code: code for code in old}
    for i, label in enumerate(presented_order, start=1):
        remap[label_to_old[label]] = f"S{i:02d}"
    doc["subject_codes"] = {remap[c]: label for c, label in old.items()}
    fmt = doc.get("format")
    for lesson in doc["lessons"]:
        if fmt == HISTORY_SERIALIZATION_VERSION_V2:
            for x in lesson["x"]:
                x[1] = remap[x[1]]
                x[4] = [remap[c] for c in x[4]]
        elif fmt == CALENDAR_HISTORY_LABEL:
            for ev in lesson["events"]:
                ev["target"] = remap[ev["target"]]
                ev["secondary_tags"] = [remap[c] for c in ev["secondary_tags"]]
        else:
            raise ValueError(f"cannot recode history format {fmt!r}")
    return canonical_json(doc)


def _render_glossary(glossary: Mapping[str, str], pmap: SubjectPresentationMap) -> str:
    """Glossary JSON in presentation order (== ``canonical_json`` when the order is sorted)."""
    presented = {pmap.to_presented[k]: v for k, v in glossary.items()}
    extras = sorted(set(presented) - set(pmap.presented_eligible))
    ordered = {k: presented[k] for k in (*pmap.presented_eligible, *extras)}
    return json.dumps(ordered, ensure_ascii=False, separators=(",", ":"), allow_nan=False)


# --------------------------------------------------------------------------------------------
# Schemas, payload and parsing
# --------------------------------------------------------------------------------------------


def ranking_schema(presented_eligible: Sequence[str]) -> dict[str, Any]:
    return {
        "type": "object",
        "additionalProperties": False,
        "required": ["ordered_subject_ids"],
        "properties": {
            "ordered_subject_ids": {
                "type": "array",
                "items": {"type": "string", "enum": list(presented_eligible)},
            }
        },
    }


@dataclass(frozen=True, slots=True)
class PreparedRequest:
    payload: dict[str, Any]
    presentation: SubjectPresentationMap
    request_sha256: str
    prompt_tokens_upper: int
    prompt_tokens_heuristic: int


def build_request(
    config: LlmAdapterConfig, snapshot: HistorySnapshot, glossary: Mapping[str, str]
) -> PreparedRequest:
    """The exact OpenRouter chat-completions body (deterministic; hashed for provenance)."""
    eligible = snapshot.eligible_subject_ids
    missing = [s for s in eligible if not str(glossary.get(s, "")).strip()]
    if missing:
        raise GlossaryUnavailable(f"glossary missing subjects {missing}")
    tags = {t for e in snapshot.events for t in e.all_tags}
    pmap = build_presentation(config, eligible, sorted(tags | set(glossary)))
    shown = (
        _relabel_snapshot(snapshot, pmap.to_presented)
        if config.subject_presentation == "opaque_codes"
        else snapshot
    )
    history = (
        serialize_history(shown)
        if config.history_serialization == "lp1"
        else serialize_history_calendar_v2(shown)
    )
    if pmap.permuted:
        history = _recode_history(history, pmap.presented_eligible)
    closing = (
        "Return the predictions JSON object now."
        if config.output_mode == "PROBABILITY"
        else "Return the ordered_subject_ids JSON object now."
    )
    user = (
        "SUBJECT GLOSSARY (JSON object, subject_id -> description):\n"
        f"{_render_glossary(glossary, pmap)}\n\n"
        f"OBSERVED HISTORY (JSON, format {config.history_label}):\n"
        f"{history}\n\n"
        f"{closing}"
    )
    schema = (
        probability_schema(pmap.presented_eligible)
        if config.output_mode == "PROBABILITY"
        else ranking_schema(pmap.presented_eligible)
    )
    # Key order mirrors qwen_adapter.build_request_payload: the HTTP transport serializes the
    # payload unsorted, so equal order makes the LP1 control wire bytes identical.
    payload: dict[str, Any] = {
        "model": config.model_id,
        "messages": [
            {"role": "system", "content": config.effective_system_prompt()},
            {"role": "user", "content": user},
        ],
        "temperature": config.temperature,
        "top_p": config.top_p,
    }
    if config.seed is not None:
        payload["seed"] = config.seed
    payload["max_tokens"] = config.max_tokens
    if config.reasoning_effort is not None:
        payload["reasoning"] = {"effort": config.reasoning_effort}
    payload["response_format"] = {
        "type": "json_schema",
        "json_schema": {
            "name": config.effective_schema_name(),
            "strict": True,
            "schema": schema,
        },
    }
    payload["provider"] = config.provider_routing()
    payload["stream"] = False
    if config.request_usage_accounting:
        payload["usage"] = {"include": True}
    overhead = config.per_message_overhead_tokens
    return PreparedRequest(
        payload=payload,
        presentation=pmap,
        request_sha256=fingerprint(payload),
        prompt_tokens_upper=prompt_tokens_upper(payload, overhead),
        prompt_tokens_heuristic=prompt_tokens_heuristic(payload, overhead),
    )


def _reject_constant(name: str) -> float:
    raise OutputInvalid(f"NON_FINITE_LITERAL:{name}")


def _no_duplicate_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for key, value in pairs:
        if key in out:
            raise OutputInvalid("DUPLICATE_KEY")
        out[key] = value
    return out


def parse_ranking(content: str, eligible: Sequence[str]) -> tuple[str, ...]:
    """Strict: one JSON object with exactly ``ordered_subject_ids``, a complete permutation of
    ``eligible`` (no unknown ids, duplicates, missing ids, extra keys or surrounding text)."""
    try:
        doc = json.loads(
            content, object_pairs_hook=_no_duplicate_keys, parse_constant=_reject_constant
        )
    except OutputInvalid:
        raise
    except (json.JSONDecodeError, TypeError) as exc:
        raise OutputInvalid(f"NOT_JSON:{exc.__class__.__name__}") from exc
    if not isinstance(doc, dict) or set(doc) != {"ordered_subject_ids"}:
        raise OutputInvalid("TOP_LEVEL_SHAPE")
    items = doc["ordered_subject_ids"]
    if not isinstance(items, list):
        raise OutputInvalid("RANKING_NOT_ARRAY")
    allowed = set(eligible)
    order: list[str] = []
    for item in items:
        if not isinstance(item, str):
            raise OutputInvalid("ITEM_NOT_STRING")
        if item not in allowed:
            raise OutputInvalid("UNKNOWN_SUBJECT")
        if item in order:
            raise OutputInvalid("DUPLICATE_SUBJECT")
        order.append(item)
    if len(order) != len(allowed):
        raise OutputInvalid("MISSING_SUBJECTS")
    return tuple(order)


def _example_output(config: LlmAdapterConfig, presented: Sequence[str]) -> str:
    if config.output_mode == "PROBABILITY":
        preds = [{"subject_id": s, "error_probability": 0.375} for s in presented]
        return json.dumps({"predictions": preds})
    return json.dumps({"ordered_subject_ids": list(presented)})


# --------------------------------------------------------------------------------------------
# Cost estimate
# --------------------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class CallCostEstimate:
    prompt_tokens_upper: int
    prompt_tokens_heuristic: int
    expected_completion_tokens: int
    """Heuristic tokens of a valid example output (uncalibrated)."""
    worst_case_usd: float
    """Reservation of ONE attempt: upper prompt x ceiling + max_tokens x ceiling completion."""
    worst_case_all_attempts_usd: float
    expected_usd: float
    """Heuristic prompt and example output at the pinned endpoint price (one attempt)."""
    within_context_budget: bool


def estimate_call_cost(
    config: LlmAdapterConfig, snapshot: HistorySnapshot, glossary: Mapping[str, str]
) -> CallCostEstimate:
    prepared = build_request(config, snapshot, glossary)
    expected_completion = heuristic_tokens(
        _example_output(config, prepared.presentation.presented_eligible)
    )
    worst = config.worst_case_usd(prepared.prompt_tokens_upper)
    return CallCostEstimate(
        prompt_tokens_upper=prepared.prompt_tokens_upper,
        prompt_tokens_heuristic=prepared.prompt_tokens_heuristic,
        expected_completion_tokens=expected_completion,
        worst_case_usd=worst,
        worst_case_all_attempts_usd=worst * config.max_attempts,
        expected_usd=config.endpoint_cost_usd(
            prepared.prompt_tokens_heuristic, expected_completion
        ),
        within_context_budget=prepared.prompt_tokens_upper <= config.context_budget_tokens,
    )


# --------------------------------------------------------------------------------------------
# Mock replies (offline)
# --------------------------------------------------------------------------------------------


def deterministic_mock_reply_v2(payload: Mapping[str, Any]) -> TransportResponse:
    """Valid deterministic reply for either output mode (hash of subject and user message)."""
    props = payload["response_format"]["json_schema"]["schema"]["properties"]
    if "ordered_subject_ids" not in props:
        return deterministic_mock_reply(payload)
    eligible: list[str] = props["ordered_subject_ids"]["items"]["enum"]
    user_sha = hashlib.sha256(str(payload["messages"][-1]["content"]).encode()).hexdigest()
    order = sorted(eligible, key=lambda s: hashlib.sha256(f"{s}|{user_sha}".encode()).hexdigest())
    content = json.dumps({"ordered_subject_ids": order})
    prompt = sum(heuristic_tokens(str(m["content"])) for m in payload["messages"])
    completion = heuristic_tokens(content)
    cost = (prompt * 0.10 + completion * 0.15) / 1e6
    return TransportResponse(
        200,
        openrouter_body(
            content, prompt_tokens=prompt, completion_tokens=completion, cost=round(cost, 10)
        ),
    )


# --------------------------------------------------------------------------------------------
# Adapter
# --------------------------------------------------------------------------------------------


@dataclass(slots=True)
class _Attempt:
    kind: Literal["OK", "RETRY", "TERMINAL"]
    status: PredictionStatus
    detail: str | None
    usage: UsageRecord
    validation: str | None = None
    probabilities: dict[str, float] | None = None
    ranking: tuple[str, ...] | None = None
    retry_after_s: float | None = None
    warnings: tuple[str, ...] = field(default_factory=tuple)


def _int_or_none(value: object) -> int | None:
    if isinstance(value, bool) or not isinstance(value, int | float):
        return None
    if not math.isfinite(value):
        return None
    return int(value)


def _float_or_none(value: object) -> float | None:
    if isinstance(value, bool) or not isinstance(value, int | float):
        return None
    out = float(value)
    return out if math.isfinite(out) and out >= 0 else None


def _sum_optional(values: Sequence[int | None]) -> int | None:
    present = [v for v in values if v is not None]
    return sum(present) if present else None


def _sum_optional_f(values: Sequence[float | None]) -> float | None:
    present = [v for v in values if v is not None]
    return sum(present) if present else None


def _is_retryable_http(status: int) -> bool:
    return status in (408, 429) or 500 <= status <= 599


def _parse_retry_after(headers: Mapping[str, str]) -> float | None:
    for name, value in headers.items():
        if name.lower() == "retry-after":
            try:
                parsed = float(value)
            except ValueError:
                return None
            return parsed if math.isfinite(parsed) else None
    return None


class LlmAdapterV2:
    """``PredictorAdapter`` over OpenRouter (never raises for provider failures)."""

    def __init__(
        self,
        *,
        transport: Transport,
        ledger: BudgetLedger,
        raw_dir: Path,
        config: LlmAdapterConfig | None = None,
        glossary: GlossaryProvider = default_glossary_provider,
        component: Component = DEFAULT_COMPONENT,
        sleep: Callable[[float], None] = time.sleep,
        clock: Callable[[], float] = time.perf_counter,
    ) -> None:
        self.config = config if config is not None else LlmAdapterConfig()
        self.model_key: ModelKey = self.config.model_key
        self.model_id = self.config.model_id
        self.model_version = self.config.model_version
        self.variant_id = self.config.variant_id
        self.component: Component = component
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

    # -- public -----------------------------------------------------------------------------

    def prepare(self, snapshot: HistorySnapshot) -> PreparedRequest:
        return build_request(self.config, snapshot, self._load_glossary(snapshot))

    def build_payload(self, snapshot: HistorySnapshot) -> dict[str, Any]:
        return self.prepare(snapshot).payload

    def estimate_call_cost(self, snapshot: HistorySnapshot) -> CallCostEstimate:
        return estimate_call_cost(self.config, snapshot, self._load_glossary(snapshot))

    def predict(self, snapshot: HistorySnapshot) -> PredictionRecord:
        started = self._clock()
        if not snapshot.eligible_subject_ids:
            return self._record(snapshot, "FAILED", started, [], "NO_ELIGIBLE_SUBJECTS")
        reason = self._transport.ready()
        if reason is not None:
            return self._record(snapshot, "NOT_AUTHORIZED", started, [], reason)
        try:
            prepared = self.prepare(snapshot)
        except GlossaryUnavailable as exc:
            return self._record(snapshot, "FAILED", started, [], f"GLOSSARY_UNAVAILABLE:{exc}")
        except ValueError as exc:
            return self._record(snapshot, "FAILED", started, [], f"REQUEST_BUILD:{exc}")
        upper = prepared.prompt_tokens_upper
        if upper > self.config.context_budget_tokens:
            return self._record(
                snapshot,
                "CONTEXT_EXCEEDED",
                started,
                [],
                f"PROMPT_UPPER_BOUND_TOKENS={upper}>BUDGET={self.config.context_budget_tokens}",
            )
        self._write_once(
            self._raw_dir / "requests" / f"{prepared.request_sha256}.json",
            canonical_json(prepared.payload).encode("utf-8"),
        )
        reservation = self.config.worst_case_usd(upper)
        usages: list[UsageRecord] = []
        raw_shas: list[str] = []
        last_status: PredictionStatus = "FAILED"
        last_detail: str | None = None
        retry_after: float | None = None
        call = uuid.uuid4().hex[:12]
        base_log = {
            "variant_id": self.variant_id,
            "trajectory_id": snapshot.trajectory_id,
            "day": snapshot.as_of_day,
            "snapshot_id": snapshot.snapshot_id,
            "call_id": call,
            "request_sha256": prepared.request_sha256,
            "reserved_usd": reservation,
        }
        for attempt in range(1, self.config.max_attempts + 1):
            if attempt > 1:
                self._sleep(self._backoff(attempt, retry_after))
            key = (
                f"{self.component}/{self.variant_id}/{snapshot.trajectory_id}"
                f"/d{snapshot.as_of_day:02d}/{snapshot.snapshot_id[:16]}/c{call}/a{attempt}"
            )
            try:
                self._ledger.reserve(self.component, reservation, key=key)
            except BudgetExceeded as exc:
                self._log({**base_log, "event": "LEDGER_REFUSED", "attempt": attempt, "key": key})
                detail = f"BUDGET_EXCEEDED at attempt {attempt}: {exc}"
                if last_detail:
                    detail += f" (previous: {last_detail})"
                return self._record(snapshot, "BUDGET_EXCEEDED", started, usages, detail, raw_shas)
            except Exception as exc:  # noqa: BLE001 - no call may start without a reservation
                self._log({**base_log, "event": "LEDGER_ERROR", "attempt": attempt, "key": key})
                return self._record(
                    snapshot, "FAILED", started, usages, f"LEDGER_ERROR:{exc!r}", raw_shas
                )
            t0 = self._clock()
            try:
                response = self._transport.post(
                    prepared.payload, timeout_s=self.config.request_timeout_s
                )
            except Exception as exc:  # noqa: BLE001 - provider failures never propagate
                latency_ms = (self._clock() - t0) * 1e3
                retryable = isinstance(exc, TransportError) and exc.retryable
                usage = self._usage_unknown_charge(reservation, latency_ms)
                self._ledger.settle(key, usage)
                usages.append(usage)
                last_status, last_detail, retry_after = "FAILED", f"TRANSPORT:{exc}", None
                will_retry = retryable and attempt < self.config.max_attempts
                self._log_attempt(
                    base_log,
                    attempt,
                    key,
                    None,
                    latency_ms,
                    None,
                    usage,
                    None,
                    last_detail,
                    "RETRY" if retryable else "TERMINAL",
                    will_retry,
                    (),
                )
                if not retryable:
                    break
                continue
            latency_ms = (self._clock() - t0) * 1e3
            outcome = self._interpret(response, prepared, upper, latency_ms)
            self._ledger.settle(key, outcome.usage)
            usages.append(outcome.usage)
            raw_sha = hashlib.sha256(response.body).hexdigest()
            self._write_once(self._raw_dir / "responses" / f"{raw_sha}.raw", response.body)
            raw_shas.append(raw_sha)
            will_retry = outcome.kind == "RETRY" and attempt < self.config.max_attempts
            self._log_attempt(
                base_log,
                attempt,
                key,
                response.status,
                latency_ms,
                raw_sha,
                outcome.usage,
                outcome.validation,
                outcome.detail,
                outcome.kind,
                will_retry,
                outcome.warnings,
            )
            if outcome.kind == "OK":
                return self._record(
                    snapshot,
                    "OK",
                    started,
                    usages,
                    None,
                    raw_shas,
                    probabilities=outcome.probabilities,
                    ranking=outcome.ranking,
                )
            last_status, last_detail = outcome.status, outcome.detail
            retry_after = outcome.retry_after_s
            if outcome.kind == "TERMINAL":
                break
        detail = f"{last_detail} after {len(usages)} attempt(s)"
        return self._record(snapshot, last_status, started, usages, detail, raw_shas)

    # -- interpretation ---------------------------------------------------------------------

    def _interpret(
        self,
        response: TransportResponse,
        prepared: PreparedRequest,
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
            if _is_retryable_http(status):
                return _Attempt(
                    "RETRY", "FAILED", f"HTTP_{status}", usage, retry_after_s=retry_after
                )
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
            if code is not None and not _is_retryable_http(code) and 400 <= code < 500:
                return _Attempt("TERMINAL", "FAILED", f"BODY_ERROR_{code}", usage)
            return _Attempt(
                "RETRY", "FAILED", f"BODY_ERROR_{code}", usage, retry_after_s=retry_after
            )
        provider = body.get("provider")
        expected = cfg.expected_provider_name
        if expected is not None and isinstance(provider, str) and provider != expected:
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
        if usage.cost_usd_observed is None:
            warnings.append("PROVIDER_COST_NOT_REPORTED")
        warn = tuple(warnings)
        choice = choices[0]
        finish = choice.get("finish_reason")
        message = choice.get("message")
        content = message.get("content") if isinstance(message, dict) else None
        invalid: Literal["RETRY", "TERMINAL"] = (
            "RETRY" if cfg.retry_on_invalid_output else "TERMINAL"
        )
        if finish == "length":
            return _Attempt(
                "TERMINAL",
                "INVALID_OUTPUT",
                "TRUNCATED_MAX_TOKENS",
                usage,
                validation="INVALID:TRUNCATED_MAX_TOKENS",
                warnings=warn,
            )
        if not isinstance(content, str) or not content.strip():
            return _Attempt(
                invalid,
                "INVALID_OUTPUT",
                "EMPTY_CONTENT",
                usage,
                validation="INVALID:EMPTY_CONTENT",
                warnings=warn,
            )
        pmap = prepared.presentation
        try:
            if cfg.output_mode == "PROBABILITY":
                shown = parse_predictions(content, pmap.presented_eligible)
                probabilities = {pmap.to_real[k]: v for k, v in shown.items()}
                return _Attempt(
                    "OK", "OK", None, usage, "OK", probabilities=probabilities, warnings=warn
                )
            emitted = parse_ranking(content, pmap.presented_eligible)
        except OutputInvalid as exc:
            reason = f"INVALID:{exc.args[0]}"
            return _Attempt(
                invalid, "INVALID_OUTPUT", reason, usage, validation=reason, warnings=warn
            )
        ranking = tuple(pmap.to_real[k] for k in emitted)
        return _Attempt("OK", "OK", None, usage, "OK", ranking=ranking, warnings=warn)

    def _usage_from_body(self, body: Any, upper: int, latency_ms: float) -> UsageRecord:
        usage = body.get("usage") if isinstance(body, dict) else None
        if not isinstance(usage, dict):
            return UsageRecord(
                component=self.component,
                category="COMPETITOR",
                requests=1,
                cost_usd_estimated=self.config.prompt_only_worst_case_usd(upper),
                cost_basis="ESTIMATED NO_USAGE_REPORTED: prompt-only worst case at price ceiling",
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
        cost = _float_or_none(usage.get("cost"))
        if prompt is not None and completion is not None:
            estimated = self.config.endpoint_cost_usd(prompt, completion)
            est_basis = (
                "reported tokens x pinned endpoint price "
                f"{self.config.endpoint_price_prompt_usd_per_mtok}/"
                f"{self.config.endpoint_price_completion_usd_per_mtok} USD/Mtok"
            )
        else:
            estimated = self.config.worst_case_usd(upper)
            est_basis = "tokens not reported: full worst case at price ceiling"
        basis = (
            f"OBSERVED usage.cost (USD credits); estimate: {est_basis}"
            if cost is not None
            else f"ESTIMATED (provider cost not reported): {est_basis}"
        )
        return UsageRecord(
            component=self.component,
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
            cost_basis=basis,
            wall_ms=latency_ms,
        )

    def _usage_unknown_charge(self, reservation: float, latency_ms: float) -> UsageRecord:
        return UsageRecord(
            component=self.component,
            category="COMPETITOR",
            requests=1,
            cost_usd_estimated=reservation,
            cost_basis="UNKNOWN_CHARGE: transport exception; worst-case reservation retained",
            wall_ms=latency_ms,
        )

    # -- helpers ----------------------------------------------------------------------------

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

    def _write_once(self, path: Path, data: bytes) -> None:
        """Write-once by content hash; an existing file must hold identical bytes."""
        with self._lock:
            if path.exists():
                if hashlib.sha256(path.read_bytes()).digest() != hashlib.sha256(data).digest():
                    raise RuntimeError(f"raw store integrity violation at {path}")
                return
            path.parent.mkdir(parents=True, exist_ok=True)
            tmp = path.with_name(f".{path.name}.{uuid.uuid4().hex}.tmp")
            tmp.write_bytes(data)
            os.replace(tmp, path)

    def _log(self, line: Mapping[str, Any]) -> None:
        text = canonical_json(
            {
                **line,
                "adapter_config_fingerprint": self._fingerprint,
                "transport": self._transport.name,
            }
        )
        with self._lock:
            self._raw_dir.mkdir(parents=True, exist_ok=True)
            with (self._raw_dir / "attempts.jsonl").open("a", encoding="utf-8") as fh:
                fh.write(text + "\n")

    def _log_attempt(
        self,
        base: Mapping[str, Any],
        attempt: int,
        key: str,
        http_status: int | None,
        latency_ms: float,
        raw_sha: str | None,
        usage: UsageRecord,
        validation: str | None,
        detail: str | None,
        outcome: str,
        will_retry: bool,
        warnings: Sequence[str],
    ) -> None:
        self._log(
            {
                **base,
                "event": "ATTEMPT",
                "attempt": attempt,
                "key": key,
                "http_status": http_status,
                "latency_ms": round(latency_ms, 3),
                "raw_response_sha256": raw_sha,
                "usage": {
                    "prompt_tokens": usage.input_tokens,
                    "completion_tokens": usage.output_tokens,
                    "reasoning_tokens": usage.reasoning_tokens,
                    "cached_tokens": usage.cached_tokens,
                    "cost_usd_observed": usage.cost_usd_observed,
                    "cost_usd_estimated": usage.cost_usd_estimated,
                    "cost_is_estimated": usage.cost_usd_observed is None,
                    "cost_basis": usage.cost_basis,
                },
                "validation": validation,
                "detail": detail,
                "outcome": outcome,
                "retry_reason": detail if will_retry else None,
                "warnings": list(warnings),
            }
        )

    def _record(
        self,
        snapshot: HistorySnapshot,
        status: PredictionStatus,
        started: float,
        usages: Sequence[UsageRecord],
        detail: str | None,
        raw_shas: Sequence[str] = (),
        *,
        probabilities: Mapping[str, float] | None = None,
        ranking: Sequence[str] | None = None,
    ) -> PredictionRecord:
        wall_ms = (self._clock() - started) * 1e3
        bases = sorted({u.cost_basis for u in usages if u.cost_basis})
        usage = UsageRecord(
            component=self.component,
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
        ordered: tuple[str, ...] = ()
        risk: dict[str, float] | None = None
        raw_scores: dict[str, float] | None = None
        if status == "OK" and probabilities is not None:
            risk = dict(probabilities)
            raw_scores = dict(probabilities)
            ordered = order_by_risk(risk)
        elif status == "OK" and ranking is not None:
            ordered = tuple(ranking)
            raw_scores = emitted_ranking_scores(ordered, snapshot.eligible_subject_ids)
        elif status == "OK":
            status, detail = "FAILED", "INTERNAL:OK_WITHOUT_SCORES"
        return PredictionRecord(
            snapshot_id=snapshot.snapshot_id,
            trajectory_id=snapshot.trajectory_id,
            day=snapshot.as_of_day,
            model_key=self.model_key,
            model_id=self.model_id,
            model_version=self.model_version,
            eligible_subject_ids=snapshot.eligible_subject_ids,
            status=status,
            ordered_subject_ids=ordered,
            score_semantics=self.config.score_semantics,
            risk_by_subject=risk,
            raw_scores=raw_scores,
            usage=usage,
            latency_ms=wall_ms,
            failure_detail=detail,
            raw_response_sha256=tuple(raw_shas),
            adapter_config_fingerprint=self._fingerprint,
        )
