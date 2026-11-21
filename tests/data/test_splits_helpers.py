"""Shared synthetic fixtures for the split tests (no real data, no tests in this module)."""

from __future__ import annotations

import hashlib
from pathlib import Path

from buildarticle.config import load_config
from buildarticle.config.schema import ProjectConfig
from buildarticle.data.splits import (
    BuiltSplit,
    IndexRow,
    InventoryRef,
    build_split,
)

TRACKS = ("en_es", "es_en", "fr_en")
INVENTORY = InventoryRef(
    path="data/manifests/source-inventory.json", source_tree_sha256="a" * 64, config_hash="b" * 64
)


def user_key(name: str) -> str:
    return hashlib.sha256(f"synthetic-raw-user|{name}".encode()).hexdigest()


def make_index(
    counts: dict[str, int],
    *,
    shared: dict[tuple[str, str], int] | None = None,
    incomplete: tuple[str, ...] = ("es_en",),
) -> list[IndexRow]:
    """Index rows: ``counts[track]`` users per track plus ``shared[(a, b)]`` users in both."""
    rows: list[IndexRow] = []

    def add(name: str, track: str, ordinal: int) -> None:
        rows.append(
            IndexRow(
                student_id=f"{track}-{name}",
                track=track,
                user_key=user_key(name),
                partitions_present=("dev", "test") if track in incomplete else ("train", "dev"),
                history_complete=track not in incomplete,
                n_exercises={"train": 10 + ordinal % 90, "dev": 1 + ordinal % 7},
                first_days=float(ordinal % 5),
                last_days=float(10 + ordinal % 19),
            )
        )

    for track, n in counts.items():
        for i in range(n):
            add(f"{track}-u{i}", track, i)
    for (a, b), n in (shared or {}).items():
        for i in range(n):
            add(f"{a}+{b}-s{i}", a, i)
            add(f"{a}+{b}-s{i}", b, i + 1)
    return rows


def default_config() -> ProjectConfig:
    return load_config()


def build(rows: list[IndexRow], *, seed: int | None = None) -> BuiltSplit:
    return build_split(
        rows,
        config=default_config(),
        inventory=INVENTORY,
        index_label="data/interim/slam/students.jsonl.gz",
        seed=seed,
    )


def write_index_gz(path: Path, rows: list[IndexRow]) -> None:
    import gzip
    import json

    with gzip.open(path, "wt", encoding="utf-8") as handle:
        for row in rows:
            handle.write(json.dumps(row.model_dump(mode="json"), sort_keys=True) + "\n")
