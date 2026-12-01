"""Reply validation and usage extraction for the FSE competitors (tasks B1.2 and B1.3).

Fail closed: a defect raises :class:`ReplyRejected` with a short reason code. Nothing is repaired or
coerced. Usage extraction is lenient and never raises: an absent or malformed usage field is None,
which the ledger records as UNKNOWN, never as zero.

Jev (documented shape, ``jev_adapter.py:530-576``): ``model`` must equal the configured model;
``usage.input_tokens > 0`` and ``usage.output_tokens >= 0`` are required; ``answers`` must cover
exactly the questions of this request, each ``{"type": "noul", "noul": value}`` with a finite
value in [0, 1]. The Jev score is ordinal.

DeepSeek (OpenRouter): the reply must report ``model`` and ``provider`` equal to the configured
values (F5: the frozen code checks neither when absent); ``finish_reason`` must be ``stop``; the
message content must be the strict PROBABILITY object (exact keys, exact subject coverage, finite
probabilities in [0, 1]).
"""

from __future__ import annotations

import json
import math
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Final, NoReturn

from buildarticle.fse.adapters.cache import ReplyRejected, Usage
from buildarticle.fse.adapters.requests import JEV_QUESTION_PREFIX

MAX_REPLY_BYTES: Final = 256 * 1024
_ECHO_PATTERN: Final = re.compile(r"[A-Za-z0-9_./:-]{1,80}")


def _echo(value: str) -> str:
    """A provider-supplied value, kept in the record only when it is short and plain."""
    return value if _ECHO_PATTERN.fullmatch(value) else "<unsafe>"


def _reject_constant(name: str) -> NoReturn:
    raise ReplyRejected(f"NON_FINITE_{name}")


def _no_duplicate_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for key, value in pairs:
        if key in out:
            raise ReplyRejected("DUPLICATE_KEY")
        out[key] = value
    return out


def loads_strict(text: str, *, prefix: str = "") -> object:
    """JSON with duplicate keys and non-finite literals rejected."""
    try:
        return json.loads(
            text, object_pairs_hook=_no_duplicate_keys, parse_constant=_reject_constant
        )
    except ReplyRejected as exc:
        raise ReplyRejected(prefix + exc.reason) from None
    except ValueError:
        raise ReplyRejected(prefix + "NOT_JSON") from None


def _reply_object(raw: bytes) -> dict[str, Any]:
    if len(raw) > MAX_REPLY_BYTES:
        raise ReplyRejected("OVERSIZE_REPLY")
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError:
        raise ReplyRejected("NOT_UTF8") from None
    doc = loads_strict(text)
    if not isinstance(doc, dict):
        raise ReplyRejected("NOT_AN_OBJECT")
    if "error" in doc:
        raise ReplyRejected("BODY_ERROR")
    return doc


def _lenient_object(raw: bytes) -> dict[str, Any] | None:
    try:
        return _reply_object(raw)
    except ReplyRejected:
        return None


def _non_negative_int(value: object) -> int | None:
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        return None
    return value


def _non_negative_cost(value: object) -> float | None:
    if isinstance(value, bool) or not isinstance(value, int | float):
        return None
    number = float(value)
    if not (math.isfinite(number) and number >= 0.0):
        return None
    return number


def jev_usage_of(raw: bytes) -> Usage | None:
    """Usage of a Jev reply. Jev reports tokens and no cost, so ``cost_usd`` is None (the ledger
    derives an estimate from the tokens and the route price)."""
    doc = _lenient_object(raw)
    if doc is None:
        return None
    usage = doc.get("usage")
    if not isinstance(usage, dict):
        return None
    return Usage(
        input_tokens=_non_negative_int(usage.get("input_tokens")),
        output_tokens=_non_negative_int(usage.get("output_tokens")),
        cost_usd=None,
    )


def deepseek_usage_of(raw: bytes) -> Usage | None:
    doc = _lenient_object(raw)
    if doc is None:
        return None
    usage = doc.get("usage")
    if not isinstance(usage, dict):
        return None
    return Usage(
        input_tokens=_non_negative_int(usage.get("prompt_tokens")),
        output_tokens=_non_negative_int(usage.get("completion_tokens")),
        cost_usd=_non_negative_cost(usage.get("cost")),
    )


@dataclass(frozen=True, slots=True)
class JevReply:
    model: str
    scores: Mapping[str, float]
    input_tokens: int
    output_tokens: int


@dataclass(frozen=True, slots=True)
class JevReplyPolicy:
    expected_model: str
    subject_ids: tuple[str, ...]

    def usage(self, status: int, body: bytes) -> Usage | None:
        return jev_usage_of(body)

    def validate(self, status: int, body: bytes) -> JevReply:
        if status != 200:
            raise ReplyRejected(f"HTTP_{status}")
        doc = _reply_object(body)
        model = doc.get("model")
        if not isinstance(model, str):
            raise ReplyRejected("MODEL_MISSING")
        if model != self.expected_model:
            raise ReplyRejected("MODEL_MISMATCH:" + _echo(model))
        usage = doc.get("usage")
        input_tokens = (
            _non_negative_int(usage.get("input_tokens")) if isinstance(usage, dict) else None
        )
        output_tokens = (
            _non_negative_int(usage.get("output_tokens")) if isinstance(usage, dict) else None
        )
        if input_tokens is None or input_tokens <= 0 or output_tokens is None:
            raise ReplyRejected("USAGE_INVALID")
        answers = doc.get("answers")
        if not isinstance(answers, dict):
            raise ReplyRejected("ANSWERS_MISSING")
        expected = {JEV_QUESTION_PREFIX + sid: sid for sid in self.subject_ids}
        if set(answers) != set(expected):
            raise ReplyRejected("COVERAGE")
        scores: dict[str, float] = {}
        for qid, answer in answers.items():
            if not isinstance(answer, dict) or answer.get("type") != "noul":
                raise ReplyRejected("ANSWER_TYPE")
            value = answer.get("noul")
            if isinstance(value, bool) or not isinstance(value, int | float):
                raise ReplyRejected("NOUL_NOT_NUMBER")
            number = float(value)
            if not (math.isfinite(number) and 0.0 <= number <= 1.0):
                raise ReplyRejected("NOUL_OUT_OF_RANGE")
            scores[expected[qid]] = number
        return JevReply(
            model=model,
            scores=scores,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
        )


@dataclass(frozen=True, slots=True)
class DeepSeekReply:
    model: str
    provider: str
    probabilities: Mapping[str, float]


def parse_probabilities(content: str, eligible: Sequence[str]) -> dict[str, float]:
    """Strict PROBABILITY content: the same rules as the frozen ``parse_predictions``, with no
    repair, no fence stripping and no coercion. Every reason is prefixed ``CONTENT_``."""
    doc = loads_strict(content, prefix="CONTENT_")
    if not isinstance(doc, dict) or set(doc) != {"predictions"}:
        raise ReplyRejected("CONTENT_TOP_LEVEL")
    items = doc["predictions"]
    if not isinstance(items, list):
        raise ReplyRejected("CONTENT_PREDICTIONS_NOT_LIST")
    allowed = set(eligible)
    out: dict[str, float] = {}
    for item in items:
        if not isinstance(item, dict) or set(item) != {"subject_id", "error_probability"}:
            raise ReplyRejected("CONTENT_ITEM_SHAPE")
        sid = item["subject_id"]
        if not isinstance(sid, str) or sid not in allowed:
            raise ReplyRejected("CONTENT_UNKNOWN_SUBJECT")
        if sid in out:
            raise ReplyRejected("CONTENT_DUPLICATE_SUBJECT")
        raw_probability = item["error_probability"]
        if isinstance(raw_probability, bool) or not isinstance(raw_probability, int | float):
            raise ReplyRejected("CONTENT_PROBABILITY_NOT_NUMBER")
        probability = float(raw_probability)
        if not math.isfinite(probability):
            raise ReplyRejected("CONTENT_PROBABILITY_NOT_FINITE")
        if not 0.0 <= probability <= 1.0:
            raise ReplyRejected("CONTENT_PROBABILITY_OUT_OF_RANGE")
        out[sid] = probability
    if set(out) != allowed:
        raise ReplyRejected("CONTENT_COVERAGE")
    return out


def _first_message_content(doc: Mapping[str, Any]) -> str:
    choices = doc.get("choices")
    if not isinstance(choices, list) or not choices or not isinstance(choices[0], dict):
        raise ReplyRejected("CHOICES_MISSING")
    choice = choices[0]
    finish = choice.get("finish_reason")
    if finish != "stop":
        suffix = _echo(finish) if isinstance(finish, str) else "none"
        raise ReplyRejected("FINISH_REASON:" + suffix)
    message = choice.get("message")
    content = message.get("content") if isinstance(message, dict) else None
    if not isinstance(content, str):
        raise ReplyRejected("CONTENT_MISSING")
    return content


@dataclass(frozen=True, slots=True)
class DeepSeekReplyPolicy:
    expected_model: str
    expected_provider: str
    subject_ids: tuple[str, ...]

    def usage(self, status: int, body: bytes) -> Usage | None:
        return deepseek_usage_of(body)

    def validate(self, status: int, body: bytes) -> DeepSeekReply:
        if status != 200:
            raise ReplyRejected(f"HTTP_{status}")
        doc = _reply_object(body)
        model = doc.get("model")
        if not isinstance(model, str):
            raise ReplyRejected("MODEL_MISSING")
        if model != self.expected_model:
            raise ReplyRejected("MODEL_MISMATCH:" + _echo(model))
        provider = doc.get("provider")
        if not isinstance(provider, str):
            raise ReplyRejected("PROVIDER_MISSING")
        if provider != self.expected_provider:
            raise ReplyRejected("PROVIDER_MISMATCH:" + _echo(provider))
        content = _first_message_content(doc)
        probabilities = parse_probabilities(content, self.subject_ids)
        return DeepSeekReply(model=model, provider=provider, probabilities=probabilities)
