"""Explicit label conventions for the STAPLE demonstrator (never mixed silently).

* UI convention: ``correct = 1`` (catalogue match), ``0`` otherwise.
* P-training convention (historical specification): ``Y_error = 1`` for an error, ``0`` for correct.
* A response absent from the accepted list is ``not_in_known_set``: a catalogue nonmatch, NOT a
  proof that the sentence is objectively wrong. No generative linguistic evaluation is attempted.

Subject labels belong to the canonical exercise; accepted translations only feed this validator.
"""

from collections.abc import Iterable
from typing import Literal

from buildarticle.data.identity.canonicalization import normalize

MatchStatus = Literal["accepted", "not_in_known_set"]


def y_error_from_ui_correct(correct: int) -> int:
    """Convert the UI flag (1 = correct) to the P convention (1 = error)."""
    if correct not in (0, 1):
        raise ValueError("correct must be 0 or 1")
    return 1 - correct


def ui_correct_from_y_error(y_error: int) -> int:
    if y_error not in (0, 1):
        raise ValueError("y_error must be 0 or 1")
    return 1 - y_error


def check_response(response: str, accepted: Iterable[str]) -> dict[str, object]:
    """Binary catalogue match after the C0 whitespace/Unicode normalisation (case-insensitive)."""
    key = normalize(response).casefold()
    known = {normalize(a).casefold() for a in accepted}
    matched = key in known
    correct = int(matched)
    status: MatchStatus = "accepted" if matched else "not_in_known_set"
    return {
        "match_status": status,
        "ui_correct": correct,
        "y_error": y_error_from_ui_correct(correct),
        "note": "nonmatch = not in the known accepted set, not an objectively incorrect sentence",
    }
