"""Bridge to the T1 deliverables for trajectory initialisation (T2.4).

T2 consumes three T1 entry points and does not re-implement them:

* ``buildarticle.fse.calendars.calendar_for(calendar, replica)`` -> elapsed days;
* ``buildarticle.fse.agenda.build_agenda(replica, bank=...)`` -> ``Agenda`` whose ``lessons`` carry
  ``lesson_index``, ``sampled_subjects`` and ``slots`` (the T2 bridge aliases);
* ``buildarticle.fse.profiles.load_fse_profiles()`` -> mapping whose ``profile_set`` is the
  ``ProfileSet`` (A, D, E), and ``initial_state_fse(...)`` -> the starting ``LearnerState``.

The imports are lazy, so the engine and driver do not depend on T1 at import time. A missing module
raises ``T1Unavailable`` with the reason.
"""

from __future__ import annotations

import importlib
from collections.abc import Iterable, Mapping, Sequence
from pathlib import Path
from typing import Any

from buildarticle.fse import contracts as fse
from buildarticle.fse.engine.constants import ATTRIBUTION_VERSION
from buildarticle.fse.engine.engine import TrajectoryEngine
from buildarticle.fse.engine.layout import TrajectoryLayout
from buildarticle.fse.engine.plan import AgendaLesson
from buildarticle.fse.engine.spec import make_trajectory_spec
from buildarticle.longitudinal.contracts import ExerciseSlot
from buildarticle.longitudinal.correction import AcceptedAnswerCorrector
from buildarticle.longitudinal.simulator.profiles import ProfileSet
from buildarticle.longitudinal.staple import StapleExerciseBank, load_bank


class T1Unavailable(ImportError):
    """A T1 interface is not importable."""


def _import(name: str) -> Any:
    try:
        return importlib.import_module(name)
    except ImportError as exc:
        raise T1Unavailable(f"{name} is not available: {exc}") from exc


def load_profiles() -> ProfileSet:
    loaded = _import("buildarticle.fse.profiles").load_fse_profiles()
    profile_set = loaded["profile_set"]
    if not isinstance(profile_set, ProfileSet):
        raise T1Unavailable("load_fse_profiles() did not return a ProfileSet under 'profile_set'")
    return profile_set


def elapsed_days(calendar: str, replica: int) -> list[int]:
    if replica not in fse.ACTIVE_REPLICAS:
        raise ValueError("replica is outside the active 100-day design")
    module = _import("buildarticle.fse.calendars")
    return [
        int(day) for day in module.calendar_for(calendar, replica) if day <= fse.ACTIVE_HORIZON_DAYS
    ]


def coerce_agenda(lessons: Iterable[Any]) -> tuple[AgendaLesson, ...]:
    """Accept ``AgendaLesson`` objects or duck-typed lessons with index and sampled subjects,
    ``slots`` whose items carry ``position``, ``target_subject``, ``exercise_id``, ``all_tags``)."""
    out: list[AgendaLesson] = []
    for lesson in lessons:
        if isinstance(lesson, AgendaLesson):
            out.append(lesson)
            continue
        slots = tuple(
            ExerciseSlot(
                position=int(slot.position),
                target_subject=str(slot.target_subject),
                exercise_id=str(slot.exercise_id),
                all_tags=tuple(str(tag) for tag in slot.all_tags),
            )
            for slot in lesson.slots
        )
        out.append(
            AgendaLesson(
                lesson_index=int(lesson.lesson_index),
                sampled_subjects=tuple(str(s) for s in lesson.sampled_subjects),
                slots=slots,
            )
        )
    return tuple(out)


def agenda(replica: int, bank: StapleExerciseBank) -> tuple[AgendaLesson, ...]:
    module = _import("buildarticle.fse.agenda")
    built = module.build_agenda(replica, bank=bank)
    lessons: Sequence[Any] = built.lessons
    return coerce_agenda(lessons)


def initial_state_mapping(
    profile_set: ProfileSet,
    *,
    profile_key: str,
    replica: int,
    calendar: str,
    subjects: Sequence[str],
) -> dict[str, Any]:
    """T1 starting private state as the mapping the spec expects (target-only-v2 marker set)."""
    module = _import("buildarticle.fse.profiles")
    state = module.initial_state_fse(
        profile_set,
        profile_key,
        replica=replica,
        calendar=calendar,
        subjects=list(subjects),
    )
    mapping: dict[str, Any] = dict(state.to_mapping())
    mapping["attribution_version"] = ATTRIBUTION_VERSION
    return mapping


def init_trajectory_from_t1(
    run_dir: Path,
    *,
    profile_key: str,
    calendar: str,
    replica: int,
    bank_dir: Path,
    bank_fingerprint: str,
    profiles: ProfileSet | None = None,
) -> TrajectoryEngine:
    """Create one trajectory from the T1 interfaces (idempotent for identical inputs)."""
    if profile_key not in fse.ACTIVE_PROFILES or replica not in fse.ACTIVE_REPLICAS:
        raise ValueError("trajectory is outside the active 100-day design")
    bank = load_bank(bank_dir, expected_fingerprint=bank_fingerprint)
    profile_set = profiles if profiles is not None else load_profiles()
    corrector = AcceptedAnswerCorrector()
    days = elapsed_days(calendar, replica)
    lessons = agenda(replica, bank)[: len(days)]
    if len(lessons) != len(days):
        raise ValueError("agenda is shorter than the active calendar")
    subjects = tuple(bank.eligible_subjects())
    initial: Mapping[str, Any] = initial_state_mapping(
        profile_set,
        profile_key=profile_key,
        replica=replica,
        calendar=calendar,
        subjects=subjects,
    )
    spec = make_trajectory_spec(
        profile_key=profile_key,
        calendar=calendar,
        replica=replica,
        profiles=profile_set,
        elapsed_days=days,
        agenda=lessons,
        bank=bank,
        bank_dir=str(bank_dir),
        bank_fingerprint=bank_fingerprint,
        corrector_version=corrector.version,
        initial_state=initial,
    )
    layout = TrajectoryLayout(run_dir, spec.trajectory_id)
    return TrajectoryEngine.create(
        layout, spec, dict(initial), bank=bank, profiles=profile_set, corrector=corrector
    )
