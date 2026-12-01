"""T2.4 round driver: requests, retries, halting, idempotency, CLI and T1 bridge.

The subagent is simulated in-process by writing the mock rendering to the response path that the
request names. No model API is called anywhere in these tests.
"""

from __future__ import annotations

import importlib.util
import json
import sys
import types
from pathlib import Path
from typing import Any

import pytest

from buildarticle.fse.engine.engine import TrajectoryEngine
from buildarticle.fse.engine.errors import FseIntegrityError
from buildarticle.fse.engine.layout import TrajectoryLayout, read_json_object
from buildarticle.fse.engine.transport import MockRenderer
from buildarticle.fse.generation.driver import _run_round_unchecked as run_round
from buildarticle.fse.generation.driver import manifest_path
from buildarticle.fse.generation.t1_bridge import (
    T1Unavailable,
    elapsed_days,
    init_trajectory_from_t1,
)
from buildarticle.longitudinal.staple import StapleExerciseBank
from tests.fse.test_t2_support import (
    REPO,
    daily_days,
    fixture_agenda,
    frozen_profiles,
    irregular_days,
    make_bank,
    make_engine,
)

PROFILES_V2 = REPO / "configs" / "longitudinal" / "profiles_v2.json"
SCRIPT = REPO / "scripts" / "fse_gen_step.py"


def _request(run_dir: Path, tid: str, lesson: int, attempt: int = 1) -> Path:
    suffix = "" if attempt == 1 else f"_a{attempt}"
    return run_dir / "generation" / tid / "requests" / f"d{lesson:03d}_request{suffix}.json"


def _response(run_dir: Path, tid: str, lesson: int, attempt: int = 1) -> Path:
    suffix = "" if attempt == 1 else f"_a{attempt}"
    return run_dir / "generation" / tid / "responses" / f"d{lesson:03d}_response{suffix}.json"


def _subagent_writes_mock_rendering(
    run_dir: Path, bank: StapleExerciseBank, tid: str, seed: int, lesson: int, attempt: int = 1
) -> None:
    document = read_json_object(_request(run_dir, tid, lesson, attempt))
    text = MockRenderer(bank, seed=seed, trajectory_id=tid).render(document)
    Path(document["response_path"]).write_text(text, encoding="utf-8")


def _subagent_writes_garbage(run_dir: Path, tid: str, lesson: int, attempt: int = 1) -> None:
    _response(run_dir, tid, lesson, attempt).write_text("not a json object", encoding="utf-8")


def _ledger(run_dir: Path, tid: str) -> bytes:
    return TrajectoryLayout(run_dir, tid).ledger_path.read_bytes()


def test_round_protocol_writes_requests_and_commits_after_responses(tmp_path: Path) -> None:
    profiles = frozen_profiles()
    bank = make_bank(tmp_path / "bank")
    run_dir = tmp_path / "fse-v1"
    agenda = fixture_agenda(bank, 3)
    daily, _ = make_engine(
        run_dir, bank, profiles, days=daily_days(3), agenda=agenda, bank_dir=tmp_path / "bank"
    )
    irregular, _ = make_engine(
        run_dir,
        bank,
        profiles,
        days=irregular_days(3),
        agenda=agenda,
        calendar="irregular",
        bank_dir=tmp_path / "bank",
    )
    seeds = {"A1-R1": daily.spec.outcome_seed, "A2-R1": irregular.spec.outcome_seed}
    ids = ["A1-R1", "A2-R1"]

    reports = run_round(run_dir, ids, 1, profiles=profiles)
    assert [r.status for r in reports] == ["WAITING", "WAITING"]
    manifest = read_json_object(manifest_path(run_dir))
    for tid in ids:
        request = read_json_object(_request(run_dir, tid, 1))
        assert request["prompt_file_sha256"] == manifest["prompt_file_sha256"]
        assert request["attempt"] == 1
        assert not _response(run_dir, tid, 1).exists()

    for tid in ids:
        _subagent_writes_mock_rendering(run_dir, bank, tid, seeds[tid], 1)
    reports = run_round(run_dir, ids, 1, profiles=profiles)
    assert [r.status for r in reports] == ["COMMITTED", "COMMITTED"]

    ledger_before = {tid: _ledger(run_dir, tid) for tid in ids}
    reports = run_round(run_dir, ids, 1, profiles=profiles)
    assert [r.status for r in reports] == ["ALREADY_COMMITTED", "ALREADY_COMMITTED"]
    assert {tid: _ledger(run_dir, tid) for tid in ids} == ledger_before  # idempotent

    # Round 2: the request is written by one call, the commit happens by the next call.
    assert [r.status for r in run_round(run_dir, ids, 2, profiles=profiles)] == ["WAITING"] * 2
    for tid in ids:
        _subagent_writes_mock_rendering(run_dir, bank, tid, seeds[tid], 2)
    assert [r.status for r in run_round(run_dir, ids, 2, profiles=profiles)] == ["COMMITTED"] * 2
    # Round 3 follows the same pattern and seals each trajectory after its last lesson.
    assert [r.status for r in run_round(run_dir, ids, 3, profiles=profiles)] == ["WAITING"] * 2
    for tid in ids:
        _subagent_writes_mock_rendering(run_dir, bank, tid, seeds[tid], 3)
    reports = run_round(run_dir, ids, 3, profiles=profiles)
    assert [r.status for r in reports] == ["SEALED", "SEALED"]
    assert TrajectoryLayout(run_dir, "A1-R1").seal_path.exists()


def test_invalid_response_is_retried_once_and_then_recovers(tmp_path: Path) -> None:
    profiles = frozen_profiles()
    bank = make_bank(tmp_path / "bank")
    run_dir = tmp_path / "fse-v1"
    engine, spec = make_engine(
        run_dir,
        bank,
        profiles,
        days=daily_days(2),
        agenda=fixture_agenda(bank, 2),
        bank_dir=tmp_path / "bank",
    )
    tid = spec.trajectory_id
    assert run_round(run_dir, [tid], 1, profiles=profiles)[0].status == "WAITING"
    _subagent_writes_garbage(run_dir, tid, 1, attempt=1)
    report = run_round(run_dir, [tid], 1, profiles=profiles)[0]
    assert report.status == "WAITING" and report.attempt == 2
    assert _request(run_dir, tid, 1, attempt=2).exists()
    _subagent_writes_mock_rendering(run_dir, bank, tid, spec.outcome_seed, 1, attempt=2)
    assert run_round(run_dir, [tid], 1, profiles=profiles)[0].status == "COMMITTED"
    reopened = TrajectoryEngine.open(TrajectoryLayout(run_dir, tid), profiles=profiles, bank=bank)
    assert reopened.committed_lessons == 1
    assert engine.committed_lessons == 0  # the engine object from creation holds no stale state


def test_out_of_order_round_is_refused_and_writes_nothing(tmp_path: Path) -> None:
    profiles = frozen_profiles()
    bank = make_bank(tmp_path / "bank")
    run_dir = tmp_path / "fse-v1"
    make_engine(
        run_dir,
        bank,
        profiles,
        days=daily_days(3),
        agenda=fixture_agenda(bank, 3),
        profile_key="D",
        bank_dir=tmp_path / "bank",
    )
    report = run_round(run_dir, ["D1-R1"], 3, profiles=profiles)[0]
    assert report.status == "OUT_OF_ORDER"
    assert not _request(run_dir, "D1-R1", 1).exists()


def test_transport_failure_is_retried_and_three_invalid_outputs_halt(tmp_path: Path) -> None:
    profiles = frozen_profiles()
    bank = make_bank(tmp_path / "bank")
    run_dir = tmp_path / "fse-v1"
    agenda = fixture_agenda(bank, 2)
    make_engine(
        run_dir,
        bank,
        profiles,
        days=daily_days(2),
        agenda=agenda,
        profile_key="D",
        bank_dir=tmp_path / "bank",
    )
    make_engine(
        run_dir,
        bank,
        profiles,
        days=irregular_days(2),
        agenda=agenda,
        profile_key="D",
        calendar="irregular",
        bank_dir=tmp_path / "bank",
    )
    run_round(run_dir, ["D1-R1", "D2-R1"], 1, profiles=profiles)
    reports = run_round(
        run_dir, ["D1-R1", "D2-R1"], 1, profiles=profiles, transport_failures=["D1-R1"]
    )
    assert reports[0].status == "WAITING" and reports[0].attempt == 2
    assert reports[1].status == "WAITING" and reports[1].attempt == 1
    assert b'"transport_failure"' in _ledger(run_dir, "D1-R1")

    for attempt in (1, 2, 3):
        _subagent_writes_garbage(run_dir, "D2-R1", 1, attempt=attempt)
        report = run_round(run_dir, ["D2-R1"], 1, profiles=profiles)[0]
    assert report.status == "HALTED_FAILED_RENDER"
    before = _ledger(run_dir, "D2-R1")
    assert run_round(run_dir, ["D2-R1"], 1, profiles=profiles)[0].status == ("HALTED_FAILED_RENDER")
    assert _ledger(run_dir, "D2-R1") == before
    assert not _request(run_dir, "D2-R1", 1, attempt=4).exists()


def test_manifest_drift_is_refused(tmp_path: Path) -> None:
    profiles = frozen_profiles()
    bank = make_bank(tmp_path / "bank")
    run_dir = tmp_path / "fse-v1"
    make_engine(
        run_dir,
        bank,
        profiles,
        days=daily_days(2),
        agenda=fixture_agenda(bank, 2),
        bank_dir=tmp_path / "bank",
    )
    run_round(run_dir, ["A1-R1"], 1, profiles=profiles)
    manifest = read_json_object(manifest_path(run_dir))
    manifest["prompt_file_sha256"] = "0" * 64
    manifest_path(run_dir).write_text(json.dumps(manifest, sort_keys=True), encoding="utf-8")
    with pytest.raises(FseIntegrityError, match="manifest"):
        run_round(run_dir, ["A1-R1"], 1, profiles=profiles)


def _load_script() -> Any:
    spec = importlib.util.spec_from_file_location("fse_gen_step", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_cli_prints_one_compact_line_per_trajectory(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    profiles = frozen_profiles()
    bank = make_bank(tmp_path / "bank")
    run_dir = tmp_path / "fse-v1"
    make_engine(
        run_dir,
        bank,
        profiles,
        days=daily_days(2),
        agenda=fixture_agenda(bank, 2),
        bank_dir=tmp_path / "bank",
    )
    module = _load_script()
    from buildarticle.fse.generation import freeze

    monkeypatch.setattr(freeze, "verify_freeze", lambda *args: {})
    monkeypatch.setattr(
        module,
        "run_round",
        lambda *args, **kwargs: run_round(
            *args, profiles=kwargs["profiles"], transport_failures=kwargs["transport_failures"]
        ),
    )
    code = module.main(
        [
            "--run-dir",
            str(run_dir),
            "--trajectories",
            "A1-R1,A9-R9",
            "--round",
            "1",
            "--profiles-config",
            str(PROFILES_V2),
            "--freeze-manifest",
            "test.json",
            "--freeze-sha256",
            "0" * 64,
            "--design-path",
            "test-design.json",
        ]
    )
    lines = capsys.readouterr().out.splitlines()
    assert code == 0
    assert lines[0].startswith("A1-R1") and "WAITING" in lines[0]
    assert "lesson=001" in lines[0] and "attempt=1" in lines[0]
    assert lines[1].startswith("A9-R9") and "NOT_INITIALISED" in lines[1]


def test_t1_interfaces_are_reported_as_unavailable_until_delivered() -> None:
    if importlib.util.find_spec("buildarticle.fse.calendars") is not None:
        pytest.skip("T1 calendars module has been delivered")
    with pytest.raises(T1Unavailable):
        elapsed_days("daily", 1)


def test_t1_bridge_initialises_a_trajectory_from_the_three_interfaces(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    profiles = frozen_profiles()
    bank = make_bank(tmp_path / "bank")
    days = daily_days(2)
    lessons = fixture_agenda(bank, 2)

    real_profiles = importlib.import_module("buildarticle.fse.profiles")
    calendars = types.ModuleType("buildarticle.fse.calendars")
    setattr(calendars, "calendar_for", lambda calendar, replica: days)  # noqa: B010
    agenda_module = types.ModuleType("buildarticle.fse.agenda")
    built = types.SimpleNamespace(lessons=lessons)
    setattr(agenda_module, "build_agenda", lambda replica, bank=None: built)  # noqa: B010
    profiles_module = types.ModuleType("buildarticle.fse.profiles")
    setattr(profiles_module, "load_fse_profiles", lambda: {"profile_set": profiles})  # noqa: B010
    setattr(profiles_module, "initial_state_fse", real_profiles.initial_state_fse)  # noqa: B010
    monkeypatch.setitem(sys.modules, "buildarticle.fse.calendars", calendars)
    monkeypatch.setitem(sys.modules, "buildarticle.fse.agenda", agenda_module)
    monkeypatch.setitem(sys.modules, "buildarticle.fse.profiles", profiles_module)

    run_dir = tmp_path / "fse-v1"
    engine = init_trajectory_from_t1(
        run_dir,
        profile_key="A",
        calendar="daily",
        replica=1,
        bank_dir=tmp_path / "bank",
        bank_fingerprint=bank.bank_fingerprint,
    )
    assert engine.spec.trajectory_id == "A1-R1"
    spec_bytes = engine.layout.spec_path.read_bytes()
    init_trajectory_from_t1(
        run_dir,
        profile_key="A",
        calendar="daily",
        replica=1,
        bank_dir=tmp_path / "bank",
        bank_fingerprint=bank.bank_fingerprint,
    )
    assert engine.layout.spec_path.read_bytes() == spec_bytes  # identical inputs, no change
