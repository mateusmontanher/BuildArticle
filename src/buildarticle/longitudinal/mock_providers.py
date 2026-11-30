"""Deterministic, fully synthetic fakes for engine/ledger tests and CLI dry runs (W6/W8).

Nothing here touches STAPLE, SLAM or any provider. All exercise texts are synthetic. The fakes
implement only the Protocols of ``contracts.py`` (plus the engine's ``LessonSimulator``) and are
deterministic functions of their inputs, so live vs decoupled and sequential vs parallel runs
must produce byte-identical artifacts.
"""

from __future__ import annotations

import json
import random
import threading
import time
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import TYPE_CHECKING, Any

from buildarticle.longitudinal.contracts import (
    CorrectionResult,
    ExerciseItem,
    ExerciseSlot,
    HistorySnapshot,
    InsufficientCoverage,
    LessonPlan,
    LessonSimulationRequest,
    LessonSimulationResult,
    ModelKey,
    PredictionRecord,
    PredictionStatus,
    SimulatedResponse,
    UsageRecord,
    canonical_json,
    fingerprint,
    lesson_id,
    order_by_risk,
    sha256_text,
)
from buildarticle.longitudinal.history import atomic_write_text, plain

if TYPE_CHECKING:
    from buildarticle.longitudinal.engine import WiringContext

FAKE_SUBJECTS: tuple[str, ...] = ("adj", "art", "nou", "pre", "pro", "ver")
FAKE_N_DAYS = 6


def _unit(*parts: object) -> float:
    """Deterministic pseudo-uniform number in [0, 1) from the parts."""
    return int(sha256_text("|".join(str(p) for p in parts))[:12], 16) / float(16**12)


# --------------------------------------------------------------------------------------------
# Bank, sampler, corrector
# --------------------------------------------------------------------------------------------


class FakeBank:
    """Synthetic exercise bank: ``items_per_subject`` items per subject, some co-tagged."""

    def __init__(
        self, subjects: Sequence[str] = FAKE_SUBJECTS, items_per_subject: int = 12
    ) -> None:
        self._subjects = tuple(sorted(set(subjects)))
        self._items: dict[str, ExerciseItem] = {}
        for i, subject in enumerate(self._subjects):
            co = self._subjects[(i + 1) % len(self._subjects)]
            for k in range(items_per_subject):
                eid = sha256_text(f"fake-item/{subject}/{k}")
                tags = tuple(sorted({subject, co})) if k % 3 == 0 else (subject,)
                ref = f"answer {subject} {k}"
                self._items[eid] = ExerciseItem(
                    exercise_id=eid,
                    prompt=f"synthetic prompt {subject} {k}",
                    reference_answer=ref,
                    accepted_answers=(ref, f"{ref} alt"),
                    all_tags=tags,
                    source_language="xx",
                    target_language="yy",
                    provenance={"source": "synthetic-fake"},
                )
        self.bank_fingerprint = fingerprint(sorted(self._items))

    def eligible_subjects(self) -> tuple[str, ...]:
        return self._subjects

    def item(self, exercise_id: str) -> ExerciseItem:
        return self._items[exercise_id]

    def retrieve(
        self,
        subject_id: str,
        *,
        trajectory_id: str,
        lesson_id: str,
        seed: int,
        n: int,
        exclude: Sequence[str] = (),
    ) -> tuple[str, ...]:
        pool = [
            eid
            for eid, it in self._items.items()
            if subject_id in it.all_tags and eid not in set(exclude)
        ]
        pool.sort(key=lambda e: sha256_text(f"{seed}|{trajectory_id}|{lesson_id}|{e}"))
        if len(pool) < n:
            raise InsufficientCoverage(f"{subject_id}: {len(pool)} < {n}")
        return tuple(pool[:n])


class FakeSampler:
    """Exogenous schedule: ``subjects_per_lesson`` distinct subjects x ``per_subject`` items."""

    def __init__(
        self,
        bank: FakeBank,
        *,
        n_days: int = FAKE_N_DAYS,
        subjects_per_lesson: int = 4,
        per_subject: int = 2,
    ) -> None:
        self._bank = bank
        self._n_days = n_days
        self._k = subjects_per_lesson
        self._m = per_subject

    def schedule(self, trajectory_id: str, seed: int) -> tuple[LessonPlan, ...]:
        rng = random.Random(int(fingerprint([seed, trajectory_id])[:16], 16))
        plans = []
        for day in range(1, self._n_days + 1):
            lid = lesson_id(trajectory_id, day)
            subjects = tuple(sorted(rng.sample(list(self._bank.eligible_subjects()), self._k)))
            used: list[str] = []
            slots: list[ExerciseSlot] = []
            for subject in subjects:
                for eid in self._bank.retrieve(
                    subject,
                    trajectory_id=trajectory_id,
                    lesson_id=lid,
                    seed=seed,
                    n=self._m,
                    exclude=used,
                ):
                    used.append(eid)
                    slots.append(
                        ExerciseSlot(len(slots), subject, eid, self._bank.item(eid).all_tags)
                    )
            plans.append(LessonPlan(trajectory_id, day, lid, subjects, tuple(slots)))
        return tuple(plans)


class FakeCorrector:
    version = "fake-correction-v1"

    def correct(self, item: ExerciseItem, response_text: str) -> CorrectionResult:
        text = response_text.strip()
        if not text:
            return CorrectionResult(
                item.exercise_id, response_text, "NOT_ASSESSABLE", None, "empty", self.version
            )
        if text in item.accepted_answers:
            return CorrectionResult(
                item.exercise_id, response_text, "CORRECT", text, "exact", self.version
            )
        return CorrectionResult(
            item.exercise_id, response_text, "INCORRECT", None, "no-match", self.version
        )


# --------------------------------------------------------------------------------------------
# Simulators
# --------------------------------------------------------------------------------------------


def fake_initial_state(subjects: Sequence[str] = FAKE_SUBJECTS) -> dict[str, Any]:
    return {"skill": {s: 0.3 for s in subjects}, "lessons": 0}


def _simulate_plain(
    trajectory_id: str,
    day: int,
    slots: Sequence[Mapping[str, Any]],
    state: Mapping[str, Any],
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Core fake student on plain data: slots carry position/exercise_id/subject/reference."""
    skill = {str(k): float(v) for k, v in dict(state.get("skill", {})).items()}
    responses: list[dict[str, Any]] = []
    for slot in slots:
        subject = str(slot["subject"])
        u = _unit(trajectory_id, day, slot["position"], slot["exercise_id"])
        p = skill.get(subject, 0.3)
        if u < 0.08:
            text = ""
        elif u < p:
            text = str(slot["reference"])
        else:
            text = "wrong answer"
        responses.append(
            {
                "position": int(slot["position"]),
                "exercise_id": str(slot["exercise_id"]),
                "response_text": text,
                "duration_s": round(
                    2.5 + 30.0 * _unit("dur", trajectory_id, day, slot["position"]), 3
                ),
            }
        )
        skill[subject] = round(min(0.95, p + 0.06), 6)
    return responses, {"skill": skill, "lessons": int(state.get("lessons", 0)) + 1}


def _plain_slots(request: LessonSimulationRequest) -> list[dict[str, Any]]:
    return [
        {
            "position": s.position,
            "exercise_id": s.exercise_id,
            "subject": s.target_subject,
            "reference": it.reference_answer,
        }
        for s, it in zip(request.plan.slots, request.items, strict=True)
    ]


def _result(
    request: LessonSimulationRequest,
    responses: Sequence[Mapping[str, Any]],
    state_after: Mapping[str, Any],
    route: str,
) -> LessonSimulationResult:
    return LessonSimulationResult(
        trajectory_id=request.trajectory_id,
        day=request.day,
        responses=tuple(
            SimulatedResponse(
                int(r["position"]),
                str(r["exercise_id"]),
                str(r["response_text"]),
                float(r["duration_s"]),
            )
            for r in responses
        ),
        private_state_after=dict(state_after),
        provenance={"simulator": "fake-student-v1", "route": route},
        usage=UsageRecord(
            component="SIMULATOR",
            category="SHARED",
            requests=1,
            cost_usd_observed=None,
            cost_basis="fake: no cost",
        ),
    )


class FakeSimulator:
    """Synchronous deterministic student. ``fail_on_day`` raises once (crash injection)."""

    def __init__(self, *, fail_on_day: int | None = None) -> None:
        self.fail_on_day = fail_on_day
        self.calls: list[tuple[str, int]] = []
        self._lock = threading.Lock()

    def simulate(self, request: LessonSimulationRequest) -> LessonSimulationResult:
        with self._lock:
            self.calls.append((request.trajectory_id, request.day))
            if self.fail_on_day == request.day:
                self.fail_on_day = None
                raise RuntimeError(f"injected simulator crash on day {request.day}")
        responses, state = _simulate_plain(
            request.trajectory_id, request.day, _plain_slots(request), request.private_state
        )
        return _result(request, responses, state, "sync")


class FakeExternalSimulator:
    """File-based handshake: writes ``dNN_request.json`` and raises ``SimulationPending`` until
    ``dNN_response.json`` exists (normally written by a subagent; here by
    ``fake_subagent_respond``)."""

    def __init__(self, root: Path) -> None:
        self.root = root

    def paths(self, trajectory_id: str, day: int) -> tuple[Path, Path]:
        d = self.root / trajectory_id
        return d / f"d{day:02d}_request.json", d / f"d{day:02d}_response.json"

    def simulate(self, request: LessonSimulationRequest) -> LessonSimulationResult:
        from buildarticle.longitudinal.engine import SimulationPending

        req_path, resp_path = self.paths(request.trajectory_id, request.day)
        if resp_path.exists():
            data = json.loads(resp_path.read_text("utf-8"))
            return _result(request, data["responses"], data["private_state_after"], "external")
        body = canonical_json(
            {
                "trajectory_id": request.trajectory_id,
                "profile_id": request.profile_id,
                "day": request.day,
                "slots": _plain_slots(request),
                "private_state": plain(request.private_state),
                "n_own_history": len(request.own_history),
            }
        )
        if not req_path.exists():
            atomic_write_text(req_path, body)
        raise SimulationPending(f"awaiting {resp_path.name}", request_path=str(req_path))


def fake_subagent_respond(request_path: Path) -> Path:
    """Play the subagent: answer a pending request file deterministically."""
    req = json.loads(request_path.read_text("utf-8"))
    responses, state = _simulate_plain(
        req["trajectory_id"], int(req["day"]), req["slots"], req["private_state"]
    )
    out = request_path.with_name(request_path.name.replace("_request", "_response"))
    atomic_write_text(out, canonical_json({"responses": responses, "private_state_after": state}))
    return out


# --------------------------------------------------------------------------------------------
# Predictors
# --------------------------------------------------------------------------------------------


class _BasePredictor:
    def __init__(self, model_key: ModelKey, *, model_id: str, delay_s: float = 0.0) -> None:
        self.model_key: ModelKey = model_key
        self.model_id = model_id
        self.model_version = "fake-1"
        self.delay_s = delay_s
        self._lock = threading.Lock()
        self.seen: list[tuple[str, int, int]] = []
        """(snapshot_id, as_of_day, max event day seen or 0) per call."""
        self.snapshots: list[HistorySnapshot] = []

    def config_fingerprint(self) -> str:
        return fingerprint({"fake": type(self).__name__, "model_id": self.model_id})

    def _observe(self, snapshot: HistorySnapshot) -> None:
        with self._lock:
            self.seen.append(
                (
                    snapshot.snapshot_id,
                    snapshot.as_of_day,
                    max((e.day for e in snapshot.events), default=0),
                )
            )
            self.snapshots.append(snapshot)
        if self.delay_s:
            time.sleep(self.delay_s)

    def _usage(self, snapshot: HistorySnapshot) -> UsageRecord:
        n = len(snapshot.events)
        return UsageRecord(
            component=self.model_key,
            category="COMPETITOR",
            requests=1,
            primitive_evaluations=len(snapshot.eligible_subject_ids),
            wall_ms=1.0 + n,
            cpu_ms=0.5 + n,
            peak_memory_bytes=1_000_000,
            cost_basis="fake: none",
        )

    def _failed(
        self, snapshot: HistorySnapshot, status: PredictionStatus, detail: str
    ) -> PredictionRecord:
        return PredictionRecord(
            snapshot_id=snapshot.snapshot_id,
            trajectory_id=snapshot.trajectory_id,
            day=snapshot.as_of_day,
            model_key=self.model_key,
            model_id=self.model_id,
            model_version=self.model_version,
            eligible_subject_ids=snapshot.eligible_subject_ids,
            status=status,
            ordered_subject_ids=(),
            score_semantics="NONE",
            risk_by_subject=None,
            raw_scores=None,
            usage=self._usage(snapshot),
            latency_ms=0.0,
            failure_detail=detail,
            adapter_config_fingerprint=self.config_fingerprint(),
        )


def _error_counts(snapshot: HistorySnapshot) -> dict[str, tuple[int, int]]:
    counts = {s: (0, 0) for s in snapshot.eligible_subject_ids}
    for e in snapshot.events:
        if e.y is None or e.target_subject not in counts:
            continue
        err, n = counts[e.target_subject]
        counts[e.target_subject] = (err + e.y, n + 1)
    return counts


class FakeProbabilityPredictor(_BasePredictor):
    """Laplace-smoothed per-subject error rate (PROBABILITY semantics)."""

    def __init__(self, model_key: ModelKey = "P", *, delay_s: float = 0.0) -> None:
        super().__init__(model_key, model_id="fake-probability", delay_s=delay_s)

    def predict(self, snapshot: HistorySnapshot) -> PredictionRecord:
        self._observe(snapshot)
        risk = {s: round((err + 1) / (n + 2), 9) for s, (err, n) in _error_counts(snapshot).items()}
        return PredictionRecord(
            snapshot_id=snapshot.snapshot_id,
            trajectory_id=snapshot.trajectory_id,
            day=snapshot.as_of_day,
            model_key=self.model_key,
            model_id=self.model_id,
            model_version=self.model_version,
            eligible_subject_ids=snapshot.eligible_subject_ids,
            status="OK",
            ordered_subject_ids=order_by_risk(risk),
            score_semantics="PROBABILITY",
            risk_by_subject=risk,
            raw_scores=dict(risk),
            usage=self._usage(snapshot),
            latency_ms=0.0,
            adapter_config_fingerprint=self.config_fingerprint(),
        )


class FakeOrdinalPredictor(_BasePredictor):
    """Ordinal 0..3 risk bucket from error counts (ORDINAL; never a probability)."""

    def __init__(self, model_key: ModelKey = "JEV", *, delay_s: float = 0.0) -> None:
        super().__init__(model_key, model_id="fake-ordinal", delay_s=delay_s)

    def predict(self, snapshot: HistorySnapshot) -> PredictionRecord:
        self._observe(snapshot)
        scores = {s: float(min(3, err)) for s, (err, _n) in _error_counts(snapshot).items()}
        return PredictionRecord(
            snapshot_id=snapshot.snapshot_id,
            trajectory_id=snapshot.trajectory_id,
            day=snapshot.as_of_day,
            model_key=self.model_key,
            model_id=self.model_id,
            model_version=self.model_version,
            eligible_subject_ids=snapshot.eligible_subject_ids,
            status="OK",
            ordered_subject_ids=order_by_risk(scores),
            score_semantics="ORDINAL",
            risk_by_subject=None,
            raw_scores=scores,
            usage=self._usage(snapshot),
            latency_ms=0.0,
            adapter_config_fingerprint=self.config_fingerprint(),
        )


class FailingPredictor(_BasePredictor):
    """Fails explicitly. ``mode='record'`` returns a FAILED record, ``mode='raise'`` raises
    (contract violation the engine must contain). ``fail_first`` > 0 fails only the first
    calls per (trajectory, day) and then answers like ``FakeOrdinalPredictor``."""

    def __init__(
        self,
        model_key: ModelKey = "QWEN",
        *,
        mode: str = "record",
        fail_first: int | None = None,
        delay_s: float = 0.0,
    ) -> None:
        super().__init__(model_key, model_id="fake-failing", delay_s=delay_s)
        self.mode = mode
        self.fail_first = fail_first
        self._attempts: dict[tuple[str, int], int] = {}
        self._ok = FakeOrdinalPredictor(model_key)

    def predict(self, snapshot: HistorySnapshot) -> PredictionRecord:
        self._observe(snapshot)
        k = (snapshot.trajectory_id, snapshot.as_of_day)
        with self._lock:
            self._attempts[k] = self._attempts.get(k, 0) + 1
            attempt = self._attempts[k]
        if self.fail_first is not None and attempt > self.fail_first:
            ok = self._ok.predict(snapshot)
            return PredictionRecord(
                **{
                    **_fields(ok),
                    "model_id": self.model_id,
                    "adapter_config_fingerprint": self.config_fingerprint(),
                }
            )
        if self.mode == "raise":
            raise ConnectionError("injected provider outage")
        return self._failed(snapshot, "FAILED", "injected provider outage")


def _fields(record: PredictionRecord) -> dict[str, Any]:
    return {f: getattr(record, f) for f in PredictionRecord.__dataclass_fields__}


# --------------------------------------------------------------------------------------------
# CLI wiring factories (``--providers fake``)
# --------------------------------------------------------------------------------------------


def fake_bank(ctx: WiringContext) -> FakeBank:
    return FakeBank()


def fake_sampler(ctx: WiringContext) -> FakeSampler:
    n_days = int(ctx.options.get("fake_n_days", FAKE_N_DAYS))
    bank = ctx.bank if isinstance(ctx.bank, FakeBank) else FakeBank()
    return FakeSampler(bank, n_days=n_days)


def fake_corrector(ctx: WiringContext) -> FakeCorrector:
    return FakeCorrector()


def fake_mock_simulator(ctx: WiringContext) -> FakeSimulator:
    return FakeSimulator()


def fake_external_simulator(ctx: WiringContext) -> FakeExternalSimulator:
    return FakeExternalSimulator(ctx.run_dir / "simulator")


def fake_initial_state_factory(ctx: WiringContext) -> dict[str, Any]:
    return fake_initial_state()


def fake_adapter_p(ctx: WiringContext) -> FakeProbabilityPredictor:
    return FakeProbabilityPredictor("P")


def fake_adapter_jev(ctx: WiringContext) -> FakeOrdinalPredictor:
    return FakeOrdinalPredictor("JEV")


def fake_adapter_qwen(ctx: WiringContext) -> FailingPredictor:
    return FailingPredictor("QWEN")
