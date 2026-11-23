"""Gate G2: deterministic, versioned risk routing plus a stratified random control.

The router sees only Haiku outputs (one or two passes) and the item text. It never sees Jev results,
student outcomes or future data, and its configuration is hashed and frozen *before* any Jev
comparison is computed. Flags are risk signals, not error detectors: nothing here claims that a
flagged item is wrong or that an unflagged item is right.
"""

import math
import re
from typing import Any

from buildarticle.data.c06 import protocol as p
from buildarticle.data.identity.canonicalization import canonical_json, sha256

ROUTING_VERSION = "c061-routing-v1"
CONFIG: dict[str, Any] = {
    "routing_version": ROUTING_VERSION,
    "hard_flags": [
        "status_not_classified",
        "evidence_span_invalid",
        "corrupted_text_signature",
        "passes_status_differ",
        "passes_no_shared_tag",
    ],
    "soft_flags": [
        "passes_tag_sets_differ",
        "many_tags",
        "short_reference",
        "source_target_length_conflict",
        "problem_prone_subject",
    ],
    "many_tags_threshold": 4,
    "short_reference_max_words": 2,
    "length_ratio_bounds": [0.4, 2.5],
    # subjects whose C0.6 pilot diagnoses (P111, P119, P135, STAPLE over-labeling) were unstable;
    # fixed a priori from the C0.6 report, not estimated from C0.6.1 data
    "problem_prone_subjects": [
        "noun_phrase.gender_number_agreement",
        "noun_phrase.plural_formation",
        "tense_aspect.present_perfect",
        "pronouns.formal_informal_address",
    ],
    "unimplemented_trigger_note": (
        "'resembles a previously identified systematic failure' has no generalisable signature "
        "yet; it is not implemented and is not claimed"
    ),
    "random_control": {
        "seed": "c061-control-v1",
        "fraction_of_low_risk_per_stratum": 0.25,
        "minimum_per_stratum": 1,
        "strata": "dataset|track",
        "order": "sha256(seed|content_key) ascending within stratum; take the first n",
    },
}
CONFIG_SHA256 = sha256(canonical_json(CONFIG))
_CORRUPT = re.compile("[�\\d]")


def _words(text: str) -> int:
    return len(text.split())


def flags_for(item: dict[str, Any], rec1: dict[str, Any], rec2: dict[str, Any] | None) -> list[str]:
    """Risk flags for one item. ``rec2`` (second pass) enables the inter-pass flags."""
    found: list[str] = []
    recs = [r for r in (rec1, rec2) if r is not None]
    if any(r["classification_status"] != "classified" for r in recs):
        found.append("status_not_classified")
    for r in recs:
        for t in r["all_tags"]:
            if not p.evidence_present(t["evidence_text"], item, t["evidence_role"]):
                found.append("evidence_span_invalid")
                break
    prompt, ref = item["prompt"], item["target_reference"]["text"]
    if _CORRUPT.search(prompt) or _CORRUPT.search(ref):
        found.append("corrupted_text_signature")
    if rec2 is not None:
        if rec1["classification_status"] != rec2["classification_status"]:
            found.append("passes_status_differ")
        s1 = {t["subject_id"] for t in rec1["all_tags"]}
        s2 = {t["subject_id"] for t in rec2["all_tags"]}
        if s1 and s2 and not (s1 & s2):
            found.append("passes_no_shared_tag")
        elif s1 != s2:
            found.append("passes_tag_sets_differ")
    n_tags = max(len(r["all_tags"]) for r in recs)
    if n_tags >= CONFIG["many_tags_threshold"]:
        found.append("many_tags")
    if _words(ref) <= CONFIG["short_reference_max_words"]:
        found.append("short_reference")
    lo, hi = CONFIG["length_ratio_bounds"]
    if _words(prompt) and not lo <= _words(ref) / _words(prompt) <= hi:
        found.append("source_target_length_conflict")
    prone = set(CONFIG["problem_prone_subjects"])
    if any(t["subject_id"] in prone for r in recs for t in r["all_tags"]):
        found.append("problem_prone_subject")
    return sorted(set(found))


def tier_of(flags: list[str]) -> str:
    if any(f in CONFIG["hard_flags"] for f in flags):
        return "hard"
    return "soft" if flags else "low_risk"


def select_controls(low_risk: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    """Stratified deterministic control sample; records the inclusion probability per stratum."""
    cfg = CONFIG["random_control"]
    strata: dict[str, list[dict[str, Any]]] = {}
    for it in low_risk:
        strata.setdefault(f"{it['dataset']}|{it['track']}", []).append(it)
    chosen: dict[str, dict[str, Any]] = {}
    for name, items in sorted(strata.items()):
        n = max(
            cfg["minimum_per_stratum"],
            math.ceil(cfg["fraction_of_low_risk_per_stratum"] * len(items)),
        )
        n = min(n, len(items))
        ranked = sorted(items, key=lambda it: sha256(f"{cfg['seed']}|{it['content_key']}"))
        for it in ranked[:n]:
            chosen[it["content_key"]] = {
                "stratum": name,
                "stratum_size": len(items),
                "n_selected": n,
                "inclusion_probability": round(n / len(items), 6),
            }
    return chosen


def route(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """items: dicts with content_key, dataset, track, item, rec1, rec2 (or None).

    Returns one decision per item: flags, tier, selected_for_review, reason, probability.
    """
    decided = []
    for it in items:
        fl = flags_for(it["item"], it["rec1"], it["rec2"])
        decided.append({**it, "flags": fl, "tier": tier_of(fl)})
    controls = select_controls([d for d in decided if d["tier"] == "low_risk"])
    out = []
    for d in decided:
        ctl = controls.get(d["content_key"])
        if d["tier"] != "low_risk":
            reason, prob = "risk_flags:" + "+".join(d["flags"]), 1.0
        elif ctl:
            reason, prob = "random_control:" + ctl["stratum"], ctl["inclusion_probability"]
        else:
            reason, prob = "not_selected_low_risk", None
        out.append(
            {
                "content_key": d["content_key"],
                "item_id": d["item"]["item_id"],
                "dataset": d["dataset"],
                "track": d["track"],
                "flags": d["flags"],
                "tier": d["tier"],
                # review order under a budget cap: hard before soft, more flags first (controls are
                # always funded first by the plan, never dropped for cost)
                "priority_score": {"hard": 1000, "soft": 100, "low_risk": 0}[d["tier"]]
                + 10 * len(d["flags"]),
                "selected_for_review": d["tier"] != "low_risk" or ctl is not None,
                "selection_reason": reason,
                "inclusion_probability": prob,
                "control": ctl,
            }
        )
    return out
