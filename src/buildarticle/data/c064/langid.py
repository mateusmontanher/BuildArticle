"""Deterministic function-word language identification used ONLY to verify SLAM directions.

C0.6.4 / G0 must not infer a translation direction from a track name alone. This module scores a
short text against hand-written closed-class word lists for English, Spanish and French and
reports the language only when the evidence is unambiguous. It is an audit instrument, not a
production classifier: short texts ("Hello.") are honestly ``undetermined``.
"""

from __future__ import annotations

import re
from typing import Final

_WORD_RE: Final = re.compile(r"[^\W\d_]+", re.UNICODE)

LEXICONS: Final[dict[str, frozenset[str]]] = {
    "en": frozenset(
        ["the", "is", "are", "am", "was", "were", "i", "you", "he", "she", "we", "they", "my", "your", "his", "her", "our", "their", "this", "that", "these", "those", "not", "do", "does", "did", "have", "has", "what", "who", "where", "when", "how", "why", "with", "for", "from", "of", "to", "and", "or", "but", "can", "will", "would", "there", "here", "it", "its", "me", "him", "them", "us", "an", "be", "been", "which", "don", "isn", "doesn", "aren", "didn", "wasn", "weren", "won", "ll", "ve", "re", "some", "any", "many", "much", "very", "too", "also", "than", "then", "because", "while", "about", "into", "after", "before", "between", "today", "tomorrow", "yesterday", "please", "thanks"]
    ),
    "es": frozenset(
        ["el", "los", "las", "un", "una", "unos", "unas", "es", "son", "soy", "eres", "somos", "estoy", "está", "están", "estamos", "yo", "tú", "usted", "ustedes", "él", "ella", "nosotros", "ellos", "ellas", "mi", "mis", "tu", "tus", "su", "sus", "que", "qué", "quién", "quiénes", "dónde", "cuándo", "cómo", "cuánto", "cuántos", "por", "para", "con", "sin", "del", "al", "y", "o", "pero", "muy", "más", "también", "tengo", "tiene", "tienen", "hay", "lo", "se", "nuestro", "nuestra", "esta", "este", "estos", "estas", "eso", "esto", "porque", "entre", "después", "antes", "hoy", "mañana", "ayer", "gracias"]
    ),
    "fr": frozenset(
        ["le", "les", "un", "une", "des", "du", "est", "sont", "suis", "es", "sommes", "êtes", "je", "tu", "il", "elle", "nous", "vous", "ils", "elles", "mon", "ma", "mes", "ton", "ta", "tes", "sa", "ses", "notre", "votre", "leur", "leurs", "que", "qui", "quoi", "où", "quand", "comment", "pourquoi", "pour", "avec", "sans", "dans", "sur", "et", "ou", "mais", "très", "plus", "aussi", "ne", "pas", "j", "qu", "ai", "as", "avons", "avez", "ont", "ce", "cette", "ces", "c'est", "parce", "entre", "après", "avant", "aujourd", "hui", "demain", "hier", "merci", "beaucoup"]
    ),
}

LANGS: Final = ("en", "es", "fr")


def tokens(text: str) -> list[str]:
    return _WORD_RE.findall(text.lower())


def scores(text: str) -> dict[str, int]:
    words = tokens(text)
    return {lang: sum(1 for w in words if w in lex) for lang, lex in LEXICONS.items()}


def identify(text: str) -> tuple[str, bool]:
    """``(language or 'undetermined', confident)``.

    ``confident`` means at least two lexicon hits for the winner and none for the other two.
    """
    s = scores(text)
    ranked = sorted(s.items(), key=lambda kv: (-kv[1], kv[0]))
    (top, top_n), (_, second_n) = ranked[0], ranked[1]
    if top_n == 0 or top_n == second_n:
        return "undetermined", False
    confident = top_n >= 2 and second_n == 0 and ranked[2][1] == 0
    return top, confident
