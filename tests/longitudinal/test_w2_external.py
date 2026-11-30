"""W2: file-based frontier-model simulator protocol, prompt and strict response validation."""

from __future__ import annotations

import dataclasses
import json
from pathlib import Path
from typing import Any

import pytest

from buildarticle.longitudinal.contracts import LessonSimulationRequest, sha256_text
from buildarticle.longitudinal.simulator.external import (
    ExternalFileSimulator,
    SimulatorResponseError,
    request_filename,
    response_filename,
)
from buildarticle.longitudinal.simulator.lesson import (
    SimulatorRequestError,
    prepare_lesson,
    trace_from_state,
)
from buildarticle.longitudinal.simulator.mock import MockCorrector
from buildarticle.longitudinal.simulator.profiles import (
    DEFAULT_PROFILES_PATH,
    load_profiles,
    parse_profiles,
)
from buildarticle.longitudinal.simulator.prompt import (
    PROMPT_VERSION,
    prompt_sha256,
    render_prompt_document,
)
from buildarticle.longitudinal.simulator.state import initial_state
from buildarticle.longitudinal.simulator.synthetic import SyntheticBank, synthetic_plans

REPO = DEFAULT_PROFILES_PATH.parents[2]
PROFILES = load_profiles()
BANK = SyntheticBank()


def _request(profile_id: str = "D", profiles: Any = PROFILES) -> LessonSimulationRequest:
    tid = f"lp1-{profile_id}-r1"
    plan = synthetic_plans(BANK, tid, 5, 1)[0]
    state = initial_state(
        profiles.profile(profile_id),
        trajectory_id=tid,
        seed=5,
        subject_ids=BANK.eligible_subjects(),
        profile_fingerprint=profiles.fingerprint,
    ).to_mapping()
    return LessonSimulationRequest(
        trajectory_id=tid,
        profile_id=profile_id,
        day=1,
        plan=plan,
        items=tuple(BANK.item(s.exercise_id) for s in plan.slots),
        private_state=state,
        own_history=(),
    )


def _valid_response(req: LessonSimulationRequest, wrong: bool = False) -> dict[str, Any]:
    items = {it.exercise_id: it for it in req.items}
    return {
        "responses": [
            {
                "position": s.position,
                "exercise_id": s.exercise_id,
                "response_text": "nada disso" if wrong else items[s.exercise_id].reference_answer,
            }
            for s in req.plan.slots
        ]
    }


def _write(path: Path, doc: Any) -> Path:
    path.write_bytes(json.dumps(doc, ensure_ascii=False).encode("utf-8"))
    return path


def test_v2_external_requires_bound_attempt_manifest(tmp_path: Path) -> None:
    req = _request()
    state = dict(req.private_state)
    state["attribution_version"] = "target-only-v2"
    req = dataclasses.replace(req, private_state=state)
    sim = ExternalFileSimulator(PROFILES, MockCorrector(), attribution_version="target-only-v2")
    sim.write_request(req, tmp_path)
    response = _write(tmp_path / response_filename(req.day), _valid_response(req))
    with pytest.raises(SimulatorResponseError, match="manifest"):
        sim.read_response(response, req)
    core = json.loads((tmp_path / request_filename(req.day)).read_text(encoding="utf-8"))
    attempt = {
        "number": 1,
        "provider": "mock",
        "model": "mock",
        "request_id": "mock-1",
        "started_at": "2026-01-01T00:00:00+00:00",
        "status": "accepted",
        "response_sha256": sha256_text(response.read_text(encoding="utf-8")),
        "input_tokens": None,
        "output_tokens": None,
        "cost_usd": None,
    }
    _write(
        tmp_path / "d01_attempts.json",
        {
            "version": "lp-simulator-attempts-v2",
            "request_sha256": core["request_core_sha256"],
            "complete": True,
            "attempts": [attempt],
        },
    )
    result = sim.read_response(response, req)
    assert result.provenance["attempt_manifest_sha256"]


def test_managed_v2_simulator_uses_guarded_mock_transport(tmp_path: Path) -> None:
    from buildarticle.longitudinal.contracts import UsageRecord
    from buildarticle.longitudinal.ledger_v2 import SQLiteBudgetLedger, read_budget_summary
    from buildarticle.longitudinal.simulator.guarded_transport_v2 import TransportResponse
    from buildarticle.longitudinal.simulator.managed_transport_v2 import ManagedTransportSimulator

    req = _request()
    state = dict(req.private_state)
    state["attribution_version"] = "target-only-v2"
    req = dataclasses.replace(req, private_state=state)
    ledger = SQLiteBudgetLedger(tmp_path / "ledger.sqlite", {"SIMULATOR": 1.0}, global_cap_usd=1.0)

    def transport(_: str) -> TransportResponse:
        assert ledger.remaining_usd("SIMULATOR") == pytest.approx(0.7)
        return TransportResponse(
            json.dumps(_valid_response(req)),
            UsageRecord(
                component="SIMULATOR", category="SHARED", requests=1, cost_usd_observed=0.1
            ),
        )

    managed = ManagedTransportSimulator(
        ExternalFileSimulator(PROFILES, MockCorrector(), attribution_version="target-only-v2"),
        ledger,
        tmp_path / "sessions",
        transport,
        provider="mock",
        model="mock",
        reservation_usd=0.3,
    )
    result = managed.simulate(req)
    assert len(result.responses) == len(req.plan.slots)
    assert result.provenance["attempt_manifest_sha256"]
    assert read_budget_summary(ledger.path)["global_committed_usd"] == pytest.approx(0.1)
    with pytest.raises(FileExistsError):
        managed.simulate(req)


def test_managed_v2_schema_rejection_is_not_another_call(tmp_path: Path) -> None:
    import sqlite3

    from buildarticle.longitudinal.contracts import UsageRecord
    from buildarticle.longitudinal.ledger_v2 import SQLiteBudgetLedger
    from buildarticle.longitudinal.simulator.guarded_transport_v2 import TransportResponse
    from buildarticle.longitudinal.simulator.managed_transport_v2 import ManagedTransportSimulator

    req = _request()
    req = dataclasses.replace(
        req, private_state={**req.private_state, "attribution_version": "target-only-v2"}
    )
    ledger = SQLiteBudgetLedger(tmp_path / "budget.sqlite", {"SIMULATOR": 1.0}, global_cap_usd=1.0)
    calls = []

    def invalid(prompt: str) -> TransportResponse:
        calls.append(prompt)
        return TransportResponse(
            "{}", UsageRecord(component="SIMULATOR", category="SHARED", requests=1)
        )

    managed = ManagedTransportSimulator(
        ExternalFileSimulator(PROFILES, MockCorrector(), attribution_version="target-only-v2"),
        ledger,
        tmp_path / "sessions",
        invalid,
        provider="mock",
        model="mock",
        reservation_usd=0.3,
    )
    with pytest.raises(SimulatorResponseError):
        managed.simulate(req)
    assert len(calls) == 1
    with sqlite3.connect(ledger.path) as db:
        events = [row[0] for row in db.execute("SELECT kind FROM events ORDER BY id")]
    assert events == [
        "reserve",
        "simulator_started",
        "settle",
        "simulator_transport_succeeded",
        "simulator_schema_rejected",
    ]


def test_request_file_content_is_blind_and_deterministic(tmp_path: Path) -> None:
    sim = ExternalFileSimulator(PROFILES, MockCorrector())
    req = _request()
    p1 = sim.write_request(req, tmp_path / "a")
    p2 = sim.write_request(req, tmp_path / "a")
    assert p1.name == request_filename(1) == "d01_request.json"
    assert p1.read_bytes() == p2.read_bytes()
    doc = json.loads(p1.read_bytes().decode("utf-8"))
    assert doc["prompt_version"] == PROMPT_VERSION
    assert doc["prompt_sha256"] == prompt_sha256("DESCRIPTOR") == sha256_text(doc["system_prompt"])
    assert doc["response_path"].endswith(response_filename(1))
    blind_text = (doc["system_prompt"] + doc["lesson_instruction"]).lower()
    for banned in (
        "jev",
        "qwen",
        "predict",
        "rank",
        "risk",
        "logistic",
        "snapshot",
        "metric",
        "probab",
        "p_correct",
        "half_life",
        "floor",
        "seed",
        "profile",
        "lp1-",
        "regular learner",
        "forgetting",
    ):
        assert banned not in blind_text, banned
    assert "trajectory_id" not in doc and "lesson_id" not in doc
    # every item carries exactly one reference translation and a qualitative descriptor only
    exercises = json.loads(
        doc["lesson_instruction"].split("EXERCISES (JSON)\n", 1)[1].rsplit("\n\n", 1)[0]
    )
    assert [e["position"] for e in exercises] == [s.position for s in req.plan.slots]
    for e in exercises:
        assert set(e) == {
            "position",
            "exercise_id",
            "english_prompt",
            "reference_translation",
            "focus",
            "mastery",
        }
        assert e["mastery"] in {"solid", "partial", "fragile", "mostly-forgotten"}


def test_intended_outcome_mode_exposes_only_the_binary_target(tmp_path: Path) -> None:
    raw = json.loads(DEFAULT_PROFILES_PATH.read_bytes().decode("utf-8"))
    raw["shared"]["steering_mode"] = "INTENDED_OUTCOME"
    profiles = parse_profiles(raw)
    sim = ExternalFileSimulator(profiles, MockCorrector())
    req = _request(profiles=profiles)
    doc = json.loads(sim.write_request(req, tmp_path).read_bytes().decode("utf-8"))
    assert doc["prompt_sha256"] == prompt_sha256("INTENDED_OUTCOME")
    plans = prepare_lesson(profiles, req)
    for plan in plans:
        expected = "CORRECT" if plan.intended_correct else "ERROR"
        assert f'"intended_outcome": "{expected}"' in doc["lesson_instruction"]


def test_read_valid_response_corrects_and_updates(tmp_path: Path) -> None:
    sim = ExternalFileSimulator(PROFILES, MockCorrector())
    req = _request()
    sim.write_request(req, tmp_path)
    resp = _write(tmp_path / response_filename(1), _valid_response(req))
    result = sim.read_response(resp, req)
    assert [r.position for r in result.responses] == [s.position for s in req.plan.slots]
    assert all(r.duration_s > 0 for r in result.responses)
    trace = trace_from_state(result.private_state_after)
    assert all(t.outcome_status == "CORRECT" for t in trace)
    prov = result.provenance
    assert prov["response_sha256"] == sha256_text(resp.read_bytes().decode("utf-8"))
    assert prov["request_file_sha256"] is not None
    assert prov["duration_kind"] == "SIMULATED" and prov["simulator"] == "EXTERNAL_FILE"
    assert result.private_state_after["day_completed"] == 1
    assert result.usage.component == "SIMULATOR" and result.usage.requests == 1
    # wrong answers are allowed and lower mastery relative to correct ones
    (tmp_path / "w").mkdir()
    wrong = sim.read_response(_write(tmp_path / "w" / "x.json", _valid_response(req, True)), req)
    assert all(t.y == 1 for t in trace_from_state(wrong.private_state_after))
    subj = req.plan.slots[0].target_subject
    assert (
        wrong.private_state_after["subjects"][subj]["mastery"]
        < result.private_state_after["subjects"][subj]["mastery"]
    )
    # durations do not depend on the answers
    assert [r.duration_s for r in wrong.responses] == [r.duration_s for r in result.responses]


def _mutations(req: LessonSimulationRequest) -> list[Any]:
    good = _valid_response(req)
    out: list[Any] = []
    d = json.loads(json.dumps(good))
    d["extra"] = 1
    out.append(d)
    d = json.loads(json.dumps(good))
    d["responses"][0]["confidence"] = 0.9
    out.append(d)
    d = json.loads(json.dumps(good))
    d["responses"].pop()
    out.append(d)
    d = json.loads(json.dumps(good))
    d["responses"].reverse()
    out.append(d)
    d = json.loads(json.dumps(good))
    d["responses"][1]["exercise_id"] = "other"
    out.append(d)
    d = json.loads(json.dumps(good))
    d["responses"][0]["response_text"] = "   "
    out.append(d)
    d = json.loads(json.dumps(good))
    d["responses"][0]["response_text"] = 7
    out.append(d)
    d = json.loads(json.dumps(good))
    d["responses"][0]["position"] = True
    out.append(d)
    d = json.loads(json.dumps(good))
    d["responses"][0]["response_text"] = "a\nb"
    out.append(d)
    d = json.loads(json.dumps(good))
    d["responses"].append(d["responses"][0])
    out.append(d)
    out.append([good])
    out.append("```json\n" + json.dumps(good) + "\n```")
    out.append(json.dumps(good)[:-5])
    first = json.dumps(good["responses"][0])
    out.append('{"responses":[' + first[:-1] + ',"position":0}' + "]}")
    return out


def test_malformed_responses_are_rejected(tmp_path: Path) -> None:
    sim = ExternalFileSimulator(PROFILES, MockCorrector())
    req = _request()
    for i, bad in enumerate(_mutations(req)):
        path = tmp_path / f"bad{i}.json"
        if isinstance(bad, str):
            path.write_bytes(bad.encode("utf-8"))
        else:
            _write(path, bad)
        with pytest.raises(SimulatorResponseError):
            sim.read_response(path, req)
    bom = tmp_path / "bom.json"
    bom.write_bytes(b"\xef\xbb\xbf" + json.dumps(_valid_response(req)).encode("utf-8"))
    with pytest.raises(SimulatorResponseError):
        sim.read_response(bom, req)


def test_request_file_mismatch_is_detected(tmp_path: Path) -> None:
    sim = ExternalFileSimulator(PROFILES, MockCorrector())
    req = _request("D")
    other = _request("A")
    sim.write_request(other, tmp_path)
    resp = _write(tmp_path / response_filename(1), _valid_response(req))
    with pytest.raises(SimulatorResponseError):
        sim.read_response(resp, req)


def test_inconsistent_requests_are_refused() -> None:
    req = _request()
    with pytest.raises(SimulatorRequestError):
        prepare_lesson(PROFILES, dataclasses.replace(req, day=2))
    with pytest.raises(SimulatorRequestError):
        prepare_lesson(PROFILES, dataclasses.replace(req, profile_id="A"))
    with pytest.raises(SimulatorRequestError):
        prepare_lesson(PROFILES, dataclasses.replace(req, items=req.items[:-1]))


def test_prompt_document_in_sync() -> None:
    path = REPO / "configs" / "longitudinal" / "simulator_prompt_v1.md"
    assert path.read_bytes().decode("utf-8") == render_prompt_document()


def test_subagent_definition() -> None:
    text = (REPO / ".claude" / "agents" / "lp-student-simulator.md").read_text(encoding="utf-8")
    head = text.split("---")[1]
    assert "name: lp-student-simulator" in head
    assert "tools: Read, Write" in head
    assert "model: haiku" in head
