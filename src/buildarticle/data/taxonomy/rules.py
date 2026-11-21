"""Deterministic rule implementations of the candidate taxonomy subjects.

Every rule maps an :class:`ItemView` (tokens + UD annotation, nothing else) to a list of
evidence items. An evidence item has a ``kind`` (``morph``, ``xpos``, ``upos``, ``dep``, ``lex``
or ``conflict``), a ``site`` (the token that anchors the match) and a short note.

Confidence (a documented *support score*, NOT a calibrated probability), computed per site and
maximised over sites:

* 0.90: two or more independent kinds of UD evidence agree, or one UD kind plus a lexical form
  (e.g. ``Tense=Past`` on the verb AND ``dep=ROOT`` AND a past suffix check);
* 0.80: exactly one kind of UD evidence (feature, tag or dependency label alone);
* 0.60: a lexical word-list match with no UD support (last-resort fallback);
* 0.50: the site carries a ``conflict`` (e.g. a Future feature on a word whose form is not a
  future form); capped, so the tag is reported but flagged low confidence.

The prompt text is never used by any rule (it exists for 2 of 3 formats only, which would make
the annotation depend on the format). Outcomes cannot be used: they are not part of the input.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from buildarticle.data.taxonomy import features as F
from buildarticle.data.taxonomy.features import ItemView, TokenView

CONF_STRONG = 0.90
CONF_SINGLE = 0.80
CONF_LEXICAL = 0.60
CONF_CONFLICT = 0.50
LOW_CONFIDENCE_THRESHOLD = 0.70
"""An offline subject below this support score is flagged ``low_confidence`` for audit."""

EVIDENCE_KINDS = ("morph", "xpos", "upos", "dep", "lex", "conflict")


@dataclass(frozen=True)
class Ev:
    kind: str
    site: int
    note: str


Rule = Callable[[ItemView], list[Ev]]

CLAUSE_DEPS = frozenset(
    {"ROOT", "cop", "conj", "ccomp", "advcl", "parataxis", "acl:relcl", "csubj"}
)
VERBAL = ("VERB", "AUX")


def confidence_of(evidence: list[Ev]) -> float:
    """Support score of one rule outcome: best site wins. 0.0 when there is no evidence."""
    sites: dict[int, set[str]] = {}
    for e in evidence:
        sites.setdefault(e.site, set()).add(e.kind)
    best = 0.0
    for kinds in sites.values():
        ud = kinds - {"lex", "conflict"}
        if "conflict" in kinds:
            score = CONF_CONFLICT
        elif len(ud) >= 2 or (ud and "lex" in kinds):
            score = CONF_STRONG
        elif ud:
            score = CONF_SINGLE
        elif "lex" in kinds:
            score = CONF_LEXICAL
        else:
            continue
        best = max(best, score)
    return best


# ---------------------------------------------------------------------------- helpers


def _is_finite(t: TokenView) -> bool:
    if t.pos not in VERBAL:
        return False
    if t.has("VerbForm", "Part", "Ger", "Inf"):
        return False
    return (
        t.has("VerbForm", "Fin")
        or t.has("Mood", "Ind", "Imp", "Sub", "Cnd")
        or t.has("Tense", "Pres", "Past", "Imp", "Fut")
    )


def _compound_aux(v: ItemView, t: TokenView) -> bool:
    """Auxiliary of a compound/periphrastic form (head is a participle, gerund or infinitive)."""
    if t.dep not in ("aux", "auxpass"):
        return False
    h = v.head_of(t)
    if h is None:
        return False
    return h.has("VerbForm", "Part", "Ger", "Inf") or h.xpos in ("VBN", "VBG", "VB")


def _carries_tense(v: ItemView, t: TokenView) -> bool:
    """Finite token that expresses the tense of the clause (simple forms and English do-support)."""
    if not _is_finite(t):
        return False
    if _compound_aux(v, t):
        return v.language == "en" and t.lw in F.EN_DO and t.dep == "aux"
    return True


def _kinds_for_verb(
    v: ItemView, t: TokenView, evs: list[Ev], note: str, xpos: tuple[str, ...]
) -> None:
    evs.append(Ev("morph", t.i, note))
    if t.xpos in xpos:
        evs.append(Ev("xpos", t.i, f"{t.xpos}:{t.word}"))
    if t.dep in CLAUSE_DEPS or (t.dep == "aux" and v.language == "en" and t.lw in F.EN_DO):
        evs.append(Ev("dep", t.i, f"dep={t.dep}"))


def _tense_form_check(v: ItemView, t: TokenView, tense: str, evs: list[Ev]) -> None:
    """Corroborate (lex) or contradict (conflict) Fut/Imp/Cnd with regular suffix patterns."""
    lang = v.language
    table: dict[tuple[str, str], tuple[tuple[str, ...], frozenset[str]]] = {
        ("es", "Fut"): (F.ES_FUTURE_SUFFIX, frozenset()),
        ("es", "Imp"): (F.ES_IMPERFECT_SUFFIX, F.ES_IMPERFECT_IRREGULAR),
        ("es", "Cnd"): (F.ES_COND_SUFFIX, frozenset()),
        ("fr", "Fut"): (F.FR_FUTURE_SUFFIX, frozenset()),
        ("fr", "Imp"): (F.FR_IMPERFECT_SUFFIX, frozenset()),
        ("fr", "Cnd"): (F.FR_COND_SUFFIX, frozenset()),
    }
    entry = table.get((lang, tense))
    if entry is None:
        return
    suffixes, irregular = entry
    if F.form_matches(t.lw, suffixes, irregular):
        evs.append(Ev("lex", t.i, f"form {t.word} fits {tense}"))
    else:
        evs.append(Ev("conflict", t.i, f"{tense} feature but form {t.word} does not fit"))


# ---------------------------------------------------------------------------- verbs


def _future_ending_guard(v: ItemView, t: TokenView, evs: list[Ev], tense: str) -> None:
    """Spanish forms with an unambiguous future ending contradict a Pres/Past feature."""
    if v.language == "es" and len(t.lw) >= 4 and t.lw.endswith(F.ES_FUTURE_SUFFIX):
        evs.append(Ev("conflict", t.i, f"future ending {t.word} but Tense={tense}"))


def verb_present_simple(v: ItemView) -> list[Ev]:
    evs: list[Ev] = []
    for t in v:
        if _carries_tense(v, t) and t.has("Tense", "Pres") and not t.has("Mood", "Imp"):
            _kinds_for_verb(v, t, evs, f"Tense=Pres {t.word}", ("VBZ", "VBP"))
            _future_ending_guard(v, t, evs, "Pres")
    return evs


def verb_past_simple(v: ItemView) -> list[Ev]:
    evs: list[Ev] = []
    for t in v:
        if _carries_tense(v, t) and t.has("Tense", "Past"):
            _kinds_for_verb(v, t, evs, f"Tense=Past {t.word}", ("VBD",))
            _future_ending_guard(v, t, evs, "Past")
    return evs


def verb_past_imperfect(v: ItemView) -> list[Ev]:
    evs: list[Ev] = []
    for t in v:
        if _carries_tense(v, t) and t.has("Tense", "Imp") and not _compound_aux(v, t):
            if t.dep == "aux":  # pluperfect-like auxiliary: belongs to verb.perfect
                continue
            _kinds_for_verb(v, t, evs, f"Tense=Imp {t.word}", ())
            _tense_form_check(v, t, "Imp", evs)
    return evs


def verb_perfect(v: ItemView) -> list[Ev]:
    evs: list[Ev] = []
    for t in v:
        if t.dep != "aux":
            continue
        h = v.head_of(t)
        if h is None or not (h.has("VerbForm", "Part") or h.xpos == "VBN"):
            continue
        if v.language == "en" and t.lw not in F.EN_HAVE:
            continue
        evs.append(Ev("dep", t.i, f"aux {t.word} + participle {h.word}"))
        evs.append(Ev("morph", t.i, f"head {h.word} VerbForm=Part"))
        if v.language == "en":
            evs.append(Ev("lex", t.i, f"have-form {t.word}"))
    return evs


def verb_progressive(v: ItemView) -> list[Ev]:
    evs: list[Ev] = []
    be = F.EN_BE if v.language == "en" else F.ES_ESTAR
    for h in v:
        if not (h.has("VerbForm", "Ger") or h.xpos == "VBG"):
            continue
        if not h.lw.endswith(F.GERUND_SUFFIX[v.language]):
            continue
        for a in v.kids(h.i, "aux"):
            if a.lw in be:
                evs.append(Ev("morph", h.i, f"{h.word} VerbForm=Ger/VBG"))
                evs.append(Ev("dep", h.i, f"aux {a.word}"))
                evs.append(Ev("lex", h.i, f"be/estar-form {a.word}"))
        if not v.kids(h.i, "aux"):
            for p in (v.tok(h.i - 1), v.tok(h.i - 2)):
                if p is not None and p.lw in be and p.pos in VERBAL:
                    evs.append(Ev("morph", h.i, f"{h.word} VerbForm=Ger/VBG"))
                    evs.append(Ev("lex", h.i, f"be/estar-form {p.word} before the gerund"))
                    break
    return evs


def verb_future(v: ItemView) -> list[Ev]:
    evs: list[Ev] = []
    lang = v.language
    for t in v:
        if _carries_tense(v, t) and t.has("Tense", "Fut"):
            _kinds_for_verb(v, t, evs, f"Tense=Fut {t.word}", ())
            _tense_form_check(v, t, "Fut", evs)
        if (
            lang == "es"
            and t.pos in VERBAL
            and not t.has("Tense", "Fut")
            and len(t.lw) >= 4
            and t.lw.endswith(F.ES_FUTURE_SUFFIX)
        ):
            evs.append(Ev("lex", t.i, f"future ending {t.word}"))
        if lang == "en" and t.lw in F.EN_FUTURE and (t.xpos == "MD" or t.dep == "aux"):
            evs.append(Ev("lex", t.i, f"future auxiliary {t.word}"))
            if t.xpos == "MD":
                evs.append(Ev("xpos", t.i, "MD"))
        h = v.head_of(t)
        if (
            lang in ("es", "fr")
            and t.dep == "aux"
            and h is not None
            and h.has("VerbForm", "Inf")
            and t.lw in (F.ES_IR if lang == "es" else F.FR_ALLER)
        ):
            evs.append(Ev("dep", t.i, f"periphrastic {t.word} + {h.word}"))
            evs.append(Ev("lex", t.i, f"ir/aller form {t.word}"))
        if lang == "en" and t.lw == "going" and t.xpos == "VBG":
            nxt, after = v.tok(t.i + 1), v.tok(t.i + 2)
            if (
                nxt is not None
                and nxt.lw == "to"
                and after is not None
                and (after.xpos == "VB" or after.has("VerbForm", "Inf"))
            ):
                evs.append(Ev("lex", t.i, "going to + verb"))
                evs.append(Ev("xpos", t.i, "VBG"))
    return evs


def verb_conditional(v: ItemView) -> list[Ev]:
    evs: list[Ev] = []
    for t in v:
        if _is_finite(t) and t.has("Mood", "Cnd"):
            _kinds_for_verb(v, t, evs, f"Mood=Cnd {t.word}", ())
            _tense_form_check(v, t, "Cnd", evs)
        if v.language == "en" and t.lw in F.EN_COND and (t.xpos == "MD" or t.dep == "aux"):
            evs.append(Ev("lex", t.i, f"conditional auxiliary {t.word}"))
            if t.xpos == "MD":
                evs.append(Ev("xpos", t.i, "MD"))
    return evs


def verb_subjunctive(v: ItemView) -> list[Ev]:
    evs: list[Ev] = []
    for t in v:
        if _is_finite(t) and t.has("Mood", "Sub"):
            _kinds_for_verb(v, t, evs, f"Mood=Sub {t.word}", ())
    return evs


def verb_imperative(v: ItemView) -> list[Ev]:
    evs: list[Ev] = []
    for t in v:
        if t.pos in VERBAL and t.has("Mood", "Imp"):
            hyphen, clitic = v.tok(t.i + 1), v.tok(t.i + 2)
            if (
                hyphen is not None
                and hyphen.word == "-"
                and clitic is not None
                and clitic.lw in F.FR_SUBJECT_CLITICS
            ):
                continue  # verb-subject inversion (Pouvez-vous): a question, not an imperative
            evs.append(Ev("morph", t.i, f"Mood=Imp {t.word}"))
            if t.dep in CLAUSE_DEPS:
                evs.append(Ev("dep", t.i, f"dep={t.dep}"))
            if t.xpos == "VB":
                evs.append(Ev("xpos", t.i, "VB"))
    return evs


def _modal_forms(lang: str) -> frozenset[str]:
    return {"en": F.EN_MODAL, "es": F.ES_MODAL, "fr": F.FR_MODAL}[lang]


def verb_modal(v: ItemView) -> list[Ev]:
    evs: list[Ev] = []
    forms = _modal_forms(v.language)
    for t in v:
        if t.lw not in forms:
            continue
        if v.language == "en":
            if t.xpos == "MD" or t.dep == "aux":
                evs.append(Ev("lex", t.i, f"modal {t.word}"))
                if t.xpos == "MD":
                    evs.append(Ev("xpos", t.i, "MD"))
                if t.dep == "aux":
                    evs.append(Ev("dep", t.i, "aux"))
            continue
        if t.pos not in VERBAL:
            continue
        h = v.head_of(t)
        inf_head = h is not None and h.has("VerbForm", "Inf") and t.dep == "aux"
        inf_kid = any(k.has("VerbForm", "Inf") and k.dep in ("xcomp", "ccomp") for k in v.kids(t.i))
        evs.append(Ev("lex", t.i, f"modal form {t.word}"))
        if inf_head or inf_kid:
            evs.append(Ev("dep", t.i, f"{t.word} + infinitive"))
    return evs


def verb_do_support(v: ItemView) -> list[Ev]:
    evs: list[Ev] = []
    if v.language != "en":
        return evs
    for t in v:
        if t.lw in F.EN_DO and t.dep == "aux":
            h = v.head_of(t)
            if h is not None and (h.xpos == "VB" or h.has("VerbForm", "Inf")):
                evs.append(Ev("dep", t.i, f"aux {t.word} + {h.word}"))
                evs.append(Ev("lex", t.i, f"do-form {t.word}"))
    return evs


def verb_copula(v: ItemView) -> list[Ev]:
    evs: list[Ev] = []
    forms = {"en": F.EN_BE, "es": F.ES_COPULA, "fr": F.FR_COPULA}[v.language]
    for t in v:
        if t.dep == "cop":
            evs.append(Ev("dep", t.i, f"cop {t.word}"))
            if t.lw in forms:
                evs.append(Ev("lex", t.i, f"copular form {t.word}"))
    return evs


def verb_passive(v: ItemView) -> list[Ev]:
    evs: list[Ev] = []
    for h in v:
        if not (h.has("VerbForm", "Part") or h.xpos == "VBN"):
            continue  # a passive predicate is a participle; "is red" with nsubjpass is noise
        if h.has("Voice", "Pass"):
            evs.append(Ev("morph", h.i, f"Voice=Pass {h.word}"))
        if v.kids(h.i, "auxpass", "nsubjpass"):
            evs.append(Ev("dep", h.i, f"passive dependents of {h.word}"))
    return evs


def verb_infinitive_clause(v: ItemView) -> list[Ev]:
    evs: list[Ev] = []
    for t in v:
        if t.pos in VERBAL and t.has("VerbForm", "Inf") and t.dep in (
            "xcomp", "ccomp", "advcl", "acl", "csubj",
        ):  # fmt: skip
            evs.append(Ev("morph", t.i, f"VerbForm=Inf {t.word}"))
            evs.append(Ev("dep", t.i, f"dep={t.dep}"))
            if t.xpos == "VB":
                evs.append(Ev("xpos", t.i, "VB"))
    return evs


def _progressive_head(v: ItemView, h: TokenView, be: frozenset[str]) -> bool:
    """Gerund governed by a be/estar auxiliary (dependency child or the word just before)."""
    if any(a.lw in be for a in v.kids(h.i, "aux")):
        return True
    return any(
        p is not None and p.lw in be and p.pos in VERBAL for p in (v.tok(h.i - 1), v.tok(h.i - 2))
    )


def verb_gerund(v: ItemView) -> list[Ev]:
    evs: list[Ev] = []
    be = F.EN_BE if v.language == "en" else F.ES_ESTAR
    for t in v:
        if not t.lw.endswith(F.GERUND_SUFFIX[v.language]):
            continue  # VerbForm=Ger on a word that is not an -ing/-ndo form is parser noise
        if _progressive_head(v, t, be):
            continue
        if t.has("VerbForm", "Ger"):
            evs.append(Ev("morph", t.i, f"VerbForm=Ger {t.word}"))
            if t.xpos == "VBG":
                evs.append(Ev("xpos", t.i, "VBG"))
    return evs


def agreement_third_person_s(v: ItemView) -> list[Ev]:
    evs: list[Ev] = []
    if v.language != "en":
        return evs
    for t in v:
        if t.xpos == "VBZ":
            evs.append(Ev("xpos", t.i, f"VBZ {t.word}"))
            if t.has("Tense", "Pres"):
                evs.append(Ev("morph", t.i, "Tense=Pres"))
    return evs


# ---------------------------------------------------------------------------- nominal


def noun_plural(v: ItemView) -> list[Ev]:
    evs: list[Ev] = []
    for t in v:
        if t.pos == "NOUN" and t.has("Number", "Plur"):
            evs.append(Ev("morph", t.i, f"Number=Plur {t.word}"))
            if t.xpos == "NNS":
                evs.append(Ev("xpos", t.i, "NNS"))
            if t.lw.endswith(("s", "x")):
                evs.append(Ev("lex", t.i, f"plural ending in {t.word}"))
    return evs


def agreement_gender_noun_phrase(v: ItemView) -> list[Ev]:
    evs: list[Ev] = []
    if v.language == "en":
        return evs
    for n in v:
        if n.pos == "NOUN" and n.has("Gender", "Masc", "Fem"):
            for k in v.kids(n.i, "det", "amod", "nmod:poss"):
                if k.pos in ("DET", "ADJ", "PRON", "NUM") and "Gender" in k.feats:
                    evs.append(Ev("morph", n.i, f"Gender on {k.word} + {n.word}"))
                    evs.append(Ev("dep", n.i, f"{k.dep} {k.word} -> {n.word}"))
        if n.pos == "ADJ" and n.has("Gender", "Masc", "Fem"):
            for k in v.kids(n.i, "nsubj", "nsubjpass"):
                if k.pos in ("NOUN", "PRON") and "Gender" in k.feats:
                    evs.append(Ev("morph", n.i, f"Gender on {k.word} + {n.word}"))
                    evs.append(Ev("dep", n.i, f"predicate adjective {n.word}"))
    return evs


def det_article(v: ItemView) -> list[Ev]:
    evs: list[Ev] = []
    forms = F.ARTICLES[v.language]
    for t in v:
        featured = t.pos == "DET" and (t.has("PronType", "Art") or t.has("Definite", "Def", "Ind"))
        if featured:
            evs.append(Ev("morph", t.i, f"article {t.word}"))
        if t.lw in forms and (t.pos == "DET" or t.dep == "det"):
            evs.append(Ev("lex", t.i, f"article form {t.word}"))
            if t.pos == "DET":
                evs.append(Ev("upos", t.i, "DET"))
        if (featured or t.lw in forms) and t.dep == "det":
            evs.append(Ev("dep", t.i, "det"))
    return evs


def det_possessive(v: ItemView) -> list[Ev]:
    evs: list[Ev] = []
    for t in v:
        if t.dep == "nmod:poss":
            evs.append(Ev("dep", t.i, f"nmod:poss {t.word}"))
        if t.has("Poss", "Yes") and t.pos in ("DET", "PRON"):
            evs.append(Ev("morph", t.i, f"Poss=Yes {t.word}"))
        if t.xpos in ("PRP$", "POS"):
            evs.append(Ev("xpos", t.i, f"{t.xpos} {t.word}"))
    return evs


def _fr_presentative(v: ItemView, t: TokenView) -> bool:
    prev, nxt = v.tok(t.i - 1), v.tok(t.i + 1)
    if prev is not None and prev.word == "-":
        return True
    return nxt is not None and nxt.lw in F.FR_COPULA


def det_demonstrative(v: ItemView) -> list[Ev]:
    evs: list[Ev] = []
    forms = {"en": F.EN_DEMONSTRATIVE, "es": F.ES_DEMONSTRATIVE, "fr": F.FR_DEMONSTRATIVE}[
        v.language
    ]
    for t in v:
        if t.pos not in ("DET", "PRON"):
            continue
        if v.language == "fr" and t.lw in ("ce", "c'") and _fr_presentative(v, t):
            continue  # c'est / est-ce: presentative, not a demonstrative to practise
        if t.has("PronType", "Dem"):
            # PronType=Dem on a word that is not a demonstrative (the French parser labels
            # un/une/des Dem) is parser noise and creates no tag
            if t.lw in forms:
                evs.append(Ev("morph", t.i, f"PronType=Dem {t.word}"))
                evs.append(Ev("lex", t.i, f"demonstrative form {t.word}"))
        elif t.lw in forms and t.lw not in ("c'", "ce", "that"):
            evs.append(Ev("lex", t.i, f"demonstrative form {t.word}"))
            if t.pos == "DET" and t.dep == "det":
                evs.append(Ev("dep", t.i, "det"))
    return evs


def pron_subject(v: ItemView) -> list[Ev]:
    evs: list[Ev] = []
    forms = F.SUBJECT_PRONOUNS[v.language]
    for t in v:
        if t.dep not in ("nsubj", "nsubjpass"):
            continue
        in_list = t.lw in forms
        featured = t.pos == "PRON" and (t.has("PronType", "Prs") or t.has("Case", "Nom"))
        if in_list or featured:
            evs.append(Ev("dep", t.i, f"{t.dep} {t.word}"))
            if t.pos == "PRON":
                evs.append(Ev("upos", t.i, "PRON"))
            if featured:
                evs.append(Ev("morph", t.i, "PronType=Prs/Case=Nom"))
            if in_list:
                evs.append(Ev("lex", t.i, f"subject pronoun {t.word}"))
    return evs


def pron_object(v: ItemView) -> list[Ev]:
    evs: list[Ev] = []
    for t in v:
        if t.pos != "PRON" or not (t.has("PronType", "Prs") or t.has("Case", "Acc", "Dat")):
            continue
        governed = t.dep.startswith("nmod") and any(
            k.dep == "case" and k.i < t.i for k in v.kids(t.i)
        )
        if t.dep in ("dobj", "iobj") or governed:
            evs.append(Ev("upos", t.i, "PRON"))
            evs.append(Ev("dep", t.i, f"{t.dep} {t.word}"))
    return evs


def pron_reflexive(v: ItemView) -> list[Ev]:
    evs: list[Ev] = []
    for t in v:
        if t.has("Reflex", "Yes"):
            evs.append(Ev("morph", t.i, f"Reflex=Yes {t.word}"))
            if t.pos == "PRON":
                evs.append(Ev("upos", t.i, "PRON"))
    return evs


# ---------------------------------------------------------------------------- questions, negation


def _wh_tokens(v: ItemView) -> list[TokenView]:
    out: list[TokenView] = []
    wh_lex = {"en": F.EN_WH, "es": F.ES_WH, "fr": F.FR_WH}[v.language]
    for t in v:
        if t.i > 4 or any(p.pos in VERBAL for p in v.tokens[: t.i - 1]):
            continue
        h = v.head_of(t)
        if h is not None and h.dep == "acl:relcl":
            continue
        # the form must be a known question word: PronType=Int or a WH tag on any other word
        # is parser noise ("assumes" tagged WP) and must not create a question tag
        lex = t.lw in wh_lex and (v.language != "fr" or t.pos in ("PRON", "ADV", "DET", "ADJ"))
        if lex:
            out.append(t)
    return out


def question_interrogative(v: ItemView) -> list[Ev]:
    evs: list[Ev] = []
    wh_lex_all = {"es": F.ES_WH, "fr": F.FR_WH}
    wh = _wh_tokens(v)
    for t in wh:
        if all(p.pos in ("ADP", "CONJ", "INTJ", "ADV") for p in v.tokens[: t.i - 1]):
            evs.append(Ev("dep", t.i, f"question word {t.word} at the left edge"))
        if t.has("PronType", "Int"):
            evs.append(Ev("morph", t.i, f"PronType=Int {t.word}"))
        if v.language == "en" and t.xpos in ("WP", "WRB", "WDT", "WP$"):
            evs.append(Ev("xpos", t.i, f"{t.xpos} {t.word}"))
        if v.language in ("es", "fr") and t.lw in wh_lex_all[v.language]:
            evs.append(Ev("lex", t.i, f"question word {t.word}"))
        if v.language == "en" and t.lw in F.EN_WH:
            evs.append(Ev("lex", t.i, f"question word {t.word}"))
    if v.language == "en":
        aux_forms = F.EN_BE | F.EN_HAVE | F.EN_DO | F.EN_MODAL | F.EN_FUTURE | F.EN_COND
        first_wh = min((t.i for t in wh), default=None)
        for t in v:
            if not (t.dep in ("aux", "auxpass", "cop") or t.xpos == "MD"):
                continue
            h = v.head_of(t) if t.dep != "ROOT" else None
            if h is None:
                continue
            subjects = v.kids(h.i, "nsubj", "nsubjpass")
            left_edge = t.i == 1 or (first_wh is not None and first_wh < t.i)
            if left_edge and any(s.i > t.i for s in subjects):
                evs.append(Ev("dep", t.i, f"{t.word} before subject"))
                if t.lw in aux_forms:
                    evs.append(Ev("lex", t.i, f"inverted auxiliary {t.word}"))
    if v.language == "fr":
        for t in v:
            if t.word == "-" and t.pos == "PUNCT":
                prev, nxt = v.tok(t.i - 1), v.tok(t.i + 1)
                if (
                    prev is not None
                    and nxt is not None
                    and prev.pos in ("VERB", "AUX", "ADJ")
                    and nxt.lw in F.FR_SUBJECT_CLITICS
                ):
                    evs.append(Ev("upos", t.i, "hyphen inversion"))
                    evs.append(Ev("lex", t.i, f"{prev.word}-{nxt.word}"))
    return evs


_NEG_UNAMBIG = {
    "en": F.EN_NEG,
    "es": frozenset({"nunca", "jamás", "nadie", "nada", "tampoco", "ningún", "ninguna", "ninguno"}),
    "fr": frozenset({"jamais", "rien", "aucun", "aucune", "guère"}),
}


def neg_negation(v: ItemView) -> list[Ev]:
    evs: list[Ev] = []
    forms = {"en": F.EN_NEG, "es": F.ES_NEG, "fr": F.FR_NEG}[v.language]
    for t in v:
        if t.dep == "neg":
            evs.append(Ev("dep", t.i, f"neg {t.word}"))
            if t.lw in forms:
                evs.append(Ev("lex", t.i, f"negation word {t.word}"))
        if t.has("PronType", "Neg"):
            evs.append(Ev("morph", t.i, f"PronType=Neg {t.word}"))
        if t.lw in _NEG_UNAMBIG[v.language] and t.dep != "neg":
            evs.append(Ev("lex", t.i, f"negation word {t.word}"))
    return evs


# ---------------------------------------------------------------------------- modifiers etc.


def adj_use(v: ItemView) -> list[Ev]:
    evs: list[Ev] = []
    for t in v:
        if t.pos == "ADJ" and not t.has("VerbForm", "Part") and t.dep in (
            "amod", "ROOT", "xcomp", "conj", "ccomp",
        ):  # fmt: skip
            evs.append(Ev("upos", t.i, f"ADJ {t.word}"))
            evs.append(Ev("dep", t.i, f"dep={t.dep}"))
            if t.xpos == "JJ":
                evs.append(Ev("xpos", t.i, "JJ"))
    return evs


def order_postnominal_adjective(v: ItemView) -> list[Ev]:
    evs: list[Ev] = []
    if v.language == "en":
        return evs
    for t in v:
        if t.pos == "ADJ" and t.dep == "amod":
            h = v.head_of(t)
            if h is not None and h.pos == "NOUN" and t.i > h.i:
                evs.append(Ev("upos", t.i, f"ADJ {t.word}"))
                evs.append(Ev("dep", t.i, f"amod after noun {h.word}"))
    return evs


def comparison_degree(v: ItemView) -> list[Ev]:
    evs: list[Ev] = []
    lang = v.language
    comparative_words = {
        "en": F.EN_COMPARATIVE_WORDS,
        "es": F.ES_COMPARATIVE_WORDS,
        "fr": frozenset(),
    }
    for t in v:
        if t.has("Degree", "Cmp", "Sup", "Abs"):
            evs.append(Ev("morph", t.i, f"Degree={t.feats['Degree']} {t.word}"))
            if t.xpos in ("JJR", "JJS", "RBR", "RBS"):
                evs.append(Ev("xpos", t.i, t.xpos))
            if t.lw in comparative_words[lang]:
                evs.append(Ev("lex", t.i, f"comparative word {t.word}"))
        elif lang == "en" and t.lw == "than":
            evs.append(Ev("lex", t.i, "than"))
        elif (
            lang == "fr"
            and t.lw in ("plus", "moins", "aussi", "autant")
            and t.dep != "neg"
            and any(p.lw in ("que", "qu'") for p in v.tokens[t.i :])
        ):
            evs.append(Ev("lex", t.i, f"{t.word} ... que"))
    return evs


def num_numeral(v: ItemView) -> list[Ev]:
    evs: list[Ev] = []
    for t in v:
        if t.pos == "NUM" or t.dep == "nummod":
            if t.pos == "NUM":
                evs.append(Ev("upos", t.i, f"NUM {t.word}"))
            if t.dep == "nummod":
                evs.append(Ev("dep", t.i, "nummod"))
            if t.has("NumType", "Card", "Ord", "Mult"):
                evs.append(Ev("morph", t.i, "NumType"))
    return evs


def prep_use(v: ItemView) -> list[Ev]:
    evs: list[Ev] = []
    for t in v:
        if t.pos == "ADP" and t.dep == "case":
            evs.append(Ev("upos", t.i, f"ADP {t.word}"))
            evs.append(Ev("dep", t.i, "case"))
            if t.xpos == "IN":
                evs.append(Ev("xpos", t.i, "IN"))
    return evs


def adv_modifier(v: ItemView) -> list[Ev]:
    evs: list[Ev] = []
    for t in v:
        if t.pos == "ADV" and t.dep == "advmod" and t.xpos != "WRB":
            evs.append(Ev("upos", t.i, f"ADV {t.word}"))
            evs.append(Ev("dep", t.i, "advmod"))
            if t.xpos in ("RB", "RBR", "RBS"):
                evs.append(Ev("xpos", t.i, t.xpos))
    return evs


def conj_coordination(v: ItemView) -> list[Ev]:
    evs: list[Ev] = []
    for t in v:
        if t.dep == "cc":
            evs.append(Ev("dep", t.i, f"cc {t.word}"))
            if t.pos == "CONJ":
                evs.append(Ev("upos", t.i, "CONJ"))
        elif t.dep == "conj":
            evs.append(Ev("dep", t.i, f"conj {t.word}"))
    return evs


def clause_subordinate(v: ItemView) -> list[Ev]:
    evs: list[Ev] = []
    forms = {"en": F.EN_SUBORDINATORS, "es": F.ES_SUBORDINATORS, "fr": F.FR_SUBORDINATORS}[
        v.language
    ]
    for t in v:
        if t.dep == "mark" and t.pos in ("SCONJ", "CONJ", "ADV", "PRON"):
            evs.append(Ev("dep", t.i, f"mark {t.word}"))
            if t.pos in ("SCONJ", "CONJ"):
                evs.append(Ev("upos", t.i, t.pos))
            if t.lw in forms:
                evs.append(Ev("lex", t.i, f"subordinator {t.word}"))
        elif t.dep in ("acl:relcl", "ccomp", "advcl", "csubj") and t.pos in VERBAL + ("ADJ",):
            evs.append(Ev("dep", t.i, f"{t.dep} {t.word}"))
    return evs


def exist_existential(v: ItemView) -> list[Ev]:
    evs: list[Ev] = []
    for t in v:
        if t.dep == "expl":
            # expl on it / c' / il is not an existential construction; only there / y count
            if (v.language == "en" and t.lw == "there") or (v.language == "fr" and t.lw == "y"):
                evs.append(Ev("dep", t.i, f"expl {t.word}"))
                evs.append(Ev("lex", t.i, f"existential {t.word}"))
        elif v.language == "es" and t.lw == "hay":
            evs.append(Ev("lex", t.i, "hay"))
    return evs


def discourse_interjection(v: ItemView) -> list[Ev]:
    evs: list[Ev] = []
    for t in v:
        if t.pos == "INTJ":
            evs.append(Ev("upos", t.i, f"INTJ {t.word}"))
        if t.dep == "discourse":
            evs.append(Ev("dep", t.i, f"discourse {t.word}"))
    return evs


def noun_proper(v: ItemView) -> list[Ev]:
    evs: list[Ev] = []
    for t in v:
        if t.pos == "PROPN" and t.lw not in F.FUNCTION_WORDS[v.language]:
            evs.append(Ev("upos", t.i, f"PROPN {t.word}"))
            if t.xpos in ("NNP", "NNPS"):
                evs.append(Ev("xpos", t.i, t.xpos))
    return evs


RULES: dict[str, Rule] = {
    "verb.present_simple": verb_present_simple,
    "verb.past_simple": verb_past_simple,
    "verb.past_imperfect": verb_past_imperfect,
    "verb.perfect": verb_perfect,
    "verb.progressive": verb_progressive,
    "verb.future": verb_future,
    "verb.conditional": verb_conditional,
    "verb.subjunctive": verb_subjunctive,
    "verb.imperative": verb_imperative,
    "verb.modal": verb_modal,
    "verb.do_support": verb_do_support,
    "verb.copula": verb_copula,
    "verb.passive": verb_passive,
    "verb.infinitive_clause": verb_infinitive_clause,
    "verb.gerund": verb_gerund,
    "agreement.third_person_s": agreement_third_person_s,
    "agreement.gender_noun_phrase": agreement_gender_noun_phrase,
    "noun.plural": noun_plural,
    "noun.proper": noun_proper,
    "det.article": det_article,
    "det.possessive": det_possessive,
    "det.demonstrative": det_demonstrative,
    "pron.subject": pron_subject,
    "pron.object": pron_object,
    "pron.reflexive": pron_reflexive,
    "question.interrogative": question_interrogative,
    "neg.negation": neg_negation,
    "adj.use": adj_use,
    "order.postnominal_adjective": order_postnominal_adjective,
    "comparison.degree": comparison_degree,
    "num.numeral": num_numeral,
    "prep.use": prep_use,
    "adv.modifier": adv_modifier,
    "conj.coordination": conj_coordination,
    "clause.subordinate": clause_subordinate,
    "exist.existential": exist_existential,
    "discourse.interjection": discourse_interjection,
}
