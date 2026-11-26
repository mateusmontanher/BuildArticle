"""Synthetic tests of the candidate cross-language assessability protocol (no corpus data)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from buildarticle.data.c064.g6 import assessability as asm
from buildarticle.data.c064.g6.evidence import Token

ROOT = Path(__file__).resolve().parents[1]


def sent(*rows: tuple[str, str, str, str, int | None]) -> tuple[Token, ...]:
    """rows: (surface, UPOS, PTB, relation, zero-based head or None)."""
    return tuple(
        Token(i, s, u, (("provider_raw", f"fPOS={u}++{p}"),), r, h)
        for i, (s, u, p, r, h) in enumerate(rows)
    )


# "She has a book ."
SHE_HAS_A_BOOK = sent(
    ("She", "PRON", "PRP", "nsubj", 1),
    ("has", "VERB", "VBZ", "ROOT", None),
    ("a", "DET", "DT", "det", 3),
    ("book", "NOUN", "NN", "dobj", 1),
)
# "You have a book" (from "Tú tienes un libro")
YOU_HAVE_A_BOOK = sent(
    ("You", "PRON", "PRP", "nsubj", 1),
    ("have", "VERB", "VBP", "ROOT", None),
    ("a", "DET", "DT", "det", 3),
    ("book", "NOUN", "NN", "dobj", 1),
)
# "They are eating apples"
PROGRESSIVE = sent(
    ("They", "PRON", "PRP", "nsubj", 2),
    ("are", "AUX", "VBP", "aux", 2),
    ("eating", "VERB", "VBG", "ROOT", None),
    ("apples", "NOUN", "NNS", "dobj", 2),
)
# "I ate bread" (from "Yo comía pan": imperfecto rendered as simple past)
I_ATE = sent(
    ("I", "PRON", "PRP", "nsubj", 1),
    ("ate", "VERB", "VBD", "ROOT", None),
    ("bread", "NOUN", "NN", "dobj", 1),
)


def test_priors_cover_exactly_the_frozen_taxonomy() -> None:
    taxonomy = json.loads(
        (ROOT / "data/taxonomy/c064-shared-es-en-v2.1/shared_taxonomy.json").read_text(
            encoding="utf-8"
        )
    )
    ids = {s["subject_id"] for d in taxonomy["domains"] for s in d["subjects"]}
    assert set(asm.PRIORS) == ids
    specific = {
        s["subject_id"]
        for d in taxonomy["domains"]
        for s in d["subjects"]
        if s["cross_language_equivalence_status"] == "language_specific"
    }
    assert {s for s, (p, _) in asm.PRIORS.items() if p is asm.Prior.NOT_PRESERVED} == specific


def test_detectors_exist_only_for_detectable_priors() -> None:
    for subject, (prior, _) in asm.PRIORS.items():
        if prior in (asm.Prior.NOT_PRESERVED, asm.Prior.REQUIRES_SEMANTIC):
            assert subject not in asm.DETECTORS
        else:
            assert subject in asm.DETECTORS


def test_clearly_preserved_construction_is_candidate_in_correct_event() -> None:
    a = asm.assess("tense_aspect.present_progressive", PROGRESSIVE, (0, 0, 0, 0))
    assert a.decision is asm.CorrectDecision.CORRECT_SUPPORTED_CANDIDATE
    assert a.positions == (1, 2)
    plural = asm.assess("noun_phrase.plural_formation", PROGRESSIVE, (0, 0, 0, 0))
    assert plural.positions == (3,)


def test_lost_distinction_is_never_projected() -> None:
    # tú -> you: informal address is not represented in the English reference
    a = asm.assess("pronouns.formal_informal_address", YOU_HAVE_A_BOOK, (0, 0, 0, 0))
    assert a.decision is asm.CorrectDecision.NOT_PRESERVED
    assert a.positions == ()
    assert asm.detect("pronouns.formal_informal_address", YOU_HAVE_A_BOOK) is None


def test_language_specific_only_event_is_source_only() -> None:
    assessments = [
        asm.assess(s, YOU_HAVE_A_BOOK, (0, 0, 0, 0))
        for s in ("pronouns.formal_informal_address", "verb_forms.copula_selection")
    ]
    assert asm.classify_event(assessments) is asm.EventAssessability.SOURCE_ONLY_PROPERTIES_ONLY


def test_partially_preserved_construction_absent_from_reference() -> None:
    # imperfecto rendered as simple past: past_imperfective has no English construction here
    a = asm.assess("tense_aspect.past_imperfective", I_ATE, (0, 0, 0))
    assert a.decision is asm.CorrectDecision.NO_CONSTRUCTION_IN_REFERENCE
    past = asm.assess("tense_aspect.past_simple", I_ATE, (0, 0, 0))
    assert past.decision is asm.CorrectDecision.CORRECT_SUPPORTED_CANDIDATE
    assert past.prior is asm.Prior.PARTIAL_CANDIDATE


def test_ambiguous_correspondence_requires_semantic_judgement() -> None:
    a = asm.assess("prepositions.verb_governed", SHE_HAS_A_BOOK, (0, 0, 0, 0))
    assert a.decision is asm.CorrectDecision.REQUIRES_SEMANTIC


def test_error_on_construction_blocks_correct_candidate() -> None:
    a = asm.assess("verb_forms.person_number_agreement", SHE_HAS_A_BOOK, (0, 1, 0, 0))
    assert a.decision is asm.CorrectDecision.CONSTRUCTION_HAS_ERROR
    assert a.positions == (1,)


def test_event_classes() -> None:
    mask = (0, 0, 0, 0)
    both = [asm.assess(s, SHE_HAS_A_BOOK, mask) for s in ("determiners.articles", "pronouns.subject_pronouns")]
    assert asm.classify_event(both) is asm.EventAssessability.ALL_SUBJECTS_CANDIDATE
    mixed = [*both, asm.assess("verb_forms.copula_selection", SHE_HAS_A_BOOK, mask)]
    assert asm.classify_event(mixed) is asm.EventAssessability.PARTIALLY_CANDIDATE
    none = [asm.assess("prepositions.verb_governed", SHE_HAS_A_BOOK, mask)]
    assert asm.classify_event(none) is asm.EventAssessability.NO_DEFENSIBLE_SUBJECT
    assert asm.classify_event([]) is asm.EventAssessability.NO_SOURCE_SUBJECTS


def test_wh_and_yes_no_questions() -> None:
    wh = sent(
        ("Where", "ADV", "WRB", "advmod", 2),
        ("do", "AUX", "VBP", "aux", 2),
        ("live", "VERB", "VB", "ROOT", None),
        ("you", "PRON", "PRP", "nsubj", 2),
        ("?", "PUNCT", ".", "punct", 2),
    )
    assert asm.detect("questions.wh_questions", wh) == (0,)
    assert asm.detect("questions.yes_no_questions", wh) == ()
    yn = sent(
        ("Do", "AUX", "VBP", "aux", 2),
        ("you", "PRON", "PRP", "nsubj", 2),
        ("live", "VERB", "VB", "ROOT", None),
        ("here", "ADV", "RB", "advmod", 2),
    )
    assert asm.detect("questions.yes_no_questions", yn) == (0,)


def test_negation_and_existential() -> None:
    there = sent(
        ("There", "PRON", "EX", "expl", 1),
        ("is", "VERB", "VBZ", "ROOT", None),
        ("not", "PART", "RB", "neg", 1),
        ("a", "DET", "DT", "det", 4),
        ("dog", "NOUN", "NN", "nsubj", 1),
    )
    assert asm.detect("clause_structure.existential_constructions", there) == (0,)
    assert asm.detect("negation.sentential_negation", there) == (2,)


def test_frozen_taxonomy_renders_into_payload_definitions() -> None:
    from buildarticle.data.c064.g6.contract import (
        SubjectDefinition,
        assert_minimized,
        build_payload,
        load_definitions,
    )
    from buildarticle.data.c064.g6.evidence import AttributionInput

    taxonomy = json.loads(
        (ROOT / "data/taxonomy/c064-shared-es-en-v2.1/shared_taxonomy.json").read_text(
            encoding="utf-8"
        )
    )
    defs = load_definitions(taxonomy)
    assert len(defs) == 38
    assert all(isinstance(d.english_criteria, str) and "Assign when:" in d.english_criteria
               for d in defs.values())
    subjects = ("determiners.articles", "pronouns.subject_pronouns")
    request = AttributionInput(SHE_HAS_A_BOOK, (0, 1, 0, 0), "Ella tiene un libro.", subjects,
                               None, "g6.3-attribution-protocol-v1-PROPOSED")
    payload = build_payload(
        request,
        exercise_format="reverse_translate",
        definitions=defs,
        correspondence_priors={s: asm.correspondence_prior_label(s) for s in subjects},
        detector_positions={s: asm.detect(s, SHE_HAS_A_BOOK) or () for s in subjects},
        taxonomy_version="c064-shared-es-en-v2.1",
        taxonomy_sha256="0" * 64,
    )
    assert_minimized(payload)
    with pytest.raises(TypeError):
        SubjectDefinition("a", "b", "c", {"assign_when": "x"}, "e", "f", "g")  # type: ignore[arg-type]


def test_invalid_inputs() -> None:
    with pytest.raises(ValueError):
        asm.assess("not.a_subject", SHE_HAS_A_BOOK, (0, 0, 0, 0))
    with pytest.raises(ValueError):
        asm.assess("determiners.articles", SHE_HAS_A_BOOK, (0, 0))
