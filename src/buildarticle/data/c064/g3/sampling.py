"""Deterministic G3 samples: targeted regression set (<=24 G2 prompts) and the fresh independent validation sample.

Fresh sample: 30 SLAM Spanish prompts (frozen training-student prompt inventory only) + 30 STAPLE English prompts
(provider training subset), stratified by length tertile (and SLAM modality) with a recorded seed. It excludes every
G2 pilot prompt (classified, reference-annotated or used in development), every diagnostic prompt, every taxonomy
example sentence and every targeted prompt. No outcome, prediction or difficulty proxy is used; metadata only.
"""

import csv
import hashlib
import io
import json
import re
import unicodedata
from pathlib import Path
from typing import Any

from buildarticle.data.c064.g2 import sampling as s2
from buildarticle.data.c064.g3 import common as c

SEED = "c064-g3-fresh-v1"
N_FRESH_PER_DATASET = 30
N_REFERENCE_PER_DATASET = 15
SLAM_ALLOC = {  # 5 per (length bucket, modality) stratum
    (b, m): 5 for b in s2.LENGTH_BUCKETS for m in ("reverse_translate", "reverse_tap")
}
STAPLE_ALLOC = dict.fromkeys(s2.LENGTH_BUCKETS, 10)
REFERENCE_QUOTA = {"short": 5, "medium": 5, "long": 5}
MAX_TARGETED = 24
FRESH_DIR = c.OUT / "fresh"
TARGETED_DIR = c.OUT / "targeted"

TARGETED_GNA_DISAGREEMENT = "gender_number_agreement disagreement between the two G2 passes"
TARGETED_BOUNDARY = {
    "PL005": "boundary case affected by the copula_selection narrowing: estar+gerundio (auxiliary only) was labelled copula_auxiliary_selection in G2",
}


def norm_text(text: str) -> str:
    t = unicodedata.normalize("NFKC", text).lower()
    t = re.sub(r"[^\w\s]", " ", t)
    return re.sub(r"\s+", " ", t).strip()


def rank_key(salt: str, prompt_key: str) -> str:
    return hashlib.sha256(f"{SEED}|{salt}|{prompt_key}".encode()).hexdigest()


def g2_units() -> list[dict[str, Any]]:
    return c.jl_read(c.G2_PILOT / "sample/pilot_prompts.restricted.jsonl")


def exclusion_sets(extra_examples: list[str]) -> tuple[set[str], set[str], dict[str, int]]:
    """Excluded prompt keys and normalised texts (G2 pilot, diagnostics, taxonomy examples)."""
    pilot = g2_units()
    keys = {u["prompt_key"] for u in pilot}
    texts = {norm_text(u["original_prompt"]) for u in pilot}
    diag = c.jl_read(c.G2_PILOT / "diagnostics/diagnostic_suite.jsonl")
    texts |= {norm_text(d["original_prompt"]) for d in diag}
    texts |= {norm_text(x) for x in extra_examples if x.strip()}
    counts = {
        "g2_pilot_prompt_keys": len(keys),
        "g2_pilot_and_diagnostic_and_example_texts": len(texts),
    }
    return keys, texts, counts


def taxonomy_example_strings(*taxonomies: dict[str, Any]) -> list[str]:
    out: list[str] = []
    for tax in taxonomies:
        for d in tax["domains"]:
            for s in d["subjects"]:
                for k in (
                    "spanish_positive_examples",
                    "spanish_negative_examples",
                    "english_positive_examples",
                    "english_negative_examples",
                ):
                    out += list(s[k])
    return out


def build_fresh(taxonomies: list[dict[str, Any]]) -> dict[str, Any]:
    ex_keys, ex_texts, excl_counts = exclusion_sets(taxonomy_example_strings(*taxonomies))
    sf = [
        p
        for p in s2.slam_frame()
        if p["prompt_key"] not in ex_keys and norm_text(p["original_prompt"]) not in ex_texts
    ]
    tf = [
        p
        for p in s2.staple_frame()
        if p["prompt_key"] not in ex_keys and norm_text(p["original_prompt"]) not in ex_texts
    ]
    # tertile cut points are those of the *complete* frame so buckets keep the G2 meaning
    s_cuts = s2.tertile_cuts([p["length_words"] for p in s2.slam_frame()])
    t_cuts = s2.tertile_cuts([p["length_words"] for p in s2.staple_frame()])
    for p in sf:
        p["length_bucket"] = s2.bucket(p["length_words"], s_cuts)
    for p in tf:
        p["length_bucket"] = s2.bucket(p["length_words"], t_cuts)

    def select(
        frame: list[dict[str, Any]], alloc: dict[Any, int], keyf: Any
    ) -> list[dict[str, Any]]:
        strata: dict[Any, list[dict[str, Any]]] = {}
        for p in frame:
            strata.setdefault(keyf(p), []).append(p)
        chosen = []
        for stratum, n in alloc.items():
            pool = sorted(
                strata.get(stratum, []), key=lambda p: rank_key("select", p["prompt_key"])
            )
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

    slam = select(sf, SLAM_ALLOC, lambda p: (p["length_bucket"], p["modality"]))
    staple = select(tf, STAPLE_ALLOC, lambda p: p["length_bucket"])
    sample = sorted(
        [*slam, *staple], key=lambda p: (p["dataset"], p["stratum"], p["selection_rank"])
    )
    for i, p in enumerate(sample, 1):
        p["fresh_id"] = f"FR{i:03d}"
        p["in_reference_subset"] = False
    for ds in ("slam", "staple"):
        for b, n in REFERENCE_QUOTA.items():
            pool = sorted(
                (p for p in sample if p["dataset"] == ds and p["length_bucket"] == b),
                key=lambda p: rank_key("reference", p["prompt_key"]),
            )
            for p in pool[:n]:
                p["in_reference_subset"] = True
    return {
        "sample": sample,
        "frames": {
            "slam": {
                "candidates_after_exclusion": len(sf),
                "length_cut_points_words": list(s_cuts),
            },
            "staple": {
                "candidates_after_exclusion": len(tf),
                "length_cut_points_words": list(t_cuts),
            },
        },
        "exclusions": excl_counts,
    }


MANIFEST_COLUMNS = [
    "fresh_id",
    "dataset",
    "prompt_key",
    "prompt_language",
    "stratum",
    "length_bucket",
    "length_words",
    "modality",
    "selection_rank",
    "in_reference_subset",
]


def manifest_csv(sample: list[dict[str, Any]]) -> str:
    buf = io.StringIO(newline="")
    w = csv.writer(buf, lineterminator="\n")
    w.writerow(MANIFEST_COLUMNS)
    for p in sample:
        w.writerow(
            [
                str(p[col]).lower() if isinstance(p[col], bool) else p[col]
                for col in MANIFEST_COLUMNS
            ]
        )
    return buf.getvalue()


def freeze_fresh(taxonomies: list[dict[str, Any]], out: Path = FRESH_DIR) -> dict[str, Any]:
    """Write the fresh sample once. Prompt text goes only to the restricted file; metadata to the manifest."""
    built = build_fresh(taxonomies)
    sample = built["sample"]
    manifest_text = manifest_csv(sample)
    prompts_text = c.jl_text(
        [
            {
                k: p[k]
                for k in ("fresh_id", "dataset", "prompt_key", "prompt_language", "original_prompt")
            }
            for p in sample
        ]
    )
    meta = {
        "sampling_seed": SEED,
        "sampling_frame": built["frames"],
        "exclusions": built["exclusions"],
        "stratification_rules": {
            "slam": "length tertile (G2 cut points over the full training-inventory frame) x primary training modality; 5 per stratum",
            "staple": "length tertile over the provider-train frame; 10 per stratum",
            "within_stratum_order": "ascending SHA-256 of '<seed>|select|<prompt_key>'",
            "reference_subset": "15 per dataset, length-stratified 5/5/5, ascending SHA-256 of '<seed>|reference|<prompt_key>'",
        },
        "exclusion_rules": [
            "every G2 pilot prompt key (100 classified prompts incl. the 40 reference prompts)",
            "every G2 pilot / diagnostic / taxonomy-example text after NFKC, lowercase and punctuation normalisation",
            "every targeted regression prompt (a subset of the G2 pilot)",
        ],
        "selected_prompt_keys": {
            ds: sorted(p["prompt_key"] for p in sample if p["dataset"] == ds)
            for ds in ("slam", "staple")
        },
        "sampling_script_sha256": c.sha256_lf_file(Path(__file__)),
        "fresh_manifest_sha256": c.sha256_text(manifest_text),
        "frozen_input_manifest": "data/manifests/c064_g1_selection_manifest.json",
        "uses_student_outcomes": False,
        "note": "A stratified sample of 60 prompts is not representative of the corpus distribution; do not extrapolate frequencies.",
    }
    for name, text in {
        "fresh_sample_manifest.csv": manifest_text,
        "fresh_sample_meta.json": json.dumps(meta, indent=2, sort_keys=True, ensure_ascii=False)
        + "\n",
        "fresh_prompts.restricted.jsonl": prompts_text,
    }.items():
        p = out / name
        if p.exists() and p.read_text(encoding="utf-8") != text:
            raise FileExistsError(f"{p} is frozen and differs from the regenerated sample")
        c.write_text(p, text)
    return meta


def build_targeted() -> list[dict[str, Any]]:
    """Up to 24 distinct G2 pilot prompts with the rationale for each (deduplicated)."""
    disputed = c.G2_OUT / "analysis/disputed_labels.csv"
    rationale: dict[str, list[str]] = {}
    with disputed.open(encoding="utf-8", newline="") as fh:
        for r in csv.DictReader(fh):
            short = r["subject_id"].split(".")[1]
            rationale.setdefault(r["pilot_id"], []).append(
                f"disputed label {short} ({r['dispute']})"
            )
    p1 = {
        r["unit_id"]: set(r["subjects"])
        for r in c.jl_read(c.G2_OUT / "analysis/pass_1_export.jsonl")
    }
    p2 = {
        r["unit_id"]: set(r["subjects"])
        for r in c.jl_read(c.G2_OUT / "analysis/pass_2_export.jsonl")
    }
    gna = "noun_phrase.gender_number_agreement"
    for pid in sorted(p for p in p1 if p.startswith("PL")):
        if (gna in p1[pid]) != (gna in p2.get(pid, set())):
            rationale.setdefault(pid, []).append(TARGETED_GNA_DISAGREEMENT)
    for pid, why in TARGETED_BOUNDARY.items():
        rationale.setdefault(pid, []).append(why)
    ids = sorted(rationale)
    if len(ids) > MAX_TARGETED:
        raise ValueError(f"targeted sample would have {len(ids)} prompts (> {MAX_TARGETED})")
    units = {u["pilot_id"]: u for u in g2_units()}
    return [
        {
            "pilot_id": pid,
            "dataset": units[pid]["dataset"],
            "prompt_key": units[pid]["prompt_key"],
            "prompt_language": units[pid]["prompt_language"],
            "rationale": "; ".join(rationale[pid]),
        }
        for pid in ids
    ]


def freeze_targeted(out: Path = TARGETED_DIR) -> list[dict[str, Any]]:
    rows = build_targeted()
    buf = io.StringIO(newline="")
    cols = ["pilot_id", "dataset", "prompt_key", "prompt_language", "rationale"]
    w = csv.writer(buf, lineterminator="\n")
    w.writerow(cols)
    for r in rows:
        w.writerow([r[k] for k in cols])
    path = out / "targeted_sample_manifest.csv"
    if path.exists() and path.read_text(encoding="utf-8") != buf.getvalue():
        raise FileExistsError(f"{path} is frozen and differs")
    c.write_text(path, buf.getvalue())
    return rows


def verify_fresh(taxonomies: list[dict[str, Any]], out: Path = FRESH_DIR) -> dict[str, Any]:
    """Regenerate the fresh sample and compare it byte for byte with the frozen files.

    The frozen ``sampling_script_sha256`` records the source file at freeze time; if the source was later reformatted
    that field differs while the selection (manifest and restricted prompts) must still reproduce exactly.
    """
    built = build_fresh(taxonomies)
    sample = built["sample"]
    manifest_text = manifest_csv(sample)
    prompts_text = c.jl_text(
        [
            {
                k: p[k]
                for k in ("fresh_id", "dataset", "prompt_key", "prompt_language", "original_prompt")
            }
            for p in sample
        ]
    )
    frozen_meta = json.loads((out / "fresh_sample_meta.json").read_text(encoding="utf-8"))
    return {
        "manifest_identical": (out / "fresh_sample_manifest.csv").read_text(encoding="utf-8")
        == manifest_text,
        "prompts_identical": (out / "fresh_prompts.restricted.jsonl").read_text(encoding="utf-8")
        == prompts_text,
        "manifest_sha256_matches_meta": c.sha256_text(manifest_text)
        == frozen_meta["fresh_manifest_sha256"],
        "script_sha256_at_freeze": frozen_meta["sampling_script_sha256"],
        "script_sha256_now": c.sha256_lf_file(Path(__file__)),
        "script_unchanged_since_freeze": frozen_meta["sampling_script_sha256"]
        == c.sha256_lf_file(Path(__file__)),
    }
