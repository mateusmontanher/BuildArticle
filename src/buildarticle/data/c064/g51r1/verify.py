"""Independent QA verifier for C0.6.4 G5.1-R.1 (stdlib only; written from the data contracts, not the pipeline code).

Usage: python -m buildarticle.data.c064.g51r1.verify --mode dry-run|post-promotion
All SQLite stores are opened read-only. The JSON output carries only check ids, booleans, counts and fingerprints.
"""

from __future__ import annotations

import argparse
import csv
import gzip
import hashlib
import json
import random
import sqlite3
import sys
import unicodedata
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[5]
R = "data/processed/m1_1_c064_g51r1/restricted"
S = "data/processed/m1_1_c064_g51r1/sanitized"
P = "data/processed/m1_1_c064_scale/production/production_store.sqlite"
S1 = "data/processed/m1_1_c064_g51r1/baseline/production_store_pre_g51r1.sqlite"
S0 = "data/processed/m1_1_c064_g51r/baseline/production_store_pre_g51r.sqlite"
D = "data/processed/m1_1_c064_scale/g51r1/dryrun/production_store_dryrun.sqlite"
G51R_MANIFEST = "data/processed/m1_1_c064_g51r/restricted/correction_manifest.json"
G51R_FP = "72f322ba35eedd19e6646513773b067a30176b4a97e39b2068c6fe81747177e4"
PROTECTED = "data/processed/m1_1_c064_g51r/baseline/protected_before.json"
G1_HASHES = {
    "data/processed/m1_1_c064_g1/slam/events/slam_events_train.csv.gz":
        "d35feb2f5b94b91b595c98e3bfdc9f88ab208d1ea2cd37d7331beb87ee031ba8",
    "data/processed/m1_1_c064_g1/staple/staple_en_pt_exercise_bank.jsonl.gz":
        "a22e144a22547d4112ee82cbe5a64a47c599807a8979782561dc13c55c2ebb78",
}
INVENTORY = {"A1": "data/processed/m1_1_c064_g1/slam/slam_prompt_inventory.csv.gz",
             "A2": "data/processed/m1_1_c064_g1/staple/staple_prompt_inventory.csv.gz"}
SUBJECT = {"STAPLE": "verb_forms.person_number_agreement", "SLAM": "pronouns.formal_informal_address"}
PHASE = {"STAPLE": "A2", "SLAM": "A1"}
DECISIONS = {"SUPPORTED", "NOT_SUPPORTED", "AMBIGUOUS", "ABSTAIN"}
R1_PREFIX = "G5.1-R.1 "
Json = dict[str, Any]


def canonical(obj: Any) -> str:
    return json.dumps(obj, sort_keys=True, ensure_ascii=False, separators=(",", ":"))


def fp(obj: Any) -> str:
    return hashlib.sha256(canonical(obj).encode("utf-8")).hexdigest()


def self_fp_ok(doc: Json, key: str) -> bool:
    return key in doc and doc[key] == fp({k: v for k, v in doc.items() if k != key})


def load(rel: str) -> Any:
    return json.loads((ROOT / rel).read_text(encoding="utf-8"))


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def subjects_of(rec: Json) -> list[str]:
    return sorted(s["subject_id"] for s in rec.get("subjects") or [])


def evidence_texts(rec: Json) -> dict[str, list[str]]:
    return {s["subject_id"]: [e.get("text") for e in s.get("evidence") or []] for s in rec.get("subjects") or []}


class Store:
    """Read-only view of one production-style store."""

    def __init__(self, rel: str) -> None:
        self.rel = rel
        con = sqlite3.connect(f"file:{(ROOT / rel).resolve().as_posix()}?mode=ro", uri=True)
        try:
            self.eff: dict[str, dict[str, tuple[str, str]]] = {"A1": {}, "A2": {}}
            self.duplicates = 0
            q = ("SELECT u.phase, u.prompt_key, c.output_fingerprint, c.record FROM units u "
                 "JOIN cache c ON c.cache_key = u.cache_key WHERE u.pass_kind = 'primary' AND u.status = 'VALIDATED'")
            for phase, pk, ofp, rec in con.execute(q):
                bucket = self.eff.setdefault(phase, {})
                self.duplicates += pk in bucket
                bucket[pk] = (ofp, rec)
            cur = con.execute("SELECT * FROM record_revisions")
            cols = [d[0] for d in cur.description]
            self.revisions: list[Json] = [dict(zip(cols, row, strict=True)) for row in cur.fetchall()]
            self.unit_counts = {f"{a}|{b}|{c}": n for a, b, c, n in con.execute(
                "SELECT phase, pass_kind, status, COUNT(*) FROM units GROUP BY 1, 2, 3")}
            self.unit_ids = {r[0] for r in con.execute("SELECT unit_id FROM units")}
        finally:
            con.close()

    def record(self, phase: str, pk: str) -> Json:
        rec: Json = json.loads(self.eff[phase][pk][1])
        return rec

    def subject_rows(self, phase: str) -> dict[str, list[Any]]:
        out: dict[str, list[Any]] = {}
        for pk in self.eff[phase]:
            rec = self.record(phase, pk)
            out[pk] = [pk, rec.get("status"), subjects_of(rec)]
        return out

    def logical(self) -> Json:
        res: Json = {}
        for phase in ("A1", "A2"):
            rows = self.subject_rows(phase)
            res[phase] = {"prompts": len(rows),
                          "record_fingerprint": fp(sorted([pk, v[0]] for pk, v in self.eff[phase].items())),
                          "subject_set_fingerprint": fp([rows[pk] for pk in sorted(rows)])}
        res["record_revisions"] = len(self.revisions)
        return res


class Checks:
    def __init__(self) -> None:
        self.items: list[Json] = []

    def add(self, cid: str, name: str, ok: bool, detail: Json, informational: bool = False) -> None:
        item: Json = {"id": cid, "name": name, "ok": bool(ok), "detail": detail}
        if informational:
            item["informational"] = True
        self.items.append(item)

    def failed(self) -> list[str]:
        return [c["id"] for c in self.items if not c["ok"] and not c.get("informational")]


def valid_record(res: Json | None) -> Json | None:
    if not res or res.get("status") != "VALID" or not isinstance(res.get("record"), dict):
        return None
    rec: Json = res["record"]
    return rec if rec.get("decision") in DECISIONS else None


def derive_a(rec: Json | None) -> tuple[str, str]:
    if rec is None:
        return "INSUFFICIENT_EVIDENCE", "A1"
    d = rec["decision"]
    if d == "ABSTAIN":
        return "INSUFFICIENT_EVIDENCE", "A2"
    if d == "AMBIGUOUS":
        return "AMBIGUOUS", "A3"
    if d == "NOT_SUPPORTED":
        return "ALREADY_CORRECT", "A4"
    if rec.get("uncertainty") == "high":
        return "AMBIGUOUS", "A5b"
    return "CONFIRMED_OMISSION", "A5"


def control_fails(kind: str, decision: str | None) -> bool:
    if kind == "hard_positive":
        return decision == "NOT_SUPPORTED"
    return decision == "SUPPORTED"  # hard_negative and ambiguous


def load_prompts(phase: str, keys: set[str]) -> dict[str, str]:
    csv.field_size_limit(1 << 30)
    out: dict[str, str] = {}
    with gzip.open(ROOT / INVENTORY[phase], "rt", encoding="utf-8", newline="") as f:
        for row in csv.DictReader(f):
            if row["prompt_key"] in keys:
                out[row["prompt_key"]] = row["original_prompt"]
    return out


def run(mode: str) -> Json:  # noqa: C901, PLR0912, PLR0915
    ck = Checks()
    cm, cand = load(f"{R}/case_manifest.json"), load(f"{R}/candidate_manifest.json")
    gbs, gcc = load(f"{R}/group_b_sample.json"), load(f"{R}/group_c_controls.json")
    adj, corr = load(f"{R}/adjudication.json"), load(f"{R}/correction_manifest.json")
    results: dict[str, Json] = load(f"{R}/review_results.json")
    g51r = load(G51R_MANIFEST)
    dry = load(f"{S}/dry_run_report.json")

    # V01 self-fingerprints and cross references
    fps = {"case_manifest": self_fp_ok(cm, "case_manifest_fingerprint"),
           "candidate_manifest": self_fp_ok(cand, "manifest_fingerprint"),
           "group_b_sample": self_fp_ok(gbs, "sample_fingerprint"),
           "group_c_controls": self_fp_ok(gcc, "controls_fingerprint"),
           "adjudication": self_fp_ok(adj, "adjudication_fingerprint"),
           "correction_manifest": self_fp_ok(corr, "manifest_fingerprint"),
           "g51r_manifest": self_fp_ok(g51r, "manifest_fingerprint") and g51r["manifest_fingerprint"] == G51R_FP,
           "correction_rows": all(self_fp_ok(c, "correction_fingerprint") for c in corr["corrections"])}
    xref = {"candidate": cm.get("candidate_manifest_fingerprint") == cand.get("manifest_fingerprint"),
            "group_b": cm.get("group_b_sample_fingerprint") == gbs.get("sample_fingerprint"),
            "group_c": cm.get("group_c_controls_fingerprint") == gcc.get("controls_fingerprint"),
            "adjudication_case": adj.get("case_manifest_fingerprint") == cm.get("case_manifest_fingerprint"),
            "correction_adjudication": corr.get("adjudication_fingerprint") == adj.get("adjudication_fingerprint"),
            "sample_source": gbs.get("source_correction_manifest_fingerprint") == G51R_FP,
            "group_a_rows": cm["group_a"] == cand["candidates"], "group_b_rows": cm["group_b"] == gbs["rows"],
            "group_c_rows": cm["group_c"] == gcc["rows"]}
    ck.add("V01", "fingerprints_and_cross_references", all(fps.values()) and all(xref.values()),
           {"self_fingerprints": fps, "cross_references": xref})

    # V02 case counts
    ga, gb, gc = cm["group_a"], cm["group_b"], cm["group_c"]
    by = {g: {c: sum(r[k] == c for r in rows) for c in SUBJECT}
          for g, rows, k in (("a", ga, "corpus"), ("b", gb, "corpus"), ("c", gc, "corpus_stratum"))}
    overlap = len({r["prompt_key"] for r in ga} & {r["prompt_key"] for r in gb})
    ok = (len(ga) == 19 and by["a"] == {"STAPLE": 3, "SLAM": 16} and len(gb) == 30
          and by["b"] == {"STAPLE": 15, "SLAM": 15} and len(gc) == 20 and by["c"] == {"STAPLE": 10, "SLAM": 10}
          and cm["unique_cases"] == 69 == len(ga) + len(gb) + len(gc) and overlap == 0
          and len({r["prompt_key"] for r in ga}) == 19 and len({r["prompt_key"] for r in gb}) == 30)
    ck.add("V02", "case_counts", ok, {"group_a": len(ga), "group_b": len(gb), "group_c": len(gc), "by_corpus": by,
                                      "unique_cases": cm["unique_cases"], "prompt_key_overlap_a_b": overlap})

    # V04 (computed first: gates feed V03) Group B / Group C re-derivation
    b_rows = {r["sample_id"]: r for r in adj["group_b"]["rows"]}
    b_bad, b_missing, summary = 0, 0, {c: {"n": 0, "supported": 0, "disputed": 0, "unresolved": 0} for c in SUBJECT}
    for r in gb:
        rec = valid_record(results.get(f"B:{r['sample_id']}"))
        b_missing += rec is None
        dec = rec["decision"] if rec else None
        status = {"SUPPORTED": "SUPPORTED", "NOT_SUPPORTED": "DISPUTED"}.get(dec or "", "UNRESOLVED")
        s = summary[r["corpus"]]
        s["n"] += 1
        s[status.lower()] += 1
        row = b_rows.get(r["sample_id"])
        b_bad += row is None or row["status"] != status or row["review_decision"] != dec
    systematic = {c: summary[c]["disputed"] >= 3 for c in SUBJECT}
    sum_bad = 0
    for c in SUBJECT:
        got = adj["group_b"]["summary"].get(c, {})
        exp = dict(summary[c], systematic_disagreement=systematic[c])
        sum_bad += any(got.get(k) != v for k, v in exp.items())
        sum_bad += abs(float(got.get("agreement", -1)) - summary[c]["supported"] / max(summary[c]["n"], 1)) > 1e-9
    c_missing, c_bad, gates = 0, 0, {}
    fails = {c: {"hard_negative": 0, "hard_positive": 0, "ambiguous": 0} for c in SUBJECT}
    for c in SUBJECT:
        cal_rows = {r["control_id"]: r for r in adj["calibration"][c]["rows"]}
        for r in (x for x in gc if x["corpus_stratum"] == c):
            rec = valid_record(results.get(f"C:{r['control_id']}"))
            c_missing += rec is None
            dec = rec["decision"] if rec else None
            cfail = control_fails(r["kind"], dec)
            fails[c][r["kind"]] += cfail
            row = cal_rows.get(r["control_id"])
            c_bad += row is None or row["decision"] != dec or row["kind"] != r["kind"] or row.get("failure") != cfail
        f = fails[c]
        gates[c] = "FAIL" if f["hard_negative"] >= 1 or f["hard_positive"] >= 2 or f["ambiguous"] >= 2 else "PASS"
        c_bad += adj["calibration"][c]["calibration_gate"] != gates[c] or len(cal_rows) != 10
    ok = b_missing == 0 and c_missing == 0 and b_bad == 0 and sum_bad == 0 and c_bad == 0 and len(b_rows) == 30
    ck.add("V04", "group_b_c_rederivation", ok,
           {"b_missing_valid": b_missing, "c_missing_valid": c_missing, "b_row_mismatch": b_bad,
            "b_summary_mismatch": sum_bad, "c_row_or_gate_mismatch": c_bad, "summary": summary,
            "systematic": systematic, "control_failures": fails, "gates": gates})

    # V03 Group A re-derivation
    a_rows: dict[str, list[Json]] = {}
    for row in adj["group_a"]:
        a_rows.setdefault(row["candidate_id"], []).append(row)
    approved: dict[str, Json] = {}
    a_dec_bad = a_rule_bad = a_appr_bad = a_count_bad = a_ev_bad = 0
    tally: dict[str, int] = {}
    for r in ga:
        rows = a_rows.get(r["candidate_id"], [])
        if len(rows) != 1:
            a_count_bad += 1
            continue
        row, rec = rows[0], valid_record(results.get(f"A:{r['candidate_id']}"))
        dec, rule = derive_a(rec)
        tally[dec] = tally.get(dec, 0) + 1
        ev = list(rec.get("evidence") or []) if rec else []
        appr = (dec == "CONFIRMED_OMISSION" and bool(ev) and gates[r["corpus"]] == "PASS"
                and not systematic[r["corpus"]])
        a_dec_bad += row["decision"] != dec or row["prompt_key"] != r["prompt_key"]
        a_rule_bad += row.get("rule") != rule
        a_appr_bad += bool(row["approved_for_correction"]) != appr
        a_ev_bad += appr and list(row.get("evidence") or []) != ev
        if appr:
            approved[r["candidate_id"]] = dict(r, evidence=ev)
    extra_rows = len(set(a_rows) - {r["candidate_id"] for r in ga})
    ck.add("V03", "group_a_rederivation",
           a_dec_bad + a_rule_bad + a_appr_bad + a_count_bad + a_ev_bad + extra_rows == 0,
           {"decision_mismatch": a_dec_bad, "rule_mismatch": a_rule_bad, "approval_mismatch": a_appr_bad,
            "row_count_mismatch": a_count_bad, "evidence_mismatch": a_ev_bad, "extra_rows": extra_rows,
            "decisions": tally, "approved": len(approved)})

    # V05 Group B sample reproduction
    strata = {c: sorted((x for x in g51r["corrections"] if x["corpus"] == c), key=lambda x: x["correction_id"])
              for c in SUBJECT}
    rng = random.Random(20261125)
    sample = [x["correction_id"] for x in rng.sample(strata["STAPLE"], 15)]
    sample += [x["correction_id"] for x in rng.sample(strata["SLAM"], 15)]
    ck.add("V05", "group_b_sample_reproduces", sample == [r["correction_id"] for r in gb],
           {"population": {c: len(v) for c, v in strata.items()}, "sampled": len(sample)})

    # V06 blinding
    runs = ROOT / "data/processed/m1_1_c064_g51r1/review_runs"
    cats: dict[str, set[str]] = {
        "prompt_key": {r["prompt_key"] for r in ga + gb}, "candidate_id": {r["candidate_id"] for r in ga},
        "sample_id": {r["sample_id"] for r in gb}, "control_id": {r["control_id"] for r in gc},
        "control_key": {r["control_key"] for r in gc},
        "correction_id": {r["correction_id"] for r in gb} | {x["correction_id"] for x in corr["corrections"]},
        "group_label": {"Group A", "Group B", "Group C"},
        # Amendment (lead, after the first dry-run QA): the original bare-word rule "expected" matched only the fixed
        # G5.1-R instruction "Do not infer the intended translation, expected answer, ..." in all 4 instructions.md
        # files (an instruction NOT to infer, identical to G5.1-R's). The leak the rule targets is a control's
        # expected label or its pre-registered rationale; both are now tested directly.
        "expected_label": {'"expected"', "expected:", "expected =", "expected="},
        "control_rationale": {r["rationale"] for r in gc if r.get("rationale")}}
    hits = dict.fromkeys(cats, 0)
    bad_keys = leaks = lines = 0
    batch_dirs = sorted(p for p in runs.iterdir() if p.is_dir())
    for bd in batch_dirs:
        for name in ("input.jsonl", "instructions.md"):
            text = (bd / name).read_text(encoding="utf-8")
            for cat, toks in cats.items():
                n_hit = sum(tok in text for tok in toks)
                hits[cat] += n_hit
                leaks += n_hit
            if name == "input.jsonl":
                for ln in filter(None, (x.strip() for x in text.splitlines())):
                    lines += 1
                    bad_keys += set(json.loads(ln)) != {"item_id", "prompt_language", "original_prompt"}
    ck.add("V06", "blinding", bad_keys == 0 and leaks == 0 and lines > 0,
           {"batches": len(batch_dirs), "input_lines": lines, "bad_key_lines": bad_keys, "token_hits": leaks,
            "token_hits_by_category": hits,
            "rule_amendment": "bare word 'expected' replaced by expected-label and control-rationale tests (the bare "
            "word matched only the fixed instruction 'expected answer'; first run FAIL kept in the record)"})

    # V07 ledger
    ledger = [json.loads(x) for x in (ROOT / "data/processed/m1_1_c064_g51r1/review_ledger.jsonl")
              .read_text(encoding="utf-8").splitlines() if x.strip()]
    expected_ids = ({f"A:{r['candidate_id']}" for r in ga} | {f"B:{r['sample_id']}" for r in gb}
                    | {f"C:{r['control_id']}" for r in gc})
    prim: dict[str, int] = {}
    retr: dict[str, int] = {}
    for e in ledger:
        tgt = prim if e["kind"] == "primary" else retr
        tgt[e["request"]] = tgt.get(e["request"], 0) + 1
    ok = (set(prim) == expected_ids == set(results) and all(v == 1 for v in prim.values())
          and all(v <= 1 for v in retr.values()) and len(ledger) <= 138
          and all(e["kind"] in ("primary", "retry") for e in ledger) and set(retr) <= expected_ids)
    ck.add("V07", "ledger", ok, {"entries": len(ledger), "unique_primaries": len(prim), "retries": sum(retr.values()),
                                 "max_retries_per_request": max(retr.values(), default=0),
                                 "expected_requests": len(expected_ids), "review_results": len(results)})

    # Stores
    s0, s1 = Store(S0), Store(S1)
    t = Store(D if mode == "dry-run" else P)

    # V08 corrections
    corrections = corr["corrections"]
    needed: dict[str, set[str]] = {"A1": set(), "A2": set()}
    for cr in corrections:
        needed.setdefault(cr["phase"], set()).add(cr["prompt_key"])
    prompts = {ph: load_prompts(ph, keys) for ph, keys in needed.items() if ph in INVENTORY}
    cb: dict[str, int] = {"field": 0, "evidence": 0, "previous": 0, "proposed": 0, "baseline_fp": 0}
    for cr in corrections:
        a = approved.get(cr["candidate_id"])
        cb["field"] += (a is None or cr["operation"] != "add" or cr["subject_id"] != SUBJECT.get(cr["corpus"])
                        or cr["phase"] != PHASE.get(cr["corpus"]) or cr["prompt_key"] != a["prompt_key"]
                        or cr["corpus"] != a["corpus"])
        text = unicodedata.normalize("NFC", prompts.get(cr["phase"], {}).get(cr["prompt_key"], "\0"))
        ev = cr.get("evidence") or []
        cb["evidence"] += not ev or any(unicodedata.normalize("NFC", e) not in text for e in ev)
        base = s1.eff.get(cr["phase"], {}).get(cr["prompt_key"])
        prev = subjects_of(json.loads(base[1])) if base else None
        cb["previous"] += prev is None or cr["previous_subjects"] != prev or cr["subject_id"] in (prev or [])
        cb["proposed"] += cr["proposed_subjects"] != sorted(set(prev or []) | {cr["subject_id"]})
        cb["baseline_fp"] += base is None or cr["baseline_record_fingerprint"] != base[0]
    ids = [x["candidate_id"] for x in corrections]
    one_each = sorted(ids) == sorted(approved) and len(set(ids)) == len(ids)
    ck.add("V08", "corrections", one_each and not any(cb.values()),
           {"corrections": len(corrections), "approved": len(approved), "one_per_approved": one_each, **cb})

    # V09 target vs S1
    corr_keys: dict[tuple[str, str], Json] = {(x["phase"], x["prompt_key"]): x for x in corrections}
    keysets_equal = all(set(s1.eff[ph]) == set(t.eff[ph]) for ph in ("A1", "A2"))
    changed = {(ph, pk) for ph in ("A1", "A2") for pk in s1.eff[ph]
               if pk in t.eff[ph] and s1.eff[ph][pk][0] != t.eff[ph][pk][0]}
    v9: dict[str, int] = {"changed": len(changed), "subject_mismatch": 0, "other_evidence_changed": 0,
                          "unchanged_record_differs": 0, "added_evidence_differs_informational": 0,
                          "duplicate_effective_units": s1.duplicates + t.duplicates}
    diff_rows: list[Json] = []
    for ph in ("A1", "A2"):
        for pk in sorted(s1.eff[ph]):
            if pk not in t.eff[ph]:
                continue
            before, after = s1.record(ph, pk), t.record(ph, pk)
            if (ph, pk) in changed:
                diff_rows.append({"phase": ph, "prompt_key": pk, "before": subjects_of(before),
                                  "after": subjects_of(after)})
                hit = corr_keys.get((ph, pk))
                v9["subject_mismatch"] += hit is None or subjects_of(after) != hit["proposed_subjects"]
                eb, ea = evidence_texts(before), evidence_texts(after)
                v9["other_evidence_changed"] += any(ea.get(s) != eb[s] for s in eb)
                if hit is not None:
                    v9["added_evidence_differs_informational"] += ea.get(hit["subject_id"]) != list(hit["evidence"])
            elif before != after:
                v9["unchanged_record_differs"] += 1
    changed_ok = changed == set(corr_keys)
    ok = (keysets_equal and changed_ok and v9["subject_mismatch"] == 0 and v9["other_evidence_changed"] == 0
          and v9["unchanged_record_differs"] == 0 and v9["duplicate_effective_units"] == 0)
    ck.add("V09", "target_vs_pre_g51r1", ok,
           {"key_sets_equal": keysets_equal, "changed_equals_corrections": changed_ok, **v9})

    # V10 record_revisions
    s1_revs = {r["revision_id"]: r for r in s1.revisions}
    t_revs = {r["revision_id"]: r for r in t.revisions}
    preserved = all(t_revs.get(k) == v for k, v in s1_revs.items())
    extra = [r for k, r in t_revs.items() if k not in s1_revs]
    per_prompt: dict[tuple[str, str], int] = {}
    rev_bad = 0
    for r in extra:
        key = (r["phase"], r["prompt_key"])
        per_prompt[key] = per_prompt.get(key, 0) + 1
        base, now = s1.eff.get(r["phase"], {}).get(r["prompt_key"]), t.eff.get(r["phase"], {}).get(r["prompt_key"])
        rev_bad += (not r["reason"].startswith(R1_PREFIX) or key not in corr_keys or base is None or now is None
                    or json.loads(r["previous_record"]) != json.loads(base[1]) or r["previous_fingerprint"] != base[0]
                    or json.loads(r["new_record"]) != json.loads(now[1]) or r["new_fingerprint"] != now[0])
    other_phase = sum(r["phase"] not in ("A1", "A2") for r in t.revisions)
    ok = (preserved and rev_bad == 0 and other_phase == 0 and set(per_prompt) == set(corr_keys)
          and all(v == 1 for v in per_prompt.values()))
    ck.add("V10", "record_revisions", ok, {"s1_rows": len(s1_revs), "target_rows": len(t_revs), "extra_rows": len(extra),
                                           "s1_rows_preserved": preserved, "bad_extra_rows": rev_bad,
                                           "other_phase_rows": other_phase})

    # V11 rollback
    state = {ph: {pk: t.record(ph, pk) for pk in t.eff[ph]} for ph in ("A1", "A2")}
    for r in extra:
        if r["reason"].startswith(R1_PREFIX) and r["phase"] in state:
            state[r["phase"]][r["prompt_key"]] = json.loads(r["previous_record"])

    def rows_of(st: dict[str, Json]) -> dict[str, list[Any]]:
        return {pk: [pk, rec.get("status"), subjects_of(rec)] for pk, rec in st.items()}

    to_s1 = all(rows_of(state[ph]) == s1.subject_rows(ph) for ph in ("A1", "A2"))
    lowest: dict[tuple[str, str], Json] = {}
    for r in t.revisions:
        key = (r["phase"], r["prompt_key"])
        if r["reason"].startswith("G5.1-R D") and (key not in lowest or r["revision_no"] < lowest[key]["revision_no"]):
            lowest[key] = r
    for (ph, pk), r in lowest.items():
        if ph in state:
            state[ph][pk] = json.loads(r["previous_record"])
    to_s0 = all(rows_of(state[ph]) == s0.subject_rows(ph) for ph in ("A1", "A2"))
    ck.add("V11", "rollback", to_s1 and to_s0, {"rollback_to_pre_g51r1": to_s1, "rollback_to_pre_g51r": to_s0,
                                                "g51r1_rows_rolled": len(extra), "g51r_prompts_rolled": len(lowest)})

    # V12 units
    ok = s1.unit_counts == t.unit_counts and s1.unit_ids == t.unit_ids
    ck.add("V12", "units_unchanged", ok, {"counts_equal": s1.unit_counts == t.unit_counts,
                                          "unit_ids_equal": s1.unit_ids == t.unit_ids, "units": len(t.unit_ids)})

    # V13 diff fingerprint
    diff_fp = fp(diff_rows)
    d13 = {"diff_rows": len(diff_rows), "dry_run_report_match": dry.get("diff_fingerprint") == diff_fp,
           "manifest_fp_match": dry.get("correction_manifest_fingerprint") == corr.get("manifest_fingerprint")}
    promo: Json | None = None
    if mode == "post-promotion":
        promo = load(f"{S}/promotion_report.json")
        d13["promotion_report_match"] = promo.get("diff_fingerprint") == diff_fp
    ck.add("V13", "diff_fingerprint", all(v for k, v in d13.items() if k != "diff_rows"), d13)

    # V14 idempotency
    n = len(corrections)
    outcomes = dry.get("second_apply", {}).get("outcomes")
    r1_counts = {k: sum(r["reason"].startswith(R1_PREFIX) and (r["phase"], r["prompt_key"]) == k for r in t.revisions)
                 for k in corr_keys}
    r1_total = sum(r["reason"].startswith(R1_PREFIX) for r in t.revisions)
    ok = outcomes == {"already_applied": n} and all(v == 1 for v in r1_counts.values()) and r1_total == n
    ck.add("V14", "idempotency", ok, {"second_apply_matches": outcomes == {"already_applied": n},
                                      "g51r1_revisions": r1_total, "corrections": n})

    # V15 protected files
    prot: dict[str, str] = load(PROTECTED)
    p15 = {"checked": 0, "missing": 0, "mismatch": 0, "excluded_production": 0, "wal_shm_mismatch_informational": 0}
    for rel, digest in sorted(prot.items()):
        posix = rel.replace("\\", "/")
        if posix.startswith("data/processed/m1_1_c064_scale/production/"):
            p15["excluded_production"] += 1
            continue
        path = ROOT / posix
        is_aux = posix.endswith(("-shm", "-wal"))
        if not path.exists():
            p15["wal_shm_mismatch_informational" if is_aux else "missing"] += 1
            continue
        same = sha256_file(path) == digest
        if is_aux:
            p15["wal_shm_mismatch_informational"] += not same
        else:
            p15["checked"] += 1
            p15["mismatch"] += not same
    g1 = {k.rsplit("/", 1)[-1]: sha256_file(ROOT / k) == v for k, v in G1_HASHES.items()}
    ck.add("V15", "protected_files", p15["missing"] == 0 and p15["mismatch"] == 0 and all(g1.values()),
           {**p15, "g1": g1})

    logical = {"S0": s0.logical(), "S1": s1.logical(), "T": t.logical()}
    # V16 post-promotion
    if mode == "post-promotion" and promo is not None:
        dstore = Store(D)
        same = all({k: v[0] for k, v in t.eff[ph].items()} == {k: v[0] for k, v in dstore.eff[ph].items()}
                   for ph in ("A1", "A2"))
        d16: Json = {"production_equals_dry_run": same, "promotion_status": promo.get("status") == "PROMOTED"}
        sq = ROOT / S / "sqlite_fingerprints.json"
        if sq.exists():
            lg = json.loads(sq.read_text(encoding="utf-8")).get("logical", {})
            d16["sqlite_fingerprints_match"] = all(
                lg.get(ph, {}).get(k) == logical["T"][ph][k]
                for ph in ("A1", "A2") for k in ("record_fingerprint", "subject_set_fingerprint"))
        ck.add("V16", "post_promotion", all(d16.values()), d16)

    # V17 informational
    ck.add("V17", "logical_fingerprints", True,
           {"s1_equals_t_records": logical["S1"]["A1"] == logical["T"]["A1"] and logical["S1"]["A2"] == logical["T"]["A2"],
            "revisions": {k: v["record_revisions"] for k, v in logical.items()}}, informational=True)

    failed = ck.failed()
    return {"schema": "c064-g51r1-independent-qa-v1", "mode": mode, "result": "FAIL" if failed else "PASS",
            "checks": ck.items, "failed": failed, "correction_manifest_fingerprint": corr.get("manifest_fingerprint"),
            "dry_run_diff_fingerprint": diff_fp, "target_store": t.rel, "logical_fingerprints": logical,
            "ran_at": datetime.now(UTC).replace(microsecond=0).isoformat()}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--mode", choices=("dry-run", "post-promotion"), required=True)
    args = ap.parse_args(argv)
    report = run(args.mode)
    name = "independent_qa_dry_run.json" if args.mode == "dry-run" else "independent_qa_post_promotion.json"
    out = ROOT / S / name
    out.write_text(json.dumps(report, indent=2, sort_keys=True, ensure_ascii=False) + "\n", encoding="utf-8")
    for c in report["checks"]:
        flag = "info" if c.get("informational") else ("ok" if c["ok"] else "FAIL")
        print(f"{c['id']} {flag:4} {c['name']}")
    print(f"result={report['result']} failed={report['failed']} diff_fp={report['dry_run_diff_fingerprint']}")
    print(f"written: {out.relative_to(ROOT).as_posix()}")
    return 0 if report["result"] == "PASS" else 1


if __name__ == "__main__":
    sys.exit(main())
