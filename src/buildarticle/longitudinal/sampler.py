"""Exogenous subject sampler of the longitudinal pilot (W1).

The full schedule of a trajectory is a pure function of ``(seed, trajectory_id)``, the sampling
configuration and the eligible bank. ``schedule`` accepts nothing else: no prediction, outcome,
metric, profile parameter or simulator state can reach it, so the sampled subjects and
exercises are independent of every competitor by construction.

Subject stream: the eligible subjects are permuted once per block with a seeded hash ranking and
the blocks are concatenated. Each day takes the next ``subjects_per_lesson`` distinct subjects of
the stream; a subject already taken in the same day (possible only at a block boundary) is
deferred and becomes the first candidate of the next day. After every day the cumulative target
exposure counts of any two subjects differ by at most one.

Exercises: ``exercises_per_subject`` items per sampled subject through ``ExerciseBank.retrieve``
with the within-lesson exclusion (a multi-tag item is used at most once per lesson) and, while the
pool allows it, the trajectory-level exclusion (no reuse inside the trajectory). Exhaustion of the
trajectory-level pool falls back to the lesson-level exclusion and is reported as a reuse event.

Paired design (``paired_schedule``): trajectories that share the replica index (``lp1-<P>-r<k>``)
use the same schedule key, hence the identical subjects and exercises (common random numbers).
"""

from __future__ import annotations

import json
import re
from collections.abc import Mapping, Sequence
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Literal

from buildarticle.longitudinal.contracts import (
    N_DAYS,
    ExerciseBank,
    ExerciseSlot,
    InsufficientCoverage,
    LessonPlan,
    canonical_json,
    fingerprint,
    lesson_id,
    sha256_text,
)

SAMPLING_VERSION = "lp-sampling-v1"
SlotOrder = Literal["interleaved", "blocked"]
_TRAJECTORY = re.compile(r"^lp1-([A-Za-z0-9]+)-r([1-9][0-9]*)$")


@dataclass(frozen=True, slots=True)
class SamplingConfig:
    version: str = SAMPLING_VERSION
    n_days: int = N_DAYS
    subjects_per_lesson: int = 4
    exercises_per_subject: int = 2
    slot_order: SlotOrder = "interleaved"
    paired_schedule: bool = True
    avoid_exercise_reuse_within_trajectory: bool = True

    def __post_init__(self) -> None:
        if self.version != SAMPLING_VERSION:
            raise ValueError(f"unsupported sampling version {self.version}")
        if not 1 <= self.n_days <= N_DAYS:
            raise ValueError(f"n_days outside 1..{N_DAYS}")
        if self.subjects_per_lesson < 1 or self.exercises_per_subject < 1:
            raise ValueError("lesson sizes must be positive")
        if self.slot_order not in ("interleaved", "blocked"):
            raise ValueError("unknown slot order")

    def fingerprint(self) -> str:
        return fingerprint(asdict(self))


def load_sampling_config(path: Path) -> SamplingConfig:
    raw: Mapping[str, Any] = json.loads(path.read_text("utf-8"))
    return SamplingConfig(
        version=str(raw["version"]),
        n_days=int(raw["n_days"]),
        subjects_per_lesson=int(raw["subjects_per_lesson"]),
        exercises_per_subject=int(raw["exercises_per_subject"]),
        slot_order="blocked" if raw["slot_order"] == "blocked" else "interleaved",
        paired_schedule=bool(raw["paired_schedule"]),
        avoid_exercise_reuse_within_trajectory=bool(raw["avoid_exercise_reuse_within_trajectory"]),
    )


def schedule_key(trajectory: str, *, paired: bool) -> str:
    """The seeding key of a trajectory's schedule (shared by paired trajectories)."""
    match = _TRAJECTORY.match(trajectory)
    if match is None:
        raise ValueError(f"invalid trajectory id {trajectory!r}")
    return f"lp1-pair-r{match.group(2)}" if paired else trajectory


def _permutation(subjects: Sequence[str], seed: int, key: str, block: int) -> list[str]:
    return sorted(
        subjects,
        key=lambda s: sha256_text(
            canonical_json([SAMPLING_VERSION, "subject-permutation", seed, key, block, s])
        ),
    )


def subject_days(
    subjects: Sequence[str], *, n_days: int, per_day: int, seed: int, key: str
) -> tuple[tuple[str, ...], ...]:
    """Distinct-within-day subject draws from the concatenated permutation stream."""
    if per_day > len(subjects):
        raise InsufficientCoverage(
            f"{per_day} distinct subjects per lesson requested, {len(subjects)} eligible"
        )
    pending: list[str] = []
    block = 0
    days: list[tuple[str, ...]] = []
    for _ in range(n_days):
        chosen: list[str] = []
        while len(chosen) < per_day:
            position = next((i for i, s in enumerate(pending) if s not in chosen), None)
            if position is None:
                pending.extend(_permutation(subjects, seed, key, block))
                block += 1
                continue
            chosen.append(pending.pop(position))
        days.append(tuple(chosen))
    return tuple(days)


@dataclass(frozen=True, slots=True)
class ReuseEvent:
    day: int
    subject_id: str
    detail: str


@dataclass(frozen=True, slots=True)
class ScheduleResult:
    trajectory_id: str
    seed: int
    schedule_key: str
    plans: tuple[LessonPlan, ...]
    reuse_events: tuple[ReuseEvent, ...]


class ExogenousSubjectSampler:
    """``contracts.SubjectSampler``: the complete schedule exists before any prediction."""

    def __init__(self, bank: ExerciseBank, config: SamplingConfig | None = None) -> None:
        self.bank = bank
        self.config = config or SamplingConfig()

    def schedule(self, trajectory_id: str, seed: int) -> tuple[LessonPlan, ...]:
        return self.build(trajectory_id, seed).plans

    def build(self, trajectory_id: str, seed: int) -> ScheduleResult:
        cfg = self.config
        key = schedule_key(trajectory_id, paired=cfg.paired_schedule)
        subjects = self.bank.eligible_subjects()
        days = subject_days(
            subjects, n_days=cfg.n_days, per_day=cfg.subjects_per_lesson, seed=seed, key=key
        )
        used_in_trajectory: set[str] = set()
        plans: list[LessonPlan] = []
        reuse: list[ReuseEvent] = []
        for day, sampled in enumerate(days, start=1):
            retrieval_lesson = f"{key}/d{day:02d}"
            used_in_lesson: list[str] = []
            picks: dict[str, tuple[str, ...]] = {}
            for subject in sampled:
                exclude = list(used_in_lesson)
                if cfg.avoid_exercise_reuse_within_trajectory:
                    exclude.extend(sorted(used_in_trajectory - set(used_in_lesson)))
                try:
                    ids = self.bank.retrieve(
                        subject,
                        trajectory_id=key,
                        lesson_id=retrieval_lesson,
                        seed=seed,
                        n=cfg.exercises_per_subject,
                        exclude=exclude,
                    )
                except InsufficientCoverage:
                    if not cfg.avoid_exercise_reuse_within_trajectory:
                        raise
                    ids = self.bank.retrieve(
                        subject,
                        trajectory_id=key,
                        lesson_id=retrieval_lesson,
                        seed=seed,
                        n=cfg.exercises_per_subject,
                        exclude=used_in_lesson,
                    )
                    reuse.append(
                        ReuseEvent(day, subject, "trajectory pool exhausted; exercise reuse")
                    )
                picks[subject] = ids
                used_in_lesson.extend(ids)
            used_in_trajectory.update(used_in_lesson)
            plans.append(self._plan(trajectory_id, day, sampled, picks))
        return ScheduleResult(trajectory_id, seed, key, tuple(plans), tuple(reuse))

    def _plan(
        self,
        trajectory: str,
        day: int,
        sampled: tuple[str, ...],
        picks: Mapping[str, tuple[str, ...]],
    ) -> LessonPlan:
        if self.config.slot_order == "interleaved":
            order = [
                (subject, picks[subject][r])
                for r in range(self.config.exercises_per_subject)
                for subject in sampled
            ]
        else:
            order = [(subject, eid) for subject in sampled for eid in picks[subject]]
        slots = tuple(
            ExerciseSlot(
                position=position,
                target_subject=subject,
                exercise_id=eid,
                all_tags=self.bank.item(eid).all_tags,
            )
            for position, (subject, eid) in enumerate(order)
        )
        return LessonPlan(
            trajectory_id=trajectory,
            day=day,
            lesson_id=lesson_id(trajectory, day),
            sampled_subjects=sampled,
            slots=slots,
        )


# --------------------------------------------------------------------------------------------
# Schedule documents, fingerprints and exposure statistics
# --------------------------------------------------------------------------------------------


def content_fingerprint(plans: Sequence[LessonPlan]) -> str:
    """Fingerprint of the schedule content without trajectory/lesson ids (equal for paired
    trajectories)."""
    return fingerprint(
        [
            {
                "day": p.day,
                "sampled_subjects": list(p.sampled_subjects),
                "slots": [[s.position, s.target_subject, s.exercise_id] for s in p.slots],
            }
            for p in plans
        ]
    )


def schedule_document(
    result: ScheduleResult, config: SamplingConfig, bank_fingerprint: str
) -> dict[str, Any]:
    body: dict[str, Any] = {
        "sampling_version": config.version,
        "sampling_config": asdict(config),
        "sampling_config_fingerprint": config.fingerprint(),
        "bank_fingerprint": bank_fingerprint,
        "trajectory_id": result.trajectory_id,
        "seed": result.seed,
        "schedule_key": result.schedule_key,
        "lessons": [asdict(p) for p in result.plans],
        "lesson_fingerprints": [p.fingerprint() for p in result.plans],
        "content_fingerprint": content_fingerprint(result.plans),
        "reuse_events": [asdict(e) for e in result.reuse_events],
    }
    body["schedule_fingerprint"] = fingerprint(body)
    return body


def exposure_statistics(
    plans: Sequence[LessonPlan], subjects: Sequence[str], n_days: int
) -> dict[str, Any]:
    """Target exposure counts and spacing (days between successive lessons of a subject)."""
    days_by_subject: dict[str, list[int]] = {s: [] for s in subjects}
    exercises: dict[str, int] = dict.fromkeys(subjects, 0)
    cotag: dict[str, int] = dict.fromkeys(subjects, 0)
    lessons_with_cross_tag = 0
    used: list[str] = []
    for plan in plans:
        for subject in plan.sampled_subjects:
            days_by_subject[subject].append(plan.day)
        sampled = set(plan.sampled_subjects)
        crossed = False
        for slot in plan.slots:
            exercises[slot.target_subject] += 1
            used.append(slot.exercise_id)
            for tag in slot.all_tags:
                if tag != slot.target_subject and tag in cotag:
                    cotag[tag] += 1
                    crossed = crossed or tag in sampled
        lessons_with_cross_tag += int(crossed)
    per_subject: dict[str, Any] = {}
    all_gaps: list[int] = []
    for subject, days in days_by_subject.items():
        gaps = [b - a for a, b in zip(days, days[1:], strict=False)]
        all_gaps.extend(gaps)
        per_subject[subject] = {
            "lessons": len(days),
            "target_exercises": exercises[subject],
            "cotag_exposures": cotag[subject],
            "first_day": days[0] if days else None,
            "last_day": days[-1] if days else None,
            "min_gap_days": min(gaps) if gaps else None,
            "max_gap_days": max(gaps) if gaps else None,
            "mean_gap_days": round(sum(gaps) / len(gaps), 4) if gaps else None,
        }
    lesson_counts = [v["lessons"] for v in per_subject.values()]
    return {
        "per_subject": per_subject,
        "lessons_per_subject_min": min(lesson_counts),
        "lessons_per_subject_max": max(lesson_counts),
        "gap_days_min": min(all_gaps) if all_gaps else None,
        "gap_days_max": max(all_gaps) if all_gaps else None,
        "first_exposure_day_max": max(
            (v["first_day"] for v in per_subject.values() if v["first_day"] is not None),
            default=None,
        ),
        "trailing_gap_days_max": max(
            (n_days - v["last_day"] for v in per_subject.values() if v["last_day"] is not None),
            default=None,
        ),
        "exercises_total": len(used),
        "distinct_exercises": len(set(used)),
        "lessons_with_cotag_of_another_sampled_subject": lessons_with_cross_tag,
    }
