"""Read-only C0 verification with a separate raw SLAM/STAPLE reader and SHA-256 oracle."""

import argparse
import gzip
import hashlib
import json
import re
import sqlite3
import unicodedata
from collections import Counter
from collections.abc import Iterator
from functools import lru_cache
from pathlib import Path
from typing import Any


def require(condition: bool, detail: str) -> None:
    if not condition:
        raise ValueError(detail)


def digest(path: Path) -> str:
    with path.open("rb") as source:
        return hashlib.file_digest(source, "sha256").hexdigest()


def norm(value: str) -> str:
    value = unicodedata.normalize("NFC", value).replace("\r\n", "\n").replace("\r", "\n")
    return "\n".join(" ".join(re.findall(r"[^ \t]+", line)) for line in value.split("\n")).strip()


@lru_cache(maxsize=65536)
def expected(
    source: str,
    target: str,
    fmt: str,
    prompt: str | None,
    refs: tuple[str, ...],
    kind: str,
) -> str:
    texts = tuple(map(norm, refs))
    if kind == "accepted_translations":
        texts = tuple(sorted(set(texts)))
    payload = {
        "exercise_type": fmt,
        "identity_schema_version": "item-v1",
        "normalizer_version": "normalizer-v1",
        "prompt_normalized": norm(prompt) if prompt is not None else None,
        "reference_kind": kind,
        "reference_material_normalized": texts if refs else None,
        "source_language": source,
        "target_language": target,
        "task_context_normalized": None,
    }
    wire = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(wire.encode()).hexdigest()


def blocks(path: Path) -> Iterator[tuple[int, list[str]]]:
    with path.open(encoding="utf-8") as file:
        start = 0
        block: list[str] = []
        for number, line in enumerate(file, 1):
            if line.strip():
                if not block:
                    start = number
                block.append(line.rstrip("\r\n"))
            elif block:
                yield start, block
                block = []
        if block:
            yield start, block


def slam_source(
    path: Path,
    track: str,
) -> Iterator[tuple[int, str, str, bool]]:
    learned, base = track.split("_")
    for number, block in blocks(path):
        prompt = block.pop(0)[len("# prompt:") :] if block[0].startswith("# prompt:") else None
        fmt = next(part[7:] for part in block[0].split() if part.startswith("format:"))
        native = block[1].split()[0][:10]
        refs = tuple(line.split()[1] for line in block[1:])
        yield (
            number,
            native,
            expected(
                learned if fmt == "listen" else base,
                learned,
                fmt,
                prompt,
                refs,
                "ordered_reference_tokens",
            ),
            bool(prompt),
        )


def staple_gold(
    root: Path,
    track: str,
    files: list[sqlite3.Row],
) -> Iterator[tuple[str, Iterator[tuple[int, str, str, bool]]]]:
    verified: dict[tuple[str, str, str], str] = {}
    src, dst = track.split("_")

    def gold(path: Path, part: str) -> Iterator[tuple[int, str, str, bool]]:
        for pos, lines in blocks(path):
            native, prompt = lines[0].removeprefix("prompt_").split("|", 1)
            refs = tuple(line.rsplit("|", 1)[0] for line in lines[1:])
            item = expected(src, dst, "translation", prompt, refs, "accepted_translations")
            verified[part, native, prompt] = item
            yield pos, native, item, True

    def blind(path: Path, part: str) -> Iterator[tuple[int, str, str, bool]]:
        with path.open(encoding="utf-8") as handle:
            for pos, line in enumerate(handle, 1):
                if line.strip():
                    native, prompt = line.rstrip("\r\n").removeprefix("prompt_").split("|", 1)
                    item = verified.get((part, native, prompt))
                    yield (
                        pos,
                        native,
                        item
                        or expected(src, dst, "translation", prompt, (), "accepted_translations"),
                        item is not None,
                    )

    for row in files:
        path = row["source_file"]
        reader = blind if path.endswith(".prompts.txt") else gold
        yield path, reader(root / path, row["partition"])


def compare(
    db: sqlite3.Connection,
    dataset: str,
    track: str,
    path: str,
    source_rows: Iterator[tuple[int, str, str, bool]],
) -> int:
    mapped = db.execute(
        """
        SELECT line_number, source_id, evidence_hash, mapping_status, item_hash
        FROM source_item_map WHERE dataset=? AND track=? AND partition=?
        AND source_file=? AND source_digest=(SELECT min(source_digest) FROM source_item_map
            WHERE dataset=? AND track=? AND partition=? AND source_file=?)
        ORDER BY line_number
    """,
        (dataset, track, partition(path), path, dataset, track, partition(path), path),
    )
    count = 0
    for got, (line, native, key, eligible) in zip(mapped, source_rows, strict=True):
        require(tuple(got)[:3] == (line, native, key), f"evidence mismatch at {path}:{line}")
        status = "classifiable" if eligible else "insufficient_evidence"
        require(
            got["mapping_status"] == status and got["item_hash"] == (key if eligible else None),
            f"unexpected mapping status at {path}:{line}",
        )
        count += 1
    return count


def partition(path: str) -> str:
    name = Path(path).name
    return name.split(".")[-1] if ".slam." in name else name.split(".")[0]


def read_json(path: Path) -> dict[str, Any]:
    result: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
    return result


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--data", type=Path, default=Path("data"))
    parser.add_argument("--sources", type=Path, default=Path("datasets"))
    parser.add_argument("--output", type=Path, default=Path("data/processed/m1_1_c0"))
    args = parser.parse_args()
    uri = (args.output / "identity-v1.sqlite3").resolve().as_uri() + "?mode=ro"
    db = sqlite3.connect(uri, uri=True)
    db.row_factory = sqlite3.Row
    manifest = read_json(args.output / "metrics-v1.json")
    inventory = read_json(args.data / "manifests/source-inventory.json")
    entries = read_json(args.data / "manifests/canonical-sources.json")["entries"]
    for source in inventory["files"]:
        require(digest(args.sources / source["path"]) == source["sha256"], source["path"])
    expected_paths = {
        entry["path"]
        for entry in entries
        if (entry["role"], entry["status"])
        in {
            ("slam_instances", "INGEST"),
            ("staple_gold", "INGEST"),
            ("staple_gold", "NOT_NEEDED"),
            ("staple_prompts", "NOT_NEEDED"),
        }
    }
    observed_paths = {
        row[0] for row in db.execute("SELECT DISTINCT source_file FROM source_item_map")
    }
    require(expected_paths == observed_paths, "mapped source coverage")
    require(db.execute("PRAGMA quick_check").fetchone()[0] == "ok", "SQLite quick check")
    require(not db.execute("PRAGMA foreign_key_check").fetchone(), "SQLite foreign keys")
    for item_hash, payload in db.execute("SELECT item_hash,payload FROM canonical_items"):
        require(hashlib.sha256(payload.encode()).hexdigest() == item_hash, "payload digest")
    files = db.execute("""
        SELECT DISTINCT dataset,track,source_file,partition FROM source_item_map
        ORDER BY dataset,track,source_file LIKE '%.prompts.txt',source_file
    """).fetchall()
    counts: Counter[str] = Counter()
    for dataset, track in sorted({(row["dataset"], row["track"]) for row in files}):
        scoped = [r for r in files if (r["dataset"], r["track"]) == (dataset, track)]
        if dataset == "slam":
            for row in scoped:
                path = row["source_file"]
                counts[f"{dataset}/{track}"] += compare(
                    db,
                    dataset,
                    track,
                    path,
                    slam_source(args.sources / path, track),
                )
        else:
            for path, source in staple_gold(args.sources, track, scoped):
                counts[f"{dataset}/{track}"] += compare(db, dataset, track, path, source)
        require(
            counts[f"{dataset}/{track}"]
            == manifest["metrics"][f"{dataset}/{track}"]["source_record_count"],
            "raw counts versus metrics",
        )
        print(dataset, track, counts[f"{dataset}/{track}"], flush=True)
    split = read_json(args.data / "manifests/split-v1.json")
    require(
        digest(args.data / "manifests" / split["csv_file"]) == split["csv_sha256"], "split digest"
    )
    for track, expected_count in manifest["prepared_events_m1"].items():
        attempt_ids = {
            row[0]
            for row in db.execute(
                "SELECT event_id FROM source_item_map WHERE dataset='slam' AND track=?",
                (track,),
            )
        }
        with gzip.open(args.data / f"processed/slam/events/{track}.jsonl.gz", "rb") as events:
            count = 0
            for line in events:
                event = json.loads(line)
                require(event["target_content"] is None, "unexpected historical target_content")
                attempt_ids.remove(event["event_id"])
                count += 1
            require(count == expected_count, f"{track}: prepared event count")
    require(
        db.execute(
            """SELECT count(*) FROM label_cache
               WHERE taxonomy_version=? AND annotation_protocol_version=?""",
            (manifest["taxonomy_version"], manifest["annotation_protocol_version"]),
        ).fetchone()[0]
        == 0,
        "unexpected labels in the frozen C0 namespace",
    )
    require(manifest["provider_calls"] == 0 and not manifest["paid_calls_enabled"], "paid calls")
    print(f"PASS. {sum(counts.values()):,} raw records checked, {len(inventory['files'])} digests.")
    db.close()


if __name__ == "__main__":
    main()
