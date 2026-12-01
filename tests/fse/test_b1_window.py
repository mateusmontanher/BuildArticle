"""B1: body-size measurement, context-window checks, and fail-closed refusals (no network)."""

from __future__ import annotations

import dataclasses
import json
import math
from fractions import Fraction
from pathlib import Path
from typing import Any

import pytest

from buildarticle.fse.adapters import cache as ca
from buildarticle.fse.adapters import payload as pl
from buildarticle.fse.adapters import requests as rq
from buildarticle.fse.adapters.replies import DeepSeekReplyPolicy
from buildarticle.fse.contracts import canonical_json
from buildarticle.longitudinal.adapters import jev_adapter as jev

from .test_b1_fixtures import REPO_ROOT, build_snapshot, taxonomy_subject_ids

PROVIDERS = REPO_ROOT / "configs" / "fse" / "providers_v1.json"
REAL_IDS = taxonomy_subject_ids(21)
GLOSSARY = dict(jev.subject_glossary(REAL_IDS))


def _payload(completed: int) -> pl.FsePayload:
    return pl.build_payload(build_snapshot(REAL_IDS, completed))


def _estimate(byte_count: int, ratio: float = rq.JEV_PREFLIGHT_TOKENS_PER_BYTE) -> int:
    return math.ceil(Fraction(str(ratio)) * byte_count)


def test_providers_file_states_the_public_jev_limits_the_builders_use() -> None:
    facts = json.loads(PROVIDERS.read_bytes())["routes"]["typesafe_jev"]["public_facts"]
    assert facts["context_per_request_tokens"] == rq.JEV_REQUEST_TOKEN_LIMIT == 64_000
    assert facts["context_per_question_tokens"] == rq.JEV_QUESTION_TOKEN_LIMIT == 32_000


def test_providers_file_matches_the_fse_jev_model_and_endpoint() -> None:
    section = json.loads(PROVIDERS.read_bytes())["routes"]["typesafe_jev"]
    route = rq.fse_jev_route()
    assert section["model_id"] == route.model
    assert route.url in section["endpoint"]


def test_deepseek_public_limit_comes_from_the_providers_file() -> None:
    cfg = rq.load_deepseek_route(PROVIDERS)
    assert cfg.public_context_limit_tokens == 1_048_576
    assert rq.deepseek_context_limit(cfg) == 1_048_576


def test_estimate_is_an_exact_rational_ceiling() -> None:
    assert rq.estimate_tokens(80_000, 0.4) == 32_000  # no floating-point artefact
    assert rq.estimate_tokens(80_001, 0.4) == 32_001
    assert rq.estimate_tokens(0, 0.4) == 0
    with pytest.raises(rq.ConfigError):
        rq.estimate_tokens(-1, 0.4)
    with pytest.raises(rq.ConfigError):
        rq.estimate_tokens(True, 0.4)
    with pytest.raises(rq.ConfigError):
        rq.estimate_tokens(10, 0.0)
    with pytest.raises(rq.ConfigError):
        rq.estimate_tokens(10, float("nan"))


def test_every_jev_request_records_its_body_size_and_window() -> None:
    payload = _payload(6)
    req = rq.build_jev_request(rq.fse_jev_route(), payload, GLOSSARY)
    assert req.body_bytes == len(req.body) == req.measure["body_bytes"]
    body = json.loads(req.body)
    state = body["state"]
    assert req.measure["state_bytes"] == len(canonical_json(state).encode("utf-8"))
    windows = [
        len(canonical_json({"state": state, "questions": {qid: q}}).encode("utf-8"))
        for qid, q in body["questions"].items()
    ]
    assert req.measure["largest_window_bytes"] == max(windows)
    measured = rq.measure_jev_body(rq.fse_jev_route(), payload, GLOSSARY)
    assert req.measure == dataclasses.asdict(measured)


def test_deepseek_request_records_its_body_size() -> None:
    cfg = rq.load_deepseek_route(PROVIDERS)
    req = rq.build_deepseek_request(cfg, _payload(6), GLOSSARY)
    assert req.body_bytes == len(req.body) == req.measure["body_bytes"]
    assert 0 < req.measure["prompt_bytes"] < req.body_bytes


def test_the_jev_window_boundary_is_exact() -> None:
    payload = _payload(6)
    base = rq.fse_jev_route()
    measure = rq.measure_jev_body(base, payload, GLOSSARY)
    exact = _estimate(measure.largest_window_bytes)
    at_limit = dataclasses.replace(base, question_token_limit=exact, request_token_limit=10**9)
    rq.build_jev_request(at_limit, payload, GLOSSARY)  # equal to the limit is accepted
    below = dataclasses.replace(at_limit, question_token_limit=exact - 1)
    with pytest.raises(rq.ContextBudgetExceeded, match="JEV_QUESTION_WINDOW"):
        rq.build_jev_request(below, payload, GLOSSARY)


def test_the_jev_request_limit_is_checked_separately() -> None:
    payload = _payload(6)
    base = rq.fse_jev_route()
    measure = rq.measure_jev_body(base, payload, GLOSSARY)
    exact = _estimate(measure.body_bytes)
    at_limit = dataclasses.replace(base, request_token_limit=exact, question_token_limit=10**9)
    rq.build_jev_request(at_limit, payload, GLOSSARY)
    with pytest.raises(rq.ContextBudgetExceeded, match="JEV_REQUEST_WINDOW"):
        rq.build_jev_request(
            dataclasses.replace(at_limit, request_token_limit=exact - 1), payload, GLOSSARY
        )


@pytest.mark.parametrize("completed", [100, 150, 200])
def test_long_jev_histories_are_refused_and_never_truncated(completed: int) -> None:
    payload = _payload(completed)
    assert len(payload.doc["lessons"]) == completed  # nothing was dropped to measure it
    with pytest.raises(rq.ContextBudgetExceeded, match="JEV_QUESTION_WINDOW"):
        rq.build_jev_request(rq.fse_jev_route(), payload, GLOSSARY)


def test_a_fifty_lesson_jev_history_is_refused_at_calibrated_estimate() -> None:
    payload = _payload(50)
    assert len(payload.doc["lessons"]) == 50
    with pytest.raises(rq.ContextBudgetExceeded, match="JEV_QUESTION_WINDOW"):
        rq.build_jev_request(rq.fse_jev_route(), payload, GLOSSARY)


@pytest.mark.parametrize("completed", [50, 81, 82, 100, 144, 145])
def test_the_builder_refusal_matches_the_pre_flight_rule(completed: int) -> None:
    payload = _payload(completed)
    route = rq.fse_jev_route()
    measure = rq.measure_jev_body(route, payload, GLOSSARY)
    over = _estimate(measure.largest_window_bytes) > route.question_token_limit or (
        _estimate(measure.body_bytes) > route.request_token_limit
    )
    if over:
        with pytest.raises(rq.ContextBudgetExceeded):
            rq.build_jev_request(route, payload, GLOSSARY)
    else:
        rq.build_jev_request(route, payload, GLOSSARY)


def test_the_deepseek_history_fits_200_lessons_within_the_public_limit() -> None:
    cfg = rq.load_deepseek_route(PROVIDERS)
    req = rq.build_deepseek_request(cfg, _payload(200), GLOSSARY)
    assert req.measure["prompt_bytes"] > 150_000
    assert (
        _estimate(req.measure["prompt_bytes"], cfg.pre_flight_tokens_per_byte) + cfg.max_tokens
        < cfg.public_context_limit_tokens
    )


def test_the_deepseek_builder_refuses_when_prompt_plus_completion_exceeds_the_limit() -> None:
    cfg = dataclasses.replace(rq.load_deepseek_route(PROVIDERS), public_context_limit_tokens=1000)
    with pytest.raises(rq.ContextBudgetExceeded, match="DEEPSEEK_CONTEXT"):
        rq.build_deepseek_request(cfg, _payload(6), GLOSSARY)


def test_no_jev_request_sets_the_long_context_header() -> None:
    req = rq.build_jev_request(rq.fse_jev_route(), _payload(6), GLOSSARY)
    assert "TypeSafe-Danger-Zone-Long-Context" not in req.headers
    assert b"Danger-Zone" not in req.body


def test_the_stored_call_record_carries_the_body_size(tmp_path: Path) -> None:
    cfg = rq.load_deepseek_route(PROVIDERS)
    req = rq.build_deepseek_request(cfg, _payload(6), GLOSSARY)
    content = json.dumps(
        {"predictions": [{"subject_id": s, "error_probability": 0.5} for s in REAL_IDS]}
    )
    reply = json.dumps(
        {
            "model": cfg.model,
            "provider": "DeepInfra",
            "choices": [{"finish_reason": "stop", "message": {"content": content}}],
            "usage": {"prompt_tokens": 100, "completion_tokens": 10, "cost": 0.00001},
        }
    ).encode("utf-8")

    class OneReply:
        def post(self, url: str, body: bytes, headers: Any) -> ca.TransportReply:
            assert body == req.body
            return ca.TransportReply(200, reply)

    store = ca.ResponseStore(tmp_path / "store")
    runner = ca.PaidCallRunner(
        store=store,
        transport=OneReply(),
        authorize=lambda route, key: None,
        reserve=lambda route, key: ("token", key[:8]),
        settle=lambda token, usage: None,
    )
    policy = DeepSeekReplyPolicy(
        expected_model=cfg.model,
        expected_provider="DeepInfra",
        subject_ids=tuple(sorted(REAL_IDS)),
    )
    runner.call(req, policy)
    record = store.load_record(req.request_key)
    assert record is not None
    assert record["body_bytes"] == len(req.body)
    assert record["measure"]["body_bytes"] == len(req.body)
    assert len(json.loads(req.body)["messages"]) == 2
