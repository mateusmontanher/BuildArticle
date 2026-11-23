"""Export the C0.6.3 queue results into normalised, self-describing JSONL (one line per item/pass)."""

import json
import sqlite3
from pathlib import Path
from typing import Any

from buildarticle.data.c06 import protocol as c06p
from buildarticle.data.c063 import protocol as pr
from buildarticle.data.c063 import runs
from buildarticle.data.c063 import taxonomy as tx

FILE_MAP = {
    ("s1", "B", 1): "stage1_B_pass1.jsonl",
    ("s1", "B", 2): "stage1_B_pass2.jsonl",
    ("s1", "C", 1): "stage1_C_pass1.jsonl",
    ("s1", "C", 2): "stage1_C_pass2.jsonl",
    ("s2", "A", 1): "stage2_A_pass1.jsonl",
    ("s2", "A", 2): "stage2_A_pass2.jsonl",
    ("s2", "C", 1): "stage2_C_pass1.jsonl",
    ("s2", "C", 2): "stage2_C_pass2.jsonl",
}


def _pass_meta() -> dict[str, tuple[str, str, int]]:
    plan = runs.load_plan()
    return {r["pass_id"]: (r["stage"], r["arm"], int(r["pass"])) for r in plan["runs"]}


def export_new(out_dir: Path) -> dict[str, int]:
    """Stage-1 B/C and stage-2 A/C outputs from the C0.6.3 queue."""
    plan = runs.load_plan()
    run_for = {(r["pass_id"], r["shard"]): r["run_id"] for r in plan["runs"]}
    retry_for = {(r["pass_id"], r["shard"]): r["run_id"] for r in runs._retries()}
    sample = json.loads((runs.OUT / "sample.json").read_text(encoding="utf-8"))
    id_of = {s["content_key"]: s["item_id"] for s in [*sample["anchors"], *sample["new"]]}
    shard_of = {s["content_key"]: s["shard"] for s in [*sample["anchors"], *sample["new"]]}
    db = sqlite3.connect(f"file:{runs.QUEUE.as_posix()}?mode=ro", uri=True)
    db.row_factory = sqlite3.Row
    raw_attempt = {
        (r["pass_id"], r["shard"], r["raw_sha256"]): r["attempt"]
        for r in db.execute("SELECT pass_id,shard,attempt,raw_sha256 FROM raw_outputs")
    }
    meta = _pass_meta()
    lines: dict[tuple[str, str, int], list[dict[str, Any]]] = {k: [] for k in FILE_MAP}
    for r in db.execute("SELECT * FROM results ORDER BY pass_id,item_hash"):
        stage, arm, p = meta[r["pass_id"]]
        key = r["item_hash"]
        shard = shard_of[key]
        attempt = raw_attempt.get((r["pass_id"], shard, r["raw_sha256"]), 1)
        run_id = (retry_for if attempt == 2 else run_for)[(r["pass_id"], shard)]
        rec = json.loads(r["record_json"])
        lines[(stage, arm, p)].append(
            {
                "stage": stage,
                "arm": arm,
                "pass": p,
                "run_id": run_id,
                "attempt": attempt,
                "content_key": key,
                "worker_model": r["worker_model"],
                "worker_model_verification": "self_reported_unverified",
                "protocol_version": r["protocol_version"],
                "taxonomy_version": r["taxonomy_version"],
                "raw_sha256": r["raw_sha256"],
                **rec,
                "item_id": id_of[key],
            }
        )
    counts = {}
    for k, name in FILE_MAP.items():
        recs = sorted(lines[k], key=lambda x: x["item_id"])
        (out_dir / name).write_text(
            "".join(json.dumps(x, ensure_ascii=False, sort_keys=True) + "\n" for x in recs),
            encoding="utf-8",
        )
        counts[name] = len(recs)
    return counts


def export_cached_a(out_dir: Path) -> dict[str, Any]:
    """Arm A of stage 1: cached C0.6.1/C0.6.2 Haiku-v2 passes for the 20 anchors, revalidated."""
    sample = json.loads((runs.OUT / "sample.json").read_text(encoding="utf-8"))
    anchors = {s["content_key"]: s for s in sample["anchors"]}
    db = sqlite3.connect(f"file:{runs.C06_QUEUE.as_posix()}?mode=ro", uri=True)
    db.row_factory = sqlite3.Row
    tax = tx.load()
    subjects = tx.subject_ids(tax)
    n_invalid = 0
    out = []
    for r in db.execute(
        "SELECT * FROM results WHERE pass_id IN ('full-v2-pass1','full-v2-pass2') ORDER BY pass_id,item_hash"
    ):
        s = anchors.get(r["item_hash"])
        if s is None:
            continue
        rec = json.loads(r["record_json"])
        verdict = c06p.validate_record(rec, s["worker_input"], subjects, c06p.PROTOCOL_V2)
        if not verdict.ok:
            n_invalid += 1
        out.append(
            {
                "stage": "s1",
                "arm": "A",
                "pass": 1 if r["pass_id"].endswith("pass1") else 2,
                "run_id": f"cached:{r['pass_id']}",
                "attempt": 1,
                "content_key": r["item_hash"],
                "worker_model": r["worker_model"],
                "worker_model_verification": "self_reported_unverified",
                "protocol_version": r["protocol_version"],
                "taxonomy_version": r["taxonomy_version"],
                "raw_sha256": r["raw_sha256"],
                "cached_revalidated_ok": verdict.ok,
                **rec,
            }
        )
    out.sort(key=lambda x: (x["pass"], x["item_id"]))
    (out_dir / "stage1_A_cached.jsonl").write_text(
        "".join(json.dumps(x, ensure_ascii=False, sort_keys=True) + "\n" for x in out),
        encoding="utf-8",
    )
    return {"rows": len(out), "invalid_on_revalidation": n_invalid}


def export_all(out_dir: Path) -> dict[str, Any]:
    out_dir.mkdir(parents=True, exist_ok=True)
    return {"new": export_new(out_dir), "cached_A": export_cached_a(out_dir), "arms": list(pr.ARMS)}
