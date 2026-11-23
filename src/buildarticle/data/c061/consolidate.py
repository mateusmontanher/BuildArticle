"""Tag-level consolidation: provenance and review states, never a claim of ground truth.

Each subject tag is observed (or not) in Haiku pass 1, Haiku pass 2 and, when a valid cached V3 row
exists, Jev V3. The consolidated row keeps every observation. No union, intersection or majority
vote is imposed: the tag ``review_status`` says only how much independent observation supports it.
``classification_status`` (the original four-state vocabulary) is carried separately from
``review_status``. Sonnet verdicts are AI adjudications, not human gold, and are applied only from
an explicit verdict file; absent a verdict a disputed tag stays disputed.
"""

import json
from pathlib import Path
from typing import Any

SNAPSHOT_VERSION = "c061-snapshot-v1"
TAG_STATES = (
    "provisional_single_model",
    "interpass_stable",
    "cross_model_corroborated",
    "disputed",
    "adjudicated_provisional",
    "unresolved",
)
VERDICTS = ("accept", "reject", "unresolved")


def _tag_state(p1: bool, p2: bool, jev: bool | None, jev_classified: bool) -> tuple[str, str]:
    """(review_status, reason) before any Sonnet verdict."""
    if jev and not (p1 or p2):
        return "disputed", "Jev V3 only; no Haiku pass proposed it"
    if jev:
        return "cross_model_corroborated", "Haiku and Jev V3 both proposed it" + (
            "" if p1 and p2 else " (Haiku in one pass only)"
        )
    if jev_classified and not jev:
        base = "Haiku-stable but absent from Jev V3" if p1 and p2 else "Haiku one pass; Jev absent"
        return "disputed", base
    if p1 and p2:
        return "interpass_stable", "both Haiku passes; no Jev observation"
    return "disputed", "one Haiku pass only; no Jev observation"


def _detail(rec: dict[str, Any] | None) -> dict[str, dict[str, Any]]:
    return {t["subject_id"]: t for t in (rec["all_tags"] if rec else [])}


def consolidate_unit(
    unit: dict[str, Any],
    jev_rows: list[dict[str, Any]],
    verdicts: dict[str, dict[str, Any]],
) -> dict[str, Any]:
    """One consolidated record for a unit. ``jev_rows`` are cached V3 observations (0..2)."""
    r1, r2 = unit["rec1"], unit["rec2"]
    d1, d2 = _detail(r1), _detail(r2)
    jev_classified = [j for j in jev_rows if j["status"] == "classified"]
    jev_sets = [set(j["tags"]) for j in jev_classified]
    subjects = sorted(set(d1) | set(d2) | {s for js in jev_sets for s in js})
    tags = []
    for sid in subjects:
        p1, p2 = sid in d1, sid in d2
        jev_present: bool | None = None
        if jev_classified:
            jev_present = any(sid in js for js in jev_sets)
        status, reason = _tag_state(p1, p2, jev_present, bool(jev_classified))
        src = d1.get(sid) or d2.get(sid)
        verdict = verdicts.get(f"{unit['unit_id']}|{sid}")
        sonnet = None
        if verdict:
            sonnet = verdict["verdict"]
            status = "unresolved" if sonnet == "unresolved" else "adjudicated_provisional"
        tags.append(
            {
                "subject_id": sid,
                "proposed_by": [
                    *(["haiku_pass1"] if p1 else []),
                    *(["haiku_pass2"] if p2 else []),
                    *(["jev_v3"] if jev_present else []),
                ],
                "first_pass_presence": p1,
                "second_pass_presence": p2,
                "jev_presence": jev_present,
                "evidence_role": src["evidence_role"] if src else None,
                "evidence_text": src["evidence_text"] if src else None,
                "justification": src["pedagogical_justification"] if src else None,
                "evidence_strength_pass1": d1[sid]["evidence_strength"] if p1 else None,
                "evidence_strength_pass2": d2[sid]["evidence_strength"] if p2 else None,
                "source_model": "claude-haiku-5-5 (self-reported)" if src else "jev-1.14.0",
                "protocol_version": "c0.6-haiku-direct-v2"
                if src
                else "c0.5.2-jev-hier-choice-noul-v3",
                "review_status": status,
                "review_reason": reason,
                "sonnet_verdict": sonnet,
                "sonnet_rationale": verdict["rationale"] if verdict else None,
            }
        )
    s1, s2 = r1["classification_status"], r2["classification_status"]
    states = {t["review_status"] for t in tags}
    if not tags:
        item_review = (
            "insufficient_source_evidence"
            if "insufficient_source_evidence" in (s1, s2)
            else ("disputed" if s1 != s2 else "provisional_single_model")
        )
        if s1 == s2 and s1 in {"out_of_taxonomy", "ambiguous_requires_review"}:
            item_review = "interpass_stable"
    elif "unresolved" in states or "disputed" in states:
        item_review = "disputed" if "disputed" in states else "unresolved"
    elif states == {"adjudicated_provisional"}:
        item_review = "adjudicated_provisional"
    elif states <= {"cross_model_corroborated", "interpass_stable"} and s1 == s2:
        item_review = (
            "cross_model_corroborated"
            if "cross_model_corroborated" in states
            else "interpass_stable"
        )
    else:
        item_review = "disputed" if s1 != s2 else "adjudicated_provisional"
    return {
        "label_snapshot_version": SNAPSHOT_VERSION,
        "population": unit["population"],
        "item_id": unit["item"]["item_id"],
        "unit_id": unit["unit_id"],
        "content_key": unit["content_key"],
        "canonical_item_hashes": unit["hashes"],
        "dataset": unit["dataset"],
        "track": unit["track"],
        "classification_status_pass1": s1,
        "classification_status_pass2": s2,
        "classification_status_jev_v3": [j["status"] for j in jev_rows],
        "review_status": item_review,
        "tags": tags,
        "taxonomy_version": "pedagogical-hierarchical-c0.5.2-v1",
        "human_gold": False,
        "note": "agreement is not accuracy; no human annotation; provenance states only",
    }


def load_verdicts(path: Path) -> dict[str, dict[str, Any]]:
    if not path.exists():
        return {}
    raw = json.loads(path.read_text(encoding="utf-8"))
    out = {}
    for v in raw["verdicts"]:
        if v["verdict"] not in VERDICTS:
            raise ValueError(f"invalid verdict {v['verdict']!r}")
        out[f"{v['unit_id']}|{v['subject_id']}"] = v
    return out
