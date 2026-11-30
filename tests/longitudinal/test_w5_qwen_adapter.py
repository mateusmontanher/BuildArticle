"""W5 - Qwen/OpenRouter adapter tests (mock transport only; no network, no spend)."""

from __future__ import annotations

import json
import math
import sys
from collections.abc import Mapping
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

from buildarticle.longitudinal.adapters import qwen_adapter as qa
from buildarticle.longitudinal.contracts import (
    BudgetExceeded,
    Component,
    HistoricalEvent,
    HistorySnapshot,
    PredictorAdapter,
    UsageRecord,
    lesson_start_seconds,
    order_by_risk,
    serialize_history,
)

SUBJECTS = ("syn.alpha", "syn.beta", "syn.gamma")
SECRET_EXERCISE = "EXSECRET0000000000000000000000000000000000000000000000000000beef"
GLOSSARY = {s: f"Synthetic glossary entry for {s}." for s in SUBJECTS}


class FakeLedger:
    def __init__(self, limit_usd: float = 1.0) -> None:
        self.limit = limit_usd
        self.reserved: dict[str, float] = {}
        self.settled: dict[str, UsageRecord] = {}
        self.released: list[str] = []
        self.calls: list[tuple[str, str]] = []

    def reserve(self, component: Component, usd: float, *, key: str) -> None:
        self.calls.append(("reserve", key))
        open_total = sum(v for k, v in self.reserved.items() if k not in self.settled)
        if open_total + usd > self.limit:
            raise BudgetExceeded(f"{usd} > remaining")
        assert key not in self.reserved
        self.reserved[key] = usd

    def settle(self, key: str, usage: UsageRecord) -> None:
        self.calls.append(("settle", key))
        assert key in self.reserved and key not in self.settled
        self.settled[key] = usage

    def release(self, key: str) -> None:
        self.released.append(key)

    def remaining_usd(self, component: Component) -> float:
        return self.limit - sum(self.reserved.values())


def make_snapshot(as_of_day: int = 3) -> HistorySnapshot:
    events = []
    for day in range(1, as_of_day):
        for pos, (subj, status) in enumerate(
            [("syn.alpha", "INCORRECT"), ("syn.beta", "CORRECT"), ("syn.gamma", "NOT_ASSESSABLE")]
        ):
            y = {"CORRECT": 0, "INCORRECT": 1, "NOT_ASSESSABLE": None}[status]
            events.append(
                HistoricalEvent(
                    event_id=f"lp1-A-r1/d{day:02d}/p{pos:02d}",
                    trajectory_id="lp1-A-r1",
                    lesson_id=f"lp1-A-r1/d{day:02d}",
                    day=day,
                    position=pos,
                    t_seconds=lesson_start_seconds(day) + 60 * pos,
                    target_subject=subj,
                    all_tags=tuple(sorted({subj, "syn.beta"})),
                    exercise_id=SECRET_EXERCISE,
                    y=y,
                    outcome_status=status,  # type: ignore[arg-type]
                    duration_s=12.5,
                )
            )
    return HistorySnapshot(
        trajectory_id="lp1-A-r1",
        as_of_day=as_of_day,
        prediction_t_seconds=lesson_start_seconds(as_of_day),
        eligible_subject_ids=SUBJECTS,
        events=tuple(events),
    )


def glossary_provider(snapshot: HistorySnapshot) -> Mapping[str, str]:
    return GLOSSARY


def content(preds: Mapping[str, float]) -> str:
    return json.dumps(
        {"predictions": [{"subject_id": s, "error_probability": p} for s, p in preds.items()]}
    )


GOOD = {"syn.alpha": 0.8, "syn.beta": 0.2, "syn.gamma": 0.5}


def ok_response(text: str | None = None, **kw: Any) -> qa.TransportResponse:
    return qa.TransportResponse(200, qa.openrouter_body(text or content(GOOD), **kw))


def make_adapter(
    tmp_path: Path,
    transport: qa.Transport,
    ledger: FakeLedger | None = None,
    config: qa.QwenInferenceConfig | None = None,
    glossary: qa.GlossaryProvider = glossary_provider,
) -> tuple[qa.QwenAdapter, FakeLedger, list[float]]:
    sleeps: list[float] = []
    led = ledger or FakeLedger()
    adapter = qa.QwenAdapter(
        transport=transport,
        ledger=led,
        config=config,
        glossary=glossary,
        raw_dir=tmp_path / "raw" / "QWEN",
        sleep=sleeps.append,
    )
    return adapter, led, sleeps


# -- happy path ---------------------------------------------------------------------------


def test_protocol_conformance_and_ok_record(tmp_path: Path) -> None:
    transport = qa.MockTransport([ok_response(cost=0.0002, reasoning_tokens=0, cached_tokens=5)])
    adapter, ledger, _ = make_adapter(tmp_path, transport)
    typed: PredictorAdapter = adapter  # static protocol conformance (mypy)
    assert typed.model_key == "QWEN"
    snap = make_snapshot()
    rec = adapter.predict(snap)
    assert rec.status == "OK"
    assert rec.model_key == "QWEN" and rec.model_id == "qwen/qwen3.5-9b"
    assert rec.score_semantics == "PROBABILITY"
    assert rec.risk_by_subject == GOOD and rec.raw_scores == GOOD
    assert rec.ordered_subject_ids == order_by_risk(GOOD) == ("syn.alpha", "syn.gamma", "syn.beta")
    assert rec.snapshot_id == snap.snapshot_id
    assert rec.usage.requests == 1 and rec.usage.retries == 0
    assert rec.usage.input_tokens == 1000 and rec.usage.output_tokens == 200
    assert rec.usage.cached_tokens == 5 and rec.usage.reasoning_tokens == 0
    assert rec.usage.cost_usd_observed == pytest.approx(0.0002)
    assert rec.adapter_config_fingerprint == adapter.config_fingerprint()
    assert len(rec.raw_response_sha256) == 1
    raw_dir = tmp_path / "raw" / "QWEN"
    assert (raw_dir / f"{rec.raw_response_sha256[0]}.json").exists()
    assert (raw_dir / "attempts.jsonl").read_text(encoding="utf-8").count("\n") == 1
    assert len(list((raw_dir / "requests").iterdir())) == 1
    assert [c[0] for c in ledger.calls] == ["reserve", "settle"]


def test_payload_contract_and_no_forbidden_fields(tmp_path: Path) -> None:
    transport = qa.MockTransport()
    adapter, _, _ = make_adapter(tmp_path, transport)
    snap = make_snapshot()
    rec = adapter.predict(snap)
    assert rec.status == "OK"
    payload = transport.requests[0]
    user = payload["messages"][1]["content"]
    assert serialize_history(snap) in user  # verbatim, information parity with Jev
    for text in GLOSSARY.values():
        assert text in user
    assert payload["model"] == "qwen/qwen3.5-9b"
    assert payload["temperature"] == 0 and payload["top_p"] == 1 and payload["seed"] == 1
    assert payload["reasoning"] == {"effort": "none"}
    assert payload["stream"] is False
    provider = payload["provider"]
    assert provider["order"] == ["deepinfra/bf16"] and provider["allow_fallbacks"] is False
    assert provider["require_parameters"] is True and provider["data_collection"] == "deny"
    rf = payload["response_format"]
    assert rf["type"] == "json_schema" and rf["json_schema"]["strict"] is True
    schema = rf["json_schema"]["schema"]
    item = schema["properties"]["predictions"]["items"]
    assert schema["additionalProperties"] is False and item["additionalProperties"] is False
    assert item["properties"]["subject_id"]["enum"] == list(SUBJECTS)
    dumped = json.dumps(payload)
    for forbidden in (
        SECRET_EXERCISE,
        "exercise_id",
        "private_state",
        "reference_answer",
        "accepted_answers",
        "profile_id",
        "event_id",
        "outcome_status",
    ):
        assert forbidden not in dumped
    assert set(payload) == {
        "model",
        "messages",
        "temperature",
        "top_p",
        "seed",
        "max_tokens",
        "reasoning",
        "response_format",
        "provider",
        "stream",
    }


def test_deterministic_mock_is_reproducible(tmp_path: Path) -> None:
    snap = make_snapshot()
    a, _, _ = make_adapter(tmp_path / "a", qa.MockTransport())
    b, _, _ = make_adapter(tmp_path / "b", qa.MockTransport())
    ra, rb = a.predict(snap), b.predict(snap)
    assert ra.status == rb.status == "OK"
    assert ra.risk_by_subject == rb.risk_by_subject
    assert ra.raw_response_sha256 == rb.raw_response_sha256


# -- output validation --------------------------------------------------------------------


@pytest.mark.parametrize(
    ("text", "reason"),
    [
        ("not json", "NOT_JSON"),
        ("```json\n" + content(GOOD) + "\n```", "NOT_JSON"),
        ('{"predictions": [], "note": "x"}', "TOP_LEVEL_SHAPE"),
        ('{"predictions": {}}', "PREDICTIONS_NOT_ARRAY"),
        (content({"syn.alpha": 0.1, "syn.beta": 0.2}), "MISSING_SUBJECTS"),
        (content({**GOOD, "syn.delta": 0.3}), "UNKNOWN_SUBJECT"),
        (
            json.dumps(
                {
                    "predictions": [
                        {"subject_id": "syn.alpha", "error_probability": 0.1},
                        {"subject_id": "syn.alpha", "error_probability": 0.2},
                        {"subject_id": "syn.beta", "error_probability": 0.2},
                        {"subject_id": "syn.gamma", "error_probability": 0.2},
                    ]
                }
            ),
            "DUPLICATE_SUBJECT",
        ),
        (content({**GOOD, "syn.beta": 1.5}), "PROBABILITY_OUT_OF_RANGE"),
        (content({**GOOD, "syn.beta": -0.01}), "PROBABILITY_OUT_OF_RANGE"),
        (content(GOOD).replace("0.2", "NaN"), "NON_FINITE_LITERAL"),
        (content(GOOD).replace("0.2", "Infinity"), "NON_FINITE_LITERAL"),
        (content(GOOD).replace("0.2", "1e999"), "PROBABILITY_NOT_FINITE"),
        (content(GOOD).replace("0.2", "true"), "PROBABILITY_NOT_NUMBER"),
        (content(GOOD).replace("0.2", '"0.2"'), "PROBABILITY_NOT_NUMBER"),
        (
            json.dumps(
                {
                    "predictions": [
                        {"subject_id": s, "error_probability": 0.1, "why": "x"} for s in SUBJECTS
                    ]
                }
            ),
            "ITEM_SHAPE",
        ),
    ],
)
def test_parse_predictions_rejects(text: str, reason: str) -> None:
    with pytest.raises(qa.OutputInvalid) as err:
        qa.parse_predictions(text, SUBJECTS)
    assert str(err.value.args[0]).startswith(reason)


def test_parse_predictions_accepts_integers_and_bounds() -> None:
    preds = qa.parse_predictions(
        content({"syn.alpha": 1, "syn.beta": 0, "syn.gamma": 0.5}), SUBJECTS
    )
    assert preds == {"syn.alpha": 1.0, "syn.beta": 0.0, "syn.gamma": 0.5}
    assert all(math.isfinite(v) for v in preds.values())


def test_malformed_output_retries_then_invalid(tmp_path: Path) -> None:
    transport = qa.MockTransport([ok_response("garbage")] * 3, default=None)
    adapter, ledger, sleeps = make_adapter(tmp_path, transport)
    rec = adapter.predict(make_snapshot())
    assert rec.status == "INVALID_OUTPUT"
    assert rec.ordered_subject_ids == () and rec.risk_by_subject is None
    assert rec.usage.requests == 3 and rec.usage.retries == 2
    assert len(transport.requests) == 3
    assert transport.requests[0] == transport.requests[2]  # identical retry, no repair prompt
    assert len(ledger.reserved) == len(ledger.settled) == 3
    assert sleeps == [2.0, 4.0]
    assert rec.failure_detail is not None and "INVALID:NOT_JSON" in rec.failure_detail


def test_invalid_then_valid_recovers(tmp_path: Path) -> None:
    dup = json.dumps({"predictions": [{"subject_id": "syn.alpha", "error_probability": 0.1}] * 3})
    transport = qa.MockTransport([ok_response(dup), ok_response()])
    adapter, ledger, _ = make_adapter(tmp_path, transport)
    rec = adapter.predict(make_snapshot())
    assert rec.status == "OK" and rec.usage.retries == 1 and rec.usage.requests == 2
    assert len(rec.raw_response_sha256) == 2
    assert rec.usage.cost_usd_observed == pytest.approx(2 * 0.00013)


def test_no_retry_on_invalid_when_disabled(tmp_path: Path) -> None:
    cfg = replace(qa.QwenInferenceConfig(), retry_on_invalid_output=False)
    transport = qa.MockTransport([ok_response(content({**GOOD, "syn.beta": 2.0}))])
    adapter, _, _ = make_adapter(tmp_path, transport, config=cfg)
    rec = adapter.predict(make_snapshot())
    assert rec.status == "INVALID_OUTPUT" and rec.usage.requests == 1
    assert adapter.config_fingerprint() != qa.QwenInferenceConfig().fingerprint()


def test_truncation_is_terminal_invalid(tmp_path: Path) -> None:
    transport = qa.MockTransport([ok_response('{"predictions": [', finish_reason="length")])
    adapter, _, _ = make_adapter(tmp_path, transport)
    rec = adapter.predict(make_snapshot())
    assert rec.status == "INVALID_OUTPUT" and rec.usage.requests == 1
    assert rec.failure_detail is not None and "TRUNCATED_MAX_TOKENS" in rec.failure_detail


# -- transport failures and retries -------------------------------------------------------


def test_retryable_http_honours_retry_after(tmp_path: Path) -> None:
    err = qa.TransportResponse(429, b'{"error":{"code":429,"message":"rl"}}', {"Retry-After": "7"})
    transport = qa.MockTransport([err, ok_response()])
    adapter, ledger, sleeps = make_adapter(tmp_path, transport)
    rec = adapter.predict(make_snapshot())
    assert rec.status == "OK" and rec.usage.retries == 1
    assert sleeps == [7.0]
    first = ledger.settled[next(iter(ledger.settled))]
    assert first.cost_usd_observed is None and first.cost_usd_estimated is not None
    assert first.cost_basis.startswith("NO_USAGE_REPORTED")


def test_error_body_with_200_and_empty_choices_are_retried(tmp_path: Path) -> None:
    transport = qa.MockTransport(
        [
            qa.TransportResponse(200, b'{"error":{"code":502,"message":"upstream"}}'),
            qa.TransportResponse(200, b'{"choices":[]}'),
            ok_response(),
        ]
    )
    adapter, _, _ = make_adapter(tmp_path, transport)
    rec = adapter.predict(make_snapshot())
    assert rec.status == "OK" and rec.usage.retries == 2


def test_network_errors_exhaust_to_failed(tmp_path: Path) -> None:
    transport = qa.MockTransport([qa.TransportError("boom")] * 3, default=None)
    adapter, ledger, _ = make_adapter(tmp_path, transport)
    rec = adapter.predict(make_snapshot())
    assert rec.status == "FAILED" and rec.usage.requests == 3
    assert rec.raw_response_sha256 == ()
    assert all(u.cost_basis.startswith("UNKNOWN_CHARGE") for u in ledger.settled.values())
    reserved = next(iter(ledger.reserved.values()))
    assert rec.usage.cost_usd_estimated == pytest.approx(3 * reserved)


@pytest.mark.parametrize(
    ("status", "expected"),
    [(401, "NOT_AUTHORIZED"), (403, "NOT_AUTHORIZED"), (402, "BUDGET_EXCEEDED"), (400, "FAILED")],
)
def test_terminal_http_statuses(tmp_path: Path, status: int, expected: str) -> None:
    transport = qa.MockTransport([qa.TransportResponse(status, b'{"error":{}}')])
    adapter, _, sleeps = make_adapter(tmp_path, transport)
    rec = adapter.predict(make_snapshot())
    assert rec.status == expected and rec.usage.requests == 1 and sleeps == []


def test_provider_mismatch_is_failed(tmp_path: Path) -> None:
    transport = qa.MockTransport([ok_response(provider="SiliconFlow")])
    adapter, _, _ = make_adapter(tmp_path, transport)
    rec = adapter.predict(make_snapshot())
    assert rec.status == "FAILED" and "PROVIDER_MISMATCH" in (rec.failure_detail or "")


def test_reasoning_tokens_despite_disabled_are_logged(tmp_path: Path) -> None:
    transport = qa.MockTransport([ok_response(reasoning_tokens=12)])
    adapter, _, _ = make_adapter(tmp_path, transport)
    rec = adapter.predict(make_snapshot())
    assert rec.status == "OK" and rec.usage.reasoning_tokens == 12
    log = (tmp_path / "raw" / "QWEN" / "attempts.jsonl").read_text(encoding="utf-8")
    assert "REASONING_TOKENS_DESPITE_DISABLED=12" in log


# -- guards: budget, context, authorization, glossary -------------------------------------


def test_budget_refusal_sends_nothing(tmp_path: Path) -> None:
    transport = qa.MockTransport()
    adapter, ledger, _ = make_adapter(tmp_path, transport, ledger=FakeLedger(limit_usd=0.0))
    rec = adapter.predict(make_snapshot())
    assert rec.status == "BUDGET_EXCEEDED"
    assert transport.requests == [] and ledger.settled == {}
    assert rec.usage.requests == 0


def test_budget_refusal_mid_retry(tmp_path: Path) -> None:
    cfg = qa.QwenInferenceConfig()
    snap = make_snapshot()
    probe, _, _ = make_adapter(tmp_path / "probe", qa.MockTransport())
    upper = qa.prompt_tokens_upper(probe.build_payload(snap), cfg.per_message_overhead_tokens)
    one = cfg.worst_case_usd(upper)
    transport = qa.MockTransport([ok_response("bad")] * 3, default=None)
    ledger = FakeLedger(limit_usd=one * 1.5)

    # settled reservations stop counting, so make the fake ledger cumulative for this test
    def reserve(component: Component, usd: float, *, key: str) -> None:
        if sum(ledger.reserved.values()) + usd > ledger.limit:
            raise BudgetExceeded("cumulative")
        ledger.reserved[key] = usd

    ledger.reserve = reserve  # type: ignore[method-assign]
    adapter, _, _ = make_adapter(tmp_path, transport, ledger=ledger)
    rec = adapter.predict(snap)
    assert rec.status == "BUDGET_EXCEEDED" and rec.usage.requests == 1
    assert "previous: INVALID:NOT_JSON" in (rec.failure_detail or "")


def test_context_exceeded_before_any_call(tmp_path: Path) -> None:
    cfg = replace(qa.QwenInferenceConfig(), context_budget_tokens=500)
    transport = qa.MockTransport()
    adapter, ledger, _ = make_adapter(tmp_path, transport, config=cfg)
    rec = adapter.predict(make_snapshot())
    assert rec.status == "CONTEXT_EXCEEDED"
    assert transport.requests == [] and ledger.reserved == {}


def test_reported_prompt_tokens_over_budget_is_context_exceeded(tmp_path: Path) -> None:
    cfg = replace(qa.QwenInferenceConfig(), context_budget_tokens=20_000)
    transport = qa.MockTransport([ok_response(prompt_tokens=25_000)])
    adapter, _, _ = make_adapter(tmp_path, transport, config=cfg)
    rec = adapter.predict(make_snapshot())
    assert rec.status == "CONTEXT_EXCEEDED" and rec.usage.input_tokens == 25_000


def test_transport_not_ready_is_not_authorized(tmp_path: Path) -> None:
    transport = qa.MockTransport(ready_reason="MISSING_CREDENTIALS")
    adapter, ledger, _ = make_adapter(tmp_path, transport)
    rec = adapter.predict(make_snapshot())
    assert rec.status == "NOT_AUTHORIZED" and ledger.calls == [] and transport.requests == []


def test_http_transport_refuses_without_authorization_or_key() -> None:
    assert "NOT_AUTHORIZED" in (qa.OpenRouterHttpTransport(environ={}).ready() or "")
    no_key = qa.OpenRouterHttpTransport(live_calls_authorized=True, environ={})
    assert "MISSING_CREDENTIALS" in (no_key.ready() or "")
    with pytest.raises(qa.TransportError):
        no_key.post({}, timeout_s=1.0)
    keyed = qa.OpenRouterHttpTransport(
        live_calls_authorized=True, environ={qa.API_KEY_ENV: "sk-test"}
    )
    assert keyed.ready() is None


def test_glossary_unavailable_or_incomplete_fails_without_call(tmp_path: Path) -> None:
    def broken(snapshot: HistorySnapshot) -> Mapping[str, str]:
        raise qa.GlossaryUnavailable("not yet")

    def raising(snapshot: HistorySnapshot) -> Mapping[str, str]:
        raise KeyError("unknown subject")

    def partial(snapshot: HistorySnapshot) -> Mapping[str, str]:
        return {"syn.alpha": "x"}

    for provider in (broken, raising, partial):
        transport = qa.MockTransport()
        adapter, ledger, _ = make_adapter(tmp_path, transport, glossary=provider)
        rec = adapter.predict(make_snapshot())
        assert rec.status == "FAILED" and "GLOSSARY_UNAVAILABLE" in (rec.failure_detail or "")
        assert transport.requests == [] and ledger.calls == []


def test_default_glossary_provider_requires_w4(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setitem(sys.modules, "buildarticle.longitudinal.adapters.jev_adapter", None)
    with pytest.raises(qa.GlossaryUnavailable):
        qa.default_glossary_provider(make_snapshot())


def test_default_glossary_matches_jev_history_glossary() -> None:
    """Information parity: Qwen sends exactly the glossary Jev receives (eligible + co-tags)."""
    jev = pytest.importorskip("buildarticle.longitudinal.adapters.jev_adapter")
    try:
        ids = sorted(jev.subject_glossary(["tense_aspect.present_simple"]))
    except Exception as exc:  # taxonomy not available in this checkout
        pytest.skip(f"shared taxonomy unavailable: {exc!r}")
    real = ("tense_aspect.past_simple", "tense_aspect.present_simple")
    event = HistoricalEvent(
        event_id="lp1-A-r1/d01/p00",
        trajectory_id="lp1-A-r1",
        lesson_id="lp1-A-r1/d01",
        day=1,
        position=0,
        t_seconds=lesson_start_seconds(1),
        target_subject=real[0],
        all_tags=("tense_aspect.past_simple", "tense_aspect.present_perfect"),
        exercise_id=SECRET_EXERCISE,
        y=1,
        outcome_status="INCORRECT",
        duration_s=10.0,
    )
    snap = HistorySnapshot(
        trajectory_id="lp1-A-r1",
        as_of_day=2,
        prediction_t_seconds=lesson_start_seconds(2),
        eligible_subject_ids=real,
        events=(event,),
    )
    ours = qa.default_glossary_provider(snap)
    assert ids == ["tense_aspect.present_simple"]
    assert dict(ours) == jev.history_glossary(snap)
    assert "tense_aspect.present_perfect" in ours  # co-tag included, as for Jev
    payload = qa.build_request_payload(qa.QwenInferenceConfig(), snap, ours)
    assert payload["response_format"]["json_schema"]["schema"]["properties"]["predictions"][
        "items"
    ]["properties"]["subject_id"]["enum"] == list(real)


# -- config and estimates -----------------------------------------------------------------


def test_config_fingerprint_is_stable_and_sensitive() -> None:
    base = qa.QwenInferenceConfig()
    assert base.fingerprint() == qa.QwenInferenceConfig().fingerprint()
    for change in (
        {"seed": 2},
        {"max_tokens": 1024},
        {"reasoning_effort": "low"},
        {"provider_order": ("parasail/bf16",)},
        {"system_prompt": "x"},
    ):
        assert replace(base, **change).fingerprint() != base.fingerprint()
    assert base.model_version == "qwen/qwen3.5-9b-20260310@deepinfra/bf16"
    with pytest.raises(ValueError):
        replace(base, max_attempts=0)


def test_token_measures() -> None:
    assert qa.upper_bound_tokens("aé1") == 4
    assert qa.heuristic_tokens("123abc") == 3 + 1


def test_pilot_cost_estimate_growth_and_context() -> None:
    est = qa.estimate_pilot_cost()
    per_day = est["per_day"]
    assert len(per_day) == 50 and per_day[0]["events"] == 0 and per_day[-1]["events"] == 392
    uppers = [d["prompt_tokens_upper"] for d in per_day]
    assert uppers == sorted(uppers)
    assert all(d["prompt_tokens_heuristic"] <= d["prompt_tokens_upper"] for d in per_day)
    e400 = est["events_400"]
    assert e400["prompt_tokens_upper"] < e400["context_budget_tokens"]
    totals = est["totals"]
    assert 0 < totals["cost_central_pinned_usd"] < totals["cost_upper_ceiling_usd"]
    assert totals["cost_upper_ceiling_x_retry_usd"] == pytest.approx(
        3 * totals["cost_upper_ceiling_usd"]
    )
    assert est["assumptions"]["calls"] == 100


def test_synthetic_snapshot_is_valid_and_deterministic() -> None:
    a = qa.synthetic_snapshot(40)
    b = qa.synthetic_snapshot(40)
    assert a.snapshot_id == b.snapshot_id and a.as_of_day == 6 and len(a.events) == 40
    assert len(a.eligible_subject_ids) == 21
