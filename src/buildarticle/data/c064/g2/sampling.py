"""Deterministic pilot sampling (50 SLAM Spanish + 50 STAPLE English prompts) and reference subset.

Only observable metadata is used: prompt length, SLAM modality and provider partition. No outcomes, no
classification output. SLAM candidates are restricted to prompts that occur in the frozen *training* event index;
validation/test event files are never opened.
"""

import csv
import gzip
import hashlib
import json
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[5]
G1 = ROOT / "data/processed/m1_1_c064_g1"
SEED = "c064-g2-pilot-v1"
N_PER_DATASET = 50
N_REFERENCE_PER_DATASET = 20
LENGTH_BUCKETS = ("short", "medium", "long")
SLAM_ALLOCATION = {  # (length bucket, modality) -> prompts; sums to 50, balanced across the six strata
    ("short", "reverse_translate"): 9,
    ("short", "reverse_tap"): 8,
    ("medium", "reverse_translate"): 8,
    ("medium", "reverse_tap"): 9,
    ("long", "reverse_translate"): 8,
    ("long", "reverse_tap"): 8,
}
STAPLE_ALLOCATION = {"short": 17, "medium": 17, "long": 16}


def _rows(path: Path) -> Any:
    with gzip.open(path, "rt", encoding="utf-8", newline="") as fh:
        yield from csv.DictReader(fh)


def rank_key(salt: str, prompt_key: str) -> str:
    return hashlib.sha256(f"{SEED}|{salt}|{prompt_key}".encode()).hexdigest()


def words(text: str) -> int:
    return len(text.split())


def tertile_cuts(lengths: list[int]) -> tuple[int, int]:
    """Lower/upper cut points: short <= c1 < medium <= c2 < long (empirical tertiles of the frame)."""
    s = sorted(lengths)
    return s[len(s) // 3 - 1], s[2 * len(s) // 3 - 1]


def bucket(n: int, cuts: tuple[int, int]) -> str:
    return "short" if n <= cuts[0] else "medium" if n <= cuts[1] else "long"


def slam_frame(g1: Path = G1) -> list[dict[str, Any]]:
    """Distinct SLAM prompts occurring in the frozen training event index (metadata only)."""
    mod: dict[str, dict[str, int]] = {}
    for r in _rows(g1 / "slam/events/slam_events_train.csv.gz"):
        mod.setdefault(r["prompt_key"], {}).setdefault(r["modality"], 0)
        mod[r["prompt_key"]][r["modality"]] += 1
    frame = []
    for r in _rows(g1 / "slam/slam_prompt_inventory.csv.gz"):
        if int(r["event_count_train"]) <= 0:
            continue
        counts = mod[r["prompt_key"]]
        primary = sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))[0][0]
        frame.append(
            {
                "dataset": "slam",
                "prompt_key": r["prompt_key"],
                "prompt_language": r["language"],
                "original_prompt": r["original_prompt"],
                "modality": primary,
                "modalities_in_train": "+".join(sorted(counts)),
                "length_words": words(r["original_prompt"]),
            }
        )
    return frame


def staple_frame(g1: Path = G1) -> list[dict[str, Any]]:
    frame = []
    for r in _rows(g1 / "staple/staple_prompt_inventory.csv.gz"):
        if "partitions=train" not in r["source_provenance"]:
            continue
        frame.append(
            {
                "dataset": "staple",
                "prompt_key": r["prompt_key"],
                "prompt_language": r["language"],
                "original_prompt": r["original_prompt"],
                "modality": "n/a",
                "modalities_in_train": "n/a",
                "length_words": words(r["original_prompt"]),
            }
        )
    return frame


def _select(
    frame: list[dict[str, Any]], allocation: dict[Any, int], keyf: Any
) -> list[dict[str, Any]]:
    strata: dict[Any, list[dict[str, Any]]] = {}
    for p in frame:
        strata.setdefault(keyf(p), []).append(p)
    chosen: list[dict[str, Any]] = []
    for stratum, n in allocation.items():
        pool = sorted(strata.get(stratum, []), key=lambda p: rank_key("select", p["prompt_key"]))
        if len(pool) < n:
            raise ValueError(f"stratum {stratum} has {len(pool)} candidates, {n} required")
        for rank, p in enumerate(pool[:n], 1):
            chosen.append(
                {
                    **p,
                    "stratum": "|".join(stratum) if isinstance(stratum, tuple) else stratum,
                    "selection_rank": rank,
                }
            )
    return chosen


def build_sample(g1: Path = G1) -> dict[str, Any]:
    sf = slam_frame(g1)
    tf = staple_frame(g1)
    s_cuts = tertile_cuts([p["length_words"] for p in sf])
    t_cuts = tertile_cuts([p["length_words"] for p in tf])
    for p in sf:
        p["length_bucket"] = bucket(p["length_words"], s_cuts)
    for p in tf:
        p["length_bucket"] = bucket(p["length_words"], t_cuts)
    slam = _select(sf, SLAM_ALLOCATION, lambda p: (p["length_bucket"], p["modality"]))
    staple = _select(tf, STAPLE_ALLOCATION, lambda p: p["length_bucket"])
    sample = sorted(
        [*slam, *staple], key=lambda p: (p["dataset"], p["stratum"], p["selection_rank"])
    )
    for i, p in enumerate(sample, 1):
        p["pilot_id"] = f"PL{i:03d}"
    mark_reference(sample)
    return {
        "sample": sample,
        "frames": {
            "slam": {
                "description": "SLAM 20190204 en_es es_to_en prompts occurring in the frozen training event index",
                "candidate_count": len(sf),
                "length_cut_points_words": list(s_cuts),
            },
            "staple": {
                "description": "STAPLE 2020 en_pt prompts whose provider partition is train",
                "candidate_count": len(tf),
                "length_cut_points_words": list(t_cuts),
            },
        },
    }


def mark_reference(sample: list[dict[str, Any]]) -> None:
    """Reference subset: 20 per dataset, stratified by length bucket (7/7/6), deterministic."""
    quota = {"short": 7, "medium": 7, "long": 6}
    for ds in ("slam", "staple"):
        for b, n in quota.items():
            pool = sorted(
                (p for p in sample if p["dataset"] == ds and p["length_bucket"] == b),
                key=lambda p: rank_key("reference", p["prompt_key"]),
            )
            for p in pool:
                p["in_reference_subset"] = False
            for p in pool[:n]:
                p["in_reference_subset"] = True


MANIFEST_COLUMNS = [
    "pilot_id",
    "dataset",
    "prompt_key",
    "prompt_language",
    "stratum",
    "length_bucket",
    "length_words",
    "modality",
    "modalities_in_train",
    "selection_rank",
    "in_reference_subset",
]


def manifest_csv(sample: list[dict[str, Any]]) -> str:
    import io

    buf = io.StringIO(newline="")
    w = csv.writer(buf, lineterminator="\n")
    w.writerow(MANIFEST_COLUMNS)
    for p in sample:
        w.writerow(
            [str(p[c]).lower() if isinstance(p[c], bool) else p[c] for c in MANIFEST_COLUMNS]
        )
    return buf.getvalue()


def freeze(out: Path, g1: Path = G1) -> dict[str, Any]:
    """Write the sample once; refuse to overwrite a differing frozen sample."""
    built = build_sample(g1)
    sample = built["sample"]
    manifest_text = manifest_csv(sample)
    prompts_text = "".join(
        json.dumps(
            {
                k: p[k]
                for k in ("pilot_id", "dataset", "prompt_key", "prompt_language", "original_prompt")
            },
            ensure_ascii=False,
        )
        + "\n"
        for p in sample
    )
    meta = {
        "sampling_frame": built["frames"],
        "sampling_seed": SEED,
        "stratification_rules": {
            "slam": "length tertile (words, empirical over the frame) x primary training modality; allocation "
            + json.dumps({"|".join(k): v for k, v in SLAM_ALLOCATION.items()}, sort_keys=True),
            "staple": "length tertile (words) over the provider-train frame; allocation "
            + json.dumps(STAPLE_ALLOCATION),
            "within_stratum_order": "ascending SHA-256 of '<seed>|select|<prompt_key>'",
            "reference_subset": "20 per dataset, length-stratified 7/7/6, ascending SHA-256 of '<seed>|reference|<prompt_key>'",
        },
        "candidate_count": {
            "slam": built["frames"]["slam"]["candidate_count"],
            "staple": built["frames"]["staple"]["candidate_count"],
        },
        "selected_prompt_keys": {
            ds: sorted(p["prompt_key"] for p in sample if p["dataset"] == ds)
            for ds in ("slam", "staple")
        },
        "sampling_script_sha256": hashlib.sha256(
            Path(__file__).read_bytes().replace(b"\r\n", b"\n")
        ).hexdigest(),
        "sample_manifest_sha256": hashlib.sha256(manifest_text.encode("utf-8")).hexdigest(),
        "frozen_input_manifest": "data/manifests/c064_g1_selection_manifest.json",
        "note": "A stratified pilot is not representative of the corpus distribution; do not extrapolate frequencies.",
    }
    out.mkdir(parents=True, exist_ok=True)
    files = {
        "sample_manifest.csv": manifest_text,
        "sample_meta.json": json.dumps(meta, indent=2, sort_keys=True, ensure_ascii=False) + "\n",
        "pilot_prompts.restricted.jsonl": prompts_text,
    }
    for name, text in files.items():
        p = out / name
        if p.exists() and p.read_text(encoding="utf-8") != text:
            raise FileExistsError(f"{p} is frozen and differs from the regenerated sample")
        p.write_text(text, encoding="utf-8", newline="\n")
    return meta
