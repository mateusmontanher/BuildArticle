"""Verified Policy B metadata and guarded provider stream adapter for G6.

Physical reads include bytes from mixed partitions. Only the projection core may
interpret outcome fields, after verifying both the student and event. Results must
be written transactionally: final reconciliation happens at iterator exhaustion.
"""

import csv
import gzip
import hashlib
import json
from collections import Counter
from collections.abc import Iterator
from contextlib import ExitStack
from dataclasses import dataclass
from pathlib import Path
from typing import BinaryIO

from buildarticle.data.c064 import outcome_guard
from buildarticle.data.c064.g5.access import iter_train_events
from buildarticle.data.c064.g6.reader import ByteBlock, Event, ProjectionError, project_blocks
from buildarticle.data.c064.g52r import partition


@dataclass(frozen=True, slots=True)
class Membership:
    students: dict[str, str]
    provider: dict[str, str]
    replay_order: dict[str, int]


def _sha(path: Path) -> str:
    return outcome_guard.file_fingerprint(path)[1]


def load_membership() -> Membership:
    """Verify approved manifest, split and event mappings without reading outcomes."""
    manifest = json.loads(partition.MANIFEST.read_text(encoding="utf-8"))
    fingerprint = manifest["semantic_fingerprint"]["value"]
    payload = {k: v for k, v in manifest.items() if k not in ("semantic_fingerprint", "operational")}
    digest = hashlib.sha256(json.dumps(payload, sort_keys=True, separators=(",", ":"),
                                       ensure_ascii=False, allow_nan=False).encode()).hexdigest()
    if (digest != fingerprint
            or fingerprint != "82fa25f58cdb7f76ed4d20d878e050544813ac57f4e867551fdbacab52aa8e7d"
            or manifest["status"] != partition.STATUS):
        raise ProjectionError("partition manifest invalid")
    if manifest["contract"]["policy"] != "B":
        raise ProjectionError("partition is not Policy B")
    split_path = outcome_guard.ROOT / "data/manifests/split-v1.csv"
    if _sha(split_path) != manifest["contract"]["partition_of_record"]["csv_sha256"]:
        raise ProjectionError("split fingerprint mismatch")
    table_info = manifest["restricted_table"]
    table_path = partition.RESTRICTED_TABLE
    if _sha(table_path) != table_info["sha256"]:
        raise ProjectionError("training membership fingerprint mismatch")
    split: dict[str, str] = {}
    with split_path.open(encoding="utf-8", newline="") as handle:
        for row in csv.DictReader(handle):
            if row["track"] == "en_es":
                if row["student_ref"] in split:
                    raise ProjectionError("duplicate split student")
                split[row["student_ref"]] = row["split"]
    students: dict[str, str] = {}
    provider: dict[str, str] = {}
    order: dict[str, int] = {}
    with gzip.open(table_path, "rt", encoding="utf-8", newline="") as handle:
        rows = csv.DictReader(handle)
        if tuple(rows.fieldnames or ()) != partition.TABLE_COLUMNS:
            raise ProjectionError("invalid membership schema")
        for row in rows:
            event, ref = row["event_id"], row["student_ref"]
            if event in students or row["project_split"] != "train" or split.get(ref) != "train":
                raise ProjectionError("invalid training membership")
            if row["provider_split"] not in partition.PROVIDER_SPLITS:
                raise ProjectionError("invalid provider provenance")
            students[event], provider[event] = ref, row["provider_split"]
            order[event] = int(row["replay_order"])
    observed: set[str] = set()
    for event in iter_train_events():
        if (event.event_id in observed or students.get(event.event_id) != event.student_id
                or provider.get(event.event_id) != event.original_split):
            raise ProjectionError("G1 and Policy B membership disagree")
        observed.add(event.event_id)
    if observed != students.keys() or len(students) != table_info["rows"]:
        raise ProjectionError("training event reconciliation failure")
    if len(set(students.values())) != manifest["counts"]["students_by_project_split"]["train"]:
        raise ProjectionError("training student reconciliation failure")
    return Membership(students, provider, order)


def _blocks(handle: BinaryIO) -> Iterator[ByteBlock]:
    prompt: bytes | None = None
    header: dict[str, str] | None = None
    tokens: list[bytes] = []
    for raw in handle:
        line = raw.rstrip(b"\r\n")
        if not line.strip():
            if header is not None:
                yield ByteBlock(prompt, header, tokens)
                prompt, header, tokens = None, None, []
        elif line.startswith(b"# prompt:"):
            prompt = line[len(b"# prompt:"):]
        elif line.startswith(b"# user:"):
            if header is not None:
                raise ProjectionError("duplicate block header")
            header = dict(part.decode("utf-8").split(":", 1) for part in line[2:].split())
        elif line.startswith(b"#") or header is None:
            raise ProjectionError("invalid provider block")
        else:
            tokens.append(line)
    if header is not None:
        yield ByteBlock(prompt, header, tokens)


def _iter_authorized() -> Iterator[tuple[str, Event]]:
    """Internal stream; reconcile fully before committing output."""
    membership = load_membership()
    observed: set[str] = set()
    counts: Counter[str] = Counter()
    for part in partition.PROVIDER_SPLITS:
        with ExitStack() as stack:
            path = outcome_guard.ROOT / "datasets" / f"en_es.slam.20190204.{part}"
            allowed = {event for event, provider in membership.provider.items() if provider == part}
            with outcome_guard.outcome_audit():
                source = stack.enter_context(outcome_guard._g6_source_open(path))
                keys = (stack.enter_context(outcome_guard._g6_source_open(Path(f"{path}.key")))
                        if part != "train" else None)
            lines = (line.rstrip(b"\r\n") for line in keys if line.strip()) if keys else None
            events = project_blocks(_blocks(source), membership.students,
                                    key_lines=lines, allowed_events=allowed)
            while True:
                with outcome_guard.outcome_audit():
                    event = next(events, None)
                if event is None:
                    break
                if event.event_id in observed:
                    raise ProjectionError("duplicate event across source partitions")
                observed.add(event.event_id)
                counts[part] += 1
                yield part, event
    if observed != membership.students.keys():
        raise ProjectionError("source events do not reconcile with authorized membership")
