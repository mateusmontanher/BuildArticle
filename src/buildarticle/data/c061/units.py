"""Assemble the evaluation units (item text + Haiku v2 passes) used by routing and consolidation.

Two populations, never mixed silently:
* ``production``: the 200 content keys with two independent v2 passes (key level, random sample).
* ``pilot``: the C0.6 pilot hashes that have two v2 passes (hash level; the v2 prompt was calibrated
  on them and V3 failures were over-sampled, so they are an in-sample, biased population).
"""

import json
from typing import Any

from buildarticle.data.c06 import queue as q
from buildarticle.data.c06.cli import OUT
from buildarticle.data.c061 import equivalence as eqv

PILOT_PASSES = ("pilot-v2", "pilot-v2-retest")


def _results(db: Any, pass_id: str) -> dict[str, dict[str, Any]]:
    return {
        r["item_hash"]: json.loads(r["record_json"])
        for r in db.execute(
            "SELECT item_hash, record_json FROM results WHERE pass_id=?", (pass_id,)
        )
    }


def production_units(db: Any) -> list[dict[str, Any]]:
    p1, p2 = _results(db, "full-v2-pass1"), _results(db, "full-v2-pass2")
    units = []
    for r in db.execute(
        "SELECT key_sha,item_id,dataset,track,input_json,hashes_json FROM content_keys"
    ):
        if r["key_sha"] in p1 and r["key_sha"] in p2:
            units.append(
                {
                    "population": "production",
                    "unit_id": r["key_sha"],
                    "content_key": r["key_sha"],
                    "dataset": r["dataset"],
                    "track": r["track"],
                    "hashes": json.loads(r["hashes_json"]),
                    "item": json.loads(r["input_json"]),
                    "rec1": p1[r["key_sha"]],
                    "rec2": p2[r["key_sha"]],
                }
            )
    return sorted(units, key=lambda u: u["item"]["item_id"])


def pilot_units(db: Any) -> list[dict[str, Any]]:
    manifest = json.loads((OUT / "pilot-manifest.json").read_text(encoding="utf-8"))
    by_hash = {m["item_hash"]: m for m in manifest["items"]}
    inputs: dict[str, dict[str, Any]] = {}
    for f in (OUT / "pilot-input").glob("primary-shard-*.input.jsonl"):
        for line in f.read_text(encoding="utf-8").splitlines():
            if line.strip():
                o = json.loads(line)
                inputs[o["item_id"]] = o
    a, b = _results(db, PILOT_PASSES[0]), _results(db, PILOT_PASSES[1])
    units = []
    for h in sorted(set(a) & set(b)):
        m = by_hash[h]
        units.append(
            {
                "population": "pilot",
                "unit_id": h,
                "content_key": h,  # hash-level unit (pilot labels were produced per hash)
                "dataset": m["dataset"],
                "track": m.get("track", m["language_direction"]),
                "hashes": [h],
                "item": inputs[m["item_id"]],
                "rec1": a[h],
                "rec2": b[h],
            }
        )
    return sorted(units, key=lambda u: u["item"]["item_id"])


__all__ = ["eqv", "pilot_units", "production_units", "q"]
