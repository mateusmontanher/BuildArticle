"""Lesson-level simulator logic shared by the external (Haiku) and mock simulators (W2).

``prepare_lesson`` derives, for every planned slot and before any answer exists:

* pre-lesson recall of the target subject and co-tags (``state.recall``);
* the item recall ``r_item = r_target * prod_co(1 - co_tag_risk_weight * (1 - r_co))``;
* ``p_correct = clip(sigmoid(logit(r_item) + length_logit_slope * log(words / reference)
  - item_difficulty_sd_logit * z_exercise + day_sd * z_day + item_sd * z_item))`` (keyed
  draws: ``z_exercise`` fixed per exercise id and shared by every trajectory, ``z_day`` one per
  day, ``z_item`` one per slot);
* the qualitative descriptor shown to the language model (``DescriptorBands``);
* the code-drawn intended correctness ``u_slot < p_correct`` (always computed; shown to the
  model only in ``INTENDED_OUTCOME`` steering mode; used directly by the mock);
* the SIMULATED duration (lognormal, see ``profiles.DurationModel``).

``finish_lesson`` applies the CORRECTED outcomes to the private state and returns the private
per-slot trace used by the diagnostics. Both are pure functions of the request.
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from dataclasses import asdict, dataclass

from buildarticle.longitudinal.contracts import (
    CorrectionResult,
    ExerciseItem,
    LessonSimulationRequest,
    OutcomeStatus,
)
from buildarticle.longitudinal.simulator.profiles import Profile, ProfileSet
from buildarticle.longitudinal.simulator.state import (
    Attempt,
    LearnerState,
    keyed_normal,
    keyed_uniform,
    logit,
    recall,
    sigmoid,
    update_after_lesson,
)

STATE_MODEL_VERSION = "lp-simulator-state-v1"


class SimulatorRequestError(ValueError):
    """The lesson request is inconsistent with the simulator state or plan."""


def check_attribution_version(request: LessonSimulationRequest, version: str) -> None:
    """Prevent a persisted trajectory from switching its practice attribution policy."""
    if version not in ("lp1", "target-only-v2"):
        raise ValueError("unknown attribution version")
    if request.private_state.get("attribution_version", "lp1") != version:
        raise SimulatorRequestError("private state attribution version mismatch")


@dataclass(frozen=True, slots=True)
class ItemPlan:
    """SIMULATOR-PRIVATE pre-lesson plan of one slot."""

    position: int
    exercise_id: str
    target_subject: str
    all_tags: tuple[str, ...]
    gap_days: int
    first_exposure: bool
    recall_target: float
    item_recall: float
    p_correct: float
    descriptor: str
    intended_correct: bool
    duration_s: float


@dataclass(frozen=True, slots=True)
class TraceRecord:
    """SIMULATOR-PRIVATE record of one simulated attempt (intended vs observed)."""

    trajectory_id: str
    profile_id: str
    day: int
    position: int
    target_subject: str
    gap_days: int
    first_exposure: bool
    recall_target: float
    p_correct: float
    descriptor: str
    intended_correct: bool
    outcome_status: OutcomeStatus
    y: int | None
    duration_s: float


def word_count(text: str) -> int:
    return max(1, len(text.split()))


def validate_request(profiles: ProfileSet, request: LessonSimulationRequest) -> LearnerState:
    """Check request/plan/state coherence and return the decoded private state."""
    state = LearnerState.from_mapping(request.private_state)
    plan = request.plan
    problems: list[str] = []
    if request.profile_id not in profiles.profiles:
        problems.append(f"unknown profile {request.profile_id!r}")
    if state.profile_id != request.profile_id:
        problems.append("state profile differs from request profile")
    if state.profile_fingerprint != profiles.fingerprint:
        problems.append("state was created with a different profile configuration")
    if state.trajectory_id != request.trajectory_id or plan.trajectory_id != request.trajectory_id:
        problems.append("trajectory mismatch between request, plan and state")
    if plan.day != request.day:
        problems.append("plan day differs from request day")
    if request.day != state.day_completed + 1:
        problems.append(f"expected day {state.day_completed + 1}, request is day {request.day}")
    positions = [s.position for s in plan.slots]
    if positions != sorted(set(positions)) or not positions:
        problems.append("slot positions must be non-empty, unique and ascending")
    items = {it.exercise_id: it for it in request.items}
    if len(items) != len(request.items):
        problems.append("duplicate items in request")
    for slot in plan.slots:
        item = items.get(slot.exercise_id)
        if item is None:
            problems.append(f"slot {slot.position}: exercise not among request items")
        elif slot.target_subject not in slot.all_tags:
            problems.append(f"slot {slot.position}: target subject not in all_tags")
    if problems:
        raise SimulatorRequestError("; ".join(problems))
    return state


def _duration(
    profile: Profile, state: LearnerState, day: int, position: int, item: ExerciseItem, p: float
) -> float:
    dm = profile.duration
    log_t = (
        math.log(dm.median_s_at_reference)
        + dm.prompt_length_elasticity
        * math.log(max(1, len(item.prompt)) / dm.reference_prompt_chars)
        + dm.weak_mastery_log_slope * (1.0 - p)
        + dm.day_log_sd * keyed_normal("lp-sim", state.seed, state.trajectory_id, day, "dur-day")
        + dm.log_sd
        * keyed_normal("lp-sim", state.seed, state.trajectory_id, day, position, "dur-item")
    )
    t = min(max(math.exp(log_t), dm.min_s), dm.max_s)
    return round(t, 1)


def elapsed_day_of(request: LessonSimulationRequest) -> int:
    """Calendar day of the lesson; equals the lesson index on a daily calendar."""
    if request.elapsed_day is None:
        return request.day
    if type(request.elapsed_day) is not int or request.elapsed_day < request.day:
        raise SimulatorRequestError("elapsed_day must be an integer >= lesson index")
    return request.elapsed_day


def prepare_lesson(profiles: ProfileSet, request: LessonSimulationRequest) -> tuple[ItemPlan, ...]:
    state = validate_request(profiles, request)
    profile = profiles.profile(request.profile_id)
    shared = profiles.shared
    items = {it.exercise_id: it for it in request.items}
    day = request.day  # lesson index: keys the reproducible random draws
    t_day = elapsed_day_of(request)  # calendar day: drives forgetting and target gaps
    z_day = keyed_normal("lp-sim", state.seed, state.trajectory_id, day, "day-noise")
    plans: list[ItemPlan] = []
    for slot in request.plan.slots:
        item = items[slot.exercise_id]
        target = state.subject(profile, slot.target_subject)
        r_target = recall(target, t_day)
        r_item = r_target
        for tag in slot.all_tags:
            if tag != slot.target_subject:
                r_co = recall(state.subject(profile, tag), t_day)
                r_item *= 1.0 - shared.co_tag_risk_weight * (1.0 - r_co)
        z_item = keyed_normal("lp-sim", state.seed, state.trajectory_id, day, slot.position, "item")
        x = (
            logit(r_item)
            + shared.length_logit_slope
            * math.log(word_count(item.prompt) / shared.reference_prompt_words)
            - shared.item_difficulty_sd_logit * keyed_normal("lp-sim-difficulty", slot.exercise_id)
            + profile.volatility.day_sd_logit * z_day
            + profile.volatility.item_sd_logit * z_item
        )
        p = min(max(sigmoid(x), shared.p_correct_min), shared.p_correct_max)
        u = keyed_uniform("lp-sim", state.seed, state.trajectory_id, day, slot.position, "intent")
        plans.append(
            ItemPlan(
                position=slot.position,
                exercise_id=slot.exercise_id,
                target_subject=slot.target_subject,
                all_tags=tuple(slot.all_tags),
                gap_days=t_day - target.last_day,
                first_exposure=target.attempts == 0,
                recall_target=r_target,
                item_recall=r_item,
                p_correct=p,
                descriptor=shared.descriptor_bands.describe(p),
                intended_correct=u < p,
                duration_s=_duration(profile, state, day, slot.position, item, p),
            )
        )
    return tuple(plans)


def finish_lesson(
    profiles: ProfileSet,
    request: LessonSimulationRequest,
    plans: Sequence[ItemPlan],
    corrections: Mapping[int, CorrectionResult],
    *,
    attribution_version: str = "lp1",
) -> tuple[dict[str, object], tuple[TraceRecord, ...]]:
    """Private state after the lesson (from CORRECTED outcomes) and the lesson trace."""
    check_attribution_version(request, attribution_version)
    state = validate_request(profiles, request)
    profile = profiles.profile(request.profile_id)
    shared = profiles.shared
    if sorted(corrections) != [p.position for p in plans]:
        raise SimulatorRequestError("corrections must cover exactly the planned positions")
    attempts: dict[str, list[Attempt]] = {}
    trace: list[TraceRecord] = []
    for plan in plans:
        outcome = corrections[plan.position].outcome_status
        if outcome not in ("CORRECT", "INCORRECT", "NOT_ASSESSABLE"):
            raise SimulatorRequestError("invalid corrected outcome")
        if attribution_version == "lp1" or outcome != "NOT_ASSESSABLE":
            attempts.setdefault(plan.target_subject, []).append(Attempt(1.0, outcome))
        if attribution_version == "lp1" and shared.co_tag_update_weight > 0:
            for tag in plan.all_tags:
                if tag != plan.target_subject:
                    attempts.setdefault(tag, []).append(
                        Attempt(shared.co_tag_update_weight, outcome)
                    )
        trace.append(
            TraceRecord(
                trajectory_id=request.trajectory_id,
                profile_id=request.profile_id,
                day=request.day,
                position=plan.position,
                target_subject=plan.target_subject,
                gap_days=plan.gap_days,
                first_exposure=plan.first_exposure,
                recall_target=plan.recall_target,
                p_correct=plan.p_correct,
                descriptor=plan.descriptor,
                intended_correct=plan.intended_correct,
                outcome_status=outcome,
                y={"CORRECT": 0, "INCORRECT": 1, "NOT_ASSESSABLE": None}[outcome],
                duration_s=plan.duration_s,
            )
        )
    after = update_after_lesson(
        state,
        profile,
        request.day,
        attempts,
        feedback_on_error=shared.feedback_on_error,
        elapsed_day=elapsed_day_of(request),
    )
    mapping: dict[str, object] = after.to_mapping()
    if attribution_version != "lp1":
        mapping["attribution_version"] = attribution_version
    mapping["last_lesson_trace"] = [asdict(t) for t in trace]
    return mapping, tuple(trace)


def trace_from_state(private_state_after: Mapping[str, object]) -> tuple[TraceRecord, ...]:
    """Recover the last-lesson trace stored in a private state mapping."""
    raw = private_state_after.get("last_lesson_trace", [])
    if not isinstance(raw, list):
        raise ValueError("last_lesson_trace must be a list")
    out: list[TraceRecord] = []
    for rec in raw:
        if not isinstance(rec, Mapping):
            raise ValueError("trace record must be a mapping")
        out.append(TraceRecord(**{str(k): v for k, v in rec.items()}))
    return tuple(out)
