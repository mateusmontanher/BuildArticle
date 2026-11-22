"""Freeze a small C0.5 sample using the existing student split and C0 identity map."""

import csv
import sqlite3
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

from buildarticle.data.identity.canonicalization import canonical_json, sha256
from buildarticle.data.identity.mapping import read_json, rows, verify
from buildarticle.data.splits import student_ref_of

SEED = 20261122
TRACKS = ("en_es", "fr_en")
POLICY = (
    "study-train + source-train, 12–120 attempts, >=8 unique eligible, "
    ">=2 days and sessions; 5/track"
)
MIN_EVENTS, MAX_EVENTS = 12, 120
MIN_ELIGIBLE = 8
PER_TRACK = 5


def item_link(db: sqlite3.Connection, row: dict[str, Any]) -> sqlite3.Row:
    item: sqlite3.Row | None = db.execute(
        """
        SELECT m.item_hash,m.evidence_hash,m.mapping_status,m.source_id,c.payload,c.reason
        FROM source_item_map m JOIN canonical_items c ON c.item_hash=m.evidence_hash
        WHERE m.event_id=? AND m.dataset='slam' AND m.track=? AND m.partition='train'
        AND m.source_digest=? AND m.line_number=? AND m.source_id=?
        """,
        (
            row["attempt_id"],
            row["track"],
            row["source_sha256"],
            row["line_offset"],
            row["native_exercise_id"],
        ),
    ).fetchone()
    if item is None or sha256(item["payload"]) != item["evidence_hash"]:
        raise ValueError("exercise has no verified C0 link")
    return item


def signature(
    history: list[dict[str, Any]], day: str, mode: str
) -> tuple[tuple[float, int, str], ...]:
    return tuple(sorted((r[day], r["sequence_index"], r[mode]) for r in history))


def freeze(
    data: Path,
    db: sqlite3.Connection,
    *,
    baseline: dict[str, Any] | None = None,
    seed: int = SEED,
) -> dict[str, Any]:
    split = read_json(data / "manifests/split-v1.json")
    split_path = data / "manifests/split-v1.csv"
    verify(split_path, split["csv_sha256"])
    with split_path.open(encoding="utf-8", newline="") as handle:
        train = {
            r["student_ref"]: r["group_key"]
            for r in csv.DictReader(handle)
            if r["split"] == "train" and r["track"] in TRACKS
        }
    manifest = read_json(data / "interim/slam/manifest.json")
    original_c0 = read_json(data / "manifests/m1_1_c0_metrics.json")
    key = db.execute("SELECT fingerprint FROM corpus").fetchone()
    if key is None or key[0] != original_c0["corpus_fingerprint"]:
        raise ValueError("cache differs from the verified C0 snapshot")
    output: dict[str, Any] = {
        "sample_seed": seed,
        "student_selection_policy": POLICY,
        "split_sha256": split["csv_sha256"],
        "corpus_fingerprint": key[0],
        "distributions": {},
        "events": [],
    }
    previous: dict[str, list[dict[str, Any]]] = defaultdict(list)
    if baseline:
        for event in baseline["events"]:
            previous[event["student_alias"]].append(event)
    used_people: set[str] = set()
    selected_people: set[str] = set()
    if baseline:
        output["student_selection_policy"] = (
            POLICY + "; disjoint people; greedy match on length and listening/tap shares"
        )
    for track in TRACKS:
        metadata = manifest["tracks"][track]["outputs"]["exercises"]
        path = data / "interim/slam" / metadata["path"]
        verify(path, metadata["sha256"])
        counts: Counter[str] = Counter()
        histories: dict[str, list[dict[str, Any]]] = defaultdict(list)
        for row in rows(path):
            if row["partition"] != "train":
                continue
            ref = student_ref_of(row["student_id"])
            if ref not in train:
                continue
            counts[ref] += 1
            if counts[ref] <= MAX_EVENTS:
                histories[ref].append(row)
            else:
                histories.pop(ref, None)
        eligible = []
        for ref, history in histories.items():
            days = {int(r["days"]) for r in history}
            sessions = {r["session_index"] for r in history}
            if len(history) < MIN_EVENTS or min(len(days), len(sessions)) < 2:
                continue
            links = [item_link(db, row) for row in history]
            hashes = {link["item_hash"] for link in links if link["item_hash"] is not None}
            if len(hashes) >= MIN_ELIGIBLE:
                eligible.append((ref, history, links))
        if len(eligible) < PER_TRACK:
            raise ValueError(f"insufficient eligible histories for {track}: {len(eligible)}")
        eligible.sort(key=lambda x: (len(x[1]), sha256(f"{seed}:{x[0]}")))
        selected = eligible[:PER_TRACK]
        if baseline:
            old = [h for h in previous.values() if h[0]["track"] == track]
            signatures = {signature(h, "day_relative", "exercise_type") for h in old}
            excluded = {
                train[ref]
                for ref, history, _ in eligible
                if signature(history, "days", "format") in signatures
            }
            if len(excluded) != PER_TRACK:
                raise ValueError("could not identify the complete original cohort")
            if excluded & selected_people:
                raise ValueError("matched cohort overlaps original people across tracks")
            used_people.update(excluded)
            selected = []
            for reference in old:

                def distance(
                    candidate: tuple[str, list[dict[str, Any]], list[sqlite3.Row]],
                    reference: list[dict[str, Any]] = reference,
                ) -> tuple[float, str]:
                    ref, history, _ = candidate
                    mismatch = abs(len(history) - len(reference)) / len(reference)
                    mismatch += sum(
                        abs(
                            sum(r["format"] == mode for r in history) / len(history)
                            - sum(r["exercise_type"] == mode for r in reference) / len(reference)
                        )
                        for mode in ("listen", "reverse_tap")
                    )
                    return mismatch, sha256(f"{seed}:{ref}")

                candidates = [x for x in eligible if train[x[0]] not in used_people]
                chosen = min(candidates, key=distance)
                used_people.add(train[chosen[0]])
                selected_people.add(train[chosen[0]])
                selected.append(chosen)
        output["distributions"][track] = {
            "source_train_students": len(counts),
            "histories_by_length": {
                str(length): count for length, count in sorted(Counter(counts.values()).items())
            },
            "eligible": len(eligible),
        }
        for rank, (_, history, links) in enumerate(selected, start=1):
            prefix = "c051-" if baseline else ""
            alias = f"{prefix}{track}-{rank:02d}"
            paired = sorted(
                zip(history, links, strict=True),
                key=lambda x: (x[0]["days"], x[0]["sequence_index"]),
            )
            for index, (row, link) in enumerate(paired, start=1):
                if row["y_exercise"] != (
                    int(max(row["token_error_labels"]))
                    if "?" not in row["token_error_labels"]
                    else None
                ):
                    raise ValueError("M1 outcome fails token reconciliation")
                output["events"].append(
                    {
                        "student_alias": alias,
                        "track": track,
                        "day_relative": row["days"],
                        "sequence_index": row["sequence_index"],
                        "session_index": row["session_index"],
                        "event_id_alias": f"{alias}-e{index:03d}",
                        "source_exercise_id_alias": f"{alias}-s{index:03d}",
                        "evidence_hash": link["evidence_hash"],
                        "canonical_item_hash": link["item_hash"],
                        "mapping_status": link["mapping_status"],
                        "exercise_type": row["format"],
                        "y_exercise": row["y_exercise"],
                        "response_time": row["duration_seconds"],
                    }
                )
    selection = [
        {k: v for k, v in e.items() if k not in {"y_exercise", "response_time"}}
        for e in output["events"]
    ]
    output["selection_sha256"] = sha256(canonical_json(selection))
    return output
