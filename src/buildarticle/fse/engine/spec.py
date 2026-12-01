"""Trajectory specification of the FSE engine (T2.1) and its persisted form.

A spec binds one trajectory to its inputs: profile key (A, D or E), calendar (daily or irregular),
replica, the elapsed-day sequence, the exogenous agenda, the derived seeds, the profile
configuration fingerprint, the STAPLE bank path with its expected fingerprint, and the correction
contract version. Calendars, agendas and profiles are produced by T1; this module only validates
them (``buildarticle.fse.calendars``, ``buildarticle.fse.agenda``, ``buildarticle.fse.profiles``
are consumed through ``generation.t1_bridge``).
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from buildarticle.fse import contracts as fse
from buildarticle.fse.engine.clock import validate_elapsed_days
from buildarticle.fse.engine.constants import (
    ATTRIBUTION_VERSION,
    MEMORY_MODE,
    SPEC_FORMAT,
    STEERING_MODE,
)
from buildarticle.fse.engine.errors import FseIntegrityError, TrajectorySpecError
from buildarticle.fse.engine.plan import (
    AgendaLesson,
    agenda_from_document,
    agenda_to_document,
    validate_agenda,
)
from buildarticle.fse.engine.traits import outcome_seed, validate_initial_state
from buildarticle.longitudinal.simulator.profiles import ProfileSet
from buildarticle.longitudinal.staple import StapleExerciseBank


@dataclass(frozen=True, slots=True)
class TrajectorySpec:
    profile_key: str
    calendar: str
    replica: int
    n_lessons: int
    elapsed_days: tuple[int, ...]
    agenda: tuple[AgendaLesson, ...]
    outcome_seed: int
    profile_fingerprint: str
    eligible_subjects: tuple[str, ...]
    bank_dir: str
    bank_fingerprint: str
    corrector_version: str
    initial_state_sha256: str

    @property
    def trajectory_id(self) -> str:
        return fse.trajectory_id(self.profile_key, self.calendar, self.replica)

    @property
    def cell(self) -> str:
        return fse.cell_of(self.profile_key, self.calendar)


def make_trajectory_spec(
    *,
    profile_key: str,
    calendar: str,
    replica: int,
    profiles: ProfileSet,
    elapsed_days: Sequence[int],
    agenda: Sequence[AgendaLesson],
    bank: StapleExerciseBank,
    bank_dir: str,
    bank_fingerprint: str,
    corrector_version: str,
    initial_state: Mapping[str, Any],
) -> TrajectorySpec:
    """Validate every input against the design and return the spec.

    ``initial_state`` is the private state before lesson 1 (T1 ``initial_state_fse``, converted with
    ``to_mapping()`` and the target-only-v2 marker). It is checked against the spec, not re-derived.
    """
    if profile_key not in fse.PROFILES or profile_key not in profiles.profiles:
        raise TrajectorySpecError(f"unknown profile {profile_key!r}")
    if calendar not in fse.CALENDARS:
        raise TrajectorySpecError(f"unknown calendar {calendar!r}")
    if replica not in fse.REPLICAS:
        raise TrajectorySpecError(f"unknown replica {replica!r}")
    shared = profiles.shared
    if shared.steering_mode != STEERING_MODE:
        raise TrajectorySpecError("FSE requires INTENDED_OUTCOME steering")
    if shared.longitudinal_memory != MEMORY_MODE:
        raise TrajectorySpecError("FSE requires longitudinal_memory NONE")
    if shared.co_tag_risk_weight != 0.0:
        raise TrajectorySpecError("co-tag policy NONE requires co_tag_risk_weight 0")
    if bank.bank_fingerprint != bank_fingerprint:
        raise TrajectorySpecError("bank fingerprint differs from the expected value")
    days = list(elapsed_days)
    n_lessons = len(days)
    try:
        validate_elapsed_days(days, calendar, n_lessons)
    except ValueError as exc:
        raise TrajectorySpecError(str(exc)) from exc
    eligible = tuple(bank.eligible_subjects())
    validate_agenda(
        agenda,
        n_lessons=n_lessons,
        eligible_subjects=eligible,
        exercise_ids=set(bank.exercise_ids()),
    )
    trajectory_id = fse.trajectory_id(profile_key, calendar, replica)
    seed = outcome_seed(replica, profile_key, calendar)
    validate_initial_state(
        initial_state,
        profiles=profiles,
        trajectory_id=trajectory_id,
        profile_key=profile_key,
        outcome_seed_value=seed,
        subjects=eligible,
    )
    return TrajectorySpec(
        profile_key=profile_key,
        calendar=calendar,
        replica=replica,
        n_lessons=n_lessons,
        elapsed_days=tuple(days),
        agenda=tuple(agenda),
        outcome_seed=seed,
        profile_fingerprint=profiles.fingerprint,
        eligible_subjects=eligible,
        bank_dir=bank_dir,
        bank_fingerprint=bank_fingerprint,
        corrector_version=corrector_version,
        initial_state_sha256=fse.sha256_of_json(dict(initial_state)),
    )


def spec_to_document(spec: TrajectorySpec) -> dict[str, Any]:
    agenda_doc = agenda_to_document(spec.agenda)
    doc: dict[str, Any] = {
        "format": SPEC_FORMAT,
        "trajectory_id": spec.trajectory_id,
        "cell": spec.cell,
        "profile_key": spec.profile_key,
        "calendar": spec.calendar,
        "replica": spec.replica,
        "n_lessons": spec.n_lessons,
        "elapsed_days": list(spec.elapsed_days),
        "elapsed_days_sha256": fse.sha256_of_json(list(spec.elapsed_days)),
        "agenda": agenda_doc,
        "agenda_sha256": fse.sha256_of_json(agenda_doc),
        "outcome_seed": spec.outcome_seed,
        "profile_fingerprint": spec.profile_fingerprint,
        "eligible_subjects": list(spec.eligible_subjects),
        "bank_dir": spec.bank_dir,
        "bank_fingerprint": spec.bank_fingerprint,
        "corrector_version": spec.corrector_version,
        "initial_state_sha256": spec.initial_state_sha256,
        "attribution_version": ATTRIBUTION_VERSION,
        "steering_mode": STEERING_MODE,
        "memory_mode": MEMORY_MODE,
    }
    doc["spec_sha256"] = fse.sha256_of_json(doc)
    return doc


def spec_from_document(doc: Mapping[str, Any]) -> TrajectorySpec:
    """Rebuild a spec from its document, verifying every recorded hash."""
    if doc.get("format") != SPEC_FORMAT:
        raise FseIntegrityError("unexpected spec format")
    body = {key: value for key, value in doc.items() if key != "spec_sha256"}
    if fse.sha256_of_json(body) != doc.get("spec_sha256"):
        raise FseIntegrityError("spec document does not match its hash")
    if fse.sha256_of_json(doc["elapsed_days"]) != doc["elapsed_days_sha256"]:
        raise FseIntegrityError("elapsed days do not match their hash")
    agenda_doc = doc["agenda"]
    if fse.sha256_of_json(agenda_doc) != doc["agenda_sha256"]:
        raise FseIntegrityError("agenda does not match its hash")
    return TrajectorySpec(
        profile_key=str(doc["profile_key"]),
        calendar=str(doc["calendar"]),
        replica=int(doc["replica"]),
        n_lessons=int(doc["n_lessons"]),
        elapsed_days=tuple(int(d) for d in doc["elapsed_days"]),
        agenda=agenda_from_document(agenda_doc),
        outcome_seed=int(doc["outcome_seed"]),
        profile_fingerprint=str(doc["profile_fingerprint"]),
        eligible_subjects=tuple(str(s) for s in doc["eligible_subjects"]),
        bank_dir=str(doc["bank_dir"]),
        bank_fingerprint=str(doc["bank_fingerprint"]),
        corrector_version=str(doc["corrector_version"]),
        initial_state_sha256=str(doc["initial_state_sha256"]),
    )
