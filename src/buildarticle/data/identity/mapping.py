"""Stream verified M1 inputs into a C0 provenance map."""

import gzip
import json
import sqlite3
from collections import Counter
from collections.abc import Iterator
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any

from buildarticle.data.identity.canonicalization import (
    IDENTITY_VERSION,
    NORMALIZER_VERSION,
    CanonicalItem,
    Evidence,
    canonicalize_item,
)
from buildarticle.data.taxonomy.staple import read_gold, sha256_of


def read_json(path: Path) -> dict[str, Any]:
    result: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
    return result


def rows(path: Path) -> Iterator[dict[str, Any]]:
    with gzip.open(path, "rt", encoding="utf-8") as stream:
        for line in stream:
            yield json.loads(line)


def verify(path: Path, digest: str) -> None:
    if sha256_of(path) != digest:
        raise ValueError(f"SHA-256 mismatch: {path}")


@dataclass(frozen=True)
class Source:
    dataset: str
    track: str
    partition: str
    path: str
    digest: str

    def row(
        self,
        line: int,
        source_id: str,
        item: CanonicalItem,
        *,
        legacy: str | None = None,
        event: str | None = None,
        outcome: int | None = None,
        evidence: str,
    ) -> tuple[object, ...]:
        return (
            self.dataset,
            self.track,
            self.partition,
            self.path,
            self.digest,
            line,
            source_id,
            legacy,
            item.item_hash if item.status == "classifiable" else None,
            item.item_hash,
            item.status,
            evidence,
            event,
            outcome,
        )


INSERT_MAPPING = """
    INSERT INTO source_item_map(
        dataset,track,partition,source_file,source_digest,line_number,source_id,
        legacy_item,item_hash,evidence_hash,mapping_status,evidence_used,event_id,outcome
    ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)
"""


def insert_item(db: sqlite3.Connection, item: CanonicalItem) -> None:
    db.execute(
        """INSERT INTO canonical_items(item_hash,payload,identity_schema_version,
           normalizer_version,status,reason) VALUES (?,?,?,?,?,?)
           ON CONFLICT(item_hash) DO NOTHING""",
        (
            item.item_hash,
            item.payload,
            IDENTITY_VERSION,
            NORMALIZER_VERSION,
            item.status,
            item.reason,
        ),
    )
    stored = db.execute(
        "SELECT payload,status FROM canonical_items WHERE item_hash=?", (item.item_hash,)
    ).fetchone()
    if tuple(stored) != (item.payload, item.status):
        raise ValueError("same hash has conflicting canonical evidence")


def slam_rows(
    db: sqlite3.Connection,
    base: Path,
    track: str,
    facts: dict[str, Any],
) -> Iterator[tuple[object, ...]]:
    outputs = facts["outputs"]
    items_path = base / outputs["items"]["path"]
    exercises_path = base / outputs["exercises"]["path"]
    for name, path in (("items", items_path), ("exercises", exercises_path)):
        verify(path, outputs[name]["sha256"])
    items = {row["item_key"]: row for row in rows(items_path)}
    if len(items) != outputs["items"]["rows"]:
        raise ValueError(f"{track}: M1 item totals disagree")
    learned, companion = track.split("_")
    sources = {
        name: Source("slam", track, name, part["file"], part["sha256"])
        for name, part in facts["partitions"].items()
        if part.get("file")
    }

    @lru_cache(maxsize=65536)
    def item_for(key: str, prompt: str | None) -> CanonicalItem:
        row = items[key]
        fmt = row["format"]
        reference = tuple(token["word"] for token in row["tokens"])
        item = canonicalize_item(
            Evidence(
                learned if fmt == "listen" else companion,
                learned,
                fmt,
                prompt,
                reference,
                "ordered_reference_tokens",
            )
        )
        insert_item(db, item)
        return item

    counts: Counter[str] = Counter()
    for event in rows(exercises_path):
        key = event["item_key"]
        if event["track"] != track or event["format"] != items[key]["format"]:
            raise ValueError(f"{track}: inconsistent event item context")
        source = sources[event["partition"]]
        if (event["source_file"], event["source_sha256"]) != (source.path, source.digest):
            raise ValueError(f"{track}: inconsistent exercise provenance")
        counts[source.partition] += 1
        yield source.row(
            event["line_offset"],
            event["native_exercise_id"],
            item_for(key, event["item_prompt"]),
            legacy=key,
            event=event["attempt_id"],
            outcome=event["y_exercise"],
            evidence="instance_prompt+ordered_reference_tokens+format",
        )
    expected = {p: facts["partitions"][p]["blocks"] for p in sources}
    if counts != expected or sum(counts.values()) != outputs["exercises"]["rows"]:
        raise ValueError(f"{track}: M1 exercise totals disagree")


def staple_rows(
    db: sqlite3.Connection, root: Path, entries: list[dict[str, Any]]
) -> Iterator[tuple[object, ...]]:
    gold: dict[tuple[str, str, str, str], CanonicalItem | None] = {}
    for entry in entries:
        if entry["role"] != "staple_gold" or entry["status"] not in {"INGEST", "NOT_NEEDED"}:
            continue
        source = Source(
            "staple", entry["track"], entry["partition"], entry["path"], entry["sha256"]
        )
        src, dst = source.track.split("_")
        for block in read_gold(root / source.path):
            item = canonicalize_item(
                Evidence(
                    src,
                    dst,
                    "translation",
                    block.prompt_text,
                    tuple(text for text, _ in block.alternatives),
                    "accepted_translations",
                )
            )
            key = (source.track, source.partition, block.prompt_id, block.prompt_text)
            if key not in gold:
                gold[key] = item
            elif gold[key] != item:
                gold[key] = None
            insert_item(db, item)
            yield source.row(
                block.line_number, block.prompt_id, item, evidence="gold_prompt+translations"
            )
    for entry in entries:
        if entry["role"] != "staple_prompts" or entry["status"] != "NOT_NEEDED":
            continue
        source = Source(
            "staple", entry["track"], entry["partition"], entry["path"], entry["sha256"]
        )
        src, dst = source.track.split("_")
        with (root / source.path).open(encoding="utf-8") as stream:
            for number, line in enumerate(stream, 1):
                if not line.strip():
                    continue
                head, sep, prompt = line.rstrip("\r\n").partition("|")
                if not sep or not head.startswith("prompt_"):
                    raise ValueError(f"{source.path}:{number}: malformed STAPLE prompt")
                native = head.removeprefix("prompt_")
                item_from_gold = gold.get((source.track, source.partition, native, prompt))
                evidence = "blind_prompt+verified_gold"
                if item_from_gold is None:
                    item_from_gold = canonicalize_item(
                        Evidence(src, dst, "translation", prompt, None, "accepted_translations")
                    )
                    insert_item(db, item_from_gold)
                    evidence = "blind_prompt_only"
                yield source.row(number, native, item_from_gold, evidence=evidence)


def quarantine_conflicts(db: sqlite3.Connection) -> None:
    """Keep occurrences independent and exclude IDs with conflicting evidence in one partition."""
    db.execute("""
        CREATE INDEX IF NOT EXISTS source_id_idx
        ON source_item_map(dataset,track,partition,source_id,evidence_hash)
    """)
    conflicts = db.execute("""
        SELECT dataset,track,partition,source_id FROM source_item_map
        WHERE evidence_used <> 'blind_prompt_only'
        GROUP BY dataset,track,partition,source_id HAVING count(DISTINCT evidence_hash)>1
    """).fetchall()
    db.executemany(
        """
        UPDATE source_item_map SET mapping_status='ambiguous_identity', item_hash=NULL
        WHERE dataset=? AND track=? AND partition=? AND source_id=?
    """,
        conflicts,
    )
    db.execute("CREATE UNIQUE INDEX IF NOT EXISTS event_idx ON source_item_map(event_id)")
    db.execute("CREATE INDEX IF NOT EXISTS mapped_item_idx ON source_item_map(item_hash)")
    db.execute("""
        UPDATE canonical_items SET status='ambiguous_identity', reason='only_conflicting_source_ids'
        WHERE status='classifiable' AND NOT EXISTS (
            SELECT 1 FROM source_item_map WHERE item_hash=canonical_items.item_hash
        )
    """)
