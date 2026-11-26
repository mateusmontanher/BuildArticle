"""Regression tests for contract findings raised by independent QA (synthetic data only)."""

from __future__ import annotations

import pytest

from buildarticle.data.c064.g6.contract import (
    Assessability,
    ClassifierOutput,
    ContractViolation,
    EventDiagnostics,
    EvidenceKind,
    SubjectJudgement,
    fabricated_submission,
    validate_output,
)
from buildarticle.data.c064.g6.evidence import AttributionInput, Token
from buildarticle.data.c064.g6.policies import State

TOKENS = (
    Token(0, "She", "PRON", (("provider_raw", "fPOS=PRON++PRP"),), "nsubj", 1),
    Token(1, "has", "VERB", (("provider_raw", "fPOS=VERB++VBZ"),), "ROOT", None),
    Token(2, "a", "DET", (("provider_raw", "fPOS=DET++DT"),), "det", 3),
    Token(3, "book", "NOUN", (("provider_raw", "fPOS=NOUN++NN"),), "dobj", 1),
)
REQUEST = AttributionInput(
    TOKENS, (0, 0, 0, 1), "Ella tiene un libro.", ("determiners.articles",), None, "v-test"
)


def output(judgement: SubjectJudgement) -> ClassifierOutput:
    return ClassifierOutput(
        schema_version="g6-attribution-output-v1",
        subjects=(judgement,),
        event=EventDiagnostics(
            error_outside_taxonomy=False,
            unattributable_error=True,
            insufficient_evidence=False,
            possible_annotation_defect=False,
        ),
    )


def judgement(**overrides: object) -> SubjectJudgement:
    base: dict[str, object] = {
        "subject_id": "determiners.articles",
        "assessability": Assessability.ASSESSABLE,
        "state": State.CORRECT_SUPPORTED,
        "evidence_kind": EvidenceKind.DIRECT,
        "direct_positions": (2,),
        "relational_positions": (),
        "correspondence": "un -> a",
        "justification": "The article token is correct in the reference.",
    }
    base.update(overrides)
    return SubjectJudgement.model_validate(base)


@pytest.mark.parametrize(
    "text",
    [
        "The student probably wrote have",
        "The learner wrote hass",
        "The user typed needs",
        "The student wrote it",
        "The student's answer said have",
        "The student must have written have",
        "La estudiante escribió tiene",
        "O aluno escreveu has",
    ],
)
def test_fabricated_submission_paraphrases_are_caught(text: str) -> None:
    assert fabricated_submission(text)


@pytest.mark.parametrize(
    "text",
    [
        "Learner errors of this type are ambiguous.",
        "Student production is unavailable, so the cause cannot be determined.",
        "The student's submission is not available; only the binary mask is observed.",
    ],
)
def test_statements_of_unobservability_are_allowed(text: str) -> None:
    assert not fabricated_submission(text)


@pytest.mark.parametrize(
    "text",
    [  # G6.3 development false positives of filter v1 (paraphrased)
        "The mask only marks divergence; it does not identify what the learner actually produced.",
        "It shows where the submission diverged, not what the learner produced.",
        "The mask does not show whether the learner produced this pronoun.",
        "It does not show what the learner wrote, so the error may concern the noun phrase.",
    ],
)
def test_negated_statements_about_the_production_are_allowed(text: str) -> None:
    assert not fabricated_submission(text)


@pytest.mark.parametrize(
    "text",
    [
        "The student did not write the article.",
        "We cannot see the answer. The learner wrote 'gato'.",
        "It is unknown; the student typed has.",
    ],
)
def test_negation_outside_the_clause_does_not_exempt(text: str) -> None:
    assert fabricated_submission(text)


def test_correctness_cannot_rest_relationally_on_an_incorrect_token() -> None:
    bad = judgement(relational_positions=(3,), evidence_kind=EvidenceKind.RELATIONAL)
    with pytest.raises(ContractViolation) as error:
        validate_output(REQUEST, output(bad))
    assert error.value.code == "correct_evidence_on_incorrect_token"
    validate_output(REQUEST, output(judgement()))


def test_duplicate_relational_positions_rejected() -> None:
    bad = judgement(relational_positions=(0, 0), evidence_kind=EvidenceKind.DIRECT)
    with pytest.raises(ContractViolation) as error:
        validate_output(REQUEST, output(bad))
    assert error.value.code == "duplicate_token_reference"
