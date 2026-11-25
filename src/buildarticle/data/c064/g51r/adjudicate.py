"""Phase 2 — pre-registered, deterministic disposition of every candidate (reconciliation AFTER the blinded review).

Rules (frozen before any review output was read; ``RULES_VERSION``):

R1  G5 reuse: a candidate whose (prompt, subject) carries a G5 adjudication is decided by it, with G5 provenance and no
    new inference: production_omission -> CONFIRMED_OMISSION; taxonomy_ambiguity -> AMBIGUOUS;
    insufficient_evidence -> INSUFFICIENT_EVIDENCE; reviewer_error / evidence_consistent_false_alarm ->
    ALREADY_CORRECT; anything else -> AMBIGUOUS. The correction evidence is the G5 reviewer's verbatim evidence.
R2  No valid G5.1-R review output (after at most one technical retry) -> INSUFFICIENT_EVIDENCE.
R3  Review AMBIGUOUS -> AMBIGUOUS.
R4  Review NOT_SUPPORTED -> ALREADY_CORRECT, unless the G5 blinded reviewer had marked the subject SUPPORTED for the
    same prompt (cross-review conflict) -> AMBIGUOUS.
R5  Review SUPPORTED -> CONFIRMED_OMISSION, unless (a) the candidate is a hard counterexample (every marker explained
    by a v2.1 exclusion) -> AMBIGUOUS, or (b) the G5 blinded reviewer had marked the subject NOT supported and not
    ambiguous for the same prompt (cross-review conflict) -> AMBIGUOUS.
R6  Calibration gate per defect: if any NEGATIVE control is judged SUPPORTED, or two or more POSITIVE controls are judged
    NOT_SUPPORTED, the reviewer is not calibrated for that defect and every review-derived (R5) CONFIRMED_OMISSION of
    that defect is held (decision kept, ``approved_for_correction`` False, reason CALIBRATION_HOLD).
R7  Only CONFIRMED_OMISSION / CONFIRMED_INCORRECT_INCLUSION with verbatim evidence can be approved for correction.
    Uncertainty is never converted into a label.

Candidates are retrieved as lacking the subject, so CONFIRMED_INCORRECT_INCLUSION cannot arise in this population; the
state is kept for the engine's contract.
"""

from collections import Counter
from typing import Any

from buildarticle.data.c064.g51r import common as c

RULES_VERSION = "c064-g51r-adjudication-rules-v1"
G5_MAP = {
    "production_omission": "CONFIRMED_OMISSION",
    "taxonomy_ambiguity": "AMBIGUOUS",
    "insufficient_evidence": "INSUFFICIENT_EVIDENCE",
    "reviewer_error": "ALREADY_CORRECT",
    "evidence_consistent_false_alarm": "ALREADY_CORRECT",
}


def calibration(manifest: dict[str, Any], results: dict[str, Any]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for defect in c.DEFECTS:
        rows = []
        for k in manifest["controls"]:
            if k["defect"] != defect:
                continue
            r = results.get(f"ctrl:{k['control_id']}", {})
            dec = r["record"]["decision"] if r.get("record") else "NO_VALID_OUTPUT"
            expected = "SUPPORTED" if k["control_kind"] == "positive" else "NOT_SUPPORTED"
            rows.append({"control_id": k["control_id"], "kind": k["control_kind"], "decision": dec,
                         "expected": expected, "agrees": dec == expected})  # fmt: skip
        neg_false_pos = sum(1 for r in rows if r["kind"] == "negative" and r["decision"] == "SUPPORTED")
        pos_misses = sum(1 for r in rows if r["kind"] == "positive" and r["decision"] == "NOT_SUPPORTED")
        out[defect] = {
            "controls": len(rows),
            "agreeing": sum(r["agrees"] for r in rows),
            "negative_judged_supported": neg_false_pos,
            "positive_judged_not_supported": pos_misses,
            "by_decision": dict(Counter(f"{r['kind']}:{r['decision']}" for r in rows)),
            "calibrated": neg_false_pos == 0 and pos_misses < 2,
            "rows": rows,
        }
    return out


def decide(x: dict[str, Any], review: dict[str, Any] | None, g5_evidence: list[str] | None) -> dict[str, Any]:
    """Disposition of one candidate (R1-R5). ``review`` is the G5.1-R result entry or None (not reviewed)."""
    g5 = x["g5"]
    base = {"candidate_id": x["candidate_id"], "defect": x["defect"], "phase": x["phase"],
            "prompt_key": x["prompt_key"], "subject_id": x["subject_under_investigation"]}  # fmt: skip
    if g5["g5_adjudication"] is not None:
        dec = G5_MAP.get(g5["g5_adjudication"], "AMBIGUOUS")
        return {**base, "decision": dec, "rule": "R1", "source": "g5_adjudication_reuse",
                "provenance": {"g5_adjudication_ref": g5["g5_adjudication_ref"],
                               "g5_category": g5["g5_adjudication"],
                               "reviewer": "G5 blinded Sonnet review + G5 executor adjudication (AI-assisted)",
                               "authorisation": "data/processed/m1_1_c064_g5/g5_review_authorisation.json"},
                "evidence": list(g5_evidence or []), "criterion": f"G5 adjudication: {g5['g5_adjudication']}",
                "reason": "reused G5 adjudication (no new inference)"}  # fmt: skip
    prov: dict[str, Any] = {"reviewer": "G5.1-R blinded targeted Sonnet review",
            "authorisation": "data/processed/m1_1_c064_g51r/g51r_review_authorisation.json"}  # fmt: skip
    if review is None or not review.get("record"):
        return {**base, "decision": "INSUFFICIENT_EVIDENCE", "rule": "R2", "source": "g51r_review",
                "provenance": {**prov, "status": (review or {}).get("status", "NOT_REVIEWED")},
                "evidence": [], "criterion": "", "reason": "no valid review output"}  # fmt: skip
    rec = review["record"]
    prov = {**prov, "batches": [a["batch_id"] for a in review["attempts"]]}
    common = {"source": "g51r_review", "provenance": prov, "evidence": rec["evidence"],
              "criterion": rec["criterion"], "reason": rec["reason"], "review_decision": rec["decision"]}  # fmt: skip
    if rec["decision"] == "AMBIGUOUS":
        return {**base, **common, "decision": "AMBIGUOUS", "rule": "R3"}
    if rec["decision"] == "NOT_SUPPORTED":
        if g5["g5_reviewer_supported"]:
            return {**base, **common, "decision": "AMBIGUOUS", "rule": "R4-conflict"}
        return {**base, **common, "decision": "ALREADY_CORRECT", "rule": "R4"}
    if x["triage"]["hard_counterexample"]:
        return {**base, **common, "decision": "AMBIGUOUS", "rule": "R5a-hard-counterexample"}
    if g5["in_g5_review"] and g5["g5_reviewer_supported"] is False and g5["g5_reviewer_ambiguous"] is False:
        return {**base, **common, "decision": "AMBIGUOUS", "rule": "R5b-conflict"}
    return {**base, **common, "decision": "CONFIRMED_OMISSION", "rule": "R5"}


def run(manifest: dict[str, Any], results: dict[str, Any], g5_pairs: dict[str, Any]) -> dict[str, Any]:
    cal = calibration(manifest, results)
    rows = []
    for x in manifest["candidates"]:
        pair = g5_pairs.get(f"{x['phase']}:{x['prompt_key']}")
        g5_ev = pair["reviewer_evidence"].get(x["subject_under_investigation"]) if pair else None
        r = decide(x, results.get(f"cand:{x['candidate_id']}"), g5_ev)
        markers = [(m["start"], m["end"]) for m in x["evidence_markers"]]
        r["evidence_overlaps_marker"] = bool(markers) and any(e.casefold() in {
            m["text"].casefold() for m in x["evidence_markers"]} or any(
            m["text"].casefold() in e.casefold() for m in x["evidence_markers"]) for e in r["evidence"])  # fmt: skip
        approved = r["decision"] in c.CORRECTABLE and bool(r["evidence"])
        hold = None
        if approved and r["rule"] == "R5" and not cal[x["defect"]]["calibrated"]:
            approved, hold = False, "CALIBRATION_HOLD"
        if r["decision"] in c.CORRECTABLE and not r["evidence"]:
            hold = "NO_VERBATIM_EVIDENCE"
        r["approved_for_correction"] = approved
        r["hold_reason"] = hold
        r["decision_fingerprint"] = c.fp({k: v for k, v in r.items() if k != "decision_fingerprint"})
        rows.append(r)
    counts = {
        defect: {
            "candidates": sum(1 for r in rows if r["defect"] == defect),
            "by_decision": {d: sum(1 for r in rows if r["defect"] == defect and r["decision"] == d) for d in c.DECISIONS},
            "by_rule": dict(sorted(Counter(r["rule"] for r in rows if r["defect"] == defect).items())),
            "by_source": dict(sorted(Counter(r["source"] for r in rows if r["defect"] == defect).items())),
            "approved_for_correction": sum(1 for r in rows if r["defect"] == defect and r["approved_for_correction"]),
            "held": dict(Counter(r["hold_reason"] for r in rows if r["defect"] == defect and r["hold_reason"])),
            "confirmed_with_evidence_outside_retrieval_markers": sum(
                1 for r in rows if r["defect"] == defect and r["decision"] == "CONFIRMED_OMISSION"
                and not r["evidence_overlaps_marker"]),
        }
        for defect in c.DEFECTS
    }  # fmt: skip
    body = {
        "schema": "c064-g51r-adjudication-v1",
        "rules_version": RULES_VERSION,
        "candidate_manifest_fingerprint": manifest["manifest_fingerprint"],
        "calibration": cal,
        "counts": counts,
        "rows": rows,
    }
    return {**body, "adjudication_fingerprint": c.fp(body)}


def sanitized_rows(doc: dict[str, Any]) -> list[dict[str, Any]]:
    return [
        {
            "candidate_id": r["candidate_id"],
            "defect": r["defect"],
            "opaque_prompt": c.opaque(r["prompt_key"]),
            "subject_id": r["subject_id"],
            "decision": r["decision"],
            "rule": r["rule"],
            "source": r["source"],
            "review_decision": r.get("review_decision"),
            "evidence_items": len(r["evidence"]),
            "evidence_overlaps_marker": r["evidence_overlaps_marker"],
            "approved_for_correction": r["approved_for_correction"],
            "hold_reason": r["hold_reason"],
            "decision_fingerprint": r["decision_fingerprint"],
        }
        for r in doc["rows"]
    ]
