"""FSE history payload ``fse-history-calendar-v2-legend`` (task B1.1).

One serialization shared by the two paid competitors (Jev and DeepSeek). It keeps the calendar-v2
structure of ``buildarticle.longitudinal.contracts.serialize_history_calendar_v2`` and adds an
explicit ``legend`` block (decision D-15): the outcome encoding 0 = CORRECT, 1 = INCORRECT,
null = NOT_ASSESSABLE, the target-only scope, and the meaning of ``elapsed_day`` and
``timestamp_seconds``. The legacy serializer is a reference only; its legend-less output is never
the FSE payload.

Inputs are the frozen ``HistorySnapshot`` and ``HistoricalEvent`` types, imported read-only. In FSE
inputs ``HistoricalEvent.day`` is the 1-based lesson index k, and ``HistorySnapshot.as_of_day``
is the index of the lesson to predict. The history is either a full prefix or an explicitly selected
contiguous suffix of that prefix.

Excluded on purpose: trajectory, event and lesson identifiers, the student alias, exercise
identifiers and texts, the snapshot id, simulator or profile state, and any competitor output.
"""

from __future__ import annotations

import hashlib
import json
import math
import re
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Final

from buildarticle.fse.contracts import DAY_S, canonical_json
from buildarticle.longitudinal.contracts import HistoricalEvent, HistorySnapshot

PAYLOAD_FORMAT: Final = "fse-history-calendar-v2-legend"
SUBJECT_CODE_PREFIX: Final = "S"
MAX_ELIGIBLE_SUBJECTS: Final = 99

OUTCOME_ENCODING: Final[Mapping[str, str]] = {
    "0": "CORRECT",
    "1": "INCORRECT",
    "null": "NOT_ASSESSABLE",
}

LEGEND: Final[Mapping[str, Any]] = {
    "format_note": (
        "Causal history of one learner's completed lessons, oldest first; earlier lessons may be "
        "omitted. Outcomes are target-only. Every field is explained in this legend."
    ),
    "lessons": "Completed lessons in chronological order, one entry per lesson.",
    "lesson_index": (
        "1-based position of the completed lesson in this learner's sequence of lessons. It is an "
        "ordinal index, not a calendar day."
    ),
    "elapsed_day": (
        "Calendar day of the lesson, counted from day 1 (the first day of the trajectory): "
        "elapsed_day = floor(timestamp_seconds / 86400) + 1. Days without a lesson are skipped, so "
        "elapsed_day can grow by more than 1 between consecutive lessons."
    ),
    "events": "Exercise attempts of the lesson, in chronological order.",
    "timestamp_seconds": (
        "Start time of the exercise attempt: integer seconds since the start of day 1 (00:00)."
    ),
    "target": "Code of the exercise's target subject. Decode it with subject_codes.",
    "outcome": (
        "Outcome of the TARGET subject only: 0 = CORRECT, 1 = INCORRECT (an error), "
        "null = NOT_ASSESSABLE (neither an error nor a correct answer)."
    ),
    "outcome_encoding": {"0": "CORRECT", "1": "INCORRECT", "null": "NOT_ASSESSABLE"},
    "outcome_scope": (
        "Target-only. The outcome applies only to 'target'. The secondary tags carry no outcome of "
        "their own and are metadata."
    ),
    "duration_seconds": (
        "SIMULATED response duration of the attempt, in seconds. It is not a physical measurement."
    ),
    "secondary_tags": (
        "Codes of other subjects tagged on the exercise, excluding the target. Decode S codes with "
        "subject_codes and X codes with secondary_tag_codes. Metadata only; these do not add targets."  # noqa: E501
    ),
    "secondary_tag_codes": "Mapping of X codes to secondary tag ids outside the eligible prediction subjects.",  # noqa: E501
    "subject_codes": (
        "Mapping from each short code (S01, S02, ...) to its canonical subject id. Every eligible "
        "subject has a code, whether or not it appears in the history."
    ),
    "prediction_lesson_index": (
        "lesson_index of the next lesson, the lesson to be predicted. Lesson indices and elapsed "
        "days are distinct coordinates."
    ),
    "prediction_elapsed_day": "elapsed_day of the next lesson, the calendar day to be predicted.",
    "prediction_timestamp_seconds": (
        "Prediction instant: integer seconds since the start of day 1 at which the next lesson is "
        "predicted, before any of its exercises. Every event in the history precedes it."
    ),
}

_FORBIDDEN_KEY = re.compile(
    r"exercise|prompt|response|reference|answer|profile|param|latent|mastery|future|trajector|"
    r"event_id|lesson_id|snapshot|student|competitor|jev|deepseek|qwen|haiku|simulat|seed|rng|"
    r"^p_|^state$|^y$|^y_",
    re.IGNORECASE,
)


class PayloadError(ValueError):
    """The input history cannot be serialized as a causal FSE prefix (fail closed)."""


class PayloadMismatch(ValueError):
    """A serialized payload disagrees with its source events or with the frozen legend."""


class PayloadLeak(ValueError):
    """The payload contains a key that the public-history rules forbid."""


def _sha256_hex(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _legend_copy() -> dict[str, Any]:
    decoded = json.loads(canonical_json(LEGEND))
    if not isinstance(decoded, dict):
        raise PayloadError("legend must be a JSON object")
    return decoded


LEGEND_SHA256: Final = "c9ff2bf1cab84130465a6b0db3695ed0a7d0fea062b772b389e3d794917e7eb8"
"""SHA-256 of the canonical JSON of :data:`LEGEND`. Editing the legend changes this value and fails
the import, so the frozen legend text cannot drift silently."""

if _sha256_hex(canonical_json(LEGEND).encode("utf-8")) != LEGEND_SHA256:  # pragma: no cover
    raise RuntimeError("FSE legend text differs from the frozen LEGEND_SHA256")


def subject_codes_for(eligible_subject_ids: Iterable[str]) -> dict[str, str]:
    """Subject id -> short code. Codes ``S01``.. follow the sorted order of the eligible ids."""
    ordered = sorted(set(eligible_subject_ids))
    if not ordered:
        raise PayloadError("no eligible subjects")
    if len(ordered) > MAX_ELIGIBLE_SUBJECTS:
        raise PayloadError("more eligible subjects than two-digit codes allow")
    return {sid: f"{SUBJECT_CODE_PREFIX}{i:02d}" for i, sid in enumerate(ordered, start=1)}


def _int_at_least(value: object, name: str, minimum: int) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < minimum:
        raise PayloadError(f"{name} must be an integer >= {minimum}")
    return value


def _outcome_value(event: HistoricalEvent) -> int | None:
    expected = {"CORRECT": 0, "INCORRECT": 1, "NOT_ASSESSABLE": None}
    if event.outcome_status not in expected:
        raise PayloadError("unknown outcome status")
    value = expected[event.outcome_status]
    if event.y != value:
        raise PayloadError("event outcome value disagrees with its status")
    return value


@dataclass(frozen=True, slots=True)
class FsePayload:
    """The payload document and its one canonical text. ``data`` is the UTF-8 encoding of ``text``.

    Every consumer (request body, stored bytes, hash) must use these bytes; nothing re-serializes.
    """

    doc: dict[str, Any]
    text: str

    @property
    def data(self) -> bytes:
        return self.text.encode("utf-8")

    @property
    def sha256(self) -> str:
        return _sha256_hex(self.data)


def build_payload(snapshot: HistorySnapshot, *, windowed: bool = False) -> FsePayload:
    """Serialize a causal prefix, or an explicitly selected contiguous suffix of it."""
    eligible_codes = subject_codes_for(snapshot.eligible_subject_ids)
    extras = sorted(
        {tag for event in snapshot.events for tag in event.all_tags} - set(eligible_codes)
    )
    extra_codes = {sid: f"X{i:03d}" for i, sid in enumerate(extras, start=1)}
    codes = {**eligible_codes, **extra_codes}
    as_of = _int_at_least(snapshot.as_of_day, "as_of_day", 1)
    predict_t = _int_at_least(snapshot.prediction_t_seconds, "prediction_t_seconds", 0)

    lessons: dict[int, list[dict[str, Any]]] = {}
    lesson_days: dict[int, int] = {}
    seen_event_ids: set[str] = set()
    previous_t = -1
    for event in snapshot.events:
        if event.event_id in seen_event_ids:
            raise PayloadError("duplicate event")
        seen_event_ids.add(event.event_id)
        t = _int_at_least(event.t_seconds, "t_seconds", 0)
        if t <= previous_t:
            raise PayloadError("events must be strictly chronological")
        if t >= predict_t:
            raise PayloadError("event at or after the prediction instant")
        previous_t = t
        index = _int_at_least(event.day, "lesson index", 1)
        if index >= as_of:
            raise PayloadError("event lesson is not completed before the prediction lesson")
        elapsed = t // DAY_S + 1
        if lesson_days.setdefault(index, elapsed) != elapsed:
            raise PayloadError("a lesson spans calendar days")
        tags = tuple(event.all_tags)
        if event.target_subject not in eligible_codes or event.target_subject not in tags:
            raise PayloadError("target outside the eligible subjects")
        if len(set(tags)) != len(tags):
            raise PayloadError("duplicate tags on one exercise")
        if any(tag not in codes for tag in tags):
            raise PayloadError("tag outside the eligible subjects")
        duration = float(event.duration_s)
        if not (math.isfinite(duration) and duration > 0):
            raise PayloadError("duration must be positive and finite")
        lessons.setdefault(index, []).append(
            {
                "timestamp_seconds": t,
                "target": codes[event.target_subject],
                "outcome": _outcome_value(event),
                "duration_seconds": duration,
                "secondary_tags": sorted(codes[tag] for tag in tags if tag != event.target_subject),
            }
        )
    first = min(lessons) if windowed and lessons else as_of if windowed else 1
    if sorted(lessons) != list(range(first, as_of)):
        raise PayloadError("history must contain every completed lesson 1..k-1 and no other")

    doc: dict[str, Any] = {
        "format": PAYLOAD_FORMAT,
        "prediction_lesson_index": as_of,
        "prediction_elapsed_day": predict_t // DAY_S + 1,
        "prediction_timestamp_seconds": predict_t,
        "subject_codes": {code: sid for sid, code in eligible_codes.items()},
        "secondary_tag_codes": {code: sid for sid, code in extra_codes.items()},
        "lessons": [
            {"lesson_index": k, "elapsed_day": lesson_days[k], "events": lessons[k]}
            for k in sorted(lessons)
        ],
        "legend": _legend_copy(),
    }
    leaks = find_forbidden_keys(doc)
    if leaks:
        raise PayloadLeak(f"forbidden keys in payload: {leaks[:5]}")
    return FsePayload(doc=doc, text=canonical_json(doc))


def find_forbidden_keys(node: object) -> list[str]:
    """Every object key (at any depth) that the public-history rules forbid, sorted."""
    found: set[str] = set()

    def walk(value: object) -> None:
        if isinstance(value, Mapping):
            for key, child in value.items():
                if _FORBIDDEN_KEY.search(str(key)):
                    found.add(str(key))
                walk(child)
        elif isinstance(value, list | tuple):
            for child in value:
                walk(child)

    walk(node)
    return sorted(found)


def check_legend_values(doc: Mapping[str, Any], events: Sequence[HistoricalEvent]) -> None:
    """Legend-to-value check: each payload outcome decodes, through the legend, to the status of
    its source event, and equals the source ``y``. Raises :class:`PayloadMismatch` on any defect."""
    if doc.get("legend") != _legend_copy():
        raise PayloadMismatch("LEGEND_CHANGED")
    lessons = doc.get("lessons")
    if not isinstance(lessons, list):
        raise PayloadMismatch("LESSONS_NOT_A_LIST")
    flat: list[Mapping[str, Any]] = []
    for lesson in lessons:
        if not isinstance(lesson, Mapping) or not isinstance(lesson.get("events"), list):
            raise PayloadMismatch("LESSON_SHAPE")
        flat.extend(lesson["events"])
    if len(flat) != len(events):
        raise PayloadMismatch("EVENT_COUNT_DIFFERS")
    for payload_event, source in zip(flat, events, strict=True):
        value = payload_event.get("outcome")
        if value is not None and (isinstance(value, bool) or not isinstance(value, int)):
            raise PayloadMismatch("OUTCOME_NOT_INTEGER_OR_NULL")
        key = "null" if value is None else str(value)
        if key not in OUTCOME_ENCODING:
            raise PayloadMismatch("OUTCOME_VALUE_NOT_IN_LEGEND")
        if OUTCOME_ENCODING[key] != source.outcome_status:
            raise PayloadMismatch("LEGEND_VALUE_MISMATCH")
        if value != source.y:
            raise PayloadMismatch("OUTCOME_DIFFERS_FROM_SOURCE")


def verify_payload_text(text: str, snapshot: HistorySnapshot, *, windowed: bool = False) -> None:
    """Full check of a serialized payload: byte equality with the canonical rebuild, then the
    legend-to-value check. Raises :class:`PayloadMismatch` on any defect."""
    expected = build_payload(snapshot, windowed=windowed)
    if text != expected.text:
        raise PayloadMismatch("PAYLOAD_TEXT_DIFFERS")
    doc = json.loads(text)
    if not isinstance(doc, dict):
        raise PayloadMismatch("PAYLOAD_NOT_AN_OBJECT")
    check_legend_values(doc, snapshot.events)


@dataclass(frozen=True, slots=True)
class DecodedEvent:
    lesson_index: int
    elapsed_day: int
    timestamp_seconds: int
    target_subject: str
    outcome: int | None
    duration_seconds: float
    secondary_subjects: tuple[str, ...]


def decode_events(doc: Mapping[str, Any]) -> list[DecodedEvent]:
    """Decode a payload back to subject ids through its own ``subject_codes`` mapping."""
    mapping = {**doc["subject_codes"], **doc.get("secondary_tag_codes", {})}
    out: list[DecodedEvent] = []
    for lesson in doc["lessons"]:
        for event in lesson["events"]:
            out.append(
                DecodedEvent(
                    lesson_index=lesson["lesson_index"],
                    elapsed_day=lesson["elapsed_day"],
                    timestamp_seconds=event["timestamp_seconds"],
                    target_subject=mapping[event["target"]],
                    outcome=event["outcome"],
                    duration_seconds=event["duration_seconds"],
                    secondary_subjects=tuple(mapping[c] for c in event["secondary_tags"]),
                )
            )
    return out
