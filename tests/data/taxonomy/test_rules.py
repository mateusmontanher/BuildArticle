"""Rule coverage: one positive and one negative synthetic case for every candidate subject."""

from __future__ import annotations

import pytest

from buildarticle.data.taxonomy.catalog import CANDIDATES
from buildarticle.data.taxonomy.features import ItemView
from buildarticle.data.taxonomy.rules import (
    CONF_CONFLICT,
    CONF_LEXICAL,
    CONF_SINGLE,
    CONF_STRONG,
    RULES,
    Ev,
    confidence_of,
)
from tests.data.taxonomy.builders import Tok, item

EN, ES, FR = "en_es", "es_en", "fr_en"

PRON = "PronType=Prs"


def _t(w: str, pos: str, morph: str, dep: str, head: int) -> Tok:
    return (w, pos, morph, dep, head)


# (subject id, track, positive tokens, negative tokens)
CASES: list[tuple[str, str, list[Tok], list[Tok]]] = [
    (
        "verb.present_simple",
        EN,
        [
            _t("She", "PRON", PRON, "nsubj", 2),
            _t("eats", "VERB", "Mood=Ind|Tense=Pres|VerbForm=Fin|fPOS=VERB++VBZ", "ROOT", 0),
        ],
        [
            _t("She", "PRON", PRON, "nsubj", 2),
            _t("ate", "VERB", "Mood=Ind|Tense=Past|VerbForm=Fin|fPOS=VERB++VBD", "ROOT", 0),
        ],
    ),
    (
        "verb.past_simple",
        EN,
        [
            _t("He", "PRON", PRON, "nsubj", 2),
            _t("left", "VERB", "Mood=Ind|Tense=Past|VerbForm=Fin|fPOS=VERB++VBD", "ROOT", 0),
        ],
        [
            _t("He", "PRON", PRON, "nsubj", 2),
            _t("leaves", "VERB", "Mood=Ind|Tense=Pres|VerbForm=Fin|fPOS=VERB++VBZ", "ROOT", 0),
        ],
    ),
    (
        "verb.past_imperfect",
        ES,
        [
            _t("Ella", "PRON", PRON, "nsubj", 2),
            _t("hablaba", "VERB", "Mood=Ind|Tense=Imp|VerbForm=Fin", "ROOT", 0),
        ],
        [
            _t("Ella", "PRON", PRON, "nsubj", 2),
            _t("habla", "VERB", "Mood=Ind|Tense=Pres|VerbForm=Fin", "ROOT", 0),
        ],
    ),
    (
        "verb.perfect",
        EN,
        [
            _t("I", "PRON", PRON, "nsubj", 3),
            _t("have", "AUX", "Mood=Ind|Tense=Pres|VerbForm=Fin|fPOS=AUX++VBP", "aux", 3),
            _t("eaten", "VERB", "Tense=Past|VerbForm=Part|fPOS=VERB++VBN", "ROOT", 0),
        ],
        [
            _t("I", "PRON", PRON, "nsubj", 2),
            _t("eat", "VERB", "Mood=Ind|Tense=Pres|VerbForm=Fin|fPOS=VERB++VBP", "ROOT", 0),
        ],
    ),
    (
        "verb.progressive",
        EN,
        [
            _t("She", "PRON", PRON, "nsubj", 3),
            _t("is", "AUX", "Mood=Ind|Tense=Pres|VerbForm=Fin|fPOS=AUX++VBZ", "aux", 3),
            _t("eating", "VERB", "VerbForm=Ger|fPOS=VERB++VBG", "ROOT", 0),
        ],
        [
            _t("She", "PRON", PRON, "nsubj", 2),
            _t("eats", "VERB", "Mood=Ind|Tense=Pres|VerbForm=Fin|fPOS=VERB++VBZ", "ROOT", 0),
        ],
    ),
    (
        "verb.future",
        EN,
        [
            _t("I", "PRON", PRON, "nsubj", 3),
            _t("will", "AUX", "VerbForm=Fin|fPOS=AUX++MD", "aux", 3),
            _t("go", "VERB", "VerbForm=Inf|fPOS=VERB++VB", "ROOT", 0),
        ],
        [
            _t("I", "PRON", PRON, "nsubj", 2),
            _t("go", "VERB", "Mood=Ind|Tense=Pres|VerbForm=Fin|fPOS=VERB++VBP", "ROOT", 0),
        ],
    ),
    (
        "verb.conditional",
        EN,
        [
            _t("I", "PRON", PRON, "nsubj", 3),
            _t("would", "AUX", "VerbForm=Fin|fPOS=AUX++MD", "aux", 3),
            _t("go", "VERB", "VerbForm=Inf|fPOS=VERB++VB", "ROOT", 0),
        ],
        [
            _t("I", "PRON", PRON, "nsubj", 2),
            _t("go", "VERB", "Mood=Ind|Tense=Pres|VerbForm=Fin|fPOS=VERB++VBP", "ROOT", 0),
        ],
    ),
    (
        "verb.subjunctive",
        ES,
        [
            _t("Que", "SCONJ", "", "mark", 2),
            _t("venga", "VERB", "Mood=Sub|VerbForm=Fin", "ROOT", 0),
        ],
        [
            _t("Que", "SCONJ", "", "mark", 2),
            _t("viene", "VERB", "Mood=Ind|Tense=Pres|VerbForm=Fin", "ROOT", 0),
        ],
    ),
    (
        "verb.imperative",
        EN,
        [
            _t("Close", "VERB", "Mood=Imp|VerbForm=Fin|fPOS=VERB++VB", "ROOT", 0),
            _t("it", "PRON", PRON, "dobj", 1),
        ],
        [
            _t("You", "PRON", PRON, "nsubj", 2),
            _t("close", "VERB", "Mood=Ind|Tense=Pres|VerbForm=Fin|fPOS=VERB++VBP", "ROOT", 0),
        ],
    ),
    (
        "verb.modal",
        EN,
        [
            _t("I", "PRON", PRON, "nsubj", 3),
            _t("can", "AUX", "VerbForm=Fin|fPOS=AUX++MD", "aux", 3),
            _t("swim", "VERB", "VerbForm=Inf|fPOS=VERB++VB", "ROOT", 0),
        ],
        [
            _t("I", "PRON", PRON, "nsubj", 2),
            _t("swim", "VERB", "Mood=Ind|Tense=Pres|VerbForm=Fin|fPOS=VERB++VBP", "ROOT", 0),
        ],
    ),
    (
        "verb.do_support",
        EN,
        [
            _t("Do", "AUX", "Mood=Ind|Tense=Pres|VerbForm=Fin|fPOS=AUX++VBP", "aux", 3),
            _t("you", "PRON", PRON, "nsubj", 3),
            _t("like", "VERB", "VerbForm=Inf|fPOS=VERB++VB", "ROOT", 0),
        ],
        [
            _t("I", "PRON", PRON, "nsubj", 2),
            _t("like", "VERB", "Mood=Ind|Tense=Pres|VerbForm=Fin|fPOS=VERB++VBP", "ROOT", 0),
        ],
    ),
    (
        "verb.copula",
        EN,
        [
            _t("She", "PRON", PRON, "nsubj", 3),
            _t("is", "VERB", "Mood=Ind|Tense=Pres|VerbForm=Fin|fPOS=VERB++VBZ", "cop", 3),
            _t("tall", "ADJ", "Degree=Pos|fPOS=ADJ++JJ", "ROOT", 0),
        ],
        [
            _t("She", "PRON", PRON, "nsubj", 2),
            _t("runs", "VERB", "Mood=Ind|Tense=Pres|VerbForm=Fin|fPOS=VERB++VBZ", "ROOT", 0),
        ],
    ),
    (
        "verb.passive",
        EN,
        [
            _t("It", "PRON", PRON, "nsubjpass", 3),
            _t("was", "AUX", "Mood=Ind|Tense=Past|VerbForm=Fin|fPOS=AUX++VBD", "auxpass", 3),
            _t("written", "VERB", "Tense=Past|VerbForm=Part|Voice=Pass|fPOS=VERB++VBN", "ROOT", 0),
        ],
        [
            _t("The", "DET", "Definite=Def|PronType=Art", "det", 2),
            _t("shoe", "NOUN", "Number=Sing", "nsubjpass", 4),
            _t("is", "VERB", "Mood=Ind|Tense=Pres|VerbForm=Fin", "cop", 4),
            _t("red", "ADJ", "Degree=Pos", "ROOT", 0),
        ],
    ),
    (
        "verb.infinitive_clause",
        EN,
        [
            _t("I", "PRON", PRON, "nsubj", 2),
            _t("want", "VERB", "Mood=Ind|Tense=Pres|VerbForm=Fin|fPOS=VERB++VBP", "ROOT", 0),
            _t("to", "PART", "fPOS=PART++TO", "mark", 4),
            _t("eat", "VERB", "VerbForm=Inf|fPOS=VERB++VB", "xcomp", 2),
        ],
        [
            _t("I", "PRON", PRON, "nsubj", 3),
            _t("can", "AUX", "VerbForm=Fin|fPOS=AUX++MD", "aux", 3),
            _t("eat", "VERB", "VerbForm=Inf|fPOS=VERB++VB", "ROOT", 0),
        ],
    ),
    (
        "verb.gerund",
        EN,
        [
            _t("I", "PRON", PRON, "nsubj", 2),
            _t("like", "VERB", "Mood=Ind|Tense=Pres|VerbForm=Fin|fPOS=VERB++VBP", "ROOT", 0),
            _t("reading", "VERB", "VerbForm=Ger|fPOS=VERB++VBG", "xcomp", 2),
        ],
        [
            _t("I", "PRON", PRON, "nsubj", 3),
            _t("am", "AUX", "Mood=Ind|Tense=Pres|VerbForm=Fin|fPOS=AUX++VBP", "aux", 3),
            _t("reading", "VERB", "VerbForm=Ger|fPOS=VERB++VBG", "ROOT", 0),
        ],
    ),
    (
        "agreement.third_person_s",
        EN,
        [
            _t("He", "PRON", PRON, "nsubj", 2),
            _t("eats", "VERB", "Mood=Ind|Tense=Pres|VerbForm=Fin|fPOS=VERB++VBZ", "ROOT", 0),
        ],
        [
            _t("I", "PRON", PRON, "nsubj", 2),
            _t("eat", "VERB", "Mood=Ind|Tense=Pres|VerbForm=Fin|fPOS=VERB++VBP", "ROOT", 0),
        ],
    ),
    (
        "agreement.gender_noun_phrase",
        ES,
        [
            _t("La", "DET", "Definite=Def|Gender=Fem|Number=Sing|PronType=Art", "det", 2),
            _t("casa", "NOUN", "Gender=Fem|Number=Sing", "ROOT", 0),
        ],
        [_t("Yo", "PRON", PRON, "nsubj", 2), _t("canto", "VERB", "Mood=Ind|Tense=Pres", "ROOT", 0)],
    ),
    (
        "noun.plural",
        EN,
        [_t("dogs", "NOUN", "Number=Plur|fPOS=NOUN++NNS", "ROOT", 0)],
        [_t("dog", "NOUN", "Number=Sing|fPOS=NOUN++NN", "ROOT", 0)],
    ),
    (
        "noun.proper",
        EN,
        [_t("Maria", "PROPN", "Number=Sing|fPOS=PROPN++NNP", "ROOT", 0)],
        [_t("dog", "NOUN", "Number=Sing|fPOS=NOUN++NN", "ROOT", 0)],
    ),
    (
        "det.article",
        EN,
        [
            _t("The", "DET", "Definite=Def|PronType=Art|fPOS=DET++DT", "det", 2),
            _t("dog", "NOUN", "Number=Sing", "ROOT", 0),
        ],
        [
            _t("My", "PRON", "Poss=Yes|PronType=Prs", "nmod:poss", 2),
            _t("dog", "NOUN", "Number=Sing", "ROOT", 0),
        ],
    ),
    (
        "det.possessive",
        EN,
        [
            _t("My", "PRON", "Poss=Yes|PronType=Prs|fPOS=PRON++PRP$", "nmod:poss", 2),
            _t("dog", "NOUN", "Number=Sing", "ROOT", 0),
        ],
        [
            _t("The", "DET", "Definite=Def|PronType=Art", "det", 2),
            _t("dog", "NOUN", "Number=Sing", "ROOT", 0),
        ],
    ),
    (
        "det.demonstrative",
        EN,
        [
            _t("This", "DET", "PronType=Dem|fPOS=DET++DT", "det", 2),
            _t("dog", "NOUN", "Number=Sing", "ROOT", 0),
        ],
        [
            _t("The", "DET", "Definite=Def|PronType=Art", "det", 2),
            _t("dog", "NOUN", "Number=Sing", "ROOT", 0),
        ],
    ),
    (
        "pron.subject",
        EN,
        [_t("She", "PRON", PRON, "nsubj", 2), _t("sleeps", "VERB", "Tense=Pres", "ROOT", 0)],
        [_t("Sleeps", "VERB", "Tense=Pres", "ROOT", 0)],
    ),
    (
        "pron.object",
        EN,
        [
            _t("Tell", "VERB", "Mood=Imp", "ROOT", 0),
            _t("him", "PRON", "Case=Acc|PronType=Prs", "dobj", 1),
        ],
        [_t("He", "PRON", PRON, "nsubj", 2), _t("tells", "VERB", "Tense=Pres", "ROOT", 0)],
    ),
    (
        "pron.reflexive",
        ES,
        [
            _t("Se", "PRON", "Reflex=Yes|PronType=Prs", "iobj", 2),
            _t("levanta", "VERB", "Mood=Ind|Tense=Pres", "ROOT", 0),
        ],
        [_t("Él", "PRON", PRON, "nsubj", 2), _t("come", "VERB", "Mood=Ind|Tense=Pres", "ROOT", 0)],
    ),
    (
        "question.interrogative",
        EN,
        [
            _t("Where", "ADV", "PronType=Int|fPOS=ADV++WRB", "advmod", 3),
            _t("is", "VERB", "Mood=Ind|Tense=Pres|VerbForm=Fin", "cop", 3),
            _t("he", "PRON", PRON, "ROOT", 0),
        ],
        [
            _t("He", "PRON", PRON, "nsubj", 3),
            _t("is", "VERB", "Mood=Ind|Tense=Pres|VerbForm=Fin", "cop", 3),
            _t("here", "ADV", "", "ROOT", 0),
        ],
    ),
    (
        "neg.negation",
        EN,
        [
            _t("I", "PRON", PRON, "nsubj", 4),
            _t("do", "AUX", "VerbForm=Fin", "aux", 4),
            _t("not", "PART", "", "neg", 4),
            _t("go", "VERB", "VerbForm=Inf", "ROOT", 0),
        ],
        [_t("I", "PRON", PRON, "nsubj", 2), _t("go", "VERB", "Tense=Pres", "ROOT", 0)],
    ),
    (
        "adj.use",
        EN,
        [
            _t("A", "DET", "Definite=Ind|PronType=Art", "det", 3),
            _t("big", "ADJ", "Degree=Pos|fPOS=ADJ++JJ", "amod", 3),
            _t("dog", "NOUN", "Number=Sing", "ROOT", 0),
        ],
        [
            _t("The", "DET", "Definite=Def|PronType=Art", "det", 2),
            _t("dog", "NOUN", "Number=Sing", "ROOT", 0),
        ],
    ),
    (
        "order.postnominal_adjective",
        ES,
        [
            _t("casa", "NOUN", "Gender=Fem|Number=Sing", "ROOT", 0),
            _t("roja", "ADJ", "Gender=Fem|Number=Sing", "amod", 1),
        ],
        [
            _t("roja", "ADJ", "Gender=Fem|Number=Sing", "amod", 2),
            _t("casa", "NOUN", "Gender=Fem|Number=Sing", "ROOT", 0),
        ],
    ),
    (
        "comparison.degree",
        EN,
        [_t("bigger", "ADJ", "Degree=Cmp|fPOS=ADJ++JJR", "ROOT", 0)],
        [_t("big", "ADJ", "Degree=Pos|fPOS=ADJ++JJ", "ROOT", 0)],
    ),
    (
        "num.numeral",
        EN,
        [
            _t("two", "NUM", "NumType=Card|fPOS=NUM++CD", "nummod", 2),
            _t("dogs", "NOUN", "Number=Plur", "ROOT", 0),
        ],
        [_t("dogs", "NOUN", "Number=Sing", "ROOT", 0)],
    ),
    (
        "prep.use",
        EN,
        [
            _t("in", "ADP", "fPOS=ADP++IN", "case", 3),
            _t("the", "DET", "Definite=Def|PronType=Art", "det", 3),
            _t("house", "NOUN", "Number=Sing", "ROOT", 0),
        ],
        [
            _t("the", "DET", "Definite=Def|PronType=Art", "det", 2),
            _t("house", "NOUN", "Number=Sing", "ROOT", 0),
        ],
    ),
    (
        "adv.modifier",
        EN,
        [
            _t("He", "PRON", PRON, "nsubj", 2),
            _t("runs", "VERB", "Tense=Pres", "ROOT", 0),
            _t("quickly", "ADV", "fPOS=ADV++RB", "advmod", 2),
        ],
        [_t("He", "PRON", PRON, "nsubj", 2), _t("runs", "VERB", "Tense=Pres", "ROOT", 0)],
    ),
    (
        "conj.coordination",
        EN,
        [
            _t("dogs", "NOUN", "Number=Plur", "ROOT", 0),
            _t("and", "CONJ", "", "cc", 1),
            _t("cats", "NOUN", "Number=Plur", "conj", 1),
        ],
        [_t("dogs", "NOUN", "Number=Plur", "ROOT", 0)],
    ),
    (
        "clause.subordinate",
        EN,
        [
            _t("I", "PRON", PRON, "nsubj", 2),
            _t("think", "VERB", "Tense=Pres", "ROOT", 0),
            _t("that", "SCONJ", "", "mark", 5),
            _t("he", "PRON", PRON, "nsubj", 5),
            _t("runs", "VERB", "Tense=Pres", "ccomp", 2),
        ],
        [_t("I", "PRON", PRON, "nsubj", 2), _t("think", "VERB", "Tense=Pres", "ROOT", 0)],
    ),
    (
        "exist.existential",
        EN,
        [
            _t("There", "PRON", "", "expl", 2),
            _t("is", "VERB", "Tense=Pres", "ROOT", 0),
            _t("a", "DET", "PronType=Art", "det", 4),
            _t("dog", "NOUN", "Number=Sing", "nsubj", 2),
        ],
        [_t("It", "PRON", PRON, "expl", 2), _t("rains", "VERB", "Tense=Pres", "ROOT", 0)],
    ),
    (
        "discourse.interjection",
        EN,
        [_t("Hello", "INTJ", "fPOS=INTJ++UH", "ROOT", 0)],
        [_t("dog", "NOUN", "Number=Sing", "ROOT", 0)],
    ),
]


def _rule(subject: str, track: str, tokens: list[Tok]) -> float:
    view = ItemView.from_content(item(track, tokens))
    return confidence_of(RULES[subject](view))


def test_every_catalog_candidate_has_a_rule_and_a_case() -> None:
    catalog = {c.id for c in CANDIDATES}
    assert catalog == set(RULES)
    assert {case[0] for case in CASES} == catalog, "every candidate needs a positive+negative case"


@pytest.mark.parametrize(("subject", "track", "pos", "neg"), CASES, ids=[c[0] for c in CASES])
def test_rule_fires_on_positive_and_not_on_negative(
    subject: str, track: str, pos: list[Tok], neg: list[Tok]
) -> None:
    assert _rule(subject, track, pos) >= CONF_SINGLE, f"{subject} should fire"
    assert _rule(subject, track, neg) == 0.0, f"{subject} should not fire on the negative case"


def test_confidence_scale() -> None:
    assert confidence_of([]) == 0.0
    assert confidence_of([Ev("morph", 1, "a")]) == CONF_SINGLE
    assert confidence_of([Ev("morph", 1, "a"), Ev("dep", 1, "b")]) == CONF_STRONG
    assert confidence_of([Ev("morph", 1, "a"), Ev("lex", 1, "b")]) == CONF_STRONG
    assert confidence_of([Ev("lex", 1, "a")]) == CONF_LEXICAL
    assert confidence_of([Ev("morph", 1, "a"), Ev("conflict", 1, "x")]) == CONF_CONFLICT
    # sites are separate: evidence at different tokens does not add up
    assert confidence_of([Ev("morph", 1, "a"), Ev("dep", 2, "b")]) == CONF_SINGLE
    # a conflict at one site does not lower a strong site elsewhere
    sites = [Ev("morph", 1, "a"), Ev("dep", 1, "b"), Ev("morph", 2, "c"), Ev("conflict", 2, "x")]
    assert confidence_of(sites) == CONF_STRONG


def test_lexical_only_support_and_conflicts_are_low() -> None:
    # Spanish modal form without an infinitive complement: lexical evidence only
    lex_only = [_t("Puede", "VERB", "Mood=Ind|Tense=Pres", "ROOT", 0)]
    assert _rule("verb.modal", ES, lex_only) == CONF_LEXICAL
    # Imperfect feature on a word that does not look like an imperfect: conflict, low support
    conflict = [
        _t("Ella", "PRON", PRON, "nsubj", 2),
        _t("come", "VERB", "Mood=Ind|Tense=Imp|VerbForm=Fin", "ROOT", 0),
    ]
    assert _rule("verb.past_imperfect", ES, conflict) == CONF_CONFLICT


def test_parser_noise_does_not_create_tags() -> None:
    # French parser labels the article 'un' PronType=Dem: not a demonstrative
    noise = [
        _t("Il", "PRON", PRON, "nsubj", 2),
        _t("a", "VERB", "Tense=Pres", "ROOT", 0),
        _t("un", "DET", "Definite=Ind|PronType=Dem", "det", 4),
        _t("chat", "NOUN", "Gender=Masc", "dobj", 2),
    ]
    assert _rule("det.demonstrative", FR, noise) == 0.0
    # 'assumes' tagged as a WH pronoun is not a question
    wh_noise = [
        _t("He", "PRON", PRON, "nsubj", 2),
        _t("assumes", "VERB", "PronType=Int|fPOS=PRON++WP", "ROOT", 0),
    ]
    assert _rule("question.interrogative", EN, wh_noise) == 0.0
    # sentence-initial closed-class word labelled PROPN is not a proper noun
    assert (
        _rule(
            "noun.proper",
            ES,
            [_t("Tú", "PROPN", "", "nsubj", 2), _t("bebes", "VERB", "Tense=Pres", "ROOT", 0)],
        )
        == 0.0
    )
    # French verb-subject inversion parsed as an imperative is a question
    inversion = [
        _t("Pouvez", "VERB", "Mood=Imp|Tense=Pres", "ROOT", 0),
        _t("-", "PUNCT", "", "punct", 1),
        _t("vous", "PRON", PRON, "nsubj", 1),
    ]
    assert _rule("verb.imperative", FR, inversion) == 0.0
    assert _rule("question.interrogative", FR, inversion) >= CONF_SINGLE


def test_en_inverted_question_and_embedded_question() -> None:
    inverted = [
        _t("Do", "AUX", "VerbForm=Fin", "aux", 3),
        _t("you", "PRON", PRON, "nsubj", 3),
        _t("like", "VERB", "VerbForm=Inf", "ROOT", 0),
    ]
    assert _rule("question.interrogative", EN, inverted) == CONF_STRONG
    embedded = [
        _t("I", "PRON", PRON, "nsubj", 2),
        _t("know", "VERB", "Tense=Pres", "ROOT", 0),
        _t("where", "ADV", "PronType=Int|fPOS=ADV++WRB", "advmod", 5),
        _t("he", "PRON", PRON, "nsubj", 5),
        _t("is", "VERB", "Tense=Pres", "ccomp", 2),
    ]
    assert _rule("question.interrogative", EN, embedded) == 0.0


def test_present_tense_excludes_compound_auxiliary() -> None:
    perfect = [
        _t("He", "PRON", PRON, "nsubj", 3),
        _t("has", "AUX", "Mood=Ind|Tense=Pres|VerbForm=Fin|fPOS=AUX++VBZ", "aux", 3),
        _t("eaten", "VERB", "Tense=Past|VerbForm=Part|fPOS=VERB++VBN", "ROOT", 0),
    ]
    assert _rule("verb.present_simple", EN, perfect) == 0.0
    assert _rule("verb.perfect", EN, perfect) == CONF_STRONG


def test_spanish_future_ending_guard_and_lexical_fallback() -> None:
    # The parser says Past on 'sere' (future form): the Past tag is contradicted, a lexical
    # future tag is offered instead.
    seré = [
        _t("Yo", "PRON", PRON, "nsubj", 2),
        _t("seré", "VERB", "Mood=Ind|Tense=Past|VerbForm=Fin", "ROOT", 0),
    ]
    assert _rule("verb.past_simple", ES, seré) == CONF_CONFLICT
    assert _rule("verb.future", ES, seré) == CONF_LEXICAL
