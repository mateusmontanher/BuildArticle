"""LP-R3 LLM adapter v2 tests (mock transport only; no network, no spend)."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

from buildarticle.longitudinal import sensitivity_fixtures_v2 as fx
from buildarticle.longitudinal.adapters import llm_v2 as lv
from buildarticle.longitudinal.adapters import qwen_adapter as qa
from buildarticle.longitudinal.contracts import (
    BudgetExceeded,
    Component,
    HistorySnapshot,
    PredictorAdapter,
    UsageRecord,
    canonical_json,
    order_by_risk,
)
from buildarticle.longitudinal.ledger_v2 import SQLiteBudgetLedger, read_budget_summary

SUBJECTS = fx.FIXTURE_SUBJECT_IDS
GLOSSARY = {s: f"Grammar subject description number {i}." for i, s in enumerate(SUBJECTS)}


class FakeLedger:
    def __init__(self, limit_usd: float = 1.0) -> None:
        self.limit = limit_usd
        self.reserved: dict[str, float] = {}
        self.settled: dict[str, UsageRecord] = {}
        self.calls: list[tuple[str, str]] = []

    def reserve(self, component: Component, usd: float, *, key: str) -> None:
        self.calls.append(("reserve", key))
        assert component == "QWEN"
        if sum(self.reserved.values()) + usd > self.limit:
            raise BudgetExceeded(f"{usd} > remaining")
        assert key not in self.reserved
        self.reserved[key] = usd

    def settle(self, key: str, usage: UsageRecord) -> None:
        self.calls.append(("settle", key))
        assert key in self.reserved and key not in self.settled
        self.settled[key] = usage

    def release(self, key: str) -> None:
        raise AssertionError("adapter must not release reservations")

    def remaining_usd(self, component: Component) -> float:
        return self.limit - sum(self.reserved.values())


def glossary_provider(snapshot: HistorySnapshot) -> Mapping[str, str]:
    return GLOSSARY


def snapshot() -> HistorySnapshot:
    return fx.base_snapshot()


def make_adapter(
    tmp_path: Path,
    transport: Any,
    *,
    ledger: Any = None,
    **overrides: Any,
) -> tuple[lv.LlmAdapterV2, Any]:
    ledger = ledger if ledger is not None else FakeLedger()
    adapter = lv.LlmAdapterV2(
        transport=transport,
        ledger=ledger,
        raw_dir=tmp_path / "raw",
        config=lv.LlmAdapterConfig(**overrides),
        glossary=glossary_provider,
        sleep=lambda s: None,
    )
    return adapter, ledger


def content_reply(content: str | None, **kwargs: Any) -> qa.TransportResponse:
    return qa.TransportResponse(200, qa.openrouter_body(content, **kwargs))


def ranking_content(order: list[str]) -> str:
    return json.dumps({"ordered_subject_ids": order})


def attempts_log(tmp_path: Path) -> list[dict[str, Any]]:
    path = tmp_path / "raw" / "attempts.jsonl"
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


def history_of(payload: Mapping[str, Any]) -> dict[str, Any]:
    user = str(payload["messages"][1]["content"])
    body = user.split("OBSERVED HISTORY (JSON, format ", 1)[1].split("):\n", 1)[1]
    doc: dict[str, Any] = json.loads(body.rsplit("\n\nReturn", 1)[0])
    return doc


def glossary_of(payload: Mapping[str, Any]) -> dict[str, str]:
    user = str(payload["messages"][1]["content"])
    doc: dict[str, str] = json.loads(user.split("\n", 2)[1])
    return doc


# -- LP1 reproduction ------------------------------------------------------------------------


def test_lp1_payload_is_byte_identical_without_usage_flag() -> None:
    snap = snapshot()
    cfg = lv.LlmAdapterConfig(request_usage_accounting=False)
    ours = lv.build_request(cfg, snap, GLOSSARY).payload
    lp1 = qa.build_request_payload(qa.QwenInferenceConfig(), snap, GLOSSARY)
    assert canonical_json(ours) == canonical_json(lp1)
    assert json.dumps(ours, ensure_ascii=False) == json.dumps(lp1, ensure_ascii=False)


def test_default_payload_adds_only_usage_accounting() -> None:
    snap = snapshot()
    ours = lv.build_request(lv.LlmAdapterConfig(), snap, GLOSSARY).payload
    lp1 = qa.build_request_payload(qa.QwenInferenceConfig(), snap, GLOSSARY)
    assert ours.pop("usage") == {"include": True}
    assert ours == lp1
    assert lp1["model"] == "qwen/qwen3.5-9b" and lp1["seed"] == 1
    assert lp1["temperature"] == 0.0 and lp1["reasoning"] == {"effort": "none"}
    assert lp1["provider"]["order"] == ["deepinfra/bf16"]
    assert lp1["provider"]["allow_fallbacks"] is False


def test_calendar_v2_matches_qwen_calendar_except_format_label() -> None:
    snap = snapshot()
    cfg = lv.LlmAdapterConfig(request_usage_accounting=False, history_serialization="calendar-v2")
    ours = lv.build_request(cfg, snap, GLOSSARY).payload
    lp1 = qa.build_request_payload(
        qa.QwenInferenceConfig(calendar_serialization_v2=True), snap, GLOSSARY
    )
    assert ours["messages"][0] == lp1["messages"][0]
    assert history_of(ours) == history_of(lp1)
    assert history_of(ours)["format"] == "lp-history-calendar-v2"
    assert "format lp-history-calendar-v2)" in ours["messages"][1]["content"]
    for k in set(ours) - {"messages"}:
        assert ours[k] == lp1[k]


def test_config_fingerprint_is_stable_and_sensitive() -> None:
    a = lv.LlmAdapterConfig()
    assert a.fingerprint() == lv.LlmAdapterConfig().fingerprint()
    assert a.fingerprint() != replace(a, history_serialization="calendar-v2").fingerprint()
    assert a.fingerprint() != replace(a, output_mode="DIRECT_RANKING").fingerprint()
    assert a.fingerprint() != replace(a, input_order_seed=3).fingerprint()
    doc = replace(a, output_mode="DIRECT_RANKING").document()
    assert doc["score_semantics_detail"] == "ORDINAL_RANK"
    assert doc["score_semantics"] == "ORDINAL"
    assert a.document()["score_semantics"] == "PROBABILITY"


@pytest.mark.parametrize(
    "overrides",
    [
        {"data_collection": "allow"},
        {"zdr": False},
        {"price_ceiling_prompt_usd_per_mtok": 0.01},
        {"max_attempts": 0},
        {"variant_id": " "},
        {"output_mode": "SCORES"},
    ],
)
def test_config_rejects_invalid_values(overrides: dict[str, Any]) -> None:
    with pytest.raises(ValueError):
        lv.LlmAdapterConfig(**overrides)


def test_optional_parameters_are_omitted() -> None:
    cfg = lv.LlmAdapterConfig(reasoning_effort=None, seed=None, quantizations=(), provider_order=())
    payload = lv.build_request(cfg, snapshot(), GLOSSARY).payload
    assert "reasoning" not in payload and "seed" not in payload
    assert "quantizations" not in payload["provider"] and "order" not in payload["provider"]
    assert payload["provider"]["data_collection"] == "deny" and payload["provider"]["zdr"]
    assert payload["usage"] == {"include": True}


# -- PROBABILITY mode ---------------------------------------------------------------------------


def test_probability_ok_preserves_raw_and_accounts_usage(tmp_path: Path) -> None:
    transport = qa.MockTransport()
    adapter, ledger = make_adapter(tmp_path, transport)
    checked: PredictorAdapter = adapter
    rec = checked.predict(snapshot())
    assert rec.status == "OK" and rec.score_semantics == "PROBABILITY"
    assert rec.risk_by_subject is not None and rec.raw_scores == rec.risk_by_subject
    assert rec.ordered_subject_ids == order_by_risk(rec.risk_by_subject)
    assert (
        rec.model_key == "QWEN" and rec.adapter_config_fingerprint == adapter.config_fingerprint()
    )
    assert len(transport.requests) == 1
    req_sha = lv.build_request(adapter.config, snapshot(), GLOSSARY).request_sha256
    req_file = tmp_path / "raw" / "requests" / f"{req_sha}.json"
    assert hashlib.sha256(req_file.read_bytes()).hexdigest() == req_sha
    (raw_sha,) = rec.raw_response_sha256
    raw = (tmp_path / "raw" / "responses" / f"{raw_sha}.raw").read_bytes()
    assert hashlib.sha256(raw).hexdigest() == raw_sha
    (line,) = attempts_log(tmp_path)
    assert line["attempt"] == 1 and line["http_status"] == 200 and line["validation"] == "OK"
    assert line["raw_response_sha256"] == raw_sha and line["retry_reason"] is None
    assert line["usage"]["cost_usd_observed"] is not None
    assert line["usage"]["cost_is_estimated"] is False
    assert isinstance(line["latency_ms"], float) and line["variant_id"] == "lp1-qwen-control"
    assert rec.usage.cost_usd_observed is not None and rec.usage.input_tokens is not None
    assert [c for c, _ in ledger.calls] == ["reserve", "settle"]


def test_reservation_is_worst_case_before_every_attempt(tmp_path: Path) -> None:
    script = [qa.TransportResponse(503, b"{}"), qa.TransportResponse(429, b"{}")]
    adapter, ledger = make_adapter(tmp_path, qa.MockTransport(script))
    rec = adapter.predict(snapshot())
    assert rec.status == "OK" and rec.usage.retries == 2
    upper = adapter.prepare(snapshot()).prompt_tokens_upper
    assert list(ledger.reserved.values()) == [adapter.config.worst_case_usd(upper)] * 3
    assert len(set(ledger.reserved)) == 3 and set(ledger.settled) == set(ledger.reserved)
    kinds = [c for c, _ in ledger.calls]
    assert kinds == ["reserve", "settle"] * 3
    lines = attempts_log(tmp_path)
    assert [ln["http_status"] for ln in lines] == [503, 429, 200]
    assert [ln["retry_reason"] for ln in lines] == ["HTTP_503", "HTTP_429", None]


def test_absent_usage_fields_are_none_never_zero(tmp_path: Path) -> None:
    probs = {"predictions": [{"subject_id": s, "error_probability": 0.5} for s in SUBJECTS]}
    reply = content_reply(
        json.dumps(probs),
        prompt_tokens=None,
        completion_tokens=None,
        reasoning_tokens=None,
        cached_tokens=None,
        cost=None,
    )
    adapter, ledger = make_adapter(tmp_path, qa.MockTransport([reply]))
    rec = adapter.predict(snapshot())
    assert rec.status == "OK"
    u = rec.usage
    assert u.input_tokens is None and u.output_tokens is None
    assert u.reasoning_tokens is None and u.cached_tokens is None
    assert u.cost_usd_observed is None and u.credits is None
    assert u.cost_usd_estimated is not None and u.cost_usd_estimated > 0
    assert "ESTIMATED" in u.cost_basis
    (line,) = attempts_log(tmp_path)
    assert line["usage"]["prompt_tokens"] is None and line["usage"]["cached_tokens"] is None
    assert line["usage"]["cost_is_estimated"] is True
    assert "PROVIDER_COST_NOT_REPORTED" in line["warnings"]


def test_reported_usage_details_are_recorded(tmp_path: Path) -> None:
    probs = {"predictions": [{"subject_id": s, "error_probability": 0.25} for s in SUBJECTS]}
    reply = content_reply(
        json.dumps(probs),
        prompt_tokens=900,
        completion_tokens=120,
        reasoning_tokens=7,
        cached_tokens=64,
        cost=0.000321,
    )
    adapter, ledger = make_adapter(tmp_path, qa.MockTransport([reply]))
    rec = adapter.predict(snapshot())
    u = rec.usage
    assert (u.input_tokens, u.output_tokens, u.reasoning_tokens, u.cached_tokens) == (
        900,
        120,
        7,
        64,
    )
    assert u.cost_usd_observed == pytest.approx(0.000321)
    (settled,) = ledger.settled.values()
    assert settled.cost_usd_observed == pytest.approx(0.000321)
    assert "REASONING_TOKENS_DESPITE_DISABLED=7" in attempts_log(tmp_path)[0]["warnings"]


def test_body_without_usage_uses_prompt_only_worst_case(tmp_path: Path) -> None:
    adapter, ledger = make_adapter(tmp_path, qa.MockTransport([qa.TransportResponse(400, b"x")]))
    rec = adapter.predict(snapshot())
    assert rec.status == "FAILED" and rec.usage.requests == 1
    (settled,) = ledger.settled.values()
    upper = adapter.prepare(snapshot()).prompt_tokens_upper
    assert settled.cost_usd_estimated == pytest.approx(
        adapter.config.prompt_only_worst_case_usd(upper)
    )
    assert settled.input_tokens is None


def test_transport_exception_keeps_reservation_and_retries(tmp_path: Path) -> None:
    script = [qa.TransportError("NETWORK:boom"), qa.TransportError("NETWORK:boom")]
    adapter, ledger = make_adapter(tmp_path, qa.MockTransport(script))
    rec = adapter.predict(snapshot())
    assert rec.status == "OK" and rec.usage.retries == 2
    unknown = [u for u in ledger.settled.values() if u.cost_basis.startswith("UNKNOWN_CHARGE")]
    assert len(unknown) == 2
    reserved = list(ledger.reserved.values())[0]
    assert all(u.cost_usd_estimated == reserved for u in unknown)
    assert all(u.input_tokens is None for u in unknown)
    lines = attempts_log(tmp_path)
    assert [ln["http_status"] for ln in lines] == [None, None, 200]


def test_non_retryable_transport_error_stops(tmp_path: Path) -> None:
    script = [qa.TransportError("fatal", retryable=False)]
    adapter, ledger = make_adapter(tmp_path, qa.MockTransport(script))
    rec = adapter.predict(snapshot())
    assert rec.status == "FAILED" and len(ledger.reserved) == 1
    assert rec.failure_detail is not None and "TRANSPORT:fatal" in rec.failure_detail


@pytest.mark.parametrize(
    ("status", "expected"),
    [(400, "FAILED"), (401, "NOT_AUTHORIZED"), (402, "BUDGET_EXCEEDED"), (404, "FAILED")],
)
def test_terminal_http_statuses(tmp_path: Path, status: int, expected: str) -> None:
    transport = qa.MockTransport([qa.TransportResponse(status, b'{"error":{}}')])
    adapter, ledger = make_adapter(tmp_path, transport)
    rec = adapter.predict(snapshot())
    assert rec.status == expected and len(transport.requests) == 1


def test_retries_exhaust_on_persistent_5xx(tmp_path: Path) -> None:
    script = [qa.TransportResponse(502, b"")] * 3
    adapter, ledger = make_adapter(tmp_path, qa.MockTransport(script), max_attempts=3)
    rec = adapter.predict(snapshot())
    assert rec.status == "FAILED" and rec.usage.requests == 3
    assert rec.failure_detail == "HTTP_502 after 3 attempt(s)"
    assert attempts_log(tmp_path)[-1]["retry_reason"] is None


def test_provider_mismatch_and_truncation_are_terminal(tmp_path: Path) -> None:
    mismatch = qa.TransportResponse(200, qa.openrouter_body("{}", provider="Other"))
    adapter, _ = make_adapter(tmp_path, qa.MockTransport([mismatch]))
    assert adapter.predict(snapshot()).status == "FAILED"
    trunc = content_reply('{"predictions": [', finish_reason="length")
    adapter, _ = make_adapter(tmp_path / "b", qa.MockTransport([trunc]))
    rec = adapter.predict(snapshot())
    assert rec.status == "INVALID_OUTPUT" and rec.usage.requests == 1


def test_invalid_probability_output_retries_then_succeeds(tmp_path: Path) -> None:
    transport = qa.MockTransport([content_reply("not json")])
    adapter, ledger = make_adapter(tmp_path, transport)
    rec = adapter.predict(snapshot())
    assert rec.status == "OK" and rec.usage.retries == 1
    lines = attempts_log(tmp_path)
    assert lines[0]["validation"].startswith("INVALID:NOT_JSON")
    assert lines[0]["retry_reason"] == lines[0]["validation"]
    assert lines[1]["validation"] == "OK"


def test_not_ready_transport_never_calls(tmp_path: Path) -> None:
    transport = qa.MockTransport(ready_reason="LIVE_CALLS_NOT_AUTHORIZED")
    adapter, ledger = make_adapter(tmp_path, transport)
    rec = adapter.predict(snapshot())
    assert rec.status == "NOT_AUTHORIZED" and not transport.requests and not ledger.calls


def test_real_http_transport_unauthorized_by_default(tmp_path: Path) -> None:
    transport = lv.OpenRouterHttpTransport(environ={})
    adapter, ledger = make_adapter(tmp_path, transport)
    rec = adapter.predict(snapshot())
    assert rec.status == "NOT_AUTHORIZED" and not ledger.calls


def test_ledger_refusal_means_no_call(tmp_path: Path) -> None:
    transport = qa.MockTransport()
    adapter, ledger = make_adapter(tmp_path, transport, ledger=FakeLedger(limit_usd=1e-9))
    rec = adapter.predict(snapshot())
    assert rec.status == "BUDGET_EXCEEDED" and not transport.requests
    assert attempts_log(tmp_path)[0]["event"] == "LEDGER_REFUSED"


def test_context_budget_prevents_call(tmp_path: Path) -> None:
    transport = qa.MockTransport()
    adapter, ledger = make_adapter(tmp_path, transport, context_budget_tokens=100)
    rec = adapter.predict(snapshot())
    assert rec.status == "CONTEXT_EXCEEDED" and not transport.requests and not ledger.calls


def test_sqlite_ledger_end_to_end(tmp_path: Path) -> None:
    db = tmp_path / "ledger.sqlite"
    ledger = SQLiteBudgetLedger(db, {"QWEN": 0.5}, global_cap_usd=0.5)
    transport = qa.MockTransport([qa.TransportResponse(503, b"")])
    adapter, _ = make_adapter(tmp_path, transport, ledger=ledger)
    rec = adapter.predict(snapshot())
    assert rec.status == "OK"
    summary = read_budget_summary(db)
    (group,) = summary["groups"]
    assert group["component"] == "QWEN" and group["status"] == "settled" and group["count"] == 2

    tiny = SQLiteBudgetLedger(tmp_path / "tiny.sqlite", {"QWEN": 1e-6}, global_cap_usd=1.0)
    transport2 = qa.MockTransport()
    adapter2, _ = make_adapter(tmp_path / "t", transport2, ledger=tiny)
    assert adapter2.predict(snapshot()).status == "BUDGET_EXCEEDED"
    assert not transport2.requests


def test_raw_request_is_write_once(tmp_path: Path) -> None:
    adapter, _ = make_adapter(tmp_path, qa.MockTransport())
    adapter.predict(snapshot())
    adapter.predict(snapshot())
    assert len(list((tmp_path / "raw" / "requests").iterdir())) == 1
    assert len(attempts_log(tmp_path)) == 2
    (path,) = (tmp_path / "raw" / "requests").iterdir()
    path.write_text("tampered", encoding="utf-8")
    with pytest.raises(RuntimeError, match="integrity"):
        adapter.predict(snapshot())


# -- DIRECT_RANKING mode ----------------------------------------------------------------------


def test_direct_ranking_keeps_emitted_order_and_ordinal_scores(tmp_path: Path) -> None:
    emitted = [SUBJECTS[i] for i in (5, 0, 7, 2, 1, 6, 3, 4)]
    transport = qa.MockTransport([content_reply(ranking_content(emitted))])
    adapter, _ = make_adapter(tmp_path, transport, output_mode="DIRECT_RANKING")
    rec = adapter.predict(snapshot())
    assert rec.status == "OK" and rec.score_semantics == "ORDINAL"
    assert rec.ordered_subject_ids == tuple(emitted)
    assert rec.risk_by_subject is None
    assert rec.raw_scores == {s: -float(i) for i, s in enumerate(emitted)}
    payload = transport.requests[0]
    schema = payload["response_format"]["json_schema"]
    assert schema["name"] == "subject_error_risk_ranking"
    assert schema["schema"]["properties"]["ordered_subject_ids"]["items"]["enum"] == list(SUBJECTS)
    assert "ordered_subject_ids" in payload["messages"][0]["content"]
    assert payload["messages"][1]["content"].endswith(
        "Return the ordered_subject_ids JSON object now."
    )


def test_direct_ranking_mock_default_reply_is_valid(tmp_path: Path) -> None:
    transport = qa.MockTransport(default=lv.deterministic_mock_reply_v2)
    adapter, _ = make_adapter(tmp_path, transport, output_mode="DIRECT_RANKING")
    rec = adapter.predict(snapshot())
    assert rec.status == "OK" and sorted(rec.ordered_subject_ids) == sorted(SUBJECTS)


_S = list(SUBJECTS)


@pytest.mark.parametrize(
    ("content", "reason"),
    [
        (json.dumps({"ordered_subject_ids": _S[:-1]}), "MISSING_SUBJECTS"),
        (json.dumps({"ordered_subject_ids": [*_S[:-1], _S[0]]}), "DUPLICATE_SUBJECT"),
        (json.dumps({"ordered_subject_ids": [*_S, _S[0]]}), "DUPLICATE_SUBJECT"),
        (json.dumps({"ordered_subject_ids": [*_S[:-1], "x.unknown"]}), "UNKNOWN_SUBJECT"),
        (json.dumps({"ordered_subject_ids": _S, "note": "x"}), "TOP_LEVEL_SHAPE"),
        (json.dumps({"ordered_subject_ids": [*_S[:-1], 3]}), "ITEM_NOT_STRING"),
        (json.dumps({"ordered_subject_ids": {"a": 1}}), "RANKING_NOT_ARRAY"),
        (json.dumps([_S]), "TOP_LEVEL_SHAPE"),
        ("Here: " + json.dumps({"ordered_subject_ids": _S}), "NOT_JSON"),
        (json.dumps({"ordered_subject_ids": _S}) + " done", "NOT_JSON"),
        ("```json\n" + json.dumps({"ordered_subject_ids": _S}) + "\n```", "NOT_JSON"),
        (
            f'{{"ordered_subject_ids": {json.dumps(_S)}, "ordered_subject_ids": {json.dumps(_S)}}}',
            "DUPLICATE_KEY",
        ),
    ],
)
def test_parse_ranking_is_strict(content: str, reason: str) -> None:
    with pytest.raises(lv.OutputInvalid) as err:
        lv.parse_ranking(content, SUBJECTS)
    assert str(err.value.args[0]).startswith(reason)


def test_invalid_ranking_exhausts_attempts(tmp_path: Path) -> None:
    bad = content_reply(json.dumps({"ordered_subject_ids": _S[:-1]}))
    transport = qa.MockTransport([bad, bad, bad])
    adapter, ledger = make_adapter(tmp_path, transport, output_mode="DIRECT_RANKING")
    rec = adapter.predict(snapshot())
    assert rec.status == "INVALID_OUTPUT" and rec.ordered_subject_ids == ()
    assert rec.raw_scores is None and len(ledger.reserved) == 3
    assert [ln["validation"] for ln in attempts_log(tmp_path)] == ["INVALID:MISSING_SUBJECTS"] * 3


def test_invalid_output_without_retry_is_terminal(tmp_path: Path) -> None:
    bad = content_reply("{}")
    transport = qa.MockTransport([bad])
    adapter, _ = make_adapter(
        tmp_path, transport, output_mode="DIRECT_RANKING", retry_on_invalid_output=False
    )
    assert adapter.predict(snapshot()).status == "INVALID_OUTPUT"
    assert len(transport.requests) == 1


# -- presentation diagnostics -------------------------------------------------------------------


def test_opaque_codes_hide_ids_and_map_back(tmp_path: Path) -> None:
    emitted_real = [SUBJECTS[i] for i in (3, 1, 0, 2, 7, 6, 5, 4)]
    cfg = lv.LlmAdapterConfig(subject_presentation="opaque_codes", output_mode="DIRECT_RANKING")
    prepared = lv.build_request(cfg, snapshot(), GLOSSARY)
    codes = [prepared.presentation.to_presented[s] for s in emitted_real]
    transport = qa.MockTransport([content_reply(ranking_content(codes))])
    adapter, _ = make_adapter(
        tmp_path, transport, subject_presentation="opaque_codes", output_mode="DIRECT_RANKING"
    )
    rec = adapter.predict(snapshot())
    assert rec.status == "OK" and rec.ordered_subject_ids == tuple(emitted_real)
    text = canonical_json(transport.requests[0])
    assert all(s not in text for s in SUBJECTS)
    assert set(glossary_of(transport.requests[0])) == set(codes)
    real_codes = history_of(transport.requests[0])["subject_codes"]
    assert set(real_codes.values()) == set(codes)


def test_opaque_codes_probability_mode_maps_back(tmp_path: Path) -> None:
    adapter, _ = make_adapter(tmp_path, qa.MockTransport(), subject_presentation="opaque_codes")
    rec = adapter.predict(snapshot())
    assert rec.status == "OK" and rec.risk_by_subject is not None
    assert set(rec.risk_by_subject) == set(SUBJECTS)


def _decode_lp1(history: Mapping[str, Any]) -> list[list[Any]]:
    codes = history["subject_codes"]
    return [
        [lesson["d"], x[0], codes[x[1]], x[2], x[3], sorted(codes[c] for c in x[4])]
        for lesson in history["lessons"]
        for x in lesson["x"]
    ]


def _decode_calendar(history: Mapping[str, Any]) -> list[list[Any]]:
    codes = history["subject_codes"]
    return [
        [
            lesson["lesson_index"],
            ev["timestamp_seconds"],
            codes[ev["target"]],
            ev["outcome"],
            sorted(codes[c] for c in ev["secondary_tags"]),
        ]
        for lesson in history["lessons"]
        for ev in lesson["events"]
    ]


@pytest.mark.parametrize(
    ("serialization", "decode"), [("lp1", _decode_lp1), ("calendar-v2", _decode_calendar)]
)
def test_input_order_permutation_is_presentation_only(serialization: str, decode: Any) -> None:
    snap = snapshot()
    neutral = lv.LlmAdapterConfig(history_serialization=serialization)  # type: ignore[arg-type]
    permuted = replace(neutral, input_order_seed=7)
    a = lv.build_request(neutral, snap, GLOSSARY)
    b = lv.build_request(permuted, snap, GLOSSARY)
    assert a.presentation.presented_eligible == SUBJECTS
    order = b.presentation.presented_eligible
    assert sorted(order) == list(SUBJECTS) and list(order) != list(SUBJECTS)
    enum = b.payload["response_format"]["json_schema"]["schema"]["properties"]["predictions"]
    assert enum["items"]["properties"]["subject_id"]["enum"] == list(order)
    assert list(glossary_of(b.payload)) == list(order)
    hist = history_of(b.payload)
    assert [hist["subject_codes"][f"S{i:02d}"] for i in range(1, 9)] == list(order)
    assert decode(history_of(a.payload)) == decode(hist)
    assert b.payload["messages"][0] == a.payload["messages"][0]
    assert lv.build_request(permuted, snap, GLOSSARY).payload == b.payload


def test_permuted_prediction_maps_back(tmp_path: Path) -> None:
    adapter, _ = make_adapter(tmp_path, qa.MockTransport(), input_order_seed=11)
    rec = adapter.predict(snapshot())
    assert rec.status == "OK" and set(rec.ordered_subject_ids) == set(SUBJECTS)


def test_presentation_fixtures_apply_to_config(tmp_path: Path) -> None:
    for fixture in (fx.permute_input_order(), fx.opaque_relabel()):
        cfg = replace(lv.LlmAdapterConfig(output_mode="DIRECT_RANKING"), **fixture.presentation)
        transport = qa.MockTransport(default=lv.deterministic_mock_reply_v2)
        adapter = lv.LlmAdapterV2(
            transport=transport,
            ledger=FakeLedger(),
            raw_dir=tmp_path / fixture.fixture_id.replace(":", "_"),
            config=cfg,
            glossary=glossary_provider,
        )
        rec = adapter.predict(fixture.snapshot)
        assert rec.status == "OK" and sorted(rec.ordered_subject_ids) == sorted(SUBJECTS)


# -- cost estimate ------------------------------------------------------------------------------


def test_estimate_call_cost(tmp_path: Path) -> None:
    adapter, ledger = make_adapter(tmp_path, qa.MockTransport())
    est = adapter.estimate_call_cost(snapshot())
    cfg = adapter.config
    assert est.worst_case_usd == pytest.approx(cfg.worst_case_usd(est.prompt_tokens_upper))
    assert est.worst_case_all_attempts_usd == pytest.approx(est.worst_case_usd * 3)
    assert 0 < est.expected_usd < est.worst_case_usd
    assert est.prompt_tokens_heuristic <= est.prompt_tokens_upper
    assert est.within_context_budget and not ledger.calls
    ranking = lv.estimate_call_cost(
        replace(cfg, output_mode="DIRECT_RANKING"), snapshot(), GLOSSARY
    )
    assert ranking.expected_completion_tokens < est.expected_completion_tokens
