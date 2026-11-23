"""Multilingual spaCy evidence: real trained pipelines, roles, provenance, honest missingness."""

from importlib.metadata import version
from typing import Any

import pytest
import spacy

from buildarticle.data.c052.taxonomy import Taxonomy  # noqa: F401  (import check only)
from buildarticle.data.c053 import linguistics as lg
from buildarticle.data.identity.canonicalization import Evidence, canonicalize_item

SLAM_ES_EN = canonicalize_item(
    Evidence(
        "es",
        "en",
        "reverse_tap",
        "Niñas y niños.",
        ("Girls", "and", "boys"),
        "ordered_reference_tokens",
    )
)
SLAM_EN_FR = canonicalize_item(
    Evidence(
        "en",
        "fr",
        "reverse_translate",
        "She does not want to eat.",
        ("Elle", "ne", "veut", "pas", "manger"),
        "ordered_reference_tokens",
    )
)
STAPLE = canonicalize_item(
    Evidence(
        "en",
        "pt",
        "translation",
        "two credit cards are better than one.",
        (
            "2 cartões de crédito são melhores que 1.",
            "dois cartões de crédito são melhores que um.",
            "dois cartões de crédito são melhores do que um.",
        ),
        "accepted_translations",
    )
)


def analyse(
    pipes: lg.Pipelines, payload: str, dataset: str, batch_size: int = 32
) -> dict[str, dict[str, Any]]:
    segs = lg.segments_for(payload, dataset)
    rows = lg.analyze(pipes, [("h" * 64, s) for s in segs], batch_size=batch_size)
    return {a["text_role"]: a for a, _ in rows}


def test_four_trained_pipelines_with_morphology_parser_and_lemmas(pipes: lg.Pipelines) -> None:
    manifest = pipes.manifest()
    assert manifest["spacy_version"] == version("spacy")
    assert set(manifest["languages"]) == {"en", "es", "fr", "pt"}
    for lang, info in manifest["languages"].items():
        assert info["available"] and info["package"] == lg.MODELS[lang]
        assert info["has_trained_dependency_parser"] and info["has_lemmatizer"]
        assert "ner" not in info["components_loaded"]
        assert all(info["capability_probe"]["annotations_present"].values())
    # English morphology is a tag table, not a trained morphologizer: declared, not hidden
    assert manifest["languages"]["en"]["morphology_source"] == "tagger_plus_attribute_ruler"
    assert manifest["languages"]["es"]["morphology_source"] == "morphologizer"


def test_blank_or_tokenizer_only_pipeline_is_never_accepted() -> None:
    gaps = lg.capability_gaps(spacy.blank("es"), lg.PROBES["es"])
    assert "trained parser component" in gaps and "MORPH" in gaps and "DEP" in gaps


def test_each_text_uses_the_pipeline_of_its_own_language(pipes: lg.Pipelines) -> None:
    roles = analyse(pipes, SLAM_ES_EN.payload, "slam")
    assert roles["source_prompt"]["language"] == "es"
    assert roles["source_prompt"]["pipeline"]["name"] == "es_core_news_sm"
    assert roles["target_reference"]["language"] == "en"
    assert roles["target_reference"]["pipeline"]["name"] == "en_core_web_sm"
    fr = analyse(pipes, SLAM_EN_FR.payload, "slam")
    assert fr["source_prompt"]["pipeline"]["name"] == "en_core_web_sm"
    assert fr["target_reference"]["pipeline"]["name"] == "fr_core_news_sm"
    pt = analyse(pipes, STAPLE.payload, "staple")
    assert pt["target_reference"]["pipeline"]["name"] == "pt_core_news_sm"


def test_direction_comes_from_the_payload_not_from_a_track_name(pipes: lg.Pipelines) -> None:
    segs = lg.segments_for(SLAM_EN_FR.payload, "slam")
    assert [(s.role, s.language) for s in segs] == [
        ("source_prompt", "en"),
        ("target_reference", "fr"),
    ]
    assert all("en_es" not in repr(s) and "fr_en" not in repr(s) for s in segs)


def test_roles_stay_separate_and_original_text_is_preserved(pipes: lg.Pipelines) -> None:
    roles = analyse(pipes, SLAM_ES_EN.payload, "slam")
    assert set(roles) == {"source_prompt", "target_reference"}
    assert roles["source_prompt"]["raw_text"] == "Niñas y niños."
    target = roles["target_reference"]
    assert target["raw_words"] == ["Girls", "and", "boys"]  # exactly the stored tiles
    assert [t["text"] for t in target["tokens"]] == ["Girls", "and", "boys"]
    assert target["normalized_text"] == "Girls and boys"
    for a in roles.values():
        assert all(a["normalized_text"][t["start"] : t["end"]] == t["text"] for t in a["tokens"])


def test_staple_analyses_only_one_designated_reference(pipes: lg.Pipelines) -> None:
    segs = lg.segments_for(STAPLE.payload, "staple")
    assert [s.role for s in segs] == ["source_prompt", "target_reference"]
    meta = dict(segs[1].meta)
    assert meta["accepted_translation_count"] == 3
    assert meta["designated_index"] == 1  # the first canonical variant has a digit
    assert segs[1].text == "dois cartões de crédito são melhores do que um."  # canonical order
    assert segs[1].construction == "designated_accepted_translation"
    roles = analyse(pipes, STAPLE.payload, "staple")
    assert (
        len(roles) == 2
        and roles["target_reference"]["construction_meta"]["accepted_translation_count"] == 3
    )


def test_designated_reference_falls_back_to_first_when_all_have_digits() -> None:
    assert lg.designated_reference(["a 1", "b 2"]) == (0, "a 1")


def test_batching_is_deterministic(pipes: lg.Pipelines) -> None:
    small = analyse(pipes, SLAM_EN_FR.payload, "slam", batch_size=1)
    big = analyse(pipes, SLAM_EN_FR.payload, "slam", batch_size=64)
    assert {r: a["analysis_sha256"] for r, a in small.items()} == {
        r: a["analysis_sha256"] for r, a in big.items()
    }


def test_unavailable_language_is_reported_and_never_faked() -> None:
    empty = lg.Pipelines(loaded={}, failures={"pt": "cannot load pt_core_news_sm"})
    rows = lg.analyze(empty, [("h" * 64, lg.segments_for(STAPLE.payload, "staple")[1])])
    analysis = rows[0][0]
    assert analysis["analysis_status"] == "failed_model_unavailable"
    assert analysis["tokens"] == [] and analysis["signals"] is None
    assert not lg.usable(analysis)
    assert lg.jev_role_view(analysis)["analysis_status"] == "failed_model_unavailable"


def test_cache_key_changes_with_pipeline_text_and_role(pipes: lg.Pipelines) -> None:
    seg = lg.segments_for(SLAM_ES_EN.payload, "slam")[0]
    other = lg.segments_for(SLAM_EN_FR.payload, "slam")[0]
    base = lg.analysis_key(seg, "h1", "fpA")
    assert base == lg.analysis_key(seg, "h1", "fpA")
    assert base != lg.analysis_key(seg, "h1", "fpB")  # a pipeline/version change is a new key
    assert base != lg.analysis_key(other, "h1", "fpA")
    assert base != lg.analysis_key(seg, "h2", "fpA")
    assert pipes.fingerprint() == pipes.fingerprint()
    assert len(lg.extractor_revision()) == 16


def token(i: int, text: str, pos: str, dep: str, head: int, **morph: str) -> dict[str, Any]:
    want = lg.expected_features("es", pos, dict(morph))
    return {
        "i": i,
        "text": text,
        "start": 0,
        "end": len(text),
        "lemma": text.lower(),
        "pos": pos,
        "tag": pos,
        "morph": dict(morph),
        "dep": dep,
        "head": head,
        "unspecified": [f for f in want if f not in morph],
    }


def test_missing_is_unknown_not_absent_and_short_texts_are_not_assessable() -> None:
    verb = token(0, "come", "VERB", "ROOT", 0, VerbForm="Fin")
    sig = lg.extract_signals("es", [verb], sentence_count=1)
    assert sig["verbs"][0]["unspecified"] == ["Tense", "Mood", "Person", "Number"]  # unknown
    assert sig["subject_verb_agreement"] == "not_assessable:short_text"
    assert sig["negation"] == {"observed": False, "tokens": []}
    assert sig["pronouns"] == "none_observed"  # the model ran and found none: observed absence


def test_agreement_distinguishes_match_mismatch_and_unknown() -> None:
    toks = [
        token(0, "Ellos", "PRON", "nsubj", 1, Number="Plur", Person="3"),
        token(
            1,
            "come",
            "VERB",
            "ROOT",
            1,
            VerbForm="Fin",
            Number="Sing",
            Person="3",
            Tense="Pres",
            Mood="Ind",
        ),
        token(2, "pan", "NOUN", "obj", 1, Gender="Masc", Number="Sing"),
    ]
    sig = lg.extract_signals("es", toks, sentence_count=1)
    assert sig["subject_verb_agreement"] == [
        {"subject": "Ellos", "verb": "come", "number": "mismatch", "person": "match"}
    ]
    toks[0]["morph"].pop("Number")
    unknown = lg.extract_signals("es", toks, sentence_count=1)["subject_verb_agreement"]
    assert unknown[0]["number"] == "unknown"


def test_gender_agreement_is_not_applicable_in_english(pipes: lg.Pipelines) -> None:
    en = canonicalize_item(
        Evidence(
            "es",
            "en",
            "reverse_translate",
            "La casa grande es vieja.",
            ("The", "big", "house", "is", "old"),
            "ordered_reference_tokens",
        )
    )
    roles = analyse(pipes, en.payload, "slam")
    nps = roles["target_reference"]["signals"]["noun_phrases"]
    assert nps != "none_observed" and nps[0]["gender_agreement"] == "not_applicable"
    es_nps = roles["source_prompt"]["signals"]["noun_phrases"]
    assert es_nps != "none_observed" and es_nps[0]["gender_agreement"] in {
        "match",
        "mismatch",
        "unknown",
    }


def test_ordered_words_never_claim_a_missing_question_mark(pipes: lg.Pipelines) -> None:
    item = canonicalize_item(
        Evidence(
            "es",
            "en",
            "reverse_translate",
            "¿Dónde estás?",
            ("Where", "are", "you"),
            "ordered_reference_tokens",
        )
    )
    roles = analyse(pipes, item.payload, "slam")
    assert roles["source_prompt"]["signals"]["interrogative"]["question_mark"] is True
    assert (
        roles["target_reference"]["signals"]["interrogative"]["question_mark"]
        == "not_observable_in_ordered_words"
    )


def test_jev_view_is_machine_inferred_and_keeps_a_caveat(pipes: lg.Pipelines) -> None:
    roles = analyse(pipes, SLAM_ES_EN.payload, "slam")
    view = lg.jev_analysis(roles, pipes.fingerprint())
    assert view["provenance"]["analysis_type"] == "machine_inferred"
    assert "not pedagogical labels" in view["provenance"]["caveat"]
    assert view["source_prompt"]["tokens"]["columns"] == lg.TOKEN_COLUMNS
    assert "offsets" not in str(view)  # compact: offsets stay in the local cache
    assert (
        view["target_reference"]["text_basis"] == "ordered_reference_words_joined_by_single_space"
    )


def test_weak_language_heuristic_never_reaches_jev(pipes: lg.Pipelines) -> None:
    roles = analyse(pipes, SLAM_ES_EN.payload, "slam")
    roles["source_prompt"] = {
        **roles["source_prompt"],
        "language_consistency": {"verdict": "suspect_mismatch"},
    }
    assert "language_check" not in lg.jev_role_view(roles["source_prompt"])
    assert "suspect" not in str(lg.jev_analysis(roles, pipes.fingerprint()))


def test_missing_evidence_is_refused_like_v3() -> None:
    from buildarticle.data.c052 import protocol as p

    listening = canonicalize_item(
        Evidence("es", "en", "listen", "x", ("y",), "ordered_reference_tokens")
    )
    with pytest.raises(p.MissingEvidence):
        lg.segments_for(listening.payload, "slam")
