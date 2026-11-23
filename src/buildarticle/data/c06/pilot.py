"""Freeze the C0.6 pilot: blind worker inputs; V3/V4 reference labels are never shown to workers."""

import json
import sqlite3
from pathlib import Path
from typing import Any

from buildarticle.data.c06 import protocol as p
from buildarticle.data.c06 import queue as q
from buildarticle.data.identity.canonicalization import canonical_json, sha256

SHARDS = 8
ID_SALT = "c06-pilot-item-order-v1"
REVIEW_SELECTION_RULE = (
    "Independent second pass, fixed BEFORE any Haiku output was seen, from existing V3/V4 evidence "
    "only: every V3 out_of_taxonomy item, every item whose V3 and V4 status differ, and every "
    "STAPLE item whose V3 and V4 subdomain tag sets differ, capped at 40 by SHA-256 order."
)
REVIEW_CAP = 40


def _v3_row(db: sqlite3.Connection, item_hash: str) -> dict[str, Any]:
    r = db.execute(
        "SELECT label_status, tags, decision_json FROM c052_results "
        "WHERE protocol='v3' AND item_hash=?",
        (item_hash,),
    ).fetchone()
    d = json.loads(r["decision_json"])
    return {
        "status": d["status"],
        "subject_ids": sorted(json.loads(r["tags"])),
        "reason": d.get("reason"),
    }


def _v4_row(db: sqlite3.Connection, item_hash: str) -> dict[str, Any]:
    r = db.execute(
        "SELECT label_status, tags, decision_json FROM c053_results WHERE item_hash=?", (item_hash,)
    ).fetchone()
    d = json.loads(r["decision_json"])
    return {
        "status": d["status"],
        "subject_ids": sorted(json.loads(r["tags"])),
        "reason": d.get("reason"),
    }


def build_pass(
    out: Path, pass_id: str, prefix: str, hashes: list[str], n_shards: int
) -> dict[str, Any]:
    """Re-shard a subset of pilot items for a new pass (independent review, protocol ablation).

    Items keep their pilot ``item_id``; shard membership is re-drawn from a pass-specific salted
    hash order so a second pass never sees the same neighbours. Enqueued idempotently.
    """
    manifest = json.loads((out / "pilot-manifest.json").read_text(encoding="utf-8"))
    by_hash = {m["item_hash"]: m for m in manifest["items"]}
    inputs: dict[str, dict[str, Any]] = {}
    for f in (out / "pilot-input").glob("primary-shard-*.input.jsonl"):
        for line in f.read_text(encoding="utf-8").splitlines():
            if line.strip():
                obj = json.loads(line)
                inputs[obj["item_id"]] = obj
    ordered = sorted(hashes, key=lambda h: sha256(f"{ID_SALT}|{pass_id}|{h}"))
    shards: dict[str, list[dict[str, Any]]] = {}
    queue_rows = []
    for i, h in enumerate(ordered):
        m = by_hash[h]
        shard = f"{i % n_shards:02d}"
        shards.setdefault(shard, []).append(inputs[m["item_id"]])
        queue_rows.append({**m, "shard": shard})
    for shard, items in sorted(shards.items()):
        path = out / "pilot-input" / f"{prefix}-shard-{shard}.input.jsonl"
        path.write_text(
            "".join(json.dumps(i, ensure_ascii=False) + "\n" for i in items), encoding="utf-8"
        )
    qdb = q.connect(out / "c06-queue.sqlite3")
    added = q.enqueue(qdb, pass_id, queue_rows)
    qdb.close()
    return {
        "pass_id": pass_id,
        "n_items": len(ordered),
        "enqueued": added,
        "shards": sorted(shards),
    }


def build_pilot(
    identity_db: Path, paired_sample: Path, taxonomy_path: Path, instructions: Path, out: Path
) -> dict[str, Any]:
    taxonomy = p.load_taxonomy(taxonomy_path)
    sample = json.loads(paired_sample.read_text(encoding="utf-8"))
    db = sqlite3.connect(f"file:{identity_db.as_posix()}?mode=ro", uri=True)
    db.row_factory = sqlite3.Row
    rows = []
    for entry in sample["items"]:
        h = entry["item_hash"]
        payload = db.execute(
            "SELECT payload FROM canonical_items WHERE item_hash=?", (h,)
        ).fetchone()[0]
        rows.append((entry, payload))
    # blind, stratification-balanced order: by cell, then salted hash; shard = position mod SHARDS
    rows.sort(key=lambda r: (r[0]["cell"], sha256(f"{ID_SALT}|{r[0]['item_hash']}")))
    manifest_items: list[dict[str, Any]] = []
    worker_items: dict[str, list[dict[str, Any]]] = {}
    reference: dict[str, Any] = {}
    for idx, (entry, payload) in enumerate(rows):
        item_id = f"P{idx + 1:03d}"
        shard = f"{idx % SHARDS:02d}"
        w = p.worker_item(item_id, payload, entry["dataset"])
        worker_items.setdefault(shard, []).append(w)
        v3, v4 = _v3_row(db, entry["item_hash"]), _v4_row(db, entry["item_hash"])
        reference[entry["item_hash"]] = {"v3": v3, "v4": v4}
        manifest_items.append(
            {
                "item_id": item_id,
                "item_hash": entry["item_hash"],
                "dataset": entry["dataset"],
                "track": entry["track"],
                "shard": shard,
                "cell": entry["cell"],
                "weight": entry["weight"],
                "inclusion": entry["inclusion"],
                "language_direction": f"{w['source_language']}>{w['target_language']}",
                "exercise_type": w["exercise_type"],
            }
        )
    # preselected hard subset for the independent second pass (rule fixed from V3/V4 only)
    hard = [
        m["item_hash"]
        for m in manifest_items
        if reference[m["item_hash"]]["v3"]["status"] == "out_of_taxonomy"
        or reference[m["item_hash"]]["v3"]["status"] != reference[m["item_hash"]]["v4"]["status"]
        or (
            m["dataset"] == "staple"
            and reference[m["item_hash"]]["v3"]["subject_ids"]
            != reference[m["item_hash"]]["v4"]["subject_ids"]
        )
    ]
    hard = sorted(hard, key=lambda h: sha256(f"{ID_SALT}|review|{h}"))[:REVIEW_CAP]

    out.mkdir(parents=True, exist_ok=True)
    (out / "pilot-input").mkdir(exist_ok=True)
    for shard, items in sorted(worker_items.items()):
        path = out / "pilot-input" / f"primary-shard-{shard}.input.jsonl"
        path.write_text(
            "".join(json.dumps(i, ensure_ascii=False) + "\n" for i in items), encoding="utf-8"
        )
    (out / "reference").mkdir(exist_ok=True)
    (out / "reference" / "pilot-reference-v3-v4.json").write_text(
        json.dumps(reference, indent=1, ensure_ascii=False, sort_keys=True) + "\n", encoding="utf-8"
    )
    view = out / "taxonomy-worker-view.md"
    view.write_text(p.render_taxonomy(taxonomy), encoding="utf-8")
    manifest = {
        "protocol_version": p.PROTOCOL_VERSION,
        "schema_version": p.SCHEMA_VERSION,
        "taxonomy_version": taxonomy.taxonomy_version,
        "taxonomy_file_sha256": p.file_sha256(taxonomy_path),
        "taxonomy_worker_view_sha256": p.file_sha256(view),
        "worker_instructions_sha256": p.file_sha256(instructions),
        "paired_sample_version": sample["sample_version"],
        "paired_sample_selection_sha256": sample["selection_sha256"],
        "n_items": len(manifest_items),
        "n_shards": SHARDS,
        "shard_input_sha256": {
            s: p.file_sha256(out / "pilot-input" / f"primary-shard-{s}.input.jsonl")
            for s in sorted(worker_items)
        },
        "review_pass": {
            "rule": REVIEW_SELECTION_RULE,
            "n_items": len(hard),
            "item_hashes": sorted(hard),
        },
        "items": manifest_items,
        "leakage_controls": "worker inputs contain only item_id, languages, modality, prompt and "
        "designated reference text; no V3/V4 label, spaCy output, outcome or student data",
    }
    (out / "pilot-manifest.json").write_text(
        json.dumps(manifest, indent=1, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    qdb = q.connect(out / "c06-queue.sqlite3")
    q.enqueue(qdb, "pilot-primary", manifest_items)
    qdb.close()
    manifest["manifest_canonical_sha256"] = sha256(canonical_json(manifest))
    return manifest
