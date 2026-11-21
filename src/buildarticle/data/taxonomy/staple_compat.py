"""SLAM <-> STAPLE compatibility: English surface rules for STAPLE prompts (PROVISIONAL).

STAPLE en_pt gives English prompt *text* and accepted Portuguese translations: no UD annotation,
no student data. This module asks what can be said about those prompts with English surface rules
and a *lexicon* derived from the SLAM ``en_es`` English tokens (word -> dominant UD bundle).

Important limits, repeated in the report:

* The lexicon is a word list: it was built from the content of SLAM English sentences only
  (no student, exercise instance, outcome or time) and is NOT a join between the datasets.
* Surface tags are PROVISIONAL, heuristic and of UNKNOWN precision (no reviewed STAPLE sample
  exists). They are never written into the question bank.
* The task differs (English sentence to Portuguese translation versus SLAM sentence exercises)
  and the prompts differ in domain, length and punctuation (domain shift).
"""

from __future__ import annotations

import re
from collections import Counter, defaultdict
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass

from buildarticle.data.taxonomy import features as F
from buildarticle.data.taxonomy.features import parse_morph
from buildarticle.data.taxonomy.models import ItemContent, Taxonomy

LEXICON_MIN_COUNT = 3
LEXICON_MIN_SHARE = 0.60
SURFACE_CONFIDENCE_CAP = 0.60
"""Surface tags never exceed this support score (lexical evidence only)."""

_WORD = re.compile(r"[A-Za-zÀ-ÿ]+(?:'[A-Za-z]+)*|\d+(?:[.,]\d+)*|[?!.,;:]")

NUMBER_WORDS = frozenset(
    {"one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten", "eleven",
     "twelve", "thirteen", "fourteen", "fifteen", "sixteen", "seventeen", "eighteen", "nineteen",
     "twenty", "thirty", "forty", "fifty", "sixty", "seventy", "eighty", "ninety", "hundred",
     "thousand", "million", "first", "second", "third", "fourth", "fifth"}
)  # fmt: skip
EN_PREPOSITIONS = frozenset(
    {"in", "on", "at", "to", "from", "with", "for", "of", "by", "about", "into", "over", "under",
     "between", "through", "during", "before", "after", "without", "behind", "near", "across",
     "around", "against", "among", "toward", "towards", "until", "within", "inside", "outside"}
)  # fmt: skip
EN_OBJECT_PRONOUNS = frozenset({"me", "him", "us", "them"})
EN_POSSESSIVE = frozenset({"my", "your", "his", "its", "our", "their", "'s", "mine", "yours"})
EN_INTERJECTIONS = frozenset(
    {"hello", "hi", "hey", "thanks", "thank", "please", "yes", "oh", "well", "goodbye", "bye",
     "sorry", "wow", "ok", "okay"}
)  # fmt: skip
EN_COORD = frozenset({"and", "or", "but"})
_LEFT_EDGE_SUBJECTS = F.EN_SUBJECT_PRONOUNS | {
    "the",
    "a",
    "an",
    "my",
    "your",
    "this",
    "that",
    "there",
}


def tokenize_en(text: str) -> list[str]:
    """Lowercase PTB-like tokenisation close to the SLAM English tokens (n't, 'm, 's split)."""
    out: list[str] = []
    for raw in _WORD.findall(text.replace("’", "'")):
        lw = raw.lower()
        if lw == "cannot":
            out.append("cannot")
        elif lw.endswith("n't") and len(lw) > 3:
            stem = lw[:-3]
            out.extend(["ca" if stem == "can" else "wo" if stem == "won" else stem, "n't"])
        elif "'" in lw and lw[0] != "'":
            head, tail = lw.split("'", 1)
            out.extend([head, "'" + tail])
        else:
            out.append(lw)
    return out


@dataclass(frozen=True)
class LexEntry:
    pos: str
    xpos: str
    feats: dict[str, str]
    share: float
    count: int


class Lexicon:
    """word (lowercase) -> dominant UD bundle, from SLAM English token content only."""

    def __init__(self, entries: dict[str, LexEntry]) -> None:
        self._entries = entries

    @classmethod
    def build(cls, items: Iterable[ItemContent]) -> Lexicon:
        counts: dict[str, Counter[tuple[str, str]]] = defaultdict(Counter)
        for item in items:
            for tok in item.tokens:
                counts[tok.word.lower()][(tok.pos, tok.morph)] += 1
        entries: dict[str, LexEntry] = {}
        for word in sorted(counts):
            bundles = counts[word]
            total = sum(bundles.values())
            (pos, morph), n = sorted(bundles.items(), key=lambda kv: (-kv[1], kv[0]))[0]
            feats, xpos = parse_morph(morph)
            entries[word] = LexEntry(pos, xpos, feats, n / total, total)
        return cls(entries)

    def __len__(self) -> int:
        return len(self._entries)

    def __contains__(self, word: str) -> bool:
        return word in self._entries

    def lookup(self, word: str) -> LexEntry | None:
        """Entry if it is reliable (enough occurrences and a dominant bundle), else ``None``."""
        e = self._entries.get(word)
        if e is None or e.count < LEXICON_MIN_COUNT or e.share < LEXICON_MIN_SHARE:
            return None
        return e


@dataclass(frozen=True)
class SurfaceTok:
    word: str
    entry: LexEntry | None

    @property
    def xpos(self) -> str:
        return self.entry.xpos if self.entry else ""

    @property
    def pos(self) -> str:
        return self.entry.pos if self.entry else ""


SurfaceRule = Callable[[Sequence[SurfaceTok]], bool]


def _has(toks: Sequence[SurfaceTok], words: frozenset[str]) -> bool:
    return any(t.word in words for t in toks)


def _followed(toks: Sequence[SurfaceTok], aux: frozenset[str], xpos: tuple[str, ...]) -> bool:
    for i, t in enumerate(toks):
        if t.word in aux:
            for u in toks[i + 1 : i + 3]:
                if u.xpos in xpos:
                    return True
    return False


def _r_present(toks: Sequence[SurfaceTok]) -> bool:
    return any(
        t.xpos in ("VBZ", "VBP") and not _aux_context(toks, i) for i, t in enumerate(toks)
    ) or _has(toks, F.EN_DO - {"did"})


def _aux_context(toks: Sequence[SurfaceTok], i: int) -> bool:
    t = toks[i]
    if t.word not in F.EN_BE | F.EN_HAVE | F.EN_DO:
        return False
    return any(u.xpos in ("VBG", "VBN", "VB") for u in toks[i + 1 : i + 3])


def _r_past(toks: Sequence[SurfaceTok]) -> bool:
    return any(t.xpos == "VBD" and not _aux_context(toks, i) for i, t in enumerate(toks)) or _has(
        toks, frozenset({"did"})
    )


def _r_question(toks: Sequence[SurfaceTok]) -> bool:
    words = [t.word for t in toks]
    if "?" in words:
        return True
    if words and words[0] in F.EN_WH:
        return True
    aux = F.EN_BE | F.EN_HAVE | F.EN_DO | F.EN_MODAL | F.EN_FUTURE | F.EN_COND
    return len(words) > 1 and words[0] in aux and words[1] in _LEFT_EDGE_SUBJECTS


def _r_imperative(toks: Sequence[SurfaceTok]) -> bool:
    if not toks or toks[0].word in F.EN_WH | F.EN_SUBJECT_PRONOUNS:
        return False
    return toks[0].xpos == "VB" and toks[0].word not in F.EN_BE | F.EN_HAVE | F.EN_DO


def _r_infinitive(toks: Sequence[SurfaceTok]) -> bool:
    for i, t in enumerate(toks[:-1]):
        if t.word == "to" and i > 0 and toks[i + 1].xpos == "VB":
            prev = toks[i - 1]
            if prev.xpos.startswith("VB") or prev.word in ("want", "need", "like", "love", "have"):
                return True
    return False


def _r_comparison(toks: Sequence[SurfaceTok]) -> bool:
    return any(t.xpos in ("JJR", "JJS", "RBR", "RBS") for t in toks) or _has(
        toks, frozenset({"more", "most", "less", "least", "than"})
    )


def _r_numeral(toks: Sequence[SurfaceTok]) -> bool:
    return any(t.word in NUMBER_WORDS or t.word[:1].isdigit() or t.pos == "NUM" for t in toks)


def _r_existential(toks: Sequence[SurfaceTok]) -> bool:
    return len(toks) > 1 and toks[0].word == "there" and toks[1].word in F.EN_BE


SURFACE_RULES: dict[str, SurfaceRule] = {
    "verb.present_simple": _r_present,
    "verb.past_simple": _r_past,
    "verb.perfect": lambda t: _followed(t, F.EN_HAVE, ("VBN",)),
    "verb.progressive": lambda t: _followed(t, F.EN_BE, ("VBG",)),
    "verb.future": lambda t: (
        _has(t, F.EN_FUTURE)
        or any(
            x.word == "going" and i + 2 < len(t) and t[i + 1].word == "to" and t[i + 2].xpos == "VB"
            for i, x in enumerate(t)
        )
    ),
    "verb.modal": lambda t: _has(t, F.EN_MODAL),
    "verb.do_support": lambda t: any(
        x.word in F.EN_DO
        and any(u.xpos == "VB" or u.word in ("not", "n't") for u in t[i + 1 : i + 3])
        for i, x in enumerate(t)
    ),
    "verb.copula": lambda t: any(
        x.word in F.EN_BE and not any(u.xpos in ("VBG", "VBN") for u in t[i + 1 : i + 3])
        for i, x in enumerate(t)
    ),
    "verb.passive": lambda t: _followed(t, F.EN_BE, ("VBN",)),
    "verb.imperative": _r_imperative,
    "verb.infinitive_clause": _r_infinitive,
    "verb.gerund": lambda t: any(
        x.xpos == "VBG" and not any(u.word in F.EN_BE for u in t[max(0, i - 2) : i])
        for i, x in enumerate(t)
    ),
    "agreement.third_person_s": lambda t: any(x.xpos == "VBZ" for x in t),
    "noun.plural": lambda t: any(x.xpos == "NNS" for x in t),
    "noun.proper": lambda t: any(x.xpos in ("NNP", "NNPS") for x in t[1:]),
    "det.article": lambda t: _has(t, frozenset({"a", "an", "the"})),
    "det.possessive": lambda t: _has(t, EN_POSSESSIVE),
    "det.demonstrative": lambda t: _has(t, F.EN_DEMONSTRATIVE),
    "pron.subject": lambda t: _has(t, F.EN_SUBJECT_PRONOUNS),
    "pron.object": lambda t: _has(t, EN_OBJECT_PRONOUNS),
    "question.interrogative": _r_question,
    "neg.negation": lambda t: _has(t, F.EN_NEG | {"no"}),
    "adj.use": lambda t: any(x.xpos == "JJ" for x in t),
    "adv.modifier": lambda t: any(x.xpos == "RB" and x.word not in F.EN_NEG | {"not"} for x in t),
    "comparison.degree": _r_comparison,
    "num.numeral": _r_numeral,
    "prep.use": lambda t: _has(t, EN_PREPOSITIONS),
    "conj.coordination": lambda t: _has(t, EN_COORD),
    "clause.subordinate": lambda t: _has(t, F.EN_SUBORDINATORS - {"after", "before", "until"}),
    "exist.existential": _r_existential,
    "discourse.interjection": lambda t: _has(t, EN_INTERJECTIONS),
}


@dataclass(frozen=True)
class SurfaceAnnotation:
    prompt_tokens: int
    known_tokens: int
    subjects: tuple[str, ...]


def surface_annotate(prompt: str, lexicon: Lexicon, taxonomy: Taxonomy) -> SurfaceAnnotation:
    words = [w for w in tokenize_en(prompt)]
    toks = [SurfaceTok(w, lexicon.lookup(w)) for w in words]
    allowed = {s.id for s in taxonomy.subjects_for("en")}
    found = tuple(
        sorted(sid for sid, rule in SURFACE_RULES.items() if sid in allowed and rule(toks))
    )
    known = sum(1 for t in toks if t.entry is not None)
    return SurfaceAnnotation(len(toks), known, found)
