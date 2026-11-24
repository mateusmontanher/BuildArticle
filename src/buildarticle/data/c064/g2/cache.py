"""Versioned source-label cache ``source-label-cache-v1`` (production layer, empty in G2).

Identities kept apart: ``event_id`` (student attempt), ``canonical_item_hash`` (exercise), ``prompt_key`` (text +
language) and ``classification_cache_key`` (prompt_key + every version that can change the answer). Pilot
repetitions never read or write this cache; promotion of experimental predictions is refused until G3.
"""

import hashlib
import json
from collections.abc import Iterable, Mapping
from pathlib import Path
from typing import Any

from buildarticle.data.c064.g1.identity import canonical_json
from buildarticle.data.c064.g2.protocol import CACHE_SCHEMA_VERSION

IDENTITY_FIELDS = (
    "schema_version",
    "prompt_key",
    "taxonomy_sha256",
    "classification_protocol_sha256",
    "output_schema_sha256",
    "model_identifier",
)
# Directories that hold historical caches/queues. The production cache must never live inside them.
PROTECTED_MARKERS = (
    "m1_1_c06",
    "m1_1_c061",
    "m1_1_c062",
    "m1_1_c063",
    "label_cache",
    "c0.5",
    "c053",
)


def cache_identity(
    prompt_key: str,
    taxonomy_sha256: str,
    classification_protocol_sha256: str,
    output_schema_sha256: str,
    model_identifier: str,
) -> dict[str, str]:
    return {
        "schema_version": CACHE_SCHEMA_VERSION,
        "prompt_key": prompt_key,
        "taxonomy_sha256": taxonomy_sha256,
        "classification_protocol_sha256": classification_protocol_sha256,
        "output_schema_sha256": output_schema_sha256,
        "model_identifier": model_identifier,
    }


def cache_key(identity: Mapping[str, str]) -> str:
    """SHA-256 of the deterministic serialization of the identity (exactly the six declared fields)."""
    if set(identity) != set(IDENTITY_FIELDS):
        raise ValueError(f"cache identity must have exactly {IDENTITY_FIELDS}")
    return hashlib.sha256(canonical_json(dict(identity)).encode("utf-8")).hexdigest()


class PromotionRefused(PermissionError):
    """Raised on any attempt to move experimental predictions into the production cache."""


class ClassificationCache:
    """File-per-key store. Refuses protected roots and refuses to overwrite a differing record."""

    def __init__(self, root: Path) -> None:
        lowered = str(root).replace("\\", "/").lower()
        if any(m in lowered for m in PROTECTED_MARKERS) and "m1_1_c064_g2" not in lowered:
            raise ValueError(f"{root} is inside a protected historical cache location")
        self.root = root

    def _path(self, key: str) -> Path:
        return self.root / key[:2] / f"{key}.json"

    def get(self, identity: Mapping[str, str]) -> dict[str, Any] | None:
        p = self._path(cache_key(identity))
        if not p.exists():
            return None
        entry: dict[str, Any] = json.loads(p.read_text(encoding="utf-8"))
        if entry["identity"] != dict(identity):
            raise ValueError("cache entry identity does not match its key (corruption)")
        return entry

    def put(self, identity: Mapping[str, str], record: dict[str, Any]) -> str:
        key = cache_key(identity)
        p = self._path(key)
        entry = {"cache_key": key, "identity": dict(identity), "record": record}
        text = json.dumps(entry, ensure_ascii=False, sort_keys=True, indent=1) + "\n"
        if p.exists():
            if p.read_text(encoding="utf-8") != text:
                raise FileExistsError(f"cache entry {key} already exists with a different record")
            return key
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_suffix(".tmp")
        tmp.write_text(text, encoding="utf-8", newline="\n")
        tmp.replace(p)
        return key


def plan_inference(
    prompt_keys: Iterable[str],
    make_identity: Any,
    cache: ClassificationCache | None,
    *,
    bypass_cache: bool,
) -> tuple[dict[str, dict[str, Any]], list[str]]:
    """Split distinct prompt keys into cache hits and keys that need inference.

    ``bypass_cache=True`` (every pilot repetition) never consults the cache, so one pass cannot feed another.
    """
    hits: dict[str, dict[str, Any]] = {}
    misses: list[str] = []
    for pk in dict.fromkeys(prompt_keys):
        entry = None if (bypass_cache or cache is None) else cache.get(make_identity(pk))
        if entry is None:
            misses.append(pk)
        else:
            hits[pk] = entry["record"]
    return hits, misses


def associate_items(
    item_to_prompt: Mapping[str, str], classification_by_prompt: Mapping[str, dict[str, Any]]
) -> dict[str, dict[str, Any] | None]:
    """Canonical item -> classification of its prompt (several items can share one inference)."""
    return {item: classification_by_prompt.get(pk) for item, pk in item_to_prompt.items()}


def promote_to_production(*_args: Any, **_kwargs: Any) -> None:
    raise PromotionRefused(
        "experimental predictions cannot be promoted to the production cache before G3 approval"
    )
