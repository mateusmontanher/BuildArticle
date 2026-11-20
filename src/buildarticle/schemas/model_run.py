"""``ModelRun``: identity and reproducibility metadata of one model configuration (spec 14.4).

State separation (spec 14.4, "two kinds of state that are NOT interchangeable"):
the factual *event history* lives in ``StudentEvent`` records; *model-specific state*
(personal weights of P, embedding caches, prompt/runtime caches) is derived from it
and is not interchangeable between models. This contract therefore has no student
history and no model-state field: it only says *which* model produced a snapshot.
There is intentionally no shared "student state" type.

``config_hash`` is the SHA-256 of the canonical JSON of ``config_snapshot``
(sorted keys, compact separators, UTF-8, NaN/Infinity rejected), and the validator
checks it, so a run cannot claim a hash that does not match its config.
``config_snapshot`` is deep-frozen after validation (read-only mappings and tuples)
and serialises back to plain dicts and lists, so the hash cannot go stale. The
``environment.libraries`` mapping is not covered by the hash and stays a plain dict.
"""

import hashlib
import json
from collections.abc import Mapping
from types import MappingProxyType
from typing import Annotated, Any, Self

from pydantic import AfterValidator, JsonValue, PlainSerializer, StringConstraints, model_validator

from buildarticle.schemas.common import (
    AwareTimestamp,
    ContractModel,
    ModelFamily,
    NonNegativeInt,
    Text,
)
from buildarticle.schemas.ids import ModelId, ModelRunId, VersionTag

Sha256Hex = Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{64}$")]


def _freeze(value: Any) -> Any:
    """Deep-freeze parsed JSON: dict -> read-only mapping, list -> tuple."""
    if isinstance(value, Mapping):
        return MappingProxyType({key: _freeze(item) for key, item in value.items()})
    if isinstance(value, list | tuple):
        return tuple(_freeze(item) for item in value)
    return value


def _thaw(value: Any) -> Any:
    """Inverse of ``_freeze``: plain dicts and lists, ready for JSON."""
    if isinstance(value, Mapping):
        return {key: _thaw(item) for key, item in value.items()}
    if isinstance(value, list | tuple):
        return [_thaw(item) for item in value]
    return value


FrozenJsonObject = Annotated[
    Mapping[str, JsonValue],
    AfterValidator(_freeze),
    PlainSerializer(_thaw, return_type=dict[str, JsonValue]),
]
"""JSON object that is read-only after validation and serialises as a plain dict."""


def compute_config_hash(config: Mapping[str, JsonValue]) -> str:
    """SHA-256 hex digest of the canonical JSON form of ``config``."""
    canonical = json.dumps(
        _thaw(config), sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


class EnvironmentInfo(ContractModel):
    python_version: Text
    platform: Text
    libraries: dict[str, str] = {}
    """Library name -> version (treat as read-only)."""


class ModelRun(ContractModel):
    model_run_id: ModelRunId
    model_id: ModelId
    family: ModelFamily
    model_version: VersionTag
    created_at: AwareTimestamp
    config_hash: Sha256Hex
    config_snapshot: FrozenJsonObject
    """Deep-frozen copy of the configuration used: nested objects are read-only mappings
    and lists are tuples, so ``config_hash`` cannot go stale."""
    seed: NonNegativeInt | None = None
    environment: EnvironmentInfo
    notes: Text | None = None

    @model_validator(mode="after")
    def _check_hash(self) -> Self:
        try:
            expected = compute_config_hash(self.config_snapshot)
        except ValueError as exc:  # NaN/Infinity in the config
            raise ValueError(f"config_snapshot is not canonical JSON: {exc}") from exc
        if expected != self.config_hash:
            raise ValueError("config_hash does not match the SHA-256 of config_snapshot")
        return self
