"""Independent QA of the G6.6 micropilot reports (re-derivation from restricted sources).

Recomputes the reported numbers with separate code paths: raw SQL over the census index,
pattern masks from the pickle, the frozen G6.3 payloads, the adjudicator stage-1 judgements and
the raw Jev replies in the micropilot ledgers. Prints one line per check and exits non-zero on
any failure. No model is called.
"""

from __future__ import annotations

import json
import pickle
import sqlite3
import sys
from collections import Counter
from datetime import UTC, datetime

import g6_g66_jev_micropilot as mp
import g6_g66_production as g66
import g6_phase2_g64_analysis as g64
from g6_phase2_g63_adjudication import ROOT, R

import buildarticle.data.c064.g6.assessability as asm
from buildarticle.data.c064.g6 import jev_specialized as spec

A = json.loads((ROOT / "data/reports/c064_g66_optimistic_correct.json").read_text("utf-8"))
B = json.loads((ROOT / "data/reports/c064_g66_jev_micropilot.json").read_text("utf-8"))
results: list[tuple[str, bool, str]] = []


def check(name: str, ok: bool, detail: object = "") -> None:
    results.append((name, bool(ok), str(detail)))


# ------------------------------------------------------------------ Experiment A (A.4)
patterns = pickle.load(g66.PATTERNS.open("rb"))
db = sqlite3.connect(g66.INDEX.resolve().as_uri() + "?mode=ro", uri=True)
events = db.execute("SELECT kind, pattern_fp FROM events").fetchall()
cached = g66._pilot_cache()
fully_correct = {
    fp for fp, p in patterns.items()
    if p.request.candidate_subjects and not any(p.request.error_mask)
}
erroneous = {
    fp for fp, p in patterns.items()
    if p.request.candidate_subjects and any(p.request.error_mask)
}
a4 = A["a4_population_dry_run"]
check("A4 unique patterns", len(patterns) == a4["reconciliation"]["unique_patterns"] == 29513)
check("A4 eliminated = fully correct with candidates, uncached",
      len(fully_correct - cached) == a4["reconciliation"]["eliminated"] == 7267)
check("A4 remaining erroneous classifications",
      len(erroneous - cached) == a4["reconciliation"]["error_remaining"] == 21492)
kinds = Counter(k for k, fp in events if fp is not None and fp in fully_correct)
check("A4 no erroneous event routed deterministically", set(kinds) == {"correct"}, kinds)
affected = sum(1 for _, fp in events if fp in fully_correct)
check("A4 affected events", affected == a4["affected_historical_events"], affected)
observations = sum(
    len(patterns[fp].request.candidate_subjects) for _, fp in events if fp in fully_correct
)
check("A4 projected subject observations",
      observations == a4["projected_subject_level_correct_observations"], observations)
np_rows = sum(
    1
    for _, fp in events
    if fp in fully_correct
    for s in patterns[fp].request.candidate_subjects
    if asm.correspondence_prior_label(s).startswith("NOT_PRESERVED")
)
check("A4 NOT_PRESERVED-prior deterministic rows",
      np_rows == a4["deterministic_rows_by_caveat"]["PRIOR_NOT_PRESERVED"], np_rows)
quarantined = sum(1 for _, fp in events if fp is None)
check("A4 quarantined events preserved and excluded",
      quarantined == a4["excluded"]["quarantined_events_pattern_build"], quarantined)
scope = g66.dispatch_scope({"population": "full_training_hybrid_v1"})
check("G6.6 hybrid dispatch scope = remaining erroneous patterns",
      set(scope) == erroneous - cached and not set(scope) & fully_correct, len(scope))

# ------------------------------------------------------------------ Experiment A (A.3)
units, outputs, _, _, _ = g64.load(False)
correct_units = [u for u in units if u.segment == "S-AUD-P" and u.kind == "correct"]
rows = [(u, sid, ref) for u in correct_units for sid, ref in u.stage1.items()]
ref_correct = sum(ref["state"] == "CORRECT_SUPPORTED" for _, _, ref in rows)
a3 = A["a3_sample"]
check("A3 50 patterns / subject rows", len(correct_units) == 50 and len(rows) == a3["subject_rows"],
      len(rows))
check("A3 reference ABSTAIN y=0 rows", ref_correct == a3["counts"]["ref_abstain_y0"], ref_correct)
check("A3 newly assigned = rows - reference correct",
      len(rows) - ref_correct == a3["newly_assigned_vs_reference_abstain"])
masks_ok = all(
    not any(json.loads((R / "payloads" / f"{u.payload_fp}.json").read_text("utf-8"))["error_mask"])
    for u in correct_units
)
check("A3 every sample event fully correct", masks_ok)
check("A3 no implementation defect", not a3["implementation_defects"])

# ------------------------------------------------------------------ Experiment B
sample = json.loads(mp.SAMPLE.read_text("utf-8"))["entries"]
check("B sample 10 dev / 30 eval",
      Counter(e["split"] for e in sample) == Counter({"dev": 10, "eval": 30}))
frozen = json.loads((mp.B / "eval_protocol_frozen.json").read_text("utf-8"))
public = json.loads(mp.PUBLIC.read_text("utf-8"))
check("B eval protocol fingerprint published",
      public["eval_protocol_fingerprint"] == frozen["fingerprint"])
check("B frozen code hash = current contract code",
      frozen["protocol"]["code_sha256_lf"] == mp._code_sha())
eval_ledger = next(p for p in mp._ledgers() if p.name.startswith("ledger_eval_"))
ldb = sqlite3.connect(eval_ledger.resolve().as_uri() + "?mode=ro", uri=True)
first = ldb.execute("SELECT min(created_at) FROM g6_attempts").fetchone()[0]
frozen_at = datetime.fromisoformat(public["frozen_at_utc"].replace("Z", "+00:00"))
check("B protocol frozen before first evaluation request",
      frozen_at <= datetime.fromisoformat(first).replace(tzinfo=UTC),
      (public["frozen_at_utc"], first))
attempts = ldb.execute(
    "SELECT payload_fp, status, raw_response, cost_nano_usd, input_tokens FROM g6_attempts"
).fetchall()
check("B 30 eval requests, all valid, no retry",
      len(attempts) == 30 and all(a[1] == "success" for a in attempts))
echoes = Counter(json.loads(bytes(a[2]))["model"] for a in attempts)
check("B every reply echoes an accepted model", set(echoes) <= {"jev-1.14.0", "jev-latest"}, echoes)
check("B cost = 42 nano-USD x input tokens", all(a[3] == 42 * a[4] for a in attempts))
spend = sum(a[3] for a in attempts) / 1e9
check("B eval spend matches report", abs(spend - B["eval"]["operations"]["spend_usd"]) < 1e-12)
total = mp._historical_spend() + mp._micropilot_spend()
check("B cumulative TypeSafe spend within US$1 cap", total <= 1_000_000_000, total / 1e9)
leak = 0
for e in sample:
    body = spec.request_body(mp._payload(e["payload_fp"]), salt=mp.SALT, model="jev-latest")
    text = body.decode("utf-8")
    leak += any(w in text for w in ("ERROR_SUPPORTED", "CORRECT_SUPPORTED", "UNOBSERVED",
                                    "adjudicat", "haiku", "student_id", "event_id"))
check("B no adjudication/classifier/student content in any request", leak == 0, leak)

by_uid = {u.uid: u for u in units}
requests = pickle.load((R / "requests.pkl").open("rb"))
tp = fp_ = fn = h_tp = h_fp = h_fn = both = agree = 0
replies = {a[0]: bytes(a[2]) for a in attempts}
for e in (e for e in sample if e["split"] == "eval"):
    u = by_uid[e["uid"]]
    payload = mp._payload(e["payload_fp"])
    out, _stats = spec.decode(replies[e["payload_fp"]], payload, requests[e["payload_fp"]],
                         salt=mp.SALT, model="jev-latest",
                         accepted_models=frozenset({"jev-1.14.0", "jev-latest"}))
    mine = {s.subject_id: s.state.value for s in out.subjects}
    haiku = {s["subject_id"]: s["state"] for s in outputs["haiku"][e["payload_fp"]]["subjects"]}
    for sid, ref in u.stage1.items():
        r_err, m_err, h_err = (ref["state"] == "ERROR_SUPPORTED", mine[sid] == "ERROR_SUPPORTED",
                               haiku[sid] == "ERROR_SUPPORTED")
        tp += r_err and m_err
        fp_ += m_err and not r_err
        fn += r_err and not m_err
        h_tp += r_err and h_err
        h_fp += h_err and not r_err
        h_fn += r_err and not h_err
        y_m = 1 if m_err else 0 if mine[sid] == "CORRECT_SUPPORTED" else None
        y_r = 1 if r_err else 0 if ref["state"] == "CORRECT_SUPPORTED" else None
        if y_m is not None and y_r is not None:
            both += 1
            agree += y_m == y_r
spec_f1 = 2 * tp / (2 * tp + fp_ + fn)
haiku_f1 = 2 * h_tp / (2 * h_tp + h_fp + h_fn)
arms = B["eval"]["arms"]
check("B specialized error F1", abs(spec_f1 - arms["specialized"]["micro_f1"]) < 1e-12,
      (tp, fp_, fn))
check("B Haiku error F1", abs(haiku_f1 - arms["haiku"]["micro_f1"]) < 1e-12, (h_tp, h_fp, h_fn))
check("B specialized ABSTAIN agreement",
      abs(agree / both - arms["specialized"]["abstain_agreement_when_both"]) < 1e-12,
      f"{agree}/{both}")
check("B acceptance: F1 criterion fails as reported",
      (100 * (haiku_f1 - spec_f1) > 5) == (not B["acceptance_evaluation"]["pass"]["error_f1"]),
      round(100 * (haiku_f1 - spec_f1), 2))

for name, ok, detail in results:
    print(f"{'PASS' if ok else 'FAIL'}  {name}  {detail}")
passed = sum(ok for _, ok, _ in results)
print(f"{passed}/{len(results)} checks passed")
summary = {"schema": "c064-g66-micropilot-independent-check-v1", "passed": passed,
           "total": len(results), "checks": [{"name": n, "pass": ok} for n, ok, _ in results]}
(ROOT / "data/reports/c064_g66_micropilot_independent_check.json").write_text(
    json.dumps(summary, indent=2) + "\n", encoding="utf-8"
)
sys.exit(0 if passed == len(results) else 1)
