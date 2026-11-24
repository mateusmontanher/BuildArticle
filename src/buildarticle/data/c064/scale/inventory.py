"""Authorised production inventories (A1 SLAM training-present, A2 STAPLE bank) read from the frozen G1 artefacts.

* A1 = SLAM prompts whose ``event_count_train > 0``. Prompts that occur only among validation/test students (phase B,
  ``event_count_train == 0``) are never returned by any function that yields prompt text.
* A2 = all STAPLE en_pt bank prompts; the provider partition is provenance only.
* Student outcomes are never opened: only the events file (ids, no outcome columns) is read, and only for exposure.
"""

import csv
import gzip
import json
from collections import Counter
from pathlib import Path
from typing import Any

from buildarticle.data.c064.scale import common as c

SLAM_INVENTORY = "slam/slam_prompt_inventory.csv.gz"
SLAM_ITEM_MAP = "slam/slam_item_prompt_map.csv.gz"
SLAM_TRAIN_EVENTS = "slam/events/slam_events_train.csv.gz"
STAPLE_INVENTORY = "staple/staple_prompt_inventory.csv.gz"
STAPLE_BANK = "staple/staple_en_pt_exercise_bank.jsonl.gz"

PHASE_DIRECTION = {"A1": ("es", "es_to_en"), "A2": ("en", "en_to_pt")}
EXPECTED = {
    "A1": {
        "unique_prompts": 5098,
        "canonical_exercises": 9581,
        "events": 535638,
        "students": 1815,
        "reserved_only_prompts": 300,
    },
    "A2": {"unique_prompts": 5000, "canonical_exercises": 5000, "accepted_translations": 654625},
}


def _csv(path: Path) -> list[dict[str, str]]:
    with gzip.open(path, "rt", encoding="utf-8", newline="") as fh:
        return list(csv.DictReader(fh))


def slam_inventory(g1: Path = c.G1_OUT) -> list[dict[str, str]]:
    return _csv(g1 / SLAM_INVENTORY)


def staple_inventory(g1: Path = c.G1_OUT) -> list[dict[str, str]]:
    return _csv(g1 / STAPLE_INVENTORY)


def split_slam(rows: list[dict[str, str]]) -> tuple[list[dict[str, str]], list[dict[str, str]]]:
    """(training-present eligible rows, reserved-only rows). Only the first is ever transmitted."""
    elig = [r for r in rows if int(r["event_count_train"]) > 0]
    reserved = [r for r in rows if int(r["event_count_train"]) == 0]
    return elig, reserved


def phase_units(phase: str, g1: Path = c.G1_OUT) -> list[dict[str, str]]:
    """Eligible units of a phase: ``prompt_key``, ``language``, ``original_prompt``, ``provider_partition``."""
    lang, direction = PHASE_DIRECTION[phase]
    if phase == "A1":
        rows, _reserved = split_slam(slam_inventory(g1))
        part = {r["prompt_key"]: "train" for r in rows}
    else:
        rows = staple_inventory(g1)
        part = {
            r["prompt_key"]: r["source_provenance"].split("partitions=")[1].split("/")[0]
            for r in rows
        }
    out = []
    for r in sorted(rows, key=lambda x: x["prompt_key"]):
        if r["language"] != lang or r["direction"] != direction:
            raise ValueError(
                f"{phase}: prompt {r['prompt_key'][:8]} has language/direction mismatch"
            )
        out.append(
            {
                "prompt_key": r["prompt_key"],
                "language": r["language"],
                "original_prompt": r["original_prompt"],
                "provider_partition": part[r["prompt_key"]],
            }
        )
    return out


def reserved_prompt_keys(g1: Path = c.G1_OUT) -> frozenset[str]:
    """Keys of the phase-B prompts. Used ONLY to prove exclusion; their text is never read here."""
    return frozenset(r["prompt_key"] for r in split_slam(slam_inventory(g1))[1])


def slam_train_exposure(g1: Path = c.G1_OUT) -> dict[str, Any]:
    """Exposure counts from the frozen *training* events (ids only; no outcome file is opened)."""
    item_to_prompt: dict[str, str] = {}
    prompt_events: Counter[str] = Counter()
    item_events: Counter[str] = Counter()
    prompt_students: dict[str, set[str]] = {}
    item_students: dict[str, set[str]] = {}
    students: set[str] = set()
    n = 0
    with gzip.open(g1 / SLAM_TRAIN_EVENTS, "rt", encoding="utf-8", newline="") as fh:
        for r in csv.DictReader(fh):
            if r["frozen_split"] != "train":
                raise ValueError("a non-training event appeared in the training events file")
            n += 1
            it, pk, st = r["canonical_item_hash"], r["prompt_key"], r["student_id"]
            if item_to_prompt.setdefault(it, pk) != pk:
                raise ValueError("canonical item maps to two prompt keys")
            prompt_events[pk] += 1
            item_events[it] += 1
            prompt_students.setdefault(pk, set()).add(st)
            item_students.setdefault(it, set()).add(st)
            students.add(st)
    return {
        "events": n,
        "students": len(students),
        "item_to_prompt": item_to_prompt,
        "prompt_events": prompt_events,
        "item_events": item_events,
        "prompt_students": prompt_students,
        "item_students": item_students,
    }


def staple_item_prompt(g1: Path = c.G1_OUT) -> dict[str, str]:
    """canonical_exercise_id -> prompt_key (reads only these two fields of the bank)."""
    out: dict[str, str] = {}
    with gzip.open(g1 / STAPLE_BANK, "rt", encoding="utf-8") as fh:
        for line in fh:
            d = json.loads(line)
            out[d["canonical_exercise_id"]] = d["prompt_key"]
    return out


def reconcile(g1: Path = c.G1_OUT) -> dict[str, Any]:
    """Independent inventory reconciliation against the specification (references, not hard-coded logic)."""
    rows = slam_inventory(g1)
    elig, reserved = split_slam(rows)
    exposure = slam_train_exposure(g1)
    staple = staple_inventory(g1)
    bank = staple_item_prompt(g1)
    man = json.loads(
        (c.ROOT / "data/manifests/c064_g1_selection_manifest.json").read_text(encoding="utf-8")
    )
    translations = man["selected_staple_subset"]["summary"]["accepted_translation_total"]
    elig_keys = {r["prompt_key"] for r in elig}
    actual = {
        "A1": {
            "unique_prompts": len(elig),
            "canonical_exercises": len(exposure["item_to_prompt"]),
            "events": exposure["events"],
            "students": exposure["students"],
            "reserved_only_prompts": len(reserved),
        },
        "A2": {
            "unique_prompts": len(staple),
            "canonical_exercises": len(bank),
            "accepted_translations": translations,
        },
    }
    checks = {
        "a1_prompts_equal_train_event_prompts": elig_keys == set(exposure["prompt_events"]),
        "a1_every_train_item_has_eligible_prompt": set(exposure["item_to_prompt"].values())
        <= elig_keys,
        "a1_reserved_disjoint_from_eligible": not ({r["prompt_key"] for r in reserved} & elig_keys),
        "a1_inventory_events_match_train_events": sum(int(r["event_count_train"]) for r in elig)
        == exposure["events"],
        "a2_prompt_keys_unique": len({r["prompt_key"] for r in staple}) == len(staple),
        "a2_bank_prompts_equal_inventory": set(bank.values()) == {r["prompt_key"] for r in staple},
        "a2_train_partition_prompts": sum(
            "partitions=train" in r["source_provenance"] for r in staple
        ),
    }
    return {
        "expected": EXPECTED,
        "actual": actual,
        "matches": {
            ph: {k: actual[ph][k] == EXPECTED[ph][k] for k in EXPECTED[ph]} for ph in EXPECTED
        },
        "checks": checks,
    }
