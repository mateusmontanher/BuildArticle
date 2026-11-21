"""Build validated M0 ``Question`` objects from SLAM items and annotation rows.

Nothing here writes questions to disk in bulk. The mapping is explicit about what SLAM does and
does not provide:

* ``prompt`` is the L1 prompt text when the format has one (``reverse_translate``,
  ``reverse_tap``); for ``listen`` exercises there is no prompt, so the reference sentence
  reconstructed from the tokens (joined by spaces; apostrophe tokens keep their SLAM
  tokenisation, so this is *not* the original orthography) is used as the displayable prompt.
* ``accepted_answers`` is that single reference sentence: SLAM carries no alternative
  translations, so correctness beyond this sentence is unknown.
* ``exercise_type`` is ``other`` (the formats are not the UI word-bank task of spec 14.3) and the
  SLAM format is recorded in ``provenance.source_record_ref``.
* ``validation_status`` is ``unreviewed``: rule-based tags are not QA-validated until Gate B.
* An ``unclassifiable`` row has no tag, and a ``Question`` needs at least one, so it raises
  :class:`UnclassifiableItemError` (the caller decides what to do with such items; nothing is
  fabricated).
"""

from __future__ import annotations

from buildarticle.data.slam.ids import item_id
from buildarticle.data.taxonomy.annotator import RULE_BASED_VERSION
from buildarticle.data.taxonomy.models import AnnotationRow, ItemContent
from buildarticle.schemas.question import (
    DataSource,
    ExerciseType,
    Question,
    QuestionProvenance,
    TagConfidence,
    ValidationStatus,
)

PROMPT_LANGUAGE_OF_TRACK = {"en_es": "es", "es_en": "en", "fr_en": "en"}
LEARNED_LANGUAGE_OF_TRACK = {"en_es": "en", "es_en": "es", "fr_en": "fr"}


class UnclassifiableItemError(ValueError):
    """The item has no tag, so no ``Question`` (min one tag) can be built from it."""


def sentence_of(item: ItemContent) -> str:
    return " ".join(t.word for t in item.tokens)


def build_slam_question(item: ItemContent, row: AnnotationRow) -> Question:
    if item.item_key != row.item_key or item.track != row.track:
        raise ValueError("item and annotation row do not refer to the same item")
    if not row.tags:
        raise UnclassifiableItemError(f"item {item.item_key} is {row.status}: no tags")
    sentence = sentence_of(item)
    version = RULE_BASED_VERSION if row.annotator_id == "rule-based-ud" else None
    return Question.model_validate(
        {
            "exercise_id": item_id(item.track, item.item_key),
            "source": DataSource.SLAM,
            "source_language": PROMPT_LANGUAGE_OF_TRACK[item.track],
            "target_language": LEARNED_LANGUAGE_OF_TRACK[item.track],
            "exercise_type": ExerciseType.OTHER,
            "prompt": item.prompt_text if item.prompt_text else sentence,
            "accepted_answers": (sentence,),
            "tokens": tuple(t.word for t in item.tokens),
            "all_tags": tuple(t.subject for t in row.tags),
            "tag_confidences": tuple(
                TagConfidence.model_validate({"subject": t.subject, "confidence": t.confidence})
                for t in row.tags
            ),
            "taxonomy_version": row.taxonomy_version,
            "provenance": QuestionProvenance.model_validate(
                {
                    "source_record_ref": f"slam:{item.track}:item:{item.item_key}:{item.format}",
                    "classifier_name": row.annotator_id,
                    "classifier_version": version,
                }
            ),
            "validation_status": ValidationStatus.UNREVIEWED,
        }
    )
