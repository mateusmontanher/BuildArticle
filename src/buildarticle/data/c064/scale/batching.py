"""Deterministic, language-homogeneous batches of at most 25 unique prompts with stable batch identities."""

from typing import Any

from buildarticle.data.c064.scale import common as c
from buildarticle.data.c064.scale.protocol import BATCH_SIZE

SEED_PREFIX = "c064-scale-v1"


def phase_seed(phase: str, pass_kind: str = "primary") -> str:
    return f"{SEED_PREFIX}|{phase}|{pass_kind}"


def order_keys(prompt_keys: list[str], seed: str) -> list[str]:
    return sorted(prompt_keys, key=lambda k: c.h(seed, k))


def batch_id(phase: str, pass_kind: str, members: list[str]) -> str:
    return f"{phase}-{pass_kind[:3]}-" + c.h(phase, pass_kind, "|".join(members))[:12]


def plan_batches(
    phase: str,
    prompt_keys: list[str],
    language_of: dict[str, str],
    *,
    pass_kind: str = "primary",
    size: int = BATCH_SIZE,
    seed: str | None = None,
    first_batch: list[str] | None = None,
) -> list[dict[str, Any]]:
    """Stable batches. ``first_batch`` (e.g. the A2 monitored sample) is emitted first and removed from the rest."""
    sd = seed or phase_seed(phase, pass_kind)
    head = list(first_batch or [])
    if head and (len(head) > size or len({language_of[k] for k in head}) != 1):
        raise ValueError("first batch must be language-homogeneous and within the batch size")
    rest = [k for k in prompt_keys if k not in set(head)]
    batches: list[list[str]] = [head] if head else []
    by_lang: dict[str, list[str]] = {}
    for k in order_keys(rest, sd):
        by_lang.setdefault(language_of[k], []).append(k)
    for lang in sorted(by_lang):
        g = by_lang[lang]
        batches += [g[i : i + size] for i in range(0, len(g), size)]
    return [
        {
            "batch_id": batch_id(phase, pass_kind, m),
            "ordinal": i + 1,
            "phase": phase,
            "pass_kind": pass_kind,
            "language": language_of[m[0]],
            "members": m,
        }
        for i, m in enumerate(batches)
    ]
