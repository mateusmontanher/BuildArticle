"""Byte-deterministic JSON-lines IO and the annotation-table contract validator.

``write_jsonl_gz`` writes gzip with ``mtime=0`` and an empty file name, canonical JSON (sorted
keys, compact separators, ASCII escapes, LF) so a rerun on unchanged input is byte-identical.
"""

from __future__ import annotations

import gzip
import io
import json
from collections.abc import Iterable, Iterator
from pathlib import Path
from typing import Any

from buildarticle.data.taxonomy.models import AnnotationRow, ItemRow, Taxonomy


def canonical_json(obj: Any) -> str:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=True)


def write_jsonl_gz(path: Path, rows: Iterable[dict[str, Any]]) -> int:
    """Write rows as canonical JSONL inside a deterministic gzip. Returns the row count."""
    path.parent.mkdir(parents=True, exist_ok=True)
    count = 0
    with (
        path.open("wb") as raw,
        gzip.GzipFile(filename="", mode="wb", fileobj=raw, mtime=0, compresslevel=6) as gz,
    ):
        text = io.TextIOWrapper(gz, encoding="utf-8", newline="\n")
        for row in rows:
            text.write(canonical_json(row))
            text.write("\n")
            count += 1
        text.flush()
        text.detach()
    return count


def read_jsonl_gz(path: Path) -> Iterator[dict[str, Any]]:
    with gzip.open(path, "rt", encoding="utf-8") as handle:
        for line in handle:
            if line.strip():
                row = json.loads(line)
                if not isinstance(row, dict):
                    raise ValueError(f"{path}: JSONL row is not an object")
                yield row


def write_text_lf(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(text.replace("\r\n", "\n").encode("utf-8"))


def iter_item_rows(path: Path) -> Iterator[ItemRow]:
    """Stream the SLAM item table (Agent P contract); extra activity fields are ignored."""
    for row in read_jsonl_gz(path):
        yield ItemRow.model_validate(row)


def annotation_to_dict(row: AnnotationRow) -> dict[str, Any]:
    return {
        "item_key": row.item_key,
        "track": row.track,
        "taxonomy_version": row.taxonomy_version,
        "annotator_id": row.annotator_id,
        "status": row.status,
        "tags": [{"subject": t.subject, "confidence": round(t.confidence, 4)} for t in row.tags],
        "offline_training_subject": row.offline_training_subject,
        "low_confidence": row.low_confidence,
        "evidence": list(row.evidence),
    }


def write_annotations(path: Path, rows: Iterable[AnnotationRow]) -> int:
    """Write the annotation table. Rows must already be sorted by item_key and unique."""
    previous: str | None = None

    def checked() -> Iterator[dict[str, Any]]:
        nonlocal previous
        for row in rows:
            if previous is not None and row.item_key <= previous:
                raise ValueError(
                    f"annotation rows must be strictly sorted by item_key: "
                    f"{row.item_key!r} after {previous!r}"
                )
            previous = row.item_key
            yield annotation_to_dict(row)

    return write_jsonl_gz(path, checked())


def read_annotations(path: Path) -> Iterator[AnnotationRow]:
    for row in read_jsonl_gz(path):
        yield AnnotationRow.model_validate(row)


def validate_annotation_table(
    rows: Iterable[AnnotationRow], taxonomy: Taxonomy, expected_keys: set[str] | None = None
) -> list[str]:
    """Contract checks beyond the model: order, uniqueness, known subjects, rank tie-break."""
    problems: list[str] = []
    ranks = taxonomy.rank_of()
    seen: set[str] = set()
    previous: str | None = None
    for row in rows:
        if previous is not None and row.item_key <= previous:
            problems.append(f"not strictly sorted at {row.item_key}")
        previous = row.item_key
        if row.item_key in seen:
            problems.append(f"duplicate item_key {row.item_key}")
        seen.add(row.item_key)
        if row.taxonomy_version != taxonomy.taxonomy_version:
            problems.append(f"{row.item_key}: taxonomy_version {row.taxonomy_version}")
        for tag in row.tags:
            if tag.subject not in ranks:
                problems.append(f"{row.item_key}: unknown subject {tag.subject}")
        if row.tags and row.offline_training_subject is not None:
            best = max(row.tags, key=lambda t: (t.confidence, -ranks.get(t.subject, 10**9)))
            if best.subject != row.offline_training_subject:
                problems.append(f"{row.item_key}: offline subject is not the top tag")
    if expected_keys is not None:
        missing = expected_keys - seen
        extra = seen - expected_keys
        if missing:
            problems.append(f"{len(missing)} item keys missing from the annotation table")
        if extra:
            problems.append(f"{len(extra)} unexpected item keys in the annotation table")
    return problems
