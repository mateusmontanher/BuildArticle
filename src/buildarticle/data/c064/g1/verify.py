"""Artifact-level invariant checks (read the written files back; never the raw corpora).

    python -m buildarticle.data.c064.g1.verify --root .

Returns one record per invariant (``pass``/``fail`` + a short, aggregate-only detail).
"""

from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

from buildarticle.data.c064.g1 import contract as k
from buildarticle.data.c064.g1 import identity as ident

HELDOUT_FORBIDDEN_COLUMNS = ("y_error", "y", "label", "outcome", "correct", "error")


def _semantic_sha(path: Path) -> str:
    with gzip.open(path, "rb") as fh:
        return hashlib.sha256(fh.read()).hexdigest()


def check(name: str, ok: bool, detail: str = "") -> dict[str, Any]:
    return {"invariant": name, "status": "pass" if ok else "fail", "detail": detail}


def verify_artifacts(
    root: Path, out: Path, manifest: dict[str, Any] | None = None
) -> list[dict[str, Any]]:
    results: list[dict[str, Any]] = []
    manifest = manifest or json.loads((out / "g1_selection_manifest.json").read_text("utf-8"))
    events = {s: ident.read_csv_gz(out / k.ARTIFACTS[f"slam_events_{s}"]) for s in k.PROJECT_SPLITS}
    catalog = ident.read_csv_gz(out / k.ARTIFACTS["slam_exercise_catalog"])
    mapping = ident.read_csv_gz(out / k.ARTIFACTS["slam_item_prompt_map"])
    inventory = ident.read_csv_gz(out / k.ARTIFACTS["slam_prompt_inventory"])
    outcomes = ident.read_csv_gz(out / k.ARTIFACTS["slam_train_outcomes"])
    all_events = [r for s in k.PROJECT_SPLITS for r in events[s]]

    # 1-3 dataset scope
    results.append(
        check(
            "I1 every event belongs to SLAM en_es",
            all(r["track"] == k.SLAM_TRACK for r in all_events),
        )
    )
    results.append(
        check(
            "I2 every event has direction es_to_en",
            all(r["direction"] == k.SLAM_DIRECTION for r in all_events),
        )
    )
    mods = Counter(r["modality"] for r in all_events)
    results.append(
        check(
            "I3 only approved modalities; listen absent",
            set(mods) <= set(k.INCLUDED_MODALITIES) and "listen" not in mods,
            json.dumps(dict(mods)),
        )
    )
    ses = Counter(r["session_type"] for r in all_events)
    results.append(
        check(
            "I3b only approved session types, preserved separately from modality",
            set(ses) <= set(k.INCLUDED_SESSION_TYPES),
            json.dumps(dict(ses)),
        )
    )

    # 5 split integrity, from the frozen CSV
    split_rows: dict[str, str] = {}
    csv_path = root / k.SPLIT_CSV
    import csv

    with csv_path.open(encoding="utf-8", newline="") as fh:
        for row in csv.DictReader(fh):
            if row["track"] == k.SLAM_TRACK:
                split_rows[row["student_ref"]] = row["split"]
    students = {s: {r["student_id"] for r in events[s]} for s in k.PROJECT_SPLITS}
    disjoint = (
        not (students["train"] & students["validation"])
        and not (students["train"] & students["test"])
        and not (students["validation"] & students["test"])
    )
    same = all(split_rows.get(r["student_id"]) == r["frozen_split"] for r in all_events)
    in_file = all(r["frozen_split"] == s for s in k.PROJECT_SPLITS for r in events[s])
    results.append(
        check(
            "I5 frozen split unchanged, student-disjoint, file == frozen_split",
            disjoint and same and in_file,
            f"disjoint={disjoint} matches_split_v1={same} file_matches_column={in_file}",
        )
    )

    # 9 identity uniqueness
    ids = [r["event_id"] for r in all_events]
    results.append(
        check("I9 original event ids are not duplicated", len(ids) == len(set(ids)), str(len(ids)))
    )

    # 6/7 referential integrity
    cat_hash = {r["canonical_item_hash"]: r for r in catalog}
    map_hash = Counter(r["canonical_item_hash"] for r in mapping)
    inv_key = {r["prompt_key"]: r for r in inventory}
    results.append(
        check(
            "I6 every event joins to exactly one canonical exercise",
            len(cat_hash) == len(catalog)
            and all(r["canonical_item_hash"] in cat_hash for r in all_events),
        )
    )
    results.append(
        check(
            "I7 every canonical exercise maps to exactly one prompt (and catalog==map)",
            set(map_hash) == set(cat_hash)
            and all(n == 1 for n in map_hash.values())
            and all(
                m["prompt_key"] == cat_hash[m["canonical_item_hash"]]["prompt_key"] for m in mapping
            )
            and all(m["prompt_key"] in inv_key for m in mapping),
        )
    )
    results.append(
        check(
            "I7b event prompt_key equals the mapped prompt of its canonical item",
            all(
                r["prompt_key"] == cat_hash[r["canonical_item_hash"]]["prompt_key"]
                for r in all_events
            ),
        )
    )
    results.append(
        check(
            "I7c inventory has exactly one row per distinct prompt identity; no orphan prompts",
            len(inv_key) == len(inventory) and set(inv_key) == {r["prompt_key"] for r in catalog},
            f"{len(inventory)} prompts",
        )
    )
    results.append(
        check(
            "I7d catalog carries no student outcome column",
            not any(c.lower() in HELDOUT_FORBIDDEN_COLUMNS for c in catalog[0]),
        )
    )
    # 8 deterministic prompt fingerprints (recomputed from the original text)
    bad = 0
    for r in catalog:
        norm = ident.normalize_prompt(r["original_prompt"])
        if (
            norm != r["normalized_prompt"]
            or ident.prompt_key(r["prompt_language"], r["original_prompt"]) != r["prompt_key"]
        ):
            bad += 1
    results.append(
        check(
            "I8 prompt fingerprints recompute from the original text", bad == 0, f"{bad} mismatches"
        )
    )
    # counts in the inventory agree with the event indexes
    ev_by_prompt = Counter(r["prompt_key"] for r in all_events)
    items_by_prompt = defaultdict(set)
    for r in all_events:
        items_by_prompt[r["prompt_key"]].add(r["canonical_item_hash"])
    results.append(
        check(
            "I7e inventory event/item counts match the event indexes",
            all(
                int(r["event_count"]) == ev_by_prompt[r["prompt_key"]]
                and int(r["canonical_item_count"]) == len(items_by_prompt[r["prompt_key"]])
                for r in inventory
            ),
        )
    )

    # 10 chronology
    by_student: dict[str, list[dict[str, str]]] = defaultdict(list)
    for r in all_events:
        by_student[r["student_id"]].append(r)
    chrono_bad = 0
    for rows in by_student.values():
        rows.sort(key=lambda r: int(r["original_event_order"]))
        orders = [int(r["original_event_order"]) for r in rows]
        if len(set(orders)) != len(orders):
            chrono_bad += 1
        days = [float(r["days"]) for r in rows]
        if any(b < a for a, b in zip(days, days[1:], strict=False)):
            chrono_bad += 1
    results.append(
        check(
            "I10 per-student original order unique and days non-decreasing",
            chrono_bad == 0,
            f"{chrono_bad} students violating",
        )
    )
    # 11/12 outcomes
    out_ids = [r["event_id"] for r in outcomes]
    train_ids = {r["event_id"] for r in events["train"]}
    held_ids = {r["event_id"] for s in k.HELDOUT_SPLITS for r in events[s]}
    results.append(
        check(
            "I11 exactly one binary outcome per eligible training event",
            len(out_ids) == len(set(out_ids))
            and set(out_ids) == train_ids
            and {r["Y_error"] for r in outcomes} <= {"0", "1"},
            f"{len(out_ids)} outcomes / {len(train_ids)} train events",
        )
    )
    results.append(
        check(
            "I12 reserved outcomes absent: no held-out id in outcomes, no outcome column in indexes",
            not (set(out_ids) & held_ids)
            and tuple(outcomes[0]) == k.OUTCOME_COLUMNS
            and all(
                tuple(events[s][0]) == k.EVENT_COLUMNS
                and not any(c.lower() in HELDOUT_FORBIDDEN_COLUMNS for c in events[s][0])
                for s in k.PROJECT_SPLITS
            ),
        )
    )

    # 13/14 STAPLE
    bank = ident.read_jsonl_gz(out / k.ARTIFACTS["staple_exercise_bank"])
    sinv = ident.read_csv_gz(out / k.ARTIFACTS["staple_prompt_inventory"])
    allowed = {
        "canonical_exercise_id",
        "prompt_key",
        "original_prompt",
        "normalized_prompt",
        "prompt_language",
        "response_language",
        "direction",
        "designated_reference",
        "designated_reference_rule",
        "accepted_translations",
        "accepted_translation_count",
        "source_provenance",
        "licence_note",
    }
    results.append(
        check(
            "I13 STAPLE contains only the en_pt subset (en prompt, pt response, en_to_pt)",
            all(
                r["prompt_language"] == "en"
                and r["response_language"] == "pt"
                and r["direction"] == k.STAPLE_DIRECTION
                and r["source_provenance"]["pair"] == k.STAPLE_PAIR
                for r in bank
            )
            and len(bank) == len({r["canonical_exercise_id"] for r in bank}),
            f"{len(bank)} exercises",
        )
    )
    results.append(
        check(
            "I14 no artificial STAPLE outcomes, histories, students or subject labels",
            all(set(r) <= allowed for r in bank)
            and not any(c.lower() in HELDOUT_FORBIDDEN_COLUMNS for c in sinv[0]),
        )
    )
    ok_ref = all(
        r["designated_reference"] in [a["text"] for a in r["accepted_translations"]]
        and r["accepted_translation_count"] == len(r["accepted_translations"])
        for r in bank
    )
    results.append(
        check("I14b STAPLE designated reference is one of the accepted translations", ok_ref)
    )
    results.append(
        check(
            "I14c STAPLE prompt inventory has one row per distinct prompt identity",
            len(sinv) == len({r["prompt_key"] for r in bank}),
            f"{len(sinv)} prompts",
        )
    )

    # 18 fingerprints of every artifact vs the manifest
    mism = []
    for name, rel in k.ARTIFACTS.items():
        want = manifest["artifact_semantic_fingerprints"][name]["semantic_sha256"]
        if _semantic_sha(out / rel) != want:
            mism.append(name)
    results.append(
        check("I18a artifact semantic fingerprints match the manifest", not mism, ",".join(mism))
    )
    from buildarticle.data.c064.g1.run import semantic_fingerprint

    results.append(
        check(
            "I18b manifest semantic fingerprint recomputes",
            semantic_fingerprint(manifest) == manifest["semantic_fingerprint"]["value"],
        )
    )
    # 15-17 untouched history
    changed = manifest["operational"].get("protected_files_changed", ["unknown"])
    results.append(
        check("I15-16 taxonomy files and label caches unchanged", changed == [], str(changed))
    )
    decodes = manifest["operational"].get("label_decodes_by_split", {})
    results.append(
        check(
            "I17 no classification or training; labels decoded only for frozen-train students",
            set(decodes) <= {"train"},
            json.dumps(decodes),
        )
    )
    return results


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", type=Path, default=Path("."))
    ap.add_argument("--out", type=Path, default=None)
    args = ap.parse_args(argv)
    root = args.root.resolve()
    out = args.out.resolve() if args.out else root / k.OUT_DIR
    res = verify_artifacts(root, out)
    for r in res:
        print(f"{r['status'].upper():4}  {r['invariant']}  {r['detail']}")
    return 0 if all(r["status"] == "pass" for r in res) else 1


if __name__ == "__main__":
    sys.exit(main())
