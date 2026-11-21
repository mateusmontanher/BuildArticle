"""Annotator contract: multi-tag, tie-break, unclassifiable, outcome independence, determinism."""

from __future__ import annotations

import gzip
import inspect
import json
import random
from pathlib import Path

import pytest

from buildarticle.data.taxonomy.annotator import (
    AdapterChain,
    AdapterUnavailableError,
    Annotator,
    JevFallbackAdapter,
    LocalOrchestrationAdapter,
    RuleBasedAnnotator,
    annotate_items,
    select_offline_subject,
    to_row,
)
from buildarticle.data.taxonomy.models import (
    AnnotationRow,
    ItemContent,
    ItemRow,
    TagScore,
    Taxonomy,
)
from buildarticle.data.taxonomy.tables import (
    read_annotations,
    validate_annotation_table,
    write_annotations,
    write_jsonl_gz,
)
from tests.data.taxonomy.builders import Tok, item, load_real_taxonomy, sentence_key_tokens

PRON = "PronType=Prs"
PRESENT = "Mood=Ind|Tense=Pres|VerbForm=Fin|fPOS=VERB++VBZ"
SHE_EATS: list[Tok] = [("She", "PRON", PRON, "nsubj", 2), ("eats", "VERB", PRESENT, "ROOT", 0)]
THE_DOGS_ARE_BIG: list[Tok] = [
    ("The", "DET", "Definite=Def|PronType=Art|fPOS=DET++DT", "det", 2),
    ("dogs", "NOUN", "Number=Plur|fPOS=NOUN++NNS", "nsubj", 4),
    ("are", "VERB", "Mood=Ind|Tense=Pres|VerbForm=Fin|fPOS=VERB++VBP", "cop", 4),
    ("big", "ADJ", "Degree=Pos|fPOS=ADJ++JJ", "ROOT", 0),
]


@pytest.fixture(scope="module")
def taxonomy() -> Taxonomy:
    return load_real_taxonomy()


@pytest.fixture(scope="module")
def annotator(taxonomy: Taxonomy) -> RuleBasedAnnotator:
    return RuleBasedAnnotator(taxonomy)


def test_multi_tag_is_preserved(annotator: RuleBasedAnnotator) -> None:
    result = annotator.annotate(item("en_es", THE_DOGS_ARE_BIG))
    subjects = {t.subject for t in result.tags}
    assert {
        "det.article",
        "noun.plural",
        "verb.copula",
        "adj.use",
        "verb.present_simple",
    } <= subjects
    assert result.status == "tagged"
    assert len(result.tags) >= 5
    # tags are ordered by support then rank, and every tag keeps its own score
    scores = [(-t.confidence, annotator._rank[t.subject]) for t in result.tags]
    assert scores == sorted(scores)


def test_offline_subject_is_top_confidence_with_rank_tie_break(taxonomy: Taxonomy) -> None:
    rank = taxonomy.rank_of()
    tags = (
        TagScore(subject="det.article", confidence=0.9),
        TagScore(subject="verb.copula", confidence=0.9),
        TagScore(subject="adj.use", confidence=0.8),
    )
    chosen = select_offline_subject(tags, rank)
    assert chosen == min(("det.article", "verb.copula"), key=lambda s: rank[s])
    # order of the input must not matter (stable tie-break by taxonomy rank)
    for _ in range(10):
        shuffled = list(tags)
        random.Random(_).shuffle(shuffled)
        assert select_offline_subject(shuffled, rank) == chosen
    # a strictly higher confidence beats a better rank
    assert (
        select_offline_subject(
            (
                TagScore(subject="det.article", confidence=0.6),
                TagScore(subject="adj.use", confidence=0.9),
            ),
            rank,
        )
        == "adj.use"
    )
    assert select_offline_subject((), rank) is None


def test_unclassifiable_is_reported_never_tagged(
    annotator: RuleBasedAnnotator, taxonomy: Taxonomy
) -> None:
    result = annotator.annotate(item("en_es", sentence_key_tokens(["zxq", "qwv"])))
    assert result.status == "unclassifiable"
    assert result.tags == ()
    row = to_row(result, taxonomy)
    assert row.offline_training_subject is None
    assert row.low_confidence is True


def test_low_confidence_status_when_only_lexical_support(
    annotator: RuleBasedAnnotator, taxonomy: Taxonomy
) -> None:
    tokens: list[Tok] = [("Puede", "VERB", "Mood=Ind|Tense=Pres", "ROOT", 0)]
    result = annotator.annotate(item("es_en", tokens))
    # lexical-only modal (0.6) plus a present tense whose evidence is single
    assert result.status in ("tagged", "low_confidence")
    only_modal = annotator.annotate(item("es_en", [("Puede", "VERB", "", "dep", 0)]))
    assert only_modal.status == "low_confidence"
    row = to_row(only_modal, taxonomy)
    assert row.low_confidence and row.offline_training_subject == "verb.modal"


def test_tags_respect_the_language_scope(annotator: RuleBasedAnnotator) -> None:
    # gender agreement exists for es/fr only: an English noun phrase never gets it
    english = [
        ("The", "DET", "Definite=Def|Gender=Fem|PronType=Art", "det", 2),
        ("house", "NOUN", "Gender=Fem|Number=Sing", "ROOT", 0),
    ]
    assert "agreement.gender_noun_phrase" not in {
        t.subject for t in annotator.annotate(item("en_es", english)).tags
    }
    assert "agreement.gender_noun_phrase" in {
        t.subject for t in annotator.annotate(item("es_en", english)).tags
    }


def test_annotator_signature_cannot_receive_outcomes() -> None:
    params = list(inspect.signature(RuleBasedAnnotator.annotate).parameters)
    assert params == ["self", "item"]
    assert inspect.signature(RuleBasedAnnotator.annotate).parameters["item"].annotation in (
        ItemContent,
        "ItemContent",
    )
    forbidden = {
        "response", "y", "y_exercise", "label", "labels", "outcome", "error", "n_users",
        "n_exercises", "user", "student_id", "days", "time", "timestamp", "partition",
        "first_partition", "last_partition", "token_labels",
    }  # fmt: skip
    assert not forbidden & set(ItemContent.model_fields)


def _rows(taxonomy: Taxonomy, items: list[ItemContent]) -> list[AnnotationRow]:
    ann = RuleBasedAnnotator(taxonomy)
    return sorted(
        (to_row(r, taxonomy) for r in annotate_items(ann, items)), key=lambda r: r.item_key
    )


def test_outcomes_and_activity_cannot_change_annotations(taxonomy: Taxonomy) -> None:
    """Permuting or removing outcome-like fields of the item table changes nothing."""
    base = {
        "item_key": "k1",
        "track": "en_es",
        "format": "reverse_tap",
        "prompt_text": None,
        "tokens": [
            {"word": w, "pos": p, "morph": m, "dep_label": d, "dep_head": h}
            for w, p, m, d, h in THE_DOGS_ARE_BIG
        ],
    }
    variants = [
        {**base},
        {**base, "n_exercises": 3, "n_users": 1, "y_exercise": 1, "error_rate": 0.9},
        {**base, "n_exercises": 9999, "n_users": 500, "y_exercise": 0, "error_rate": 0.0,
         "token_labels": [1, 1, 1, 1], "first_partition": "test"},
    ]  # fmt: skip
    outputs = []
    for v in variants:
        content = ItemRow.model_validate(v).to_content()
        assert not hasattr(content, "n_exercises")
        outputs.append(_rows(taxonomy, [content])[0].model_dump())
    assert outputs[0] == outputs[1] == outputs[2]


def test_deterministic_byte_identical_tables(taxonomy: Taxonomy, tmp_path: Path) -> None:
    items = [
        item("en_es", THE_DOGS_ARE_BIG, key="b"),
        item("en_es", SHE_EATS, key="a"),
        item("en_es", sentence_key_tokens(["zxq"]), key="c"),
    ]
    paths = []
    for n, order in enumerate((items, list(reversed(items)))):
        path = tmp_path / f"annotations{n}.jsonl.gz"
        write_annotations(path, _rows(taxonomy, order))
        paths.append(path)
    assert paths[0].read_bytes() == paths[1].read_bytes()
    rows = list(read_annotations(paths[0]))
    assert [r.item_key for r in rows] == ["a", "b", "c"]
    assert validate_annotation_table(rows, taxonomy, {"a", "b", "c"}) == []


def test_table_writer_rejects_unsorted_and_validator_flags_problems(
    taxonomy: Taxonomy, tmp_path: Path
) -> None:
    rows = _rows(taxonomy, [item("en_es", SHE_EATS, key="a"), item("en_es", SHE_EATS, key="b")])
    with pytest.raises(ValueError, match="sorted"):
        write_annotations(tmp_path / "x.jsonl.gz", list(reversed(rows)))
    bad = rows[0].model_copy(update={"taxonomy_version": "v9"})
    problems = validate_annotation_table([bad, rows[1]], taxonomy, {"a", "b", "zz"})
    assert any("taxonomy_version" in p for p in problems)
    assert any("missing" in p for p in problems)
    unknown = AnnotationRow(
        item_key="u", track="en_es", taxonomy_version=taxonomy.taxonomy_version,
        annotator_id="x", status="tagged",
        tags=(TagScore(subject="not.a.subject", confidence=0.9),),
        offline_training_subject="not.a.subject", low_confidence=False, evidence=(),
    )  # fmt: skip
    assert any("unknown subject" in p for p in validate_annotation_table([unknown], taxonomy))


def test_row_model_rejects_inconsistent_rows() -> None:
    base = {
        "item_key": "a", "track": "en_es", "taxonomy_version": "v1", "annotator_id": "x",
        "evidence": (),
    }  # fmt: skip
    with pytest.raises(ValueError, match="unclassifiable"):
        AnnotationRow(
            **base,
            status="unclassifiable",
            tags=(TagScore(subject="a.b", confidence=0.9),),
            offline_training_subject=None,
            low_confidence=True,
        )
    with pytest.raises(ValueError, match="one of the tags"):
        AnnotationRow(
            **base,
            status="tagged",
            tags=(TagScore(subject="a.b", confidence=0.9),),
            offline_training_subject="c.d",
            low_confidence=False,
        )
    with pytest.raises(ValueError, match="low_confidence"):
        AnnotationRow(
            **base,
            status="tagged",
            tags=(TagScore(subject="a.b", confidence=0.9),),
            offline_training_subject="a.b",
            low_confidence=True,
        )


def test_item_row_accepts_dict_morph_and_ignores_extra_fields() -> None:
    row = ItemRow.model_validate(
        {
            "item_key": "k", "track": "en_es", "format": None, "prompt_text": None,
            "tokens": [{"word": "Hi", "pos": "INTJ", "morph": {"fPOS": "INTJ++UH"},
                        "dep_label": "ROOT", "dep_head": 0, "something_new": 1}],
            "n_exercises": 4,
        }
    )  # fmt: skip
    assert row.to_content().tokens[0].morph == "fPOS=INTJ++UH"


def test_prompt_text_never_changes_the_tags(annotator: RuleBasedAnnotator) -> None:
    a = annotator.annotate(item("en_es", SHE_EATS, prompt=None))
    b = annotator.annotate(item("en_es", SHE_EATS, prompt="Ella come. ¿Verdad?"))
    c = annotator.annotate(item("en_es", SHE_EATS, fmt="listen"))
    assert a.tags == b.tags == c.tags


# ---------------------------------------------------------------------------- adapters


def test_jev_and_orchestration_stubs_are_unavailable_and_never_tag() -> None:
    jev = JevFallbackAdapter()
    assert isinstance(jev, Annotator)
    assert jev.availability().available is False
    assert "undefined" in jev.availability().reason
    with pytest.raises(NotImplementedError):
        jev.annotate(item("en_es", SHE_EATS))
    orch = LocalOrchestrationAdapter()
    assert orch.availability().available is False
    with pytest.raises(NotImplementedError):
        orch.annotate(item("en_es", SHE_EATS))


def test_adapter_chain_skips_unavailable_adapters_and_records_them(
    annotator: RuleBasedAnnotator,
) -> None:
    chain = AdapterChain((LocalOrchestrationAdapter(), JevFallbackAdapter(), annotator))
    result = chain.annotate(item("en_es", SHE_EATS))
    assert result.annotator_id == "rule-based-ud"
    assert len(chain.unavailable_log) == 2
    assert any("jev-fallback" in line for line in chain.unavailable_log)
    with pytest.raises(AdapterUnavailableError):
        AdapterChain((JevFallbackAdapter(),)).annotate(item("en_es", SHE_EATS))


def test_gzip_output_has_no_timestamp_or_filename(taxonomy: Taxonomy, tmp_path: Path) -> None:
    path = tmp_path / "t.jsonl.gz"
    write_jsonl_gz(path, [{"b": 1, "a": "é"}])
    raw = path.read_bytes()
    assert raw[4:8] == b"\x00\x00\x00\x00", "gzip mtime must be 0"
    assert raw[3] == 0, "no file name in the gzip header"
    assert gzip.decompress(raw) == b'{"a":"\\u00e9","b":1}\n'
    assert json.loads(gzip.decompress(raw)) == {"a": "é", "b": 1}
