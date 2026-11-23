"""Read-only access to the frozen Jev V3 cache (never calls Jev; never reads V4/flat as V3).

A cached V3 row is accepted only when its stored ``classification_key`` equals the key the frozen
V3 protocol would compute today for that canonical hash (version/protocol fingerprint check) and its
protocol column is exactly ``v3``. V4 (spaCy) and flat-ablation rows are separate experiments.
"""

import json
import sqlite3
from pathlib import Path
from typing import Any

from buildarticle.data.c052 import executor as ex
from buildarticle.data.c052 import protocol as c052p

V3_PROTOCOL = c052p.PROTOCOL_V3
STATUS_MAP = {
    "classified": "classified",
    "abstained": "out_of_taxonomy",
    "needs_review": "ambiguous_requires_review",
}


def load_v3(identity_db: Path) -> tuple[dict[str, dict[str, Any]], dict[str, Any]]:
    db = sqlite3.connect(f"file:{identity_db.as_posix()}?mode=ro", uri=True)
    out: dict[str, dict[str, Any]] = {}
    rejected = 0
    for key, item_hash, protocol, status, tags in db.execute(
        "SELECT classification_key,item_hash,protocol,label_status,tags FROM c052_results"
    ):
        if protocol != "v3":
            continue  # flat ablation rows are never V3
        if ex.VERSIONS["v3"].key(item_hash) != key:
            rejected += 1  # stale protocol/taxonomy fingerprint: refuse to reuse
            continue
        out[item_hash] = {
            "classification_key": key,
            "status": STATUS_MAP[status],
            "tags": sorted(json.loads(tags)),
        }
    info = {
        "v3_protocol": V3_PROTOCOL,
        "v3_cached_hashes": len(out),
        "rejected_fingerprint_mismatch": rejected,
        "v4_cached_hashes": db.execute("SELECT COUNT(*) FROM c053_results").fetchone()[0],
        "flat_cached_hashes": db.execute(
            "SELECT COUNT(*) FROM c052_results WHERE protocol='flat'"
        ).fetchone()[0],
    }
    return out, info
