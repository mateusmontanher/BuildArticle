# ruff: noqa: E501
"""Item universe (frozen C0.5.2 evidence), offline spaCy pass and the paired V3xV4 sample.

Nothing here calls Jev. The sample is chosen from V3 *status* and surface/structural strata only
(never from V4 output, never from a student outcome), then frozen before any paid request.
"""

import json
import math
import sqlite3
import time
from collections import Counter, defaultdict
from dataclasses import dataclass
from typing import Any

from buildarticle.data.c052 import executor as ex3
from buildarticle.data.c052 import protocol as p
from buildarticle.data.c052.sampling import SEED, interleave
from buildarticle.data.c053 import executor as ex
from buildarticle.data.c053 import linguistics as lg
from buildarticle.data.identity.canonicalization import canonical_json, sha256

SAMPLE_VERSION = "c0.5.3-paired-sample-v1"
RATES = {"out_of_taxonomy": 1.0, "ambiguous_requires_review": 0.6, "classified": 0.4}
SAMPLE_POLICY = (
    "Population: items with a complete cached V3 decision and a usable spaCy analysis of both "
    "roles. Cells = track x V3 status. Forced inclusion: the 68 C0.5/C0.5.1 anchors (V1/V2/V3 "
    "history), every out_of_taxonomy item and every STAPLE item (50, train partition). Remaining "
    "quota per cell = ceil(rate x cell size) with rate out_of_taxonomy 1.0, ambiguous 0.6, "
    "classified 0.4, filled by SHA-256-ordered round robin over groups of modality x short "
    "expression x multilabel x target-tense class. No V4 output, student outcome or score is used. "
    "The sample deliberately over-represents V3 failures, so its raw coverage is NOT representative; "
    "inverse-inclusion weights per cell are provided for population-level estimates."
)


@dataclass(frozen=True)
class ItemRec:
    item_hash: str
    payload: str
    dataset: str  # slam | staple
    track: str
    direction: str
    modality: str
    anchor: bool


def track_of(item: dict[str, Any], dataset: str) -> str:
    if dataset == "staple":
        return "en_pt"
    return "en_es" if item["target_language"] == "en" else "fr_en"


def load_universe(
    payloads: dict[str, str],
    staple: list[dict[str, Any]],
    anchors: dict[str, str],
    cohort_events: list[dict[str, Any]],
) -> tuple[dict[str, ItemRec], dict[str, Any]]:
    """Every canonical item with observable written evidence, plus an explicit exclusion tally."""
    staple_hashes = {x["canonical_item_hash"] for x in staple}
    tracks = {
        e["canonical_item_hash"]: e["track"] for e in cohort_events if e["canonical_item_hash"]
    }
    items: dict[str, ItemRec] = {}
    excluded: Counter[str] = Counter()
    for key, payload in sorted(payloads.items()):
        dataset = "staple" if key in staple_hashes else "slam"
        item = json.loads(payload)
        try:
            p.evidence_state(payload, dataset)  # type: ignore[arg-type]
        except p.MissingEvidence as error:
            excluded[f"{dataset}:{error}"] += 1
            continue
        items[key] = ItemRec(
            key,
            payload,
            dataset,
            tracks.get(key) or track_of(item, dataset),
            f"{item['source_language']}>{item['target_language']}",
            item["exercise_type"],
            key in anchors,
        )
    listening = sum(1 for e in cohort_events if not e["canonical_item_hash"])
    return items, {
        "items_with_observable_evidence": len(items),
        "items_excluded": dict(excluded),
        "slam_events_without_canonical_item_hash": listening,
        "note": "events without a canonical hash (e.g. listening) stay insufficient_source_evidence; no evidence is invented",
    }


# ------------------------------------------------------------------------------ analysis pass


def analysis_pass(
    db: sqlite3.Connection,
    pipes: lg.Pipelines,
    items: dict[str, ItemRec],
    *,
    batch_size: int = lg.BATCH_SIZE,
    allow_compute: bool = True,
) -> tuple[dict[str, dict[str, dict[str, Any]]], dict[str, Any]]:
    """Analyse every item once; reuse the cache; return analyses and run statistics.

    ``allow_compute=False`` (bundle/replay) refuses to run spaCy or to write: every analysis must
    already be cached, which makes replay deterministic and side-effect free.
    """
    pending: list[tuple[str, lg.Segment]] = []
    result: dict[str, dict[str, dict[str, Any]]] = defaultdict(dict)
    hits = 0
    total = 0
    for key, rec in sorted(items.items()):
        for seg in lg.segments_for(rec.payload, rec.dataset):
            total += 1
            if seg.language in pipes.loaded:
                fingerprint = pipes.language_fingerprint(seg.language)
                cached = ex.load_analysis(db, lg.analysis_key(seg, key, fingerprint))
                if cached is not None:
                    result[key][seg.role] = cached
                    hits += 1
                    continue
            pending.append((key, seg))
    if pending and not allow_compute:
        raise RuntimeError(f"{len(pending)} analyses are not cached; run c053-prepare first")
    started = time.perf_counter()
    computed = lg.analyze(pipes, pending, batch_size=batch_size)
    elapsed = time.perf_counter() - started
    stored = 0
    by_language: Counter[str] = Counter()
    for (key, seg), (analysis, _) in zip(pending, computed, strict=True):
        result[key][seg.role] = analysis
        stored += ex.store_analysis(db, analysis)
        by_language[seg.language] += 1
    return dict(result), {
        "segments_total": total,
        "cache_hits": hits,
        "computed": len(pending),
        "newly_stored": stored,
        "cache_hit_rate": round(hits / total, 4) if total else None,
        "seconds_computing": round(elapsed, 3),
        "seconds_per_computed_segment": round(elapsed / len(pending), 5) if pending else None,
        "computed_by_language": dict(by_language),
        "batch_size": batch_size,
    }


# ----------------------------------------------------------------------------- paired sample


def tense_class(analysis: dict[str, Any] | None) -> str:
    if not analysis or not lg.usable(analysis):
        return "unanalysed"
    verbs = analysis["signals"]["verbs"]
    if verbs == "none_observed":
        return "no_verb"
    finite = [v for v in verbs if v.get("verb_form") == "Fin"]
    if not finite:
        return "nonfinite_only"
    tense = finite[0].get("tense", "unspecified")
    return {"Past": "past", "Imp": "past", "Pqp": "past", "Pres": "present", "Fut": "future"}.get(
        tense, "unspecified"
    )


@dataclass(frozen=True)
class Candidate:
    item_hash: str
    dataset: str
    track: str
    status: str
    multilabel: bool
    modality: str
    short: bool
    anchor: bool
    tense: str

    @property
    def cell(self) -> str:
        return f"{self.track}|{self.status}"

    @property
    def group(self) -> str:
        return f"{self.modality}|short={self.short}|multi={self.multilabel}|{self.tense}"


def candidates(
    items: dict[str, ItemRec],
    analyses: dict[str, dict[str, dict[str, Any]]],
    v3: dict[str, dict[str, Any]],
) -> tuple[list[Candidate], dict[str, int]]:
    out: list[Candidate] = []
    skipped: Counter[str] = Counter()
    for key, rec in sorted(items.items()):
        if key not in v3:
            skipped["no_cached_v3"] += 1
            continue
        roles = analyses.get(key, {})
        if set(roles) != {"source_prompt", "target_reference"} or not all(
            lg.usable(a) for a in roles.values()
        ):
            skipped["spacy_analysis_unusable"] += 1
            continue
        decision = v3[key]["decision"]
        prompt = json.loads(rec.payload)["prompt_normalized"]
        out.append(
            Candidate(
                key,
                rec.dataset,
                rec.track,
                decision["status"],
                len(decision.get("subdomain_tags", [])) > 1,
                rec.modality,
                len(prompt.split()) <= 3,
                rec.anchor,
                tense_class(roles["target_reference"]),
            )
        )
    return out, dict(skipped)


def select_paired(cands: list[Candidate]) -> dict[str, Any]:
    """Deterministic stratified selection with forced inclusions and per-cell weights."""
    cells: dict[str, list[Candidate]] = defaultdict(list)
    for c in cands:
        cells[c.cell].append(c)
    selected: dict[str, dict[str, Any]] = {}
    summary: dict[str, Any] = {}
    for cell, pop in sorted(cells.items()):
        status = pop[0].status
        forced = [
            c for c in pop if c.anchor or c.dataset == "staple" or c.status == "out_of_taxonomy"
        ]
        rate = 1.0 if pop[0].dataset == "staple" else RATES[status]
        quota = min(len(pop), max(len(forced), math.ceil(rate * len(pop))))
        forced_keys = {c.item_hash for c in forced}
        groups: dict[str, list[str]] = defaultdict(list)
        for c in pop:
            if c.item_hash not in forced_keys:
                groups[c.group].append(c.item_hash)
        extra = interleave(groups, f"c053:{cell}")[: quota - len(forced)]
        chosen = [*sorted(forced_keys), *extra]
        by_hash = {c.item_hash: c for c in pop}
        for key in chosen:
            c = by_hash[key]
            selected[key] = {
                "item_hash": key,
                "dataset": c.dataset,
                "track": c.track,
                "v3_status": c.status,
                "cell": cell,
                "inclusion": (
                    "forced:anchor"
                    if c.anchor
                    else "forced:staple"
                    if c.dataset == "staple"
                    else "forced:out_of_taxonomy"
                    if c.status == "out_of_taxonomy"
                    else "stratified_round_robin"
                ),
                "group": c.group,
                "weight": round(len(pop) / len(chosen), 6),
            }
        summary[cell] = {
            "population": len(pop),
            "forced": len(forced),
            "selected": len(chosen),
            "rate_target": rate,
            "weight": round(len(pop) / len(chosen), 6),
        }
    rows = [selected[k] for k in sorted(selected)]
    by_key = {c.item_hash: c for c in cands}
    chosen_cands = [by_key[r["item_hash"]] for r in rows]
    return {
        "sample_version": SAMPLE_VERSION,
        "seed": SEED,
        "policy": SAMPLE_POLICY,
        "population": len(cands),
        "selected": len(rows),
        "cells": summary,
        "items": rows,
        "coverage": {
            "by_track": dict(Counter(c.track for c in chosen_cands)),
            "by_v3_status": dict(Counter(c.status for c in chosen_cands)),
            "by_modality": dict(Counter(c.modality for c in chosen_cands)),
            "short_expressions": sum(c.short for c in chosen_cands),
            "multilabel_v3": sum(c.multilabel for c in chosen_cands),
            "by_target_tense_class": dict(Counter(c.tense for c in chosen_cands)),
            "anchors": sum(c.anchor for c in chosen_cands),
        },
        "selection_sha256": sha256(canonical_json([r["item_hash"] for r in rows])),
        "representativeness": "NOT representative of the 355-item V3 population (failures are over-sampled); use cell weights",
    }


def v3_baseline(db: sqlite3.Connection) -> dict[str, dict[str, Any]]:
    out: dict[str, dict[str, Any]] = {}
    for (key,) in db.execute("SELECT item_hash FROM c052_results WHERE protocol='v3'"):
        row = ex3.result_row(db, key, "v3")
        if row is not None:
            out[key] = row
    return out
