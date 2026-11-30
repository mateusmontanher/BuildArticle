"""MOCK student simulator for tests and smoke runs (W2). Never a scientific artifact.

``MockSimulator`` shares the whole state/duration logic of the frontier-model simulator
(``lesson.prepare_lesson``/``finish_lesson``) but renders answers by code: an intended-correct
slot returns the reference answer verbatim; an intended-error slot returns a deterministic
corrupted variant that differs (after normalisation) from every accepted answer. Outcomes are
still decided by the supplied ``Corrector``.

``MockCorrector`` is a MOCK normalised exact-match corrector used only when the frozen W1
correction contract is not wired in (tests, smoke).
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Sequence
from typing import Any

from buildarticle.longitudinal.contracts import (
    CorrectionResult,
    Corrector,
    ExerciseItem,
    LessonSimulationRequest,
    LessonSimulationResult,
    SimulatedResponse,
    UsageRecord,
)
from buildarticle.longitudinal.simulator.lesson import (
    STATE_MODEL_VERSION,
    check_attribution_version,
    finish_lesson,
    prepare_lesson,
)
from buildarticle.longitudinal.simulator.profiles import ProfileSet
from buildarticle.longitudinal.simulator.state import keyed_uniform

MOCK_LABEL = "MOCK"
MOCK_CORRECTION_VERSION = "mock-normalized-exact-v0 (MOCK, not the frozen W1 contract)"


def normalize_answer(text: str) -> str:
    """Lower-case, strip accents and punctuation, collapse whitespace (MOCK normalisation)."""
    decomposed = unicodedata.normalize("NFKD", text.casefold())
    no_marks = "".join(ch for ch in decomposed if not unicodedata.combining(ch))
    no_punct = re.sub(r"[^\w\s]", " ", no_marks)
    return " ".join(no_punct.split())


def corrupt_answer(reference: str, accepted: Sequence[str], *key: object) -> str:
    """Deterministic learner-like corruption of ``reference`` not matching any accepted answer."""
    forbidden = {normalize_answer(a) for a in (*accepted, reference)}
    tokens = reference.split()
    candidates: list[str] = []
    if len(tokens) >= 2:
        start = int(keyed_uniform("lp-mock-corrupt", *key) * len(tokens))
        for k in range(len(tokens)):
            i = (start + k) % len(tokens)
            candidates.append(" ".join(tokens[:i] + tokens[i + 1 :]))  # omitted word
        for k in range(len(tokens) - 1):
            i = (start + k) % (len(tokens) - 1)
            swapped = tokens[:]
            swapped[i], swapped[i + 1] = swapped[i + 1], swapped[i]
            candidates.append(" ".join(swapped))  # English-like order
    candidates.append(" ".join([*tokens, "não"]))
    candidates.append("eu não sei")
    for cand in candidates:
        if cand.strip() and normalize_answer(cand) not in forbidden:
            return cand
    return "xx " + reference  # unreachable for realistic accepted sets


class MockCorrector:
    """MOCK corrector: normalised exact match against the accepted answers."""

    version = MOCK_CORRECTION_VERSION

    def correct(self, item: ExerciseItem, response_text: str) -> CorrectionResult:
        norm = normalize_answer(response_text)
        if not norm:
            return CorrectionResult(
                item.exercise_id, response_text, "NOT_ASSESSABLE", None, "empty", self.version
            )
        for answer in item.accepted_answers:
            if normalize_answer(answer) == norm:
                return CorrectionResult(
                    item.exercise_id, response_text, "CORRECT", answer, "match", self.version
                )
        return CorrectionResult(
            item.exercise_id, response_text, "INCORRECT", None, "no-match", self.version
        )


class MockSimulator:
    """Fully deterministic, seeded MOCK simulator (same state and duration logic)."""

    kind = MOCK_LABEL

    def __init__(
        self, profiles: ProfileSet, corrector: Corrector, *, attribution_version: str = "lp1"
    ) -> None:
        if attribution_version not in ("lp1", "target-only-v2"):
            raise ValueError("unknown attribution version")
        self.profiles = profiles
        self.corrector = corrector
        self.attribution_version = attribution_version

    def simulate(self, request: LessonSimulationRequest) -> LessonSimulationResult:
        check_attribution_version(request, self.attribution_version)
        plans = prepare_lesson(self.profiles, request)
        items = {it.exercise_id: it for it in request.items}
        seed = request.private_state["seed"]
        responses: list[SimulatedResponse] = []
        corrections: dict[int, CorrectionResult] = {}
        for plan in plans:
            item = items[plan.exercise_id]
            text = (
                item.reference_answer
                if plan.intended_correct
                else corrupt_answer(
                    item.reference_answer,
                    item.accepted_answers,
                    seed,
                    request.trajectory_id,
                    request.day,
                    plan.position,
                )
            )
            responses.append(
                SimulatedResponse(plan.position, plan.exercise_id, text, plan.duration_s)
            )
            corrections[plan.position] = self.corrector.correct(item, text)
        state_after, _ = finish_lesson(
            self.profiles, request, plans, corrections, attribution_version=self.attribution_version
        )
        provenance: dict[str, Any] = {
            "simulator": MOCK_LABEL,
            "model_claimed": "none (MOCK, deterministic code rendering)",
            "profile_fingerprint": self.profiles.fingerprint,
            "state_model_version": STATE_MODEL_VERSION,
            "correction_version": self.corrector.version,
            "duration_kind": "SIMULATED",
        }
        if self.attribution_version != "lp1":
            provenance["attribution_version"] = self.attribution_version
        return LessonSimulationResult(
            trajectory_id=request.trajectory_id,
            day=request.day,
            responses=tuple(responses),
            private_state_after=state_after,
            provenance=provenance,
            usage=UsageRecord(
                component="SIMULATOR",
                category="SHARED",
                requests=0,
                cost_usd_observed=0.0,
                cost_usd_estimated=0.0,
                cost_basis="MOCK: no model call",
            ),
        )
