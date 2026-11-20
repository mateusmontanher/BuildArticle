"""Question and Lesson contracts."""

from typing import Any

import pytest
from pydantic import ValidationError

from buildarticle.schemas import ExerciseType, Lesson, SlotType, ValidationStatus
from tests.fixtures.factories import at, make_attempt, make_lesson, make_question

# --- Question ----------------------------------------------------------------


def test_valid_question() -> None:
    question = make_question()
    assert question.exercise_type is ExerciseType.WORD_BANK_REORDER
    assert question.validation_status is ValidationStatus.UNREVIEWED
    assert question.all_tags == ("A", "B")


def test_question_tag_order_preserved() -> None:
    assert make_question(all_tags=("B", "A"), tag_confidences=()).all_tags == ("B", "A")


@pytest.mark.parametrize(
    ("tags", "message"),
    [((), "at least 1 item"), (("A", "A"), "duplicate")],
)
def test_question_tags_non_empty_unique(tags: tuple[str, ...], message: str) -> None:
    with pytest.raises(ValidationError, match=message):
        make_question(all_tags=tags, tag_confidences=())


# Each case isolates one rule and checks that *that* rule is the one that fired.
@pytest.mark.parametrize(
    ("overrides", "message"),
    [
        ({"accepted_answers": ()}, "at least one answer"),
        ({"accepted_answers": ("a", "a")}, "must not repeat an answer"),
        ({"accepted_answers": ("  ",)}, "should match pattern"),
        ({"prompt": ""}, "at least 1 character"),
        ({"tokens": ()}, "tokens, when given, must not be empty"),
        # word_bank_reorder without tokens, and no distractors so only this rule applies.
        ({"tokens": None, "distractors": ()}, "word_bank_reorder exercises require tokens"),
        # other type: distractors without tokens.
        (
            {"tokens": None, "exercise_type": "translation"},
            "distractors require tokens",
        ),
        ({"difficulty_estimate": -0.1}, "greater than or equal to 0"),
        ({"difficulty_estimate": float("nan")}, "finite number"),
        ({"source_language": "english"}, "should match pattern"),
        ({"source": "duolingo"}, "Input should be"),
        ({"taxonomy_version": ""}, "at least 1 character"),
        ({"tag_confidences": ({"subject": "Z", "confidence": 0.5},)}, "not in all_tags"),
        ({"tag_confidences": ({"subject": "A", "confidence": 1.2},)}, "less than or equal to 1"),
        (
            {"tag_confidences": ({"subject": "A", "confidence": 0.1},) * 2},
            "must not repeat a subject",
        ),
        ({"provenance": {"classifier_version": "1.0"}}, "requires classifier_name"),
    ],
)
def test_invalid_question_rejected(overrides: dict[str, Any], message: str) -> None:
    with pytest.raises(ValidationError, match=message):
        make_question(**overrides)


def test_word_bank_reorder_without_tokens_is_the_only_violation() -> None:
    # Guard for the test above: the same question with tokens (and no distractors) is valid,
    # and a translation without tokens or distractors is valid, so each rule is isolated.
    assert make_question(distractors=()).tokens is not None
    assert make_question(exercise_type="translation", tokens=None, distractors=()).tokens is None


def test_translation_question_without_tokens_is_valid() -> None:
    question = make_question(
        exercise_type="translation", tokens=None, distractors=(), tag_confidences=()
    )
    assert question.tokens is None


def test_difficulty_has_no_upper_bound_and_is_optional() -> None:
    assert make_question(difficulty_estimate=250.0).difficulty_estimate == 250.0
    assert make_question(difficulty_estimate=None).difficulty_estimate is None


def test_question_has_no_target_content_field() -> None:
    assert "target_content" not in type(make_question()).model_fields


# --- Lesson ------------------------------------------------------------------


def test_valid_lesson_size_is_derived_from_data() -> None:
    lesson = make_lesson()
    assert lesson.size == 2
    assert lesson.count_slots(SlotType.REVIEW) == 1
    assert lesson.count_slots(SlotType.INTRODUCTION) == 1
    assert lesson.branch_id == "main"
    assert not lesson.is_diagnostic


@pytest.mark.parametrize("n", [1, 3, 5, 8, 11])
def test_any_lesson_size_is_allowed(n: int) -> None:
    attempts = tuple(make_attempt(exercise_id=f"x{i}") for i in range(n))
    assert make_lesson(attempts=attempts).size == n


def test_lesson_exercise_ids_must_be_unique() -> None:
    with pytest.raises(ValidationError, match="unique"):
        make_lesson(attempts=(make_attempt(), make_attempt(target_content="B")))


def test_lesson_needs_an_attempt() -> None:
    with pytest.raises(ValidationError, match="at least one attempt"):
        make_lesson(attempts=())


def test_attempt_target_must_be_in_its_tags() -> None:
    with pytest.raises(ValidationError, match="not in all_tags"):
        make_attempt(target_content="Z")


def test_attempt_has_exactly_one_target_and_it_is_required() -> None:
    with pytest.raises(ValidationError, match="valid string"):
        make_attempt(target_content=None)
    with pytest.raises(ValidationError, match="valid string"):
        make_attempt(target_content=("A", "B"))


def test_attempt_tags_unique_and_slot_type_checked() -> None:
    with pytest.raises(ValidationError, match="duplicate"):
        make_attempt(all_tags=("A", "A"))
    with pytest.raises(ValidationError, match="Input should be"):
        make_attempt(slot_type="diagnostic")


def test_same_exercise_may_have_different_targets_in_different_lessons() -> None:
    first = make_lesson(lesson_id="l1", attempts=(make_attempt(target_content="A"),))
    second = make_lesson(lesson_id="l2", attempts=(make_attempt(target_content="B"),))
    assert first.attempts[0].target_content != second.attempts[0].target_content


@pytest.mark.parametrize("day", [0, -1, 1.5, True, "2"])
def test_day_index_is_a_positive_int(day: Any) -> None:
    with pytest.raises(ValidationError):
        make_lesson(day_index=day)


def test_lesson_timestamps_aware_and_ordered() -> None:
    assert make_lesson(completed_at=at(10)).completed_at == at(10)
    assert make_lesson(completed_at=at(0)).completed_at == at(0)
    with pytest.raises(ValidationError, match="completed_at"):
        make_lesson(completed_at=at(-1))
    with pytest.raises(ValidationError):
        make_lesson(started_at="2026-01-05T12:00:00")
    with pytest.raises(ValidationError):
        make_lesson(completed_at="2026-01-05T12:00:00")


def test_diagnostic_flag_and_model_id() -> None:
    lesson = make_lesson(day_index=1, is_diagnostic=True, model_id="classical_p_q")
    assert lesson.is_diagnostic
    assert lesson.model_id == "classical_p_q"


def test_lesson_has_no_horizon_attribute() -> None:
    fields = set(Lesson.model_fields)
    assert not {f for f in fields if "horizon" in f.lower() or f.lower() in {"h", "h0"}}
    assert not hasattr(make_lesson(), "horizon")
    with pytest.raises(ValidationError):
        make_lesson(horizon=5)
