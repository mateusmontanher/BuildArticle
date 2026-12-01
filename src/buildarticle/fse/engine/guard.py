"""Leak guard for FSE requests and public artefacts (T2.1, T2.4).

A request sent to a rendering subagent may contain the exercise content, the qualitative mastery
descriptor and the steering label ``intended_outcome`` of the current lesson. It must not contain
private state (numeric or keyed), the outcome seed, the trajectory identifier, observed or future
outcomes, exercise identifiers of other lessons, or any predictor-only feature. The check combines
the frozen ``assert_public_safe`` (simulator-private markers, state objects) with FSE structural
checks: forbidden key names, no floats, exact exercise rows, and forbidden identifier values.
"""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from typing import Any, Final

from buildarticle.fse import contracts as fse
from buildarticle.fse.engine.errors import FseIntegrityError
from buildarticle.longitudinal.simulator.state import assert_public_safe

FORBIDDEN_TEXT_TOKENS: Final[tuple[str, ...]] = (
    '"half_life_days"',
    '"floor"',
    '"last_day"',
    '"p_correct"',
    '"recall_target"',
    '"item_recall"',
    '"last_lesson_trace"',
    '"profile_fingerprint"',
    '"attribution_version"',
    '"day_completed"',
    '"intended_correct"',
    '"outcome_status"',
    '"observed_y"',
    '"observed_status"',
    '"snapshot_id"',
    '"ordered_subject_ids"',
    '"risk_by_subject"',
    '"raw_scores"',
    '"rank_position"',
    "SIMULATOR_PRIVATE",
    "lp-simulator-state",
)
ALLOWED_EXERCISE_KEYS: Final = frozenset(
    {
        "position",
        "exercise_id",
        "english_prompt",
        "reference_translation",
        "focus",
        "mastery",
        "intended_outcome",
    }
)
ALLOWED_INTENDED: Final = frozenset({"CORRECT", "ERROR"})
_EXERCISE_BLOCK_START: Final = "EXERCISES (JSON)\n"
_EXERCISE_BLOCK_END: Final = "\n\nNow write the JSON object"


def _has_float(value: object) -> bool:
    if isinstance(value, float):
        return True
    if isinstance(value, Mapping):
        return any(_has_float(v) for v in value.values())
    if isinstance(value, list | tuple):
        return any(_has_float(v) for v in value)
    return False


def _exercise_rows(lesson_instruction: str) -> list[dict[str, Any]]:
    start = lesson_instruction.find(_EXERCISE_BLOCK_START)
    end = lesson_instruction.find(_EXERCISE_BLOCK_END)
    if start < 0 or end < 0 or end < start:
        raise FseIntegrityError("lesson instruction has no exercise block")
    rows = json.loads(lesson_instruction[start + len(_EXERCISE_BLOCK_START) : end])
    if not isinstance(rows, list) or not all(isinstance(r, dict) for r in rows):
        raise FseIntegrityError("exercise block is not a list of objects")
    return rows


def assert_blinded_request(
    document: Mapping[str, Any], *, forbidden_values: Sequence[str] = ()
) -> None:
    """Raise ``FseIntegrityError`` (or the frozen ``PrivateStateLeak``) on any leak."""
    # The response path names the trajectory directory by design (the file protocol needs it,
    # as in LP2). Content checks therefore skip that one path field.
    checked = {key: value for key, value in document.items() if key != "response_path"}
    assert_public_safe(checked)
    if _has_float(checked):
        raise FseIntegrityError("request contains a numeric (float) value")
    text = fse.canonical_json(checked)
    for token in FORBIDDEN_TEXT_TOKENS:
        if token in text:
            raise FseIntegrityError(f"request contains forbidden field {token}")
    for value in forbidden_values:
        if value and value in text:
            raise FseIntegrityError("request contains a forbidden identifier or seed")
    expected = document["expected"]
    rows = _exercise_rows(str(document["lesson_instruction"]))
    if [(r["position"], r["exercise_id"]) for r in rows] != [
        (e["position"], e["exercise_id"]) for e in expected
    ]:
        raise FseIntegrityError("exercise block differs from the expected slots")
    for row in rows:
        if set(row) != ALLOWED_EXERCISE_KEYS:
            raise FseIntegrityError(f"exercise row keys {sorted(row)} are not allowed")
        if row["intended_outcome"] not in ALLOWED_INTENDED:
            raise FseIntegrityError("intended_outcome must be CORRECT or ERROR")
    for entry in expected:
        if set(entry) != {"position", "exercise_id", "intended_outcome"}:
            raise FseIntegrityError("expected entry keys are not allowed")
