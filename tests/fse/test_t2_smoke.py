"""T2.5 smoke with the mock renderer (no subagent, no API).

Covers a 3-lesson daily run and a 3-lesson irregular run (both sealed and verified), and the
kill-and-resume contract: a crash after lesson 2 (or inside lesson 2's commit) followed by a resume
must leave the same ledger, lesson records, private states and seal as an uninterrupted run.
"""

from __future__ import annotations

from collections import Counter
from pathlib import Path
from typing import Any

import pytest

from buildarticle.fse.engine.engine import TrajectoryEngine
from buildarticle.fse.engine.errors import FseIntegrityError
from buildarticle.fse.engine.layout import TrajectoryLayout
from buildarticle.fse.engine.seal import load_records, verify_lesson_records, verify_trajectory
from buildarticle.fse.engine.transport import MockRenderer
from tests.fse.test_t2_support import (
    daily_days,
    fixture_agenda,
    frozen_profiles,
    irregular_days,
    make_bank,
    make_engine,
)

N_SMOKE = 3


class CrashingRenderer:
    """Raises at the first request of ``crash_lesson`` (simulated process death)."""

    def __init__(self, inner: MockRenderer, crash_lesson: int) -> None:
        self._inner = inner
        self._crash_lesson = crash_lesson

    def render(self, request: Any) -> str:
        if int(request["lesson_index"]) == self._crash_lesson:
            raise RuntimeError("simulated crash")
        return self._inner.render(request)


def _run_sealed(tmp_path: Path, *, calendar: str, subdir: str) -> tuple[Path, TrajectoryLayout]:
    profiles = frozen_profiles()
    bank = make_bank(tmp_path / "bank")
    days = daily_days(N_SMOKE) if calendar == "daily" else irregular_days(N_SMOKE)
    agenda = fixture_agenda(bank, N_SMOKE)
    run_dir = tmp_path / subdir
    engine, spec = make_engine(
        run_dir,
        bank,
        profiles,
        days=days,
        agenda=agenda,
        calendar=calendar,
        bank_dir=tmp_path / "bank",
    )
    step = engine.advance(
        MockRenderer(bank, seed=spec.outcome_seed, trajectory_id=spec.trajectory_id)
    )
    assert step.status == "SEALED"
    layout = TrajectoryLayout(run_dir, spec.trajectory_id)
    verify_trajectory(layout, spec)
    return run_dir, layout


@pytest.mark.parametrize("calendar", ["daily", "irregular"])
def test_three_lesson_run_seals_with_exact_counts(tmp_path: Path, calendar: str) -> None:
    _run_dir, layout = _run_sealed(tmp_path, calendar=calendar, subdir=f"smoke-{calendar}")
    rows = _ledger_rows(layout)
    events = Counter(row["event"] for row in rows)
    assert events["request_written"] == N_SMOKE
    assert events["response_received"] == N_SMOKE
    assert events["response_accepted"] == N_SMOKE
    assert events["lesson_committed"] == N_SMOKE
    assert events["sealed"] == 1
    assert events["response_rejected"] == 0
    assert events["halted"] == 0
    assert events["divergence"] == 0  # the mock realises the intended outcome exactly


def _ledger_rows(layout: TrajectoryLayout) -> list[dict[str, Any]]:
    import json

    lines = layout.ledger_path.read_bytes().decode("utf-8").splitlines()
    return [json.loads(line) for line in lines if line.strip()]


def _uninterrupted(tmp_path: Path, subdir: str) -> TrajectoryLayout:
    profiles = frozen_profiles()
    bank = make_bank(tmp_path / "bank")
    days = daily_days(N_SMOKE)
    agenda = fixture_agenda(bank, N_SMOKE)
    run_dir = tmp_path / subdir
    engine, spec = make_engine(
        run_dir, bank, profiles, days=days, agenda=agenda, bank_dir=tmp_path / "bank"
    )
    engine.advance(MockRenderer(bank, seed=spec.outcome_seed, trajectory_id=spec.trajectory_id))
    return TrajectoryLayout(run_dir, spec.trajectory_id)


def _resume(tmp_path: Path, subdir: str) -> TrajectoryLayout:
    profiles = frozen_profiles()
    bank = make_bank(tmp_path / "bank")
    run_dir = tmp_path / subdir
    layout = TrajectoryLayout(run_dir, "A1-R1")
    engine = TrajectoryEngine.open(layout, profiles=profiles, bank=bank)
    step = engine.advance(
        MockRenderer(bank, seed=engine.spec.outcome_seed, trajectory_id=engine.spec.trajectory_id)
    )
    assert step.status == "SEALED"
    return layout


def _assert_same_run(reference: TrajectoryLayout, other: TrajectoryLayout) -> None:
    assert other.ledger_path.read_bytes() == reference.ledger_path.read_bytes()
    assert other.seal_path.read_bytes() == reference.seal_path.read_bytes()
    for index in range(N_SMOKE + 1):
        assert other.state_path(index).read_bytes() == reference.state_path(index).read_bytes()
    for index in range(1, N_SMOKE + 1):
        assert other.lesson_path(index).read_bytes() == reference.lesson_path(index).read_bytes()


def test_crash_after_lesson_two_resumes_to_the_uninterrupted_ledger(tmp_path: Path) -> None:
    reference = _uninterrupted(tmp_path, "uninterrupted")
    profiles = frozen_profiles()
    bank = make_bank(tmp_path / "bank")
    days = daily_days(N_SMOKE)
    agenda = fixture_agenda(bank, N_SMOKE)
    run_dir = tmp_path / "crashed"
    engine, spec = make_engine(
        run_dir, bank, profiles, days=days, agenda=agenda, bank_dir=tmp_path / "bank"
    )
    crashing = CrashingRenderer(
        MockRenderer(bank, seed=spec.outcome_seed, trajectory_id=spec.trajectory_id),
        crash_lesson=3,
    )
    with pytest.raises(RuntimeError, match="simulated crash"):
        engine.advance(crashing)
    assert engine.committed_lessons == 2
    layout = _resume(tmp_path, "crashed")
    _assert_same_run(reference, layout)


def test_crash_between_lesson_record_and_ledger_row_is_repaired(tmp_path: Path) -> None:
    reference = _uninterrupted(tmp_path, "uninterrupted")
    profiles = frozen_profiles()
    bank = make_bank(tmp_path / "bank")
    days = daily_days(N_SMOKE)
    agenda = fixture_agenda(bank, N_SMOKE)
    run_dir = tmp_path / "torn-commit"
    engine, spec = make_engine(
        run_dir, bank, profiles, days=days, agenda=agenda, bank_dir=tmp_path / "bank"
    )
    engine.advance(
        MockRenderer(bank, seed=spec.outcome_seed, trajectory_id=spec.trajectory_id),
        stop_after=2,
    )
    layout = TrajectoryLayout(run_dir, spec.trajectory_id)
    lines = layout.ledger_path.read_bytes().splitlines(keepends=True)
    assert b'"lesson_committed"' in lines[-1]  # the last row is lesson 2's commit
    layout.ledger_path.write_bytes(b"".join(lines[:-1]))  # the row was lost in the crash
    _assert_same_run(reference, _resume(tmp_path, "torn-commit"))


def test_crash_before_lesson_record_recommits_identically(tmp_path: Path) -> None:
    reference = _uninterrupted(tmp_path, "uninterrupted")
    profiles = frozen_profiles()
    bank = make_bank(tmp_path / "bank")
    days = daily_days(N_SMOKE)
    agenda = fixture_agenda(bank, N_SMOKE)
    run_dir = tmp_path / "pre-record"
    engine, spec = make_engine(
        run_dir, bank, profiles, days=days, agenda=agenda, bank_dir=tmp_path / "bank"
    )
    engine.advance(
        MockRenderer(bank, seed=spec.outcome_seed, trajectory_id=spec.trajectory_id),
        stop_after=2,
    )
    layout = TrajectoryLayout(run_dir, spec.trajectory_id)
    # Crash after the private state of lesson 2 was written but before its record and commit row.
    layout.lesson_path(2).unlink()
    lines = layout.ledger_path.read_bytes().splitlines(keepends=True)
    layout.ledger_path.write_bytes(b"".join(lines[:-1]))
    _assert_same_run(reference, _resume(tmp_path, "pre-record"))


@pytest.mark.parametrize("state_index", [0, 1])
def test_resume_refuses_modified_private_state(tmp_path: Path, state_index: int) -> None:
    import json

    profiles = frozen_profiles()
    bank = make_bank(tmp_path / "bank")
    run_dir = tmp_path / "state-tamper"
    engine, spec = make_engine(
        run_dir,
        bank,
        profiles,
        days=daily_days(N_SMOKE),
        agenda=fixture_agenda(bank, N_SMOKE),
        bank_dir=tmp_path / "bank",
    )
    engine.advance(
        MockRenderer(bank, seed=spec.outcome_seed, trajectory_id=spec.trajectory_id), stop_after=1
    )
    layout = TrajectoryLayout(run_dir, spec.trajectory_id)
    path = layout.state_path(state_index)
    state = json.loads(path.read_text(encoding="utf-8"))
    state["tampered"] = True
    path.write_text(json.dumps(state), encoding="utf-8")
    with pytest.raises(FseIntegrityError):
        TrajectoryEngine.open(layout, profiles=profiles, bank=bank)


def test_resume_refuses_modified_accepted_response(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    profiles = frozen_profiles()
    bank = make_bank(tmp_path / "bank")
    run_dir = tmp_path / "response-tamper"
    engine, spec = make_engine(
        run_dir,
        bank,
        profiles,
        days=daily_days(N_SMOKE),
        agenda=fixture_agenda(bank, N_SMOKE),
        bank_dir=tmp_path / "bank",
    )

    def crash(*args: object) -> None:
        raise RuntimeError("crash before commit")

    monkeypatch.setattr(engine, "_commit", crash)
    with pytest.raises(RuntimeError, match="crash before commit"):
        engine.advance(MockRenderer(bank, seed=spec.outcome_seed, trajectory_id=spec.trajectory_id))
    layout = TrajectoryLayout(run_dir, spec.trajectory_id)
    response = layout.response_path(1, 1)
    response.write_bytes(response.read_bytes() + b" ")  # still valid JSON, different bytes
    resumed = TrajectoryEngine.open(layout, profiles=profiles, bank=bank)
    with pytest.raises(FseIntegrityError, match="recorded hash"):
        resumed.advance(
            MockRenderer(bank, seed=spec.outcome_seed, trajectory_id=spec.trajectory_id)
        )


def test_seal_validation_rejects_swapped_targets(tmp_path: Path) -> None:
    profiles = frozen_profiles()
    bank = make_bank(tmp_path / "bank")
    engine, spec = make_engine(
        tmp_path / "swap",
        bank,
        profiles,
        days=daily_days(N_SMOKE),
        agenda=fixture_agenda(bank, N_SMOKE),
        bank_dir=tmp_path / "bank",
    )
    engine.advance(
        MockRenderer(bank, seed=spec.outcome_seed, trajectory_id=spec.trajectory_id), stop_after=1
    )
    records = load_records(engine.layout)
    exposures = records[0]["exposures"]
    other = next(
        i for i, e in enumerate(exposures) if e["subject_id"] != exposures[0]["subject_id"]
    )
    exposures[0]["subject_id"], exposures[other]["subject_id"] = (
        exposures[other]["subject_id"],
        exposures[0]["subject_id"],
    )
    with pytest.raises(FseIntegrityError, match="agenda slots"):
        verify_lesson_records(records, spec, require_complete=False)
