"""Join the Sonnet diagnostic commentary (AI_DIAGNOSTIC_NOT_HUMAN_GOLD) with the raw model outputs."""

import csv
import json
from pathlib import Path
from typing import Any

from buildarticle.data.c063 import sampling as sm

CONFIG = Path(__file__).resolve().parents[4] / "configs/c063/ai_diagnostics_v1.json"


def _by_item(path: Path) -> dict[str, dict[str, Any]]:
    return {r["item_id"]: r for r in map(json.loads, path.read_text(encoding="utf-8").splitlines())}


def _tags(rec: dict[str, Any]) -> list[str] | str:
    ids = sorted(t["subject_id"] for t in rec["all_tags"])
    return ids if ids else rec["classification_status"]


def build_cases(outputs: Path, sample: dict[str, Any], tax: dict[str, Any]) -> list[dict[str, Any]]:
    cfg = json.loads(CONFIG.read_text(encoding="utf-8"))
    defs = {s["subject_id"]: s for d in tax["domains"] for s in d["subdomains"]}
    meta = {s["item_id"]: s for s in [*sample["anchors"], *sample["new"]]}
    s2 = {
        (arm, p): _by_item(outputs / f"stage2_{arm}_pass{p}.jsonl") for arm in "AC" for p in (1, 2)
    }
    s1_a = [
        json.loads(ln)
        for ln in (outputs / "stage1_A_cached.jsonl").read_text(encoding="utf-8").splitlines()
    ]
    s1 = {("A", p): {r["item_id"]: r for r in s1_a if r["pass"] == p} for p in (1, 2)}
    for arm in "BC":
        for p in (1, 2):
            s1[(arm, p)] = _by_item(outputs / f"stage1_{arm}_pass{p}.jsonl")
    cases = []
    for c in cfg["cases"]:
        i = c["item_id"]
        m = meta[i]
        runs = s2 if c["stage"] == "s2" else s1
        arms = ("A", "C") if c["stage"] == "s2" else ("A", "B", "C")
        involved: set[str] = set()
        entry: dict[str, Any] = {
            "label": cfg["label"],
            "item_alias": i,
            "stage": c["stage"],
            "dataset": m["dataset"],
            "direction": m["direction"],
            "prompt": m["worker_input"]["prompt"],
            "target_reference": m["worker_input"]["target_reference"]["text"],
            "category": c["category"],
        }
        for arm in arms:
            for p in (1, 2):
                rec = runs[(arm, p)][i]
                tg = _tags(rec)
                entry[f"arm_{arm}_pass{p}"] = tg
                entry[f"arm_{arm}_pass{p}_evidence"] = {
                    t["subject_id"]: t["evidence_text"] for t in rec["all_tags"]
                }
                if isinstance(tg, list):
                    involved.update(tg)
        entry["relevant_taxonomy_definitions"] = {
            sid: defs[sid]["presence_definition"] for sid in sorted(involved) if sid in defs
        }
        entry["what_changed"] = c["what_changed"]
        entry["what_remained_unstable"] = c["what_remained_unstable"]
        entry["sonnet_diagnostic_assessment"] = c["assessment"]
        entry["remaining_uncertainty"] = c["uncertainty"]
        entry["question_for_chatgpt"] = c["question_for_chatgpt"]
        cases.append(entry)
    return cases


def blind_review(sample: dict[str, Any], out_dir: Path, per_direction: int = 10) -> int:
    """Blank human review sheet: item text + empty judgement fields; no model prediction anywhere."""
    chosen: list[dict[str, Any]] = []
    for direction in sm.DIRECTIONS:
        label = sm.dir_label(direction)
        pool = sorted(
            (s for s in sample["new"] if s["direction"] == label),
            key=lambda s: sm.order_key("blind", s["content_key"]),
        )
        chosen.extend(pool[:per_direction])
    chosen.sort(key=lambda s: sm.order_key("blind-order", s["content_key"]))
    out_dir.mkdir(parents=True, exist_ok=True)
    with (out_dir / "blind_human_review.csv").open("w", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(
            [
                "review_id",
                "direction",
                "prompt",
                "target_reference",
                "human_subjects_present",
                "human_none",
                "human_insufficient_evidence",
                "human_notes",
                "reviewer_id",
            ]
        )
        for n, s in enumerate(chosen, 1):
            w.writerow(
                [
                    f"B{n:03d}",
                    s["direction"],
                    s["worker_input"]["prompt"],
                    s["worker_input"]["target_reference"]["text"],
                    "",
                    "",
                    "",
                    "",
                    "",
                ]
            )
    with (out_dir / "blind_sample_key.csv").open("w", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["review_id", "item_id", "content_key"])
        for n, s in enumerate(chosen, 1):
            w.writerow([f"B{n:03d}", s["item_id"], s["content_key"]])
    return len(chosen)
