"""Full-corpus scope for C0.6: one classification unit per unique *content key*.

Scope (frozen by C0): 27,558 SLAM canonical items (non-listening, observable prompt + reference)
and 5,000 STAPLE en_pt items = 32,558 canonical hashes. Hashes that differ only by modality share
the same (source language, target language, prompt, reference text); classifying the text once and
propagating enforces consistency and cuts the workload. Listening items and every other STAPLE
track stay out of scope and are never classified here.
"""

import json
import sqlite3
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

from buildarticle.data.c06 import protocol as p
from buildarticle.data.c06 import queue as q
from buildarticle.data.identity.canonicalization import canonical_json, sha256

ORDER_SALT = "c06-full-order-v1"
SHARD_SIZE = 50
FULL_PASS = "full-v2-pass1"
FULL_TABLES = """
CREATE TABLE IF NOT EXISTS content_keys (
    key_sha TEXT PRIMARY KEY,
    item_id TEXT NOT NULL UNIQUE,
    dataset TEXT NOT NULL,
    track TEXT NOT NULL,
    position INTEGER NOT NULL,
    shard TEXT NOT NULL,
    input_json TEXT NOT NULL,
    hashes_json TEXT NOT NULL
);
"""


def _track(dataset: str, target_language: str) -> str:
    if dataset == "staple":
        return "en_pt"
    return "en_es" if target_language == "en" else "fr_en"


def build_universe(identity_db: Path) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    db = sqlite3.connect(f"file:{identity_db.as_posix()}?mode=ro", uri=True)
    groups: dict[str, dict[str, Any]] = {}
    hashes_in_scope: Counter[str] = Counter()
    for item_hash, payload in db.execute(
        "SELECT item_hash, payload FROM canonical_items "
        "WHERE status='classifiable' ORDER BY item_hash"
    ):
        item = json.loads(payload)
        if item["exercise_type"] == "listen":
            continue
        if item["reference_kind"] == "ordered_reference_tokens":
            dataset = "slam"
        elif (item["source_language"], item["target_language"]) == ("en", "pt"):
            dataset = "staple"
        else:
            continue  # other STAPLE tracks are not approved
        try:
            worker = p.worker_item("TMP", payload, dataset)
        except Exception:  # MissingEvidence: not observable, never invented
            continue
        key = sha256(
            canonical_json(
                [
                    worker["source_language"],
                    worker["target_language"],
                    worker["prompt"],
                    worker["target_reference"]["text"],
                ]
            )
        )
        hashes_in_scope[dataset] += 1
        g = groups.setdefault(
            key,
            {
                "key_sha": key,
                "dataset": dataset,
                "track": _track(dataset, worker["target_language"]),
                "worker": worker,
                "hashes": [],
            },
        )
        g["hashes"].append(item_hash)
    ordered = sorted(groups.values(), key=lambda g: sha256(f"{ORDER_SALT}|{g['key_sha']}"))
    for pos, g in enumerate(ordered):
        g["position"] = pos
        g["item_id"] = f"C{pos + 1:06d}"
        g["shard"] = f"{pos // SHARD_SIZE:04d}"
        g["worker"] = {**g["worker"], "item_id": g["item_id"]}
    summary = {
        "canonical_hashes_in_scope": dict(hashes_in_scope),
        "total_hashes": sum(hashes_in_scope.values()),
        "unique_content_keys": len(ordered),
        "keys_by_dataset": dict(Counter(g["dataset"] for g in ordered)),
        "keys_by_track": dict(Counter(g["track"] for g in ordered)),
        "shards": (len(ordered) + SHARD_SIZE - 1) // SHARD_SIZE,
        "shard_size": SHARD_SIZE,
        "order": "SHA-256(salt|key) ascending: any prefix of shards is a uniform random sample",
    }
    return ordered, summary


def prepare_full(identity_db: Path, queue_db: Path) -> dict[str, Any]:
    ordered, summary = build_universe(identity_db)
    db = q.connect(queue_db)
    db.executescript(FULL_TABLES)
    with db:
        for g in ordered:
            db.execute(
                "INSERT OR IGNORE INTO content_keys VALUES (?,?,?,?,?,?,?,?)",
                (
                    g["key_sha"],
                    g["item_id"],
                    g["dataset"],
                    g["track"],
                    g["position"],
                    g["shard"],
                    canonical_json(g["worker"]),
                    canonical_json(sorted(g["hashes"])),
                ),
            )
    enq = q.enqueue(
        db,
        FULL_PASS,
        [
            {
                "item_hash": g["key_sha"],
                "item_id": g["item_id"],
                "dataset": g["dataset"],
                "track": g["track"],
                "shard": g["shard"],
            }
            for g in ordered
        ],
    )
    db.close()
    return {**summary, "newly_enqueued": enq, "pass_id": FULL_PASS}


def shard_items(db: sqlite3.Connection, shard: str) -> dict[str, dict[str, Any]]:
    rows = db.execute(
        "SELECT key_sha, input_json FROM content_keys WHERE shard=?", (shard,)
    ).fetchall()
    return {r[0]: json.loads(r[1]) for r in rows}


def materialize_shard(db: sqlite3.Connection, shard: str, out_dir: Path) -> Path:
    items = sorted(shard_items(db, shard).values(), key=lambda i: i["item_id"])
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / f"full-shard-{shard}.input.jsonl"
    path.write_text(
        "".join(json.dumps(i, ensure_ascii=False) + "\n" for i in items), encoding="utf-8"
    )
    return path


def export_hash_labels(queue_db: Path, pass_ids: list[str], out: Path) -> dict[str, Any]:
    """Propagate content-key labels to every canonical hash (tier = number of agreeing passes)."""
    db = q.open_readonly(queue_db)
    per_key: dict[str, dict[str, dict[str, Any]]] = defaultdict(dict)
    for pass_id in pass_ids:
        for r in db.execute("SELECT * FROM results WHERE pass_id=?", (pass_id,)):
            per_key[r["item_hash"]][pass_id] = {
                "provenance": r["provenance"],
                "protocol_version": r["protocol_version"],
                "taxonomy_version": r["taxonomy_version"],
                "status": r["classification_status"],
                "subject_ids": json.loads(r["subject_ids"]),
            }
    n = 0
    tiers: Counter[str] = Counter()
    with out.open("w", encoding="utf-8") as fh:
        for key_sha, hashes_json in db.execute("SELECT key_sha, hashes_json FROM content_keys"):
            runs = per_key.get(key_sha)
            if not runs:
                continue
            sets = [set(r["subject_ids"]) for r in runs.values()]
            stable = sorted(set.intersection(*sets)) if sets else []
            union = sorted(set.union(*sets)) if sets else []
            tier = "stable_multi_pass" if len(runs) > 1 else "single_pass_provisional"
            for h in json.loads(hashes_json):
                fh.write(
                    json.dumps(
                        {
                            "canonical_item_hash": h,
                            "content_key": key_sha,
                            "label_tier": tier,
                            "stable_subject_ids": stable,
                            "disputed_subject_ids": sorted(set(union) - set(stable)),
                            "runs": runs,
                        },
                        ensure_ascii=False,
                    )
                    + "\n"
                )
                n += 1
            tiers[tier] += 1
    return {"hash_label_rows": n, "content_keys_by_tier": dict(tiers)}
