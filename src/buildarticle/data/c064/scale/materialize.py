"""Materialisation and descriptive statistics over production annotations (no outcomes, no modelling).

All functions are pure over plain structures so they are tested with mocks and recomputed independently. Units are kept
apart: *prompt* frequency, *exercise* (canonical item) frequency, *event* exposure and *student* exposure.
"""

import math
from collections import Counter
from collections.abc import Iterable, Mapping
from typing import Any

from buildarticle.data.c064.g2 import taxonomy as tx

ANNOTATION_VERSION = "c064-scale-annotation-v1"


def all_tags(record: Mapping[str, Any]) -> list[str]:
    return sorted(s["subject_id"] for s in record["subjects"])


def prompt_annotation_rows(
    records: Mapping[str, dict[str, Any]],
    language_of: Mapping[str, str],
    *,
    taxonomy_version: str,
    taxonomy_sha256: str,
    protocol_fingerprint: str,
    cache_key_of: Mapping[str, str],
    model_provenance: str,
) -> list[dict[str, Any]]:
    """One row per validated prompt (restricted: ``evidence`` holds verbatim source spans). Valid empty sets kept."""
    rows = []
    for pk in sorted(records):
        rec = records[pk]
        rows.append(
            {
                "prompt_key": pk,
                "prompt_language": language_of[pk],
                "classification_status": rec["status"],
                "all_tags": all_tags(rec),
                "evidence": {s["subject_id"]: s["evidence"] for s in rec["subjects"]},
                "taxonomy_version": taxonomy_version,
                "taxonomy_sha256": taxonomy_sha256,
                "protocol_fingerprint": protocol_fingerprint,
                "classification_cache_key": cache_key_of[pk],
                "model_provenance": model_provenance,
            }
        )
    return rows


def item_subject_rows(
    item_to_prompt: Mapping[str, str], records: Mapping[str, dict[str, Any]]
) -> list[dict[str, Any]]:
    """Canonical exercise -> prompt annotation. A missing annotation is ``missing``, never ``none``."""
    rows = []
    for item in sorted(item_to_prompt):
        pk = item_to_prompt[item]
        rec = records.get(pk)
        rows.append(
            {
                "canonical_item_hash": item,
                "prompt_key": pk,
                "all_tags": all_tags(rec) if rec else [],
                "annotation_version": ANNOTATION_VERSION,
                "annotation_status": rec["status"] if rec else "missing",
            }
        )
    return rows


def percentile(sorted_values: list[int], q: float) -> float:
    if not sorted_values:
        return math.nan
    pos = (len(sorted_values) - 1) * q
    lo, hi = math.floor(pos), math.ceil(pos)
    return sorted_values[lo] + (sorted_values[hi] - sorted_values[lo]) * (pos - lo)


def label_density(records: Mapping[str, dict[str, Any]]) -> dict[str, Any]:
    sizes = sorted(len(r["subjects"]) for r in records.values())
    n = len(sizes)
    return {
        "prompts": n,
        "mean": (sum(sizes) / n) if n else None,
        "median": percentile(sizes, 0.5) if n else None,
        "min": sizes[0] if n else None,
        "max": sizes[-1] if n else None,
        "percentiles": {f"p{p}": percentile(sizes, p / 100) for p in (5, 25, 50, 75, 90, 95, 99)},
        "valid_none": sum(1 for r in records.values() if r["status"] == "none"),
        "valid_none_fraction": (sum(1 for r in records.values() if r["status"] == "none") / n)
        if n
        else None,
        "distribution": dict(sorted(Counter(sizes).items())),
    }


def subject_frequencies(
    subject_ids: Iterable[str],
    records: Mapping[str, dict[str, Any]],
    item_to_prompt: Mapping[str, str] | None = None,
    prompt_events: Mapping[str, int] | None = None,
    prompt_students: Mapping[str, set[str]] | None = None,
) -> list[dict[str, Any]]:
    """Per subject: prompt count, exercise count, event exposure and distinct-student exposure (units never mixed)."""
    tags = {pk: set(all_tags(r)) for pk, r in records.items()}
    item_count: Counter[str] = Counter()
    if item_to_prompt:
        for pk in item_to_prompt.values():
            item_count[pk] += 1
    out = []
    for sid in sorted(subject_ids):
        pks = [pk for pk, t in tags.items() if sid in t]
        row: dict[str, Any] = {
            "subject_id": sid,
            "prompts": len(pks),
            "prompt_fraction": (len(pks) / len(tags)) if tags else None,
        }
        if item_to_prompt is not None:
            row["exercises"] = sum(item_count[pk] for pk in pks)
        if prompt_events is not None:
            row["events"] = sum(prompt_events.get(pk, 0) for pk in pks)
        if prompt_students is not None:
            row["students"] = (
                len(set().union(*(prompt_students.get(pk, set()) for pk in pks))) if pks else 0
            )
        out.append(row)
    return out


def cooccurrence(
    subject_ids: list[str],
    records: Mapping[str, dict[str, Any]],
    prompt_events: Mapping[str, int] | None = None,
) -> list[dict[str, Any]]:
    """Pairwise counts, Jaccard, conditional co-occurrence, prompt prevalence and (A1) event-weighted prevalence."""
    tags = {pk: set(all_tags(r)) for pk, r in records.items()}
    n = len(tags)
    total_events = sum(prompt_events.get(pk, 0) for pk in tags) if prompt_events else 0
    single = {s: sum(1 for t in tags.values() if s in t) for s in subject_ids}
    rows = []
    for i, a in enumerate(sorted(subject_ids)):
        for b in sorted(subject_ids)[i + 1 :]:
            both = sum(1 for t in tags.values() if a in t and b in t)
            union = single[a] + single[b] - both
            row: dict[str, Any] = {
                "subject_a": a,
                "subject_b": b,
                "cooccurrence_prompts": both,
                "jaccard": (both / union) if union else 0.0,
                "p_b_given_a": (both / single[a]) if single[a] else None,
                "p_a_given_b": (both / single[b]) if single[b] else None,
                "prevalence_a": (single[a] / n) if n else None,
                "prevalence_b": (single[b] / n) if n else None,
            }
            if prompt_events is not None and total_events:
                ev_both = sum(
                    prompt_events.get(pk, 0) for pk, t in tags.items() if a in t and b in t
                )
                row["event_weighted_cooccurrence"] = ev_both / total_events
            rows.append(row)
    return rows


def shared_candidate_ids(taxonomy: dict[str, Any]) -> list[str]:
    """Provisional shared recommendation candidates: applicable in es AND en, recommendation_candidate != not_candidate."""
    return sorted(
        s["subject_id"]
        for s in tx.all_subjects(taxonomy)
        if set(s["applicable_languages"]) == {"es", "en"}
        and s["recommendation_candidate"] != "not_candidate"
    )


def shared_candidate_coverage(
    taxonomy: dict[str, Any],
    slam: Mapping[str, Mapping[str, Any]],
    staple: Mapping[str, Mapping[str, Any]],
) -> list[dict[str, Any]]:
    """Per candidate: SLAM prompt/exercise/event/student support and STAPLE bank coverage (no thresholds applied)."""
    by_id = {s["subject_id"]: s for s in tx.all_subjects(taxonomy)}
    rows = []
    for sid in shared_candidate_ids(taxonomy):
        sl, sp = slam.get(sid), staple.get(sid)
        rows.append(
            {
                "subject_id": sid,
                "slam_train_prompts": sl["prompts"] if sl else None,
                "slam_train_exercises": sl["exercises"] if sl else None,
                "slam_train_event_exposure": sl["events"] if sl else None,
                "slam_train_students": sl["students"] if sl else None,
                "staple_exercises": sp["exercises"] if sp else None,
                "present_in_both": bool(sl and sp and sl["prompts"] > 0 and sp["prompts"] > 0),
                "conceptual_equivalence_status": by_id[sid]["cross_language_equivalence_status"],
                "recommendation_candidate_flag": by_id[sid]["recommendation_candidate"],
                "documented_limitations": by_id[sid]["remaining_limitations"],
            }
        )
    return rows
