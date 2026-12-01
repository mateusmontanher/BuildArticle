"""Shared fixtures of the T2 tests: synthetic bank, fixture agenda, calendars, engine helpers.

Only synthetic exercise content is used (no STAPLE text). The learner parameters are the frozen
v2 profiles (A and D) read from the repository. The T1 profile E is not needed for T2 tests.
This module is a helper: it defines no test functions.
"""

from __future__ import annotations

import hashlib
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from buildarticle.fse import contracts as fse
from buildarticle.fse.engine.engine import TrajectoryEngine
from buildarticle.fse.engine.layout import TrajectoryLayout
from buildarticle.fse.engine.plan import AgendaLesson
from buildarticle.fse.engine.spec import TrajectorySpec, make_trajectory_spec
from buildarticle.fse.generation.t1_bridge import initial_state_mapping
from buildarticle.longitudinal import contracts as lp
from buildarticle.longitudinal.correction import AcceptedAnswerCorrector
from buildarticle.longitudinal.simulator.profiles import ProfileSet, load_profiles
from buildarticle.longitudinal.staple import (
    StapleExerciseBank,
    build_fixture_bank,
    load_bank,
    write_bank,
)

REPO = Path(__file__).resolve().parents[2]
PROFILES_V2 = REPO / "configs" / "longitudinal" / "profiles_v2.json"
SUBJECTS: tuple[str, ...] = tuple(f"subj-{i:02d}" for i in range(21))
IRREGULAR_GAPS: tuple[int, ...] = (1, 3, 1, 2, 1, 4, 1, 1, 2, 1, 5, 1, 2, 1)


def digest(*parts: object) -> str:
    return hashlib.sha256("|".join(str(p) for p in parts).encode("utf-8")).hexdigest()


def frozen_profiles() -> ProfileSet:
    return load_profiles(PROFILES_V2)


def make_bank(directory: Path) -> StapleExerciseBank:
    bank = build_fixture_bank({s: 6 for s in SUBJECTS}, multi_tag_pairs=12)
    write_bank(bank, directory)
    return load_bank(directory, expected_fingerprint=bank.bank_fingerprint)


def fixture_agenda(
    bank: StapleExerciseBank, n_lessons: int, label: str = "t2-fixture"
) -> tuple[AgendaLesson, ...]:
    """Deterministic agenda: 4 subjects per lesson, 2 exercises each, no repeat within a lesson."""
    subjects = list(bank.eligible_subjects())
    lessons: list[AgendaLesson] = []
    for k in range(1, n_lessons + 1):
        ranked = sorted(subjects, key=lambda s: digest(label, k, s))
        sampled = tuple(sorted(ranked[: fse.SUBJECTS_PER_LESSON]))
        slots: list[lp.ExerciseSlot] = []
        position = 0
        for subject in sampled:
            pool = sorted(bank.exercise_ids(subject), key=lambda e: digest(label, k, subject, e))
            for exercise_id in pool[: fse.EXERCISES_PER_SUBJECT]:
                item = bank.item(exercise_id)
                slots.append(
                    lp.ExerciseSlot(
                        position=position,
                        target_subject=subject,
                        exercise_id=exercise_id,
                        all_tags=tuple(item.all_tags),
                    )
                )
                position += 1
        lessons.append(AgendaLesson(lesson_index=k, sampled_subjects=sampled, slots=tuple(slots)))
    return tuple(lessons)


def daily_days(n_lessons: int) -> list[int]:
    return list(range(1, n_lessons + 1))


def irregular_days(n_lessons: int) -> list[int]:
    """Irregular calendar with pauses (gaps >= 2 are pause days, no lesson on them)."""
    days = [1]
    k = 0
    while len(days) < n_lessons:
        days.append(days[-1] + IRREGULAR_GAPS[k % len(IRREGULAR_GAPS)])
        k += 1
    return days[:n_lessons]


class CountingCorrector:
    """Wraps the frozen correction contract and counts every call (correct-once checks)."""

    def __init__(self) -> None:
        self._inner = AcceptedAnswerCorrector()
        self.calls = 0

    @property
    def version(self) -> str:
        return self._inner.version

    def correct(self, item: lp.ExerciseItem, response_text: str) -> lp.CorrectionResult:
        self.calls += 1
        return self._inner.correct(item, response_text)


def make_engine(
    run_dir: Path,
    bank: StapleExerciseBank,
    profiles: ProfileSet,
    *,
    days: Sequence[int],
    agenda: Sequence[AgendaLesson],
    profile_key: str = "A",
    calendar: str = "daily",
    replica: int = 1,
    corrector: lp.Corrector | None = None,
    bank_dir: Path | None = None,
) -> tuple[TrajectoryEngine, TrajectorySpec]:
    """Create a new trajectory on disk and return its engine (no lesson is generated yet)."""
    chosen_corrector = corrector if corrector is not None else AcceptedAnswerCorrector()
    initial = initial_state_mapping(
        profiles,
        profile_key=profile_key,
        replica=replica,
        calendar=calendar,
        subjects=tuple(bank.eligible_subjects()),
    )
    spec = make_trajectory_spec(
        profile_key=profile_key,
        calendar=calendar,
        replica=replica,
        profiles=profiles,
        elapsed_days=list(days),
        agenda=list(agenda),
        bank=bank,
        bank_dir=str(bank_dir if bank_dir is not None else run_dir / "bank"),
        bank_fingerprint=bank.bank_fingerprint,
        corrector_version=chosen_corrector.version,
        initial_state=initial,
    )
    layout = TrajectoryLayout(run_dir, spec.trajectory_id)
    engine = TrajectoryEngine.create(
        layout, spec, initial, bank=bank, profiles=profiles, corrector=chosen_corrector
    )
    return engine, spec


def frozen_plans_from(
    trajectory_id: str, agenda: Sequence[AgendaLesson]
) -> tuple[lp.LessonPlan, ...]:
    """The same agenda as frozen ``LessonPlan`` objects (frozen identifiers, <= 50 days)."""
    return tuple(
        lp.LessonPlan(
            trajectory_id=trajectory_id,
            day=lesson.lesson_index,
            lesson_id=lp.lesson_id(trajectory_id, lesson.lesson_index),
            sampled_subjects=lesson.sampled_subjects,
            slots=lesson.slots,
        )
        for lesson in agenda
    )


def read_json(path: Path) -> dict[str, Any]:
    import json

    loaded = json.loads(path.read_bytes().decode("utf-8"))
    assert isinstance(loaded, dict)
    return loaded
