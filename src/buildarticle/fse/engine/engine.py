"""Trajectory engine of the FSE (T2.1): one trajectory, lesson by lesson, on the elapsed-day clock.

For lesson k the engine:

1. derives d_k and the lesson clock ``contracts.timestamp_s(d_k)``;
2. prepares the lesson from the PRIVATE state with the frozen simulator dynamics (``prepare_lesson``
   with ``elapsed_day = d_k``): recall, the intended correctness ``u < p`` and the durations;
3. writes a blinded request (attempt 1 or a retry) and asks a transport for the rendering;
4. validates the rendering (strict JSON, exact slots, leak rules);
5. corrects every answer exactly once with the frozen correction contract;
6. updates the private state from the OBSERVED outcomes only (``finish_lesson``, target-only-v2);
7. commits the lesson record (the commit point), the state hash chain and the ledger rows.

Every step is idempotent: a crash can be resumed from the last committed step, and re-running a
completed step changes nothing. Retries: at most two per lesson; the third invalid attempt halts
the trajectory (``HALTED_FAILED_RENDER``). Nothing is substituted silently.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Final, Literal

from buildarticle.fse import contracts as fse
from buildarticle.fse.engine.clock import lesson_timestamp_s, within_lesson_offsets
from buildarticle.fse.engine.constants import (
    ATTRIBUTION_VERSION,
    LESSON_FORMAT,
    MAX_ATTEMPTS,
)
from buildarticle.fse.engine.errors import FseIntegrityError
from buildarticle.fse.engine.guard import assert_blinded_request
from buildarticle.fse.engine.layout import (
    TrajectoryLayout,
    pretty_json,
    read_json_object,
    write_json_once,
    write_text_once,
)
from buildarticle.fse.engine.ledger import AttemptLedger
from buildarticle.fse.engine.plan import build_lesson_plan, exposure_id, lesson_id_for
from buildarticle.fse.engine.request import PROMPT_FILE, build_request, prompt_file_sha256
from buildarticle.fse.engine.seal import (
    build_seal_document,
    load_records,
    state_chain_sha256,
    text_sha256,
    verify_lesson_records,
    verify_state_chain,
    verify_trajectory,
)
from buildarticle.fse.engine.spec import TrajectorySpec, spec_from_document, spec_to_document
from buildarticle.fse.engine.transport import RenderPending, Transport
from buildarticle.fse.engine.validate import ResponseInvalid, parse_rendering
from buildarticle.longitudinal import calendar_v2 as cal2
from buildarticle.longitudinal import contracts as lp
from buildarticle.longitudinal.correction import AcceptedAnswerCorrector
from buildarticle.longitudinal.simulator.lesson import ItemPlan, finish_lesson, prepare_lesson
from buildarticle.longitudinal.simulator.profiles import ProfileSet
from buildarticle.longitudinal.simulator.state import LearnerState
from buildarticle.longitudinal.staple import StapleExerciseBank, load_bank

ENGINE_STEP_STATUS = Literal[
    "WAITING", "STOPPED", "SEALED", "COMPLETE_UNSEALED", "HALTED_FAILED_RENDER"
]
_Y_BY_STATUS: Final[dict[str, int | None]] = {
    "CORRECT": 0,
    "INCORRECT": 1,
    "NOT_ASSESSABLE": None,
}


@dataclass(frozen=True, slots=True)
class EngineStep:
    trajectory_id: str
    status: ENGINE_STEP_STATUS
    committed_lessons: int
    lesson_index: int | None = None
    attempt: int | None = None
    request_path: str | None = None
    detail: str = ""


@dataclass(frozen=True, slots=True)
class _Prepared:
    request: lp.LessonSimulationRequest
    plans: tuple[ItemPlan, ...]
    items: tuple[lp.ExerciseItem, ...]
    forbidden: tuple[str, ...]


class TrajectoryEngine:
    """One trajectory. Construct with ``create`` (new) or ``open`` (resume from disk)."""

    def __init__(
        self,
        layout: TrajectoryLayout,
        spec: TrajectorySpec,
        *,
        bank: StapleExerciseBank,
        profiles: ProfileSet,
        corrector: lp.Corrector,
    ) -> None:
        self.layout = layout
        self.spec = spec
        self._bank = bank
        self._profiles = profiles
        self._corrector = corrector
        self._ledger = AttemptLedger(layout.ledger_path, spec.trajectory_id)
        self._persona = profiles.profile(spec.profile_key).persona_text
        self._prompt_sha = prompt_file_sha256(PROMPT_FILE)
        self._check_identity()
        self._records: list[dict[str, Any]] = load_records(layout)
        if len(self._records) > spec.n_lessons:
            raise FseIntegrityError("more committed lessons than the spec allows")
        verify_lesson_records(self._records, spec, require_complete=False)
        verify_state_chain(layout, spec, self._records)
        self._observations: list[cal2.TargetObservation] = []
        for record in self._records:
            self._observations.extend(self._observations_of(record))
        self._repair_commit_rows()

    # ------------------------------------------------------------------ construction

    @classmethod
    def create(
        cls,
        layout: TrajectoryLayout,
        spec: TrajectorySpec,
        initial_state: dict[str, Any],
        *,
        bank: StapleExerciseBank,
        profiles: ProfileSet,
        corrector: lp.Corrector,
    ) -> TrajectoryEngine:
        """Persist the spec and the initial private state (idempotent for identical inputs)."""
        if fse.sha256_of_json(initial_state) != spec.initial_state_sha256:
            raise FseIntegrityError("initial state differs from the spec hash")
        write_json_once(layout.spec_path, spec_to_document(spec))
        write_text_once(layout.state_path(0), fse.canonical_json(initial_state))
        return cls(layout, spec, bank=bank, profiles=profiles, corrector=corrector)

    @classmethod
    def open(
        cls,
        layout: TrajectoryLayout,
        *,
        profiles: ProfileSet,
        bank: StapleExerciseBank | None = None,
        corrector: lp.Corrector | None = None,
    ) -> TrajectoryEngine:
        spec = spec_from_document(read_json_object(layout.spec_path))
        if bank is None:
            bank = load_bank(Path(spec.bank_dir), expected_fingerprint=spec.bank_fingerprint)
        if corrector is None:
            corrector = AcceptedAnswerCorrector()
        return cls(layout, spec, bank=bank, profiles=profiles, corrector=corrector)

    def _check_identity(self) -> None:
        spec = self.spec
        if spec.trajectory_id != self.layout.trajectory_id:
            raise FseIntegrityError("layout and spec name different trajectories")
        if self._profiles.fingerprint != spec.profile_fingerprint:
            raise FseIntegrityError("profile configuration differs from the trajectory spec")
        if self._bank.bank_fingerprint != spec.bank_fingerprint:
            raise FseIntegrityError("bank fingerprint differs from the trajectory spec")
        if tuple(self._bank.eligible_subjects()) != spec.eligible_subjects:
            raise FseIntegrityError("eligible subjects differ from the trajectory spec")
        if self._corrector.version != spec.corrector_version:
            raise FseIntegrityError("correction contract version differs from the spec")
        for lesson in spec.agenda:
            for slot in lesson.slots:
                try:
                    item = self._bank.item(slot.exercise_id)
                    eligible_tags = self._bank.eligible_tags(slot.exercise_id)
                except KeyError as exc:
                    raise FseIntegrityError("agenda exercise is absent from the bank") from exc
                if slot.all_tags != item.all_tags or slot.target_subject not in eligible_tags:
                    raise FseIntegrityError("agenda tags or target differ from the frozen bank")

    def _repair_commit_rows(self) -> None:
        """A crash between a lesson record and its ledger row is repaired on resume."""
        for record in self._records:
            index = int(record["lesson_index"])
            if not self._ledger.has("lesson_committed", index):
                self._ledger.append(
                    "lesson_committed",
                    lesson_index=index,
                    attempt=int(record["attempt_count"]),
                    content_sha256=str(record["record_sha256"]),
                    extra={
                        "state_chain_sha256": record["state_chain_sha256"],
                        "divergences": record["divergences"],
                    },
                )

    # ------------------------------------------------------------------ public API

    @property
    def committed_lessons(self) -> int:
        return len(self._records)

    def is_sealed(self) -> bool:
        return self.layout.seal_path.exists()

    def is_halted(self) -> bool:
        return self._ledger.find("halted") is not None

    def advance(
        self,
        transport: Transport,
        *,
        stop_after: int | None = None,
        seal_when_complete: bool = True,
    ) -> EngineStep:
        """Advance as far as possible without waiting, committing lessons in order."""
        verify_trajectory(self.layout, self.spec)
        while True:
            halted = self._ledger.find("halted")
            if halted is not None:
                return self._step(
                    "HALTED_FAILED_RENDER",
                    lesson_index=halted["lesson_index"],
                    attempt=halted["attempt"],
                    detail=str(halted["detail"]),
                )
            if self.is_sealed():
                return self._step("SEALED")
            k = self.committed_lessons + 1
            if k > self.spec.n_lessons:
                if seal_when_complete:
                    self.seal()
                    return self._step("SEALED")
                return self._step("COMPLETE_UNSEALED")
            if stop_after is not None and k > stop_after:
                return self._step("STOPPED")
            accepted = self._accepted_attempt(k)
            if accepted is not None:
                self._commit(k, accepted)
                continue
            attempt = self._next_attempt(k)
            request_doc = self._ensure_request(k, attempt)
            request_path = str(self.layout.request_path(k, attempt))
            try:
                text = transport.render(request_doc)
            except RenderPending as pending:
                return self._step(
                    "WAITING",
                    lesson_index=k,
                    attempt=attempt,
                    request_path=request_path,
                    detail=str(pending),
                )
            except ResponseInvalid as exc:
                self._fail_attempt(k, attempt, "response_rejected", f"transport: {exc}")
                continue
            self._store_rendering(k, attempt, text)
            try:
                parse_rendering(text, self._expected(k))
            except ResponseInvalid as exc:
                self._fail_attempt(k, attempt, "response_rejected", f"schema: {exc}")
                continue
            self._record_accepted(k, attempt, text)

    def seal(self) -> dict[str, Any]:
        """Seal a complete trajectory: exact outcome counts and elapsed-day order are checked."""
        verify_trajectory(self.layout, self.spec)
        if self.is_halted():
            raise FseIntegrityError("a halted trajectory cannot be sealed")
        doc = build_seal_document(self.spec, self._records)
        write_json_once(self.layout.seal_path, doc)
        if not self._ledger.has("sealed"):
            self._ledger.append(
                "sealed",
                content_sha256=str(doc["seal_sha256"]),
                detail=f"{doc['outcomes_total']} outcomes",
            )
        return doc

    def record_open_attempt_failure(self, detail: str) -> None:
        """Operator-reported transport failure of the open attempt (counts as one attempt)."""
        k = self.committed_lessons + 1
        if k > self.spec.n_lessons:
            raise FseIntegrityError("no lesson is open")
        attempt = self._open_attempt(k)
        if attempt is None:
            raise FseIntegrityError("no requested attempt is open for the current lesson")
        self._fail_attempt(k, attempt, "transport_failure", detail)

    # ------------------------------------------------------------------ attempts

    def _requested(self, k: int) -> set[int]:
        return {
            int(row["attempt"])
            for row in self._ledger.rows()
            if row["event"] == "request_written" and row["lesson_index"] == k
        }

    def _failed(self, k: int) -> set[int]:
        return {
            int(row["attempt"])
            for row in self._ledger.rows()
            if row["event"] in ("response_rejected", "transport_failure")
            and row["lesson_index"] == k
        }

    def _accepted_attempt(self, k: int) -> int | None:
        row = self._ledger.find("response_accepted", k)
        return int(row["attempt"]) if row is not None else None

    def _open_attempt(self, k: int) -> int | None:
        if self._accepted_attempt(k) is not None:
            return None
        open_attempts = self._requested(k) - self._failed(k)
        return max(open_attempts) if open_attempts else None

    def _next_attempt(self, k: int) -> int:
        open_attempt = self._open_attempt(k)
        if open_attempt is not None:
            return open_attempt
        failed = self._failed(k)
        return (max(failed) if failed else 0) + 1

    def _fail_attempt(self, k: int, attempt: int, event: str, detail: str) -> None:
        if not self._ledger.has(event, k, attempt):
            self._ledger.append(event, lesson_index=k, attempt=attempt, detail=detail)
        if attempt >= MAX_ATTEMPTS and not self._ledger.has("halted"):
            self._ledger.append(
                "halted",
                lesson_index=k,
                attempt=attempt,
                detail=f"FAILED_RENDER after {attempt} attempts: {detail}",
            )

    def _ensure_request(self, k: int, attempt: int) -> dict[str, Any]:
        prepared = self._prepare(k)
        document = build_request(
            lesson_index=k,
            attempt=attempt,
            persona_text=self._persona,
            plans=prepared.plans,
            items=prepared.items,
            response_path=str(self.layout.response_path(k, attempt)),
            prompt_file_sha=self._prompt_sha,
        )
        assert_blinded_request(document, forbidden_values=prepared.forbidden)
        self.layout.response_path(k, attempt).parent.mkdir(parents=True, exist_ok=True)
        write_text_once(self.layout.request_path(k, attempt), pretty_json(document))
        if not self._ledger.has("request_written", k, attempt):
            self._ledger.append(
                "request_written",
                lesson_index=k,
                attempt=attempt,
                content_sha256=str(document["request_core_sha256"]),
                extra={"prompt_file_sha256": self._prompt_sha},
            )
        return document

    def _store_rendering(self, k: int, attempt: int, text: str) -> None:
        write_text_once(self.layout.response_path(k, attempt), text)
        if not self._ledger.has("response_received", k, attempt):
            self._ledger.append(
                "response_received",
                lesson_index=k,
                attempt=attempt,
                content_sha256=text_sha256(text),
            )

    def _record_accepted(self, k: int, attempt: int, text: str) -> None:
        if not self._ledger.has("response_accepted", k, attempt):
            self._ledger.append(
                "response_accepted",
                lesson_index=k,
                attempt=attempt,
                content_sha256=text_sha256(text),
            )

    def _expected(self, k: int) -> tuple[tuple[int, str], ...]:
        return tuple((slot.position, slot.exercise_id) for slot in self.spec.agenda[k - 1].slots)

    # ------------------------------------------------------------------ lesson preparation

    def _prepare(self, k: int) -> _Prepared:
        verify_trajectory(self.layout, self.spec)
        spec = self.spec
        tid = spec.trajectory_id
        state_mapping = read_json_object(self.layout.state_path(k - 1))
        state = LearnerState.from_mapping(state_mapping)
        if state.day_completed != k - 1:
            raise FseIntegrityError(
                f"private state is at lesson {state.day_completed}, not {k - 1}"
            )
        lesson = spec.agenda[k - 1]
        plan = build_lesson_plan(tid, lesson)
        items = tuple(self._bank.item(slot.exercise_id) for slot in plan.slots)
        request = lp.LessonSimulationRequest(
            trajectory_id=tid,
            profile_id=spec.profile_key,
            day=k,
            plan=plan,
            items=items,
            private_state=state_mapping,
            own_history=(),
            elapsed_day=spec.elapsed_days[k - 1],
        )
        plans = prepare_lesson(self._profiles, request)
        current = {slot.exercise_id for slot in lesson.slots}
        future = {slot.exercise_id for later in spec.agenda[k:] for slot in later.slots}
        forbidden = (
            tid,
            str(spec.outcome_seed),
            str(
                fse.derive_seed(
                    "profile_subject_draw", replica=spec.replica, profile=spec.profile_key
                )
            ),
            *sorted(future - current),
        )
        return _Prepared(request=request, plans=plans, items=items, forbidden=forbidden)

    # ------------------------------------------------------------------ commit

    def _previous_chain(self) -> str:
        if self._records:
            return str(self._records[-1]["state_chain_sha256"])
        state_text = self.layout.state_path(0).read_bytes().decode("utf-8")
        return state_chain_sha256(0, text_sha256(state_text), None)

    def _commit(self, k: int, attempt: int) -> None:
        spec = self.spec
        text = self.layout.response_path(k, attempt).read_bytes().decode("utf-8")
        accepted = self._ledger.find("response_accepted", k)
        if (
            accepted is None
            or accepted["attempt"] != attempt
            or accepted["content_sha256"] != text_sha256(text)
        ):
            raise FseIntegrityError(
                f"accepted response of lesson {k} differs from its recorded hash"
            )
        try:
            rows = parse_rendering(text, self._expected(k))
        except ResponseInvalid as exc:
            raise FseIntegrityError(f"accepted response of lesson {k} no longer validates") from exc
        prepared = self._prepare(k)
        corrections: dict[int, lp.CorrectionResult] = {}
        for (position, exercise_id, response), item in zip(rows, prepared.items, strict=True):
            if item.exercise_id != exercise_id:
                raise FseIntegrityError("correction order differs from the plan")
            corrections[position] = self._corrector.correct(item, response)  # exactly once
        mapping, _trace = finish_lesson(
            self._profiles,
            prepared.request,
            prepared.plans,
            corrections,
            attribution_version=ATTRIBUTION_VERSION,
        )
        state_text = fse.canonical_json(mapping)
        state_sha = text_sha256(state_text)
        previous_chain = self._previous_chain()
        chain = state_chain_sha256(k, state_sha, previous_chain)
        write_text_once(self.layout.state_path(k), state_text)
        exposures, usage_gap = self._exposures(k, attempt, prepared, corrections, rows)
        divergent = [e["position"] for e in exposures if e["divergence"]]
        if divergent and not self._ledger.has("divergence", k, attempt):
            self._ledger.append(
                "divergence",
                lesson_index=k,
                attempt=attempt,
                detail=f"observed differs from intended at positions {divergent}",
                extra={"positions": divergent, "count": len(divergent)},
            )
        request_core = read_json_object(self.layout.request_path(k, attempt))["request_core_sha256"]
        record: dict[str, Any] = {
            "format": LESSON_FORMAT,
            "trajectory_id": spec.trajectory_id,
            "cell": spec.cell,
            "lesson_index": k,
            "elapsed_day": spec.elapsed_days[k - 1],
            "lesson_timestamp_s": lesson_timestamp_s(spec.elapsed_days[k - 1]),
            "attempt_count": attempt,
            "request_core_sha256": request_core,
            "accepted_response_sha256": text_sha256(text),
            "usage_gap": usage_gap,
            "prev_state_chain_sha256": previous_chain,
            "state_sha256": state_sha,
            "state_chain_sha256": chain,
            "divergences": len(divergent),
            "exposures": exposures,
        }
        record["record_sha256"] = fse.sha256_of_json(record)
        write_json_once(self.layout.lesson_path(k), record)  # the commit point
        if not self._ledger.has("lesson_committed", k):
            self._ledger.append(
                "lesson_committed",
                lesson_index=k,
                attempt=attempt,
                content_sha256=str(record["record_sha256"]),
                extra={"state_chain_sha256": chain, "divergences": len(divergent)},
            )
        self._records.append(record)
        self._observations.extend(self._observations_of(record))

    def _exposures(
        self,
        k: int,
        attempt: int,
        prepared: _Prepared,
        corrections: dict[int, lp.CorrectionResult],
        rows: Sequence[tuple[int, str, str]],
    ) -> tuple[list[dict[str, Any]], int | None]:
        spec = self.spec
        tid = spec.trajectory_id
        day = spec.elapsed_days[k - 1]
        ts_lesson = lesson_timestamp_s(day)
        anchor = cal2.LessonTime(k, day, ts_lesson)
        previous: cal2.LessonTime | None = None
        if k > 1:
            previous_day = spec.elapsed_days[k - 2]
            previous = cal2.LessonTime(k - 1, previous_day, lesson_timestamp_s(previous_day))
        subjects = spec.agenda[k - 1].sampled_subjects
        usage_gap, target_gaps = cal2.pre_lesson_gaps(
            anchor, previous, self._observations, subjects
        )
        offsets = within_lesson_offsets([p.duration_s for p in prepared.plans])
        lesson_id = lesson_id_for(tid, k)
        out: list[dict[str, Any]] = []
        for plan, offset, (position, exercise_id, response) in zip(
            prepared.plans, offsets, rows, strict=True
        ):
            correction = corrections[position]
            intended_y = 0 if plan.intended_correct else 1
            observed_y = _Y_BY_STATUS[correction.outcome_status]
            response_sha = text_sha256(response)
            out.append(
                {
                    "event_id": exposure_id(lesson_id, position),
                    "lesson_id": lesson_id,
                    "trajectory_id": tid,
                    "cell": spec.cell,
                    "lesson_index": k,
                    "elapsed_day": day,
                    "timestamp_s": ts_lesson + offset,
                    "position": position,
                    "subject_id": plan.target_subject,
                    "exercise_id": exercise_id,
                    "all_tags": list(spec.agenda[k - 1].slots[position].all_tags),
                    "duration_s": plan.duration_s,
                    "intended_y": intended_y,
                    "observed_y": observed_y,
                    "observed_status": correction.outcome_status,
                    "divergence": observed_y != intended_y,
                    "attempt_count": attempt,
                    "correction_id": fse.sha256_of_json(
                        {
                            "trajectory_id": tid,
                            "lesson_index": k,
                            "position": position,
                            "response_text_sha256": response_sha,
                            "correction": asdict(correction),
                        }
                    ),
                    "response_text_sha256": response_sha,
                    "usage_gap": usage_gap,
                    "target_gap": target_gaps[plan.target_subject],
                }
            )
        return out, usage_gap

    @staticmethod
    def _observations_of(record: dict[str, Any]) -> list[cal2.TargetObservation]:
        return [
            cal2.TargetObservation(
                lesson_index=int(e["lesson_index"]),
                elapsed_day=int(e["elapsed_day"]),
                timestamp_seconds=int(e["timestamp_s"]),
                target_subject=str(e["subject_id"]),
                y=e["observed_y"],
            )
            for e in record["exposures"]
        ]

    def _step(
        self,
        status: ENGINE_STEP_STATUS,
        *,
        lesson_index: int | None = None,
        attempt: int | None = None,
        request_path: str | None = None,
        detail: str = "",
    ) -> EngineStep:
        return EngineStep(
            trajectory_id=self.spec.trajectory_id,
            status=status,
            committed_lessons=self.committed_lessons,
            lesson_index=lesson_index,
            attempt=attempt,
            request_path=request_path,
            detail=detail,
        )
