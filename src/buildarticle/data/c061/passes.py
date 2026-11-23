"""Gate G1: independent second Haiku v2 pass over the production content keys already labeled.

Invariants (enforced here and tested): the pass-2 item set equals the pass-1 *labeled* set; worker
inputs are byte-identical to pass 1 (same frozen evidence, no labels, no pass-1 output); shards are
re-drawn from a pass-specific salted order so a worker never shares neighbours with pass 1; pass-1
rows are never touched (queue primary key is (pass_id, item_hash)).
"""

import json
import sqlite3
from pathlib import Path
from typing import Any

from buildarticle.data.c06 import queue as q
from buildarticle.data.identity.canonicalization import canonical_json, sha256

PASS1 = "full-v2-pass1"
PASS2 = "full-v2-pass2"
ORDER_SALT = "c061-pass2-order-v1"
SHARD_SIZE = 50
WORKER_FIELDS = frozenset(
    {
        "item_id",
        "source_language",
        "target_language",
        "exercise_type",
        "learner_activity",
        "prompt",
        "target_reference",
    }
)


def prepare_second_pass(db: sqlite3.Connection, input_dir: Path) -> dict[str, Any]:
    keys = [
        r["item_hash"]
        for r in db.execute(
            "SELECT item_hash FROM results WHERE pass_id=? ORDER BY item_hash", (PASS1,)
        )
    ]
    if not keys:
        raise ValueError("no pass-1 results to repeat")
    rows = {
        r["key_sha"]: r
        for r in db.execute("SELECT key_sha, item_id, dataset, track, input_json FROM content_keys")
        if r["key_sha"] in set(keys)
    }
    ordered = sorted(keys, key=lambda k: sha256(f"{ORDER_SALT}|{k}"))
    shards: dict[str, list[dict[str, Any]]] = {}
    queue_rows = []
    for i, key in enumerate(ordered):
        r = rows[key]
        item = json.loads(r["input_json"])
        if set(item) != WORKER_FIELDS:  # defence in depth: never leak labels into the input
            raise ValueError(f"unexpected worker-input fields for {r['item_id']}")
        shard = f"{i // SHARD_SIZE:04d}"
        shards.setdefault(shard, []).append(item)
        queue_rows.append(
            {
                "item_hash": key,
                "item_id": r["item_id"],
                "dataset": r["dataset"],
                "track": r["track"],
                "shard": shard,
            }
        )
    input_dir.mkdir(parents=True, exist_ok=True)
    digests = {}
    for shard, items in sorted(shards.items()):
        items.sort(key=lambda x: x["item_id"])
        text = "".join(json.dumps(i, ensure_ascii=False) + "\n" for i in items)
        path = input_dir / f"{PASS2}-shard-{shard}.input.jsonl"
        path.write_text(text, encoding="utf-8")
        digests[shard] = sha256(text)
    added = q.enqueue(db, PASS2, queue_rows)
    return {
        "pass_id": PASS2,
        "n_items": len(ordered),
        "newly_enqueued": added,
        "shards": sorted(shards),
        "input_sha256": digests,
        "selection_sha256": sha256(canonical_json(sorted(keys))),
    }


def shard_items(db: sqlite3.Connection, pass_id: str, shard: str) -> dict[str, dict[str, Any]]:
    """Worker inputs of one shard of any full-corpus-style pass (key_sha -> worker item)."""
    rows = db.execute(
        "SELECT k.key_sha, k.input_json FROM queue q JOIN content_keys k ON k.key_sha=q.item_hash "
        "WHERE q.pass_id=? AND q.shard=?",
        (pass_id, shard),
    ).fetchall()
    return {r[0]: json.loads(r[1]) for r in rows}
