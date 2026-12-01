"""T2.1 unit tests: response contract, leak guard, correct-once, retries and halt, ledger, spec.

Also checks that the FSE clock, the within-lesson offsets and the prompt are the frozen ones, and
that the FSE engine and driver contain no network or model-API code.
"""

from __future__ import annotations

import dataclasses
import json
import re
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from buildarticle.fse import contracts as fse
from buildarticle.fse.engine.clock import (
    ATTEMPT_GAP_S,
    lesson_timestamp_s,
    round_half_up,
    validate_elapsed_days,
    within_lesson_offsets,
)
from buildarticle.fse.engine.errors import FseIntegrityError, TrajectorySpecError
from buildarticle.fse.engine.guard import assert_blinded_request
from buildarticle.fse.engine.layout import TrajectoryLayout
from buildarticle.fse.engine.ledger import AttemptLedger
from buildarticle.fse.engine.plan import exposure_id, lesson_id_for
from buildarticle.fse.engine.request import PROMPT_FILE, prompt_file_sha256
from buildarticle.fse.engine.spec import make_trajectory_spec
from buildarticle.fse.engine.transport import MockRenderer, RenderPending
from buildarticle.fse.engine.validate import ResponseInvalid, parse_rendering
from buildarticle.fse.generation.t1_bridge import initial_state_mapping
from buildarticle.longitudinal import contracts as lp
from buildarticle.longitudinal import engine as frozen_engine
from buildarticle.longitudinal.correction import AcceptedAnswerCorrector
from buildarticle.longitudinal.simulator.external import ExternalFileSimulator
from buildarticle.longitudinal.simulator.prompt import system_prompt
from buildarticle.longitudinal.simulator.state import PrivateStateLeak
from tests.fse.test_t2_support import (
    REPO,
    CountingCorrector,
    daily_days,
    fixture_agenda,
    frozen_profiles,
    make_bank,
    make_engine,
)

EXPECTED = ((0, "e0"), (1, "e1"))


def _rendering(rows: list[dict[str, Any]]) -> str:
    return json.dumps({"responses": rows}, ensure_ascii=False)


VALID = _rendering(
    [
        {"position": 0, "exercise_id": "e0", "response_text": "resposta um"},
        {"position": 1, "exercise_id": "e1", "response_text": "resposta dois"},
    ]
)


def test_parser_accepts_the_exact_contract() -> None:
    rows = parse_rendering(VALID, EXPECTED)
    assert rows == ((0, "e0", "resposta um"), (1, "e1", "resposta dois"))


INVALID_RENDERINGS: dict[str, str] = {
    "code fence": "```json\n" + VALID + "\n```",
    "two objects": VALID + VALID,
    "byte-order mark": "﻿" + VALID,
    "replacement character": VALID.replace("um", "u�m"),
    "duplicate keys": '{"responses": [], "responses": []}',
    "extra top-level key": json.dumps({"responses": [], "note": "x"}),
    "wrong count": _rendering([{"position": 0, "exercise_id": "e0", "response_text": "a"}]),
    "wrong position": _rendering(
        [
            {"position": 1, "exercise_id": "e0", "response_text": "a"},
            {"position": 1, "exercise_id": "e1", "response_text": "b"},
        ]
    ),
    "wrong exercise": _rendering(
        [
            {"position": 0, "exercise_id": "x", "response_text": "a"},
            {"position": 1, "exercise_id": "e1", "response_text": "b"},
        ]
    ),
    "extra entry key": _rendering(
        [
            {"position": 0, "exercise_id": "e0", "response_text": "a", "y": 1},
            {"position": 1, "exercise_id": "e1", "response_text": "b"},
        ]
    ),
    "boolean position": _rendering(
        [
            {"position": True, "exercise_id": "e0", "response_text": "a"},
            {"position": 1, "exercise_id": "e1", "response_text": "b"},
        ]
    ),
    "empty answer": _rendering(
        [
            {"position": 0, "exercise_id": "e0", "response_text": "   "},
            {"position": 1, "exercise_id": "e1", "response_text": "b"},
        ]
    ),
    "answer too long": _rendering(
        [
            {"position": 0, "exercise_id": "e0", "response_text": "a" * 601},
            {"position": 1, "exercise_id": "e1", "response_text": "b"},
        ]
    ),
    "control character": _rendering(
        [
            {"position": 0, "exercise_id": "e0", "response_text": "a\nb"},
            {"position": 1, "exercise_id": "e1", "response_text": "b"},
        ]
    ),
    "NaN constant": '{"responses": [NaN]}',
    "outcome label leaked": _rendering(
        [
            {"position": 0, "exercise_id": "e0", "response_text": "INCORRECT"},
            {"position": 1, "exercise_id": "e1", "response_text": "b"},
        ]
    ),
    "intended field leaked": _rendering(
        [
            {"position": 0, "exercise_id": "e0", "response_text": "intended_outcome ERROR"},
            {"position": 1, "exercise_id": "e1", "response_text": "b"},
        ]
    ),
    "trailing text": VALID + " done",
}


@pytest.mark.parametrize("label", sorted(INVALID_RENDERINGS))
def test_parser_rejects_each_violation(label: str) -> None:
    with pytest.raises(ResponseInvalid):
        parse_rendering(INVALID_RENDERINGS[label], EXPECTED)


def test_parser_agrees_with_the_frozen_external_parser_on_valid_inputs() -> None:
    """Differential check: on inputs the frozen parser accepts, the FSE parser returns the same rows."""  # noqa: E501
    slots = [
        SimpleNamespace(position=0, exercise_id="e0"),
        SimpleNamespace(position=1, exercise_id="e1"),
    ]
    fake_request: Any = SimpleNamespace(plan=SimpleNamespace(slots=slots))
    accented = _rendering(
        [
            {"position": 0, "exercise_id": "e0", "response_text": "ö ç"},
            {"position": 1, "exercise_id": "e1", "response_text": "x y"},
        ]
    )
    for text in (VALID, accented):
        frozen_rows = ExternalFileSimulator.parse_response_text(text, fake_request)
        assert parse_rendering(text, EXPECTED) == frozen_rows
    # The frozen parser rejects the same malformed inputs (its leak rules are a subset).
    for label in ("code fence", "two objects", "duplicate keys", "wrong count", "trailing text"):
        with pytest.raises(ValueError):
            ExternalFileSimulator.parse_response_text(INVALID_RENDERINGS[label], fake_request)
        with pytest.raises(ResponseInvalid):
            parse_rendering(INVALID_RENDERINGS[label], EXPECTED)


def test_guard_accepts_a_real_request_and_rejects_each_leak(tmp_path: Path) -> None:
    profiles = frozen_profiles()
    bank = make_bank(tmp_path / "bank")
    agenda = fixture_agenda(bank, 3)
    engine, spec = make_engine(
        tmp_path / "run",
        bank,
        profiles,
        days=daily_days(3),
        agenda=agenda,
        bank_dir=tmp_path / "bank",
    )
    engine.advance(
        MockRenderer(bank, seed=spec.outcome_seed, trajectory_id=spec.trajectory_id), stop_after=1
    )
    layout = TrajectoryLayout(tmp_path / "run", spec.trajectory_id)
    request = json.loads(layout.request_path(1, 1).read_bytes().decode("utf-8"))
    forbidden = (spec.trajectory_id, str(spec.outcome_seed))
    assert_blinded_request(request, forbidden_values=forbidden)
    assert {e["intended_outcome"] for e in request["expected"]} <= {"CORRECT", "ERROR"}

    leaks: dict[str, dict[str, Any]] = {
        "private key": {**request, "p_correct": 0.5},
        "numeric value": {**request, "temperature": 0.5},
        "trajectory id in content": {**request, "note": spec.trajectory_id},
        "seed in content": {**request, "note": str(spec.outcome_seed)},
    }
    for document in leaks.values():
        with pytest.raises(FseIntegrityError):
            assert_blinded_request(document, forbidden_values=forbidden)
    with pytest.raises(PrivateStateLeak):  # the frozen guard: the full private marker
        assert_blinded_request(
            {**request, "note": "SIMULATOR_PRIVATE_NEVER_PUBLIC"}, forbidden_values=()
        )
    with pytest.raises(FseIntegrityError):  # the FSE token list: a bare private label
        assert_blinded_request({**request, "note": "SIMULATOR_PRIVATE"}, forbidden_values=())

    # A future lesson's exercise identifier must never be visible in the current request.
    future_exercise = spec.agenda[2].slots[0].exercise_id
    with pytest.raises(FseIntegrityError):
        assert_blinded_request(
            {**request, "note": future_exercise}, forbidden_values=(future_exercise,)
        )


def test_correction_runs_exactly_once_per_answer(tmp_path: Path) -> None:
    profiles = frozen_profiles()
    bank = make_bank(tmp_path / "bank")
    agenda = fixture_agenda(bank, 3)
    corrector = CountingCorrector()
    engine, spec = make_engine(
        tmp_path / "run",
        bank,
        profiles,
        days=daily_days(3),
        agenda=agenda,
        corrector=corrector,
        bank_dir=tmp_path / "bank",
    )
    engine.advance(MockRenderer(bank, seed=spec.outcome_seed, trajectory_id=spec.trajectory_id))
    assert corrector.calls == 3 * fse.OUTCOMES_PER_LESSON


class _Scripted:
    """Renders with the mock, but the text for each (attempt, lesson) is chosen by a function."""

    def __init__(self, inner: MockRenderer, choose: Any) -> None:
        self._inner = inner
        self._choose = choose

    def render(self, request: Any) -> str:
        override = self._choose(int(request["lesson_index"]), int(request["attempt"]))
        if override is not None:
            return override
        return self._inner.render(request)


def _ledger_lines(layout: TrajectoryLayout) -> bytes:
    return layout.ledger_path.read_bytes()


def test_three_invalid_renderings_halt_the_trajectory(tmp_path: Path) -> None:
    profiles = frozen_profiles()
    bank = make_bank(tmp_path / "bank")
    agenda = fixture_agenda(bank, 3)
    engine, spec = make_engine(
        tmp_path / "run",
        bank,
        profiles,
        days=daily_days(3),
        agenda=agenda,
        bank_dir=tmp_path / "bank",
    )
    always_invalid = _Scripted(
        MockRenderer(bank, seed=spec.outcome_seed, trajectory_id=spec.trajectory_id),
        lambda lesson, attempt: "not json",
    )
    step = engine.advance(always_invalid)
    assert step.status == "HALTED_FAILED_RENDER"
    assert step.attempt == 3 and step.lesson_index == 1
    assert engine.committed_lessons == 0
    layout = TrajectoryLayout(tmp_path / "run", spec.trajectory_id)
    events = [json.loads(line)["event"] for line in _ledger_lines(layout).decode().splitlines()]
    assert events.count("request_written") == 3
    assert events.count("response_rejected") == 3
    assert events.count("halted") == 1
    before = _ledger_lines(layout)
    assert engine.advance(always_invalid).status == "HALTED_FAILED_RENDER"
    assert _ledger_lines(layout) == before  # a halted trajectory does not change
    with pytest.raises(FseIntegrityError):
        engine.seal()


def test_a_retry_can_recover_and_is_recorded(tmp_path: Path) -> None:
    profiles = frozen_profiles()
    bank = make_bank(tmp_path / "bank")
    agenda = fixture_agenda(bank, 2)
    engine, spec = make_engine(
        tmp_path / "run",
        bank,
        profiles,
        days=daily_days(2),
        agenda=agenda,
        bank_dir=tmp_path / "bank",
    )
    flaky = _Scripted(
        MockRenderer(bank, seed=spec.outcome_seed, trajectory_id=spec.trajectory_id),
        lambda lesson, attempt: "{" if (lesson == 1 and attempt == 1) else None,
    )
    step = engine.advance(flaky, stop_after=1)
    assert step.status == "STOPPED" and engine.committed_lessons == 1
    record = json.loads(
        TrajectoryLayout(tmp_path / "run", spec.trajectory_id).lesson_path(1).read_text("utf-8")
    )
    assert record["attempt_count"] == 2
    assert {e["attempt_count"] for e in record["exposures"]} == {2}


def test_transport_failure_consumes_one_attempt_and_the_next_request_is_written(
    tmp_path: Path,
) -> None:
    profiles = frozen_profiles()
    bank = make_bank(tmp_path / "bank")
    agenda = fixture_agenda(bank, 1)
    engine, spec = make_engine(
        tmp_path / "run",
        bank,
        profiles,
        days=daily_days(1),
        agenda=agenda,
        bank_dir=tmp_path / "bank",
    )
    mock = MockRenderer(bank, seed=spec.outcome_seed, trajectory_id=spec.trajectory_id)

    class _NoFile:
        def render(self, request: Any) -> str:
            raise RenderPending("awaiting response")

    step = engine.advance(_NoFile())
    assert step.status == "WAITING" and step.attempt == 1
    engine.record_open_attempt_failure("operator: subagent produced no file")
    step = engine.advance(mock)
    assert step.status == "SEALED"
    layout = TrajectoryLayout(tmp_path / "run", spec.trajectory_id)
    assert layout.request_path(1, 2).exists()
    assert json.loads(layout.lesson_path(1).read_text("utf-8"))["attempt_count"] == 2


def test_ledger_tampering_is_detected(tmp_path: Path) -> None:
    profiles = frozen_profiles()
    bank = make_bank(tmp_path / "bank")
    agenda = fixture_agenda(bank, 2)
    engine, spec = make_engine(
        tmp_path / "run",
        bank,
        profiles,
        days=daily_days(2),
        agenda=agenda,
        bank_dir=tmp_path / "bank",
    )
    engine.advance(MockRenderer(bank, seed=spec.outcome_seed, trajectory_id=spec.trajectory_id))
    layout = TrajectoryLayout(tmp_path / "run", spec.trajectory_id)
    AttemptLedger(layout.ledger_path, spec.trajectory_id).rows()  # intact
    text = layout.ledger_path.read_text("utf-8")
    layout.ledger_path.write_text(text.replace('"lesson_index":1', '"lesson_index":2', 1), "utf-8")
    with pytest.raises(FseIntegrityError):
        AttemptLedger(layout.ledger_path, spec.trajectory_id).rows()


def test_advance_after_seal_changes_nothing(tmp_path: Path) -> None:
    profiles = frozen_profiles()
    bank = make_bank(tmp_path / "bank")
    agenda = fixture_agenda(bank, 2)
    engine, spec = make_engine(
        tmp_path / "run",
        bank,
        profiles,
        days=daily_days(2),
        agenda=agenda,
        bank_dir=tmp_path / "bank",
    )
    engine.advance(MockRenderer(bank, seed=spec.outcome_seed, trajectory_id=spec.trajectory_id))
    layout = TrajectoryLayout(tmp_path / "run", spec.trajectory_id)
    before = (_ledger_lines(layout), layout.seal_path.read_bytes())
    again = engine.advance(
        MockRenderer(bank, seed=spec.outcome_seed, trajectory_id=spec.trajectory_id)
    )
    assert again.status == "SEALED"
    assert (_ledger_lines(layout), layout.seal_path.read_bytes()) == before


def test_spec_validation_rejects_each_design_violation(tmp_path: Path) -> None:
    profiles = frozen_profiles()
    bank = make_bank(tmp_path / "bank")
    agenda = list(fixture_agenda(bank, 2))
    days = daily_days(2)
    initial = initial_state_mapping(
        profiles,
        profile_key="A",
        replica=1,
        calendar="daily",
        subjects=tuple(bank.eligible_subjects()),
    )
    base: dict[str, Any] = {
        "profile_key": "A",
        "calendar": "daily",
        "replica": 1,
        "profiles": profiles,
        "elapsed_days": days,
        "agenda": agenda,
        "bank": bank,
        "bank_dir": str(tmp_path / "bank"),
        "bank_fingerprint": bank.bank_fingerprint,
        "corrector_version": AcceptedAnswerCorrector().version,
        "initial_state": initial,
    }
    make_trajectory_spec(**base)  # the valid baseline is accepted
    stale = {**initial, "seed": initial["seed"] + 1}
    with pytest.raises(TrajectorySpecError):
        make_trajectory_spec(**{**base, "initial_state": stale})
    cases: dict[str, dict[str, Any]] = {
        "replica out of range": {"replica": 4},
        "wrong bank fingerprint": {"bank_fingerprint": "0" * 64},
        "d_1 not 1": {"elapsed_days": [2, 3]},
        "co-tag weight nonzero": {
            "profiles": dataclasses.replace(
                profiles, shared=dataclasses.replace(profiles.shared, co_tag_risk_weight=0.2)
            )
        },
        "lessons do not match days": {"elapsed_days": [1, 2, 3]},
        "agenda lesson with three subjects": {
            "agenda": [
                dataclasses.replace(agenda[0], slots=agenda[0].slots[:6]),
                agenda[1],
            ]
        },
    }
    for change in cases.values():
        with pytest.raises((TrajectorySpecError, ValueError)):
            make_trajectory_spec(**{**base, **change})


def test_calendar_validation_and_within_lesson_offsets() -> None:
    validate_elapsed_days([1, 3, 4], "irregular", 3)
    with pytest.raises(ValueError):
        validate_elapsed_days([1, 1, 2], "irregular", 3)
    with pytest.raises(ValueError):
        validate_elapsed_days([1, 2, 4], "daily", 3)
    with pytest.raises(ValueError):
        validate_elapsed_days([1, 800], "irregular", 2)
    offsets = within_lesson_offsets([2.0, 16.4, 300.0])
    assert offsets == (
        0,
        round_half_up(2.0) + ATTEMPT_GAP_S,
        round_half_up(2.0) + ATTEMPT_GAP_S + round_half_up(16.4) + ATTEMPT_GAP_S,
    )
    with pytest.raises(ValueError):
        within_lesson_offsets([3600.0] * 30)


def test_clock_and_offsets_match_the_frozen_engine() -> None:
    assert ATTEMPT_GAP_S == frozen_engine.ATTEMPT_GAP_S
    for day in range(1, fse.N_LESSONS + 1):
        assert lesson_timestamp_s(day) == lp.lesson_start_seconds(day)
    for value in (0.4, 0.5, 1.49, 2.5, 16.4, 300.0):
        assert round_half_up(value) == frozen_engine.round_half_up(value)


def test_initial_traits_are_keyed_by_replica_and_profile_not_by_calendar() -> None:
    profiles = frozen_profiles()
    subjects = tuple(f"subj-{i:02d}" for i in range(21))

    def state(calendar: str, replica: int) -> dict[str, Any]:
        return initial_state_mapping(
            profiles, profile_key="A", replica=replica, calendar=calendar, subjects=subjects
        )

    daily, irregular, other_replica = state("daily", 1), state("irregular", 1), state("daily", 2)
    assert daily["subjects"] == irregular["subjects"]  # same learners across calendars
    assert daily["subjects"] != other_replica["subjects"]
    assert daily["seed"] != irregular["seed"]  # outcome draws stay per trajectory
    assert daily["attribution_version"] == "target-only-v2"


def test_prompt_document_contains_the_frozen_system_prompt() -> None:
    text = PROMPT_FILE.read_text(encoding="utf-8")
    assert system_prompt("INTENDED_OUTCOME").rstrip("\n") in text
    assert len(prompt_file_sha256()) == 64
    assert PROMPT_FILE == REPO / "configs" / "longitudinal" / "simulator_prompt_v1.md"


def test_fse_engine_and_driver_contain_no_model_api_or_network_code() -> None:
    roots = [
        REPO / "src" / "buildarticle" / "fse" / "engine",
        REPO / "src" / "buildarticle" / "fse" / "generation",
        REPO / "scripts" / "fse_gen_step.py",
    ]
    banned = re.compile(
        r"^\s*(import|from)\s+(anthropic|openai|httpx|requests|socket|urllib\.request)\b",
        re.MULTILINE,
    )
    for root in roots:
        files = [root] if root.is_file() else sorted(root.rglob("*.py"))
        for path in files:
            assert not banned.search(path.read_text(encoding="utf-8")), path


def test_lesson_identifiers_extend_beyond_fifty_days() -> None:
    assert lp.lesson_id("A1-R1", 50) == "A1-R1/d50"
    with pytest.raises(ValueError):
        lp.lesson_id("A1-R1", 51)
    assert lesson_id_for("A1-R1", 51) == "A1-R1/L051"
    assert exposure_id(lesson_id_for("A1-R1", 200), 7) == "A1-R1/L200/p07"
