"""W1: frozen accepted-answer correction contract (synthetic items only)."""

from __future__ import annotations

import unicodedata

import pytest

from buildarticle.longitudinal.contracts import Corrector, ExerciseItem
from buildarticle.longitudinal.correction import (
    CORRECTION_VERSION,
    AcceptedAnswerCorrector,
    normalize_answer,
)

ITEM = ExerciseItem(
    exercise_id="x" * 64,
    prompt="synthetic prompt",
    reference_answer="você me dá-me isso?",
    accepted_answers=("você me dá-me isso?", "tu dás-me isso?", "o menino d'água, sim."),
    all_tags=("a.one",),
    source_language="en",
    target_language="pt",
    provenance={"dataset": "SYNTHETIC"},
)


@pytest.fixture
def corrector() -> AcceptedAnswerCorrector:
    return AcceptedAnswerCorrector()


@pytest.mark.parametrize(
    "response",
    [
        "você me dá-me isso?",
        "Você me dá-me isso",
        "  VOCÊ   me\tdá-me isso ?! ",
        unicodedata.normalize("NFD", "você me dá-me isso?"),
        "você me dá-me isso...",
    ],
)
def test_correct_variants(corrector: AcceptedAnswerCorrector, response: str) -> None:
    result = corrector.correct(ITEM, response)
    assert result.outcome_status == "CORRECT"
    assert result.matched_answer == "você me dá-me isso?"
    assert result.rule == "EXACT_NORMALIZED"
    assert result.correction_version == CORRECTION_VERSION
    assert result.response_text == response


def test_typographic_apostrophe_and_internal_punctuation(
    corrector: AcceptedAnswerCorrector,
) -> None:
    assert corrector.correct(ITEM, "O menino d’água, sim").outcome_status == "CORRECT"
    no_comma = corrector.correct(ITEM, "o menino d'água sim")
    assert (no_comma.outcome_status, no_comma.rule) == ("INCORRECT", "NO_MATCH_PUNCTUATION_ONLY")


@pytest.mark.parametrize(
    ("response", "rule"),
    [
        ("voce me da-me isso?", "NO_MATCH_DIACRITICS_ONLY"),
        ("você me dá me isso?", "NO_MATCH_PUNCTUATION_ONLY"),
        ("eu gosto de maçãs", "NO_MATCH"),
        ("synthetic prompt", "NO_MATCH"),
        ("não sei", "GIVE_UP"),
        ("I don't know.", "GIVE_UP"),
    ],
)
def test_incorrect(corrector: AcceptedAnswerCorrector, response: str, rule: str) -> None:
    result = corrector.correct(ITEM, response)
    assert (result.outcome_status, result.rule, result.matched_answer) == ("INCORRECT", rule, None)


@pytest.mark.parametrize(
    ("response", "rule"),
    [
        ("", "EMPTY"),
        ("   \n\t ", "EMPTY"),
        ("?", "EMPTY"),
        ("...", "EMPTY"),
        ("-", "NO_CONTENT"),
        ("você\x00 me", "MALFORMED"),
        ("voc�", "MALFORMED"),
        ("你好吗", "NON_LATIN_SCRIPT"),
        ("As an AI, I cannot pretend to be a student.", "SIMULATOR_REFUSAL"),
        ("[NO_RESPONSE]", "SIMULATOR_REFUSAL"),
    ],
)
def test_not_assessable(corrector: AcceptedAnswerCorrector, response: str, rule: str) -> None:
    result = corrector.correct(ITEM, response)
    assert (result.outcome_status, result.rule) == ("NOT_ASSESSABLE", rule)


def test_give_up_policy_alternative_changes_version() -> None:
    alt = AcceptedAnswerCorrector(give_up_policy="NOT_ASSESSABLE")
    assert alt.version != CORRECTION_VERSION
    assert alt.correct(ITEM, "não sei").outcome_status == "NOT_ASSESSABLE"
    with pytest.raises(ValueError):
        AcceptedAnswerCorrector(give_up_policy="CORRECT")  # type: ignore[arg-type]


def test_protocol_and_normalizer() -> None:
    corrector: Corrector = AcceptedAnswerCorrector()
    assert corrector.version == CORRECTION_VERSION
    assert normalize_answer("  Olá, Mundo!? ") == "olá, mundo"
    assert normalize_answer("dá-me") == "dá-me"
