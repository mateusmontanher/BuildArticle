"""B1.2/B1.3: strict reply validation (fail closed) and lenient usage extraction. Pure functions."""

from __future__ import annotations

import json
from typing import Any

import pytest

from buildarticle.fse.adapters import replies as rp
from buildarticle.fse.adapters.cache import ReplyRejected, Usage

SUBJECTS = ("subj-a", "subj-b", "subj-c")
MODEL = "deepseek/deepseek-v4.1-flash-1017"
PROVIDER = "DeepInfra"


def _content(predictions: Any) -> str:
    return json.dumps({"predictions": predictions})


def _good_predictions() -> list[dict[str, Any]]:
    return [
        {"subject_id": sid, "error_probability": 0.2 + 0.1 * i} for i, sid in enumerate(SUBJECTS)
    ]


def _reply(
    *,
    content: str | None = None,
    model: Any = MODEL,
    provider: Any = PROVIDER,
    finish: Any = "stop",
    usage: Any = None,
    extra: dict[str, Any] | None = None,
) -> bytes:
    doc: dict[str, Any] = {
        "model": model,
        "provider": provider,
        "choices": [
            {
                "finish_reason": finish,
                "message": {
                    "role": "assistant",
                    "content": content or _content(_good_predictions()),
                },
            }
        ],
        "usage": {"prompt_tokens": 1000, "completion_tokens": 50, "cost": 0.0003}
        if usage is None
        else usage,
    }
    if provider is None:
        del doc["provider"]
    if model is None:
        del doc["model"]
    doc.update(extra or {})
    return json.dumps(doc).encode("utf-8")


def _policy() -> rp.DeepSeekReplyPolicy:
    return rp.DeepSeekReplyPolicy(
        expected_model=MODEL, expected_provider=PROVIDER, subject_ids=SUBJECTS
    )


def _reason(raw: bytes, status: int = 200) -> str:
    with pytest.raises(ReplyRejected) as info:
        _policy().validate(status, raw)
    return info.value.reason


def test_a_valid_reply_is_accepted_with_its_probabilities() -> None:
    reply = _policy().validate(200, _reply())
    assert reply.model == MODEL and reply.provider == PROVIDER
    assert set(reply.probabilities) == set(SUBJECTS)
    assert all(0.0 <= value <= 1.0 for value in reply.probabilities.values())
    assert reply.probabilities["subj-a"] == pytest.approx(0.2)


@pytest.mark.parametrize("value", [0, 1, 0.0, 1.0, 0.5])
def test_probability_bounds_are_inclusive(value: float) -> None:
    preds = [{"subject_id": sid, "error_probability": value} for sid in SUBJECTS]
    assert set(_policy().validate(200, _reply(content=_content(preds))).probabilities.values()) == {
        float(value)
    }


@pytest.mark.parametrize(
    ("content", "reason"),
    [
        ("```json\n{}\n```", "CONTENT_NOT_JSON"),
        ('{"predictions": [], "extra": 1}', "CONTENT_TOP_LEVEL"),
        ('{"predictions": {}}', "CONTENT_PREDICTIONS_NOT_LIST"),
        ('{"predictions": [{"subject_id": "subj-a"}]}', "CONTENT_ITEM_SHAPE"),
        (
            '{"predictions": [{"subject_id": "subj-a", "error_probability": 0.1, "x": 1}]}',
            "CONTENT_ITEM_SHAPE",
        ),
        (
            '{"predictions": [{"subject_id": "subj-z", "error_probability": 0.1}]}',
            "CONTENT_UNKNOWN_SUBJECT",
        ),
        (
            '{"predictions": ['
            '{"subject_id": "subj-a", "error_probability": 0.1},'
            '{"subject_id": "subj-a", "error_probability": 0.2}]}',
            "CONTENT_DUPLICATE_SUBJECT",
        ),
        (
            '{"predictions": [{"subject_id": "subj-a", "error_probability": "0.5"}]}',
            "CONTENT_PROBABILITY_NOT_NUMBER",
        ),
        (
            '{"predictions": [{"subject_id": "subj-a", "error_probability": true}]}',
            "CONTENT_PROBABILITY_NOT_NUMBER",
        ),
        (
            '{"predictions": [{"subject_id": "subj-a", "error_probability": NaN}]}',
            "CONTENT_NON_FINITE_NaN",
        ),
        (
            '{"predictions": [{"subject_id": "subj-a", "error_probability": 1.2}]}',
            "CONTENT_PROBABILITY_OUT_OF_RANGE",
        ),
        (
            '{"predictions": [{"subject_id": "subj-a", "error_probability": -0.1}]}',
            "CONTENT_PROBABILITY_OUT_OF_RANGE",
        ),
        (
            '{"predictions": [{"subject_id": "subj-a", "error_probability": 0.1}]}',
            "CONTENT_COVERAGE",
        ),
        ('{"predictions": [], "predictions": []}', "CONTENT_DUPLICATE_KEY"),
    ],
)
def test_content_defects_are_rejected_with_a_reason(content: str, reason: str) -> None:
    assert _reason(_reply(content=content)) == reason


def test_http_error_status_is_rejected() -> None:
    assert _reason(_reply(), status=500) == "HTTP_500"


def test_non_json_reply_is_rejected() -> None:
    assert _reason(b"<html>gateway</html>") == "NOT_JSON"


def test_non_utf8_reply_is_rejected() -> None:
    assert _reason(b"\xff\xfe{}") == "NOT_UTF8"


def test_oversize_reply_is_rejected() -> None:
    assert _reason(b" " * (rp.MAX_REPLY_BYTES + 1)) == "OVERSIZE_REPLY"


def test_body_error_object_is_rejected() -> None:
    assert _reason(_reply(extra={"error": {"code": 402}})) == "BODY_ERROR"


def test_missing_or_wrong_model_is_rejected() -> None:
    assert _reason(_reply(model=None)) == "MODEL_MISSING"
    assert _reason(_reply(model="deepseek/deepseek-v4.1-flash-0101")) == (
        "MODEL_MISMATCH:deepseek/deepseek-v4.1-flash-0101"
    )
    assert _reason(_reply(model=42)) == "MODEL_MISSING"


def test_missing_wrong_or_non_string_provider_is_rejected() -> None:
    assert _reason(_reply(provider=None)) == "PROVIDER_MISSING"
    assert _reason(_reply(provider="Novita")) == "PROVIDER_MISMATCH:Novita"
    assert _reason(_reply(provider=["DeepInfra"])) == "PROVIDER_MISSING"


def test_provider_echo_is_sanitized_in_the_reason() -> None:
    assert _reason(_reply(provider="Deep Infra<x>")) == "PROVIDER_MISMATCH:<unsafe>"


@pytest.mark.parametrize(
    ("finish", "reason"),
    [("length", "FINISH_REASON:length"), (None, "FINISH_REASON:none")],
)
def test_truncated_or_unfinished_reply_is_rejected(finish: Any, reason: str) -> None:
    assert _reason(_reply(finish=finish)) == reason


def test_choices_and_content_must_be_present() -> None:
    doc = json.loads(_reply())
    doc["choices"] = []
    assert _reason(json.dumps(doc).encode()) == "CHOICES_MISSING"
    doc["choices"] = [{"finish_reason": "stop", "message": {}}]
    assert _reason(json.dumps(doc).encode()) == "CONTENT_MISSING"


def test_duplicate_top_level_keys_are_rejected() -> None:
    raw = b'{"model": "x", "model": "deepseek/deepseek-v4.1-flash-1017", "choices": []}'
    assert _reason(raw) == "DUPLICATE_KEY"


def test_jev_validation_accepts_the_documented_shape_and_rejects_defects() -> None:
    subjects = tuple(sorted(SUBJECTS))
    policy = rp.JevReplyPolicy(expected_model="jev-1.14.0", subject_ids=subjects)

    def jev(**changes: Any) -> bytes:
        answers = {f"error_next__{sid}": {"type": "noul", "noul": 0.4} for sid in subjects}
        doc: dict[str, Any] = {
            "model": "jev-1.14.0",
            "answers": answers,
            "usage": {"input_tokens": 3000, "output_tokens": 10},
        }
        doc.update(changes)
        return json.dumps(doc).encode("utf-8")

    ok = policy.validate(200, jev())
    assert set(ok.scores) == set(subjects) and ok.input_tokens == 3000

    def reason_of(raw: bytes) -> str:
        with pytest.raises(ReplyRejected) as info:
            policy.validate(200, raw)
        return info.value.reason

    assert reason_of(jev(model="jev-latest")) == "MODEL_MISMATCH:jev-latest"
    assert reason_of(jev(usage={"input_tokens": 0, "output_tokens": 1})) == "USAGE_INVALID"
    assert reason_of(jev(usage=None)) == "USAGE_INVALID"
    assert reason_of(jev(answers={"error_next__subj-a": {"type": "noul", "noul": 0.1}})) == (
        "COVERAGE"
    )
    bad_range = {f"error_next__{s}": {"type": "noul", "noul": 1.5} for s in subjects}
    assert reason_of(jev(answers=bad_range)) == "NOUL_OUT_OF_RANGE"
    bad_bool = {f"error_next__{s}": {"type": "noul", "noul": True} for s in subjects}
    assert reason_of(jev(answers=bad_bool)) == "NOUL_NOT_NUMBER"
    bad_type = {f"error_next__{s}": {"type": "prob", "noul": 0.1} for s in subjects}
    assert reason_of(jev(answers=bad_type)) == "ANSWER_TYPE"
    assert reason_of(b'{"model": "jev-1.14.0", "answers": {}, "usage": {}}') == "USAGE_INVALID"
    assert reason_of(b'{"model": "jev-1.14.0", "answers": {}}') == "USAGE_INVALID"


def test_usage_extraction_is_lenient_and_keeps_unknown_as_none() -> None:
    assert rp.deepseek_usage_of(_reply()) == Usage(1000, 50, 0.0003)
    assert rp.deepseek_usage_of(_reply(usage={"prompt_tokens": 7})) == Usage(7, None, None)
    assert rp.deepseek_usage_of(_reply(usage={"cost": -1})) == Usage(None, None, None)
    # A NaN literal makes the whole reply invalid, so its usage is unknown (None), not zero.
    assert rp.deepseek_usage_of(_reply(usage={"cost": float("nan")})) is None
    absent = json.dumps({"model": MODEL, "choices": []}).encode()
    assert rp.deepseek_usage_of(absent) is None
    assert rp.deepseek_usage_of(b"not json") is None
    assert rp.jev_usage_of(b'{"usage": {"input_tokens": 9, "output_tokens": 0}}') == Usage(
        9, 0, None
    )
    assert rp.jev_usage_of(b'{"usage": {"input_tokens": true}}') == Usage(None, None, None)
    assert rp.jev_usage_of(b"{}") is None


def test_parse_probabilities_accepts_exact_coverage() -> None:
    out = rp.parse_probabilities(_content(_good_predictions()), SUBJECTS)
    assert set(out) == set(SUBJECTS)
