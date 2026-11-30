"""LP-R3 deterministic synthetic sensitivity fixtures (target-only calendar snapshots).

Each fixture is a ``HistorySnapshot`` (base history or one named perturbation of it) plus the
expected direction of the perturbed subject's change in risk rank. Directions are *coherence*
expectations, not requirements to move: ``UP`` (rank may rise or stay, must not fall), ``DOWN``
(may fall or stay, must not rise), ``NONE_REQUIRED`` (presentation-only: the semantic content is
identical, so an ideal predictor's ranking is invariant). Presentation-only fixtures carry the
adapter presentation overrides (``input_order_seed``, ``subject_presentation``) to apply with
``dataclasses.replace`` on ``llm_v2.LlmAdapterConfig``.

History design: 8 subjects (real ids from the LP1 eligible list), 12 lessons on an irregular
calendar (``day`` = lesson index, elapsed days from ``t_seconds``), one target event per subject
per lesson, deterministic outcomes giving subject ``i`` exactly ``i + 1`` errors, some
not-assessable outcomes, and secondary tags as metadata only. Nothing reads LP1 data at import.
"""

from __future__ import annotations

import hashlib
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field, replace
from typing import Any, Literal

from buildarticle.longitudinal.contracts import (
    SECONDS_PER_DAY,
    HistoricalEvent,
    HistorySnapshot,
    OutcomeStatus,
    canonical_json,
)

FIXTURES_VERSION = "lp-r3-sensitivity-fixtures-v1"

LP1_ELIGIBLE_SUBJECT_IDS: tuple[str, ...] = (
    "clause_structure.infinitive_gerund_complements",
    "determiners.articles",
    "determiners.demonstratives",
    "determiners.possessives",
    "determiners.quantity_expressions",
    "lexical_phraseology.formulaic_expressions",
    "lexical_phraseology.numbers_dates_time",
    "modality_mood.imperative",
    "negation.negative_polarity_words",
    "negation.sentential_negation",
    "noun_phrase.plural_formation",
    "prepositions.place_time_direction",
    "prepositions.verb_governed",
    "pronouns.object_pronouns",
    "pronouns.subject_pronouns",
    "questions.wh_questions",
    "questions.yes_no_questions",
    "tense_aspect.past_simple",
    "tense_aspect.present_progressive",
    "tense_aspect.present_simple",
    "verb_forms.person_number_agreement",
)
"""Eligible ids of ``runs/longitudinal-pilot-v1/trajectories/lp1-A-r1/meta.json`` (hard-coded)."""

FIXTURE_SUBJECT_IDS: tuple[str, ...] = (
    "determiners.articles",
    "negation.sentential_negation",
    "prepositions.place_time_direction",
    "pronouns.object_pronouns",
    "questions.wh_questions",
    "tense_aspect.past_simple",
    "tense_aspect.present_simple",
    "verb_forms.person_number_agreement",
)
"""Sorted; subject ``FIXTURE_SUBJECT_IDS[i]`` has exactly ``i + 1`` base errors."""

FIXTURE_TRAJECTORY_ID = "lpr3-sensitivity-fixture"
LESSON_ELAPSED_DAYS: tuple[int, ...] = (1, 2, 3, 5, 6, 8, 9, 11, 13, 14, 16, 17)
"""Elapsed calendar day (1-based) of lesson index 1..12."""
PREDICTION_ELAPSED_DAY = 19
LESSON_START_S = 9 * 3_600
EVENT_SPACING_S = 90

Perturbation = Literal[
    "base",
    "increase_errors",
    "errors_to_correct",
    "recency",
    "permute_input_order",
    "opaque_relabel",
]
ExpectedDirection = Literal["UP", "DOWN", "NONE_REQUIRED"]

DEFAULT_INCREASE_SUBJECT = FIXTURE_SUBJECT_IDS[0]
DEFAULT_DECREASE_SUBJECT = FIXTURE_SUBJECT_IDS[-1]
DEFAULT_RECENCY_SUBJECT = FIXTURE_SUBJECT_IDS[3]
DEFAULT_PERMUTATION_SEED = 20261130


@dataclass(frozen=True, slots=True)
class SensitivityFixture:
    fixture_id: str
    perturbation: Perturbation
    snapshot: HistorySnapshot
    base_snapshot_id: str
    perturbed_subject: str | None
    expected_direction: ExpectedDirection
    semantics_changed: bool
    description: str
    presentation: Mapping[str, Any] = field(default_factory=dict)
    """Adapter config overrides (presentation-only fixtures); empty for semantic ones."""

    def document(self) -> dict[str, Any]:
        return {
            "fixtures_version": FIXTURES_VERSION,
            "fixture_id": self.fixture_id,
            "perturbation": self.perturbation,
            "snapshot_id": self.snapshot.snapshot_id,
            "base_snapshot_id": self.base_snapshot_id,
            "perturbed_subject": self.perturbed_subject,
            "expected_direction": self.expected_direction,
            "semantics_changed": self.semantics_changed,
            "description": self.description,
            "presentation": dict(self.presentation),
        }


def elapsed_day(t_seconds: int) -> int:
    return t_seconds // SECONDS_PER_DAY + 1


def _t(elapsed: int, position: int) -> int:
    return (elapsed - 1) * SECONDS_PER_DAY + LESSON_START_S + position * EVENT_SPACING_S


def _outcome(lesson: int, subject_index: int) -> OutcomeStatus:
    slot = (lesson - 1 + 3 * subject_index) % len(LESSON_ELAPSED_DAYS)
    if slot < subject_index + 1:
        return "INCORRECT"
    if slot == len(LESSON_ELAPSED_DAYS) - 1 and subject_index % 2 == 0:
        return "NOT_ASSESSABLE"
    return "CORRECT"


_Y: dict[OutcomeStatus, int | None] = {"CORRECT": 0, "INCORRECT": 1, "NOT_ASSESSABLE": None}


def _event(
    lesson: int,
    position: int,
    t_seconds: int,
    target: str,
    tags: Sequence[str],
    outcome: OutcomeStatus,
) -> HistoricalEvent:
    lesson_id = f"{FIXTURE_TRAJECTORY_ID}/L{lesson:02d}"
    key = f"{FIXTURES_VERSION}|{target}|{lesson}"
    return HistoricalEvent(
        event_id=f"{lesson_id}/p{position:02d}",
        trajectory_id=FIXTURE_TRAJECTORY_ID,
        lesson_id=lesson_id,
        day=lesson,
        position=position,
        t_seconds=t_seconds,
        target_subject=target,
        all_tags=tuple(sorted(set(tags) | {target})),
        exercise_id=hashlib.sha256(key.encode()).hexdigest(),
        y=_Y[outcome],
        outcome_status=outcome,
        duration_s=round(
            8.0 + (int(hashlib.sha256(key.encode()).hexdigest()[:4], 16) % 400) / 10, 1
        ),
    )


def _snapshot(events: Sequence[HistoricalEvent]) -> HistorySnapshot:
    return HistorySnapshot(
        trajectory_id=FIXTURE_TRAJECTORY_ID,
        as_of_day=len(LESSON_ELAPSED_DAYS) + 1,
        prediction_t_seconds=_t(PREDICTION_ELAPSED_DAY, 0),
        eligible_subject_ids=FIXTURE_SUBJECT_IDS,
        events=tuple(sorted(events, key=lambda e: e.t_seconds)),
    )


def base_snapshot() -> HistorySnapshot:
    subjects = FIXTURE_SUBJECT_IDS
    n = len(subjects)
    events: list[HistoricalEvent] = []
    for lesson, elapsed in enumerate(LESSON_ELAPSED_DAYS, start=1):
        for position in range(n):
            index = (position + lesson - 1) % n  # rotate within-lesson order
            target = subjects[index]
            tags = [subjects[(index + 1) % n]] if (lesson + index) % 4 == 0 else []
            events.append(
                _event(
                    lesson,
                    position,
                    _t(elapsed, position),
                    target,
                    tags,
                    _outcome(lesson, index),
                )
            )
    return _snapshot(events)


def _with_status(event: HistoricalEvent, status: OutcomeStatus) -> HistoricalEvent:
    return replace(event, outcome_status=status, y=_Y[status])


def _require(subject: str) -> None:
    if subject not in FIXTURE_SUBJECT_IDS:
        raise ValueError(f"unknown fixture subject {subject!r}")


def increase_errors(subject: str = DEFAULT_INCREASE_SUBJECT) -> SensitivityFixture:
    """Every CORRECT target outcome of ``subject`` becomes INCORRECT (NA kept)."""
    _require(subject)
    base = base_snapshot()
    events = [
        _with_status(e, "INCORRECT")
        if e.target_subject == subject and e.outcome_status == "CORRECT"
        else e
        for e in base.events
    ]
    return SensitivityFixture(
        fixture_id=f"increase_errors:{subject}",
        perturbation="increase_errors",
        snapshot=_snapshot(events),
        base_snapshot_id=base.snapshot_id,
        perturbed_subject=subject,
        expected_direction="UP",
        semantics_changed=True,
        description="the subject's correct target outcomes become errors (many more errors)",
    )


def errors_to_correct(subject: str = DEFAULT_DECREASE_SUBJECT) -> SensitivityFixture:
    """Every INCORRECT target outcome of ``subject`` becomes CORRECT (NA kept)."""
    _require(subject)
    base = base_snapshot()
    events = [
        _with_status(e, "CORRECT")
        if e.target_subject == subject and e.outcome_status == "INCORRECT"
        else e
        for e in base.events
    ]
    return SensitivityFixture(
        fixture_id=f"errors_to_correct:{subject}",
        perturbation="errors_to_correct",
        snapshot=_snapshot(events),
        base_snapshot_id=base.snapshot_id,
        perturbed_subject=subject,
        expected_direction="DOWN",
        semantics_changed=True,
        description="the subject's target errors become correct outcomes",
    )


def recency(subject: str = DEFAULT_RECENCY_SUBJECT) -> SensitivityFixture:
    """Relocate the subject's target events of the second half of the history into the first
    half (appended at the end of the earliest lessons, same outcomes and durations), so its last
    effective practice moves far into the past while its counts are unchanged. Other subjects'
    events are untouched (their positions may leave gaps)."""
    _require(subject)
    base = base_snapshot()
    half = len(LESSON_ELAPSED_DAYS) // 2
    late = [e for e in base.events if e.target_subject == subject and e.day > half]
    kept = [e for e in base.events if not (e.target_subject == subject and e.day > half)]
    if len(late) > half:
        raise ValueError("not enough early lessons to relocate into")
    moved: list[HistoricalEvent] = []
    for lesson, event in enumerate(late, start=1):
        in_lesson = [e for e in kept if e.day == lesson]
        position = max(e.position for e in in_lesson) + 1
        lesson_id = f"{FIXTURE_TRAJECTORY_ID}/L{lesson:02d}"
        moved.append(
            replace(
                event,
                event_id=f"{lesson_id}/p{position:02d}",
                lesson_id=lesson_id,
                day=lesson,
                position=position,
                t_seconds=_t(LESSON_ELAPSED_DAYS[lesson - 1], position),
            )
        )
    return SensitivityFixture(
        fixture_id=f"recency:{subject}",
        perturbation="recency",
        snapshot=_snapshot([*kept, *moved]),
        base_snapshot_id=base.snapshot_id,
        perturbed_subject=subject,
        expected_direction="UP",
        semantics_changed=True,
        description=(
            "the subject's last effective practice moves from the last lesson to the middle of "
            "the history (counts kept); forgetting implies equal or higher risk"
        ),
    )


def permute_input_order(seed: int = DEFAULT_PERMUTATION_SEED) -> SensitivityFixture:
    base = base_snapshot()
    return SensitivityFixture(
        fixture_id=f"permute_input_order:{seed}",
        perturbation="permute_input_order",
        snapshot=base,
        base_snapshot_id=base.snapshot_id,
        perturbed_subject=None,
        expected_direction="NONE_REQUIRED",
        semantics_changed=False,
        description="presentation-only: subject listing order permuted",
        presentation={"input_order_seed": seed},
    )


def opaque_relabel() -> SensitivityFixture:
    base = base_snapshot()
    return SensitivityFixture(
        fixture_id="opaque_relabel",
        perturbation="opaque_relabel",
        snapshot=base,
        base_snapshot_id=base.snapshot_id,
        perturbed_subject=None,
        expected_direction="NONE_REQUIRED",
        semantics_changed=False,
        description="presentation-only: subject ids shown as opaque codes",
        presentation={"subject_presentation": "opaque_codes"},
    )


def base_fixture() -> SensitivityFixture:
    base = base_snapshot()
    return SensitivityFixture(
        fixture_id="base",
        perturbation="base",
        snapshot=base,
        base_snapshot_id=base.snapshot_id,
        perturbed_subject=None,
        expected_direction="NONE_REQUIRED",
        semantics_changed=False,
        description="unperturbed reference history",
    )


def standard_fixture_set() -> tuple[SensitivityFixture, ...]:
    return (
        base_fixture(),
        increase_errors(),
        errors_to_correct(),
        recency(),
        permute_input_order(),
        opaque_relabel(),
    )


def fixture_set_fingerprint() -> str:
    docs = [f.document() for f in standard_fixture_set()]
    return hashlib.sha256(canonical_json(docs).encode("utf-8")).hexdigest()


Verdict = Literal["COHERENT", "UNCHANGED", "INCOHERENT", "INVARIANT", "CHANGED"]


def assess_response(
    fixture: SensitivityFixture,
    base_order: Sequence[str],
    perturbed_order: Sequence[str],
) -> dict[str, Any]:
    """Compare two full rankings (highest risk first). ``rank_shift`` > 0 means the perturbed
    subject moved towards the top. Semantic fixtures: COHERENT / UNCHANGED / INCOHERENT;
    presentation-only fixtures: INVARIANT / CHANGED (whole ranking)."""
    if sorted(base_order) != sorted(perturbed_order) or len(set(base_order)) != len(base_order):
        raise ValueError("rankings must be permutations of the same unique subjects")
    if fixture.perturbed_subject is None:
        same = list(base_order) == list(perturbed_order)
        verdict: Verdict = "INVARIANT" if same else "CHANGED"
        return {"fixture_id": fixture.fixture_id, "rank_shift": None, "verdict": verdict}
    subject = fixture.perturbed_subject
    shift = list(base_order).index(subject) - list(perturbed_order).index(subject)
    if shift == 0:
        verdict = "UNCHANGED"
    elif (shift > 0) == (fixture.expected_direction == "UP"):
        verdict = "COHERENT"
    else:
        verdict = "INCOHERENT"
    return {"fixture_id": fixture.fixture_id, "rank_shift": shift, "verdict": verdict}
