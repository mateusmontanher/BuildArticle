"""Exact semantic input identities; no student-specific data belongs in this payload."""

from __future__ import annotations

import hashlib
import json
from dataclasses import asdict, dataclass

from buildarticle.data.c064.g6.evidence import AttributionInput


@dataclass(frozen=True)
class Pattern:
    request: AttributionInput
    exercise_format: str
    source_language: str
    reference_language: str
    annotation_revision: str
    taxonomy_version: str
    schema_version: str = "g6-pattern-v1"

    def canonical(self) -> str:
        return json.dumps(asdict(self), sort_keys=True, ensure_ascii=False, separators=(",", ":"))

    def fingerprint(self) -> str:
        return hashlib.sha256(self.canonical().encode("utf-8")).hexdigest()


class PatternIndex:
    """Detect collisions rather than silently merging unequal payloads."""

    def __init__(self) -> None:
        self.payloads: dict[str, str] = {}
        self.counts: dict[str, int] = {}

    def add(self, pattern: Pattern) -> str:
        digest, payload = pattern.fingerprint(), pattern.canonical()
        if digest in self.payloads and self.payloads[digest] != payload:
            raise ValueError("pattern fingerprint collision")
        self.payloads[digest] = payload
        self.counts[digest] = self.counts.get(digest, 0) + 1
        return digest
