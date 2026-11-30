"""W6 - longitudinal engine: schedule, generation, prequential replay, live mode, exec ledger.

Two execution modes over the same building blocks (``_generate_day``, ``_predict_day``,
``build_associations``):

* **Decoupled** (default for the pilot): ``generate_trajectory`` produces and seals each
  trajectory without any predictor; ``replay_predictions`` then, for every day ``d``, gives the
  three adapters the SAME prefix snapshot (days < d) concurrently, persists every
  ``PredictionRecord`` (commit barrier, fsynced) and only then reads day ``d``'s outcomes to
  build ``EvaluationAssociation`` records.
* **Live** (``run_live``): predict -> persist -> simulate -> correct -> append, day by day.
  On deterministic fakes both modes produce byte-identical history, predictions and
  associations (tested).

The simulator never receives predictor information: ``LessonSimulationRequest`` is built only
from the exogenous plan, bank items, persisted private state and the trajectory's own history.

Run directory layout: ``docs/longitudinal/workstreams.md`` ("Run directory convention").
"""

from __future__ import annotations

import json
import re
import threading
import time
from collections.abc import Callable, Iterator, Mapping, Sequence
from concurrent.futures import Future, ThreadPoolExecutor
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal, Protocol

from buildarticle.longitudinal.contracts import (
    CONTRACT_VERSION,
    MODEL_KEYS,
    CorrectionResult,
    Corrector,
    EvaluationAssociation,
    ExerciseBank,
    ExerciseSlot,
    HistoricalEvent,
    HistorySnapshot,
    LessonPlan,
    LessonSimulationRequest,
    LessonSimulationResult,
    ModelKey,
    PredictionRecord,
    PredictionStatus,
    SimulatedResponse,
    SubjectSampler,
    UsageRecord,
    canonical_json,
    event_id,
    fingerprint,
    lesson_id,
    lesson_start_seconds,
    serialize_history,
)
from buildarticle.longitudinal.history import (
    HistoryAccess,
    IntegrityViolation,
    TrajectoryMeta,
    TrajectoryStore,
    append_line_durable,
    atomic_write_text,
    plain,
    read_jsonl,
)
from buildarticle.longitudinal.ledger import (
    DEFAULT_INFRA_PRICING,
    ConcurrencyRecorder,
    InfraPricing,
    JsonlBudgetLedger,
    aggregate_usage,
    aggregate_usages,
    competitor_vs_shared,
    p_equivalent_from_usage,
    read_ledger_entries,
    usage_from_dict,
)
from buildarticle.longitudinal.ledger_v2 import SQLiteBudgetLedger, read_budget_summary

ENGINE_VERSION = "lp-engine-v1"
SCHEDULE_VERSION = "lp-schedule-v1"
ATTEMPT_GAP_S = 5
"""Fixed gap between sequential attempts of a lesson (seconds)."""

_Y = {"CORRECT": 0, "INCORRECT": 1, "NOT_ASSESSABLE": None}
_SAFE_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")


class SimulationPending(RuntimeError):
    """Raised by a file-based simulator when the response for a request does not exist yet."""

    def __init__(self, detail: str, *, request_path: str | None = None) -> None:
        super().__init__(detail)
        self.request_path = request_path


class ScheduleMismatch(IntegrityViolation):
    """The deterministically reconstructed schedule differs from the frozen one."""


class LessonSimulator(Protocol):
    def simulate(self, request: LessonSimulationRequest) -> LessonSimulationResult:
        """Return the lesson result, or raise ``SimulationPending`` (file-based route)."""
        ...


UsageSink = Callable[[str, UsageRecord, Mapping[str, Any]], None]


class FileHandshakeSimulator(Protocol):
    """W2 ``ExternalFileSimulator`` shape: request/response files, no ``simulate``."""

    def write_request(self, request: LessonSimulationRequest, directory: Path | str) -> Path: ...

    def read_response(
        self, path: Path | str, request: LessonSimulationRequest
    ) -> LessonSimulationResult: ...


class ExternalFileRoute:
    """Adapts a file-handshake simulator to ``LessonSimulator`` for the engine.

    ``simulator/<tid>/dNN_response.json`` present -> validated result; otherwise the request
    file is written (once) and ``SimulationPending`` is raised so the day reports
    NEEDS_EXTERNAL and is resumed later. The engine never overwrites an existing request."""

    def __init__(self, simulator: FileHandshakeSimulator, layout: RunLayout) -> None:
        self._sim = simulator
        self._layout = layout

    def simulate(self, request: LessonSimulationRequest) -> LessonSimulationResult:
        directory = self._layout.simulator_dir(request.trajectory_id)
        response = directory / f"d{request.day:02d}_response.json"
        if response.exists():
            return self._sim.read_response(response, request)
        req = directory / f"d{request.day:02d}_request.json"
        if not req.exists():
            req = self._sim.write_request(request, directory)
        raise SimulationPending(f"awaiting {response.name}", request_path=str(req))


def _safe(identifier: str) -> str:
    if not _SAFE_ID.match(identifier):
        raise ValueError(f"unsafe identifier for a path: {identifier!r}")
    return identifier


# --------------------------------------------------------------------------------------------
# Layout
# --------------------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class RunLayout:
    root: Path

    @property
    def schedule_path(self) -> Path:
        return self.root / "schedule" / "schedule_v1.json"

    @property
    def schedule_fingerprint_path(self) -> Path:
        return self.root / "schedule" / "schedule_v1.fingerprint.json"

    @property
    def trajectories_dir(self) -> Path:
        return self.root / "trajectories"

    def trajectory_dir(self, tid: str) -> Path:
        return self.trajectories_dir / _safe(tid)

    def simulator_dir(self, tid: str) -> Path:
        return self.root / "simulator" / _safe(tid)

    def state_path(self, tid: str, day: int) -> Path:
        return self.simulator_dir(tid) / f"state_d{day:02d}.json"

    def predictions_path(self, model: str, tid: str) -> Path:
        return self.root / "predictions" / _safe(model) / f"{_safe(tid)}.jsonl"

    @property
    def ledger_dir(self) -> Path:
        return self.root / "ledger"

    @property
    def evaluation_dir(self) -> Path:
        return self.root / "evaluation"

    def associations_partial_path(self, tid: str) -> Path:
        return self.evaluation_dir / "associations_by_trajectory" / f"{_safe(tid)}.jsonl"

    @property
    def associations_path(self) -> Path:
        return self.evaluation_dir / "associations.jsonl"

    @property
    def execution_ledger_path(self) -> Path:
        return self.root / "execution_ledger.json"

    @property
    def concurrency_report_path(self) -> Path:
        return self.ledger_dir / "concurrency_last_run.json"


# --------------------------------------------------------------------------------------------
# Schedule (exogenous, built before any prediction)
# --------------------------------------------------------------------------------------------


def validate_plans(tid: str, plans: Sequence[LessonPlan]) -> None:
    for i, plan in enumerate(plans, start=1):
        if plan.trajectory_id != tid or plan.day != i or plan.lesson_id != lesson_id(tid, i):
            raise ScheduleMismatch(f"{tid}: plan {i} has inconsistent coordinates")
        positions = [s.position for s in plan.slots]
        if not positions or positions != sorted(set(positions)):
            raise ScheduleMismatch(f"{tid} day {i}: slot positions must be strictly increasing")
        for slot in plan.slots:
            if slot.target_subject not in plan.sampled_subjects:
                raise ScheduleMismatch(f"{tid} day {i}: slot subject not sampled")
            if slot.target_subject not in slot.all_tags:
                raise ScheduleMismatch(f"{tid} day {i}: target subject not in slot tags")


def trajectory_schedule_fingerprint(plans: Sequence[LessonPlan]) -> str:
    return fingerprint([plain(p) for p in plans])


def build_schedule(
    sampler: SubjectSampler, trajectory_ids: Sequence[str], *, seed: int
) -> dict[str, tuple[LessonPlan, ...]]:
    out: dict[str, tuple[LessonPlan, ...]] = {}
    for tid in sorted(set(trajectory_ids)):
        plans = tuple(sampler.schedule(_safe(tid), seed))
        validate_plans(tid, plans)
        out[tid] = plans
    return out


def schedule_document(plans: Mapping[str, Sequence[LessonPlan]], *, seed: int) -> dict[str, Any]:
    return {
        "version": SCHEDULE_VERSION,
        "contract": CONTRACT_VERSION,
        "seed": seed,
        "trajectories": {tid: [plain(p) for p in plans[tid]] for tid in sorted(plans)},
        "trajectory_fingerprints": {
            tid: trajectory_schedule_fingerprint(plans[tid]) for tid in sorted(plans)
        },
    }


def write_schedule(
    layout: RunLayout, plans: Mapping[str, Sequence[LessonPlan]], *, seed: int
) -> str:
    """Freeze the schedule (idempotent); refuses to overwrite a different frozen schedule."""
    doc = schedule_document(plans, seed=seed)
    fp = fingerprint(doc)
    if layout.schedule_fingerprint_path.exists():
        stored = json.loads(layout.schedule_fingerprint_path.read_text("utf-8"))
        if stored.get("schedule_sha256") != fp:
            raise ScheduleMismatch("a different schedule is already frozen in this run")
        return fp
    text = canonical_json(doc)
    atomic_write_text(layout.schedule_path, text)
    atomic_write_text(
        layout.schedule_fingerprint_path,
        canonical_json({"schedule_sha256": fp, "version": SCHEDULE_VERSION, "seed": seed}),
    )
    return fp


def load_schedule(
    layout: RunLayout, sampler: SubjectSampler
) -> tuple[dict[str, tuple[LessonPlan, ...]], int, str]:
    """Reconstruct the frozen schedule deterministically and check its fingerprint."""
    stored = json.loads(layout.schedule_fingerprint_path.read_text("utf-8"))
    frozen = json.loads(layout.schedule_path.read_text("utf-8"))
    seed = int(frozen["seed"])
    plans = build_schedule(sampler, list(frozen["trajectories"]), seed=seed)
    fp = fingerprint(schedule_document(plans, seed=seed))
    if fp != stored["schedule_sha256"] or fingerprint(frozen) != fp:
        raise ScheduleMismatch("reconstructed schedule fingerprint differs from the frozen one")
    return plans, seed, fp


# --------------------------------------------------------------------------------------------
# Generation phase
# --------------------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class TrajectorySpec:
    trajectory_id: str
    profile_id: str
    n_days: int
    initial_state: Mapping[str, Any] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class GenerationComponents:
    bank: ExerciseBank
    simulator: LessonSimulator
    corrector: Corrector
    usage_sink: UsageSink | None = None


GenerationState = Literal["SEALED", "COMPLETE", "IN_PROGRESS", "NEEDS_EXTERNAL"]


@dataclass(frozen=True, slots=True)
class GenerationStatus:
    trajectory_id: str
    status: GenerationState
    completed_days: int
    n_days: int
    generated_days: tuple[int, ...] = ()
    pending_day: int | None = None
    detail: str = ""
    seal_id: str | None = None


def round_half_up(value: float) -> int:
    return int(value + 0.5) if value >= 0 else -int(-value + 0.5)


def public_event_tags(
    bank: ExerciseBank, slot: ExerciseSlot, eligible: Sequence[str]
) -> tuple[str, ...]:
    """Tags carried by the public event: ONLY eligible subject tags (coordinator decision).

    Uses the bank's ``eligible_tags(exercise_id)`` when it exists (W1 ``StapleExerciseBank``),
    otherwise filters the slot's approved tags by the frozen eligible list. The result must be
    sorted, unique, eligible and contain the target subject."""
    getter = getattr(bank, "eligible_tags", None)
    allowed = set(eligible)
    if callable(getter):
        tags = tuple(str(t) for t in getter(slot.exercise_id))
    else:
        tags = tuple(t for t in slot.all_tags if t in allowed)
    if list(tags) != sorted(set(tags)) or not set(tags) <= allowed:
        raise IntegrityViolation(f"{slot.exercise_id}: eligible tags not sorted/unique/eligible")
    if slot.target_subject not in tags:
        raise IntegrityViolation(f"{slot.exercise_id}: target subject not in eligible tags")
    return tags


def build_lesson_events(
    plan: LessonPlan,
    responses: Sequence[SimulatedResponse],
    corrections: Sequence[CorrectionResult],
    event_tags: Sequence[tuple[str, ...]] | None = None,
) -> tuple[HistoricalEvent, ...]:
    """Public events of one lesson. ``t`` starts at the lesson start and advances by the
    rounded SIMULATED duration plus ``ATTEMPT_GAP_S`` per attempt. ``event_tags`` (one tuple
    per slot, eligible tags only) defaults to the slot tags."""
    t = lesson_start_seconds(plan.day)
    tags = list(event_tags) if event_tags is not None else [s.all_tags for s in plan.slots]
    events = []
    for slot, resp, corr, slot_tags in zip(plan.slots, responses, corrections, tags, strict=True):
        events.append(
            HistoricalEvent(
                event_id=event_id(plan.lesson_id, slot.position),
                trajectory_id=plan.trajectory_id,
                lesson_id=plan.lesson_id,
                day=plan.day,
                position=slot.position,
                t_seconds=t,
                target_subject=slot.target_subject,
                all_tags=slot_tags,
                exercise_id=slot.exercise_id,
                y=_Y[corr.outcome_status],
                outcome_status=corr.outcome_status,
                duration_s=resp.duration_s,
            )
        )
        t += round_half_up(resp.duration_s) + ATTEMPT_GAP_S
    return tuple(events)


def open_trajectory_store(
    layout: RunLayout,
    spec: TrajectorySpec,
    plans: Sequence[LessonPlan],
    comps: GenerationComponents,
) -> TrajectoryStore:
    if len(plans) != spec.n_days:
        raise ScheduleMismatch(f"{spec.trajectory_id}: {len(plans)} plans for {spec.n_days} days")
    validate_plans(spec.trajectory_id, plans)
    meta = TrajectoryMeta(
        trajectory_id=spec.trajectory_id,
        profile_id=spec.profile_id,
        n_days=spec.n_days,
        eligible_subject_ids=tuple(sorted(set(comps.bank.eligible_subjects()))),
        schedule_fingerprint=trajectory_schedule_fingerprint(plans),
        bank_fingerprint=comps.bank.bank_fingerprint,
        corrector_version=comps.corrector.version,
    )
    store = TrajectoryStore.create(layout.trajectory_dir(spec.trajectory_id), meta)
    state0 = layout.state_path(spec.trajectory_id, 0)
    initial = canonical_json(plain(spec.initial_state))
    if state0.exists():
        if state0.read_text("utf-8") != initial:
            raise IntegrityViolation(f"{spec.trajectory_id}: initial private state changed")
    else:
        atomic_write_text(state0, initial)
    return store


def _validate_result(plan: LessonPlan, result: LessonSimulationResult) -> None:
    if result.trajectory_id != plan.trajectory_id or result.day != plan.day:
        raise IntegrityViolation(f"{plan.lesson_id}: simulator answered another lesson")
    got = [(r.position, r.exercise_id) for r in result.responses]
    want = [(s.position, s.exercise_id) for s in plan.slots]
    if got != want:
        raise IntegrityViolation(f"{plan.lesson_id}: responses do not match the planned slots")


def _generate_day(
    layout: RunLayout,
    store: TrajectoryStore,
    spec: TrajectorySpec,
    plan: LessonPlan,
    comps: GenerationComponents,
) -> None:
    """Simulate, correct and atomically append one lesson. Raises ``SimulationPending``."""
    tid, day = spec.trajectory_id, plan.day
    if day != store.completed_days() + 1:
        raise IntegrityViolation(f"{tid}: day {day} is not the next day to generate")
    prev = layout.state_path(tid, day - 1)
    if not prev.exists():
        raise IntegrityViolation(f"{tid}: missing private state before day {day}")
    state = json.loads(prev.read_text("utf-8"))
    items = tuple(comps.bank.item(s.exercise_id) for s in plan.slots)
    for slot, item in zip(plan.slots, items, strict=True):
        if item.exercise_id != slot.exercise_id:
            raise IntegrityViolation(f"{plan.lesson_id}: bank returned another item")
    request = LessonSimulationRequest(
        trajectory_id=tid,
        profile_id=spec.profile_id,
        day=day,
        plan=plan,
        items=items,
        private_state=state,
        own_history=store.events(),
    )
    result = comps.simulator.simulate(request)
    _validate_result(plan, result)
    corrections = tuple(
        comps.corrector.correct(item, resp.response_text)
        for item, resp in zip(items, result.responses, strict=True)
    )
    for item, corr in zip(items, corrections, strict=True):
        if corr.exercise_id != item.exercise_id:
            raise IntegrityViolation(f"{plan.lesson_id}: correction for another exercise")
    eligible = store.meta.eligible_subject_ids
    tags = [public_event_tags(comps.bank, slot, eligible) for slot in plan.slots]
    events = build_lesson_events(plan, result.responses, corrections, tags)
    sim_dir = layout.simulator_dir(tid)
    state_after = canonical_json(plain(result.private_state_after))
    atomic_write_text(layout.state_path(tid, day), state_after)
    atomic_write_text(
        sim_dir / f"d{day:02d}_corrections.json",
        canonical_json({"corrections": plain(corrections), "provenance": plain(result.provenance)}),
    )
    if comps.usage_sink is not None:  # before append: an idempotent key makes re-runs harmless
        comps.usage_sink(
            f"SIMULATOR/{tid}/d{day:02d}",
            result.usage,
            {"trajectory_id": tid, "day": day, "model_id": str(result.provenance.get("model", ""))},
        )
    store.append_lesson(day, events)


def generate_trajectory(
    layout: RunLayout,
    spec: TrajectorySpec,
    plans: Sequence[LessonPlan],
    comps: GenerationComponents,
    *,
    max_days: int | None = None,
    seal: bool = True,
) -> GenerationStatus:
    """Generate (or resume) one trajectory from its last completed day. Completed days are
    never regenerated. File-based simulators yield ``NEEDS_EXTERNAL`` for the pending day."""
    store = open_trajectory_store(layout, spec, plans, comps)
    tid = spec.trajectory_id
    if store.is_sealed():
        doc = store.verify_seal()
        return GenerationStatus(
            tid, "SEALED", store.completed_days(), spec.n_days, seal_id=str(doc["seal_id"])
        )
    last = spec.n_days if max_days is None else min(spec.n_days, max_days)
    generated: list[int] = []
    for day in range(store.completed_days() + 1, last + 1):
        try:
            _generate_day(layout, store, spec, plans[day - 1], comps)
        except SimulationPending as pending:
            return GenerationStatus(
                tid,
                "NEEDS_EXTERNAL",
                store.completed_days(),
                spec.n_days,
                tuple(generated),
                pending_day=day,
                detail=str(pending),
            )
        generated.append(day)
    if store.completed_days() == spec.n_days:
        if seal:
            doc = store.seal()
            return GenerationStatus(
                tid,
                "SEALED",
                spec.n_days,
                spec.n_days,
                tuple(generated),
                seal_id=str(doc["seal_id"]),
            )
        return GenerationStatus(tid, "COMPLETE", spec.n_days, spec.n_days, tuple(generated))
    return GenerationStatus(
        tid, "IN_PROGRESS", store.completed_days(), spec.n_days, tuple(generated)
    )


# --------------------------------------------------------------------------------------------
# Prediction persistence (append-only, idempotent)
# --------------------------------------------------------------------------------------------


def prediction_to_dict(record: PredictionRecord) -> dict[str, Any]:
    result: dict[str, Any] = plain(record)
    return result


def _float_map(value: Any) -> dict[str, float] | None:
    if value is None:
        return None
    return {str(k): float(v) for k, v in dict(value).items()}


def prediction_from_dict(data: Mapping[str, Any]) -> PredictionRecord:
    return PredictionRecord(
        snapshot_id=str(data["snapshot_id"]),
        trajectory_id=str(data["trajectory_id"]),
        day=int(data["day"]),
        model_key=data["model_key"],
        model_id=str(data["model_id"]),
        model_version=str(data["model_version"]),
        eligible_subject_ids=tuple(str(s) for s in data["eligible_subject_ids"]),
        status=data["status"],
        ordered_subject_ids=tuple(str(s) for s in data["ordered_subject_ids"]),
        score_semantics=data["score_semantics"],
        risk_by_subject=_float_map(data["risk_by_subject"]),
        raw_scores=_float_map(data["raw_scores"]),
        usage=usage_from_dict(data["usage"]),
        latency_ms=float(data["latency_ms"]),
        failure_detail=data.get("failure_detail"),
        raw_response_sha256=tuple(str(s) for s in data.get("raw_response_sha256", ())),
        adapter_config_fingerprint=str(data.get("adapter_config_fingerprint", "")),
    )


@dataclass(frozen=True, slots=True)
class StoredPrediction:
    attempt: int
    record: PredictionRecord


class PredictionStore:
    """``predictions/<MODEL>/<tid>.jsonl``: one line per attempt, never rewritten or deleted.
    The effective record of (model, tid, day) is its latest attempt."""

    def __init__(self, layout: RunLayout) -> None:
        self._layout = layout
        self._guard = threading.Lock()
        self._locks: dict[tuple[str, str], threading.Lock] = {}
        self._index: dict[tuple[str, str], dict[int, list[StoredPrediction]]] = {}

    def _lock_for(self, model: str, tid: str) -> threading.Lock:
        with self._guard:
            return self._locks.setdefault((model, tid), threading.Lock())

    def _load(self, model: str, tid: str) -> dict[int, list[StoredPrediction]]:
        idx = self._index.get((model, tid))
        if idx is None:
            rows, _torn = read_jsonl(self._layout.predictions_path(model, tid))
            idx = {}
            for row in rows:
                sp = StoredPrediction(int(row["attempt"]), prediction_from_dict(row["record"]))
                if sp.record.model_key != model or sp.record.trajectory_id != tid:
                    raise IntegrityViolation(f"foreign record in {model}/{tid}")
                idx.setdefault(sp.record.day, []).append(sp)
            self._index[(model, tid)] = idx
        return idx

    def day_history(self, model: str, tid: str, day: int) -> tuple[StoredPrediction, ...]:
        with self._lock_for(model, tid):
            return tuple(self._load(model, tid).get(day, ()))

    def append(self, record: PredictionRecord, attempt: int) -> None:
        model, tid = record.model_key, record.trajectory_id
        with self._lock_for(model, tid):
            idx = self._load(model, tid)
            hist = idx.get(record.day, [])
            if any(sp.record.status == "OK" for sp in hist):
                raise IntegrityViolation(f"{model}/{tid}/d{record.day}: already has an OK record")
            if hist and attempt != hist[-1].attempt + 1 or not hist and attempt != 1:
                raise IntegrityViolation(f"{model}/{tid}/d{record.day}: attempt {attempt} gap")
            line = canonical_json(
                {"engine": ENGINE_VERSION, "attempt": attempt, "record": prediction_to_dict(record)}
            )
            append_line_durable(self._layout.predictions_path(model, tid), line)
            idx.setdefault(record.day, []).append(StoredPrediction(attempt, record))


# --------------------------------------------------------------------------------------------
# Replay / live runtime
# --------------------------------------------------------------------------------------------

RETRYABLE_DEFAULT: frozenset[str] = frozenset({"FAILED", "INVALID_OUTPUT"})


@dataclass(frozen=True, slots=True)
class ReplayConfig:
    concurrency: Mapping[str, int] = field(default_factory=lambda: {"P": 1, "JEV": 2, "QWEN": 2})
    """Per-provider maximum concurrent calls (shared across trajectories)."""
    trajectory_workers: int = 1
    retry_failed: bool = False
    """Explicit policy: retry the latest failed attempt (never deletes it)."""
    retry_statuses: frozenset[str] = RETRYABLE_DEFAULT
    max_attempts: int = 3


def failed_record(
    adapter: Any,
    snapshot: HistorySnapshot,
    status: PredictionStatus,
    detail: str,
    *,
    latency_ms: float = 0.0,
    usage: UsageRecord | None = None,
) -> PredictionRecord:
    key: ModelKey = adapter.model_key
    return PredictionRecord(
        snapshot_id=snapshot.snapshot_id,
        trajectory_id=snapshot.trajectory_id,
        day=snapshot.as_of_day,
        model_key=key,
        model_id=str(adapter.model_id),
        model_version=str(adapter.model_version),
        eligible_subject_ids=snapshot.eligible_subject_ids,
        status=status,
        ordered_subject_ids=(),
        score_semantics="NONE",
        risk_by_subject=None,
        raw_scores=None,
        usage=usage or UsageRecord(component=key, category="COMPETITOR"),
        latency_ms=latency_ms,
        failure_detail=detail,
    )


def _guarded_predict(
    adapter: Any,
    snapshot: HistorySnapshot,
    semaphore: threading.BoundedSemaphore,
    recorder: ConcurrencyRecorder,
) -> PredictionRecord:
    with semaphore:
        start = time.perf_counter()
        try:
            record: PredictionRecord = adapter.predict(snapshot)
        except Exception as exc:  # adapters must not raise; contain it as an explicit failure
            end = time.perf_counter()
            recorder.record_call(
                adapter.model_key,
                start,
                end,
                label=f"{snapshot.trajectory_id}/d{snapshot.as_of_day:02d}",
                ok=False,
            )
            return failed_record(
                adapter,
                snapshot,
                "FAILED",
                f"engine-contained {type(exc).__name__}: {exc}",
                latency_ms=(end - start) * 1000.0,
            )
        end = time.perf_counter()
        recorder.record_call(
            adapter.model_key,
            start,
            end,
            label=f"{snapshot.trajectory_id}/d{snapshot.as_of_day:02d}",
            ok=record.status == "OK",
        )
    problems = []
    if record.snapshot_id != snapshot.snapshot_id:
        problems.append("snapshot_id")
    if record.trajectory_id != snapshot.trajectory_id or record.day != snapshot.as_of_day:
        problems.append("coordinates")
    if record.model_key != adapter.model_key:
        problems.append("model_key")
    if record.eligible_subject_ids != snapshot.eligible_subject_ids:
        problems.append("eligible_subject_ids")
    if problems:
        return failed_record(
            adapter,
            snapshot,
            "INVALID_OUTPUT",
            f"engine-validation mismatch: {','.join(problems)}",
            latency_ms=record.latency_ms,
            usage=record.usage,
        )
    return record


class _Runtime:
    def __init__(
        self,
        layout: RunLayout,
        adapters: Sequence[Any],
        config: ReplayConfig,
        recorder: ConcurrencyRecorder,
    ) -> None:
        keys = [a.model_key for a in adapters]
        if len(set(keys)) != len(keys) or any(k not in MODEL_KEYS for k in keys):
            raise ValueError(f"adapters must have distinct model keys in {MODEL_KEYS}")
        self.layout = layout
        self.adapters = sorted(adapters, key=lambda a: MODEL_KEYS.index(a.model_key))
        self.config = config
        self.recorder = recorder
        limits = {k: max(1, int(config.concurrency.get(k, 1))) for k in keys}
        self.semaphores = {k: threading.BoundedSemaphore(v) for k, v in limits.items()}
        self.pool = ThreadPoolExecutor(
            max_workers=max(1, sum(limits.values())), thread_name_prefix="lp-predict"
        )
        self.predictions = PredictionStore(layout)
        self._count_lock = threading.Lock()
        self.counts: dict[str, dict[str, int]] = {k: {} for k in keys}

    def count(self, model: str, what: str) -> None:
        with self._count_lock:
            self.counts[model][what] = self.counts[model].get(what, 0) + 1

    def wants_run(self, history: Sequence[StoredPrediction]) -> bool:
        if not history:
            return True
        last = history[-1]
        if last.record.status == "OK":
            return False
        return (
            self.config.retry_failed
            and last.record.status in self.config.retry_statuses
            and last.attempt < self.config.max_attempts
        )

    def close(self) -> None:
        self.pool.shutdown(wait=True)


@contextmanager
def _runtime(
    layout: RunLayout, adapters: Sequence[Any], config: ReplayConfig, recorder: ConcurrencyRecorder
) -> Iterator[_Runtime]:
    rt = _Runtime(layout, adapters, config, recorder)
    try:
        yield rt
    finally:
        rt.close()


def _predict_day(rt: _Runtime, access: HistoryAccess, day: int) -> list[PredictionRecord]:
    """Run missing predictions concurrently on ONE snapshot and persist them (commit barrier).
    Returns the effective record per adapter in MODEL_KEYS order."""
    tid = access.trajectory_id
    snapshot = access.snapshot(day)
    effective: dict[str, PredictionRecord] = {}
    jobs: list[tuple[Any, int, Future[PredictionRecord]]] = []
    with rt.recorder.batch(f"{tid}/d{day:02d}"):
        for adapter in rt.adapters:
            history = rt.predictions.day_history(adapter.model_key, tid, day)
            for sp in history:
                if sp.record.snapshot_id != snapshot.snapshot_id:
                    raise IntegrityViolation(
                        f"{adapter.model_key}/{tid}/d{day}: stored prediction was made on "
                        "another snapshot (history changed after prediction)"
                    )
            if rt.wants_run(history):
                attempt = history[-1].attempt + 1 if history else 1
                fut = rt.pool.submit(
                    _guarded_predict,
                    adapter,
                    snapshot,
                    rt.semaphores[adapter.model_key],
                    rt.recorder,
                )
                jobs.append((adapter, attempt, fut))
            else:
                effective[adapter.model_key] = history[-1].record
                rt.count(adapter.model_key, "reused")
        for adapter, attempt, fut in jobs:  # deterministic persist order
            record = fut.result()
            rt.predictions.append(record, attempt)
            effective[adapter.model_key] = record
            rt.count(adapter.model_key, f"computed_{record.status}")
            if attempt > 1:
                rt.count(adapter.model_key, "retries")
    return [effective[a.model_key] for a in rt.adapters]


def build_associations(
    profile_id: str,
    day_events: Sequence[HistoricalEvent],
    records: Sequence[PredictionRecord],
) -> list[EvaluationAssociation]:
    """Join each pre-lesson prediction to every observed exercise of that lesson. Both
    exercises of a subject share the same prediction; failed predictions yield associations
    with ``risk=None``/``rank_position=None`` and their explicit status."""
    out: list[EvaluationAssociation] = []
    for rec in records:
        ok = rec.status == "OK"
        ranks = {s: i + 1 for i, s in enumerate(rec.ordered_subject_ids)} if ok else {}
        for e in day_events:
            if e.day != rec.day or e.trajectory_id != rec.trajectory_id:
                raise IntegrityViolation("association across lessons")
            s = e.target_subject
            risk = rec.risk_by_subject.get(s) if ok and rec.risk_by_subject is not None else None
            raw = rec.raw_scores.get(s) if ok and rec.raw_scores is not None else None
            out.append(
                EvaluationAssociation(
                    trajectory_id=e.trajectory_id,
                    profile_id=profile_id,
                    day=e.day,
                    lesson_id=e.lesson_id,
                    event_id=e.event_id,
                    exercise_id=e.exercise_id,
                    subject_id=s,
                    y=e.y,
                    model_key=rec.model_key,
                    snapshot_id=rec.snapshot_id,
                    prediction_status=rec.status,
                    risk=risk,
                    raw_score=raw,
                    rank_position=ranks.get(s),
                    n_ranked=len(rec.ordered_subject_ids),
                )
            )
    return out


def _write_trajectory_associations(
    layout: RunLayout, tid: str, by_day: Mapping[int, Sequence[EvaluationAssociation]]
) -> None:
    lines = [canonical_json(plain(a)) for d in sorted(by_day) for a in by_day[d]]
    atomic_write_text(layout.associations_partial_path(tid), "".join(x + "\n" for x in lines))


def finalize_associations(layout: RunLayout) -> int:
    """Merge per-trajectory association files (sorted by trajectory id) atomically."""
    parts_dir = layout.associations_partial_path("x").parent
    texts = []
    n = 0
    for path in sorted(parts_dir.glob("*.jsonl")) if parts_dir.exists() else []:
        text = path.read_text("utf-8")
        n += text.count("\n")
        texts.append(text)
    atomic_write_text(layout.associations_path, "".join(texts))
    return n


@dataclass(frozen=True, slots=True)
class RunSummary:
    mode: Literal["REPLAY", "LIVE"]
    trajectories: Mapping[str, GenerationStatus | str]
    counts: Mapping[str, Mapping[str, int]]
    n_associations: int
    concurrency: Mapping[str, Any]


def _run_trajectories(
    workers: int, items: Sequence[Any], fn: Callable[[Any], tuple[str, Any]]
) -> dict[str, Any]:
    if workers <= 1 or len(items) <= 1:
        return dict(fn(i) for i in items)
    with ThreadPoolExecutor(max_workers=workers, thread_name_prefix="lp-traj") as outer:
        return dict(outer.map(fn, items))


def replay_predictions(
    layout: RunLayout,
    trajectory_ids: Sequence[str],
    adapters: Sequence[Any],
    config: ReplayConfig | None = None,
    *,
    recorder: ConcurrencyRecorder | None = None,
) -> RunSummary:
    """Prequential replay over SEALED trajectories (see module docstring)."""
    cfg = config or ReplayConfig()
    rec = recorder or ConcurrencyRecorder()

    def one(tid: str) -> tuple[str, str]:
        store = TrajectoryStore.open(layout.trajectory_dir(tid))
        access = HistoryAccess(store, require_seal=True)
        by_day: dict[int, list[EvaluationAssociation]] = {}
        for day in range(1, store.meta.n_days + 1):
            records = _predict_day(rt, access, day)
            # commit barrier passed: only now are this day's outcomes read
            by_day[day] = build_associations(
                store.meta.profile_id, store.lesson_events(day), records
            )
            _write_trajectory_associations(layout, tid, by_day)
        return tid, "REPLAYED"

    with _runtime(layout, adapters, cfg, rec) as rt, rec.batch("replay-total"):
        results = _run_trajectories(cfg.trajectory_workers, sorted(set(trajectory_ids)), one)
    n = finalize_associations(layout)
    report = rec.report()
    atomic_write_text(layout.concurrency_report_path, canonical_json(report))
    return RunSummary("REPLAY", results, rt.counts, n, report)


def run_live(
    layout: RunLayout,
    specs: Sequence[TrajectorySpec],
    plans_by_tid: Mapping[str, Sequence[LessonPlan]],
    comps: GenerationComponents,
    adapters: Sequence[Any],
    config: ReplayConfig | None = None,
    *,
    seal: bool = True,
    recorder: ConcurrencyRecorder | None = None,
) -> RunSummary:
    """Interleaved mode: predict -> persist -> simulate -> correct -> append, per day."""
    cfg = config or ReplayConfig()
    rec = recorder or ConcurrencyRecorder()

    def one(spec: TrajectorySpec) -> tuple[str, GenerationStatus]:
        tid = spec.trajectory_id
        plans = plans_by_tid[tid]
        store = open_trajectory_store(layout, spec, plans, comps)
        access = HistoryAccess(store, require_seal=False)
        by_day: dict[int, list[EvaluationAssociation]] = {}
        generated: list[int] = []
        for day in range(1, spec.n_days + 1):
            records = _predict_day(rt, access, day)  # persisted before the lesson happens
            if day > store.completed_days():
                try:
                    _generate_day(layout, store, spec, plans[day - 1], comps)
                except SimulationPending as pending:
                    return tid, GenerationStatus(
                        tid,
                        "NEEDS_EXTERNAL",
                        store.completed_days(),
                        spec.n_days,
                        tuple(generated),
                        pending_day=day,
                        detail=str(pending),
                    )
                generated.append(day)
            by_day[day] = build_associations(spec.profile_id, store.lesson_events(day), records)
            _write_trajectory_associations(layout, tid, by_day)
        if seal:
            doc = store.seal()
            return tid, GenerationStatus(
                tid,
                "SEALED",
                spec.n_days,
                spec.n_days,
                tuple(generated),
                seal_id=str(doc["seal_id"]),
            )
        return tid, GenerationStatus(tid, "COMPLETE", spec.n_days, spec.n_days, tuple(generated))

    with _runtime(layout, adapters, cfg, rec) as rt, rec.batch("live-total"):
        results = _run_trajectories(
            cfg.trajectory_workers, sorted(specs, key=lambda s: s.trajectory_id), one
        )
    n = finalize_associations(layout)
    report = rec.report()
    atomic_write_text(layout.concurrency_report_path, canonical_json(report))
    return RunSummary("LIVE", results, rt.counts, n, report)


# --------------------------------------------------------------------------------------------
# Execution ledger
# --------------------------------------------------------------------------------------------


def _checkpoint(layout: RunLayout, store: TrajectoryStore) -> str:
    if store.is_sealed():
        return "SEALED"
    done = store.completed_days()
    if done == store.meta.n_days:
        return "COMPLETE_UNSEALED"
    sim = layout.simulator_dir(store.trajectory_id)
    nxt = done + 1
    if (sim / f"d{nxt:02d}_request.json").exists() and not (
        sim / f"d{nxt:02d}_response.json"
    ).exists():
        return "NEEDS_EXTERNAL"
    return "IN_PROGRESS" if done else "NOT_STARTED"


def _prediction_summary(
    layout: RunLayout,
    access: HistoryAccess,
    completed: int,
    model: str,
    pricing: InfraPricing,
    violations: list[str],
) -> dict[str, Any] | None:
    tid = access.trajectory_id
    path = layout.predictions_path(model, tid)
    if not path.exists():
        return None
    rows, torn = read_jsonl(path)
    if torn:
        violations.append(f"{model}: torn trailing prediction line ({torn} bytes)")
    by_day: dict[int, list[StoredPrediction]] = {}
    usages: list[UsageRecord] = []
    for row in rows:
        sp = StoredPrediction(int(row["attempt"]), prediction_from_dict(row["record"]))
        by_day.setdefault(sp.record.day, []).append(sp)
        usages.append(sp.record.usage)
    statuses: dict[str, int] = {}
    for day, hist in sorted(by_day.items()):
        if day > min(completed + 1, access.meta.n_days):
            violations.append(f"{model}/d{day}: prediction without a complete prefix")
            continue
        snap_id = access.snapshot(day).snapshot_id
        if any(sp.record.snapshot_id != snap_id for sp in hist):
            violations.append(f"{model}/d{day}: snapshot_id mismatch with recomputed prefix")
        if sum(sp.record.status == "OK" for sp in hist) > 1:
            violations.append(f"{model}/d{day}: more than one OK record")
        if [sp.attempt for sp in hist] != list(range(1, len(hist) + 1)):
            violations.append(f"{model}/d{day}: attempt numbering gap")
        last = hist[-1].record.status
        statuses[last] = statuses.get(last, 0) + 1
    totals = aggregate_usages(usages).as_dict()
    out: dict[str, Any] = {
        "days_with_prediction": len(by_day),
        "inference_attempts": len(rows),
        "retries": sum(1 for r in rows if int(r["attempt"]) > 1),
        "effective_status_counts": dict(sorted(statuses.items())),
        "ok_days": statuses.get("OK", 0),
        "failed_days": sum(v for k, v in statuses.items() if k != "OK"),
        "usage_totals_all_attempts": totals,
    }
    if model == "P":
        estimates = [p_equivalent_from_usage(u, pricing) for u in usages]
        measured = [e for e in estimates if e is not None]
        out["p_equivalent_infra"] = {
            "kind": "ESTIMATED_EQUIVALENT",
            "pricing_status": pricing.status,
            "cost_usd_estimated": sum(e.cost_usd_estimated for e in measured),
            "n_measured": len(measured),
            "n_unmeasured": len(estimates) - len(measured),
            "basis": pricing.basis,
        }
    return out


def build_execution_ledger(
    layout: RunLayout,
    *,
    model_keys: Sequence[str] = MODEL_KEYS,
    pricing: InfraPricing = DEFAULT_INFRA_PRICING,
) -> dict[str, Any]:
    """Recompute the execution ledger from the persisted artifacts (crash-consistent)."""
    trajectories: dict[str, Any] = {}
    tdirs = (
        sorted(p for p in layout.trajectories_dir.glob("*") if p.is_dir())
        if (layout.trajectories_dir.exists())
        else []
    )
    for tdir in tdirs:
        tid = tdir.name
        violations: list[str] = []
        entry: dict[str, Any] = {"trajectory_id": tid}
        try:
            store = TrajectoryStore.open(tdir)
        except (IntegrityViolation, FileNotFoundError, KeyError, ValueError) as exc:
            entry.update(checkpoint="UNREADABLE", integrity_violations=[str(exc)])
            trajectories[tid] = entry
            continue
        seal_id = None
        if store.is_sealed():
            try:
                seal_id = store.verify_seal()["seal_id"]
            except IntegrityViolation as exc:
                violations.append(str(exc))
        events = store.events()
        done = store.completed_days()
        access = HistoryAccess(store, require_seal=False)
        ctx_days = range(1, min(done + 1, store.meta.n_days) + 1)
        context_chars = [len(serialize_history(access.snapshot(d))) for d in ctx_days]
        preds = {}
        for m in model_keys:
            summary = _prediction_summary(layout, access, done, m, pricing, violations)
            if summary is not None:
                preds[m] = summary
        entry.update(
            profile_id=store.meta.profile_id,
            n_days_planned=store.meta.n_days,
            completed_days=done,
            lessons=done,
            events=len(events),
            valid_outcomes=sum(1 for e in events if e.y is not None),
            not_assessable=sum(1 for e in events if e.y is None),
            checkpoint=_checkpoint(layout, store),
            seal_id=seal_id,
            context_chars_by_day=context_chars,
            context_chars_max=max(context_chars, default=0),
            predictions=preds,
            integrity_violations=violations,
        )
        trajectories[tid] = entry
    ledger_entries = (
        read_ledger_entries(layout.ledger_dir)
        if (layout.ledger_dir / JsonlBudgetLedger.USAGE).exists()
        else []
    )
    budget_path = layout.ledger_dir / JsonlBudgetLedger.BUDGET
    budget = json.loads(budget_path.read_text("utf-8")) if budget_path.exists() else None
    sqlite_v2 = (layout.ledger_dir / "budget-v2.sqlite3").exists()
    return {
        "version": ENGINE_VERSION,
        "contract": CONTRACT_VERSION,
        "trajectories": trajectories,
        "ledger_usage_by_component": aggregate_usage(ledger_entries, ("component",)),
        "ledger_competitor_vs_shared": competitor_vs_shared(ledger_entries),
        "budget": budget,
        "budget_ledger_v2": (
            read_budget_summary(layout.ledger_dir / "budget-v2.sqlite3") if sqlite_v2 else None
        ),
        "remaining_budget_usd": (
            {c: v["remaining_usd"] for c, v in budget["components"].items()} if budget else None
        ),
        "infra_pricing": plain(pricing),
        "n_integrity_violations": sum(
            len(t.get("integrity_violations", [])) for t in trajectories.values()
        ),
    }


def write_execution_ledger(layout: RunLayout, **kwargs: Any) -> dict[str, Any]:
    doc = build_execution_ledger(layout, **kwargs)
    atomic_write_text(layout.execution_ledger_path, canonical_json(doc))
    return doc


# --------------------------------------------------------------------------------------------
# CLI wiring context
# --------------------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class WiringContext:
    """Single argument passed to every component factory resolved by ``scripts/lp_run.py``."""

    run_dir: Path
    options: Mapping[str, Any] = field(default_factory=dict)
    bank: Any = None
    ledger: JsonlBudgetLedger | SQLiteBudgetLedger | None = None
    profile_id: str | None = None
    trajectory_id: str | None = None
