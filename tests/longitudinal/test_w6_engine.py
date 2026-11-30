"""W6 - engine: generation/resume, replay (prefix, barrier, failures), live == decoupled."""

from __future__ import annotations

import json
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import pytest

import buildarticle.longitudinal.engine as eng
from buildarticle.longitudinal.contracts import (
    MODEL_KEYS,
    EvaluationAssociation,
    ExerciseSlot,
    HistoricalEvent,
    LessonSimulationRequest,
    LessonSimulationResult,
    PredictionRecord,
    lesson_start_seconds,
)
from buildarticle.longitudinal.engine import (
    ATTEMPT_GAP_S,
    ExternalFileRoute,
    GenerationComponents,
    ReplayConfig,
    RunLayout,
    ScheduleMismatch,
    TrajectorySpec,
    build_schedule,
    generate_trajectory,
    load_schedule,
    public_event_tags,
    replay_predictions,
    round_half_up,
    run_live,
    write_execution_ledger,
    write_schedule,
)
from buildarticle.longitudinal.history import (
    HistoryAccess,
    IntegrityViolation,
    TrajectoryStore,
    read_jsonl,
)
from buildarticle.longitudinal.ledger import ASSUMPTION_UNVERIFIED
from buildarticle.longitudinal.mock_providers import (
    FailingPredictor,
    FakeBank,
    FakeCorrector,
    FakeExternalSimulator,
    FakeOrdinalPredictor,
    FakeProbabilityPredictor,
    FakeSampler,
    FakeSimulator,
    fake_initial_state,
    fake_subagent_respond,
)

TIDS = ("lp1-A-r1", "lp1-B-r1")
N_DAYS = 6
SEED = 7


class Run:
    def __init__(self, root: Path, simulator: Any = None) -> None:
        self.layout = RunLayout(root)
        self.bank = FakeBank()
        self.sampler = FakeSampler(self.bank, n_days=N_DAYS)
        self.plans = build_schedule(self.sampler, TIDS, seed=SEED)
        write_schedule(self.layout, self.plans, seed=SEED)
        self.simulator = simulator if simulator is not None else FakeSimulator()
        self.comps = GenerationComponents(self.bank, self.simulator, FakeCorrector())
        self.specs = {
            t: TrajectorySpec(t, t.split("-")[1], N_DAYS, fake_initial_state()) for t in TIDS
        }

    def generate(self, tid: str, **kw: Any) -> eng.GenerationStatus:
        return generate_trajectory(self.layout, self.specs[tid], self.plans[tid], self.comps, **kw)

    def generate_all(self) -> None:
        for t in TIDS:
            assert self.generate(t).status == "SEALED"


def adapters(delay: float = 0.0, qwen: Any = None) -> list[Any]:
    return [
        FakeProbabilityPredictor("P", delay_s=delay),
        FakeOrdinalPredictor("JEV", delay_s=delay),
        qwen if qwen is not None else FailingPredictor("QWEN", delay_s=delay),
    ]


def artifacts(root: Path) -> dict[str, bytes]:
    out: dict[str, bytes] = {}
    for pattern in (
        "trajectories/*/*",
        "predictions/*/*.jsonl",
        "evaluation/associations.jsonl",
        "evaluation/associations_by_trajectory/*.jsonl",
        "simulator/*/state_d*.json",
    ):
        for p in sorted(root.glob(pattern)):
            out[p.relative_to(root).as_posix()] = p.read_bytes()
    return out


def associations(root: Path) -> list[dict[str, Any]]:
    rows, _ = read_jsonl(root / "evaluation" / "associations.jsonl")
    return rows


# --------------------------------------------------------------------------------------------
# Generation
# --------------------------------------------------------------------------------------------


def test_generation_events_timestamps_and_state(tmp_path: Path) -> None:
    run = Run(tmp_path)
    run.generate_all()
    store = TrajectoryStore.open(run.layout.trajectory_dir("lp1-A-r1"))
    events = store.events()
    assert len(events) == N_DAYS * 8
    for day in range(1, N_DAYS + 1):
        lesson = store.lesson_events(day)
        assert len(lesson) == 8  # one lesson (4 subjects x 2 exercises) per day
        assert {e.target_subject for e in lesson} == set(
            run.plans["lp1-A-r1"][day - 1].sampled_subjects
        )
        assert lesson[0].t_seconds == lesson_start_seconds(day)
        for a, b in zip(lesson, lesson[1:], strict=False):
            assert b.t_seconds == a.t_seconds + round_half_up(a.duration_s) + ATTEMPT_GAP_S
        assert run.layout.state_path("lp1-A-r1", day).exists()
    assert {e.y for e in events} >= {0, 1}
    assert store.meta.eligible_subject_ids == run.bank.eligible_subjects()


def test_resume_after_crash_mid_day_is_identical(tmp_path: Path) -> None:
    ref = Run(tmp_path / "ref")
    ref.generate_all()

    run = Run(tmp_path / "crash", FakeSimulator(fail_on_day=4))
    with pytest.raises(RuntimeError, match="injected"):
        run.generate("lp1-A-r1")
    assert TrajectoryStore.open(run.layout.trajectory_dir("lp1-A-r1")).completed_days() == 3

    # second crash type: state persisted, lesson not yet appended
    real_append = TrajectoryStore.append_lesson
    calls = {"n": 0}

    def flaky_append(self: TrajectoryStore, day: int, events: Sequence[HistoricalEvent]) -> Any:
        calls["n"] += 1
        if day == 5 and calls["n"] == 2:
            raise OSError("power cut")
        return real_append(self, day, events)

    resumed_sim = FakeSimulator()
    run.comps = GenerationComponents(run.bank, resumed_sim, FakeCorrector())
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(TrajectoryStore, "append_lesson", flaky_append)
        with pytest.raises(OSError):
            run.generate("lp1-A-r1")
    assert run.layout.state_path("lp1-A-r1", 5).exists()  # orphan state of an uncompleted day
    status = run.generate("lp1-A-r1")
    assert status.status == "SEALED" and status.generated_days == (5, 6)
    assert [d for _, d in resumed_sim.calls] == [4, 5, 5, 6]  # day 1-3 and 4 never regenerated
    assert run.generate("lp1-B-r1").status == "SEALED"
    assert artifacts(run.layout.root) == artifacts(ref.layout.root)

    again = FakeSimulator()
    run.comps = GenerationComponents(run.bank, again, FakeCorrector())
    assert run.generate("lp1-A-r1").status == "SEALED"
    assert again.calls == []


def test_schedule_fingerprint_checked_on_resume(tmp_path: Path) -> None:
    run = Run(tmp_path)
    plans, seed, _ = load_schedule(run.layout, run.sampler)
    assert seed == SEED and plans == run.plans
    with pytest.raises(ScheduleMismatch):
        load_schedule(run.layout, FakeSampler(run.bank, n_days=N_DAYS - 1))
    with pytest.raises(ScheduleMismatch):
        write_schedule(run.layout, build_schedule(run.sampler, TIDS, seed=SEED + 1), seed=SEED + 1)
    run.generate("lp1-A-r1", max_days=2)
    other = build_schedule(run.sampler, TIDS, seed=SEED + 1)["lp1-A-r1"]
    with pytest.raises(IntegrityViolation, match="schedule_fingerprint"):
        generate_trajectory(run.layout, run.specs["lp1-A-r1"], other, run.comps)


def test_external_simulator_needs_external_then_resumes(tmp_path: Path) -> None:
    ref = Run(tmp_path / "ref")
    ref.generate_all()
    run = Run(tmp_path / "ext")
    run.comps = GenerationComponents(
        run.bank, FakeExternalSimulator(run.layout.root / "simulator"), FakeCorrector()
    )
    for t in TIDS:
        for day in range(1, N_DAYS + 1):
            status = run.generate(t)
            assert status.status == "NEEDS_EXTERNAL" and status.pending_day == day
            assert run.generate(t).status == "NEEDS_EXTERNAL"  # idempotent while waiting
            req = run.layout.simulator_dir(t) / f"d{day:02d}_request.json"
            fake_subagent_respond(req)
        assert run.generate(t).status == "SEALED"
    ref_hist = {k: v for k, v in artifacts(ref.layout.root).items() if "trajectories" in k}
    ext_hist = {k: v for k, v in artifacts(run.layout.root).items() if "trajectories" in k}
    assert ext_hist == ref_hist


class _Handshake:
    """W2-shaped file simulator (write_request/read_response) backed by the fake student."""

    def __init__(self) -> None:
        self.inner = FakeSimulator()
        self.written: list[Path] = []

    def write_request(self, request: LessonSimulationRequest, directory: Path | str) -> Path:
        path = Path(directory) / f"d{request.day:02d}_request.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("{}", "utf-8")
        self.written.append(path)
        return path

    def read_response(
        self, path: Path | str, request: LessonSimulationRequest
    ) -> LessonSimulationResult:
        return self.inner.simulate(request)


def test_external_file_route_wraps_w2_shape(tmp_path: Path) -> None:
    run = Run(tmp_path)
    hs = _Handshake()
    run.comps = GenerationComponents(run.bank, ExternalFileRoute(hs, run.layout), FakeCorrector())
    st = run.generate("lp1-A-r1")
    assert st.status == "NEEDS_EXTERNAL" and len(hs.written) == 1
    run.generate("lp1-A-r1")
    assert len(hs.written) == 1  # request never rewritten
    (run.layout.simulator_dir("lp1-A-r1") / "d01_response.json").write_text("{}", "utf-8")
    st = run.generate("lp1-A-r1")
    assert st.status == "NEEDS_EXTERNAL" and st.pending_day == 2 and st.generated_days == (1,)


def test_public_event_tags_only_eligible() -> None:
    slot = ExerciseSlot(0, "nou", "e1", ("adj", "nou", "zz-ineligible"))

    class WithEligibleTags:
        def eligible_tags(self, exercise_id: str) -> tuple[str, ...]:
            return ("adj", "nou")

    eligible = ("adj", "nou", "ver")
    assert public_event_tags(WithEligibleTags(), slot, eligible) == ("adj", "nou")  # type: ignore[arg-type]
    assert public_event_tags(FakeBank(), slot, eligible) == ("adj", "nou")

    class Broken:
        def eligible_tags(self, exercise_id: str) -> tuple[str, ...]:
            return ("adj",)

    with pytest.raises(IntegrityViolation, match="target subject"):
        public_event_tags(Broken(), slot, eligible)  # type: ignore[arg-type]


# --------------------------------------------------------------------------------------------
# Replay
# --------------------------------------------------------------------------------------------


def test_replay_prefix_isolation_and_identical_snapshots(tmp_path: Path) -> None:
    run = Run(tmp_path)
    run.generate_all()
    preds = adapters()
    replay_predictions(run.layout, TIDS, preds, ReplayConfig(trajectory_workers=2))
    for a in preds:
        assert len(a.seen) == len(TIDS) * N_DAYS  # exactly one call per (trajectory, day)
        for _sid, day, max_day in a.seen:
            assert max_day < day  # never any event of the predicted lesson or later
    for tid in TIDS:
        access = HistoryAccess(TrajectoryStore.open(run.layout.trajectory_dir(tid)))
        for day in range(1, N_DAYS + 1):
            ids = {
                s.snapshot_id
                for a in preds
                for s in a.snapshots
                if s.trajectory_id == tid and s.as_of_day == day
            }
            assert ids == {access.snapshot(day).snapshot_id}
        by_day = {s.as_of_day: s for s in preds[0].snapshots if s.trajectory_id == tid}
        for day in range(2, N_DAYS + 1):  # one public update (one lesson) between days
            new = by_day[day].events[len(by_day[day - 1].events) :]
            assert by_day[day].events[: len(by_day[day - 1].events)] == by_day[day - 1].events
            assert {e.day for e in new} == {day - 1} and len(new) == 8
    for m in MODEL_KEYS:
        for tid in TIDS:
            rows, _ = read_jsonl(run.layout.predictions_path(m, tid))
            assert [r["record"]["day"] for r in rows] == list(range(1, N_DAYS + 1))


def test_associations_failed_predictor_visible_and_shared_prediction(tmp_path: Path) -> None:
    run = Run(tmp_path)
    run.generate_all()
    replay_predictions(run.layout, TIDS, adapters())
    rows = associations(run.layout.root)
    assert len(rows) == len(TIDS) * N_DAYS * 8 * 3
    qwen = [r for r in rows if r["model_key"] == "QWEN"]
    assert qwen and all(
        r["prediction_status"] == "FAILED"
        and r["risk"] is None
        and r["rank_position"] is None
        and r["n_ranked"] == 0
        for r in qwen
    )
    p_rows = [r for r in rows if r["model_key"] == "P"]
    assert all(r["prediction_status"] == "OK" and 0 <= r["risk"] <= 1 for r in p_rows)
    jev = [r for r in rows if r["model_key"] == "JEV"]
    assert all(r["risk"] is None and r["raw_score"] is not None and r["rank_position"] for r in jev)
    # both exercises of a subject share the same pre-lesson prediction
    grouped: dict[tuple[str, int, str, str], set[tuple[Any, Any]]] = {}
    for r in p_rows + jev:
        k = (r["trajectory_id"], r["day"], r["model_key"], r["subject_id"])
        grouped.setdefault(k, set()).add((r["risk"], r["rank_position"]))
    assert all(len(v) == 1 for v in grouped.values())
    # only sampled subjects get outcomes
    for tid in TIDS:
        for plan in run.plans[tid]:
            subjects = {
                r["subject_id"] for r in rows if r["trajectory_id"] == tid and r["day"] == plan.day
            }
            assert subjects == set(plan.sampled_subjects)
    EvaluationAssociation(**{**rows[0]})  # schema round-trip


def test_commit_barrier_predictions_persisted_before_association(tmp_path: Path) -> None:
    run = Run(tmp_path)
    run.generate_all()
    real = eng.build_associations
    checked: list[tuple[str, int]] = []

    def guarded(
        profile_id: str, day_events: Sequence[HistoricalEvent], records: Sequence[PredictionRecord]
    ) -> list[EvaluationAssociation]:
        tid, day = records[0].trajectory_id, records[0].day
        for m in MODEL_KEYS:
            rows, _ = read_jsonl(run.layout.predictions_path(m, tid))
            assert any(r["record"]["day"] == day for r in rows)
        checked.append((tid, day))
        return real(profile_id, day_events, records)

    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(eng, "build_associations", guarded)
        replay_predictions(run.layout, TIDS, adapters())
    assert len(checked) == len(TIDS) * N_DAYS


def test_replay_idempotent_and_explicit_retry_policy(tmp_path: Path) -> None:
    run = Run(tmp_path)
    run.generate_all()
    flaky = FailingPredictor("QWEN", fail_first=1)
    replay_predictions(run.layout, TIDS, adapters(qwen=flaky))
    before = artifacts(run.layout.root)
    again = adapters(qwen=flaky)
    summary = replay_predictions(run.layout, TIDS, again)
    assert all(not a.seen for a in again[:2]) and len(flaky.seen) == len(TIDS) * N_DAYS
    assert artifacts(run.layout.root) == before
    assert summary.counts["P"] == {"reused": len(TIDS) * N_DAYS}

    replay_predictions(run.layout, TIDS, adapters(qwen=flaky), ReplayConfig(retry_failed=True))
    rows, _ = read_jsonl(run.layout.predictions_path("QWEN", "lp1-A-r1"))
    assert [(r["record"]["day"], r["attempt"], r["record"]["status"]) for r in rows[:2]] == [
        (1, 1, "FAILED"),
        (2, 1, "FAILED"),
    ]
    assert len(rows) == 2 * N_DAYS  # failed attempts kept, OK retries appended
    assert {r["record"]["status"] for r in rows if r["attempt"] == 2} == {"OK"}
    assert all(r["prediction_status"] == "OK" for r in associations(run.layout.root))
    doc = write_execution_ledger(run.layout)
    q = doc["trajectories"]["lp1-A-r1"]["predictions"]["QWEN"]
    assert q["retries"] == N_DAYS and q["ok_days"] == N_DAYS


def test_engine_contains_raising_adapter(tmp_path: Path) -> None:
    run = Run(tmp_path)
    run.generate_all()
    replay_predictions(run.layout, TIDS[:1], adapters(qwen=FailingPredictor("QWEN", mode="raise")))
    rows, _ = read_jsonl(run.layout.predictions_path("QWEN", TIDS[0]))
    assert all(r["record"]["status"] == "FAILED" for r in rows)
    assert "engine-contained ConnectionError" in rows[0]["record"]["failure_detail"]


def test_replay_requires_sealed_trajectory(tmp_path: Path) -> None:
    run = Run(tmp_path)
    run.generate("lp1-A-r1", max_days=3)
    with pytest.raises(IntegrityViolation):
        replay_predictions(run.layout, ["lp1-A-r1"], adapters())


def test_sequential_vs_parallel_equivalence(tmp_path: Path) -> None:
    seq = Run(tmp_path / "seq")
    seq.generate_all()
    replay_predictions(
        seq.layout, TIDS, adapters(), ReplayConfig(concurrency={"P": 1, "JEV": 1, "QWEN": 1})
    )
    par = Run(tmp_path / "par")
    par.generate_all()
    summary = replay_predictions(
        par.layout,
        TIDS,
        adapters(delay=0.005),
        ReplayConfig(concurrency={"P": 4, "JEV": 4, "QWEN": 4}, trajectory_workers=2),
    )
    assert artifacts(seq.layout.root) == artifacts(par.layout.root)
    assert summary.concurrency["n_calls"] == 3 * len(TIDS) * N_DAYS


def test_live_vs_decoupled_byte_identical(tmp_path: Path) -> None:
    dec = Run(tmp_path / "decoupled")
    dec.generate_all()
    replay_predictions(dec.layout, TIDS, adapters())

    live = Run(tmp_path / "live")
    summary = run_live(
        live.layout,
        list(live.specs.values()),
        live.plans,
        live.comps,
        adapters(),
        ReplayConfig(trajectory_workers=1),
    )
    assert {s.status for s in summary.trajectories.values()} == {"SEALED"}  # type: ignore[union-attr]
    live_par = Run(tmp_path / "live-par")
    run_live(
        live_par.layout,
        list(live_par.specs.values()),
        live_par.plans,
        live_par.comps,
        adapters(delay=0.002),
        ReplayConfig(trajectory_workers=2, concurrency={"P": 3, "JEV": 3, "QWEN": 3}),
    )
    a, b, c = (artifacts(r.layout.root) for r in (dec, live, live_par))
    assert any(k.endswith("seal.json") for k in a)
    assert a == b == c


def test_live_mode_resume_after_external_pause(tmp_path: Path) -> None:
    dec = Run(tmp_path / "decoupled")
    dec.generate_all()
    replay_predictions(dec.layout, TIDS, adapters())
    live = Run(tmp_path / "live")
    live.comps = GenerationComponents(
        live.bank, FakeExternalSimulator(live.layout.root / "simulator"), FakeCorrector()
    )
    specs = list(live.specs.values())
    for _ in range(N_DAYS + 1):
        summary = run_live(live.layout, specs, live.plans, live.comps, adapters())
        pending = [
            s for s in summary.trajectories.values() if getattr(s, "status", "") == "NEEDS_EXTERNAL"
        ]
        if not pending:
            break
        for s in pending:
            tid, day = s.trajectory_id, s.pending_day  # type: ignore[union-attr]
            fake_subagent_respond(live.layout.simulator_dir(tid) / f"d{day:02d}_request.json")
    assert artifacts(dec.layout.root) == artifacts(live.layout.root)


# --------------------------------------------------------------------------------------------
# Execution ledger
# --------------------------------------------------------------------------------------------


def test_execution_ledger_contents_and_violations(tmp_path: Path) -> None:
    run = Run(tmp_path)
    run.generate_all()
    run.generate("lp1-B-r1")
    replay_predictions(run.layout, TIDS, adapters())
    doc = write_execution_ledger(run.layout)
    assert json.loads(run.layout.execution_ledger_path.read_text("utf-8")) == doc
    t = doc["trajectories"]["lp1-A-r1"]
    assert t["checkpoint"] == "SEALED" and t["completed_days"] == N_DAYS
    assert t["valid_outcomes"] + t["not_assessable"] == t["events"] == N_DAYS * 8
    assert t["context_chars_by_day"] == sorted(t["context_chars_by_day"])
    assert len(t["context_chars_by_day"]) == N_DAYS
    assert t["predictions"]["QWEN"]["failed_days"] == N_DAYS
    assert t["predictions"]["P"]["ok_days"] == N_DAYS
    infra = t["predictions"]["P"]["p_equivalent_infra"]
    assert infra["cost_usd_estimated"] > 0 and infra["pricing_status"] == ASSUMPTION_UNVERIFIED
    assert infra["kind"] == "ESTIMATED_EQUIVALENT"
    assert doc["n_integrity_violations"] == 0

    events = run.layout.trajectory_dir("lp1-B-r1") / "events.jsonl"
    data = events.read_bytes()
    events.write_bytes(data.replace(b'"duration_s":', b'"duration_s":1', 1))
    doc = write_execution_ledger(run.layout)
    assert doc["n_integrity_violations"] >= 1
    bad = doc["trajectories"]["lp1-B-r1"]["integrity_violations"]
    assert any("seal" in v for v in bad)


def test_partial_generation_checkpoint_status(tmp_path: Path) -> None:
    run = Run(tmp_path)
    run.generate("lp1-A-r1", max_days=2)
    run.comps = GenerationComponents(
        run.bank, FakeExternalSimulator(run.layout.root / "simulator"), FakeCorrector()
    )
    run.generate("lp1-B-r1")
    doc = write_execution_ledger(run.layout)
    assert doc["trajectories"]["lp1-A-r1"]["checkpoint"] == "IN_PROGRESS"
    assert doc["trajectories"]["lp1-B-r1"]["checkpoint"] == "NEEDS_EXTERNAL"
    assert doc["trajectories"]["lp1-A-r1"]["context_chars_by_day"][0] > 0
