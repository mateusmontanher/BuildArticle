"""V0.1: validation attempts -> event ledger and event x subject observations.

Re-applies, without redesign, the frozen G1/G6.6/G6.7 contracts to PROJECT_VALIDATION:

* canonical exercise identity, event identity and student identity from the G1 index;
* source-only subject candidates from the validated A1 annotation of the prompt (cache);
* structural quarantine and the exact G6 pattern payload (:func:`g6.inventory._pattern`);
* routing by the observed token labels (:func:`g6.optimistic.route_event`);
* subject-level outcomes:
  - fully correct events -> approved optimistic deterministic y = 0 (computed, never a call),
  - erroneous events -> the frozen G6.6 ABSTAIN attribution of an IDENTICAL pattern payload
    (the payload contains this attempt's own token labels, so the outcome is never reused by
    exercise identity alone), otherwise ``PENDING_SEMANTIC_ATTRIBUTION`` (no label invented);
* NP5 exclusion, P30 mask and temporal metadata.

Nothing is written to any training cache; validation-only patterns stay in the V0 namespace.
"""

from __future__ import annotations

import json
import math
from collections import Counter, defaultdict
from collections.abc import Iterable
from dataclasses import asdict, dataclass, field
from decimal import Decimal
from typing import Any

from buildarticle.data.c064.g6 import g67
from buildarticle.data.c064.g6.graph_audit import graph_status
from buildarticle.data.c064.g6.inventory import SourceAnnotation, _pattern
from buildarticle.data.c064.g6.optimistic import Route, route_event
from buildarticle.data.c064.g6.patterns import Pattern
from buildarticle.data.c064.g6.reader import Event
from buildarticle.data.c2.contract import DurationStatus
from buildarticle.data.slam.ids import decode_native
from buildarticle.data.v0.access import A1Annotation, CachedPattern, EventMeta, canonical
from buildarticle.data.v0.contract import AttributionOrigin, EventRoute

EVENT_PREFIX = "slam.en_es.a."


@dataclass(frozen=True, slots=True)
class LedgerEvent:
    event_id: str
    student_id: str
    exercise_id: str
    prompt_key: str
    session_id: str
    exercise_index: int
    source_partition: str
    replay_order: int
    source_order: int
    days: float | None
    days_original: str
    clock: Decimal | None
    tied_with_previous: int
    session_type: str
    format: str
    n_tokens: int
    route: str
    pattern_fp: str | None
    quarantine_reason: str | None
    raw_seconds: float | None
    raw_time_text: str | None
    duration: float | None
    duration_status: DurationStatus


@dataclass(frozen=True, slots=True)
class SubjectObservation:
    student_id: str
    event_id: str
    subject_id: str
    p30: bool
    y: int | None
    np5: bool
    raw_state: str | None
    raw_assessability: str | None
    reason: str | None
    attribution_policy: str
    attribution_origin: AttributionOrigin
    attribution_model: str | None
    pattern_fp: str
    pending: bool


@dataclass
class ObservationSet:
    ledger: dict[str, LedgerEvent] = field(default_factory=dict)
    observations: list[SubjectObservation] = field(default_factory=list)
    pending_patterns: dict[str, tuple[int, str]] = field(default_factory=dict)
    """pattern_fp -> (events, canonical payload); validation-only, restricted."""
    pending_prompts: Counter[str] = field(default_factory=Counter)
    """A1 cache misses: prompt_key -> validation events."""
    counts: Counter[str] = field(default_factory=Counter)
    pattern_objects: dict[str, Pattern] = field(default_factory=dict)
    """Pending patterns (only with ``keep_patterns``), for the authorized V0 attribution run."""


def clock_of(text: str) -> Decimal | None:
    try:
        value = Decimal(text)
    except ArithmeticError:
        return None
    return value if value.is_finite() and value >= 0 else None


def effective_duration(
    raw_time: str | None, fill: float
) -> tuple[float | None, float | None, DurationStatus]:
    """(raw seconds, effective seconds, status) under the approved C1.1 duration policy."""
    seconds = None if raw_time in (None, "", "null") else float(raw_time)
    if seconds is None:
        return None, None, DurationStatus.MISSING_ORIGINAL
    if not math.isfinite(seconds):
        raise ValueError("non-finite source duration")
    if seconds < 0:
        return seconds, fill, DurationStatus.IMPUTED_NEGATIVE
    return seconds, seconds, DurationStatus.VALID


def resolve_pattern(
    payload: dict[str, Any], annotation: A1Annotation
) -> tuple[Pattern | None, str | None]:
    """The exact G6 pattern of an attempt, or the reason of its structural quarantine."""
    try:
        pattern = _pattern(payload, SourceAnnotation(annotation.subjects, annotation.revision))
    except (ValueError, TypeError, KeyError):
        issues = graph_status(payload["tokens"])
        if not issues and payload["prompt"] is None:
            issues = {"missing_source_prompt"}
        if not issues:
            raise ValueError("unexplained structural quarantine") from None
        return None, canonical(sorted(issues))
    return pattern, None


def pattern_rows(
    pattern: Pattern,
    route: str,
    cached: CachedPattern | None,
    np5: frozenset[str],
    v0_output: tuple[Any, str, str] | None = None,
    quarantined: bool = False,
) -> tuple[list[tuple[Any, ...]], AttributionOrigin, str | None]:
    """Subject rows in the G6.7 ``pattern_subjects`` column order (without the pattern id)."""
    if route == Route.FULLY_CORRECT_DETERMINISTIC:
        rows = list(g67.subject_rows(pattern, None, np5))
        if cached is not None and tuple(rows) != cached.subjects:
            raise ValueError("deterministic projection differs from the frozen G6.7 pattern")
        return rows, AttributionOrigin.DETERMINISTIC_CORRECT, None
    if route != Route.ERROR_SEMANTIC:
        raise ValueError(f"no subject rows for route {route}")
    if cached is not None:
        if cached.route != Route.ERROR_SEMANTIC or not cached.terminal_status.startswith(
            ("PILOT_", "VALIDATED_")
        ):
            raise ValueError("cached pattern is not a validated semantic attribution")
        candidates = sorted(pattern.request.candidate_subjects)
        if [r[0] for r in cached.subjects] != candidates:
            raise ValueError("cached pattern subjects differ from the candidate set")
        return list(cached.subjects), AttributionOrigin.CACHE_G66_SEMANTIC, cached.model
    if v0_output is not None:
        # Same frozen G6.7 projection (validate_output + ABSTAIN / NP5) as the training cache.
        output, model, _prompt = v0_output
        rows = list(g67.subject_rows(pattern, output, np5))
        return rows, AttributionOrigin.V0_SEMANTIC_ATTRIBUTION, model
    origin = (
        AttributionOrigin.ATTRIBUTION_QUARANTINED
        if quarantined
        else AttributionOrigin.PENDING_SEMANTIC_ATTRIBUTION
    )
    rows = []
    for sid in sorted(pattern.request.candidate_subjects):
        excluded = sid in np5
        reason = "NP5_NOT_PRESERVED" if excluded else origin.value
        rows.append(
            (sid, None, None, None, None, None, None, None, None, int(excluded), None, reason)
        )
    return rows, origin, None


def build_observations(
    events: Iterable[Event],
    metadata: dict[str, EventMeta],
    annotations: dict[str, A1Annotation],
    cache: dict[str, CachedPattern],
    p30: frozenset[str],
    np5: frozenset[str],
    negative_fill: float,
    attributions: dict[str, tuple[Any, str, str]] | None = None,
    quarantined: frozenset[str] = frozenset(),
    keep_patterns: bool = False,
    a1_quarantined: frozenset[str] = frozenset(),
) -> ObservationSet:
    attributions = attributions or {}
    out = ObservationSet()
    hits: Counter[str] = Counter()
    for event in events:
        meta = metadata[event.event_id]
        if event.student_ref != meta.student_id:
            raise ValueError("attempt student differs from the validation index")
        header = event.header
        days_text = header["days"]
        clock = clock_of(days_text)
        if float(days_text) != meta.days or header.get("session") != meta.session_type:
            raise ValueError("provider header disagrees with the G1 validation index")
        if not event.event_id.startswith(EVENT_PREFIX):
            raise ValueError("unexpected attempt id namespace")
        native = decode_native(event.event_id[len(EVENT_PREFIX) :])
        if len(native) != 10 or not native[8:].isdigit():
            raise ValueError("attempt id does not encode session and exercise index")
        raw_time = header.get("time")
        raw_seconds, duration, status = effective_duration(raw_time, negative_fill)
        payload: dict[str, Any] = json.loads(json.dumps(asdict(event), ensure_ascii=False))
        annotation = annotations.get(meta.prompt_key)
        pattern: Pattern | None = None
        reason: str | None = None
        rows: list[tuple[Any, ...]] = []
        origin: AttributionOrigin | None = None
        model: str | None = None
        if annotation is None and meta.prompt_key in a1_quarantined:
            route = EventRoute.A1_SOURCE_QUARANTINED.value
        elif annotation is None:
            route = EventRoute.PENDING_SOURCE_ANNOTATION.value
            out.pending_prompts[meta.prompt_key] += 1
        else:
            pattern, reason = resolve_pattern(payload, annotation)
            if pattern is None:
                route = EventRoute.INHERITED_STRUCTURAL_QUARANTINE.value
            else:
                route = route_event(pattern.request.error_mask, pattern.request.candidate_subjects)
                if route == Route.QUARANTINED_INVALID_LABELS:
                    raise ValueError("invalid authorized token labels")
                fp = pattern.fingerprint()
                cached = cache.get(fp)
                hits[f"{route}:{'HIT' if cached else 'MISS'}"] += 1
                if route in (Route.FULLY_CORRECT_DETERMINISTIC, Route.ERROR_SEMANTIC):
                    rows, origin, model = pattern_rows(
                        pattern, route, cached, np5, attributions.get(fp), fp in quarantined
                    )
                    out.counts[f"origin_events:{origin.value}"] += 1
                    if origin is AttributionOrigin.PENDING_SEMANTIC_ATTRIBUTION:
                        n, body = out.pending_patterns.get(fp, (0, pattern.canonical()))
                        out.pending_patterns[fp] = (n + 1, body)
                        if keep_patterns:
                            out.pattern_objects[fp] = pattern
        fp_text = pattern.fingerprint() if pattern is not None else None
        out.ledger[event.event_id] = LedgerEvent(
            event.event_id,
            meta.student_id,
            meta.item,
            meta.prompt_key,
            native[:8],
            int(native[8:]),
            meta.provider,
            meta.replay_order,
            meta.order,
            None if clock is None else meta.days,
            days_text,
            clock,
            int(meta.tie),
            meta.session_type,
            header.get("format") or "unknown",
            len(event.tokens),
            str(route),
            fp_text,
            reason,
            raw_seconds,
            raw_time,
            duration,
            status,
        )
        out.counts[f"route:{route}"] += 1
        out.counts[f"duration:{status.value}"] += 1
        policy = "ABSTAIN" if route == Route.ERROR_SEMANTIC else "OPTIMISTIC_DETERMINISTIC_CORRECT"
        for row in rows:
            sid, state, assess = row[0], row[1], row[2]
            excluded, primary, why = bool(row[9]), row[10], row[11]
            assert origin is not None and fp_text is not None
            pending = origin is AttributionOrigin.PENDING_SEMANTIC_ATTRIBUTION and not excluded
            out.observations.append(
                SubjectObservation(
                    meta.student_id,
                    event.event_id,
                    sid,
                    sid in p30,
                    primary,
                    excluded,
                    state,
                    assess,
                    why,
                    policy,
                    origin,
                    model,
                    fp_text,
                    pending,
                )
            )
    out.counts.update({f"pattern:{k}": v for k, v in hits.items()})
    out.counts["pending_semantic_patterns"] = len(out.pending_patterns)
    out.counts["pending_semantic_events"] = sum(n for n, _ in out.pending_patterns.values())
    out.counts["pending_source_prompts"] = len(out.pending_prompts)
    out.counts["pending_source_events"] = sum(out.pending_prompts.values())
    return out


def batch_indices(ledger: dict[str, LedgerEvent]) -> dict[str, dict[Decimal, int]]:
    """Per student, 1-based rank of each distinct exact ``days`` over the full attempt ledger."""
    clocks: dict[str, set[Decimal]] = defaultdict(set)
    for event in ledger.values():
        if event.clock is not None:
            clocks[event.student_id].add(event.clock)
    return {s: {d: i for i, d in enumerate(sorted(c), start=1)} for s, c in clocks.items()}
