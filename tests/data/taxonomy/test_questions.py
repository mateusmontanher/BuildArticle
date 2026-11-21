"""Building validated M0 ``Question`` objects from items and annotation rows."""

from __future__ import annotations

import pytest

from buildarticle.data.slam.ids import item_id
from buildarticle.data.taxonomy.annotator import RuleBasedAnnotator, to_row
from buildarticle.data.taxonomy.models import Taxonomy
from buildarticle.data.taxonomy.questions import UnclassifiableItemError, build_slam_question
from buildarticle.schemas import Question
from buildarticle.schemas.question import DataSource, ExerciseType, ValidationStatus
from tests.data.taxonomy.builders import Tok, item, load_real_taxonomy, sentence_key_tokens

TOKENS: list[Tok] = [
    ("The", "DET", "Definite=Def|PronType=Art|fPOS=DET++DT", "det", 2),
    ("dogs", "NOUN", "Number=Plur|fPOS=NOUN++NNS", "nsubj", 4),
    ("are", "VERB", "Mood=Ind|Tense=Pres|VerbForm=Fin|fPOS=VERB++VBP", "cop", 4),
    ("big", "ADJ", "Degree=Pos|fPOS=ADJ++JJ", "ROOT", 0),
]


@pytest.fixture(scope="module")
def taxonomy() -> Taxonomy:
    return load_real_taxonomy()


def test_question_from_item_and_annotation(taxonomy: Taxonomy) -> None:
    content = item(
        "en_es", TOKENS, key="abc123", fmt="reverse_translate", prompt="Los perros son grandes."
    )
    row = to_row(RuleBasedAnnotator(taxonomy).annotate(content), taxonomy)
    q = build_slam_question(content, row)
    assert isinstance(q, Question)
    assert q.exercise_id == item_id("en_es", "abc123") == "slam.en_es.i.abc123"
    assert q.source is DataSource.SLAM
    assert (q.source_language, q.target_language) == ("es", "en")
    assert q.exercise_type is ExerciseType.OTHER
    assert q.prompt == "Los perros son grandes."
    assert q.accepted_answers == ("The dogs are big",)
    assert q.tokens == ("The", "dogs", "are", "big")
    assert q.all_tags == tuple(t.subject for t in row.tags) and len(q.all_tags) >= 4
    assert {c.subject: c.confidence for c in q.tag_confidences} == {
        t.subject: t.confidence for t in row.tags
    }
    assert q.taxonomy_version == taxonomy.taxonomy_version
    assert q.provenance.classifier_name == "rule-based-ud"
    assert q.provenance.classifier_version == "1.0.0"
    assert q.provenance.source_record_ref == "slam:en_es:item:abc123:reverse_translate"
    assert q.validation_status is ValidationStatus.UNREVIEWED
    assert Question.model_validate_json(q.model_dump_json()) == q


def test_listen_item_uses_the_reference_sentence_as_prompt(taxonomy: Taxonomy) -> None:
    content = item("fr_en", TOKENS, key="k1", fmt="listen", prompt=None)
    row = to_row(RuleBasedAnnotator(taxonomy).annotate(content), taxonomy)
    q = build_slam_question(content, row)
    assert q.prompt == "The dogs are big" and (q.source_language, q.target_language) == ("en", "fr")


def test_unclassifiable_item_cannot_become_a_question(taxonomy: Taxonomy) -> None:
    content = item("en_es", sentence_key_tokens(["zxq"]), key="k2")
    row = to_row(RuleBasedAnnotator(taxonomy).annotate(content), taxonomy)
    with pytest.raises(UnclassifiableItemError):
        build_slam_question(content, row)


def test_mismatched_item_and_row_are_rejected(taxonomy: Taxonomy) -> None:
    ann = RuleBasedAnnotator(taxonomy)
    a = item("en_es", TOKENS, key="a")
    b = item("en_es", TOKENS, key="b")
    with pytest.raises(ValueError, match="same item"):
        build_slam_question(a, to_row(ann.annotate(b), taxonomy))


def test_invalid_item_key_is_rejected_by_the_m0_contract(taxonomy: Taxonomy) -> None:
    content = item("en_es", TOKENS, key="bad key")
    row = to_row(RuleBasedAnnotator(taxonomy).annotate(content), taxonomy)
    with pytest.raises(Exception, match="exercise_id"):
        build_slam_question(content, row)
