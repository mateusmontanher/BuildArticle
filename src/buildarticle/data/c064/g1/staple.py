"""Materialize the STAPLE 2020 ``en_pt`` exercise bank (demonstration bank, NOT a history source).

Parsed directly from the three non-blind gold files. No student, outcome, timestamp, subject
label or translation is created. Accepted translations keep the file order and their original
weights; the designated reference is the highest-weight accepted translation (ties: first in
file), the G0 definition.
"""

from __future__ import annotations

import math
from pathlib import Path
from typing import Any

from buildarticle.data.c064.g1 import contract as k
from buildarticle.data.c064.g1 import identity as ident

LICENCE_NOTE = (
    "STAPLE licence unresolved locally (no licence text; README.txt asks for citation of "
    "Mayhew et al. 2020); do not distribute"
)


class StapleError(ValueError):
    pass


def parse_gold(path: Path) -> list[dict[str, Any]]:
    """Blocks ``[{prompt_id, prompt, header_line, answers: [(text, weight)]}]`` in file order."""
    blocks: list[dict[str, Any]] = []
    current: dict[str, Any] | None = None
    with path.open("rb") as handle:
        for number, raw in enumerate(handle, 1):
            line = raw.decode("utf-8").rstrip("\r\n")
            if not line.strip():
                current = None
                continue
            if current is None:
                if not line.startswith("prompt_") or "|" not in line:
                    raise StapleError(f"{path.name}:{number}: malformed header")
                head, text = line.split("|", 1)
                current = {
                    "prompt_id": head[len("prompt_") :],
                    "prompt": text,
                    "header_line": number,
                    "answers": [],
                }
                blocks.append(current)
                continue
            body, sep, weight_text = line.rpartition("|")
            try:
                weight = float(weight_text) if sep else math.nan
            except ValueError:
                weight = math.nan
            if not sep or math.isnan(weight) or not body.strip():
                raise StapleError(f"{path.name}:{number}: malformed accepted translation")
            current["answers"].append((body, weight))
    return blocks


def designated_index(weights: list[float]) -> int:
    top = max(weights)
    return weights.index(top)


def build_bank(
    root: Path, source_sha: dict[str, str]
) -> tuple[list[dict[str, Any]], list[tuple[Any, ...]], dict[str, Any]]:
    """``(bank records, prompt inventory rows, summary)``; records sorted by exercise id."""
    records: list[dict[str, Any]] = []
    seen_ids: set[str] = set()
    for partition, rel in k.STAPLE_FILES:
        for block in parse_gold(root / rel):
            pid = block["prompt_id"]
            if pid in seen_ids:
                raise StapleError(f"duplicate STAPLE prompt id across files: {pid}")
            seen_ids.add(pid)
            answers: list[tuple[str, float]] = block["answers"]
            if not answers:
                raise StapleError(f"STAPLE exercise without accepted translation: {pid}")
            didx = designated_index([w for _, w in answers])
            normalized = ident.normalize_prompt(block["prompt"])
            records.append(
                {
                    "canonical_exercise_id": f"staple:{k.STAPLE_PAIR}:{pid}",
                    "prompt_key": ident.prompt_key(k.STAPLE_PROMPT_LANGUAGE, block["prompt"]),
                    "original_prompt": block["prompt"],
                    "normalized_prompt": normalized,
                    "prompt_language": k.STAPLE_PROMPT_LANGUAGE,
                    "response_language": k.STAPLE_RESPONSE_LANGUAGE,
                    "direction": k.STAPLE_DIRECTION,
                    "designated_reference": answers[didx][0],
                    "designated_reference_rule": "highest weight; ties: first in file",
                    "accepted_translations": [
                        {"text": text, "weight": weight} for text, weight in answers
                    ],
                    "accepted_translation_count": len(answers),
                    "source_provenance": {
                        "dataset": k.STAPLE_DATASET,
                        "release": k.STAPLE_RELEASE,
                        "pair": k.STAPLE_PAIR,
                        "provider_partition": partition,
                        "source_file": rel.removeprefix("datasets/"),
                        "source_line": block["header_line"],
                        "source_sha256": source_sha[rel],
                        "native_prompt_id": pid,
                    },
                    "licence_note": LICENCE_NOTE,
                }
            )
    records.sort(key=lambda r: r["canonical_exercise_id"])
    by_prompt: dict[str, list[dict[str, Any]]] = {}
    for r in records:
        by_prompt.setdefault(r["prompt_key"], []).append(r)
    inventory: list[tuple[Any, ...]] = []
    for pkey in sorted(by_prompt):
        group = by_prompt[pkey]
        inventory.append(
            (
                "staple",
                pkey,
                k.STAPLE_PROMPT_LANGUAGE,
                min(r["original_prompt"] for r in group),
                group[0]["normalized_prompt"],
                k.STAPLE_DIRECTION,
                len(group),
                sum(r["accepted_translation_count"] for r in group),
                f"staple-2020/{k.STAPLE_PAIR}/partitions="
                + "+".join(sorted({r["source_provenance"]["provider_partition"] for r in group}))
                + "/field=prompt",
            )
        )
    summary = {
        "canonical_exercises": len(records),
        "unique_prompts": len(by_prompt),
        "exercises_with_designated_reference": sum(1 for r in records if r["designated_reference"]),
        "accepted_translation_total": sum(r["accepted_translation_count"] for r in records),
        "exercises_with_accepted_translations": sum(
            1 for r in records if r["accepted_translation_count"] > 0
        ),
        "prompts_shared_by_several_exercises": sum(1 for g in by_prompt.values() if len(g) > 1),
        "by_provider_partition": {
            p: sum(1 for r in records if r["source_provenance"]["provider_partition"] == p)
            for p, _ in k.STAPLE_FILES
        },
        "accepted_per_exercise_min": min(r["accepted_translation_count"] for r in records),
        "accepted_per_exercise_max": max(r["accepted_translation_count"] for r in records),
        "student_histories": 0,
        "student_outcomes": 0,
        "subject_labels": 0,
    }
    return records, inventory, summary


def write_bank(
    records: list[dict[str, Any]], inventory: list[tuple[Any, ...]], out: Path
) -> dict[str, dict[str, Any]]:
    results: dict[str, dict[str, Any]] = {}
    digest = ident.write_jsonl_gz(out / k.ARTIFACTS["staple_exercise_bank"], records)
    digest["rows"] = len(records)
    results["staple_exercise_bank"] = digest
    digest = ident.write_csv_gz(
        out / k.ARTIFACTS["staple_prompt_inventory"],
        (*k.INVENTORY_COMMON, *k.STAPLE_INVENTORY_EXTRA),
        inventory,
    )
    digest["rows"] = len(inventory)
    results["staple_prompt_inventory"] = digest
    return results
