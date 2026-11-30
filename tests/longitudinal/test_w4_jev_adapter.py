"""W4 Jev adapter tests (mock transport only; no network, no spend)."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any

import pytest

from buildarticle.longitudinal.adapters import jev_adapter as jv
from buildarticle.longitudinal.contracts import (
    BudgetExceeded,
    Component,
    HistorySnapshot,
    PredictionRecord,
    UsageRecord,
    order_by_risk,
    serialize_history,
)

SUBJECTS = jv.default_subject_ids(21)


@dataclass
class FakeLedger:
    budget_usd: float = 1.0
    reserved: dict[str, float] = field(default_factory=dict)
    settled: dict[str, UsageRecord] = field(default_factory=dict)
    released: list[str] = field(default_factory=list)
    log: list[str] = field(default_factory=list)

    def reserve(self, component: Component, usd: float, *, key: str) -> None:
        assert component == "JEV"
        assert key not in self.reserved
        if self.spent() + usd > self.budget_usd:
            raise BudgetExceeded(f"{key} needs {usd}")
        self.reserved[key] = usd
        self.log.append("reserve:" + key)

    def settle(self, key: str, usage: UsageRecord) -> None:
        assert key in self.reserved and key not in self.settled
        self.settled[key] = usage
        self.log.append("settle:" + key)

    def release(self, key: str) -> None:
        self.reserved.pop(key)
        self.released.append(key)

    def remaining_usd(self, component: Component) -> float:
        return self.budget_usd - self.spent()

    def spent(self) -> float:
        total = 0.0
        for key, usd in self.reserved.items():
            settled = self.settled.get(key)
            total += usd if settled is None else (settled.cost_usd_estimated or 0.0)
        return total


class Clock:
    def __init__(self) -> None:
        self.t = 0.0

    def __call__(self) -> float:
        self.t += 0.125
        return self.t


def snap(n_events: int = 40, subjects: tuple[str, ...] = SUBJECTS) -> HistorySnapshot:
    return jv.synthetic_snapshot(n_events, subjects)


def adapter(
    transport: Any = None, ledger: FakeLedger | None = None, **cfg: Any
) -> tuple[jv.JevAdapter, Any, FakeLedger]:
    t = transport or jv.MockJevTransport()
    led = ledger or FakeLedger()
    return jv.JevAdapter(t, led, jv.JevConfig(**cfg), clock=Clock()), t, led


# ------------------------------------------------------------------------------- payload


FORBIDDEN_KEYS = {
    "exercise_id",
    "prompt",
    "response",
    "response_text",
    "reference_answer",
    "accepted_answers",
    "private_state",
    "profile_id",
    "schedule",
    "slots",
    "sampled_subjects",
    "alpha",
    "e_star",
    "v",
    "t_feature",
    "risk_by_subject",
    "raw_scores",
    "ordered_subject_ids",
    "probability",
    "QWEN",
    "P",
}


def _keys(value: Any) -> set[str]:
    if isinstance(value, dict):
        out = set(value)
        for v in value.values():
            out |= _keys(v)
        return out
    if isinstance(value, list):
        return set().union(*(_keys(v) for v in value)) if value else set()
    return set()


def test_payload_contains_only_shared_history_glossary_and_questions() -> None:
    s = snap(40)
    glossary = jv.history_glossary(s)
    [(subjects, body)] = jv.build_requests(s, jv.JevConfig(), glossary)
    request = json.loads(body)
    assert set(request) == {"model", "state", "questions"}
    assert set(request["state"]) == {"history", "subject_glossary"}
    # information parity with Qwen: the exact shared serialization is embedded verbatim
    assert serialize_history(s).encode("utf-8") in body
    assert request["state"]["history"] == json.loads(serialize_history(s))
    assert not (_keys(request["state"]) & FORBIDDEN_KEYS)
    text = body.decode("utf-8")
    for e in s.events:
        assert e.exercise_id not in text
    assert "private" not in text.lower()
    assert subjects == SUBJECTS
    assert set(request["questions"]) == {jv.question_id(x) for x in SUBJECTS}
    for sid in SUBJECTS:
        q = request["questions"][jv.question_id(sid)]
        assert q["type"] == "noul"
        assert sid in q["instructions"] and "incorrectly" in q["instructions"]
        assert "1 (error)" in q["criteria"]["true"]
        assert "0 (correct)" in q["criteria"]["false"]
    assert request["model"] == jv.PINNED_MODEL


def test_payload_never_contains_competitor_or_simulator_fields_even_if_present_elsewhere() -> None:
    s = snap(16)
    body = jv.build_requests(s, jv.JevConfig(), jv.history_glossary(s))[0][1]
    lowered = body.decode("utf-8").lower()
    for word in ("qwen", "logistic", "e_star", "alpha", "profile_id", "simulator", "schedule"):
        assert word not in lowered


def test_per_subject_mode_builds_one_request_per_subject() -> None:
    s = snap(8)
    reqs = jv.build_requests(s, jv.JevConfig(batching="PER_SUBJECT"), jv.history_glossary(s))
    assert [g for g, _ in reqs] == [(x,) for x in SUBJECTS]
    assert all(len(json.loads(b)["questions"]) == 1 for _, b in reqs)


# ------------------------------------------------------------------------------ glossary


def test_glossary_known_unknown_and_sha_guard(tmp_path: Path) -> None:
    g = jv.subject_glossary(["tense_aspect.present_simple", "determiners.articles"])
    assert list(g) == ["determiners.articles", "tense_aspect.present_simple"]
    assert g["tense_aspect.present_simple"].startswith("Simple present: ")
    with pytest.raises(KeyError):
        jv.subject_glossary(["not.a_subject"])
    fake = tmp_path / "tax.json"
    fake.write_text('{"domains": []}', encoding="utf-8")
    with pytest.raises(ValueError, match="sha256"):
        jv.subject_glossary(["determiners.articles"], taxonomy_path=fake)


# ------------------------------------------------------------------------------- success


def test_ok_ordinal_default_keeps_raw_scores_only() -> None:
    a, t, led = adapter()
    s = snap(80)
    r = a.predict(s)
    assert r.status == "OK" and r.score_semantics == "ORDINAL"
    assert r.risk_by_subject is None
    assert r.raw_scores is not None and set(r.raw_scores) == set(SUBJECTS)
    assert r.ordered_subject_ids == order_by_risk(r.raw_scores)
    assert sorted(r.ordered_subject_ids) == sorted(s.eligible_subject_ids)
    assert len(t.calls) == 1
    assert r.usage.requests == 1 and r.usage.primitive_evaluations == 21
    assert r.usage.input_tokens and r.usage.input_tokens > 0
    assert r.usage.cost_usd_observed is None
    assert r.usage.cost_usd_estimated == pytest.approx(r.usage.input_tokens * 42e-9)
    assert "MOCK" in r.usage.cost_basis
    assert len(r.raw_response_sha256) == 1
    assert r.adapter_config_fingerprint == a.config_fingerprint()
    assert len(led.log) == 2
    assert led.log[0].startswith(f"reserve:JEV/{s.snapshot_id}/00/c")
    assert led.log[0].endswith("/a0")
    assert led.log[1] == "settle:" + led.log[0].split(":", 1)[1]


def test_probability_semantics_flag() -> None:
    a, _, _ = adapter(score_semantics="PROBABILITY")
    r = a.predict(snap(80))
    assert r.status == "OK" and r.risk_by_subject == r.raw_scores


def test_ranking_direction_higher_error_belief_ranks_first() -> None:
    s = snap(120)
    a, _, _ = adapter()
    r = a.predict(s)
    rates = {}
    for sid in SUBJECTS:
        ys = [e.y for e in s.events if e.target_subject == sid and e.y is not None]
        rates[sid] = (sum(ys) + 1) / (len(ys) + 2)
    top = max(rates, key=lambda k: (rates[k], [-ord(c) for c in k]))
    assert r.ordered_subject_ids[0] == top
    assert r.raw_scores is not None
    values = [r.raw_scores[x] for x in r.ordered_subject_ids]
    assert values == sorted(values, reverse=True)


def test_ties_break_by_ascending_subject_id_on_empty_history() -> None:
    a, _, _ = adapter()
    r = a.predict(snap(0))
    assert r.status == "OK" and r.ordered_subject_ids == SUBJECTS


def test_deterministic_records() -> None:
    s = snap(64)
    r1 = adapter()[0].predict(s)
    r2 = adapter()[0].predict(s)
    assert r1 == r2


def test_per_subject_equivalent_to_single_request_with_mock() -> None:
    s = snap(64)
    single = adapter()[0].predict(s)
    a, t, led = adapter(batching="PER_SUBJECT")
    per = a.predict(s)
    assert per.raw_scores == single.raw_scores
    assert per.ordered_subject_ids == single.ordered_subject_ids
    assert len(t.calls) == 21 and per.usage.requests == 21
    assert len(led.settled) == 21


def test_raw_responses_preserved_sha_addressed(tmp_path: Path) -> None:
    a, _, _ = adapter(raw_dir=str(tmp_path / "raw" / "JEV"))
    r = a.predict(snap(24))
    (sha,) = r.raw_response_sha256
    path = tmp_path / "raw" / "JEV" / "responses" / f"{sha}.json"
    assert hashlib.sha256(path.read_bytes()).hexdigest() == sha
    assert len(list((tmp_path / "raw" / "JEV" / "requests").iterdir())) == 1


# ------------------------------------------------------------------------------ failures


@pytest.mark.parametrize(
    ("fault", "status"),
    [
        ("http_500", "FAILED"),
        ("http_429", "FAILED"),
        ("network", "FAILED"),
        ("http_401", "NOT_AUTHORIZED"),
        ("http_402", "BUDGET_EXCEEDED"),
        ("http_413", "CONTEXT_EXCEEDED"),
        ("invalid_json", "INVALID_OUTPUT"),
        ("missing_answer", "INVALID_OUTPUT"),
        ("extra_answer", "INVALID_OUTPUT"),
        ("duplicate_answer", "INVALID_OUTPUT"),
        ("nan", "INVALID_OUTPUT"),
        ("out_of_range", "INVALID_OUTPUT"),
        ("bool_value", "INVALID_OUTPUT"),
        ("wrong_type", "INVALID_OUTPUT"),
        ("wrong_model", "INVALID_OUTPUT"),
        ("missing_usage", "INVALID_OUTPUT"),
    ],
)
def test_failure_statuses_are_explicit(fault: jv.MockFault, status: str) -> None:
    a, _, led = adapter(jv.MockJevTransport(faults=[fault]))
    r = a.predict(snap(24))
    assert isinstance(r, PredictionRecord)
    assert r.status == status
    assert r.ordered_subject_ids == () and r.risk_by_subject is None
    assert r.failure_detail
    assert len(led.reserved) == len(led.settled) == 1  # every reservation settled
    assert r.usage.requests == 1


def test_network_failure_keeps_full_reservation() -> None:
    a, _, led = adapter(jv.MockJevTransport(faults=["network"]))
    r = a.predict(snap(24))
    (key,) = led.settled
    assert led.settled[key].cost_usd_estimated == pytest.approx(led.reserved[key])
    assert "full reservation" in r.usage.cost_basis
    assert r.raw_response_sha256 == ()


def test_retry_only_when_configured() -> None:
    a, t, led = adapter(jv.MockJevTransport(faults=["http_500"]), max_retries=1)
    r = a.predict(snap(24))
    assert r.status == "OK" and r.usage.retries == 1 and r.usage.requests == 2
    assert len(t.calls) == 2 and len(led.settled) == 2
    a2, t2, _ = adapter(jv.MockJevTransport(faults=["http_400"]), max_retries=3)
    assert a2.predict(snap(24)).status == "FAILED" and len(t2.calls) == 1


def test_budget_refusal_sends_nothing() -> None:
    a, t, led = adapter(ledger=FakeLedger(budget_usd=0.0))
    r = a.predict(snap(24))
    assert r.status == "BUDGET_EXCEEDED" and t.calls == [] and led.settled == {}
    assert r.usage.requests == 0


def test_budget_exhausted_mid_per_subject_run() -> None:
    s = snap(24)
    body = jv.build_requests(s, jv.JevConfig(batching="PER_SUBJECT"), jv.history_glossary(s))[0][1]
    budget = jv.reserve_usd(body, jv.JevConfig()) * 2.5
    a, t, led = adapter(ledger=FakeLedger(budget_usd=budget), batching="PER_SUBJECT")
    r = a.predict(s)
    assert r.status == "BUDGET_EXCEEDED" and r.ordered_subject_ids == ()
    assert len(t.calls) == len(led.settled) >= 2


def test_paid_transport_requires_authorization_and_is_never_called() -> None:
    led = FakeLedger()
    a = jv.JevAdapter(jv.HttpJevTransport(), led, jv.JevConfig())
    r = a.predict(snap(8))
    assert r.status == "NOT_AUTHORIZED" and led.log == []


def test_missing_api_key_is_not_authorized(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("JEV_API_KEY", raising=False)
    led = FakeLedger()
    a = jv.JevAdapter(jv.HttpJevTransport(), led, jv.JevConfig(authorization_ref="test"))
    r = a.predict(snap(8))  # raises PermissionError inside send before any network access
    assert r.status == "NOT_AUTHORIZED" and led.released and led.settled == {}


def test_context_exceeded_before_any_request() -> None:
    a, t, led = adapter(context_tokens_per_question=500)
    r = a.predict(snap(200))
    assert r.status == "CONTEXT_EXCEEDED" and t.calls == [] and led.log == []


def test_model_change_halts_adapter() -> None:
    a, t, _ = adapter(jv.MockJevTransport(), accepted_reply_models=("jev-1.14.0", "jev-latest"))
    assert a.predict(snap(8)).status == "OK"
    t.reply_model = "jev-latest"
    r = a.predict(snap(16))
    assert r.status == "INVALID_OUTPUT" and "model_mismatch" in (r.failure_detail or "")
    r3 = a.predict(snap(24))
    assert r3.status == "NOT_AUTHORIZED" and (r3.failure_detail or "").startswith("halted")


def test_reservation_overrun_halts_next_request() -> None:
    a, _, _ = adapter(jv.MockJevTransport(tokens_per_byte=2.0))
    assert a.predict(snap(8)).status == "OK"
    assert a.predict(snap(16)).status == "NOT_AUTHORIZED"


def test_config_validation_and_fingerprint() -> None:
    with pytest.raises(ValueError):
        jv.JevConfig(score_semantics="NONE")
    with pytest.raises(ValueError):
        jv.JevConfig(reserve_tokens_per_byte=0.5)
    base = jv.JevConfig()
    assert base.fingerprint() == replace(base, raw_dir="x", authorization_ref="y").fingerprint()
    assert base.fingerprint() != replace(base, score_semantics="PROBABILITY").fingerprint()


# --------------------------------------------------------------------------------- cost


def test_cost_estimate_shape() -> None:
    est = jv.estimate_pilot_cost(n_days=5)
    single = est["SINGLE_REQUEST"]
    assert single["requests"] == 10 and est["PER_SUBJECT"]["requests"] == 210
    assert single["bytes_last_day"] > single["bytes_day1"]
    assert (
        est["synthetic_400_events"]["request_bytes"] > est["synthetic_400_events"]["history_bytes"]
    )
