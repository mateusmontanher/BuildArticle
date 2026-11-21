"""Data models of the taxonomy and annotation pipeline (milestone M1, Agent T).

Three families of models live here:

* **Item content** (``TokenContent``, ``ItemContent``): the *only* thing an annotator may see.
  It deliberately has no outcome, user, timestamp, activity-count or partition field, so an
  annotator cannot depend on ``Y`` or on the future even by accident (spec 11.2).
* **Item table rows** (``ItemRow``): the contract delivered by the SLAM parser (Agent P), read
  with ``extra="ignore"`` so that additive fields on P's side do not break this package.
  Only the content fields are copied into ``ItemContent``.
* **Taxonomy and annotation tables** (``SubjectSpec``, ``Taxonomy``, ``TagScore``,
  ``AnnotationResult``, ``AnnotationRow``): the versioned taxonomy and the annotation-table
  contract (``data/processed/taxonomy/annotations.jsonl.gz``).

All models are frozen. ``confidence`` everywhere is a rule-derived support score in [0, 1],
**not** a calibrated probability.
"""

from __future__ import annotations

import re
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

from buildarticle.schemas.ids import ID_MAX_LENGTH, ID_PATTERN

Language = Literal["en", "es", "fr"]
"""Language of the sentence being LEARNED (SLAM track name: ``{learned}_{prompt language}``)."""

TRACK_LANGUAGE: dict[str, Language] = {"en_es": "en", "es_en": "es", "fr_en": "fr"}
"""SLAM track to the language of the exercise tokens (documented in docs/data-sources.md 3)."""

AnnotationStatus = Literal["tagged", "low_confidence", "unclassifiable"]
"""Status of an annotation-table row. ``unavailable`` exists only for adapters (see annotator)."""

SubjectIdStr = Annotated[
    str, StringConstraints(min_length=1, max_length=ID_MAX_LENGTH, pattern=ID_PATTERN)
]
"""Same pattern as ``buildarticle.schemas.ids.Subject`` so taxonomy ids are usable as Subjects."""

_VERSION_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._+:\-]*$")


class _Frozen(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


# ------------------------------------------------------------------ item content


class TokenContent(_Frozen):
    """One token with its Universal-Dependencies-style annotation (never any label)."""

    word: str
    pos: str
    morph: str
    dep_label: str
    dep_head: int = Field(ge=0)


class ItemContent(_Frozen):
    """Everything an annotator may look at. No outcome, user, time or count fields exist."""

    item_key: str = Field(min_length=1)
    track: str = Field(min_length=1)
    format: str | None = None
    prompt_text: str | None = None
    tokens: tuple[TokenContent, ...] = Field(min_length=1)

    @property
    def language(self) -> Language:
        try:
            return TRACK_LANGUAGE[self.track]
        except KeyError as exc:
            raise ValueError(f"unknown SLAM track {self.track!r}") from exc


class _ItemRowToken(BaseModel):
    model_config = ConfigDict(frozen=True, extra="ignore")

    word: str
    pos: str
    morph: str | dict[str, str] = ""
    dep_label: str
    dep_head: int


class ItemRow(BaseModel):
    """One row of ``data/interim/slam/items/{track}.jsonl.gz`` (contract owned by Agent P).

    ``extra="ignore"``: fields such as ``n_exercises``, ``n_users`` or the partitions seen are
    activity metadata that the taxonomy pipeline must not use; they are dropped on read.
    """

    model_config = ConfigDict(frozen=True, extra="ignore")

    item_key: str
    track: str
    format: str | None = None
    prompt_text: str | None = None
    tokens: tuple[_ItemRowToken, ...]

    def to_content(self) -> ItemContent:
        tokens: list[TokenContent] = []
        for tok in self.tokens:
            morph = tok.morph
            if isinstance(morph, dict):
                morph = "|".join(f"{k}={v}" for k, v in morph.items())
            tokens.append(
                TokenContent(
                    word=tok.word,
                    pos=tok.pos,
                    morph=morph,
                    dep_label=tok.dep_label,
                    dep_head=tok.dep_head,
                )
            )
        return ItemContent(
            item_key=self.item_key,
            track=self.track,
            format=self.format,
            prompt_text=self.prompt_text,
            tokens=tuple(tokens),
        )


# ------------------------------------------------------------------ taxonomy


class SubjectSpec(_Frozen):
    """One pedagogical subject of the taxonomy (``taxonomy-v1.json``)."""

    id: SubjectIdStr
    name: str = Field(min_length=1)
    family: str = Field(min_length=1)
    definition: str = Field(min_length=1)
    ud_evidence_rule: str = Field(min_length=1)
    reviewer_criterion: str = Field(min_length=1)
    languages: tuple[Language, ...] = Field(min_length=1)
    rank: int = Field(ge=1)
    """Deterministic tie-break rank: smaller wins (rarest-first, frozen from design support)."""
    expected_coverage: dict[str, float]
    """Share of distinct design items carrying the subject, per track (design analysis)."""
    design_item_counts: dict[str, int]
    known_limitations: str = Field(min_length=1)
    requires_dependencies: bool
    """True if the rule needs ``dep_label``/``dep_head`` (not available for surface-only text)."""


class ExcludedCandidate(_Frozen):
    id: str
    name: str
    reason: str
    design_item_counts: dict[str, int]


class Taxonomy(_Frozen):
    """Versioned taxonomy file. ``rank`` values are unique and are the stable tie-break."""

    taxonomy_version: str
    status: str
    created_by: str
    method: str
    support_protocol: dict[str, float | int | str]
    subjects: tuple[SubjectSpec, ...] = Field(min_length=1)
    excluded_candidates: tuple[ExcludedCandidate, ...] = ()
    cannot_claim: tuple[str, ...] = ()

    @model_validator(mode="after")
    def _check(self) -> Taxonomy:
        if not _VERSION_RE.match(self.taxonomy_version):
            raise ValueError(f"invalid taxonomy_version {self.taxonomy_version!r}")
        ids = [s.id for s in self.subjects]
        if len(set(ids)) != len(ids):
            raise ValueError("duplicate subject ids")
        ranks = [s.rank for s in self.subjects]
        if len(set(ranks)) != len(ranks):
            raise ValueError("subject ranks must be unique (they are the tie-break)")
        return self

    def by_id(self) -> dict[str, SubjectSpec]:
        return {s.id: s for s in self.subjects}

    def rank_of(self) -> dict[str, int]:
        return {s.id: s.rank for s in self.subjects}

    def subjects_for(self, language: Language) -> tuple[SubjectSpec, ...]:
        return tuple(s for s in self.subjects if language in s.languages)


# ------------------------------------------------------------------ annotation


class TagScore(_Frozen):
    subject: SubjectIdStr
    confidence: float = Field(ge=0.0, le=1.0, allow_inf_nan=False)
    """Rule-derived support score. NOT a calibrated probability."""


class AnnotationResult(_Frozen):
    """What an :class:`Annotator` returns for one item (before table packaging)."""

    item_key: str
    track: str
    taxonomy_version: str
    annotator_id: str
    annotator_version: str
    status: AnnotationStatus
    tags: tuple[TagScore, ...]
    evidence: tuple[str, ...] = ()


class AnnotationRow(_Frozen):
    """One row of the ANNOTATION TABLE CONTRACT (``annotations.jsonl.gz``)."""

    item_key: str
    track: str
    taxonomy_version: str
    annotator_id: str
    status: AnnotationStatus
    tags: tuple[TagScore, ...]
    offline_training_subject: SubjectIdStr | None
    low_confidence: bool
    evidence: tuple[str, ...]

    @model_validator(mode="after")
    def _check(self) -> AnnotationRow:
        subjects = [t.subject for t in self.tags]
        if len(set(subjects)) != len(subjects):
            raise ValueError("duplicate subject in tags")
        if self.status == "unclassifiable":
            if self.tags or self.offline_training_subject is not None:
                raise ValueError("unclassifiable rows carry no tags and no offline subject")
            if not self.low_confidence:
                raise ValueError("unclassifiable rows are flagged low_confidence for audit")
        else:
            if not self.tags:
                raise ValueError(f"status {self.status!r} requires at least one tag")
            if self.offline_training_subject not in set(subjects):
                raise ValueError("offline_training_subject must be one of the tags")
            if self.low_confidence != (self.status == "low_confidence"):
                raise ValueError("low_confidence flag must match status")
        return self
