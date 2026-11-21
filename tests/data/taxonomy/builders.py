"""Synthetic builders for taxonomy tests. Nothing here is real SLAM or STAPLE data."""

from __future__ import annotations

from pathlib import Path

from buildarticle.data.taxonomy.models import ItemContent, Taxonomy, TokenContent

REPO_ROOT = Path(__file__).resolve().parents[3]
TAXONOMY_PATH = REPO_ROOT / "data" / "taxonomy" / "taxonomy-v1.json"

Tok = tuple[str, str, str, str, int]


def load_real_taxonomy() -> Taxonomy:
    """The frozen design taxonomy (a small tracked JSON of definitions and aggregate counts)."""
    return Taxonomy.model_validate_json(TAXONOMY_PATH.read_text(encoding="utf-8"))


def item(
    track: str,
    tokens: list[Tok],
    key: str = "k",
    fmt: str | None = "reverse_tap",
    prompt: str | None = None,
) -> ItemContent:
    return ItemContent(
        item_key=key,
        track=track,
        format=fmt,
        prompt_text=prompt,
        tokens=tuple(
            TokenContent(word=w, pos=p, morph=m, dep_label=d, dep_head=h)
            for w, p, m, d, h in tokens
        ),
    )


def sentence_key_tokens(words: list[str]) -> list[Tok]:
    """Featureless tokens (pos X): a sentence the rules cannot classify."""
    return [(w, "X", "", "dep", 0) for w in words]
