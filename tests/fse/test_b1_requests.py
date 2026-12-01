"""B1.2: Jev and DeepSeek request builders (exact bytes, legend present, routing fields exact)."""

from __future__ import annotations

import dataclasses
import hashlib
import json
import re
from pathlib import Path
from typing import Any

import pytest

from buildarticle.fse.adapters import payload as pl
from buildarticle.fse.adapters import requests as rq
from buildarticle.fse.contracts import canonical_json
from buildarticle.longitudinal.adapters import jev_adapter as jev
from buildarticle.longitudinal.adapters.qwen_adapter import output_schema

from .test_b1_fixtures import REPO_ROOT, build_snapshot, taxonomy_subject_ids

PROVIDERS = REPO_ROOT / "configs" / "fse" / "providers_v1.json"
REAL_IDS = taxonomy_subject_ids(21)


def _providers_route() -> dict[str, Any]:
    doc = json.loads(PROVIDERS.read_bytes())
    route: dict[str, Any] = doc["routes"]["openrouter_deepseek"]
    return route


@pytest.fixture(scope="module")
def payload() -> pl.FsePayload:
    return pl.build_payload(build_snapshot(REAL_IDS, 6))


@pytest.fixture(scope="module")
def glossary() -> dict[str, str]:
    return dict(jev.subject_glossary(REAL_IDS))


def test_jev_route_values_match_the_frozen_jev_constants() -> None:
    route = rq.fse_jev_route()
    assert route.model == jev.PINNED_MODEL == "jev-1.14.0"
    assert route.endpoint_host == jev.ENDPOINT_HOST
    assert route.endpoint_path == jev.ENDPOINT_PATH
    assert route.url == "https://api.typesafe.ai/v1/systemone"
    # The preflight estimate must not fall below the LP2 calibration's recorded high ratio.
    assert route.pre_flight_tokens_per_byte >= 0.796591579740751


def test_jev_body_contains_the_legend_and_the_configured_model(
    payload: pl.FsePayload, glossary: dict[str, str]
) -> None:
    req = rq.build_jev_request(rq.fse_jev_route(), payload, glossary)
    body = json.loads(req.body)
    assert body["model"] == "jev-1.14.0"
    assert body["state"]["history"]["legend"] == json.loads(canonical_json(pl.LEGEND))
    assert body["state"]["history"] == payload.doc
    assert set(body["state"]) == {"history", "subject_glossary"}
    assert set(body["state"]["subject_glossary"]) == set(REAL_IDS)
    questions = body["questions"]
    assert set(questions) == {f"error_next__{sid}" for sid in REAL_IDS}
    assert len(questions) == 21  # one ordinal question per subject, one request per prediction
    for question in questions.values():
        assert question["type"] == "noul"
        assert "state.history.legend" in question["instructions"]
        assert "NOT_ASSESSABLE" in question["instructions"]


def test_jev_body_is_canonical_and_posts_no_secret(
    payload: pl.FsePayload, glossary: dict[str, str]
) -> None:
    req = rq.build_jev_request(rq.fse_jev_route(), payload, glossary)
    assert canonical_json(json.loads(req.body)).encode("utf-8") == req.body
    assert req.url == "https://api.typesafe.ai/v1/systemone"
    assert "Authorization" not in req.headers
    assert req.headers["Content-Type"] == "application/json"


def test_deepseek_body_contains_every_configured_routing_field(payload: pl.FsePayload) -> None:
    raw = _providers_route()
    cfg = rq.load_deepseek_route(PROVIDERS)
    glossary = dict(jev.subject_glossary(REAL_IDS))
    body = json.loads(rq.build_deepseek_request(cfg, payload, glossary).body)
    assert body["model"] == raw["model_id"] == "deepseek/deepseek-v4.1-flash-1017"
    assert body["provider"] == {
        "order": raw["provider_order"],
        "allow_fallbacks": raw["allow_fallbacks"],
        "require_parameters": raw["require_parameters"],
        "data_collection": raw["data_collection"],
        "zdr": raw["zdr"],
    }
    assert body["provider"]["order"] == ["deepinfra/fp8"]
    assert body["provider"]["allow_fallbacks"] is False
    assert body["provider"]["require_parameters"] is True
    assert body["provider"]["data_collection"] == "deny"
    assert body["provider"]["zdr"] is True
    assert body["temperature"] == raw["temperature"] == 0.0
    assert body["top_p"] == raw["top_p"] == 1.0
    assert body["seed"] == raw["seed"] == 1
    assert body["reasoning"] == {"effort": raw["reasoning_effort"]} == {"effort": "none"}
    assert body["max_tokens"] == raw["max_tokens"] == 4096
    assert body["stream"] is False
    assert body["usage"] == {"include": True}


def test_deepseek_response_format_is_the_frozen_probability_schema(
    payload: pl.FsePayload,
) -> None:
    cfg = rq.load_deepseek_route(PROVIDERS)
    glossary = dict(jev.subject_glossary(REAL_IDS))
    body = json.loads(rq.build_deepseek_request(cfg, payload, glossary).body)
    assert body["response_format"] == {
        "type": "json_schema",
        "json_schema": {
            "name": "subject_error_probabilities",
            "strict": True,
            "schema": output_schema(sorted(REAL_IDS)),
        },
    }
    assert body["messages"][0] == {"role": "system", "content": rq.load_deepseek_system_prompt()}


def test_deepseek_user_message_carries_the_exact_payload_text(payload: pl.FsePayload) -> None:
    cfg = rq.load_deepseek_route(PROVIDERS)
    glossary = dict(jev.subject_glossary(REAL_IDS))
    body = json.loads(rq.build_deepseek_request(cfg, payload, glossary).body)
    user = body["messages"][1]["content"]
    assert user.startswith("SUBJECT GLOSSARY (JSON object, subject_id -> description):\n")
    assert payload.text in user
    assert "OBSERVED HISTORY (JSON, format fse-history-calendar-v2-legend):\n" in user


def test_system_prompt_is_pinned_and_names_only_fields_that_exist(payload: pl.FsePayload) -> None:
    raw = (rq.PROMPT_DIR / rq.DEEPSEEK_PROMPT_FILE).read_bytes()
    assert hashlib.sha256(raw).hexdigest() == rq.DEEPSEEK_PROMPT_SHA256
    text = rq.load_deepseek_system_prompt()
    assert "prediction_day" not in text  # the LP2 wording that refers to a missing legend
    assert "'legend'" in text and "'outcome_encoding'" in text
    doc = payload.doc
    existing: set[str] = set(doc) | set(doc["legend"])
    for lesson in doc["lessons"]:
        existing |= set(lesson)
        for event in lesson["events"]:
            existing |= set(event)
    named = set(re.findall(r"'([a-z_]+)'", text))
    assert named, "the prompt names fields"
    assert named <= existing, sorted(named - existing)


def test_prompt_integrity_failure_is_refused(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    fake = tmp_path / "prompts"
    fake.mkdir()
    (fake / rq.DEEPSEEK_PROMPT_FILE).write_bytes(b"tampered prompt\n")
    monkeypatch.setattr(rq, "PROMPT_DIR", fake)
    with pytest.raises(rq.ConfigError, match="pinned SHA-256"):
        rq.load_deepseek_system_prompt()


def test_request_key_recomputes_from_the_exact_bytes(
    payload: pl.FsePayload, glossary: dict[str, str]
) -> None:
    req = rq.build_jev_request(rq.fse_jev_route(), payload, glossary)
    assert hashlib.sha256(req.body).hexdigest() == req.body_sha256
    assert (
        rq.request_key(
            route=req.route, model=req.model, configuration=req.configuration, body=req.body
        )
        == req.request_key
    )


def test_builds_are_deterministic_and_the_key_follows_content_and_configuration(
    payload: pl.FsePayload, glossary: dict[str, str]
) -> None:
    first = rq.build_jev_request(rq.fse_jev_route(), payload, glossary)
    again = rq.build_jev_request(rq.fse_jev_route(), payload, glossary)
    assert first.body == again.body and first.request_key == again.request_key

    other_history = rq.build_jev_request(
        rq.fse_jev_route(), pl.build_payload(build_snapshot(REAL_IDS, 7)), glossary
    )
    assert other_history.request_key != first.request_key

    cfg = rq.load_deepseek_route(PROVIDERS)
    changed = dataclasses.replace(cfg, max_tokens=2048)
    a = rq.build_deepseek_request(cfg, payload, glossary)
    b = rq.build_deepseek_request(changed, payload, glossary)
    assert a.body != b.body
    assert a.request_key != b.request_key


def test_same_body_under_another_configuration_gets_another_key(
    payload: pl.FsePayload, glossary: dict[str, str]
) -> None:
    req = rq.build_jev_request(rq.fse_jev_route(), payload, glossary)
    other_config = dict(req.configuration, score_semantics="PROBABILITY")
    key_other = rq.request_key(
        route=req.route, model=req.model, configuration=other_config, body=req.body
    )
    assert key_other != req.request_key


def test_glossary_must_describe_every_eligible_subject(payload: pl.FsePayload) -> None:
    incomplete = dict(jev.subject_glossary(REAL_IDS))
    del incomplete[REAL_IDS[3]]
    with pytest.raises(rq.RequestError, match="lacks a description"):
        rq.build_jev_request(rq.fse_jev_route(), payload, incomplete)


def test_missing_routing_field_fails_closed(tmp_path: Path) -> None:
    doc = json.loads(PROVIDERS.read_bytes())
    del doc["routes"]["openrouter_deepseek"]["seed"]
    broken = tmp_path / "providers.json"
    broken.write_text(json.dumps(doc), encoding="utf-8")
    with pytest.raises(rq.ConfigError, match="seed"):
        rq.load_deepseek_route(broken)


def test_boolean_is_not_accepted_as_an_integer_field(tmp_path: Path) -> None:
    doc = json.loads(PROVIDERS.read_bytes())
    doc["routes"]["openrouter_deepseek"]["max_tokens"] = True
    broken = tmp_path / "providers.json"
    broken.write_text(json.dumps(doc), encoding="utf-8")
    with pytest.raises(rq.ConfigError, match="max_tokens"):
        rq.load_deepseek_route(broken)


def test_routes_do_not_inherit_the_frozen_qwen_or_jev_defaults() -> None:
    cfg = rq.load_deepseek_route(PROVIDERS)
    assert cfg.model != "qwen/qwen3.5-9b"  # LlmAdapterConfig default (F7)
    assert cfg.provider_order != ("deepinfra/bf16",)  # LlmAdapterConfig default (F7)
    assert cfg.expected_reply_provider == "DeepInfra"
    assert cfg.expected_reply_model == cfg.model
    jev_route = rq.fse_jev_route()
    assert (
        jev_route.batching == "ONE_REQUEST_PER_PREDICTION"
    )  # JevConfig defaults are not used (F7)
    assert jev_route.score_semantics == "ORDINAL"


def test_payload_legend_hash_is_recorded_in_both_configurations() -> None:
    cfg = rq.load_deepseek_route(PROVIDERS)
    assert cfg.document()["legend_sha256"] == pl.LEGEND_SHA256
    assert rq.fse_jev_route().document()["legend_sha256"] == pl.LEGEND_SHA256


def test_payload_sha_is_carried_by_the_request(
    payload: pl.FsePayload, glossary: dict[str, str]
) -> None:
    req = rq.build_jev_request(rq.fse_jev_route(), payload, glossary)
    assert req.payload_sha256 == payload.sha256
    assert req.subject_ids == tuple(sorted(REAL_IDS))
