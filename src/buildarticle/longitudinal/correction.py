"""Frozen accepted-answer correction contract of the longitudinal pilot (W1).

No executable STAPLE answer-matching rule exists in the repository. The only prior statements are
``docs/data-sources.md`` section 4 ("alternatives are lower case with punctuation kept; matching
must be case-normalised") and the G1 prompt normalizer (NFC + ASCII layout whitespace, no case or
punctuation folding), which identifies prompts and is not a grading rule. ``lp-correction-v1``
extends them conservatively (PROPOSED, pending researcher confirmation):

Normalization (applied identically to the response and to every accepted answer):

1. Unicode NFC; typographic apostrophes/quotes become ASCII (``’ ‘ ʼ`` -> ``'``,
   ``“ ” „`` -> ``"``).
2. Unicode case folding (``str.casefold``).
3. Every run of Unicode whitespace becomes one space; leading/trailing spaces are removed.
4. Terminal punctuation (``. ! ? … ; : ,``) and surrounding spaces are stripped from the end,
   repeatedly. Internal punctuation, hyphens (``dá-me``), apostrophes and diacritics are kept.

Decision order:

* empty after normalization -> ``NOT_ASSESSABLE`` (``EMPTY``);
* exact match against the normalized accepted set -> ``CORRECT`` (``EXACT_NORMALIZED``);
  ``matched_answer`` is the first accepted answer (file order = descending weight) that matches;
* control characters / U+FFFD -> ``NOT_ASSESSABLE`` (``MALFORMED``);
* no letter and no digit (punctuation only) -> ``NOT_ASSESSABLE`` (``NO_CONTENT``);
* any letter outside the Latin script -> ``NOT_ASSESSABLE`` (``NON_LATIN_SCRIPT``);
* simulator meta-refusal / no-response markers -> ``NOT_ASSESSABLE`` (``SIMULATOR_REFUSAL``);
* a learner give-up ("não sei", "I don't know", "pular") -> ``INCORRECT`` (``GIVE_UP``) by
  default (a skipped exercise is an unsolved exercise); the alternative policy maps it to
  ``NOT_ASSESSABLE`` and changes the version string;
* anything else -> ``INCORRECT`` (``NO_MATCH``), annotated ``NO_MATCH_DIACRITICS_ONLY`` or
  ``NO_MATCH_PUNCTUATION_ONLY`` when the response would match after removing diacritics or
  internal punctuation (diagnostic only; the outcome stays ``INCORRECT``).
"""

from __future__ import annotations

import re
import unicodedata
from typing import Literal

from buildarticle.longitudinal.contracts import CorrectionResult, ExerciseItem, OutcomeStatus

CORRECTION_VERSION = "lp-correction-v1"
GiveUpPolicy = Literal["INCORRECT", "NOT_ASSESSABLE"]

_QUOTES = str.maketrans({"’": "'", "‘": "'", "ʼ": "'", "“": '"', "”": '"', "„": '"'})
_WHITESPACE = re.compile(r"\s+")
_TERMINAL = re.compile(r"[\s.!?…;:,]+$")
_INTERNAL_PUNCT = re.compile(r"[^\w\s]")

SIMULATOR_REFUSAL_MARKERS: tuple[str, ...] = (
    "as an ai",
    "as a language model",
    "i cannot comply",
    "i can't assist",
    "i cannot assist",
    "como um modelo de linguagem",
    "como uma ia",
    "como uma inteligência artificial",
    "[no_response]",
    "<no_response>",
    "[refusal]",
    "<refusal>",
)
"""Casefolded substrings that mark a simulator artefact rather than a learner answer."""

GIVE_UP_RESPONSES: frozenset[str] = frozenset(
    {
        "não sei",
        "nao sei",
        "eu não sei",
        "eu nao sei",
        "i don't know",
        "i dont know",
        "não entendi",
        "nao entendi",
        "pular",
        "skip",
    }
)
"""Whole normalized responses treated as an explicit learner give-up. Punctuation-only
responses ("?", "...") normalize to empty or to no content and are ``NOT_ASSESSABLE``."""


def normalize_answer(text: str) -> str:
    folded = unicodedata.normalize("NFC", text).translate(_QUOTES).casefold()
    collapsed = _WHITESPACE.sub(" ", folded).strip()
    return _TERMINAL.sub("", collapsed)


def _without_diacritics(text: str) -> str:
    decomposed = unicodedata.normalize("NFD", text)
    return unicodedata.normalize(
        "NFC", "".join(c for c in decomposed if not unicodedata.combining(c))
    )


def _without_punctuation(text: str) -> str:
    return _WHITESPACE.sub(" ", _INTERNAL_PUNCT.sub(" ", text)).strip()


def _is_malformed(text: str) -> bool:
    return "�" in text or any(
        unicodedata.category(c) in {"Cc", "Cf", "Cs", "Co", "Cn"} and not c.isspace() for c in text
    )


def _non_latin_letter(text: str) -> bool:
    return any(c.isalpha() and "LATIN" not in unicodedata.name(c, "") for c in text)


class AcceptedAnswerCorrector:
    """``contracts.Corrector`` implementing ``lp-correction-v1``."""

    def __init__(self, *, give_up_policy: GiveUpPolicy = "INCORRECT") -> None:
        if give_up_policy not in ("INCORRECT", "NOT_ASSESSABLE"):
            raise ValueError("unknown give-up policy")
        self.give_up_policy: GiveUpPolicy = give_up_policy
        self.version = (
            CORRECTION_VERSION
            if give_up_policy == "INCORRECT"
            else f"{CORRECTION_VERSION}+giveup-not-assessable"
        )
        self._cache: dict[str, dict[str, str]] = {}

    def _accepted(self, item: ExerciseItem) -> dict[str, str]:
        cached = self._cache.get(item.exercise_id)
        if cached is None:
            cached = {}
            for answer in item.accepted_answers:
                cached.setdefault(normalize_answer(answer), answer)
            self._cache[item.exercise_id] = cached
        return cached

    def _result(
        self,
        item: ExerciseItem,
        response: str,
        status: OutcomeStatus,
        rule: str,
        matched: str | None = None,
    ) -> CorrectionResult:
        return CorrectionResult(
            exercise_id=item.exercise_id,
            response_text=response,
            outcome_status=status,
            matched_answer=matched,
            rule=rule,
            correction_version=self.version,
        )

    def correct(self, item: ExerciseItem, response_text: str) -> CorrectionResult:
        normalized = normalize_answer(response_text)
        if not normalized:
            return self._result(item, response_text, "NOT_ASSESSABLE", "EMPTY")
        accepted = self._accepted(item)
        if normalized in accepted:
            return self._result(
                item, response_text, "CORRECT", "EXACT_NORMALIZED", accepted[normalized]
            )
        if _is_malformed(response_text):
            return self._result(item, response_text, "NOT_ASSESSABLE", "MALFORMED")
        if normalized in GIVE_UP_RESPONSES:
            return self._result(item, response_text, self.give_up_policy, "GIVE_UP")
        if not any(c.isalnum() for c in normalized):
            return self._result(item, response_text, "NOT_ASSESSABLE", "NO_CONTENT")
        if _non_latin_letter(normalized):
            return self._result(item, response_text, "NOT_ASSESSABLE", "NON_LATIN_SCRIPT")
        if any(marker in normalized for marker in SIMULATOR_REFUSAL_MARKERS):
            return self._result(item, response_text, "NOT_ASSESSABLE", "SIMULATOR_REFUSAL")
        rule = "NO_MATCH"
        bare = _without_diacritics(normalized)
        if any(_without_diacritics(a) == bare for a in accepted):
            rule = "NO_MATCH_DIACRITICS_ONLY"
        else:
            unpunctuated = _without_punctuation(normalized)
            if any(_without_punctuation(a) == unpunctuated for a in accepted):
                rule = "NO_MATCH_PUNCTUATION_ONLY"
        return self._result(item, response_text, "INCORRECT", rule)
