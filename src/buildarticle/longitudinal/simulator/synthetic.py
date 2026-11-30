"""SYNTHETIC exercise bank, schedule and MOCK trajectory driver for W2 tests and smoke runs.

Everything here is synthetic (no STAPLE text, no SLAM values) and exists only so the simulator
can be exercised end to end before the W1 bank/sampler and the W6 engine are integrated. The
schedule sampler mirrors the proposed design (4 distinct subjects x 2 exercises per lesson,
exogenous keyed sampling) but is NOT the W1 sampler.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any

from buildarticle.longitudinal.contracts import (
    CorrectionResult,
    Corrector,
    ExerciseItem,
    ExerciseSlot,
    HistoricalEvent,
    InsufficientCoverage,
    LessonPlan,
    LessonSimulationRequest,
    LessonSimulationResult,
    event_id,
    fingerprint,
    lesson_id,
    lesson_start_seconds,
    trajectory_id,
)
from buildarticle.longitudinal.simulator.lesson import TraceRecord, trace_from_state
from buildarticle.longitudinal.simulator.mock import MockCorrector, MockSimulator
from buildarticle.longitudinal.simulator.profiles import ProfileSet
from buildarticle.longitudinal.simulator.state import initial_state, keyed_uniform

ATTEMPT_GAP_S = 5

_EN = (
    "the",
    "red",
    "cat",
    "eats",
    "bread",
    "today",
    "my",
    "small",
    "dog",
    "drinks",
    "water",
    "we",
    "see",
    "a",
    "big",
    "house",
    "they",
    "read",
    "new",
    "books",
)
_PT = (
    "o",
    "vermelho",
    "gato",
    "come",
    "pão",
    "hoje",
    "meu",
    "pequeno",
    "cão",
    "bebe",
    "água",
    "nós",
    "vemos",
    "uma",
    "grande",
    "casa",
    "eles",
    "leem",
    "novos",
    "livros",
)


def _sentence(words: Sequence[str], *key: object) -> str:
    n = 4 + int(keyed_uniform("syn-len", *key) * 7)
    picks = [words[int(keyed_uniform("syn-w", *key, i) * len(words))] for i in range(n)]
    return " ".join(picks)


@dataclass
class SyntheticBank:
    """SYNTHETIC bank: ``n_subjects`` subjects with ``items_per_subject`` items each."""

    n_subjects: int = 16
    items_per_subject: int = 40
    co_tag_share: float = 0.3
    seed: int = 7
    _items: dict[str, ExerciseItem] = field(default_factory=dict, init=False)
    _by_subject: dict[str, list[str]] = field(default_factory=dict, init=False)
    bank_fingerprint: str = field(default="", init=False)

    def __post_init__(self) -> None:
        subjects = self.eligible_subjects()
        for si, s in enumerate(subjects):
            for k in range(self.items_per_subject):
                key = (self.seed, s, k)
                tags = {s}
                if keyed_uniform("syn-co", *key) < self.co_tag_share:
                    other = subjects[int(keyed_uniform("syn-co-pick", *key) * len(subjects))]
                    tags.add(other)
                prompt = _sentence(_EN, *key)
                ref = _sentence(_PT, *key)
                eid = fingerprint({"synthetic": True, "subject": s, "k": k, "seed": self.seed})
                item = ExerciseItem(
                    exercise_id=eid,
                    prompt=f"{prompt} ({si}.{k})",
                    reference_answer=ref,
                    accepted_answers=(ref, ref + " mesmo"),
                    all_tags=tuple(sorted(tags)),
                    source_language="en",
                    target_language="pt",
                    provenance={"kind": "SYNTHETIC"},
                )
                self._items[eid] = item
                self._by_subject.setdefault(s, []).append(eid)
        self.bank_fingerprint = fingerprint(sorted(self._items))

    def eligible_subjects(self) -> tuple[str, ...]:
        return tuple(f"syn.subject_{i:02d}" for i in range(self.n_subjects))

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
        pool = [e for e in self._by_subject[subject_id] if e not in set(exclude)]
        if len(pool) < n:
            raise InsufficientCoverage(subject_id)
        pool.sort(key=lambda e: keyed_uniform("syn-retrieve", seed, trajectory_id, lesson_id, e))
        return tuple(pool[:n])


def synthetic_plans(
    bank: SyntheticBank,
    trajectory: str,
    seed: int,
    n_days: int,
    subjects_per_lesson: int = 4,
    exercises_per_subject: int = 2,
) -> tuple[LessonPlan, ...]:
    """Exogenous keyed schedule (SYNTHETIC stand-in for the W1 sampler)."""
    subjects = bank.eligible_subjects()
    plans = []
    used: set[str] = set()
    for day in range(1, n_days + 1):
        lid = lesson_id(trajectory, day)
        chosen = sorted(
            sorted(subjects, key=lambda s: keyed_uniform("syn-sched", seed, trajectory, day, s))[
                :subjects_per_lesson
            ]
        )
        slots: list[ExerciseSlot] = []
        for s in chosen:
            in_lesson = [sl.exercise_id for sl in slots]
            try:  # prefer exercises not yet seen in the trajectory, else allow repeats
                picked = bank.retrieve(
                    s,
                    trajectory_id=trajectory,
                    lesson_id=lid,
                    seed=seed,
                    n=exercises_per_subject,
                    exclude=tuple(sorted(used)),
                )
            except InsufficientCoverage:
                picked = bank.retrieve(
                    s,
                    trajectory_id=trajectory,
                    lesson_id=lid,
                    seed=seed,
                    n=exercises_per_subject,
                    exclude=in_lesson,
                )
            for eid in picked:
                used.add(eid)
                slots.append(ExerciseSlot(len(slots), s, eid, bank.item(eid).all_tags))
        plans.append(LessonPlan(trajectory, day, lid, tuple(chosen), tuple(slots)))
    return tuple(plans)


@dataclass(frozen=True)
class MockTrajectory:
    trajectory_id: str
    results: tuple[LessonSimulationResult, ...]
    events: tuple[HistoricalEvent, ...]
    trace: tuple[TraceRecord, ...]


def events_from_result(
    plan: LessonPlan, result: LessonSimulationResult, corrections: Sequence[CorrectionResult]
) -> list[HistoricalEvent]:
    """Public events of one lesson (sequential timestamps, fixed 5 s gap)."""
    t = lesson_start_seconds(plan.day)
    out = []
    for slot, resp, corr in zip(plan.slots, result.responses, corrections, strict=True):
        y = {"CORRECT": 0, "INCORRECT": 1, "NOT_ASSESSABLE": None}[corr.outcome_status]
        out.append(
            HistoricalEvent(
                event_id=event_id(plan.lesson_id, slot.position),
                trajectory_id=plan.trajectory_id,
                lesson_id=plan.lesson_id,
                day=plan.day,
                position=slot.position,
                t_seconds=t,
                target_subject=slot.target_subject,
                all_tags=slot.all_tags,
                exercise_id=slot.exercise_id,
                y=y,
                outcome_status=corr.outcome_status,
                duration_s=resp.duration_s,
            )
        )
        t += round(resp.duration_s) + ATTEMPT_GAP_S
    return out


def run_mock_trajectory(
    profiles: ProfileSet,
    profile_id: str,
    *,
    replica: int = 1,
    seed: int = 20261130,
    bank: SyntheticBank | None = None,
    n_days: int = 50,
    corrector: Corrector | None = None,
) -> MockTrajectory:
    """Generate one MOCK trajectory day by day (state -> lesson -> correction -> history)."""
    bank = bank or SyntheticBank()
    corr = corrector or MockCorrector()
    tid = trajectory_id(profile_id, replica)
    plans = synthetic_plans(bank, tid, seed, n_days)
    sim = MockSimulator(profiles, corr)
    state: dict[str, Any] = initial_state(
        profiles.profile(profile_id),
        trajectory_id=tid,
        seed=seed,
        subject_ids=bank.eligible_subjects(),
        profile_fingerprint=profiles.fingerprint,
    ).to_mapping()
    results: list[LessonSimulationResult] = []
    events: list[HistoricalEvent] = []
    trace: list[TraceRecord] = []
    for plan in plans:
        items = tuple(bank.item(s.exercise_id) for s in plan.slots)
        request = LessonSimulationRequest(
            trajectory_id=tid,
            profile_id=profile_id,
            day=plan.day,
            plan=plan,
            items=items,
            private_state=state,
            own_history=tuple(events),
        )
        result = sim.simulate(request)
        corrections = [
            corr.correct(bank.item(r.exercise_id), r.response_text) for r in result.responses
        ]
        events.extend(events_from_result(plan, result, corrections))
        trace.extend(trace_from_state(result.private_state_after))
        results.append(result)
        state = dict(result.private_state_after)
    return MockTrajectory(tid, tuple(results), tuple(events), tuple(trace))
