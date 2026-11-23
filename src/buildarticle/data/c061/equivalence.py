"""Gate G0: audit whether hashes grouped under one C0.6 content key are classifiable alike.

The C0.6 content key is SHA-256(source language, target language, prompt, reference text). This
module recomputes it, then checks every group (exhaustively, not by sampling) against the canonical
payloads in the read-only identity ledger. A merge is *valid* only when the payloads differ in
nothing but the exercise modality (``reverse_tap`` vs ``reverse_translate``) and that modality does
not change the observable competencies (frozen taxonomy has no modality-dependent subdomain; the
frozen worker instructions state it). Anything else is reported, never silently merged.
"""

import csv
import json
import sqlite3
from collections import Counter
from pathlib import Path
from typing import Any

from buildarticle.data.c06 import corpus
from buildarticle.data.identity.canonicalization import canonical_json, sha256

NORMALIZATION_VERSION = "c061-equivalence-v1"
RULE = "R1_modality_only"
MODALITY_PAIR = ("reverse_tap", "reverse_translate")
COLUMNS = (
    "canonical_item_hash",
    "content_key",
    "item_id",
    "dataset",
    "source_language",
    "target_language",
    "exercise_type",
    "task_signature",
    "reference_signature",
    "equivalence_status",
    "evidence",
    "group_size",
    "normalization_version",
)


def _payloads(db: sqlite3.Connection, hashes: list[str]) -> list[dict[str, Any]]:
    return [
        {
            "hash": h,
            **json.loads(
                db.execute(
                    "SELECT payload FROM canonical_items WHERE item_hash=?", (h,)
                ).fetchone()[0]
            ),
        }
        for h in hashes
    ]


def _group_status(members: list[dict[str, Any]]) -> tuple[str, str]:
    """Return (status, evidence) for one content-key group."""
    if len(members) == 1:
        return "singleton_no_merge", "unique content key; nothing merged"
    shared = (
        "source_language",
        "target_language",
        "prompt_normalized",
        "reference_kind",
        "task_context_normalized",
        "reference_material_normalized",
    )
    differing = [f for f in shared if len({canonical_json(m.get(f)) for m in members}) > 1]
    if differing:
        return "invalid_merge", f"structured fields differ: {differing}"
    types = tuple(sorted(m["exercise_type"] for m in members))
    if types == MODALITY_PAIR:
        return (
            "equivalent_modality_only",
            "same languages, prompt, structured ordered reference, no task context; only "
            "exercise_type differs (tap vs typed): taxonomy has no modality-dependent subdomain",
        )
    return "unresolved", f"unexpected exercise_type combination {types}"


def build(identity_db: Path) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    groups, summary = corpus.build_universe(identity_db)
    db = sqlite3.connect(f"file:{identity_db.as_posix()}?mode=ro", uri=True)
    rows: list[dict[str, Any]] = []
    statuses: Counter[str] = Counter()
    hash_statuses: Counter[str] = Counter()
    structured: dict[str, set[str]] = {}
    for g in groups:
        members = _payloads(db, sorted(g["hashes"]))
        status, evidence = _group_status(members)
        statuses[status] += 1
        hash_statuses[status] += len(members)
        for m in members:
            ref_sig = sha256(canonical_json(m["reference_material_normalized"]))
            structured.setdefault(g["key_sha"], set()).add(ref_sig)
            rows.append(
                {
                    "canonical_item_hash": m["hash"],
                    "content_key": g["key_sha"],
                    "item_id": g["item_id"],
                    "dataset": g["dataset"],
                    "source_language": m["source_language"],
                    "target_language": m["target_language"],
                    "exercise_type": m["exercise_type"],
                    "task_signature": sha256(
                        canonical_json([m["exercise_type"], m["reference_kind"]])
                    )[:16],
                    "reference_signature": ref_sig[:16],
                    "equivalence_status": status,
                    "evidence": evidence,
                    "group_size": len(members),
                    "normalization_version": NORMALIZATION_VERSION,
                }
            )
    # a content key built from the *joined* reference could hide different token boundaries
    boundary_collisions = sum(1 for v in structured.values() if len(v) > 1)
    summary_out = {
        "normalization_version": NORMALIZATION_VERSION,
        "rule": RULE,
        "hashes_in_scope": len(rows),
        "content_keys": len(groups),
        "groups_inspected": len(groups),
        "groups_by_status": dict(statuses),
        "hashes_by_status": dict(hash_statuses),
        "valid_merges": statuses["equivalent_modality_only"],
        "invalid_merges": statuses["invalid_merge"],
        "unresolved_groups": statuses["unresolved"],
        "token_boundary_collisions": boundary_collisions,
        "reusable_content_keys": statuses["equivalent_modality_only"]
        + statuses["singleton_no_merge"],
        # hashes that would have to be classified individually if a group were not reusable
        "hashes_needing_hash_level_fallback": hash_statuses["invalid_merge"]
        + hash_statuses["unresolved"],
    }
    return rows, summary_out


def write(rows: list[dict[str, Any]], summary: dict[str, Any], out_dir: Path) -> dict[str, str]:
    out_dir.mkdir(parents=True, exist_ok=True)
    csv_path = out_dir / "equivalence_audit.csv"
    with csv_path.open("w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=COLUMNS)
        w.writeheader()
        w.writerows(sorted(rows, key=lambda r: (r["content_key"], r["canonical_item_hash"])))
    manifest = {"summary": summary, "columns": list(COLUMNS)}
    json_path = out_dir / "content_key_equivalence_manifest.json"
    json_path.write_text(json.dumps(manifest, indent=1, ensure_ascii=False) + "\n", "utf-8")
    return {"csv": str(csv_path), "json": str(json_path)}
