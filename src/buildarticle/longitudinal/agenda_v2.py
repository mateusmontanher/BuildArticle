"""Candidate exogenous subject agenda and its pre-execution support audit.

This is developmental, not a frozen LP2 schedule. Exercise retrieval is deliberately
separate; callers must freeze and validate the resulting exercise agenda as well.
"""

import re
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

from buildarticle.longitudinal.contracts import (
    ExerciseBank,
    ExerciseSlot,
    InsufficientCoverage,
    LessonPlan,
    canonical_json,
    lesson_id,
    sha256_text,
)


def subject_agenda(
    subjects: Sequence[str], *, seed: int, lessons: int = 50, per_lesson: int = 4
) -> tuple[tuple[str, ...], ...]:
    """Seeded balanced selection with alternating preference for short/long gaps.

    Only the fixed subject list and schedule coordinates affect this function.
    """
    ids = tuple(sorted(subjects))
    if len(set(ids)) != len(ids) or per_lesson < 1 or len(ids) < per_lesson or lessons < 1:
        raise ValueError("invalid subject list or lesson dimensions")
    counts = dict.fromkeys(ids, 0)
    last = dict.fromkeys(ids, 0)
    result = []
    for day in range(1, lessons + 1):

        def priority(subject: str, day: int = day) -> tuple[int, int, str]:
            gap = day - last[subject] if last[subject] else day + 1
            # Allow a small exposure imbalance so planned interruptions can reach 8+ days.
            # The long-gap preference periodically catches up neglected subjects.
            gap_priority = gap if day % 6 in (1, 2, 3) else -gap
            tie = sha256_text(canonical_json(["agenda-v2", seed, day, subject]))
            return counts[subject] // 3, gap_priority, tie

        selected = tuple(sorted(ids, key=priority)[:per_lesson])
        for subject in selected:
            counts[subject] += 1
            last[subject] = day
        result.append(selected)
    return tuple(result)


def audit_agenda(agenda: Sequence[Sequence[str]]) -> dict[str, object]:
    """Count first exposures and pre-lesson gaps, at the target-lesson level."""
    last: dict[str, int] = {}
    exposures: Counter[str] = Counter()
    bins: Counter[str] = Counter()
    for day, subjects in enumerate(agenda, 1):
        if len(subjects) != len(set(subjects)):
            raise ValueError("subject repeated within lesson")
        for subject in subjects:
            if subject not in last:
                bins["first"] += 1
            else:
                gap = day - last[subject]
                bins["1" if gap == 1 else "2-3" if gap <= 3 else "4-7" if gap <= 7 else "8+"] += 1
            last[subject] = day
            exposures[subject] += 1
    return {
        "lessons": len(agenda),
        "target_lesson_exposures": dict(sorted(exposures.items())),
        "gap_support": {k: bins[k] for k in ("first", "1", "2-3", "4-7", "8+")},
    }


@dataclass(frozen=True, slots=True)
class PairedAgenda:
    plans_a: tuple[LessonPlan, ...]
    plans_d: tuple[LessonPlan, ...]
    reuse: tuple[tuple[int, str], ...]


def paired_exercise_agenda(bank: ExerciseBank, *, seed: int, replica: int = 1) -> PairedAgenda:
    """Generate a paired candidate with retrieval independent of profile and outcomes.

    In-trajectory reuse is permitted only when a subject's non-reused pool is exhausted;
    reuse never overrides the prohibition on duplicate exercises within the same lesson.
    """
    if replica < 1:
        raise ValueError("replica must be positive")
    key = f"lp2-pair-r{replica}"
    days = subject_agenda(bank.eligible_subjects(), seed=seed)
    used: set[str] = set()
    plans: dict[str, list[LessonPlan]] = {"A": [], "D": []}
    reuse: list[tuple[int, str]] = []
    for day, targets in enumerate(days, 1):
        picks: dict[str, tuple[str, ...]] = {}
        today: set[str] = set()
        for subject in targets:
            kwargs: dict[str, Any] = {
                "trajectory_id": key,
                "lesson_id": f"{key}/d{day:02d}",
                "seed": seed,
                "n": 2,
            }
            try:
                ids = bank.retrieve(subject, exclude=sorted(used | today), **kwargs)
            except InsufficientCoverage:
                ids = bank.retrieve(subject, exclude=sorted(today), **kwargs)
                reuse.append((day, subject))
            if len(ids) != 2 or len(set(ids)) != 2 or today.intersection(ids):
                raise ValueError("bank returned invalid or duplicate exercises")
            if any(subject not in bank.item(eid).all_tags for eid in ids):
                raise ValueError("retrieved item does not contain target")
            picks[subject] = ids
            today.update(ids)
        used.update(today)
        slots = tuple(
            ExerciseSlot(
                index,
                subject,
                picks[subject][round_index],
                bank.item(picks[subject][round_index]).all_tags,
            )
            for index, (round_index, subject) in enumerate(
                (r, subject) for r in range(2) for subject in targets
            )
        )
        for profile in ("A", "D"):
            trajectory = f"lp2-{profile}-r{replica}"
            plans[profile].append(
                LessonPlan(trajectory, day, lesson_id(trajectory, day), targets, slots)
            )
    return PairedAgenda(tuple(plans["A"]), tuple(plans["D"]), tuple(reuse))


_PAIRED_TID = re.compile(r"^lp2-(?P<profile>[AD])-r(?P<replica>[1-9][0-9]*)$")


class PairedAgendaSampler:
    """``SubjectSampler`` over the V2 paired agenda: A and D share one exercise sequence.

    The schedule depends only on the bank, the seed and the replica number - never on any
    prediction, outcome, ranking, metric or simulator state.
    """

    version = "lp-agenda-v2-paired"

    def __init__(self, bank: ExerciseBank) -> None:
        self.bank = bank

    def schedule(self, trajectory_id: str, seed: int) -> tuple[LessonPlan, ...]:
        m = _PAIRED_TID.match(trajectory_id)
        if m is None:
            raise ValueError(f"paired agenda needs lp2-<A|D>-r<n>, got {trajectory_id!r}")
        paired = paired_exercise_agenda(self.bank, seed=seed, replica=int(m.group("replica")))
        return paired.plans_a if m.group("profile") == "A" else paired.plans_d
