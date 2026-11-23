"""Hierarchical pedagogical taxonomy and the explicit V1/V2 crosswalk used by Gate C0.5.2."""

from collections.abc import Iterable
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from buildarticle.data.identity.canonicalization import sha256

TAXONOMY_VERSION = "pedagogical-hierarchical-c0.5.2-v1"
OLD_TAXONOMY_VERSION = "pedagogical-c0.5-provisional-v1"
CROSSWALK_VERSION = "crosswalk-c0.5-flat-to-c0.5.2-hier-v1"
Language = Literal["en", "es", "fr", "pt"]
MappingType = Literal["exact", "broader", "narrower", "many_to_many", "no_mapping"]
_ID = r"^[a-z][a-z0-9_]*$"
_SUB_ID = r"^[a-z][a-z0-9_]*\.[a-z][a-z0-9_]*$"


class Node(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    parent_id: str | None
    name: str = Field(min_length=1)
    definition: str = Field(min_length=1)
    applicable_languages: list[Language] = Field(min_length=1)
    linguistic_scope: str = Field(min_length=1)
    inclusion_rules: list[str] = Field(min_length=1)
    exclusion_rules: list[str] = Field(min_length=1)
    positive_examples: list[str] = Field(min_length=1)
    negative_examples: list[str] = Field(min_length=1)
    taxonomy_version: Literal["pedagogical-hierarchical-c0.5.2-v1"]


class Subdomain(Node):
    subject_id: str = Field(pattern=_SUB_ID)
    parent_id: str

    @property
    def short_name(self) -> str:
        return self.subject_id.split(".", 1)[1]


class Domain(Node):
    domain_id: str = Field(pattern=_ID)
    parent_id: None
    subdomains: list[Subdomain] = Field(min_length=1)

    @model_validator(mode="after")
    def _children(self) -> "Domain":
        for sub in self.subdomains:
            if sub.parent_id != self.domain_id or not sub.subject_id.startswith(
                self.domain_id + "."
            ):
                raise ValueError(f"{sub.subject_id} is not a child of {self.domain_id}")
            if not set(sub.applicable_languages) <= set(self.applicable_languages):
                raise ValueError(f"{sub.subject_id} languages exceed its domain")
        return self


class Taxonomy(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    taxonomy_version: Literal["pedagogical-hierarchical-c0.5.2-v1"]
    validation_status: Literal["provisional"]
    status_note: str
    scope_note: str
    languages: list[Language]
    domains: list[Domain] = Field(min_length=2)

    @model_validator(mode="after")
    def _unique(self) -> "Taxonomy":
        ids = [d.domain_id for d in self.domains] + [s.subject_id for s in self.subdomains]
        if len(ids) != len(set(ids)):
            raise ValueError("duplicate taxonomy ID")
        if "evidence_sufficient" in ids:
            raise ValueError("reserved ID")
        return self

    @classmethod
    def read(cls, path: Path) -> "Taxonomy":
        return cls.model_validate_json(path.read_bytes())

    @property
    def subdomains(self) -> list[Subdomain]:
        return [s for d in self.domains for s in d.subdomains]

    @property
    def domain_ids(self) -> set[str]:
        return {d.domain_id for d in self.domains}

    @property
    def subject_ids(self) -> set[str]:
        return {s.subject_id for s in self.subdomains}

    def domain(self, domain_id: str) -> Domain:
        for d in self.domains:
            if d.domain_id == domain_id:
                return d
        raise KeyError(domain_id)

    def domain_of(self, subject_id: str) -> str:
        return subject_id.split(".", 1)[0]

    def domains_for(self, language: str) -> list[Domain]:
        return [d for d in self.domains if language in d.applicable_languages]

    def subdomains_for(self, domain_id: str, language: str) -> list[Subdomain]:
        return [s for s in self.domain(domain_id).subdomains if language in s.applicable_languages]

    def export(self) -> dict[str, Any]:
        return self.model_dump(mode="json")


def file_sha256(path: Path) -> str:
    return sha256(path.read_bytes().decode("utf-8"))


class CrosswalkEntry(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    old_subject_id: str
    new_domain_id: str
    new_subdomain_ids: list[str]
    mapping_type: MappingType
    domain_mapping_type: MappingType
    comparison_level: Literal["domain", "subdomain", "none"]
    mapping_justification: str = Field(min_length=20)


class Crosswalk(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    crosswalk_version: Literal["crosswalk-c0.5-flat-to-c0.5.2-hier-v1"]
    source_taxonomy_version: Literal["pedagogical-c0.5-provisional-v1"]
    target_taxonomy_version: Literal["pedagogical-hierarchical-c0.5.2-v1"]
    frozen_before_paid_classification: bool
    vocabulary: dict[str, str]
    entries: list[CrosswalkEntry]
    new_categories_without_old_counterpart: dict[str, Any]

    @classmethod
    def read(cls, path: Path) -> "Crosswalk":
        return cls.model_validate_json(path.read_bytes())

    def validate_against(self, new: Taxonomy, old_ids: Iterable[str]) -> None:
        old = set(old_ids)
        seen = [e.old_subject_id for e in self.entries]
        if len(seen) != len(set(seen)) or set(seen) != old:
            raise ValueError("crosswalk must cover every old subject exactly once")
        mapped: set[str] = set()
        for e in self.entries:
            if e.new_domain_id not in new.domain_ids:
                raise ValueError(f"unknown domain {e.new_domain_id}")
            for sid in e.new_subdomain_ids:
                if sid not in new.subject_ids or new.domain_of(sid) != e.new_domain_id:
                    raise ValueError(f"{sid} is not under {e.new_domain_id}")
            mapped.update(e.new_subdomain_ids)
            if e.mapping_type != "no_mapping" and not e.new_subdomain_ids:
                raise ValueError("mapped entry without targets")
            if e.comparison_level == "subdomain" and e.mapping_type != "exact":
                raise ValueError("subdomain comparison requires an exact mapping")
        extra = self.new_categories_without_old_counterpart
        orphan_domains = set(extra["domains"])
        orphans = set(extra["subdomains"])
        if not orphan_domains <= new.domain_ids or not orphans <= new.subject_ids:
            raise ValueError("unknown id among categories without old counterpart")
        covered_domains = {e.new_domain_id for e in self.entries}
        if orphan_domains & covered_domains:
            raise ValueError("a domain cannot be both mapped and without counterpart")
        if mapped & orphans:
            raise ValueError("a subdomain cannot be both mapped and without counterpart")
        unaccounted = new.subject_ids - mapped - orphans
        if unaccounted:
            raise ValueError(f"new subdomains neither mapped nor declared orphan: {unaccounted}")

    def old_to_domain(self, tags: Iterable[str]) -> set[str]:
        index = {e.old_subject_id: e.new_domain_id for e in self.entries}
        return {index[t] for t in tags}

    def old_to_subdomain(self, tags: Iterable[str]) -> tuple[set[str], set[str]]:
        """Return (projectable subdomains, old tags that are not comparable at subdomain level)."""
        index = {e.old_subject_id: e for e in self.entries}
        projected: set[str] = set()
        lost: set[str] = set()
        for t in tags:
            entry = index[t]
            if entry.comparison_level == "subdomain":
                projected.update(entry.new_subdomain_ids)
            else:
                lost.add(t)
        return projected, lost

    def comparable_domains(self) -> set[str]:
        return {e.new_domain_id for e in self.entries if e.comparison_level != "none"}
