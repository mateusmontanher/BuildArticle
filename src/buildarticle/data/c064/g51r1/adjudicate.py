"""Agent C — pre-registered, deterministic adjudication of the blinded G5.1-R.1 review (rules frozen before output).

``RULES`` is fingerprinted into the frozen case manifest before any review output exists. Uncertainty is never
converted into a label, a second reviewer's disagreement never reverses a correction automatically, and failed
controls or systematic disagreement produce a methodological warning that blocks promotion for that corpus.
"""

from collections import Counter
from typing import Any

from buildarticle.data.c064.g51r1 import common as c
from buildarticle.data.c064.g51r1 import controls as ctl

RULES_VERSION = "c064-g51r1-adjudication-rules-v1"
RULES: dict[str, str] = {
    "A1": "Group A: no valid output after at most one technical retry -> INSUFFICIENT_EVIDENCE",
    "A2": "Group A: ABSTAIN -> INSUFFICIENT_EVIDENCE",
    "A3": "Group A: AMBIGUOUS -> AMBIGUOUS",
    "A4": "Group A: NOT_SUPPORTED -> ALREADY_CORRECT (the subject's absence is confirmed)",
    "A5": "Group A: SUPPORTED with verbatim evidence and uncertainty low/medium -> CONFIRMED_OMISSION",
    "A5b": "Group A: SUPPORTED with uncertainty high -> AMBIGUOUS (never applied)",
    "A6": "Group A CONFIRMED_OMISSION is approved for correction only if its corpus passes the calibration gate "
    "(G1) and shows no systematic Group-B disagreement (G2); otherwise held with the failing gate as reason",
    "B1": "Group B: SUPPORTED -> SUPPORTED (previous correction upheld)",
    "B2": "Group B: NOT_SUPPORTED -> DISPUTED (material disagreement: documented lead adjudication; never reversed "
    "automatically; a reversal needs a separate explicit researcher authorisation)",
    "B3": "Group B: AMBIGUOUS, ABSTAIN or no valid output -> UNRESOLVED",
    "G1": "Calibration gate per corpus: FAIL if any hard_negative is judged SUPPORTED, or >=2 hard_positive are "
    "judged NOT_SUPPORTED, or >=2 ambiguous controls are judged SUPPORTED",
    "G2": "Systematic disagreement per corpus: >=3 of 15 sampled corrections DISPUTED (>=20%)",
    "W": "G1 FAIL or G2 -> METHODOLOGICAL_WARNING for the subject; no promotion for that corpus in this gate",
}


def rules_fingerprint() -> str:
    return c.fp({"version": RULES_VERSION, "rules": RULES, "control_scoring": ctl.__doc__})


def _decision(res: dict[str, Any] | None) -> tuple[str, dict[str, Any] | None]:
    if not res or not res.get("record"):
        return "NO_VALID_OUTPUT", None
    return str(res["record"]["decision"]), res["record"]


def calibration(cases: dict[str, Any], results: dict[str, Any]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for corpus in ("STAPLE", "SLAM"):
        rows = []
        for k in cases["group_c"]:
            if k["corpus_stratum"] != corpus:
                continue
            dec, _ = _decision(results.get(f"C:{k['control_id']}"))
            rows.append({"control_id": k["control_id"], "control_key": k["control_key"], "kind": k["kind"],
                         "expected": k["expected"], "decision": dec, **ctl.score(k["kind"], dec)})  # fmt: skip
        fails = Counter(r["kind"] for r in rows if r["failure"])
        gate_fail = fails["hard_negative"] >= 1 or fails["hard_positive"] >= 2 or fails["ambiguous"] >= 2
        out[corpus] = {
            "by_kind": {
                kind: {"n": sum(1 for r in rows if r["kind"] == kind),
                       "strict_pass": sum(1 for r in rows if r["kind"] == kind and r["strict_pass"]),
                       "lenient_pass": sum(1 for r in rows if r["kind"] == kind and r["lenient_pass"]),
                       "failures": fails[kind],
                       "decisions": dict(Counter(r["decision"] for r in rows if r["kind"] == kind))}
                for kind in ("hard_negative", "hard_positive", "ambiguous")
            },
            "calibration_gate": "FAIL" if gate_fail else "PASS",
            "rows": rows,
        }  # fmt: skip
    return out


def group_b(cases: dict[str, Any], results: dict[str, Any]) -> dict[str, Any]:
    rows = []
    for s in cases["group_b"]:
        dec, rec = _decision(results.get(f"B:{s['sample_id']}"))
        status = {"SUPPORTED": "SUPPORTED", "NOT_SUPPORTED": "DISPUTED"}.get(dec, "UNRESOLVED")
        rule = {"SUPPORTED": "B1", "DISPUTED": "B2"}.get(status, "B3")
        rows.append({"sample_id": s["sample_id"], "correction_id": s["correction_id"], "corpus": s["corpus"],
                     "phase": s["phase"], "prompt_key": s["prompt_key"], "subject_id": s["subject_id"],
                     "review_decision": dec, "status": status, "rule": rule,
                     "uncertainty": rec["uncertainty"] if rec else None,
                     "evidence": rec["evidence"] if rec else [], "criterion": rec["criterion"] if rec else "",
                     "reason": rec["reason"] if rec else ""})  # fmt: skip
    summary = {}
    for corpus in ("STAPLE", "SLAM"):
        rs = [r for r in rows if r["corpus"] == corpus]
        st = Counter(r["status"] for r in rs)
        summary[corpus] = {"n": len(rs), "supported": st["SUPPORTED"], "disputed": st["DISPUTED"],
                           "unresolved": st["UNRESOLVED"],
                           "agreement": round(st["SUPPORTED"] / len(rs), 4) if rs else None,
                           "systematic_disagreement": st["DISPUTED"] >= 3}  # fmt: skip
    return {"rows": rows, "summary": summary}


def group_a(cases: dict[str, Any], results: dict[str, Any], cal: dict[str, Any], gb: dict[str, Any]) -> list[dict[str, Any]]:
    rows = []
    for x in cases["group_a"]:
        dec, rec = _decision(results.get(f"A:{x['candidate_id']}"))
        if dec == "NO_VALID_OUTPUT":
            disp, rule = "INSUFFICIENT_EVIDENCE", "A1"
        elif dec == "ABSTAIN":
            disp, rule = "INSUFFICIENT_EVIDENCE", "A2"
        elif dec == "AMBIGUOUS":
            disp, rule = "AMBIGUOUS", "A3"
        elif dec == "NOT_SUPPORTED":
            disp, rule = "ALREADY_CORRECT", "A4"
        elif rec and rec["uncertainty"] == "high":
            disp, rule = "AMBIGUOUS", "A5b"
        else:
            disp, rule = "CONFIRMED_OMISSION", "A5"
        hold = None
        approved = disp == "CONFIRMED_OMISSION" and bool(rec and rec["evidence"])
        if approved and cal[x["corpus"]]["calibration_gate"] != "PASS":
            approved, hold = False, "CALIBRATION_HOLD"
        elif approved and gb["summary"][x["corpus"]]["systematic_disagreement"]:
            approved, hold = False, "SYSTEMATIC_DISAGREEMENT_HOLD"
        flagged = {f["text"].casefold() for f in x["flags"]}
        ev = rec["evidence"] if rec else []
        row = {"candidate_id": x["candidate_id"], "defect": x["defect"], "corpus": x["corpus"], "phase": x["phase"],
               "prompt_key": x["prompt_key"], "subject_id": x["subject_under_investigation"], "review_decision": dec,
               "decision": disp, "rule": rule, "uncertainty": rec["uncertainty"] if rec else None, "evidence": ev,
               "criterion": rec["criterion"] if rec else "", "reason": rec["reason"] if rec else "",
               "evidence_overlaps_heuristic_flag": any(f in e.casefold() for e in ev for f in flagged),
               "approved_for_correction": approved, "hold_reason": hold}  # fmt: skip
        row["decision_fingerprint"] = c.fp(row)
        rows.append(row)
    return rows


def run(cases: dict[str, Any], results: dict[str, Any], reviewer: str) -> dict[str, Any]:
    cal = calibration(cases, results)
    gb = group_b(cases, results)
    ga = group_a(cases, results, cal, gb)
    warnings = {
        corpus: [w for w, on in (("CALIBRATION_GATE_FAIL", cal[corpus]["calibration_gate"] != "PASS"),
                                 ("SYSTEMATIC_GROUP_B_DISAGREEMENT", gb["summary"][corpus]["systematic_disagreement"]))
                 if on]
        for corpus in ("STAPLE", "SLAM")
    }  # fmt: skip
    counts = {corpus: dict(Counter(r["decision"] for r in ga if r["corpus"] == corpus)) for corpus in ("STAPLE", "SLAM")}
    body = {
        "schema": "c064-g51r1-adjudication-v1",
        "rules_version": RULES_VERSION,
        "rules_fingerprint": rules_fingerprint(),
        "case_manifest_fingerprint": cases["case_manifest_fingerprint"],
        "reviewer": reviewer,
        "group_a": ga,
        "group_a_counts": counts,
        "group_b": gb,
        "calibration": cal,
        "methodological_warnings": warnings,
    }
    return {**body, "adjudication_fingerprint": c.fp(body)}


def as_g51r_adjudication(doc: dict[str, Any]) -> dict[str, Any]:
    """Approved Group-A rows in the shape ``g51r.remediation.build_manifest`` consumes (reused correction mechanism)."""
    rows = [
        {**{k: r[k] for k in ("candidate_id", "defect", "phase", "prompt_key", "subject_id", "decision", "rule",
                              "evidence", "criterion", "reason", "approved_for_correction", "decision_fingerprint")},
         "provenance": {"reviewer": doc["reviewer"], "gate": "G5.1-R.1",
                        "authorisation": "data/processed/m1_1_c064_g51r1/g51r1_review_authorisation.json"}}
        for r in doc["group_a"]
    ]  # fmt: skip
    return {"rows": rows, "rules_version": doc["rules_version"],
            "adjudication_fingerprint": doc["adjudication_fingerprint"],
            "candidate_manifest_fingerprint": doc["case_manifest_fingerprint"]}  # fmt: skip
