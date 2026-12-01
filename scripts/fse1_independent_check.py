"""Independent FSE-1 gate check (validator-written; does not reuse the engine's verifiers).

Re-derives, from the evidence files only, every integrity property of the eight sealed FSE-1
trajectories: manifest binding, calendar/horizon, agenda identity, response/correction integrity,
causal chain, target-only state transitions, attempts ledger, seal and coverage.

Only two repository components are used, as ORACLES:
* ``buildarticle.longitudinal.correction.AcceptedAnswerCorrector`` (frozen ``lp-correction-v1``),
  to recompute every correction from the stored ``response_text``;
* ``buildarticle.longitudinal.staple.load_bank`` to read the frozen STAPLE bank (its fingerprint is
  checked against the spec and the design).
Their source files are hashed against the frozen manifest before use. Everything else (canonical
JSON, spec/record/seal/ledger/state-chain hashes, keyed intent draw, recall formula) is
reimplemented here from the documented contracts; the engine's ``verify_trajectory``,
``build_seal_document``, ``verify_rows``, ``spec_from_document`` and ``freeze.verify_*`` are NOT
called.

Usage:
    .venv\\Scripts\\python.exe scripts/fse1_independent_check.py [--run-root D:\\...\\fse-100d-r2-v1]
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import sys
from collections import Counter
from dataclasses import asdict
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "src"))

DEFAULT_RUN_ROOT = Path(r"D:\BuildArticle_FSE\handoff\fse-100d-r2-v1")
RETAINED_FREEZE_SHA = "051ac023d0a8f4bd796ec281567cf1ff682571433d01eb331bec337ba766ff02"
DESIGN_PATH = REPO / "configs" / "fse" / "design_100day_v1.json"
TIDS = ("A1-R1", "A1-R2", "A2-R1", "A2-R2", "D1-R1", "D1-R2", "D2-R1", "D2-R2")
CELL = {("A", "daily"): "A1", ("A", "irregular"): "A2", ("D", "daily"): "D1",
        ("D", "irregular"): "D2"}
HORIZON = 100
OUT_PER_LESSON = 8
DAY_S = 86400
LESSON_OFFSET_S = 9 * 3600
GENESIS = "0" * 64
STATUS_Y = {"CORRECT": 0, "INCORRECT": 1, "NOT_ASSESSABLE": None}
ORACLE_FILES = ("src/buildarticle/longitudinal/correction.py",
                "src/buildarticle/longitudinal/staple.py",
                "src/buildarticle/longitudinal/contracts.py")


# ----------------------------------------------------------------------------- primitives
def cjson(obj: Any) -> str:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False,
                      allow_nan=False)


def hjson(obj: Any) -> str:
    return hashlib.sha256(cjson(obj).encode("utf-8")).hexdigest()


def hbytes(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def load(path: Path) -> Any:
    return json.loads(path.read_bytes().decode("utf-8"))


def keyed_uniform(*parts: object) -> float:
    digest = hashlib.sha256(cjson([str(p) for p in parts]).encode("utf-8")).digest()
    n = int.from_bytes(digest[:8], "big") >> 11
    return (n + 0.5) / float(1 << 53)


def without(doc: dict, key: str) -> dict:
    return {k: v for k, v in doc.items() if k != key}


class Check:
    """Collects pass/fail items of one numbered check across trajectories."""

    def __init__(self, name: str) -> None:
        self.name = name
        self.verified: Counter[str] = Counter()
        self.anomalies: list[str] = []
        self.notes: list[str] = []

    def ok(self, cond: bool, what: str, detail: str) -> bool:
        self.verified[what] += 1
        if not cond:
            self.anomalies.append(detail)
        return cond

    def doc(self) -> dict:
        return {
            "name": self.name,
            "status": "FAIL" if self.anomalies else ("PASS_WITH_NOTES" if self.notes else "PASS"),
            "assertions_evaluated": dict(self.verified),
            "anomaly_count": len(self.anomalies),
            "anomalies": self.anomalies[:200],
            "notes": self.notes,
        }


# ----------------------------------------------------------------------------- main
def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--run-root", type=Path, default=DEFAULT_RUN_ROOT)
    ap.add_argument("--out", type=Path, default=None)
    ap.add_argument("--skip-mtime", action="store_true",
                    help="mark filesystem-mtime order assertions NOT_ASSESSABLE (bundle/ZIP copies"
                         " do not preserve mtimes); ordering then rests on the hash-chained ledger")
    ap.add_argument("--bank-dir", type=Path, default=None,
                    help="override spec bank_dir (e.g. unpacked bundle code/runs/longitudinal-pilot-v1/bank)")
    args = ap.parse_args()
    root: Path = args.run_root
    traj = root / "fse1" / "trajectories"
    gen, priv = traj / "generation", traj / "private"
    out_path = args.out or (root / "fse1" / "reports" / "FSE1_INDEPENDENT_CHECK.json")

    c1 = Check("1 manifest binding")
    c2 = Check("2 calendar/horizon")
    c3 = Check("3 agenda/exercise identity")
    c4 = Check("4 response/correction integrity")
    c5 = Check("5 causal chain")
    c6 = Check("6 target-only state transitions")
    c7 = Check("7 attempts ledger")
    c8 = Check("8 seal")
    checks = [c1, c2, c3, c4, c5, c6, c7, c8]
    coverage: dict[str, Any] = {}
    ledger_summary: dict[str, Any] = {}

    # ---- manifest / design / handoff
    manifest_path = root / "manifest" / "FSE0_FREEZE.json"
    raw_manifest = manifest_path.read_bytes()
    c1.ok(hbytes(raw_manifest) == RETAINED_FREEZE_SHA, "manifest_file_sha",
          f"FSE0_FREEZE.json sha {hbytes(raw_manifest)} != retained {RETAINED_FREEZE_SHA}")
    sidecar = (root / "manifest" / "FSE0_FREEZE.sha256").read_text("utf-8").split()[0]
    c1.ok(sidecar == RETAINED_FREEZE_SHA, "manifest_sidecar_sha",
          f"FSE0_FREEZE.sha256 sidecar {sidecar} != retained")
    manifest = json.loads(raw_manifest)
    c1.ok(manifest.get("status") == "FROZEN", "manifest_status", "manifest status != FROZEN")
    handoff = load(root / "HANDOFF_FSE1.json")
    c1.ok(handoff.get("freeze_sha256") == RETAINED_FREEZE_SHA, "handoff_freeze_sha",
          "HANDOFF_FSE1.json freeze_sha256 differs from retained sha")
    raw_design = DESIGN_PATH.read_bytes()
    c1.ok(hbytes(raw_design) == manifest.get("design_file_sha256"), "design_file_sha",
          f"design file sha {hbytes(raw_design)} != manifest design_file_sha256")
    design = json.loads(raw_design)
    internal = design.get("design_sha256")
    if internal is not None:
        if hjson(without(design, "design_sha256")) == internal:
            c1.ok(True, "design_internal_sha", "")
        else:
            c1.notes.append("design_sha256 field inside the design file could not be reproduced "
                            "as sha256(canonical(design minus design_sha256)); not used as evidence "
                            "(the file-byte hash bound in the manifest is the binding).")
    c1.ok(set(manifest.get("trajectory_specs", {})) == set(TIDS), "manifest_tid_set",
          "manifest trajectory_specs keys differ from the 8 TIDs")
    c1.ok(manifest.get("counts") == {"trajectories": 8, "lessons": 594, "outcomes": 4752},
          "manifest_counts", f"manifest counts {manifest.get('counts')}")
    frozen_art = manifest.get("generation_artifact_sha256", {})
    for rel in ORACLE_FILES:
        cur = hbytes((REPO / rel).read_bytes())
        c1.ok(frozen_art.get(rel) == cur, "oracle_file_frozen",
              f"oracle source {rel} sha {cur} differs from frozen {frozen_art.get(rel)}")
    drift = [rel for rel, d in frozen_art.items()
             if not (REPO / rel).is_file() or hbytes((REPO / rel).read_bytes()) != d]
    if drift:
        c1.notes.append(f"{len(drift)}/{len(frozen_art)} frozen generation artifacts differ in the "
                        f"current working tree (informative; generation evidence is judged from "
                        f"files, not from current code): {drift}")

    # ---- oracle (after its source hashes were checked)
    from buildarticle.longitudinal.correction import AcceptedAnswerCorrector
    from buildarticle.longitudinal.staple import load_bank

    corrector = AcceptedAnswerCorrector()
    banks: dict[str, Any] = {}

    totals = Counter()
    recall_max: dict[str, float] = {}
    for tid in TIDS:
        g, p = gen / tid, priv / tid
        spec_raw = (g / "spec.json").read_bytes()
        spec = json.loads(spec_raw)
        dtraj = design["trajectories"][tid]
        # ================= 1. manifest binding
        recomputed = hjson(without(spec, "spec_sha256"))
        c1.ok(recomputed == spec.get("spec_sha256"), "spec_self_hash",
              f"{tid}: recomputed spec hash {recomputed} != spec_sha256 field")
        c1.ok(recomputed == manifest["trajectory_specs"].get(tid), "spec_manifest_binding",
              f"{tid}: recomputed spec hash {recomputed} != manifest {manifest['trajectory_specs'].get(tid)}")
        c1.ok(handoff["trajectories"][tid]["spec_sha256"] == recomputed, "spec_handoff",
              f"{tid}: HANDOFF spec_sha256 differs")
        c1.ok(hjson(spec["elapsed_days"]) == spec["elapsed_days_sha256"], "spec_days_hash",
              f"{tid}: elapsed_days_sha256 mismatch")
        c1.ok(hjson(spec["agenda"]) == spec["agenda_sha256"], "spec_agenda_hash",
              f"{tid}: agenda_sha256 mismatch")
        c1.ok(spec["trajectory_id"] == tid and spec["cell"] == CELL[(spec["profile_key"], spec["calendar"])]
              and spec["profile_key"] == dtraj["profile"] and spec["calendar"] == dtraj["calendar"]
              and spec["replica"] == dtraj["replica"], "spec_identity", f"{tid}: identity vs design")
        c1.ok(spec["outcome_seed"] == dtraj["outcome_seed"], "spec_seed",
              f"{tid}: outcome_seed differs from design")
        c1.ok(spec["bank_fingerprint"] == design["bank_fingerprint"], "spec_bank_fp",
              f"{tid}: bank fingerprint differs from design")
        c1.ok(spec["steering_mode"] == "INTENDED_OUTCOME" and spec["memory_mode"] == "NONE"
              and spec["attribution_version"] == "target-only-v2"
              and spec["corrector_version"] == corrector.version, "spec_contract",
              f"{tid}: steering/memory/attribution/corrector contract differs")
        state0_raw = (p / "state_d000.json").read_bytes()
        c1.ok(hjson(json.loads(state0_raw)) == spec["initial_state_sha256"], "initial_state",
              f"{tid}: state_d000 does not match spec initial_state_sha256")

        bdir = spec["bank_dir"]
        if bdir not in banks:
            banks[bdir] = load_bank(args.bank_dir or Path(bdir), expected_fingerprint=design["bank_fingerprint"])
        bank = banks[bdir]
        c1.ok(tuple(bank.eligible_subjects()) == tuple(spec["eligible_subjects"]),
              "eligible_subjects", f"{tid}: eligible subjects differ from bank")

        # ================= 2. calendar/horizon
        sched = design["replica_schedules"][str(spec["replica"])]["schedules"][spec["calendar"]]
        n = dtraj["n_lessons"]
        days = spec["elapsed_days"]
        c2.ok(spec["n_lessons"] == n == len(days) == sched["n_lessons"], "n_lessons_design",
              f"{tid}: n_lessons spec {spec['n_lessons']} / design {n} / days {len(days)}")
        c2.ok(days == sched["days"], "days_design", f"{tid}: elapsed days differ from design")
        c2.ok(days[0] == 1, "first_day", f"{tid}: first day {days[0]}")
        c2.ok(all(b > a for a, b in zip(days, days[1:])), "strict_increase",
              f"{tid}: elapsed days not strictly increasing")
        c2.ok(days[-1] <= HORIZON, "horizon", f"{tid}: last day {days[-1]} > {HORIZON}")
        if spec["calendar"] == "daily":
            c2.ok(days == list(range(1, HORIZON + 1)), "daily_consecutive",
                  f"{tid}: daily calendar is not 1..100")
        lesson_files = sorted((g / "lessons").glob("d*.json"))
        c2.ok(len(lesson_files) == n, "lesson_file_count",
              f"{tid}: {len(lesson_files)} lesson files, expected {n}")
        c2.ok([f.name for f in lesson_files] == [f"d{k:03d}.json" for k in range(1, n + 1)],
              "lesson_file_names", f"{tid}: lesson files are not d001..d{n:03d}")
        state_files = sorted(p.glob("state_d*.json"))
        c2.ok([f.name for f in state_files] == [f"state_d{k:03d}.json" for k in range(0, n + 1)],
              "state_file_names", f"{tid}: private states are not state_d000..d{n:03d}")

        records = [load(g / "lessons" / f"d{k:03d}.json") for k in range(1, n + 1)]
        prev_day, prev_ts = 0, -1
        for k, rec in enumerate(records, 1):
            day = days[k - 1]
            c2.ok(rec["lesson_index"] == k, "lesson_index", f"{tid} L{k}: lesson_index {rec['lesson_index']}")
            c2.ok(rec["elapsed_day"] == day and day > prev_day and day <= HORIZON, "record_day",
                  f"{tid} L{k}: record elapsed_day {rec['elapsed_day']} vs calendar {day}")
            c2.ok(rec["lesson_timestamp_s"] == (day - 1) * DAY_S + LESSON_OFFSET_S, "lesson_ts",
                  f"{tid} L{k}: lesson_timestamp_s")
            prev_day = day
            ex = rec["exposures"]
            c2.ok(ex[0]["timestamp_s"] == rec["lesson_timestamp_s"], "first_exposure_ts",
                  f"{tid} L{k}: first exposure not at lesson start")
            for e in ex:
                c2.ok(e["timestamp_s"] > prev_ts and e["timestamp_s"] // DAY_S + 1 == day
                      and e["elapsed_day"] == day and e["lesson_index"] == k, "exposure_time",
                      f"{tid} L{k} p{e.get('position')}: exposure time/coords")
                prev_ts = e["timestamp_s"]

        # ================= 3. agenda/exercise identity
        agenda = spec["agenda"]
        c3.ok(len(agenda) == n, "agenda_len", f"{tid}: agenda length {len(agenda)}")
        for k, (rec, ag, planned) in enumerate(zip(records, agenda, sched["lessons"]), 1):
            where = f"{tid} L{k}"
            c3.ok(ag["lesson_index"] == k == planned["lesson_index"], "agenda_index", f"{where}: agenda index")
            c3.ok(ag["sampled_subjects"] == planned["subjects"] and ag["slots"] == planned["slots"],
                  "agenda_vs_design", f"{where}: spec agenda differs from design schedule")
            subj = ag["sampled_subjects"]
            c3.ok(len(subj) == 4 and len(set(subj)) == 4 and set(subj) <= set(spec["eligible_subjects"]),
                  "four_distinct_subjects", f"{where}: sampled subjects {subj}")
            cnt = Counter(s["target_subject"] for s in ag["slots"])
            c3.ok(set(cnt) == set(subj) and all(v == 2 for v in cnt.values()), "two_per_subject",
                  f"{where}: slot subject counts {dict(cnt)}")
            ids = [s["exercise_id"] for s in ag["slots"]]
            c3.ok(len(set(ids)) == 8, "no_dup_exercise", f"{where}: duplicate exercise in lesson")
            ex = rec["exposures"]
            c3.ok(len(ex) == OUT_PER_LESSON, "eight_exposures", f"{where}: {len(ex)} exposures")
            c3.ok([e["position"] for e in ex] == list(range(8)), "positions", f"{where}: positions")
            c3.ok([e["exercise_id"] for e in ex] == ids, "exposure_exercise", f"{where}: exposure exercise ids != agenda")
            c3.ok([e["subject_id"] for e in ex] == [s["target_subject"] for s in ag["slots"]],
                  "exposure_subject", f"{where}: exposure subjects != agenda targets")
            c3.ok([e["all_tags"] for e in ex] == [s["all_tags"] for s in ag["slots"]],
                  "exposure_tags", f"{where}: exposure all_tags != agenda")
            lid = f"{tid}/L{k:03d}"
            c3.ok(all(e["lesson_id"] == lid and e["event_id"] == f"{lid}/p{e['position']:02d}"
                      and e["trajectory_id"] == tid and e["cell"] == spec["cell"] for e in ex),
                  "exposure_ids", f"{where}: lesson/event identifiers")
            for s in ag["slots"]:
                item = bank.item(s["exercise_id"])
                c3.ok(tuple(s["all_tags"]) == tuple(item.all_tags)
                      and s["target_subject"] in bank.eligible_tags(s["exercise_id"]),
                      "slot_vs_bank", f"{where} p{s['position']}: slot tags/target differ from bank")
            req_files = sorted((g / "requests").glob(f"d{k:03d}_request*.json"))
            for rf in req_files:
                req = load(rf)
                c3.ok([(x["position"], x["exercise_id"]) for x in req["expected"]]
                      == [(s["position"], s["exercise_id"]) for s in ag["slots"]],
                      "request_exercises", f"{where}: {rf.name} expected exercise ids differ")
                c3.ok(req["lesson_index"] == k, "request_index", f"{where}: {rf.name} lesson_index")

        # ================= 4. response / correction  + 7. ledger  + 5. causal
        ledger_raw = (g / "attempts.jsonl").read_bytes().decode("utf-8")
        rows = [json.loads(line) for line in ledger_raw.splitlines() if line.strip()]
        prev = GENESIS
        for i, row in enumerate(rows):
            c7.ok(row.get("seq") == i and row.get("prev_row_sha256") == prev
                  and hjson(without(row, "row_sha256")) == row.get("row_sha256")
                  and row.get("trajectory_id") == tid, "ledger_chain_row",
                  f"{tid}: ledger row {i} chain/hash broken")
            prev = row.get("row_sha256")
        c7.ok(prev == handoff["trajectories"][tid]["attempt_ledger_head_sha256"], "ledger_head_handoff",
              f"{tid}: ledger head {prev} != HANDOFF attempt_ledger_head_sha256")
        ev = Counter(r["event"] for r in rows)
        by_lesson: dict[int, list[dict]] = {}
        for r in rows:
            if r["lesson_index"] is not None:
                by_lesson.setdefault(r["lesson_index"], []).append(r)
        c7.ok(set(by_lesson) == set(range(1, n + 1)), "ledger_lessons",
              f"{tid}: ledger lesson set != 1..{n}")
        attempts_hist = Counter()
        rejected = transport = halted = 0
        allowed = {"request_written", "response_received", "response_rejected", "transport_failure",
                   "response_accepted", "divergence", "lesson_committed", "sealed", "halted"}
        c7.ok(set(ev) <= allowed, "ledger_events", f"{tid}: unexpected events {set(ev) - allowed}")
        commit_seq: dict[int, int] = {}
        first_req_seq: dict[int, int] = {}
        intended_all, observed_all = [], []
        div_counts = Counter()
        rules = Counter()
        for k, rec in enumerate(records, 1):
            where = f"{tid} L{k}"
            lr = by_lesson.get(k, [])
            acc = [r for r in lr if r["event"] == "response_accepted"]
            com = [r for r in lr if r["event"] == "lesson_committed"]
            reqs = [r for r in lr if r["event"] == "request_written"]
            rej = [r for r in lr if r["event"] == "response_rejected"]
            tf = [r for r in lr if r["event"] == "transport_failure"]
            rejected += len(rej)
            transport += len(tf)
            c7.ok(len(acc) == 1 and len(com) == 1, "one_accept_one_commit",
                  f"{where}: {len(acc)} accepted / {len(com)} committed rows")
            att = rec["attempt_count"]
            attempts_hist[att] += 1
            c7.ok(acc and acc[0]["attempt"] == att and sorted(r["attempt"] for r in reqs) == list(range(1, att + 1))
                  and len(rej) + len(tf) == att - 1, "attempt_accounting",
                  f"{where}: attempt_count {att}, requests {[r['attempt'] for r in reqs]}, "
                  f"rejected {len(rej)}, transport {len(tf)}")
            if com:
                commit_seq[k] = com[0]["seq"]
                c7.ok(com[0]["content_sha256"] == rec["record_sha256"]
                      and com[0].get("state_chain_sha256") == rec["state_chain_sha256"]
                      and com[0].get("divergences") == rec["divergences"], "commit_row_binding",
                      f"{where}: commit row does not bind the lesson record")
            if reqs:
                first_req_seq[k] = min(r["seq"] for r in reqs)
            order = [r["event"] for r in sorted(lr, key=lambda r: r["seq"])]
            c7.ok(order[0] == "request_written" and order[-1] == "lesson_committed", "lesson_row_order",
                  f"{where}: ledger row order {order}")

            # --- record hash
            c4.ok(hjson(without(rec, "record_sha256")) == rec["record_sha256"], "record_hash",
                  f"{where}: record_sha256 mismatch")
            c4.ok(rec["trajectory_id"] == tid and rec["cell"] == spec["cell"]
                  and rec.get("format") == "fse-lesson-record-v1", "record_identity", f"{where}: identity")
            # --- accepted response
            resp_name = f"d{k:03d}_response.json" if att == 1 else f"d{k:03d}_response_a{att}.json"
            resp_raw = (g / "responses" / resp_name).read_bytes()
            rh = hbytes(resp_raw)
            c4.ok(rh == rec["accepted_response_sha256"], "accepted_response_hash",
                  f"{where}: {resp_name} sha {rh} != accepted_response_sha256")
            c4.ok(bool(acc) and acc[0]["content_sha256"] == rh, "ledger_accept_hash",
                  f"{where}: ledger response_accepted hash != response file")
            recv = [r for r in lr if r["event"] == "response_received" and r["attempt"] == att]
            c4.ok(len(recv) == 1 and recv[0]["content_sha256"] == rh, "ledger_received_hash",
                  f"{where}: response_received row missing or hash differs")
            text = resp_raw.decode("utf-8")
            doc = json.loads(text)
            entries = doc.get("responses") if isinstance(doc, dict) and set(doc) == {"responses"} else None
            ex = rec["exposures"]
            ok_shape = (isinstance(entries, list) and len(entries) == 8
                        and all(isinstance(x, dict) and set(x) == {"position", "exercise_id", "response_text"} for x in entries)
                        and [x["position"] for x in entries] == list(range(8))
                        and [x["exercise_id"] for x in entries] == [e["exercise_id"] for e in ex])
            c4.ok(ok_shape, "response_shape", f"{where}: response JSON shape/order/exercise ids")
            # --- request binding
            req_name = f"d{k:03d}_request.json" if att == 1 else f"d{k:03d}_request_a{att}.json"
            req = load(g / "requests" / req_name)
            core_keys = ("format", "lesson_index", "steering_mode", "prompt_version", "prompt_sha256",
                         "system_prompt", "lesson_instruction", "expected")
            core = {key: req[key] for key in core_keys}
            c4.ok(hjson(core) == req["request_core_sha256"] == rec["request_core_sha256"], "request_core",
                  f"{where}: request_core_sha256 recomputation/binding")
            c4.ok(any(r["attempt"] == att and r["content_sha256"] == req["request_core_sha256"] for r in reqs),
                  "ledger_request_hash", f"{where}: ledger request_written hash differs")
            # blinding: response_path names the trajectory directory by design (file protocol);
            # every other field must not carry the TID, the seed, private-state tokens or
            # exercise ids of later lessons.
            req_text = cjson(without(req, "response_path"))
            current = {s["exercise_id"] for s in agenda[k - 1]["slots"]}
            future = {s["exercise_id"] for later in agenda[k:] for s in later["slots"]} - current
            forbidden = [tid, str(spec["outcome_seed"]), '"p_correct"', '"recall_target"',
                         '"half_life_days"', '"intended_correct"', "SIMULATOR_PRIVATE",
                         "lp-simulator-state", '"observed_y"']
            blind_leak = [s for s in forbidden if s in req_text]
            blind_leak += [f"future:{x[:12]}" for x in future if x in req_text]
            c4.ok(not blind_leak, "request_blinded", f"{where}: request contains {blind_leak}")
            # --- correction recomputation
            if not ok_shape:
                continue
            for e, x, slot in zip(ex, entries, agenda[k - 1]["slots"]):
                item = bank.item(x["exercise_id"])
                res = corrector.correct(item, x["response_text"])
                rules[res.rule] += 1
                y = STATUS_Y[res.outcome_status]
                c4.ok(e["observed_status"] == res.outcome_status and e["observed_y"] == y,
                      "observed_recomputed",
                      f"{where} p{e['position']}: stored {e['observed_status']}/{e['observed_y']} "
                      f"vs recomputed {res.outcome_status} ({res.rule})")
                rsha = hashlib.sha256(x["response_text"].encode("utf-8")).hexdigest()
                c4.ok(e["response_text_sha256"] == rsha, "response_text_sha",
                      f"{where} p{e['position']}: response_text_sha256")
                cid = hjson({"trajectory_id": tid, "lesson_index": k, "position": e["position"],
                             "response_text_sha256": rsha, "correction": asdict(res)})
                c4.ok(e["correction_id"] == cid, "correction_id",
                      f"{where} p{e['position']}: correction_id not reproducible")
                exp = req["expected"][e["position"]]
                c4.ok(exp["intended_outcome"] == ("CORRECT" if e["intended_y"] == 0 else "ERROR"),
                      "intended_vs_request", f"{where} p{e['position']}: intended_y vs request intended_outcome")
                c4.ok(bool(e["divergence"]) == (e["intended_y"] != e["observed_y"]), "divergence_flag",
                      f"{where} p{e['position']}: divergence flag inconsistent")
                c4.ok(e["attempt_count"] == att and e["usage_gap"] == rec["usage_gap"], "exposure_meta",
                      f"{where} p{e['position']}: attempt_count/usage_gap")
                intended_all.append(e["intended_y"])
                observed_all.append(e["observed_y"])
                if e["intended_y"] != e["observed_y"]:
                    div_counts[f"intended_{e['intended_y']}_observed_{e['observed_y']}"] += 1
            ndiv = sum(1 for e in ex if e["divergence"])
            c4.ok(rec["divergences"] == ndiv, "record_divergences", f"{where}: divergences field {rec['divergences']} vs {ndiv}")
            drows = [r for r in lr if r["event"] == "divergence"]
            positions = [e["position"] for e in ex if e["divergence"]]
            c4.ok((not positions and not drows) or (len(drows) == 1 and drows[0].get("positions") == positions),
                  "ledger_divergence", f"{where}: ledger divergence row {drows and drows[0].get('positions')} vs {positions}")

        # orphan request/response files vs ledger
        ledger_req = {(r["lesson_index"], r["attempt"]) for r in rows if r["event"] == "request_written"}
        ledger_resp = {(r["lesson_index"], r["attempt"]) for r in rows if r["event"] == "response_received"}

        def parse_name(name: str) -> tuple[int, int]:
            stem = name.split(".")[0]
            parts = stem.split("_")
            return int(parts[0][1:]), (int(parts[2][1:]) if len(parts) > 2 else 1)

        fs_req = {parse_name(f.name) for f in (g / "requests").glob("d*_request*.json")}
        fs_resp = {parse_name(f.name) for f in (g / "responses").glob("d*_response*.json")}
        c7.ok(fs_req == ledger_req, "request_files_vs_ledger",
              f"{tid}: request files {sorted(fs_req ^ ledger_req)} not matched by ledger")
        c7.ok(fs_resp == ledger_resp, "response_files_vs_ledger",
              f"{tid}: response files {sorted(fs_resp ^ ledger_resp)} not matched by ledger")
        halted = ev.get("halted", 0)
        c7.ok(halted == 0, "no_halt", f"{tid}: {halted} halted rows")
        sealed_rows = [r for r in rows if r["event"] == "sealed"]
        c7.ok(len(sealed_rows) == 1 and rows[-1]["event"] == "sealed", "sealed_last",
              f"{tid}: sealed rows {len(sealed_rows)}, last event {rows[-1]['event']}")
        ledger_summary[tid] = {
            "rows": len(rows), "events": dict(ev), "attempt_count_histogram": dict(attempts_hist),
            "rejected_attempts": rejected, "transport_failures": transport, "halted": halted,
        }

        # ================= 5. causal chain
        chain_prev = hjson({"lesson_index": 0, "prev": None, "state_sha256": hbytes(state0_raw)})
        if args.skip_mtime and "mtime" not in " ".join(c5.notes):
            c5.notes.append("--skip-mtime: filesystem mtime order assertions NOT_ASSESSABLE "
                            "(ZIP copies do not preserve mtimes); ordering verified by ledger sequence")
        mt = lambda path: os.stat(path).st_mtime_ns  # noqa: E731
        for k, rec in enumerate(records, 1):
            where = f"{tid} L{k}"
            sp = p / f"state_d{k:03d}.json"
            c5.ok(sp.is_file(), "state_exists", f"{where}: {sp.name} missing")
            ssha = hbytes(sp.read_bytes())
            c5.ok(ssha == rec["state_sha256"], "state_hash", f"{where}: state file sha != state_sha256")
            c5.ok(rec["prev_state_chain_sha256"] == chain_prev, "chain_prev",
                  f"{where}: prev_state_chain_sha256 does not link to lesson {k-1}")
            chain_prev = hjson({"lesson_index": k, "prev": chain_prev, "state_sha256": ssha})
            c5.ok(chain_prev == rec["state_chain_sha256"], "chain_value", f"{where}: state_chain_sha256")
            if k > 1:
                c5.ok(first_req_seq.get(k, -1) > commit_seq.get(k - 1, 10**9), "ledger_order",
                      f"{where}: request_written seq {first_req_seq.get(k)} not after commit of L{k-1} "
                      f"seq {commit_seq.get(k-1)}")
                req_mt = mt(g / "requests" / f"d{k:03d}_request.json")
                if args.skip_mtime:
                    c5.verified["mtime_order_NOT_ASSESSABLE"] += 1
                else:
                  c5.ok(req_mt >= mt(g / "lessons" / f"d{k-1:03d}.json")
                      and req_mt >= mt(p / f"state_d{k-1:03d}.json"), "mtime_order",
                      f"{where}: request file mtime precedes lesson/state {k-1} commit")
            resp_name = (f"d{k:03d}_response.json" if rec["attempt_count"] == 1
                         else f"d{k:03d}_response_a{rec['attempt_count']}.json")
            if args.skip_mtime:
                c5.verified["mtime_request_response_commit_NOT_ASSESSABLE"] += 1
            else:
              c5.ok(mt(g / "responses" / resp_name) >= mt(g / "requests" / f"d{k:03d}_request.json")
                  and mt(g / "lessons" / f"d{k:03d}.json") >= mt(g / "responses" / resp_name),
                  "mtime_request_response_commit", f"{where}: request<=response<=record mtime order violated")

        # ================= 6. target-only
        prev_state = json.loads(state0_raw)
        seed = prev_state["seed"]
        c6.ok(seed == spec["outcome_seed"] and prev_state["profile_fingerprint"] == spec["profile_fingerprint"]
              and prev_state["trajectory_id"] == tid and prev_state["day_completed"] == 0,
              "state0_identity", f"{tid}: initial state identity/seed")
        recall_err = 0.0
        for k, rec in enumerate(records, 1):
            where = f"{tid} L{k}"
            st = load(p / f"state_d{k:03d}.json")
            day = days[k - 1]
            c6.ok(st["day_completed"] == k and st["seed"] == seed and st["trajectory_id"] == tid
                  and st.get("attribution_version") == "target-only-v2", "state_identity",
                  f"{where}: state identity/day_completed")
            ag = agenda[k - 1]
            targets = set(ag["sampled_subjects"])
            cotags = {t for s in ag["slots"] for t in s["all_tags"]} - targets
            before, after = prev_state["subjects"], st["subjects"]
            changed = {s for s in set(before) | set(after) if before.get(s) != after.get(s)}
            c6.ok(changed <= targets, "only_targets_change",
                  f"{where}: non-target subjects changed {sorted(changed - targets)}")
            c6.ok(not (changed & cotags), "cotags_unchanged",
                  f"{where}: co-tag subjects updated {sorted(changed & cotags)}")
            ex = rec["exposures"]
            for s in targets:
                es = [e for e in ex if e["subject_id"] == s]
                assessed = [e for e in es if e["observed_status"] != "NOT_ASSESSABLE"]
                b, a = before.get(s), after.get(s)
                if b is None or a is None:
                    c6.ok(False, "target_present", f"{where}: target {s} missing from state")
                    continue
                c6.ok(a["attempts"] - b["attempts"] == len(assessed)
                      and a["correct"] - b["correct"] == sum(e["observed_y"] == 0 for e in es)
                      and a["errors"] - b["errors"] == sum(e["observed_y"] == 1 for e in es),
                      "target_counters", f"{where}: counters of {s} do not match observed outcomes")
                if assessed:
                    c6.ok(a["last_day"] == day, "target_last_day", f"{where}: last_day of {s} = {a['last_day']} != {day}")
            trace = st.get("last_lesson_trace", [])
            c6.ok(len(trace) == 8, "trace_len", f"{where}: trace has {len(trace)} rows")
            for t, e in zip(trace, ex):
                pos = e["position"]
                c6.ok(t["position"] == pos and t["target_subject"] == e["subject_id"] and t["day"] == k
                      and t["intended_correct"] == (e["intended_y"] == 0)
                      and t["outcome_status"] == e["observed_status"] and t["y"] == e["observed_y"]
                      and t["duration_s"] == e["duration_s"], "trace_vs_record",
                      f"{where} p{pos}: private trace disagrees with lesson record")
                sb = before[t["target_subject"]]
                gap = day - sb["last_day"]
                c6.ok(t["gap_days"] == gap and t["first_exposure"] == (sb["attempts"] == 0), "trace_gap",
                      f"{where} p{pos}: gap_days/first_exposure")
                r = sb["floor"] + (sb["mastery"] - sb["floor"]) * (2.0 ** (-gap / sb["half_life_days"]) if gap > 0 else 1.0)
                recall_err = max(recall_err, abs(r - t["recall_target"]))
                c6.ok(math.isclose(r, t["recall_target"], rel_tol=0, abs_tol=1e-12), "recall_recomputed",
                      f"{where} p{pos}: recall_target {t['recall_target']} vs recomputed {r}")
                u = keyed_uniform("lp-sim", seed, tid, k, pos, "intent")
                c6.ok((u < t["p_correct"]) == t["intended_correct"], "intent_draw",
                      f"{where} p{pos}: intended_correct != (u={u:.6f} < p={t['p_correct']:.6f})")
            prev_state = st
        recall_max[tid] = recall_err

        # ================= 8. seal
        seal_raw = (g / "seal.json").read_bytes()
        seal = json.loads(seal_raw)
        c8.ok(hbytes(seal_raw) == handoff["trajectories"][tid]["seal_file_sha256"], "seal_file_handoff",
              f"{tid}: seal.json sha {hbytes(seal_raw)} != HANDOFF seal_file_sha256")
        c8.ok(hjson(without(seal, "seal_sha256")) == seal["seal_sha256"], "seal_self_hash",
              f"{tid}: seal_sha256 mismatch")
        exposures = [e for rec in records for e in rec["exposures"]]
        expected_seal = {
            "format": "fse-trajectory-seal-v1", "trajectory_id": tid, "cell": spec["cell"],
            "profile_key": spec["profile_key"], "calendar": spec["calendar"], "replica": spec["replica"],
            "n_lessons": n, "outcomes_per_lesson": 8, "outcomes_total": len(exposures),
            "lesson_outcome_counts": [len(r["exposures"]) for r in records],
            "last_elapsed_day": days[-1], "elapsed_days_sha256": hjson(days),
            "agenda_sha256": hjson(agenda), "exposures_sha256": hjson(exposures),
            "lesson_records_sha256": hjson([r["record_sha256"] for r in records]),
            "state_chain_head_sha256": records[-1]["state_chain_sha256"],
            "divergent_outcomes": sum(1 for e in exposures if e["divergence"]),
            "bank_fingerprint": spec["bank_fingerprint"], "corrector_version": spec["corrector_version"],
            "attribution_version": "target-only-v2", "steering_mode": "INTENDED_OUTCOME",
        }
        for key, val in expected_seal.items():
            c8.ok(seal.get(key) == val, "seal_field", f"{tid}: seal field {key} differs from recomputation")
        extra = set(seal) - set(expected_seal) - {"seal_sha256", "engine_version"}
        c8.ok(not extra, "seal_no_extra_fields", f"{tid}: unexpected seal fields {extra}")
        c8.ok(bool(sealed_rows) and sealed_rows[0]["content_sha256"] == seal["seal_sha256"], "seal_ledger",
              f"{tid}: ledger sealed row does not bind seal_sha256")
        c8.ok(handoff["trajectories"][tid]["status"] == "SEALED"
              and handoff["trajectories"][tid]["committed_outcomes"] == len(exposures) == 8 * n,
              "handoff_counts", f"{tid}: HANDOFF status/counts")

        # ================= 9. coverage
        inten = intended_all
        obs = [y for y in observed_all if y is not None]
        coverage[tid] = {
            "profile": spec["profile_key"], "calendar": spec["calendar"], "replica": spec["replica"],
            "lessons": n, "outcomes": len(exposures), "last_elapsed_day": days[-1],
            "intended_error_rate": round(sum(inten) / len(inten), 4) if inten else None,
            "observed_error_rate": round(sum(obs) / len(obs), 4) if obs else None,
            "not_assessable": sum(1 for y in observed_all if y is None),
            "divergences": sum(div_counts.values()),
            "divergence_rate": round(sum(div_counts.values()) / len(exposures), 4),
            "divergence_by_direction": dict(div_counts),
            "correction_rules": dict(rules),
        }
        totals["lessons"] += n
        totals["outcomes"] += len(exposures)
        totals["divergences"] += sum(div_counts.values())
        totals["intended_errors"] += sum(inten)
        totals["observed_errors"] += sum(obs)
        totals["not_assessable"] += coverage[tid]["not_assessable"]

    # ---- global notes
    c4.notes.append("Request blinding checked on every field except response_path, whose directory "
                    "name contains the trajectory id by design (file protocol; engine guard also "
                    "exempts it). The renderer can therefore see the TID via the path.")
    c5.notes.append("attempts.jsonl rows carry no wall-clock time by design; temporal order is taken "
                    "from ledger sequence (hash-chained) plus filesystem mtimes (supplementary, "
                    "not tamper-evident).")
    c6.notes.append("Forgetting is not materialised in the private state: recall is computed lazily "
                    "as floor+(mastery-floor)*2^(-gap/half_life) at lesson time, so non-practised "
                    "subjects must be byte-identical between consecutive states (checked). Numerical "
                    "post-lesson updates of mastery/floor/half_life were not recomputed (would need the "
                    "simulator's profile parameters); counters, last_day, recall_target and the intended "
                    "draw u<p were recomputed.")
    if (root / "fse1" / "reports" / "FSE1_REPORT.md").exists() is False:
        c8.notes.append("HANDOFF_FSE1.json final_simulation_report points to fse1/reports/FSE1_REPORT.md, "
                        "which does not exist.")
    log = root / "fse1" / "reports" / "orchestrator_rounds.log"
    if log.exists():
        first = log.read_text("utf-8", errors="replace").splitlines()[0]
        if "round=4 " in first:
            c5.notes.append(f"orchestrator_rounds.log starts at round 4 ({first.strip()}); rounds 1-3 "
                            "are not logged (ledger order still verified).")
    totals["trajectories"] = len(TIDS)
    c6.notes.append(f"max |recall_target - recomputed recall| per trajectory: {recall_max}")
    c_all = [c.doc() for c in checks]
    c9 = {"name": "9 coverage summary", "status": "PASS" if totals["lessons"] == 594
          and totals["outcomes"] == 4752 else "FAIL", "totals": dict(totals),
          "per_trajectory": coverage,
          "note": "simulator-level descriptives only; not comparative model results"}
    worst = {c["status"] for c in c_all} | {c9["status"]}
    overall = "FAIL" if "FAIL" in worst else ("PASS_WITH_NOTES" if "PASS_WITH_NOTES" in worst else "PASS")
    report = {
        "format": "fse1-independent-check-v1",
        "generated_at_utc": datetime.now(UTC).isoformat(),
        "run_root": str(root),
        "freeze_sha256_retained": RETAINED_FREEZE_SHA,
        "method": "independent reimplementation; oracle = AcceptedAnswerCorrector + load_bank only",
        "overall": overall,
        "checks": c_all + [c9],
        "ledger_summary": ledger_summary,
    }
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", "utf-8")
    print(f"overall={overall}")
    for c in c_all:
        print(f"{c['name']:40s} {c['status']:16s} anomalies={c['anomaly_count']} "
              f"assertions={sum(c['assertions_evaluated'].values())}")
    print(f"{c9['name']:40s} {c9['status']:16s} {dict(totals)}")
    print(f"report: {out_path}")
    return 0 if overall != "FAIL" else 1


if __name__ == "__main__":
    raise SystemExit(main())
