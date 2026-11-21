"""Token and item views plus the closed-class word lists used by the rule-based annotator.

The word lists are *closed classes* (auxiliaries, modals, negation and subordinator words, a few
irregular verb forms). They are written by hand from standard grammar knowledge, they are not
learned from data and they never use labels. They are corroboration or a last-resort fallback;
UD features and dependency structure stay the primary evidence (see ``docs/taxonomy.md``).
"""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass, field

from buildarticle.data.taxonomy.models import ItemContent, Language

# ---------------------------------------------------------------------------- token views


@dataclass(frozen=True)
class TokenView:
    """1-based token with parsed morphology."""

    i: int
    word: str
    lw: str
    pos: str
    feats: dict[str, str]
    xpos: str
    dep: str
    head: int

    def has(self, key: str, *values: str) -> bool:
        """True if feature ``key`` equals (or, for comma bundles, contains) one of ``values``."""
        got = self.feats.get(key)
        if got is None:
            return False
        parts = got.split(",")
        return any(v in parts for v in values)


def parse_morph(morph: str) -> tuple[dict[str, str], str]:
    """Split ``Tense=Past|VerbForm=Fin|fPOS=VERB++VBD`` into (features, xpos)."""
    feats: dict[str, str] = {}
    xpos = ""
    for part in morph.split("|"):
        if "=" not in part:
            continue
        key, value = part.split("=", 1)
        if key == "fPOS":
            xpos = value.split("++", 1)[1] if "++" in value else ""
        else:
            feats[key] = value
    return feats, xpos


@dataclass
class ItemView:
    """Parsed item: tokens, dependency children and the language of the sentence."""

    item_key: str
    language: Language
    tokens: tuple[TokenView, ...]
    _kids: dict[int, list[TokenView]] = field(default_factory=dict, repr=False)

    @classmethod
    def from_content(cls, item: ItemContent) -> ItemView:
        toks = []
        for n, tok in enumerate(item.tokens, start=1):
            feats, xpos = parse_morph(tok.morph)
            toks.append(
                TokenView(
                    i=n,
                    word=tok.word,
                    lw=tok.word.lower(),
                    pos=tok.pos,
                    feats=feats,
                    xpos=xpos,
                    dep=tok.dep_label,
                    head=tok.dep_head,
                )
            )
        view = cls(item.item_key, item.language, tuple(toks))
        for t in toks:
            view._kids.setdefault(t.head, []).append(t)
        return view

    def tok(self, i: int) -> TokenView | None:
        return self.tokens[i - 1] if 1 <= i <= len(self.tokens) else None

    def head_of(self, t: TokenView) -> TokenView | None:
        return self.tok(t.head)

    def kids(self, i: int, *deps: str) -> list[TokenView]:
        found = self._kids.get(i, [])
        return [k for k in found if not deps or k.dep in deps]

    def __iter__(self) -> Iterator[TokenView]:
        return iter(self.tokens)


# ---------------------------------------------------------------------------- word lists

EN_BE = frozenset({"be", "am", "is", "are", "was", "were", "been", "being", "'m", "'s", "'re"})
EN_HAVE = frozenset({"have", "has", "had", "'ve", "having"})
EN_DO = frozenset({"do", "does", "did"})
EN_MODAL = frozenset({"can", "could", "may", "might", "must", "should", "cannot", "ca", "ought"})
EN_FUTURE = frozenset({"will", "'ll", "shall", "wo"})
EN_COND = frozenset({"would", "'d"})
EN_WH = frozenset({"what", "who", "whom", "whose", "which", "where", "when", "why", "how"})
EN_NEG = frozenset(
    {"not", "n't", "never", "nobody", "nothing", "nowhere", "neither", "nor", "cannot", "none"}
)
EN_DEMONSTRATIVE = frozenset({"this", "that", "these", "those"})
EN_SUBORDINATORS = frozenset(
    {"that", "because", "if", "when", "while", "although", "since", "unless", "before", "after",
     "until", "though", "whether"}
)  # fmt: skip
EN_COMPARATIVE_WORDS = frozenset({"more", "most", "less", "least", "than"})

ES_COPULA = frozenset(
    {"soy", "eres", "es", "somos", "sois", "son", "era", "eras", "éramos", "eran", "fui",
     "fuiste", "fue", "fuimos", "fueron", "seré", "serás", "será", "serán", "sería", "serían",
     "sea", "sean", "ser", "estoy", "estás", "está", "estamos", "están", "estaba", "estabas",
     "estábamos", "estaban", "estuve", "estuvo", "estuvieron", "estaré", "estará", "estarán",
     "esté", "estén", "estar"}
)  # fmt: skip
ES_ESTAR = frozenset(
    {"estoy", "estás", "está", "estamos", "estáis", "están", "estaba", "estabas", "estábamos",
     "estaban", "estuve", "estuvo", "estuvieron", "estaré", "estará", "estarán", "esté", "estén",
     "estar", "estando"}
)  # fmt: skip
ES_IR = frozenset(
    {"voy", "vas", "va", "vamos", "vais", "van", "iba", "ibas", "íbamos", "iban", "iré", "irá"}
)
ES_MODAL = frozenset(
    {"puedo", "puedes", "puede", "podemos", "podéis", "pueden", "podía", "podías", "podíamos",
     "podían", "pude", "pudo", "pudimos", "pudieron", "podré", "podrá", "podremos", "podrán",
     "podría", "podrías", "podríamos", "podrían", "pueda", "puedan", "debo", "debes", "debe",
     "debemos", "deben", "debía", "debían", "debería", "deberías", "deberíamos", "deberían",
     "poder", "deber"}
)  # fmt: skip
ES_NEG = frozenset(
    {"no", "nunca", "jamás", "nadie", "nada", "tampoco", "ningún", "ninguna", "ninguno", "ni"}
)
ES_DEMONSTRATIVE = frozenset(
    {"este", "esta", "esto", "estos", "estas", "ese", "esa", "eso", "esos", "esas", "aquel",
     "aquella", "aquello", "aquellos", "aquellas"}
)  # fmt: skip
ES_SUBORDINATORS = frozenset(
    {"que", "porque", "si", "cuando", "mientras", "aunque", "pues", "donde", "como"}
)
ES_WH = frozenset(
    {"qué", "quién", "quiénes", "cuál", "cuáles", "cómo", "dónde", "adónde", "cuándo", "cuánto",
     "cuánta", "cuántos", "cuántas"}
)  # fmt: skip
ES_COMPARATIVE_WORDS = frozenset(
    {"más", "menos", "tan", "tanto", "tantos", "tantas", "mejor", "peor"}
)

FR_COPULA = frozenset(
    {"suis", "es", "est", "sommes", "êtes", "sont", "étais", "était", "étions", "étiez",
     "étaient", "fus", "fut", "serai", "seras", "sera", "serons", "serez", "seront", "serais",
     "serait", "soit", "soient", "sois", "être"}
)  # fmt: skip
FR_ALLER = frozenset(
    {"vais", "vas", "va", "allons", "allez", "vont", "allais", "allait", "allaient", "irai",
     "ira"}
)  # fmt: skip
FR_MODAL = frozenset(
    {"peux", "peut", "pouvons", "pouvez", "peuvent", "pouvais", "pouvait", "pourrai", "pourra",
     "pourrais", "pourrait", "pourrions", "pourriez", "pourraient", "puis", "dois", "doit",
     "devons", "devez", "doivent", "devais", "devait", "devrai", "devra", "devrais", "devrait",
     "devrions", "devriez", "devraient", "faut", "fallait", "faudra", "faudrait", "pouvoir",
     "devoir"}
)  # fmt: skip
FR_NEG = frozenset(
    {"ne", "n'", "pas", "jamais", "rien", "personne", "aucun", "aucune", "plus", "guère"}
)
FR_DEMONSTRATIVE = frozenset(
    {"ce", "cet", "cette", "ces", "ceci", "cela", "ça", "celui", "celle", "ceux", "celles", "c'"}
)
FR_SUBORDINATORS = frozenset(
    {"que", "qu'", "parce", "quand", "si", "lorsque", "puisque", "comme", "pendant", "bien", "dès"}
)
FR_WH = frozenset(
    {"qui", "que", "quoi", "où", "quand", "comment", "pourquoi", "combien", "quel", "quelle",
     "quels", "quelles", "lequel", "laquelle", "lesquels", "lesquelles"}
)  # fmt: skip
FR_SUBJECT_CLITICS = frozenset(
    {"je", "j'", "tu", "il", "elle", "on", "nous", "vous", "ils", "elles"}
)

# Suffix patterns that independently corroborate (or contradict) a UD tense/mood feature for the
# regular, unambiguous cases only (future, imperfect, conditional).
ES_FUTURE_SUFFIX = ("ré", "rás", "rá", "remos", "réis", "rán")
ES_IMPERFECT_SUFFIX = (
    "aba",
    "abas",
    "ábamos",
    "abais",
    "aban",
    "ía",
    "ías",
    "íamos",
    "íais",
    "ían",
)
ES_IMPERFECT_IRREGULAR = frozenset(
    {"era", "eras", "éramos", "erais", "eran", "iba", "ibas", "íbamos"}
)
ES_COND_SUFFIX = ("ría", "rías", "ríamos", "ríais", "rían")
FR_FUTURE_SUFFIX = ("rai", "ras", "ra", "rons", "rez", "ront")
FR_IMPERFECT_SUFFIX = ("ais", "ait", "ions", "iez", "aient")
FR_COND_SUFFIX = ("rais", "rait", "rions", "riez", "raient")


def form_matches(
    lw: str, suffixes: tuple[str, ...], irregular: frozenset[str] = frozenset()
) -> bool:
    return lw in irregular or lw.endswith(suffixes)


EN_SUBJECT_PRONOUNS = frozenset({"i", "you", "he", "she", "it", "we", "they"})
ES_SUBJECT_PRONOUNS = frozenset(
    {"yo", "tú", "él", "ella", "usted", "nosotros", "nosotras", "vosotros", "ellos", "ellas",
     "ustedes"}
)  # fmt: skip
FR_SUBJECT_PRONOUNS = frozenset(
    {"je", "j'", "tu", "il", "elle", "on", "nous", "vous", "ils", "elles"}
)
ARTICLES = {
    "en": frozenset({"a", "an", "the"}),
    "es": frozenset({"el", "la", "los", "las", "un", "una", "unos", "unas", "al", "del"}),
    "fr": frozenset({"le", "la", "l'", "les", "un", "une", "des", "du", "au", "aux"}),
}
SUBJECT_PRONOUNS = {
    "en": EN_SUBJECT_PRONOUNS,
    "es": ES_SUBJECT_PRONOUNS,
    "fr": FR_SUBJECT_PRONOUNS,
}

FUNCTION_WORDS = {
    "en": EN_SUBJECT_PRONOUNS
    | ARTICLES["en"]
    | EN_MODAL
    | EN_BE
    | EN_HAVE
    | EN_DO
    | EN_WH
    | EN_DEMONSTRATIVE
    | EN_NEG
    | EN_FUTURE
    | EN_COND,
    "es": ES_SUBJECT_PRONOUNS
    | ARTICLES["es"]
    | ES_MODAL
    | ES_COPULA
    | ES_WH
    | ES_DEMONSTRATIVE
    | ES_NEG
    | frozenset({"sí", "tú", "mi", "tu", "su", "me", "te", "se", "lo", "le", "y", "o"}),
    "fr": FR_SUBJECT_PRONOUNS
    | ARTICLES["fr"]
    | FR_MODAL
    | FR_COPULA
    | FR_WH
    | FR_DEMONSTRATIVE
    | FR_NEG
    | frozenset({"non", "oui", "si", "ma", "mon", "ta", "ton", "sa", "son", "me", "te"}),
}
"""Closed-class forms a parser sometimes labels PROPN at the start of a sentence (capitalised)."""
GERUND_SUFFIX = {"en": ("ing",), "es": ("ndo",), "fr": ("ant",)}
