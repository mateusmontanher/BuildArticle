"""Candidate cross-language assessability protocol (es source subject -> en reference).

The frozen C0.6.4 taxonomy records linguistic presence in the Spanish prompt. Whether the
same subject is assessable in the English reference is a separate, subject-level question.
This module provides two PROPOSED, unvalidated instruments:

1. ``PRIORS`` — a per-subject correspondence prior derived only from the frozen taxonomy's
   equivalence status and documented limitations (no corpus data).
2. ``detect`` — deterministic detectors of the corresponding *English* construction in the
   reference, using surface form, UD POS, the provider's PTB tag (``fPOS``) and dependency
   relations. A detector firing means "a corresponding construction is present somewhere in
   the reference"; it does NOT establish token-to-token alignment with the source instance.

``correct_event_rule`` combines them into the candidate C_e rule for fully correct events.
Its output category ``CORRECT_SUPPORTED_CANDIDATE`` is not ``CORRECT_SUPPORTED``: the rule
must be validated against blinded semantic review in the G6.3 pilot before any use.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from enum import StrEnum

from buildarticle.data.c064.g6.evidence import Token

ASSESSABILITY_VERSION = "g6-assessability-protocol-v1-PROPOSED"


class Prior(StrEnum):
    PRESERVED_CANDIDATE = "PRESERVED_CANDIDATE"  # form-level construction usually kept in en
    PARTIAL_CANDIDATE = "PARTIAL_CANDIDATE"  # kept only sometimes / lossy mapping
    REQUIRES_SEMANTIC = "REQUIRES_SEMANTIC"  # no defensible deterministic detector
    NOT_PRESERVED = "NOT_PRESERVED"  # Spanish-only property; no English correspondent


PRIORS: dict[str, tuple[Prior, str]] = {
    "tense_aspect.present_simple": (Prior.PARTIAL_CANDIDATE, "es present often maps to en present, but also to progressive/future readings"),
    "tense_aspect.present_progressive": (Prior.PRESERVED_CANDIDATE, "estar+gerundio <-> be+V-ing"),
    "tense_aspect.past_simple": (Prior.PARTIAL_CANDIDATE, "indefinido <-> simple past, but en simple past also renders imperfecto"),
    "tense_aspect.past_imperfective": (Prior.PARTIAL_CANDIDATE, "imperfecto is usually rendered as simple past (distinction lost); assessable only with was/were+V-ing or used to"),
    "tense_aspect.present_perfect": (Prior.PRESERVED_CANDIDATE, "haber+participio <-> have+participle (variety differences documented)"),
    "tense_aspect.future_reference": (Prior.PARTIAL_CANDIDATE, "ir a / futuro <-> will / going to; es present-for-future may be rendered otherwise"),
    "modality_mood.modal_verbs": (Prior.PARTIAL_CANDIDATE, "poder/deber <-> can/must/should; tener que and conditional modals are asymmetric"),
    "modality_mood.imperative": (Prior.PRESERVED_CANDIDATE, "command function is preserved"),
    "modality_mood.conditional_hypothetical": (Prior.PARTIAL_CANDIDATE, "conditional form <-> would; podrías vs could asymmetry documented"),
    "modality_mood.subjunctive": (Prior.NOT_PRESERVED, "Spanish-only label; English reference has no corresponding category"),
    "verb_forms.person_number_agreement": (Prior.PARTIAL_CANDIDATE, "near-universal in es; overt in en only for -s, be, have"),
    "verb_forms.copula_selection": (Prior.NOT_PRESERVED, "ser/estar contrast collapses into be"),
    "noun_phrase.gender_number_agreement": (Prior.NOT_PRESERVED, "Spanish-only concord; en has no gender concord"),
    "noun_phrase.plural_formation": (Prior.PRESERVED_CANDIDATE, "plural nouns usually preserved (mass-noun exceptions)"),
    "noun_phrase.attributive_adjective": (Prior.PARTIAL_CANDIDATE, "presence usually preserved; placement difficulty not observable"),
    "noun_phrase.comparison_degree": (Prior.PRESERVED_CANDIDATE, "más/menos/-ísimo <-> -er/-est/more/most"),
    "determiners.articles": (Prior.PARTIAL_CANDIDATE, "es articles often absent in en (generic plurals, zero article)"),
    "determiners.possessives": (Prior.PRESERVED_CANDIDATE, "possessive determiners preserved"),
    "determiners.demonstratives": (Prior.PRESERVED_CANDIDATE, "three-way vs two-way, same label"),
    "determiners.quantity_expressions": (Prior.PRESERVED_CANDIDATE, "quantifiers preserved"),
    "pronouns.subject_pronouns": (Prior.PARTIAL_CANDIDATE, "en subject pronoun is obligatory; es overt pronoun is marked: presence differs"),
    "pronouns.object_pronouns": (Prior.PARTIAL_CANDIDATE, "clitic <-> object pronoun; leísmo/duplication asymmetric"),
    "pronouns.reflexive_constructions": (Prior.PARTIAL_CANDIDATE, "many pronominal verbs lose the reflexive in en (me llamo -> my name is)"),
    "pronouns.formal_informal_address": (Prior.NOT_PRESERVED, "tú/usted collapses into you"),
    "prepositions.place_time_direction": (Prior.PRESERVED_CANDIDATE, "spatial/temporal prepositions usually preserved (choice differs)"),
    "prepositions.verb_governed": (Prior.REQUIRES_SEMANTIC, "governed vs spatial preposition needs a lexical judgement"),
    "prepositions.preposition_article_contraction": (Prior.NOT_PRESERVED, "al/del contraction has no en counterpart"),
    "negation.sentential_negation": (Prior.PRESERVED_CANDIDATE, "no <-> not/n't"),
    "negation.negative_polarity_words": (Prior.PARTIAL_CANDIDATE, "nadie/nunca <-> nobody/anybody/never; double negation is es-only"),
    "questions.wh_questions": (Prior.PRESERVED_CANDIDATE, "interrogative word preserved"),
    "questions.yes_no_questions": (Prior.PARTIAL_CANDIDATE, "en inversion is overt; es marking weak without punctuation"),
    "clause_structure.connectors": (Prior.PARTIAL_CANDIDATE, "connectors mostly preserved; boundary with complementizers"),
    "clause_structure.relative_clauses": (Prior.PARTIAL_CANDIDATE, "en zero relatives lose the marker"),
    "clause_structure.infinitive_gerund_complements": (Prior.PARTIAL_CANDIDATE, "infinitive complements mostly preserved; periphrases excluded"),
    "clause_structure.existential_constructions": (Prior.PRESERVED_CANDIDATE, "hay <-> there is/are"),
    "clause_structure.passive_voice": (Prior.PARTIAL_CANDIDATE, "se-passive usually rendered active in en"),
    "lexical_phraseology.formulaic_expressions": (Prior.REQUIRES_SEMANTIC, "formula identity needs a lexical judgement"),
    "lexical_phraseology.numbers_dates_time": (Prior.PRESERVED_CANDIDATE, "numerals, dates and clock times preserved"),
}


@dataclass(frozen=True)
class RefToken:
    i: int
    low: str
    pos: str
    ptb: str
    rel: str
    head: int | None


def ref_tokens(tokens: Sequence[Token]) -> tuple[RefToken, ...]:
    """Normalize Phase I tokens; the PTB tag is read from the provider's ``fPOS=UPOS++PTB``."""
    out = []
    for t in tokens:
        raw = "|".join(v for _, v in t.morphology)
        feats = dict(p.split("=", 1) for p in raw.split("|") if "=" in p)
        ptb = feats.get("fPOS", "").split("++")[-1]
        out.append(RefToken(t.position, t.surface.lower(), t.pos or "", ptb, (t.relation or "").lower(), t.head))
    return tuple(out)


BE_PRESENT = {"am", "is", "are", "'m", "'re", "'s"}
BE_PAST = {"was", "were"}
HAVE = {"have", "has", "'ve"}
MODALS = {"can", "could", "may", "might", "must", "should", "ought"}
QUANT = {"some", "any", "many", "much", "few", "several", "all", "every", "each", "both", "enough", "lot", "lots", "plenty"}
NPI = {"nobody", "nothing", "never", "none", "nowhere", "neither", "nor", "noone", "anybody", "anything", "anyone", "anywhere", "ever"}
SUBJ_PRON = {"i", "you", "he", "she", "it", "we", "they"}
OBJ_PRON = {"me", "you", "him", "her", "it", "us", "them"}
POSS_PRON = {"mine", "yours", "his", "hers", "ours", "theirs"}
PLACE_TIME = {"in", "on", "at", "to", "from", "into", "onto", "under", "over", "behind", "near", "between", "through", "during", "before", "after", "since", "until", "till", "across", "around", "inside", "outside", "above", "below", "toward", "towards", "by", "next"}
SUBORD = {"because", "if", "when", "although", "though", "while", "since", "so", "but", "and", "or", "until", "unless", "whereas"}
CALENDAR = {"monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday", "january", "february", "march", "april", "may", "june", "july", "august", "september", "october", "november", "december", "o'clock", "noon", "midnight"}


def _deps(ts: tuple[RefToken, ...], head: int) -> list[RefToken]:
    return [t for t in ts if t.head == head]


def _aux_of(ts: tuple[RefToken, ...], forms: set[str], tags: set[str]) -> tuple[int, ...]:
    hits: list[int] = []
    for t in ts:
        if t.ptb in tags:
            aux = [d for d in _deps(ts, t.i) if d.rel in ("aux", "auxpass") and d.low in forms]
            if aux:
                hits.extend([*(a.i for a in aux), t.i])
    return tuple(sorted(set(hits)))


def _forms(ts: tuple[RefToken, ...], forms: set[str]) -> tuple[int, ...]:
    return tuple(t.i for t in ts if t.low in forms)


def _present_simple(ts: tuple[RefToken, ...]) -> tuple[int, ...]:
    return tuple(t.i for t in ts if t.ptb in ("VBZ", "VBP") and t.rel not in ("aux", "auxpass") and t.pos != "AUX")


def _past_simple(ts: tuple[RefToken, ...]) -> tuple[int, ...]:
    return tuple(t.i for t in ts if t.ptb == "VBD" and t.rel not in ("aux", "auxpass") and t.pos != "AUX")


def _past_imperfective(ts: tuple[RefToken, ...]) -> tuple[int, ...]:
    hits = list(_aux_of(ts, BE_PAST, {"VBG"}))
    for t in ts:
        if t.low == "used" and t.i + 1 < len(ts) and ts[t.i + 1].low == "to":
            hits.extend([t.i, t.i + 1])
    return tuple(sorted(set(hits)))


def _future(ts: tuple[RefToken, ...]) -> tuple[int, ...]:
    hits = [t.i for t in ts if t.low in ("will", "'ll", "shall") and t.rel == "aux"]
    for t in ts:
        if t.low == "going" and any(d.rel == "xcomp" for d in _deps(ts, t.i)):
            hits.append(t.i)
    return tuple(sorted(set(hits)))


def _imperative(ts: tuple[RefToken, ...]) -> tuple[int, ...]:
    hits = []
    for t in ts:
        if t.head is None and t.ptb == "VB":
            deps = _deps(ts, t.i)
            if not any(d.rel in ("nsubj", "nsubjpass", "aux", "mark") for d in deps):
                hits.append(t.i)
    return tuple(hits)


def _agreement(ts: tuple[RefToken, ...]) -> tuple[int, ...]:
    return tuple(t.i for t in ts if t.ptb == "VBZ" or t.low in BE_PRESENT | BE_PAST | {"has"})


def _comparison(ts: tuple[RefToken, ...]) -> tuple[int, ...]:
    return tuple(t.i for t in ts if t.ptb in ("JJR", "JJS", "RBR", "RBS") or t.low in ("more", "most", "less", "least", "than"))


def _demonstratives(ts: tuple[RefToken, ...]) -> tuple[int, ...]:
    return tuple(t.i for t in ts if t.low in ("this", "that", "these", "those") and t.ptb == "DT")


def _subject_pronouns(ts: tuple[RefToken, ...]) -> tuple[int, ...]:
    return tuple(t.i for t in ts if t.low in SUBJ_PRON and t.rel in ("nsubj", "nsubjpass"))


def _object_pronouns(ts: tuple[RefToken, ...]) -> tuple[int, ...]:
    return tuple(t.i for t in ts if t.low in OBJ_PRON and t.rel in ("dobj", "iobj"))


def _place_time(ts: tuple[RefToken, ...]) -> tuple[int, ...]:
    return tuple(t.i for t in ts if t.low in PLACE_TIME and t.rel == "case")


def _negation(ts: tuple[RefToken, ...]) -> tuple[int, ...]:
    return tuple(t.i for t in ts if t.rel == "neg" or t.low in ("not", "n't"))


def _npi(ts: tuple[RefToken, ...]) -> tuple[int, ...]:
    return tuple(t.i for t in ts if t.low in NPI or (t.low == "no" and t.ptb == "DT"))


def _wh(ts: tuple[RefToken, ...]) -> tuple[int, ...]:
    question = any(t.low == "?" for t in ts)
    return tuple(t.i for t in ts if t.ptb in ("WP", "WRB", "WDT", "WP$") and (t.i <= 1 or question) and t.rel not in ("mark",) and not _in_relcl(ts, t))


def _in_relcl(ts: tuple[RefToken, ...], t: RefToken) -> bool:
    return t.head is not None and ts[t.head].rel == "acl:relcl"


def _yes_no(ts: tuple[RefToken, ...]) -> tuple[int, ...]:
    if not ts or _wh(ts):
        return ()
    first = ts[0]
    inverted = first.pos in ("AUX", "VERB") and first.ptb in ("VBZ", "VBP", "VBD", "MD") and any(
        t.rel in ("nsubj", "nsubjpass") and t.i > 0 for t in ts
    )
    return (0,) if inverted and first.rel != "root" or (inverted and len(ts) > 1 and ts[1].rel.startswith("nsubj")) else ()


def _connectors(ts: tuple[RefToken, ...]) -> tuple[int, ...]:
    hits = []
    for t in ts:
        if t.rel == "cc" and t.head is not None:
            conj = [d for d in _deps(ts, t.head) if d.rel == "conj" and d.ptb.startswith("VB")]
            if ts[t.head].ptb.startswith("VB") and conj:
                hits.append(t.i)
        elif t.rel == "mark" and t.low in SUBORD:
            hits.append(t.i)
    return tuple(hits)


def _relative(ts: tuple[RefToken, ...]) -> tuple[int, ...]:
    hits = []
    for t in ts:
        if t.rel == "acl:relcl":
            hits.append(t.i)
            hits.extend(d.i for d in _deps(ts, t.i) if d.ptb in ("WDT", "WP", "WP$", "WRB"))
    return tuple(sorted(set(hits)))


def _complements(ts: tuple[RefToken, ...]) -> tuple[int, ...]:
    hits = []
    for t in ts:
        if t.rel == "xcomp" and t.ptb in ("VB", "VBG") and t.head is not None:
            if ts[t.head].low in ("going", "have", "has", "had", "got"):
                continue
            hits.append(t.i)
    return tuple(hits)


def _existential(ts: tuple[RefToken, ...]) -> tuple[int, ...]:
    return tuple(t.i for t in ts if t.rel == "expl" and t.low == "there")


def _passive(ts: tuple[RefToken, ...]) -> tuple[int, ...]:
    return tuple(t.i for t in ts if t.rel in ("auxpass", "nsubjpass"))


def _numbers(ts: tuple[RefToken, ...]) -> tuple[int, ...]:
    return tuple(t.i for t in ts if t.ptb == "CD" or t.low in CALENDAR)


DETECTORS: dict[str, Callable[[tuple[RefToken, ...]], tuple[int, ...]]] = {
    "tense_aspect.present_simple": _present_simple,
    "tense_aspect.present_progressive": lambda ts: _aux_of(ts, BE_PRESENT, {"VBG"}),
    "tense_aspect.past_simple": _past_simple,
    "tense_aspect.past_imperfective": _past_imperfective,
    "tense_aspect.present_perfect": lambda ts: _aux_of(ts, HAVE, {"VBN"}),
    "tense_aspect.future_reference": _future,
    "modality_mood.modal_verbs": lambda ts: tuple(t.i for t in ts if t.ptb == "MD" and t.low in MODALS),
    "modality_mood.imperative": _imperative,
    "modality_mood.conditional_hypothetical": lambda ts: tuple(t.i for t in ts if t.ptb == "MD" and t.low in ("would", "'d")),
    "verb_forms.person_number_agreement": _agreement,
    "noun_phrase.plural_formation": lambda ts: tuple(t.i for t in ts if t.ptb in ("NNS", "NNPS")),
    "noun_phrase.attributive_adjective": lambda ts: tuple(t.i for t in ts if t.rel == "amod" and t.pos == "ADJ"),
    "noun_phrase.comparison_degree": _comparison,
    "determiners.articles": lambda ts: tuple(t.i for t in ts if t.low in ("a", "an", "the") and t.rel == "det"),
    "determiners.possessives": lambda ts: tuple(t.i for t in ts if t.ptb == "PRP$" or (t.low in POSS_PRON and t.ptb != "PRP$" and t.rel != "nmod:poss")),
    "determiners.demonstratives": _demonstratives,
    "determiners.quantity_expressions": lambda ts: _forms(ts, QUANT),
    "pronouns.subject_pronouns": _subject_pronouns,
    "pronouns.object_pronouns": _object_pronouns,
    "pronouns.reflexive_constructions": lambda ts: tuple(t.i for t in ts if t.low.endswith(("self", "selves"))),
    "prepositions.place_time_direction": _place_time,
    "negation.sentential_negation": _negation,
    "negation.negative_polarity_words": _npi,
    "questions.wh_questions": _wh,
    "questions.yes_no_questions": _yes_no,
    "clause_structure.connectors": _connectors,
    "clause_structure.relative_clauses": _relative,
    "clause_structure.infinitive_gerund_complements": _complements,
    "clause_structure.existential_constructions": _existential,
    "clause_structure.passive_voice": _passive,
    "lexical_phraseology.numbers_dates_time": _numbers,
}


def detect(subject_id: str, tokens: Sequence[Token]) -> tuple[int, ...] | None:
    """Positions of the corresponding English construction, or None when no detector exists."""
    if subject_id not in PRIORS:
        raise ValueError(f"subject outside the frozen taxonomy: {subject_id}")
    detector = DETECTORS.get(subject_id)
    if detector is None or PRIORS[subject_id][0] in (Prior.NOT_PRESERVED, Prior.REQUIRES_SEMANTIC):
        return None
    return detector(ref_tokens(tokens))


class CorrectDecision(StrEnum):
    CORRECT_SUPPORTED_CANDIDATE = "CORRECT_SUPPORTED_CANDIDATE"  # pending pilot validation
    NOT_PRESERVED = "NOT_PRESERVED"
    NO_CONSTRUCTION_IN_REFERENCE = "NO_CONSTRUCTION_IN_REFERENCE"
    REQUIRES_SEMANTIC = "REQUIRES_SEMANTIC"
    CONSTRUCTION_HAS_ERROR = "CONSTRUCTION_HAS_ERROR"  # only possible in events with errors


@dataclass(frozen=True)
class SubjectAssessment:
    subject_id: str
    prior: Prior
    decision: CorrectDecision
    positions: tuple[int, ...]


def assess(subject_id: str, tokens: Sequence[Token], mask: Sequence[int]) -> SubjectAssessment:
    """Candidate deterministic correspondence decision for one subject of one pattern.

    For fully correct events (all-zero mask) this is the candidate C_e rule: the subject is a
    valid source-only candidate, its prior is not NOT_PRESERVED/REQUIRES_SEMANTIC, a
    corresponding English construction is detected, and every detected position is correct.
    PARTIAL_CANDIDATE priors still yield a candidate here but are reported separately because
    their correspondence is lossy and must be validated per subject in the pilot.
    """
    if len(mask) != len(tokens) or any(x not in (0, 1) for x in mask):
        raise ValueError("invalid mask")
    prior = PRIORS[subject_id][0] if subject_id in PRIORS else None
    if prior is None:
        raise ValueError(f"subject outside the frozen taxonomy: {subject_id}")
    if prior is Prior.NOT_PRESERVED:
        return SubjectAssessment(subject_id, prior, CorrectDecision.NOT_PRESERVED, ())
    positions = detect(subject_id, tokens)
    if positions is None:
        return SubjectAssessment(subject_id, prior, CorrectDecision.REQUIRES_SEMANTIC, ())
    if not positions:
        return SubjectAssessment(subject_id, prior, CorrectDecision.NO_CONSTRUCTION_IN_REFERENCE, ())
    if any(mask[p] for p in positions):
        return SubjectAssessment(subject_id, prior, CorrectDecision.CONSTRUCTION_HAS_ERROR, positions)
    return SubjectAssessment(subject_id, prior, CorrectDecision.CORRECT_SUPPORTED_CANDIDATE, positions)


class EventAssessability(StrEnum):
    ALL_SUBJECTS_CANDIDATE = "ALL_SUBJECTS_CANDIDATE"
    PARTIALLY_CANDIDATE = "PARTIALLY_CANDIDATE"
    SOURCE_ONLY_PROPERTIES_ONLY = "SOURCE_ONLY_PROPERTIES_ONLY"
    NO_DEFENSIBLE_SUBJECT = "NO_DEFENSIBLE_SUBJECT"
    NO_SOURCE_SUBJECTS = "NO_SOURCE_SUBJECTS"


def classify_event(assessments: Sequence[SubjectAssessment]) -> EventAssessability:
    if not assessments:
        return EventAssessability.NO_SOURCE_SUBJECTS
    decisions = [a.decision for a in assessments]
    candidates = sum(d is CorrectDecision.CORRECT_SUPPORTED_CANDIDATE for d in decisions)
    if candidates == len(decisions):
        return EventAssessability.ALL_SUBJECTS_CANDIDATE
    if candidates:
        return EventAssessability.PARTIALLY_CANDIDATE
    if all(d is CorrectDecision.NOT_PRESERVED for d in decisions):
        return EventAssessability.SOURCE_ONLY_PROPERTIES_ONLY
    return EventAssessability.NO_DEFENSIBLE_SUBJECT


def correspondence_prior_label(subject_id: str) -> str:
    prior, rationale = PRIORS[subject_id]
    return f"{prior.value}: {rationale}"
