"""T2.2 (critical): the FSE engine reproduces the frozen engine on the daily calendar.

Inputs are identical for both engines: profile A (frozen v2 parameters), the same initial private
state, the same agenda (50 lessons, one replica, one outcome seed), the same mock rendering and the
same correction contract. The frozen engine is driven read-only (``generate_trajectory`` with
``MockSimulator`` in target-only-v2 mode). The test compares, lesson by lesson, the exposures
(identifiers up to the documented zero-padding change, subject, exercise, intended and observed
outcome), the timestamps (lesson clock and within-lesson offsets) and the private state hash chain.
"""

from __future__ import annotations

import json
from pathlib import Path

from buildarticle.fse.engine.layout import TrajectoryLayout, read_json_object
from buildarticle.fse.engine.seal import load_records, state_chain_sha256, text_sha256
from buildarticle.fse.engine.transport import MockRenderer
from buildarticle.longitudinal import contracts as lp
from buildarticle.longitudinal.correction import AcceptedAnswerCorrector
from buildarticle.longitudinal.engine import (
    GenerationComponents,
    RunLayout,
    generate_trajectory,
)
from buildarticle.longitudinal.engine import (
    TrajectorySpec as FrozenSpec,
)
from buildarticle.longitudinal.history import TrajectoryStore
from buildarticle.longitudinal.simulator.mock import MockSimulator
from tests.fse.test_t2_support import (
    daily_days,
    fixture_agenda,
    frozen_plans_from,
    frozen_profiles,
    make_bank,
    make_engine,
)

N_LESSONS = 50
PROFILE = "A"
REPLICA = 1
TID = "A1-R1"


def _frozen_chain(states: list[str]) -> list[str]:
    chain = [state_chain_sha256(0, text_sha256(states[0]), None)]
    for index in range(1, len(states)):
        chain.append(state_chain_sha256(index, text_sha256(states[index]), chain[-1]))
    return chain


def test_daily_fifty_lessons_reproduce_the_frozen_engine(tmp_path: Path) -> None:
    profiles = frozen_profiles()
    bank = make_bank(tmp_path / "bank")
    agenda = fixture_agenda(bank, N_LESSONS)
    days = daily_days(N_LESSONS)
    corrector = AcceptedAnswerCorrector()

    # --- FSE engine ----------------------------------------------------------------------
    engine, spec = make_engine(
        tmp_path / "fse",
        bank,
        profiles,
        days=days,
        agenda=agenda,
        profile_key=PROFILE,
        calendar="daily",
        replica=REPLICA,
        corrector=corrector,
        bank_dir=tmp_path / "bank",
    )
    assert spec.trajectory_id == TID
    step = engine.advance(MockRenderer(bank, seed=spec.outcome_seed, trajectory_id=TID))
    assert step.status == "SEALED"
    fse_layout = TrajectoryLayout(tmp_path / "fse", TID)
    records = load_records(fse_layout)
    assert len(records) == N_LESSONS

    # --- frozen engine, same initial private state, agenda, seeds and rendering ----------
    frozen_root = RunLayout(tmp_path / "frozen")
    initial = read_json_object(fse_layout.state_path(0))
    frozen_spec = FrozenSpec(
        trajectory_id=TID, profile_id=PROFILE, n_days=N_LESSONS, initial_state=initial
    )
    comps = GenerationComponents(
        bank=bank,
        simulator=MockSimulator(profiles, corrector, attribution_version="target-only-v2"),
        corrector=corrector,
    )
    status = generate_trajectory(frozen_root, frozen_spec, frozen_plans_from(TID, agenda), comps)
    assert status.status == "SEALED"
    events = TrajectoryStore.open(frozen_root.trajectory_dir(TID)).events()
    assert len(events) == 8 * N_LESSONS

    states = [
        frozen_root.state_path(TID, k).read_bytes().decode("utf-8") for k in range(N_LESSONS + 1)
    ]
    # Initial private state is byte-identical.
    assert states[0] == fse_layout.state_path(0).read_bytes().decode("utf-8")

    # State hash chain, lesson by lesson (the frozen chain is computed with the same formula).
    frozen_chain = _frozen_chain(states)
    for k, record in enumerate(records, start=1):
        assert record["state_sha256"] == text_sha256(states[k]), f"state differs at lesson {k}"
        assert record["state_chain_sha256"] == frozen_chain[k], f"chain differs at lesson {k}"

    intended_counts = {0: 0, 1: 0}
    lesson_starts_checked = 0
    for k, record in enumerate(records, start=1):
        frozen_events = [e for e in events if e.day == k]
        trace = json.loads(states[k])["last_lesson_trace"]
        exposures = record["exposures"]
        assert len(frozen_events) == len(exposures) == 8
        for exposure, event, row in zip(exposures, frozen_events, trace, strict=True):
            assert exposure["position"] == event.position == row["position"]
            assert exposure["subject_id"] == event.target_subject == row["target_subject"]
            assert exposure["exercise_id"] == event.exercise_id
            assert exposure["observed_y"] == event.y
            assert exposure["intended_y"] == (0 if row["intended_correct"] else 1)
            assert exposure["timestamp_s"] == event.t_seconds
            assert exposure["event_id"] == f"{TID}/L{k:03d}/p{event.position:02d}"
            assert event.event_id == f"{TID}/d{k:02d}/p{event.position:02d}"
            intended_counts[exposure["intended_y"]] += 1
        # Lesson clock: the FSE lesson timestamp is the frozen lesson start for the same day.
        assert record["lesson_timestamp_s"] == lp.lesson_start_seconds(k)
        assert frozen_events[0].t_seconds == lp.lesson_start_seconds(k)
        lesson_starts_checked += 1

    assert lesson_starts_checked == N_LESSONS
    # Mock rendering realises the intended outcome exactly: intended = observed everywhere.
    assert all(record["divergences"] == 0 for record in records)
    # The draws are not degenerate (both correct and incorrect intended outcomes occur).
    assert intended_counts[0] > 0 and intended_counts[1] > 0
