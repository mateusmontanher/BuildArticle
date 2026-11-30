"""Shared, versioned contracts of the longitudinal two-profile comparison pilot (L0-L5).

Owner: integration coordinator. Workstreams import from here and MUST NOT edit this module;
interface changes are requested through the coordinator (prompt section 4.7).

Scientific invariants encoded here:

* One authoritative public history per trajectory; every predictor receives the same immutable
  ``HistorySnapshot`` (identical ``snapshot_id``) for a given (trajectory, day).
* A snapshot for day ``d`` contains only events of lessons with ``day < d`` (prefix access).
* Public history never carries simulator private state, profile parameters, prompts, exercise
  texts, responses, schedules of future lessons or another competitor's output.
* The functional output of every predictor is ``ordered_subject_ids`` (highest predicted error
  risk first, deterministic tie-break by ascending subject id). Probabilities are preserved
  internally only when the score semantics is ``PROBABILITY``; ordinal scores are never
  converted into probabilities.
* Outcomes: ``y = 1`` error, ``y = 0`` correct, ``y = None`` not assessable (never coerced to 0).
"""

from __future__ import annotations

import hashlib
import json
import math
from collections.abc import Mapping, Sequence
from dataclasses import asdict, dataclass, field
from typing import Any, Literal, Protocol

CONTRACT_VERSION = "lp-contracts-v1"

# --------------------------------------------------------------------------------------------
# Canonical serialization and identities
# --------------------------------------------------------------------------------------------


def canonical_json(value: object) -> str:
    """Sorted-key, compact, UTF-8, NaN-free JSON (the repository identity convention)."""
    return json.dumps(
        value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False
    )


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def fingerprint(value: object) -> str:
    """SHA-256 of the canonical JSON of ``value``."""
    return sha256_text(canonical_json(value))


SECONDS_PER_DAY = 86_400
LESSON_START_OFFSET_S = 9 * 3_600
"""Every simulated lesson of day ``d`` starts at ``(d - 1) * 86400 + 32400`` seconds."""

N_DAYS = 50
MODEL_KEYS: tuple[ModelKey, ...] = ("P", "JEV", "QWEN")

ModelKey = Literal["P", "JEV", "QWEN"]
ScoreSemantics = Literal["PROBABILITY", "ORDINAL", "NONE"]
PredictionStatus = Literal[
    "OK",
    "FAILED",
    "INVALID_OUTPUT",
    "CONTEXT_EXCEEDED",
    "NOT_AUTHORIZED",
    "BUDGET_EXCEEDED",
]
OutcomeStatus = Literal["CORRECT", "INCORRECT", "NOT_ASSESSABLE"]
CostCategory = Literal["COMPETITOR", "SHARED"]
Component = Literal[
    "P", "JEV", "QWEN", "SIMULATOR", "CORRECTION", "STAPLE", "HARNESS", "EVALUATION", "STORAGE"
]


def trajectory_id(profile_id: str, replica: int) -> str:
    """``lp1-<profile>-r<replica>``, e.g. ``lp1-A-r1``."""
    if not profile_id.isalnum() or replica < 1:
        raise ValueError("invalid trajectory coordinates")
    return f"lp1-{profile_id}-r{replica}"


def lesson_id(trajectory: str, day: int) -> str:
    if not 1 <= day <= N_DAYS:
        raise ValueError(f"day outside 1..{N_DAYS}")
    return f"{trajectory}/d{day:02d}"


def event_id(lesson: str, position: int) -> str:
    if position < 0:
        raise ValueError("negative position")
    return f"{lesson}/p{position:02d}"


def lesson_start_seconds(day: int) -> int:
    return (day - 1) * SECONDS_PER_DAY + LESSON_START_OFFSET_S


# --------------------------------------------------------------------------------------------
# Exercise bank (W1)
# --------------------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class ExerciseItem:
    """One eligible STAPLE exercise. Restricted content: never enters the public history."""

    exercise_id: str
    """Canonical SHA-256 identity reused from the frozen STAPLE data engineering."""
    prompt: str
    """Source-language prompt shown to the simulated student."""
    reference_answer: str
    """Highest-weighted accepted answer (the competent-learner reference)."""
    accepted_answers: tuple[str, ...]
    """Frozen accepted-answer set used by the correction contract."""
    all_tags: tuple[str, ...]
    """Approved subject tags (sorted, unique)."""
    source_language: str
    target_language: str
    provenance: Mapping[str, str]


@dataclass(frozen=True, slots=True)
class ExerciseSlot:
    """One planned exercise of a lesson; ``target_subject`` is the sampled subject."""

    position: int
    target_subject: str
    exercise_id: str
    all_tags: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class LessonPlan:
    """Exogenous plan of one lesson (independent of predictions and outcomes)."""

    trajectory_id: str
    day: int
    lesson_id: str
    sampled_subjects: tuple[str, ...]
    slots: tuple[ExerciseSlot, ...]

    def fingerprint(self) -> str:
        return fingerprint(asdict(self))


class ExerciseBank(Protocol):
    bank_fingerprint: str

    def eligible_subjects(self) -> tuple[str, ...]: ...

    def item(self, exercise_id: str) -> ExerciseItem: ...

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
        """``n`` distinct eligible exercise ids for ``subject_id``; raises
        ``InsufficientCoverage`` instead of returning fewer."""
        ...


class InsufficientCoverage(RuntimeError):
    """The bank cannot satisfy a retrieval without synthetic replacement."""


class SubjectSampler(Protocol):
    """Builds the complete exogenous schedule before any prediction exists."""

    def schedule(self, trajectory_id: str, seed: int) -> tuple[LessonPlan, ...]: ...


# --------------------------------------------------------------------------------------------
# Public history (W6) and snapshots
# --------------------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class HistoricalEvent:
    """One completed, corrected exercise attempt (public, model-independent)."""

    event_id: str
    trajectory_id: str
    lesson_id: str
    day: int
    position: int
    t_seconds: int
    """Simulated start time of the attempt in seconds since trajectory start."""
    target_subject: str
    all_tags: tuple[str, ...]
    exercise_id: str
    y: int | None
    """1 error, 0 correct, ``None`` not assessable."""
    outcome_status: OutcomeStatus
    duration_s: float
    """SIMULATED duration in seconds (never a physical measurement)."""
    duration_kind: Literal["SIMULATED"] = "SIMULATED"

    def __post_init__(self) -> None:
        expected = {"CORRECT": 0, "INCORRECT": 1, "NOT_ASSESSABLE": None}[self.outcome_status]
        if self.y != expected:
            raise ValueError("y inconsistent with outcome_status")
        if self.target_subject not in self.all_tags:
            raise ValueError("target_subject must be one of all_tags")
        if not (math.isfinite(self.duration_s) and self.duration_s > 0):
            raise ValueError("duration must be positive and finite")


@dataclass(frozen=True, slots=True)
class HistorySnapshot:
    """Immutable public prefix available before the lesson of ``as_of_day``."""

    trajectory_id: str
    as_of_day: int
    prediction_t_seconds: int
    eligible_subject_ids: tuple[str, ...]
    events: tuple[HistoricalEvent, ...]
    snapshot_id: str = field(default="")

    def __post_init__(self) -> None:
        if any(e.day >= self.as_of_day for e in self.events):
            raise ValueError("snapshot contains events at or after its prediction day")
        if any(e.trajectory_id != self.trajectory_id for e in self.events):
            raise ValueError("foreign trajectory event")
        if list(self.eligible_subject_ids) != sorted(set(self.eligible_subject_ids)):
            raise ValueError("eligible subjects must be sorted and unique")
        expected = snapshot_fingerprint(self)
        if self.snapshot_id and self.snapshot_id != expected:
            raise ValueError("snapshot_id does not match content")
        object.__setattr__(self, "snapshot_id", expected)


def snapshot_fingerprint(snapshot: HistorySnapshot) -> str:
    return fingerprint(
        {
            "contract": CONTRACT_VERSION,
            "trajectory_id": snapshot.trajectory_id,
            "as_of_day": snapshot.as_of_day,
            "prediction_t_seconds": snapshot.prediction_t_seconds,
            "eligible_subject_ids": list(snapshot.eligible_subject_ids),
            "events": [asdict(e) for e in snapshot.events],
        }
    )


HISTORY_SERIALIZATION_VERSION = "lp-history-compact-v1"


def student_alias(trajectory: str) -> str:
    """Opaque student label for model inputs: never reveals the profile id of the trajectory."""
    return "student-" + sha256_text("lp1-alias:" + trajectory)[:10]


HISTORY_SERIALIZATION_VERSION_V2 = "lp-history-compact-v2"


def subject_codes(
    eligible_subject_ids: Sequence[str], other_tags: Sequence[str] = ()
) -> dict[str, str]:
    """Deterministic short codes: ``S01..`` for the sorted eligible subjects, then ``X01..`` for
    any other tag present in the history (none in the pilot: public tags are eligible-only)."""
    codes = {s: f"S{i:02d}" for i, s in enumerate(sorted(set(eligible_subject_ids)), start=1)}
    extra = sorted(set(other_tags) - set(codes))
    codes.update({s: f"X{i:02d}" for i, s in enumerate(extra, start=1)})
    return codes


def serialize_history(snapshot: HistorySnapshot) -> str:
    """Canonical compact representation shared verbatim by Jev and Qwen (information parity).

    Version ``lp-history-compact-v2`` (L2 smoke finding, 2026-11-30): v1 repeated full subject
    ids on every event, so a 50-day history took ~67 KB (~34k Jev tokens) and exceeded Jev's
    32k per-question limit. v2 is lossless: the same events, grouped by lesson, with subjects
    written as short codes defined once in ``subject_codes``.

    Contains only admissible public information: relative day, time of day, target subject,
    co-tags, outcome, simulated duration. No exercise text, no responses, no P features.
    """
    codes = subject_codes(
        snapshot.eligible_subject_ids, [t for e in snapshot.events for t in e.all_tags]
    )
    lessons: dict[int, list[list[Any]]] = {}
    for e in snapshot.events:
        co = [codes[t] for t in e.all_tags if t != e.target_subject]
        lessons.setdefault(e.day, []).append(
            [
                round((e.t_seconds - lesson_start_seconds(e.day)) / 60.0, 2),
                codes[e.target_subject],
                e.y if e.y is not None else "NA",
                round(e.duration_s, 1),
                co,
            ]
        )
    return canonical_json(
        {
            "format": HISTORY_SERIALIZATION_VERSION_V2,
            "legend": {
                "subject_codes": "code -> canonical subject id",
                "lessons": (
                    "one entry per completed lesson (1 lesson per simulated day), oldest first"
                ),
                "d": "simulated day of the lesson",
                "x": (
                    "exercises in order; each is [minutes since lesson start, target subject "
                    "code, outcome (1 = error, 0 = correct, NA = not assessable), simulated "
                    "response seconds, [other subject codes also tagged on the exercise]]"
                ),
            },
            "student": student_alias(snapshot.trajectory_id),
            "prediction_day": snapshot.as_of_day,
            "subject_codes": {c: s for s, c in codes.items()},
            "lessons": [{"d": d, "x": lessons[d]} for d in sorted(lessons)],
        }
    )


def serialize_history_calendar_v2(snapshot: HistorySnapshot) -> str:
    """Serialize a causal prefix with distinct lesson and elapsed-day coordinates.

    Timestamps are seconds from the trajectory epoch. No within-lesson start time is
    inferred from a lesson index; exact event timestamps are retained instead.
    """
    if snapshot.prediction_t_seconds < 0:
        raise ValueError("negative prediction timestamp")
    codes = subject_codes(
        snapshot.eligible_subject_ids, [t for e in snapshot.events for t in e.all_tags]
    )
    lessons: dict[int, list[HistoricalEvent]] = {}
    seen: set[str] = set()
    previous = -1
    for event in snapshot.events:
        if event.event_id in seen or event.t_seconds <= previous:
            raise ValueError("duplicate or nonchronological event")
        if event.t_seconds >= snapshot.prediction_t_seconds or event.t_seconds < 0:
            raise ValueError("event outside prediction prefix")
        seen.add(event.event_id)
        previous = event.t_seconds
        lessons.setdefault(event.day, []).append(event)
    serialized = []
    for index, events in sorted(lessons.items()):
        days = {e.t_seconds // SECONDS_PER_DAY + 1 for e in events}
        if len(days) != 1:
            raise ValueError("lesson spans calendar days")
        serialized.append(
            {
                "lesson_index": index,
                "elapsed_day": days.pop(),
                "events": [
                    {
                        "timestamp_seconds": e.t_seconds,
                        "target": codes[e.target_subject],
                        "outcome": e.y,
                        "duration_seconds": e.duration_s,
                        "secondary_tags": [codes[t] for t in e.all_tags if t != e.target_subject],
                    }
                    for e in events
                ],
            }
        )
    return canonical_json(
        {
            "format": "lp-history-calendar-v2",
            "student": student_alias(snapshot.trajectory_id),
            "prediction_lesson_index": snapshot.as_of_day,
            "prediction_elapsed_day": snapshot.prediction_t_seconds // SECONDS_PER_DAY + 1,
            "prediction_timestamp_seconds": snapshot.prediction_t_seconds,
            "subject_codes": {c: s for s, c in codes.items()},
            "lessons": serialized,
            "semantics": (
                "outcome and effective practice apply only to target; secondary tags are metadata"
            ),
        }
    )


def serialize_history_v1(snapshot: HistorySnapshot) -> str:
    """Superseded v1 serialization (kept for the smoke-test record; not used by adapters)."""
    events = [
        {
            "d": e.day,
            "t": round((e.t_seconds - lesson_start_seconds(e.day)) / 60.0, 2),
            "s": e.target_subject,
            "o": e.y if e.y is not None else "NA",
            "sec": round(e.duration_s, 1),
            **(
                {"co": [t for t in e.all_tags if t != e.target_subject]}
                if len(e.all_tags) > 1
                else {}
            ),
        }
        for e in snapshot.events
    ]
    return canonical_json(
        {
            "format": HISTORY_SERIALIZATION_VERSION,
            "legend": {
                "d": "simulated day of the lesson (1 lesson per day)",
                "t": "minutes since the start of that day's lesson",
                "s": "target subject of the exercise",
                "o": "outcome: 1 = error, 0 = correct, NA = not assessable",
                "sec": "simulated response duration in seconds",
                "co": "other subjects also tagged on the exercise",
            },
            "student": student_alias(snapshot.trajectory_id),
            "prediction_day": snapshot.as_of_day,
            "subjects": list(snapshot.eligible_subject_ids),
            "events": events,
        }
    )


# --------------------------------------------------------------------------------------------
# Usage, cost and budget (W8)
# --------------------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class UsageRecord:
    component: Component
    category: CostCategory
    requests: int = 0
    primitive_evaluations: int = 0
    input_tokens: int | None = None
    output_tokens: int | None = None
    reasoning_tokens: int | None = None
    cached_tokens: int | None = None
    credits: float | None = None
    cost_usd_observed: float | None = None
    """Provider-reported charge; ``None`` when not reported."""
    cost_usd_estimated: float | None = None
    cost_basis: str = ""
    """Pricing assumption or provider field used for the cost (never invented)."""
    retries: int = 0
    wall_ms: float | None = None
    cpu_ms: float | None = None
    peak_memory_bytes: int | None = None
    phases_ms: Mapping[str, float] = field(default_factory=dict)


class BudgetExceeded(RuntimeError):
    pass


class BudgetLedger(Protocol):
    """Shared, thread-safe expenditure guard across concurrent workstreams/providers."""

    def reserve(self, component: Component, usd: float, *, key: str) -> None:
        """Atomically reserve ``usd`` or raise ``BudgetExceeded`` (no call may start without)."""
        ...

    def settle(self, key: str, usage: UsageRecord) -> None: ...

    def release(self, key: str) -> None: ...

    def remaining_usd(self, component: Component) -> float: ...


# --------------------------------------------------------------------------------------------
# Predictions (W3/W4/W5)
# --------------------------------------------------------------------------------------------


def order_by_risk(scores: Mapping[str, float]) -> tuple[str, ...]:
    """Highest score first; exact ties broken by ascending subject id (deterministic)."""
    for value in scores.values():
        if not math.isfinite(value):
            raise ValueError("non-finite score")
    return tuple(sorted(scores, key=lambda s: (-scores[s], s)))


@dataclass(frozen=True, slots=True)
class PredictionRecord:
    snapshot_id: str
    trajectory_id: str
    day: int
    model_key: ModelKey
    model_id: str
    model_version: str
    eligible_subject_ids: tuple[str, ...]
    status: PredictionStatus
    ordered_subject_ids: tuple[str, ...]
    """Functional output; empty unless ``status == "OK"``."""
    score_semantics: ScoreSemantics
    risk_by_subject: Mapping[str, float] | None
    """Error probabilities (only for ``PROBABILITY`` semantics)."""
    raw_scores: Mapping[str, float] | None
    """Raw provider scores (ordinal or probability) exactly as returned."""
    usage: UsageRecord
    latency_ms: float
    failure_detail: str | None = None
    raw_response_sha256: tuple[str, ...] = ()
    adapter_config_fingerprint: str = ""

    def __post_init__(self) -> None:
        if self.status == "OK":
            if sorted(self.ordered_subject_ids) != sorted(self.eligible_subject_ids):
                raise ValueError("ranking must cover exactly the eligible subjects")
            if len(set(self.ordered_subject_ids)) != len(self.ordered_subject_ids):
                raise ValueError("duplicate subject in ranking")
            if self.score_semantics == "PROBABILITY":
                if self.risk_by_subject is None:
                    raise ValueError("probability semantics requires risk_by_subject")
                for p in self.risk_by_subject.values():
                    if not (math.isfinite(p) and 0.0 <= p <= 1.0):
                        raise ValueError("probability outside [0, 1]")
                if order_by_risk(self.risk_by_subject) != self.ordered_subject_ids:
                    raise ValueError("ranking inconsistent with probabilities")
            elif self.risk_by_subject is not None:
                raise ValueError("risk_by_subject only allowed for PROBABILITY semantics")
        elif self.ordered_subject_ids:
            raise ValueError("failed predictions carry no ranking")

    def document(self) -> dict[str, Any]:
        return asdict(self)


class PredictorAdapter(Protocol):
    model_key: ModelKey
    model_id: str
    model_version: str

    def config_fingerprint(self) -> str: ...

    def predict(self, snapshot: HistorySnapshot) -> PredictionRecord:
        """Never raises for provider failures: returns an explicit failed record instead."""
        ...


# --------------------------------------------------------------------------------------------
# Simulator (W2) and correction (W1)
# --------------------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class SimulatedResponse:
    position: int
    exercise_id: str
    response_text: str
    duration_s: float
    """SIMULATED duration."""


@dataclass(frozen=True, slots=True)
class LessonSimulationRequest:
    """Everything the simulator may see. Deliberately contains no predictor information."""

    trajectory_id: str
    profile_id: str
    day: int
    plan: LessonPlan
    items: tuple[ExerciseItem, ...]
    private_state: Mapping[str, Any]
    """Opaque simulator-private state before the lesson (never exposed to predictors)."""
    own_history: tuple[HistoricalEvent, ...]
    elapsed_day: int | None = None
    """LP-R calendar day of the lesson (None: daily calendar, elapsed day == lesson index).

    ``day`` stays the lesson index; retention decay and target gaps use ``elapsed_day``."""


@dataclass(frozen=True, slots=True)
class LessonSimulationResult:
    trajectory_id: str
    day: int
    responses: tuple[SimulatedResponse, ...]
    private_state_after: Mapping[str, Any]
    provenance: Mapping[str, Any]
    usage: UsageRecord


@dataclass(frozen=True, slots=True)
class CorrectionResult:
    exercise_id: str
    response_text: str
    outcome_status: OutcomeStatus
    matched_answer: str | None
    rule: str
    correction_version: str


class Corrector(Protocol):
    version: str

    def correct(self, item: ExerciseItem, response_text: str) -> CorrectionResult: ...


# --------------------------------------------------------------------------------------------
# Evaluation (W7)
# --------------------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class EvaluationAssociation:
    """One prediction (pre-lesson, per subject) joined to one observed exercise outcome."""

    trajectory_id: str
    profile_id: str
    day: int
    lesson_id: str
    event_id: str
    exercise_id: str
    subject_id: str
    y: int | None
    model_key: ModelKey
    snapshot_id: str
    prediction_status: PredictionStatus
    risk: float | None
    raw_score: float | None
    rank_position: int | None
    """1-based position of ``subject_id`` in the model's full ranking."""
    n_ranked: int
