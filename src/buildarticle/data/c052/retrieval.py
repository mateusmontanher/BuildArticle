"""STAPLE question retrieval by approved pedagogical subdomain (feasibility test, no platform).

The index is built from classified STAPLE items only. ``target_content`` is whatever the caller
asks for; the index never relabels it. A parent-domain fallback exists but is opt-in, is reported
explicitly in every result and never changes the requested target.
"""

from collections import defaultdict
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from typing import Literal

from buildarticle.data.c052.taxonomy import Taxonomy

Availability = Literal["available", "missing", "fallback_available"]


@dataclass(frozen=True)
class Retrieval:
    requested: str
    availability: Availability
    exercise_ids: tuple[str, ...]
    fallback_used: bool = False
    fallback_level: str | None = None
    effective_scope: str | None = None  # what was actually searched; never the new target
    notes: tuple[str, ...] = field(default=())


class QuestionIndex:
    def __init__(self, taxonomy: Taxonomy, tags: Mapping[str, Iterable[str]]) -> None:
        """``tags`` maps exercise_id -> subdomain IDs. Unknown IDs are rejected."""
        self.taxonomy = taxonomy
        self.by_subdomain: dict[str, list[str]] = defaultdict(list)
        self.by_exercise: dict[str, tuple[str, ...]] = {}
        for exercise_id, subjects in sorted(tags.items()):
            unique = tuple(sorted(set(subjects)))
            if not unique:
                continue  # unlabeled questions are not retrievable
            unknown = set(unique) - taxonomy.subject_ids
            if unknown:
                raise ValueError(f"unknown subdomain IDs: {sorted(unknown)}")
            self.by_exercise[exercise_id] = unique
            for subject in unique:
                self.by_subdomain[subject].append(exercise_id)

    def count(self, subject_id: str) -> int:
        return len(self.by_subdomain.get(subject_id, ()))

    def domain_count(self, domain_id: str) -> int:
        return len(
            {
                e
                for s in self.taxonomy.domain(domain_id).subdomains
                for e in self.by_subdomain.get(s.subject_id, ())
            }
        )

    def lookup(
        self,
        subject_id: str,
        n: int,
        *,
        exclude: Iterable[str] = (),
        allow_parent_fallback: bool = False,
    ) -> Retrieval:
        """Up to n distinct exercise IDs for ``subject_id``; IDs in ``exclude`` are skipped."""
        if subject_id not in self.taxonomy.subject_ids:
            raise KeyError(subject_id)
        skip = set(exclude)
        pool = [e for e in self.by_subdomain.get(subject_id, ()) if e not in skip]
        if pool:
            return Retrieval(subject_id, "available", tuple(pool[:n]), effective_scope=subject_id)
        if not allow_parent_fallback:
            return Retrieval(
                subject_id, "missing", (), notes=("no labeled question; fallback disabled",)
            )
        domain = self.taxonomy.domain_of(subject_id)
        siblings = [
            e
            for s in self.taxonomy.domain(domain).subdomains
            for e in self.by_subdomain.get(s.subject_id, ())
            if e not in skip
        ]
        unique = list(dict.fromkeys(siblings))
        if not unique:
            return Retrieval(
                subject_id, "missing", (), notes=("no question in the subdomain or its domain",)
            )
        return Retrieval(
            subject_id,
            "fallback_available",
            tuple(unique[:n]),
            fallback_used=True,
            fallback_level="domain",
            effective_scope=domain,
            notes=("fallback never redefines the requested target_content",),
        )

    def lesson(
        self, subject_ids: list[str], per_subject: int, *, allow_parent_fallback: bool = False
    ) -> tuple[list[Retrieval], list[str]]:
        """Assemble a lesson across targets. A multilabel question is used at most once."""
        used: list[str] = []
        results = []
        for subject in subject_ids:
            result = self.lookup(
                subject, per_subject, exclude=used, allow_parent_fallback=allow_parent_fallback
            )
            used.extend(result.exercise_ids)
            results.append(result)
        return results, used

    def coverage(self) -> dict[str, object]:
        counts = {s.subject_id: self.count(s.subject_id) for s in self.taxonomy.subdomains}
        return {
            "labeled_questions": len(self.by_exercise),
            "multilabel_questions": sum(len(v) > 1 for v in self.by_exercise.values()),
            "per_subdomain": counts,
            "subdomains_without_questions": sorted(k for k, v in counts.items() if not v),
            "subdomains_with_fewer_than_3": sorted(k for k, v in counts.items() if 0 < v < 3),
            "per_domain": {
                d.domain_id: self.domain_count(d.domain_id) for d in self.taxonomy.domains
            },
        }
