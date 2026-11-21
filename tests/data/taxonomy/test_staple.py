"""STAPLE gold parser, audit, preliminary bank and English surface rules (synthetic data only)."""

from __future__ import annotations

from pathlib import Path

import pytest
from pydantic import TypeAdapter

from buildarticle.data.taxonomy import staple as S
from buildarticle.data.taxonomy import staple_compat as C
from buildarticle.data.taxonomy.models import ItemContent, Taxonomy
from buildarticle.data.taxonomy.rules import RULES
from buildarticle.data.taxonomy.tables import read_jsonl_gz, write_jsonl_gz
from buildarticle.schemas.ids import ExerciseId
from tests.data.taxonomy.builders import Tok, item, load_real_taxonomy


def _block(text: str, alts: list[tuple[str, float]]) -> str:
    lines = [f"prompt_{S.md5_of(text)}|{text}"] + [f"{a}|{w}" for a, w in alts]
    return "\n".join(lines) + "\n"


def _gold(*blocks: str) -> str:
    return "\n".join(blocks)


def test_parser_reads_blocks_weights_and_pipes() -> None:
    text = _gold(
        _block("Hello | world", [("olá | mundo", 0.75), ("oi mundo", 0.25)]),
        _block("Good morning.", [("bom dia.", 1.0)]),
    )
    blocks = list(S.iter_gold_blocks(iter(text.splitlines())))
    assert len(blocks) == 2
    assert blocks[0].prompt_text == "Hello | world"
    assert blocks[0].alternatives == (("olá | mundo", 0.75), ("oi mundo", 0.25))
    assert blocks[0].line_number == 1 and blocks[1].line_number == 5
    assert blocks[1].prompt_id == S.md5_of("Good morning.")


@pytest.mark.parametrize(
    ("lines", "message"),
    [
        (["not a header|x"], "expected 'prompt_"),
        (["prompt_ab|x", "alt without weight"], "without"),
        (["prompt_ab|x", "alt|abc"], "not a number"),
        (["prompt_ab|x", "|0.5"], "empty alternative"),
        (["prompt_ab|x", ""], "without alternatives"),
        (["prompt_ab|x"], "without alternatives"),
    ],
)
def test_parser_rejects_malformed_input(lines: list[str], message: str) -> None:
    with pytest.raises(S.StapleParseError, match=message):
        list(S.iter_gold_blocks(iter(lines)))


def _write_gold(path: Path, text: str) -> Path:
    path.write_bytes(text.encode("utf-8"))
    return path


def test_audit_counts_weights_duplicates_and_case_variants(tmp_path: Path) -> None:
    good = _block("I eat.", [("eu como.", 0.5), ("eu como", 0.3), ("Eu como.", 0.2)])
    exact_dup = _block("You eat.", [("tu comes.", 0.6), ("tu comes.", 0.4)])
    off_sum = _block("We eat.", [("nós comemos.", 0.4), ("nos comemos.", 0.3)])
    unsorted = _block("They eat.", [("eles comem.", 0.2), ("elas comem.", 0.8)])
    bad_id = "prompt_" + "0" * 32 + "|He eats.\nele come.|1.0\n"
    ws_variant = _block("She eats.", [("ela come.", 0.5), ("ela  come.", 0.5)])
    path = _write_gold(
        tmp_path / "gold.txt",
        _gold(good, exact_dup, off_sum, unsorted, bad_id, ws_variant),
    )
    audit, blocks = S.audit_partition("train", path, "rel/gold.txt")
    assert audit.prompts == 6 and len(blocks) == 6
    assert audit.alternatives == 3 + 2 + 2 + 2 + 1 + 2
    assert audit.id_matches_md5 == 5
    assert audit.prompts_with_exact_duplicate_alternatives == 1
    assert audit.exact_duplicate_alternatives == 1
    assert audit.prompts_with_casefold_duplicates == 1  # "eu como." vs "Eu como."
    assert audit.casefold_duplicate_alternatives == 1
    assert audit.prompts_with_whitespace_nfc_duplicates >= 1
    assert audit.prompts_with_upper_case_alternatives == 1
    assert audit.weight_sum_off == 1  # 0.7 total
    assert audit.prompts_sorted_desc == 5  # one unsorted
    assert audit.weight_nonpositive == 0
    assert audit.duplicate_prompt_ids == 0 and audit.duplicate_prompt_texts == 0
    assert audit.prompts_ending_with_punctuation == 6
    assert len(audit.sha256) == 64
    assert audit.summary()["prompts"] == 6


def test_duplicate_prompts_and_nonpositive_weights_are_counted(tmp_path: Path) -> None:
    a = _block("Same.", [("igual.", 1.0)])
    b = "prompt_" + "1" * 32 + "|Same.\nigual.|0\n"
    path = _write_gold(tmp_path / "g.txt", _gold(a, a, b))
    audit, _ = S.audit_partition("dev", path, "g.txt")
    assert audit.duplicate_prompt_ids == 1  # the md5 id repeats
    assert audit.duplicate_prompt_texts == 2
    assert audit.weight_nonpositive == 1


def _corpus(tmp_path: Path) -> S.StapleCorpus:
    corpus = S.StapleCorpus()
    texts = {
        "train": [
            ("I eat.", [("eu como.", 1.0)]),
            ("Where is it?", [("onde está?", 0.6), ("onde fica?", 0.4)]),
        ],
        "dev": [("You eat!", [("tu comes!", 1.0)])],
        "test": [("Where is it", [("onde está", 1.0)])],
    }
    for part, items in texts.items():
        path = _write_gold(tmp_path / f"{part}.txt", _gold(*[_block(t, a) for t, a in items]))
        audit, blocks = S.audit_partition(part, path, f"staple/{part}.txt")
        corpus.audits[part] = audit
        corpus.blocks[part] = blocks
    return corpus


def test_overlap_by_id_text_and_normalised_text(tmp_path: Path) -> None:
    stats = S.overlap_stats(_corpus(tmp_path))
    assert stats["train&dev"] == {
        "shared_prompt_ids": 0, "shared_prompt_texts": 0, "shared_normalised_prompt_texts": 0,
    }  # fmt: skip
    # "Where is it?" (train) and "Where is it" (test) differ only in punctuation
    assert stats["train&test"]["shared_prompt_texts"] == 0
    assert stats["train&test"]["shared_normalised_prompt_texts"] == 1
    assert S.normalise_text("  Où   est-IL ? ") == "où est il"


def test_cross_pair_overlap_counts_ids_and_texts(tmp_path: Path) -> None:
    corpus = _corpus(tmp_path)
    shared = S.md5_of("I eat.")
    other = {"en_xx": {"train": ({shared, "zzz"}, {"I eat.", "z"}), "dev": (set(), set())}}
    rows = S.cross_pair_overlap(corpus, other)
    train = next(r for r in rows if r["partition"] == "train")
    assert train["shared_ids_same_partition"] == 1
    assert train["shared_ids_with_any_partition"] == 1
    assert train["shared_texts_with_any_partition"] == 1
    dev = next(r for r in rows if r["partition"] == "dev")
    assert dev["shared_ids_with_any_partition"] == 0


def test_read_headers_ignores_alternatives(tmp_path: Path) -> None:
    path = _write_gold(
        tmp_path / "h.txt", _gold(_block("A b.", [("x|y", 1.0)]), _block("C d.", [("z", 1.0)]))
    )
    ids, texts = S.read_headers(path)
    assert texts == {"A b.", "C d."} and ids == {S.md5_of("A b."), S.md5_of("C d.")}


def test_bank_rows_preserve_weights_and_are_untagged(tmp_path: Path) -> None:
    corpus = _corpus(tmp_path)
    rows = S.sorted_bank_rows(corpus)
    assert len(rows) == 4 and S.duplicate_exercise_ids(rows) == 0
    assert [r["exercise_id"] for r in rows] == sorted(r["exercise_id"] for r in rows)
    row = next(r for r in rows if r["prompt"] == "Where is it?")
    assert row["accepted_answers"] == [
        {"text": "onde está?", "weight": 0.6},
        {"text": "onde fica?", "weight": 0.4},
    ]
    assert sum(a["weight"] for a in row["accepted_answers"]) == pytest.approx(1.0)
    assert row["all_tags"] == [] and row["tag_status"] == "untagged"
    assert row["taxonomy_version"] is None
    assert row["validation_status"] == "unreviewed"
    assert (row["source"], row["source_language"], row["target_language"]) == ("staple", "en", "pt")
    assert row["exercise_type"] == "translation"
    assert row["native_id_matches_md5"] is True
    assert row["exercise_id"] == f"staple:en_pt:{S.md5_of('Where is it?')}"
    assert TypeAdapter(ExerciseId).validate_python(row["exercise_id"]) == row["exercise_id"]
    assert row["provenance"]["source_sha256"] == corpus.audits["train"].sha256
    assert "word_bank" not in row and "tokens" not in row, "no word bank or task conversion"


def test_bank_writer_is_byte_deterministic(tmp_path: Path) -> None:
    rows = S.sorted_bank_rows(_corpus(tmp_path))
    one, two = tmp_path / "one.jsonl.gz", tmp_path / "two.jsonl.gz"
    write_jsonl_gz(one, rows)
    write_jsonl_gz(two, list(rows))
    assert one.read_bytes() == two.read_bytes()
    assert list(read_jsonl_gz(one))[0]["exercise_id"] == rows[0]["exercise_id"]


# ---------------------------------------------------------------------------- surface rules


def test_english_tokenizer_splits_contractions() -> None:
    assert C.tokenize_en("I don't know.") == ["i", "do", "n't", "know", "."]
    assert C.tokenize_en("She's here; we'll go") == ["she", "'s", "here", ";", "we", "'ll", "go"]
    assert C.tokenize_en("Can't, won't, cannot") == ["ca", "n't", ",", "wo", "n't", ",", "cannot"]
    assert C.tokenize_en("It’s 12 o'clock") == ["it", "'s", "12", "o", "'clock"]


def _lexicon() -> C.Lexicon:
    def word(w: str, pos: str, morph: str) -> list[ItemContent]:
        tok: list[Tok] = [(w, pos, morph, "dep", 0)]
        return [item("en_es", tok, key=f"{w}{i}") for i in range(4)]

    items: list[ItemContent] = []
    items += word("like", "VERB", "VerbForm=Inf|fPOS=VERB++VB")
    items += word("dogs", "NOUN", "Number=Plur|fPOS=NOUN++NNS")
    items += word("eats", "VERB", "Tense=Pres|fPOS=VERB++VBZ")
    items += word("walking", "VERB", "VerbForm=Ger|fPOS=VERB++VBG")
    items += word("walked", "VERB", "Tense=Past|fPOS=VERB++VBD")
    items += word("rare", "ADJ", "fPOS=ADJ++JJ")[:2]  # too few occurrences: unreliable
    items += (
        word("mixed", "NOUN", "fPOS=NOUN++NN")[:2] + word("mixed", "VERB", "fPOS=VERB++VBD")[:2]
    )
    return C.Lexicon.build(items)


def test_lexicon_keeps_dominant_bundle_and_drops_unreliable_words() -> None:
    lex = _lexicon()
    entry = lex.lookup("dogs")
    assert entry is not None and entry.xpos == "NNS" and entry.share == 1.0 and entry.count == 4
    assert lex.lookup("rare") is None, "fewer than 3 occurrences"
    assert lex.lookup("mixed") is None, "no dominant bundle (50% < 60%)"
    assert "rare" in lex and lex.lookup("absent") is None and len(lex) >= 6


@pytest.fixture(scope="module")
def taxonomy() -> Taxonomy:
    return load_real_taxonomy()


def test_surface_annotation_is_provisional_and_rule_based(taxonomy: Taxonomy) -> None:
    lex = _lexicon()
    ann = C.surface_annotate("Do you like dogs?", lex, taxonomy)
    assert {"verb.do_support", "question.interrogative", "pron.subject", "noun.plural"} <= set(
        ann.subjects
    )
    assert ann.prompt_tokens == 5 and ann.known_tokens == 2  # like, dogs
    assert C.SURFACE_CONFIDENCE_CAP <= 0.6
    past = C.surface_annotate("They walked home", lex, taxonomy)
    assert "verb.past_simple" in past.subjects and "verb.present_simple" not in past.subjects
    prog = C.surface_annotate("She is walking", lex, taxonomy)
    assert "verb.progressive" in prog.subjects
    nothing = C.surface_annotate("Zzz qqq", lex, taxonomy)
    assert nothing.subjects == ()
    # subjects outside the English scope are never produced
    all_subjects = {
        s
        for text in ("The red house", "Bom dia", "Il y a un chat")
        for s in C.surface_annotate(text, lex, taxonomy).subjects
    }
    assert "agreement.gender_noun_phrase" not in all_subjects
    assert "verb.past_imperfect" not in all_subjects


def test_surface_rules_only_name_catalog_subjects(taxonomy: Taxonomy) -> None:
    assert set(C.SURFACE_RULES) <= set(RULES)
    assert taxonomy.subjects_for("en"), "English scope exists"
