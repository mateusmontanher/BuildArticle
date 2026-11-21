"""Annotator adapter contract, the deterministic rule-based annotator and unavailable adapters.

The spec (2, 11.2) names *local orchestration* as the primary labelling mechanism and *Jev* as the
fallback. Neither is defined in the spec and **no orchestration infrastructure exists in this
environment**, so neither is implemented here (SC-12: nothing about Jev is inferred). What is
implemented is an interim, fully deterministic *rule-based UD annotator*. It satisfies the same
:class:`Annotator` contract, so a real orchestrator or fallback can be plugged in later without
touching the table, sampling, metrics or question-building code.

Outcome independence (spec 11.2): ``Annotator.annotate`` receives an :class:`ItemContent`, a
model that has no outcome, user, time, partition or count field. The offline subject is a pure
function of the tags (confidence, then taxonomy rank).
"""

from __future__ import annotations

from collections.abc import Iterable, Iterator
from dataclasses import dataclass, field
from typing import Protocol, runtime_checkable

from buildarticle.data.taxonomy.features import ItemView
from buildarticle.data.taxonomy.models import (
    AnnotationResult,
    AnnotationRow,
    ItemContent,
    TagScore,
    Taxonomy,
)
from buildarticle.data.taxonomy.rules import (
    LOW_CONFIDENCE_THRESHOLD,
    RULES,
    Ev,
    confidence_of,
)

RULE_BASED_ID = "rule-based-ud"
RULE_BASED_VERSION = "1.0.0"
MAX_EVIDENCE_PER_TAG = 2
MAX_EVIDENCE_CHARS = 160


@dataclass(frozen=True)
class AdapterAvailability:
    available: bool
    reason: str


class AdapterUnavailableError(RuntimeError):
    """Raised when an adapter that cannot run is asked to annotate."""


@runtime_checkable
class Annotator(Protocol):
    """Contract: item content in, tags with confidence, evidence, provenance and status out."""

    annotator_id: str
    annotator_version: str

    def annotate(self, item: ItemContent) -> AnnotationResult: ...

    def availability(self) -> AdapterAvailability: ...


# ---------------------------------------------------------------------------- selection


def select_offline_subject(tags: Iterable[TagScore], rank_of: dict[str, int]) -> str | None:
    """Highest confidence wins; ties go to the smaller taxonomy rank (spec 11.2). Pure function."""
    best: TagScore | None = None
    best_key: tuple[float, int] | None = None
    for tag in tags:
        key = (tag.confidence, -rank_of[tag.subject])
        if best_key is None or key > best_key:
            best, best_key = tag, key
    return best.subject if best is not None else None


def to_row(result: AnnotationResult, taxonomy: Taxonomy) -> AnnotationRow:
    """Package an annotator result as an annotation-table row (adds the offline subject)."""
    subject = select_offline_subject(result.tags, taxonomy.rank_of())
    return AnnotationRow(
        item_key=result.item_key,
        track=result.track,
        taxonomy_version=result.taxonomy_version,
        annotator_id=result.annotator_id,
        status=result.status,
        tags=result.tags,
        offline_training_subject=subject,
        low_confidence=result.status != "tagged",
        evidence=result.evidence,
    )


# ---------------------------------------------------------------------------- rule based


def _evidence_strings(subject: str, conf: float, evs: list[Ev]) -> list[str]:
    notes: list[str] = []
    for e in sorted(evs, key=lambda e: (e.kind != "conflict", e.site, e.kind, e.note)):
        text = f"{e.kind}:{e.note}"
        if text not in notes:
            notes.append(text)
    shown = notes[:MAX_EVIDENCE_PER_TAG]
    line = f"{subject}={conf:.2f} " + "; ".join(shown)
    return [line[:MAX_EVIDENCE_CHARS]]


class RuleBasedAnnotator:
    """Deterministic UD-rule annotator implementing taxonomy v1 (interim harness)."""

    annotator_id = RULE_BASED_ID
    annotator_version = RULE_BASED_VERSION

    def __init__(self, taxonomy: Taxonomy) -> None:
        missing = [s.id for s in taxonomy.subjects if s.id not in RULES]
        if missing:
            raise ValueError(f"taxonomy subjects without a rule: {missing}")
        self._taxonomy = taxonomy
        self._rank = taxonomy.rank_of()

    def availability(self) -> AdapterAvailability:
        return AdapterAvailability(True, "deterministic rules, no external service")

    def annotate(self, item: ItemContent) -> AnnotationResult:
        view = ItemView.from_content(item)
        tags: list[TagScore] = []
        evidence: list[str] = []
        scored: list[tuple[float, int, str, list[Ev]]] = []
        for spec in self._taxonomy.subjects_for(view.language):
            evs = RULES[spec.id](view)
            conf = confidence_of(evs)
            if conf > 0.0:
                scored.append((conf, spec.rank, spec.id, evs))
        scored.sort(key=lambda s: (-s[0], s[1]))
        for conf, _rank, subject, evs in scored:
            tags.append(TagScore(subject=subject, confidence=conf))
            evidence.extend(_evidence_strings(subject, conf, evs))
        if not tags:
            status = "unclassifiable"
        elif tags[0].confidence < LOW_CONFIDENCE_THRESHOLD:
            status = "low_confidence"
        else:
            status = "tagged"
        return AnnotationResult(
            item_key=item.item_key,
            track=item.track,
            taxonomy_version=self._taxonomy.taxonomy_version,
            annotator_id=self.annotator_id,
            annotator_version=self.annotator_version,
            status=status,
            tags=tuple(tags),
            evidence=tuple(evidence),
        )


# ---------------------------------------------------------------------------- unavailable adapters


class _UnavailableAdapter:
    """Placeholder for a mechanism named in the spec but absent from this environment."""

    annotator_id = "unavailable"
    annotator_version = "0"
    _reason = "not implemented"

    def availability(self) -> AdapterAvailability:
        return AdapterAvailability(False, self._reason)

    def annotate(self, item: ItemContent) -> AnnotationResult:
        raise NotImplementedError(f"{self.annotator_id}: {self._reason}")


class LocalOrchestrationAdapter(_UnavailableAdapter):
    """STUB for the spec's primary labelling mechanism ('orquestracao local').

    The spec does not define it and no orchestration infrastructure exists here.
    """

    annotator_id = "local-orchestration"
    _reason = (
        "local orchestration is undefined in the spec and no orchestration infrastructure "
        "exists in this environment (docs/spec-conflicts.md SC-12)"
    )


class JevFallbackAdapter(_UnavailableAdapter):
    """STUB for the spec's fallback classifier named 'Jev'.

    'Jev' is undefined in the spec and in this environment (SC-12). This class is a clearly
    labelled placeholder: it never produces a tag, never guesses what Jev is, and always records
    itself as unavailable.
    """

    annotator_id = "jev-fallback"
    _reason = (
        "'Jev' is undefined in the spec and unavailable in this environment (SC-12); "
        "no implementation was invented"
    )


@dataclass
class AdapterChain:
    """Try adapters in order; unavailable ones are skipped and recorded (never silently)."""

    adapters: tuple[Annotator, ...]
    unavailable_log: list[str] = field(default_factory=list)

    def annotate(self, item: ItemContent) -> AnnotationResult:
        for adapter in self.adapters:
            status = adapter.availability()
            if not status.available:
                note = f"{adapter.annotator_id}: unavailable ({status.reason})"
                if note not in self.unavailable_log:
                    self.unavailable_log.append(note)
                continue
            return adapter.annotate(item)
        raise AdapterUnavailableError("no annotator adapter is available")


def annotate_items(
    annotator: Annotator, items: Iterable[ItemContent]
) -> Iterator[AnnotationResult]:
    """Annotate a stream of item content. The annotator never sees anything but the content."""
    for item in items:
        yield annotator.annotate(item)
