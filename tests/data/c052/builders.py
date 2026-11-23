"""Shared synthetic fixtures for the C0.5.2 tests. No network, no real data."""

import json
import sqlite3
from pathlib import Path
from typing import Any

from buildarticle.data import jev_adapter as jev
from buildarticle.data.c052.taxonomy import Crosswalk, Taxonomy
from buildarticle.data.identity.canonicalization import (
    CanonicalItem,
    Evidence,
    canonical_json,
    canonicalize_item,
)
from buildarticle.data.label_cache import SCHEMA

TAXONOMY_PATH = Path("data/taxonomy/pedagogical-hierarchical-c0.5.2-v1.json")
CROSSWALK_PATH = Path("data/taxonomy/pedagogical-crosswalk-c0.5-to-c0.5.2-v1.json")
OLD_PATH = Path("data/taxonomy/pedagogical-c0_5-provisional-v1.json")

SLAM = canonicalize_item(
    Evidence(
        "es",
        "en",
        "reverse_translate",
        "¿Dónde estás?",
        ("Where", "are", "you"),
        "ordered_reference_tokens",
    )
)
STAPLE = canonicalize_item(
    Evidence(
        "en",
        "pt",
        "translation",
        "i was working until noon yesterday.",
        tuple(f"eu estava a trabalhar até meio-dia {i}." for i in range(12)),
        "accepted_translations",
    )
)


def open_db(path: Path) -> sqlite3.Connection:
    """A real label-cache schema on a temp file; the caller keeps the connection alive."""
    db = sqlite3.connect(path)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys = ON")
    db.executescript(SCHEMA)
    return db


def taxonomy() -> Taxonomy:
    return Taxonomy.read(TAXONOMY_PATH)


def crosswalk() -> Crosswalk:
    return Crosswalk.read(CROSSWALK_PATH)


def old_taxonomy() -> jev.Taxonomy:
    return jev.Taxonomy.read(OLD_PATH)


def reply(
    body: bytes,
    noul: dict[str, float] | None = None,
    choice: dict[str, str] | None = None,
    *,
    default: float = 0.05,
    tokens: int = 100,
) -> jev.Reply:
    """A schema-valid provider answer. ``noul`` maps question IDs to probabilities."""
    noul = noul or {}
    choice = choice or {}
    answers: dict[str, Any] = {}
    for qid, spec in json.loads(body)["questions"].items():
        if spec["type"] == "noul":
            answers[qid] = {"type": "noul", "noul": noul.get(qid, default)}
            continue
        options = list(spec["criteria"])
        picked = choice.get(qid, options[0])
        rest = (1 - 0.8) / (len(options) - 1) if len(options) > 1 else 0.0
        probs = {o: (0.8 if o == picked else rest) for o in options}
        if len(options) == 1:
            probs = {options[0]: 1.0}
        answers[qid] = {
            "type": "choice",
            "choice": picked,
            "confidence": 0.7,
            "probabilities": probs,
        }
    return jev.Reply(
        canonical_json(
            {
                "model": jev.MODEL,
                "answers": answers,
                "usage": {"input_tokens": tokens, "output_tokens": 9},
            }
        ).encode(),
        "mock-req",
    )


def item_payload(item: CanonicalItem) -> str:
    return item.payload
