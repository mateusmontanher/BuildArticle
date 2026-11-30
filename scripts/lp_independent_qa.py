"""W9 - independent QA and reproducibility of a longitudinal two-profile pilot run directory.

Independence rule: every check re-derives its expectation from the raw artifacts (sealed
events, prediction records, schedule, simulator files, ledger, bank, frozen P model). The only
project module imported for computation is the shared contract
``buildarticle.longitudinal.contracts``. The real sampler (and the STAPLE bank loader it needs)
is imported lazily by check 2 only, because that check is explicitly about calling it.

Usage::

    .venv\\Scripts\\python.exe scripts/lp_independent_qa.py --run-dir R \\
        --out R/qa/independent_qa.json

Writes the JSON report and a Markdown summary (same stem, ``.md``) next to it.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import re
import sys
import unicodedata
from collections import Counter, defaultdict
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import asdict
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from buildarticle.longitudinal.contracts import (
    CONTRACT_VERSION,
    MODEL_KEYS,
    HistoricalEvent,
    HistorySnapshot,
    canonical_json,
    fingerprint,
)

QA_VERSION = "lp-independent-qa-v1"
REPO = Path(__file__).resolve().parents[1]
DEFAULT_BANK_DIR = REPO / "runs" / "longitudinal-pilot-v1" / "bank"
DEFAULT_P_MODEL = REPO / "runs" / "p-m2m3-final-v1" / "model.json"
DEFAULT_SAMPLING = REPO / "configs" / "longitudinal" / "sampling_v1.json"

TOL = 1e-9
SECONDS_PER_DAY = 86_400
LESSON_OFFSET_S = 32_400
ATTEMPT_GAP_S = 5
EXERCISES_PER_LESSON = 8
LOG_LOSS_EPS = 1e-6

# P frozen-model constants given by the W9 brief (lp1 freeze: m=10, h=1, C2 fills)
P_M = 10
P_H = 1.0
P_PRIOR = 110244 / 1291189
P_V_FILL = 0.14190901230831393
P_T_FILL = 13.706002400960383

EVENT_FIELDS = (
    "event_id",
    "trajectory_id",
    "lesson_id",
    "day",
    "position",
    "t_seconds",
    "target_subject",
    "all_tags",
    "exercise_id",
    "y",
    "outcome_status",
    "duration_s",
    "duration_kind",
)
Y_OF_STATUS: dict[str, int | None] = {"CORRECT": 0, "INCORRECT": 1, "NOT_ASSESSABLE": None}
PRIVATE_STATE_KEYS = frozenset(
    {
        "mastery",
        "p_correct",
        "recall_target",
        "descriptor",
        "intended_correct",
        "floor",
        "half_life_days",
        "response_text",
        "prompt",
        "reference_answer",
        "accepted_answers",
        "private_state",
        "profile_id",
        "first_exposure",
        "gap_days",
    }
)
MAX_EXAMPLES = 12

Json = dict[str, Any]
Check = dict[str, Any]


# --------------------------------------------------------------------------------------------
# Small generic helpers
# --------------------------------------------------------------------------------------------


def read_jsonl(path: Path) -> list[Json]:
    rows: list[Json] = []
    if not path.exists():
        return rows
    for line in path.read_text("utf-8").splitlines():
        if line.strip():
            rows.append(json.loads(line))
    return rows


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def lesson_start(day: int) -> int:
    return (day - 1) * SECONDS_PER_DAY + LESSON_OFFSET_S


def round_half_up(value: float) -> int:
    return int(math.floor(value + 0.5))


def status_of(ok: bool) -> str:
    return "PASS" if ok else "FAIL"


def check_result(
    status: str, evidence: Mapping[str, Any], discrepancies: Sequence[Any] = ()
) -> Check:
    return {
        "status": status,
        "evidence": dict(evidence),
        "n_discrepancies": len(discrepancies),
        "discrepancies": list(discrepancies)[:MAX_EXAMPLES],
    }


def close(a: float | None, b: float | None, tol: float = TOL) -> bool:
    if a is None or b is None:
        return a is None and b is None
    return abs(a - b) <= tol


def tid_profile(tid: str) -> str:
    match = re.match(r"^lp1-([A-Za-z0-9]+)-r([0-9]+)$", tid)
    return match.group(1) if match else "?"


def tid_replica(tid: str) -> str:
    match = re.match(r"^lp1-([A-Za-z0-9]+)-r([0-9]+)$", tid)
    return match.group(2) if match else "?"


# --------------------------------------------------------------------------------------------
# Recomputation helpers (unit-tested on hand-made fixtures)
# --------------------------------------------------------------------------------------------


def event_core(event: Mapping[str, Any]) -> Json:
    """The public event restricted to the HistoricalEvent fields, ``all_tags`` as a list."""
    out = {k: event[k] for k in EVENT_FIELDS}
    out["all_tags"] = list(out["all_tags"])
    return out


def recompute_snapshot_id(
    trajectory: str, day: int, eligible: Sequence[str], prior_events: Sequence[Mapping[str, Any]]
) -> str:
    """``contracts.snapshot_fingerprint`` semantics, rebuilt from plain dicts."""
    return fingerprint(
        {
            "contract": CONTRACT_VERSION,
            "trajectory_id": trajectory,
            "as_of_day": day,
            "prediction_t_seconds": lesson_start(day),
            "eligible_subject_ids": list(eligible),
            "events": [event_core(e) for e in prior_events],
        }
    )


def contract_snapshot_id(
    trajectory: str, day: int, eligible: Sequence[str], prior_events: Sequence[Mapping[str, Any]]
) -> str:
    """The same id through the shared contract dataclasses (cross-check of the semantics)."""
    events = tuple(
        HistoricalEvent(
            event_id=str(e["event_id"]),
            trajectory_id=str(e["trajectory_id"]),
            lesson_id=str(e["lesson_id"]),
            day=int(e["day"]),
            position=int(e["position"]),
            t_seconds=int(e["t_seconds"]),
            target_subject=str(e["target_subject"]),
            all_tags=tuple(e["all_tags"]),
            exercise_id=str(e["exercise_id"]),
            y=e["y"],
            outcome_status=e["outcome_status"],
            duration_s=float(e["duration_s"]),
        )
        for e in prior_events
    )
    snap = HistorySnapshot(
        trajectory_id=trajectory,
        as_of_day=day,
        prediction_t_seconds=lesson_start(day),
        eligible_subject_ids=tuple(eligible),
        events=events,
    )
    return snap.snapshot_id


def recompute_seal(
    trajectory: str,
    events: Sequence[Mapping[str, Any]],
    events_bytes: bytes,
    meta_bytes: bytes,
    seal_version: str,
) -> Json:
    by_day: dict[int, list[Mapping[str, Any]]] = defaultdict(list)
    for e in events:
        by_day[int(e["day"])].append(e)
    body: Json = {
        "seal_version": seal_version,
        "contract": CONTRACT_VERSION,
        "trajectory_id": trajectory,
        "n_days": len(by_day),
        "n_events": len(events),
        "meta_sha256": sha256_bytes(meta_bytes),
        "events_sha256": sha256_bytes(events_bytes),
        "lessons": [
            {
                "day": d,
                "lesson_id": f"{trajectory}/d{d:02d}",
                "n_events": len(evts),
                "sha256": fingerprint([event_core(e) for e in evts]),
            }
            for d, evts in sorted(by_day.items())
        ],
    }
    return {**body, "seal_id": fingerprint(body)}


_QUOTES = {"’": "'", "‘": "'", "ʼ": "'", "“": '"', "”": '"', "„": '"'}
TERMINAL_CHARS = frozenset(".!?…;:,")
"""Documented ``lp-correction-v1`` terminal set (module docstring of W1 correction)."""
TERMINAL_CHARS_NO_COMMA = frozenset(".!?…;:")
"""Variant without the comma (sensitivity diagnostic only)."""


def normalize_answer(text: str, terminal: frozenset[str] = TERMINAL_CHARS) -> str:
    """Independent implementation of the documented ``lp-correction-v1`` normalization."""
    s = unicodedata.normalize("NFC", text)
    s = "".join(_QUOTES.get(ch, ch) for ch in s)
    s = s.casefold()
    s = " ".join(s.split())
    while s and (s[-1] in terminal or s[-1].isspace()):
        s = s[:-1]
    return s


def classify_response(
    response: str, accepted: Sequence[str], terminal: frozenset[str] = TERMINAL_CHARS
) -> str:
    """``NOT_ASSESSABLE`` (empty), ``CORRECT`` (exact normalized match) or ``NOT_CORRECT``."""
    norm = normalize_answer(response, terminal)
    if not norm:
        return "NOT_ASSESSABLE"
    if norm in {normalize_answer(a, terminal) for a in accepted}:
        return "CORRECT"
    return "NOT_CORRECT"


def p_features(
    prior_events: Sequence[Mapping[str, Any]], subject: str, prediction_t: int
) -> tuple[float, float, float, float]:
    """(alpha, e_star, v, t) of ``subject`` from the events strictly before the prediction."""
    ordered = sorted(prior_events, key=lambda e: (int(e["t_seconds"]), int(e["position"])))
    exposures = [e for e in ordered if subject in e["all_tags"]]
    outcomes = [
        (int(e["t_seconds"]), int(e["y"]))
        for e in ordered
        if e["target_subject"] == subject and e["y"] is not None
    ]
    n = len(outcomes)
    errors = sum(y for _t, y in outcomes)
    alpha = (errors + P_M * P_PRIOR) / (n + P_M)
    if n < 2:
        v = 0.0
    else:
        valid = alternations = 0
        for (t0, y0), (t1, y1) in zip(outcomes, outcomes[1:], strict=False):
            if t1 != t0:
                valid += 1
                alternations += int(y0 != y1)
        v = alternations / valid if valid else P_V_FILL
    durations = [float(e["duration_s"]) for e in exposures if e.get("duration_s") is not None]
    t = sum(durations) / len(durations) if durations else P_T_FILL
    if exposures:
        last = max(int(e["t_seconds"]) for e in exposures)
        delta_days = (prediction_t - last) / SECONDS_PER_DAY
        e_star = 1.0 - 2.0 ** (-delta_days / P_H)
    else:
        e_star = 0.0
    return alpha, e_star, v, t


def p_probability(features: Sequence[float], model: Mapping[str, Any]) -> float:
    z = float(model["intercept"])
    for x, mu, sc, w in zip(features, model["mean"], model["scale"], model["weights"], strict=True):
        z += float(w) * (x - float(mu)) / float(sc)
    return 1.0 / (1.0 + math.exp(-z))


def order_ids(scores: Mapping[str, float]) -> list[str]:
    return sorted(scores, key=lambda s: (-float(scores[s]), s))


def auc_pairwise(scores: Sequence[float], labels: Sequence[int]) -> float | None:
    """P(score_pos > score_neg) + 0.5 P(tie) by explicit pair enumeration."""
    pos = [s for s, y in zip(scores, labels, strict=True) if y == 1]
    neg = [s for s, y in zip(scores, labels, strict=True) if y == 0]
    if not pos or not neg:
        return None
    credit = 0.0
    for p in pos:
        for q in neg:
            credit += 1.0 if p > q else 0.5 if p == q else 0.0
    return credit / (len(pos) * len(neg))


def log_loss_term(p: float, y: int) -> float:
    q = min(max(p, LOG_LOSS_EPS), 1.0 - LOG_LOSS_EPS)
    return -math.log(q) if y == 1 else -math.log1p(-q)


def concordance_day(rates: Mapping[str, float], ranks: Mapping[str, int]) -> tuple[float, int]:
    """(credit, pairs) over subject pairs with different observed rates of one day."""
    subjects = sorted(rates)
    credit = 0.0
    pairs = 0
    for i, a in enumerate(subjects):
        for b in subjects[i + 1 :]:
            if rates[a] == rates[b]:
                continue
            pairs += 1
            hi, lo = (a, b) if rates[a] > rates[b] else (b, a)
            if ranks[hi] < ranks[lo]:
                credit += 1.0
            elif ranks[hi] == ranks[lo]:
                credit += 0.5
    return credit, pairs


# --------------------------------------------------------------------------------------------
# Run loading
# --------------------------------------------------------------------------------------------


class Trajectory:
    def __init__(self, directory: Path) -> None:
        self.dir = directory
        self.tid = directory.name
        self.meta_bytes = (directory / "meta.json").read_bytes()
        self.meta: Json = json.loads(self.meta_bytes)
        self.events_bytes = (directory / "events.jsonl").read_bytes()
        self.events: list[Json] = [
            json.loads(x) for x in self.events_bytes.decode("utf-8").splitlines() if x.strip()
        ]
        seal_path = directory / "seal.json"
        self.seal: Json | None = (
            json.loads(seal_path.read_text("utf-8")) if seal_path.exists() else None
        )
        self.eligible: list[str] = list(self.meta["eligible_subject_ids"])
        self.profile: str = str(self.meta.get("profile_id", tid_profile(self.tid)))
        self.n_days: int = int(self.meta.get("n_days", 0))
        self.by_day: dict[int, list[Json]] = defaultdict(list)
        for e in self.events:
            self.by_day[int(e["day"])].append(e)

    def prior(self, day: int) -> list[Json]:
        return [e for e in self.events if int(e["day"]) < day]


class Run:
    def __init__(self, root: Path, bank_dir: Path | None) -> None:
        self.root = root
        tdir = root / "trajectories"
        self.trajectories: dict[str, Trajectory] = {
            d.name: Trajectory(d)
            for d in sorted(tdir.iterdir() if tdir.exists() else [])
            if (d / "events.jsonl").exists()
        }
        self.records: dict[str, dict[str, list[tuple[int, Json]]]] = {}
        """model -> tid -> [(attempt, record)] in file order."""
        for model in MODEL_KEYS:
            per: dict[str, list[tuple[int, Json]]] = {}
            for tid in self.trajectories:
                rows = read_jsonl(root / "predictions" / model / f"{tid}.jsonl")
                per[tid] = [
                    (int(r["attempt"]), r["record"]) if "record" in r else (1, r) for r in rows
                ]
            self.records[model] = per
        if bank_dir is None:
            bank_dir = root / "bank" if (root / "bank").exists() else DEFAULT_BANK_DIR
        self.bank_dir = bank_dir

    def effective(self, model: str, tid: str) -> dict[int, Json]:
        """Latest attempt per day (the engine's documented effective record)."""
        out: dict[int, tuple[int, Json]] = {}
        for attempt, rec in self.records[model].get(tid, []):
            d = int(rec["day"])
            if d not in out or attempt >= out[d][0]:
                out[d] = (attempt, rec)
        return {d: r for d, (_a, r) in out.items()}

    def load_bank_items(self, exercise_ids: Iterable[str]) -> dict[str, Json]:
        wanted = set(exercise_ids)
        path = self.bank_dir / "eligible_bank.jsonl"
        out: dict[str, Json] = {}
        if not path.exists():
            return out
        with path.open(encoding="utf-8") as fh:
            for line in fh:
                if not line.strip():
                    continue
                row = json.loads(line)
                if row["exercise_id"] in wanted:
                    out[row["exercise_id"]] = row
        return out


# --------------------------------------------------------------------------------------------
# Check 1 - shared history, snapshots, seals
# --------------------------------------------------------------------------------------------


def check_shared_history(run: Run) -> tuple[Check, dict[tuple[str, int], str]]:
    problems: list[Json] = []
    snapshot_ids: dict[tuple[str, int], str] = {}
    counts: Counter[str] = Counter()
    for tid, tr in run.trajectories.items():
        # one lesson per day: 8 events, positions 0..7, ids, monotonic time, timing rule
        days_in_file = [int(e["day"]) for e in tr.events]
        if days_in_file != sorted(days_in_file):
            problems.append({"tid": tid, "issue": "events not appended in day order"})
        if sorted(tr.by_day) != list(range(1, tr.n_days + 1)):
            problems.append({"tid": tid, "issue": "days present", "days": sorted(tr.by_day)})
        prev_t = -1
        for day in sorted(tr.by_day):
            evts = tr.by_day[day]
            counts["lessons"] += 1
            if [int(e["position"]) for e in evts] != list(range(EXERCISES_PER_LESSON)):
                problems.append({"tid": tid, "day": day, "issue": "positions != 0..7"})
            if int(evts[0]["t_seconds"]) != lesson_start(day):
                problems.append({"tid": tid, "day": day, "issue": "lesson start time"})
            for k, e in enumerate(evts):
                counts["events"] += 1
                if set(e) != set(EVENT_FIELDS):
                    problems.append({"tid": tid, "event": e.get("event_id"), "issue": "keys"})
                if e["event_id"] != f"{tid}/d{day:02d}/p{int(e['position']):02d}":
                    problems.append({"event": e["event_id"], "issue": "event_id"})
                if e["lesson_id"] != f"{tid}/d{day:02d}" or e["trajectory_id"] != tid:
                    problems.append({"event": e["event_id"], "issue": "lesson/trajectory id"})
                if Y_OF_STATUS.get(e["outcome_status"], -1) != e["y"]:
                    problems.append({"event": e["event_id"], "issue": "y vs outcome_status"})
                if e["target_subject"] not in e["all_tags"]:
                    problems.append({"event": e["event_id"], "issue": "target not in tags"})
                if list(e["all_tags"]) != sorted(set(e["all_tags"])) or not set(
                    e["all_tags"]
                ) <= set(tr.eligible):
                    problems.append({"event": e["event_id"], "issue": "tags not sorted/eligible"})
                if e["duration_kind"] != "SIMULATED" or not float(e["duration_s"]) > 0:
                    problems.append({"event": e["event_id"], "issue": "duration"})
                t = int(e["t_seconds"])
                if t <= prev_t:
                    problems.append({"event": e["event_id"], "issue": "t_seconds not increasing"})
                prev_t = t
                if k + 1 < len(evts):
                    expected = t + round_half_up(float(e["duration_s"])) + ATTEMPT_GAP_S
                    if int(evts[k + 1]["t_seconds"]) != expected:
                        counts["timing_rule_mismatch"] += 1
                        problems.append(
                            {
                                "event": evts[k + 1]["event_id"],
                                "issue": "timing rule",
                                "got": int(evts[k + 1]["t_seconds"]),
                                "expected": expected,
                            }
                        )
        # seal recomputation
        if tr.seal is None:
            problems.append({"tid": tid, "issue": "trajectory not sealed"})
        else:
            redo = recompute_seal(
                tid, tr.events, tr.events_bytes, tr.meta_bytes, str(tr.seal["seal_version"])
            )
            if redo != tr.seal:
                diff = sorted(k for k in set(redo) | set(tr.seal) if redo.get(k) != tr.seal.get(k))
                problems.append({"tid": tid, "issue": "seal mismatch", "fields": diff})
            else:
                counts["seals_verified"] += 1
        # snapshots
        for day in range(1, tr.n_days + 1):
            prior = tr.prior(day)
            if any(int(e["day"]) >= day for e in prior):
                problems.append({"tid": tid, "day": day, "issue": "future event in prefix"})
            sid = recompute_snapshot_id(tid, day, tr.eligible, prior)
            cid = contract_snapshot_id(tid, day, tr.eligible, prior)
            if sid != cid:
                problems.append({"tid": tid, "day": day, "issue": "own vs contract snapshot id"})
            snapshot_ids[(tid, day)] = sid
            counts["snapshots"] += 1
            for model in MODEL_KEYS:
                recs = [r for _a, r in run.records[model].get(tid, []) if int(r["day"]) == day]
                if not recs:
                    counts[f"missing_record_{model}"] += 1
                    continue
                for rec in recs:
                    counts["records_checked"] += 1
                    if rec["snapshot_id"] != sid:
                        counts["snapshot_id_mismatch"] += 1
                        problems.append(
                            {
                                "tid": tid,
                                "day": day,
                                "model": model,
                                "issue": "snapshot_id",
                                "record": rec["snapshot_id"],
                                "recomputed": sid,
                            }
                        )
                    if rec["trajectory_id"] != tid or list(rec["eligible_subject_ids"]) != list(
                        tr.eligible
                    ):
                        problems.append({"tid": tid, "day": day, "model": model, "issue": "coords"})
        distinct = {snapshot_ids[(tid, d)] for d in range(1, tr.n_days + 1)}
        if len(distinct) != tr.n_days:
            problems.append({"tid": tid, "issue": "snapshot ids not distinct across days"})
        # 3-model identity per (tid, day) on effective records
        for day in range(1, tr.n_days + 1):
            ids = {
                run.effective(m, tid)[day]["snapshot_id"]
                for m in MODEL_KEYS
                if day in run.effective(m, tid)
            }
            if len(ids) == 1:
                counts["days_identical_snapshot_all_present_models"] += 1
            elif len(ids) > 1:
                problems.append({"tid": tid, "day": day, "issue": "models saw different ids"})
        # records for days beyond the trajectory
        for model in MODEL_KEYS:
            for _a, rec in run.records[model].get(tid, []):
                if not 1 <= int(rec["day"]) <= tr.n_days:
                    problems.append(
                        {"tid": tid, "model": model, "issue": "record day out of range"}
                    )
    missing = {k: v for k, v in counts.items() if k.startswith("missing_record_")}
    evidence = {
        "n_trajectories": len(run.trajectories),
        "counts": dict(counts),
        "missing_records_by_model": missing,
        "note": (
            "snapshot ids recomputed from sealed events (days < d, t = (d-1)*86400+32400) twice: "
            "own canonical dict and contracts.HistorySnapshot; identical id => the record's input "
            "was exactly the prefix (no future events)"
        ),
    }
    ok = not problems
    status = "PASS" if ok and not missing else ("INCOMPLETE" if ok else "FAIL")
    return check_result(status, evidence, problems), snapshot_ids


# --------------------------------------------------------------------------------------------
# Check 2 - sampler
# --------------------------------------------------------------------------------------------


def _plan_content(plans: Sequence[Mapping[str, Any]]) -> str:
    return fingerprint(
        [
            {
                "day": p["day"],
                "sampled_subjects": list(p["sampled_subjects"]),
                "slots": [
                    [s["position"], s["target_subject"], s["exercise_id"]] for s in p["slots"]
                ],
            }
            for p in plans
        ]
    )


def check_sampler(
    run: Run, bank_items: Mapping[str, Json], *, rebuild: bool, sampling_config: Path
) -> Check:
    problems: list[Json] = []
    evidence: Json = {}
    sched_path = run.root / "schedule" / "schedule_v1.json"
    fp_path = run.root / "schedule" / "schedule_v1.fingerprint.json"
    if not sched_path.exists():
        return check_result("FAIL", {"error": "schedule_v1.json missing"})
    doc: Json = json.loads(sched_path.read_text("utf-8"))
    stored_fp = json.loads(fp_path.read_text("utf-8")) if fp_path.exists() else {}
    file_fp = fingerprint(doc)
    evidence["schedule_fingerprint_file"] = stored_fp.get("schedule_sha256")
    evidence["schedule_fingerprint_recomputed"] = file_fp
    if stored_fp.get("schedule_sha256") != file_fp:
        problems.append({"issue": "schedule file fingerprint mismatch"})
    traj_fps = doc.get("trajectory_fingerprints", {})
    matched = 0
    for tid, tr in run.trajectories.items():
        plans = doc["trajectories"].get(tid)
        if plans is None:
            problems.append({"tid": tid, "issue": "trajectory missing from schedule"})
            continue
        if fingerprint(plans) != traj_fps.get(tid) or tr.meta.get(
            "schedule_fingerprint"
        ) != fingerprint(plans):
            problems.append({"tid": tid, "issue": "trajectory schedule fingerprint vs meta"})
        for plan in plans:
            day = int(plan["day"])
            evts = tr.by_day.get(day, [])
            if len(evts) != len(plan["slots"]):
                problems.append({"tid": tid, "day": day, "issue": "slot count vs events"})
                continue
            sampled = list(plan["sampled_subjects"])
            if len(set(sampled)) != len(sampled):
                problems.append({"tid": tid, "day": day, "issue": "sampled subjects not distinct"})
            per_subject = Counter(s["target_subject"] for s in plan["slots"])
            if set(per_subject) != set(sampled) or set(per_subject.values()) != {2}:
                problems.append({"tid": tid, "day": day, "issue": "not 2 exercises per subject"})
            for slot, e in zip(plan["slots"], evts, strict=True):
                same = (
                    int(slot["position"]) == int(e["position"])
                    and slot["target_subject"] == e["target_subject"]
                    and slot["exercise_id"] == e["exercise_id"]
                )
                expected_tags = sorted(set(slot["all_tags"]) & set(tr.eligible))
                if not same:
                    problems.append({"event": e["event_id"], "issue": "slot vs event"})
                elif list(e["all_tags"]) != expected_tags:
                    problems.append(
                        {"event": e["event_id"], "issue": "event tags != slot tags & eligible"}
                    )
                else:
                    matched += 1
                item = bank_items.get(e["exercise_id"])
                if item is not None and list(e["all_tags"]) != sorted(
                    item.get("eligible_tags", [])
                ):
                    problems.append(
                        {"event": e["event_id"], "issue": "event tags != bank eligible_tags"}
                    )
    evidence["slots_matching_events"] = matched
    # paired identity across profiles (same replica index)
    by_replica: dict[str, list[str]] = defaultdict(list)
    for tid in doc["trajectories"]:
        by_replica[tid_replica(tid)].append(tid)
    paired: Json = {}
    for rep, tids in sorted(by_replica.items()):
        contents = {t: _plan_content(doc["trajectories"][t]) for t in sorted(tids)}
        paired[rep] = {"trajectories": sorted(tids), "identical": len(set(contents.values())) == 1}
        if len(set(contents.values())) != 1:
            problems.append({"replica": rep, "issue": "paired schedules differ"})
        evts_sig = {
            t: [
                (e["day"], e["position"], e["target_subject"], e["exercise_id"])
                for e in run.trajectories[t].events
            ]
            for t in tids
            if t in run.trajectories
        }
        if len({canonical_json(v) for v in evts_sig.values()}) > 1:
            problems.append({"replica": rep, "issue": "paired event plans differ"})
    evidence["paired_identity"] = paired
    # rebuild with the real sampler: inputs are only the bank, the config, the seed and the tid
    if rebuild:
        try:
            from buildarticle.longitudinal.sampler import (
                ExogenousSubjectSampler,
                load_sampling_config,
            )
            from buildarticle.longitudinal.staple import load_bank

            bank = load_bank(run.bank_dir)
            sampler = ExogenousSubjectSampler(bank, load_sampling_config(sampling_config))
            seed = int(doc["seed"])
            rebuilt: Json = {}
            for tid in sorted(doc["trajectories"]):
                plans = json.loads(canonical_json([asdict(p) for p in sampler.schedule(tid, seed)]))
                rebuilt[tid] = plans
                if plans != doc["trajectories"][tid]:
                    problems.append({"tid": tid, "issue": "real sampler rebuild differs"})
            rebuilt_doc = {
                "version": doc.get("version"),
                "contract": doc.get("contract"),
                "seed": seed,
                "trajectories": rebuilt,
                "trajectory_fingerprints": {t: fingerprint(p) for t, p in rebuilt.items()},
            }
            evidence["rebuild"] = {
                "performed": True,
                "inputs": ["bank", "sampling_config", "seed", "trajectory_id"],
                "rebuilt_schedule_sha256": fingerprint(rebuilt_doc),
                "matches_frozen": fingerprint(rebuilt_doc) == stored_fp.get("schedule_sha256"),
            }
            if fingerprint(rebuilt_doc) != stored_fp.get("schedule_sha256"):
                problems.append({"issue": "rebuilt schedule fingerprint differs"})
        except Exception as exc:  # report, never crash the whole QA
            problems.append(
                {"issue": "sampler rebuild failed", "error": f"{type(exc).__name__}: {exc}"}
            )
    else:
        evidence["rebuild"] = {"performed": False}
    return check_result(status_of(not problems), evidence, problems)


# --------------------------------------------------------------------------------------------
# Check 3 - simulator isolation
# --------------------------------------------------------------------------------------------

_TEXT_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("P_token", re.compile(r"(?<![A-Za-z0-9_])P(?![A-Za-z0-9_])")),
    ("jev", re.compile(r"(?i)jev")),
    ("qwen", re.compile(r"(?i)qwen")),
    ("prediction", re.compile(r"(?i)predict")),
    ("rank", re.compile(r"(?i)\brank")),
    ("probab", re.compile(r"(?i)probab")),
    ("metric", re.compile(r"(?i)\b(metric|brier|log.?loss|auc|concordance|snapshot)")),
    ("risk", re.compile(r"(?i)risk_by_subject|ordered_subject_ids|raw_scores")),
)
_WORD = re.compile(r"\w+")


def scan_for_predictor_info(value: Any, benign_words: set[str]) -> list[Json]:
    """Hits of predictor tokens in keys (always forbidden) and in text (forbidden unless the
    matched word belongs to the exercise content of the request)."""
    hits: list[Json] = []

    def text_hits(text: str, where: str, is_key: bool) -> None:
        for name, pat in _TEXT_PATTERNS:
            for m in pat.finditer(text):
                start = max(text.rfind(" ", 0, m.start()) + 1, 0)
                word_m = _WORD.search(text, start)
                word = word_m.group(0) if word_m else m.group(0)
                benign = (not is_key) and word.casefold() in benign_words
                hits.append(
                    {"pattern": name, "where": where, "word": word, "key": is_key, "benign": benign}
                )

    def walk(v: Any, path: str) -> None:
        if isinstance(v, dict):
            for k, sub in v.items():
                if k == "P" or any(p.search(k) for _n, p in _TEXT_PATTERNS[1:]):
                    hits.append(
                        {"pattern": "key", "where": path, "word": k, "key": True, "benign": False}
                    )
                walk(sub, f"{path}/{k}")
        elif isinstance(v, list):
            for i, sub in enumerate(v):
                walk(sub, f"{path}[{i}]")
        elif isinstance(v, str):
            text_hits(v, path, False)

    walk(value, "")
    return hits


def _birth_time(path: Path) -> float:
    st = path.stat()
    return float(getattr(st, "st_birthtime", st.st_ctime))


def check_simulator_isolation(
    run: Run, bank_items: Mapping[str, Json], snapshot_ids: Mapping[tuple[str, int], str]
) -> Check:
    problems: list[Json] = []
    evidence: Json = {"per_trajectory": {}}
    ledger_rows = read_jsonl(run.root / "ledger" / "usage.jsonl")
    n_requests = 0
    benign_total = 0
    for tid, tr in run.trajectories.items():
        sim_dir = run.root / "simulator" / tid
        files = sorted(sim_dir.glob("*.json")) if sim_dir.exists() else []
        requests = [f for f in files if f.name.endswith("_request.json")]
        n_requests += len(requests)
        for req in requests:
            data = json.loads(req.read_text("utf-8"))
            benign: set[str] = set()
            for item in data.get("expected", []):
                b = bank_items.get(str(item.get("exercise_id")))
                if b is None:
                    continue
                for text in [
                    b.get("prompt", ""),
                    b.get("reference_answer", ""),
                    *b.get("accepted_answers", []),
                ]:
                    benign.update(w.casefold() for w in _WORD.findall(str(text)))
            hits = scan_for_predictor_info(data, benign)
            benign_total += sum(1 for h in hits if h["benign"])
            bad = [h for h in hits if not h["benign"]]
            if bad:
                problems.append({"file": req.relative_to(run.root).as_posix(), "hits": bad[:5]})
        for st in [f for f in files if f.name.startswith("state_")]:
            bad_keys = [
                h
                for h in scan_for_predictor_info(json.loads(st.read_text("utf-8")), set())
                if h["key"]
            ]
            if bad_keys:
                problems.append({"file": st.relative_to(run.root).as_posix(), "hits": bad_keys[:5]})
        # public events carry no private-state keys
        leaked = sorted(
            {k for e in tr.events for k in e if k in PRIVATE_STATE_KEYS or k not in EVENT_FIELDS}
        )
        if leaked:
            problems.append({"tid": tid, "issue": "private keys in public events", "keys": leaked})
        # temporal order: all generation artifacts before the first prediction evidence
        gen_files = [*files]
        if (tr.dir / "seal.json").exists():
            gen_files.append(tr.dir / "seal.json")
        last_gen = max((f.stat().st_mtime for f in gen_files), default=None)
        pred_files = [
            run.root / "predictions" / m / f"{tid}.jsonl"
            for m in MODEL_KEYS
            if (run.root / "predictions" / m / f"{tid}.jsonl").exists()
        ]
        first_pred_file = min((_birth_time(p) for p in pred_files), default=None)
        sids = {s for (t, _d), s in snapshot_ids.items() if t == tid}
        tid_tokens = {tid, *sids, *(s[:16] for s in sids)}
        reserve_times = []
        for row in ledger_rows:
            if row.get("op") != "reserve":
                continue
            parts = set(str(row.get("key", "")).split("/"))
            if parts & tid_tokens:
                reserve_times.append(datetime.fromisoformat(str(row["at_utc"])).timestamp())
        first_reserve = min(reserve_times, default=None)
        firsts = [x for x in (first_pred_file, first_reserve) if x is not None]
        first_pred = min(firsts) if firsts else None
        ordered = last_gen is None or first_pred is None or last_gen < first_pred
        evidence["per_trajectory"][tid] = {
            "n_simulator_files": len(files),
            "n_requests": len(requests),
            "last_generation_artifact_mtime_utc": _iso(last_gen),
            "first_prediction_file_birth_utc": _iso(first_pred_file),
            "first_ledger_reserve_utc": _iso(first_reserve),
            "generation_before_prediction": ordered,
        }
        if not ordered:
            problems.append(
                {"tid": tid, "issue": "generation artifact written after first prediction"}
            )
    evidence["n_requests_scanned"] = n_requests
    evidence["benign_content_hits"] = benign_total
    evidence["request_scan"] = (
        "keys and text of dNN_request.json; text hits whose word occurs in the exercise's own "
        "STAPLE prompt/answers are benign content (e.g. 'probably')"
        if n_requests
        else "NOT_APPLICABLE: no dNN_request.json (in-process mock simulator); state keys scanned"
    )
    return check_result(status_of(not problems), evidence, problems)


def _iso(ts: float | None) -> str | None:
    return None if ts is None else datetime.fromtimestamp(ts, tz=UTC).isoformat()


# --------------------------------------------------------------------------------------------
# Check 4 - correction
# --------------------------------------------------------------------------------------------


def _response_texts(run: Run, tid: str, day: int) -> tuple[dict[int, str], str]:
    sim_dir = run.root / "simulator" / tid
    resp = sim_dir / f"d{day:02d}_response.json"
    corr = sim_dir / f"d{day:02d}_corrections.json"
    if resp.exists():
        data = json.loads(resp.read_text("utf-8"))
        return {int(r["position"]): str(r["response_text"]) for r in data["responses"]}, "response"
    if corr.exists():
        data = json.loads(corr.read_text("utf-8"))
        return {
            i: str(c["response_text"]) for i, c in enumerate(data["corrections"])
        }, "corrections"
    return {}, "none"


def check_correction(run: Run, bank_items: Mapping[str, Json]) -> Check:
    problems: list[Json] = []
    tally: Counter[str] = Counter()
    sources: Counter[str] = Counter()
    if not bank_items:
        return check_result("NOT_APPLICABLE", {"reason": f"no bank at {run.bank_dir}"})
    for tid, tr in run.trajectories.items():
        for day, evts in sorted(tr.by_day.items()):
            texts, source = _response_texts(run, tid, day)
            sources[source] += 1
            corr_path = run.root / "simulator" / tid / f"d{day:02d}_corrections.json"
            corr_rows = (
                json.loads(corr_path.read_text("utf-8"))["corrections"]
                if corr_path.exists()
                else []
            )
            for e in evts:
                pos = int(e["position"])
                if pos not in texts:
                    tally["missing_response_text"] += 1
                    continue
                if (
                    source == "response"
                    and pos < len(corr_rows)
                    and corr_rows[pos]["response_text"] != texts[pos]
                ):
                    problems.append(
                        {"event": e["event_id"], "issue": "corrections text != response text"}
                    )
                item = bank_items.get(e["exercise_id"])
                if item is None:
                    tally["missing_bank_item"] += 1
                    continue
                mine = classify_response(texts[pos], item["accepted_answers"])
                if (
                    classify_response(texts[pos], item["accepted_answers"], TERMINAL_CHARS_NO_COMMA)
                    != mine
                ):
                    tally["comma_rule_sensitive"] += 1
                theirs = str(e["outcome_status"])
                tally[f"{mine}->{theirs}"] += 1
                agree = (
                    (mine == "CORRECT" and theirs == "CORRECT")
                    or (mine == "NOT_ASSESSABLE" and theirs == "NOT_ASSESSABLE")
                    or (mine == "NOT_CORRECT" and theirs in ("INCORRECT", "NOT_ASSESSABLE"))
                )
                if agree:
                    tally["agree"] += 1
                else:
                    problems.append(
                        {
                            "event": e["event_id"],
                            "independent": mine,
                            "event_outcome": theirs,
                            "response_normalized": normalize_answer(texts[pos]),
                        }
                    )
    total = sum(v for k, v in tally.items() if "->" in k)
    evidence = {
        "n_compared": total,
        "n_agree": tally["agree"],
        "transitions": {k: v for k, v in sorted(tally.items()) if "->" in k},
        "missing_response_text": tally["missing_response_text"],
        "missing_bank_item": tally["missing_bank_item"],
        "comma_rule_sensitive_outcomes": tally["comma_rule_sensitive"],
        "response_text_source_days": dict(sources),
        "rule": (
            "NFC; typographic quotes->ASCII; casefold; collapse whitespace; strip terminal "
            ". ! ? … ; : , repeatedly; exact match vs normalized accepted set. NOT_CORRECT "
            "agrees with INCORRECT or with NOT_ASSESSABLE (the implementation's extra "
            "not-assessable classes MALFORMED/NO_CONTENT/NON_LATIN/REFUSAL are not re-derived)"
        ),
    }
    ok = not problems and tally["missing_response_text"] == 0 and tally["missing_bank_item"] == 0
    return check_result(status_of(ok), evidence, problems)


# --------------------------------------------------------------------------------------------
# Check 5 - P numerical verification
# --------------------------------------------------------------------------------------------


def check_p(run: Run, model_path: Path) -> Check:
    if not model_path.exists():
        return check_result("NOT_APPLICABLE", {"reason": f"{model_path} missing"})
    model = json.loads(model_path.read_text("utf-8"))
    if list(model.get("feature_order", [])) != ["alpha", "e_star", "v", "t"]:
        return check_result("FAIL", {"error": "unexpected feature order"})
    problems: list[Json] = []
    max_diff = 0.0
    n = 0
    n_records = 0
    for tid, tr in run.trajectories.items():
        for day, rec in sorted(run.effective("P", tid).items()):
            if not str(rec.get("model_id", "")).startswith("p-global") or rec["status"] != "OK":
                continue
            n_records += 1
            prior = tr.prior(day)
            stored = rec["risk_by_subject"] or {}
            for subject in tr.eligible:
                feats = p_features(prior, subject, lesson_start(day))
                p = p_probability(feats, model)
                diff = abs(p - float(stored.get(subject, math.nan)))
                n += 1
                if not diff <= TOL:
                    problems.append(
                        {
                            "tid": tid,
                            "day": day,
                            "subject": subject,
                            "independent": p,
                            "stored": stored.get(subject),
                            "features": list(feats),
                        }
                    )
                if math.isfinite(diff):
                    max_diff = max(max_diff, diff)
    if n_records == 0:
        return check_result("NOT_APPLICABLE", {"reason": "no OK records of the frozen P model"})
    evidence = {
        "n_records": n_records,
        "n_probabilities_compared": n,
        "max_abs_diff": max_diff,
        "tolerance": TOL,
        "model_sha256": sha256_bytes(model_path.read_bytes()),
        "semantics": (
            "alpha=(errors+m*prior)/(n+m) over TARGET outcomes (y!=None); e*=1-2^(-dt/h), dt from "
            "last exposure start (target or co-tag) to (d-1)*86400+32400, 0 if never exposed; "
            "V=alternations/valid transitions over target outcomes (distinct t), 0 if n<2, "
            "fill if no valid transition; T=mean duration over all exposures, fill if none"
        ),
    }
    return check_result(status_of(not problems), evidence, problems)


# --------------------------------------------------------------------------------------------
# Check 6 - ranking construction
# --------------------------------------------------------------------------------------------


def check_rankings(run: Run) -> Check:
    problems: list[Json] = []
    counts: Counter[str] = Counter()
    for model in MODEL_KEYS:
        for tid, rows in run.records[model].items():
            elig = set(run.trajectories[tid].eligible)
            for _a, rec in rows:
                if rec["status"] != "OK":
                    if rec["ordered_subject_ids"]:
                        problems.append(
                            {
                                "model": model,
                                "tid": tid,
                                "day": rec["day"],
                                "issue": "failed record has ranking",
                            }
                        )
                    continue
                counts[model] += 1
                raw = rec.get("raw_scores") or {}
                expected = order_ids(raw)
                if list(rec["ordered_subject_ids"]) != expected or set(expected) != elig:
                    problems.append(
                        {
                            "model": model,
                            "tid": tid,
                            "day": rec["day"],
                            "issue": "order != sort(-raw, id)",
                        }
                    )
                if rec["score_semantics"] == "PROBABILITY":
                    risk = rec.get("risk_by_subject") or {}
                    if order_ids(risk) != list(rec["ordered_subject_ids"]):
                        problems.append(
                            {
                                "model": model,
                                "tid": tid,
                                "day": rec["day"],
                                "issue": "order != sort(-risk, id)",
                            }
                        )
                elif rec.get("risk_by_subject") is not None:
                    problems.append(
                        {
                            "model": model,
                            "tid": tid,
                            "day": rec["day"],
                            "issue": "risk on non-probability",
                        }
                    )
    return check_result(status_of(not problems), {"ok_records_checked": dict(counts)}, problems)


# --------------------------------------------------------------------------------------------
# Check 7 - associations
# --------------------------------------------------------------------------------------------

ASSOC_FIELDS = (
    "trajectory_id",
    "profile_id",
    "day",
    "lesson_id",
    "event_id",
    "exercise_id",
    "subject_id",
    "y",
    "model_key",
    "snapshot_id",
    "prediction_status",
    "risk",
    "raw_score",
    "rank_position",
    "n_ranked",
)


def expected_associations(run: Run) -> list[Json]:
    out: list[Json] = []
    for tid, tr in run.trajectories.items():
        eff = {m: run.effective(m, tid) for m in MODEL_KEYS}
        for day, evts in sorted(tr.by_day.items()):
            for model in MODEL_KEYS:
                rec = eff[model].get(day)
                if rec is None:
                    continue
                ok = rec["status"] == "OK"
                ranks = {s: i + 1 for i, s in enumerate(rec["ordered_subject_ids"])} if ok else {}
                for e in evts:
                    s = e["target_subject"]
                    risk_map = rec.get("risk_by_subject") if ok else None
                    raw_map = rec.get("raw_scores") if ok else None
                    out.append(
                        {
                            "trajectory_id": tid,
                            "profile_id": tr.profile,
                            "day": day,
                            "lesson_id": e["lesson_id"],
                            "event_id": e["event_id"],
                            "exercise_id": e["exercise_id"],
                            "subject_id": s,
                            "y": e["y"],
                            "model_key": model,
                            "snapshot_id": rec["snapshot_id"],
                            "prediction_status": rec["status"],
                            "risk": None if risk_map is None else risk_map.get(s),
                            "raw_score": None if raw_map is None else raw_map.get(s),
                            "rank_position": ranks.get(s),
                            "n_ranked": len(rec["ordered_subject_ids"]),
                        }
                    )
    return out


def check_associations(run: Run) -> tuple[Check, list[Json] | None]:
    path = run.root / "evaluation" / "associations.jsonl"
    if not path.exists():
        return check_result(
            "NOT_AVAILABLE", {"reason": "evaluation/associations.jsonl missing"}
        ), None
    stored = read_jsonl(path)
    mine = expected_associations(run)
    problems: list[Json] = []

    def key(a: Mapping[str, Any]) -> tuple[str, str]:
        return str(a["model_key"]), str(a["event_id"])

    stored_by = {key(a): a for a in stored}
    mine_by = {key(a): a for a in mine}
    if len(stored_by) != len(stored):
        problems.append(
            {"issue": "duplicate (model, event) associations", "n": len(stored) - len(stored_by)}
        )
    missing = sorted(set(mine_by) - set(stored_by))
    extra = sorted(set(stored_by) - set(mine_by))
    for k in missing[:MAX_EXAMPLES]:
        problems.append({"issue": "missing association", "key": list(k)})
    for k in extra[:MAX_EXAMPLES]:
        problems.append({"issue": "unexpected association", "key": list(k)})
    field_mismatch: Counter[str] = Counter()
    for k in sorted(set(mine_by) & set(stored_by)):
        a, b = mine_by[k], stored_by[k]
        for f in ASSOC_FIELDS:
            va, vb = a.get(f), b.get(f)
            same = close(va, vb) if isinstance(va, float) or isinstance(vb, float) else va == vb
            if not same:
                field_mismatch[f] += 1
                if field_mismatch[f] <= 3:
                    problems.append({"key": list(k), "field": f, "independent": va, "stored": vb})
    # shared prediction for the two exercises of a subject-day; sampled subjects only
    sched = run.root / "schedule" / "schedule_v1.json"
    sampled: dict[tuple[str, int], set[str]] = {}
    if sched.exists():
        doc = json.loads(sched.read_text("utf-8"))
        for tid, plans in doc["trajectories"].items():
            for p in plans:
                sampled[(tid, int(p["day"]))] = set(p["sampled_subjects"])
    groups: dict[tuple[str, str, int, str], list[Json]] = defaultdict(list)
    unsampled = 0
    for a in stored:
        groups[(a["model_key"], a["trajectory_id"], int(a["day"]), a["subject_id"])].append(a)
        if sampled and a["subject_id"] not in sampled.get(
            (a["trajectory_id"], int(a["day"])), set()
        ):
            unsampled += 1
    not_shared = 0
    not_two = 0
    for g in groups.values():
        sig = {
            canonical_json([a["snapshot_id"], a["risk"], a["raw_score"], a["rank_position"]])
            for a in g
        }
        not_shared += int(len(sig) != 1)
        not_two += int(len(g) != 2)
    if unsampled:
        problems.append({"issue": "associations for unsampled subjects", "n": unsampled})
    if not_shared:
        problems.append(
            {"issue": "subject-day exercises with different predictions", "n": not_shared}
        )
    if not_two:
        problems.append({"issue": "subject-day groups without exactly 2 exercises", "n": not_two})
    evidence = {
        "n_stored": len(stored),
        "n_independent": len(mine),
        "n_missing": len(missing),
        "n_extra": len(extra),
        "field_mismatches": dict(field_mismatch),
        "n_subject_day_groups": len(groups),
        "groups_not_sharing_prediction": not_shared,
        "groups_not_two_exercises": not_two,
        "associations_unsampled_subject": unsampled,
    }
    return check_result(status_of(not problems), evidence, problems), stored


# --------------------------------------------------------------------------------------------
# Check 8 - metrics
# --------------------------------------------------------------------------------------------


def compute_metrics(
    assoc: Sequence[Mapping[str, Any]], semantics: Mapping[str, str], profiles: Sequence[str]
) -> dict[tuple[str, str], Json]:
    """FULL_INTENDED, time=all, per model x profile and ALL, from associations only."""
    out: dict[tuple[str, str], Json] = {}
    for model in MODEL_KEYS:
        for prof in [*profiles, "ALL"]:
            rows = [
                a
                for a in assoc
                if a["model_key"] == model and (prof == "ALL" or a["profile_id"] == prof)
            ]
            if not rows:
                continue
            scored = [a for a in rows if a["prediction_status"] == "OK" and a["y"] is not None]
            res: Json = {"n_intended": len(rows), "n_scored": len(scored)}
            if semantics.get(model) == "PROBABILITY" and scored:
                res["micro_log_loss"] = math.fsum(
                    log_loss_term(float(a["risk"]), int(a["y"])) for a in scored
                ) / len(scored)
                res["brier"] = math.fsum(
                    (float(a["risk"]) - int(a["y"])) ** 2 for a in scored
                ) / len(scored)
            # pooled pairwise concordance over (trajectory, day)
            by_day: dict[tuple[str, int], list[Mapping[str, Any]]] = defaultdict(list)
            for a in scored:
                by_day[(str(a["trajectory_id"]), int(a["day"]))].append(a)
            credit_total = 0.0
            pairs_total = 0
            for day_rows in by_day.values():
                ys: dict[str, list[int]] = defaultdict(list)
                ranks: dict[str, int] = {}
                for a in day_rows:
                    ys[str(a["subject_id"])].append(int(a["y"]))
                    ranks[str(a["subject_id"])] = int(a["rank_position"])
                rates = {s: sum(v) / len(v) for s, v in ys.items()}
                c, p = concordance_day(rates, ranks)
                credit_total += c
                pairs_total += p
            res["concordance_credit"] = credit_total
            res["concordance_pairs"] = pairs_total
            res["concordance_pooled"] = credit_total / pairs_total if pairs_total else None
            # per-trajectory exercise-level AUC from -rank_position
            aucs: dict[str, float | None] = {}
            for tid in sorted({str(a["trajectory_id"]) for a in scored}):
                t_rows = [a for a in scored if a["trajectory_id"] == tid]
                aucs[tid] = auc_pairwise(
                    [-float(a["rank_position"]) for a in t_rows], [int(a["y"]) for a in t_rows]
                )
            res["auc_by_trajectory"] = aucs
            defined = [v for v in aucs.values() if v is not None]
            res["auc"] = sum(defined) / len(defined) if defined else None
            out[(model, prof)] = res
    return out


def check_metrics(run: Run, assoc: Sequence[Mapping[str, Any]] | None) -> Check:
    path = run.root / "evaluation" / "metrics.json"
    if assoc is None or not path.exists():
        return check_result(
            "NOT_AVAILABLE", {"reason": "associations.jsonl or metrics.json missing"}
        )
    metrics = json.loads(path.read_text("utf-8"))
    semantics: dict[str, str] = {}
    for model in MODEL_KEYS:
        for rows in run.records[model].values():
            for _a, rec in rows:
                if rec["status"] == "OK":
                    semantics.setdefault(model, str(rec["score_semantics"]))
    profiles = sorted({tr.profile for tr in run.trajectories.values()})
    # rebuild observations from records + events (not from the stored associations)
    mine = compute_metrics(expected_associations(run), semantics, profiles)
    cells = {
        (c["model"], c["profile"]): c
        for c in metrics.get("cells", [])
        if c.get("view") == "FULL_INTENDED" and c.get("time") == "all" and c.get("subject") is None
    }
    comparisons: list[Json] = []
    problems: list[Json] = []

    def compare(model: str, prof: str, name: str, ours: Any, theirs: Any) -> None:
        if isinstance(ours, float) or isinstance(theirs, float):
            ok = close(
                None if ours is None else float(ours), None if theirs is None else float(theirs)
            )
            diff = (
                abs(float(ours) - float(theirs))
                if ours is not None and theirs is not None
                else None
            )
        else:
            ok = ours == theirs
            diff = None
        row = {
            "model": model,
            "profile": prof,
            "metric": name,
            "independent": ours,
            "stored": theirs,
            "abs_diff": diff,
            "match": ok,
        }
        comparisons.append(row)
        if not ok:
            problems.append(row)

    for (model_name, prof), res in sorted(mine.items()):
        mk = str(model_name)
        cell = cells.get((mk, prof))
        if cell is None:
            problems.append({"model": mk, "profile": prof, "issue": "no FULL_INTENDED cell"})
            continue
        cov = cell.get("coverage") or {}
        compare(mk, prof, "n_intended", res["n_intended"], cov.get("n_intended"))
        compare(mk, prof, "n_scored", res["n_scored"], cov.get("n_scored"))
        prob = cell.get("probabilistic") or {}
        if "micro_log_loss" in res:
            compare(mk, prof, "micro_log_loss", res["micro_log_loss"], prob.get("micro_log_loss"))
            compare(mk, prof, "brier", res["brier"], prob.get("brier"))
        rk = cell.get("ranking") or {}
        compare(
            mk,
            prof,
            "concordance_pooled",
            res["concordance_pooled"],
            rk.get("concordance_pooled"),
        )
        compare(
            mk,
            prof,
            "concordance_credit",
            res["concordance_credit"],
            rk.get("concordance_credit"),
        )
        compare(
            mk, prof, "concordance_pairs", res["concordance_pairs"], rk.get("concordance_pairs")
        )
        compare(mk, prof, "auc", res["auc"], rk.get("auc"))
        stored_by_t = rk.get("auc_by_trajectory") or {}
        for tid, val in res["auc_by_trajectory"].items():
            compare(mk, prof, f"auc[{tid}]", val, (stored_by_t.get(tid) or {}).get("auc"))
    max_diff = max((r["abs_diff"] for r in comparisons if r["abs_diff"] is not None), default=0.0)
    evidence = {
        "view": "FULL_INTENDED, time=all, subject=None",
        "n_comparisons": len(comparisons),
        "n_match": sum(1 for r in comparisons if r["match"]),
        "max_abs_diff": max_diff,
        "tolerance": TOL,
        "comparisons": comparisons,
    }
    return check_result(status_of(not problems), evidence, problems)


# --------------------------------------------------------------------------------------------
# Check 9 - cost ledger
# --------------------------------------------------------------------------------------------


def record_cost(usage: Mapping[str, Any]) -> float | None:
    obs = usage.get("cost_usd_observed")
    if obs is not None:
        return float(obs)
    est = usage.get("cost_usd_estimated")
    return None if est is None else float(est)


def replay_ledger(rows: Sequence[Mapping[str, Any]]) -> Json:
    """Settled spend, outstanding reservations and cap compliance at every operation."""
    caps: dict[str, float] = {}
    global_cap = math.inf
    outstanding: dict[str, tuple[str, float]] = {}
    spent: dict[str, float] = defaultdict(float)
    settles: Counter[str] = Counter()
    ops: Counter[str] = Counter()
    usage_only: Counter[str] = Counter()
    violations: list[Json] = []
    max_committed: dict[str, float] = defaultdict(float)
    for row in sorted(rows, key=lambda r: int(r.get("seq", 0))):
        op = str(row.get("op"))
        ops[op] += 1
        if op == "open":
            caps = {k: float(v) for k, v in dict(row.get("caps_usd", {})).items()}
            global_cap = float(row.get("global_cap_usd", math.inf))
            continue
        key = str(row.get("key", ""))
        comp = str(row.get("component", ""))
        if op == "reserve":
            outstanding[key] = (comp, float(row["usd"]))
        elif op == "settle":
            outstanding.pop(key, None)
            spent[comp] += float(row.get("charge_usd", 0.0))
            settles[comp] += 1
        elif op == "release":
            outstanding.pop(key, None)
        elif op == "usage":
            usage_only[comp] += 1
            continue
        committed: dict[str, float] = defaultdict(float, spent)
        for c, usd in outstanding.values():
            committed[c] += usd
        for c, v in committed.items():
            max_committed[c] = max(max_committed[c], v)
            if c in caps and v > caps[c] + 1e-12:
                violations.append(
                    {"seq": row.get("seq"), "component": c, "committed": v, "cap": caps[c]}
                )
        if sum(committed.values()) > global_cap + 1e-12:
            violations.append({"seq": row.get("seq"), "global_committed": sum(committed.values())})
    return {
        "caps": caps,
        "global_cap": global_cap,
        "spent": dict(spent),
        "outstanding": {k: v for k, v in outstanding.items()},
        "settles": dict(settles),
        "ops": dict(ops),
        "usage_only": dict(usage_only),
        "violations": violations,
        "max_committed": dict(max_committed),
    }


def check_costs(run: Run) -> Check:
    rows = read_jsonl(run.root / "ledger" / "usage.jsonl")
    budget_path = run.root / "ledger" / "budget.json"
    if not rows:
        return check_result("NOT_AVAILABLE", {"reason": "ledger/usage.jsonl missing"})
    led = replay_ledger(rows)
    problems: list[Json] = list(led["violations"])
    budget = json.loads(budget_path.read_text("utf-8")) if budget_path.exists() else None
    per_component: Json = {}
    outstanding_by: dict[str, float] = defaultdict(float)
    for comp, usd in led["outstanding"].values():
        outstanding_by[comp] += usd
    record_costs: dict[str, float] = defaultdict(float)
    record_calls: Counter[str] = Counter()
    missing_usage: Counter[str] = Counter()
    for model in MODEL_KEYS:
        for recs in run.records[model].values():
            for _a, rec in recs:
                usage = rec.get("usage") or {}
                comp = str(usage.get("component", model))
                cost = record_cost(usage)
                calls = int(usage.get("requests") or 0)
                record_calls[comp] += calls
                if cost is None:
                    if calls > 0:
                        missing_usage[comp] += 1
                else:
                    record_costs[comp] += cost
    components = sorted(set(led["spent"]) | set(record_costs) | set(led["caps"]))
    for comp in components:
        entry: Json = {
            "ledger_settled_usd": led["spent"].get(comp, 0.0),
            "ledger_outstanding_usd": outstanding_by.get(comp, 0.0),
            "ledger_settles": led["settles"].get(comp, 0),
            "ledger_usage_only_ops": led["usage_only"].get(comp, 0),
            "records_cost_usd": record_costs.get(comp, 0.0),
            "records_external_calls": record_calls.get(comp, 0),
            "records_cost_unknown_with_calls": missing_usage.get(comp, 0),
            "cap_usd": led["caps"].get(comp),
            "max_committed_usd": led["max_committed"].get(comp, 0.0),
        }
        if budget is not None:
            b = budget.get("components", {}).get(comp, {})
            entry["budget_spent_usd"] = b.get("spent_usd")
            entry["budget_outstanding_usd"] = b.get("outstanding_usd")
            entry["budget_overrun_usd"] = b.get("overrun_usd")
            if b and not close(float(b.get("spent_usd", 0.0)), entry["ledger_settled_usd"], 1e-9):
                problems.append(
                    {
                        "component": comp,
                        "issue": "budget spent != ledger settled",
                        "budget": b.get("spent_usd"),
                        "ledger": entry["ledger_settled_usd"],
                    }
                )
            if b and not close(
                float(b.get("outstanding_usd", 0.0)), entry["ledger_outstanding_usd"], 1e-9
            ):
                problems.append({"component": comp, "issue": "budget outstanding != ledger"})
            if b and float(b.get("overrun_usd", 0.0)) > 0:
                problems.append(
                    {"component": comp, "issue": "overrun", "usd": b.get("overrun_usd")}
                )
        if comp in ("JEV", "QWEN"):
            if not close(entry["records_cost_usd"], entry["ledger_settled_usd"], 1e-9):
                problems.append(
                    {
                        "component": comp,
                        "issue": "record costs != ledger settled",
                        "records": entry["records_cost_usd"],
                        "ledger": entry["ledger_settled_usd"],
                    }
                )
            if entry["ledger_settles"] != entry["records_external_calls"]:
                problems.append(
                    {
                        "component": comp,
                        "issue": "settles != external calls in records",
                        "settles": entry["ledger_settles"],
                        "calls": entry["records_external_calls"],
                    }
                )
        per_component[comp] = entry
    if led["outstanding"]:
        problems.append(
            {
                "issue": "outstanding reservations (run in progress or orphaned)",
                "keys": sorted(led["outstanding"])[:5],
            }
        )
    evidence = {
        "ledger_ops": led["ops"],
        "global_cap_usd": led["global_cap"],
        "global_settled_usd": sum(led["spent"].values()),
        "cap_violations": len(led["violations"]),
        "per_component": per_component,
        "records_missing_usage_cost": dict(missing_usage),
    }
    return check_result(status_of(not problems), evidence, problems)


# --------------------------------------------------------------------------------------------
# Check 10 - coverage
# --------------------------------------------------------------------------------------------


def check_coverage(run: Run) -> Check:
    per_model: Json = {}
    total_days = sum(tr.n_days for tr in run.trajectories.values())
    for model in MODEL_KEYS:
        status_days: Counter[str] = Counter()
        attempts = 0
        for tid in run.trajectories:
            attempts += len(run.records[model].get(tid, []))
            eff = run.effective(model, tid)
            for d in range(1, run.trajectories[tid].n_days + 1):
                status_days[str(eff[d]["status"]) if d in eff else "MISSING"] += 1
        ok = status_days.get("OK", 0)
        per_model[model] = {
            "model_days": total_days,
            "ok": ok,
            "failed_or_missing": total_days - ok,
            "status_days": dict(status_days),
            "attempt_records": attempts,
            "ok_fraction": ok / total_days if total_days else None,
            "meets_C3_95pct": bool(total_days) and ok / total_days >= 0.95,
        }
    events = [e for tr in run.trajectories.values() for e in tr.events]
    assessable = sum(1 for e in events if e["y"] is not None)
    by_profile: Json = {}
    for tr in run.trajectories.values():
        ys = [int(e["y"]) for e in tr.events if e["y"] is not None]
        by_profile[tr.tid] = {
            "n_events": len(tr.events),
            "assessable": len(ys),
            "error_prevalence": sum(ys) / len(ys) if ys else None,
            "days": len(tr.by_day),
        }
    evidence = {
        "per_model": per_model,
        "n_events": len(events),
        "n_assessable": assessable,
        "assessable_fraction": assessable / len(events) if events else None,
        "meets_C2_95pct_assessable": bool(events) and assessable / len(events) >= 0.95,
        "per_trajectory": by_profile,
    }
    complete = all(v["status_days"].get("MISSING", 0) == 0 for v in per_model.values())
    return check_result("PASS" if complete else "INCOMPLETE", evidence)


# --------------------------------------------------------------------------------------------
# Driver
# --------------------------------------------------------------------------------------------


def run_qa(
    run_dir: Path,
    *,
    bank_dir: Path | None = None,
    p_model: Path = DEFAULT_P_MODEL,
    sampling_config: Path = DEFAULT_SAMPLING,
    rebuild_schedule: bool = True,
) -> Json:
    run = Run(run_dir, bank_dir)
    all_ids = {e["exercise_id"] for tr in run.trajectories.values() for e in tr.events}
    bank_items = run.load_bank_items(all_ids)
    checks: Json = {}
    c1, snapshot_ids = check_shared_history(run)
    checks["1_shared_history"] = c1
    checks["2_sampler"] = check_sampler(
        run, bank_items, rebuild=rebuild_schedule, sampling_config=sampling_config
    )
    checks["3_simulator_isolation"] = check_simulator_isolation(run, bank_items, snapshot_ids)
    checks["4_correction"] = check_correction(run, bank_items)
    checks["5_p_numerical"] = check_p(run, p_model)
    checks["6_ranking_construction"] = check_rankings(run)
    c7, stored_assoc = check_associations(run)
    checks["7_associations"] = c7
    checks["8_metrics"] = check_metrics(run, stored_assoc)
    checks["9_cost_ledger"] = check_costs(run)
    checks["10_coverage"] = check_coverage(run)
    statuses = Counter(c["status"] for c in checks.values())
    overall = (
        "FAIL"
        if statuses.get("FAIL")
        else "INCOMPLETE"
        if statuses.get("INCOMPLETE") or statuses.get("NOT_AVAILABLE")
        else "PASS"
    )
    return {
        "qa_version": QA_VERSION,
        "contract": CONTRACT_VERSION,
        "run_dir": run_dir.as_posix(),
        "bank_dir": run.bank_dir.as_posix(),
        "generated_utc": datetime.now(tz=UTC).isoformat(),
        "independence": (
            "only buildarticle.longitudinal.contracts imported for computation; the real "
            "sampler + bank loader are called only inside check 2 (sampler invariance)"
        ),
        "overall": overall,
        "status_counts": dict(statuses),
        "checks": checks,
    }


def markdown_summary(report: Mapping[str, Any]) -> str:
    lines = [
        f"# Independent QA (W9) - `{report['run_dir']}`",
        "",
        f"QA version `{report['qa_version']}` - generated {report['generated_utc']}",
        "",
        f"**Overall: {report['overall']}**  ({report['status_counts']})",
        "",
        "| Check | Status | Discrepancies | Key evidence |",
        "|---|---|---|---|",
    ]
    for name, c in report["checks"].items():
        ev = c["evidence"]
        key: str
        if name.startswith("1_"):
            cnt = ev["counts"]
            key = (
                f"snapshots {cnt.get('snapshots')}, records {cnt.get('records_checked')}, "
                f"seals {cnt.get('seals_verified')}"
            )
        elif name.startswith("4_"):
            key = f"agree {ev.get('n_agree')}/{ev.get('n_compared')}"
        elif name.startswith("5_") or name.startswith("8_"):
            key = f"max abs diff {ev.get('max_abs_diff')}"
        elif name.startswith("7_"):
            key = f"stored {ev.get('n_stored')} vs independent {ev.get('n_independent')}"
        elif name.startswith("9_"):
            key = (
                f"cap violations {ev.get('cap_violations')}, "
                f"settled USD {ev.get('global_settled_usd')}"
            )
        elif name.startswith("10_"):
            key = "OK days " + ", ".join(
                f"{m} {v['ok']}/{v['model_days']}" for m, v in ev.get("per_model", {}).items()
            )
        else:
            key = ev.get("reason", "") if isinstance(ev.get("reason"), str) else ""
        lines.append(f"| {name} | {c['status']} | {c['n_discrepancies']} | {key} |")
    lines += ["", "## Discrepancies (first examples)", ""]
    for name, c in report["checks"].items():
        if c["discrepancies"]:
            lines.append(f"### {name}")
            for d in c["discrepancies"][:6]:
                lines.append(f"- `{json.dumps(d, ensure_ascii=False)[:400]}`")
            lines.append("")
    return "\n".join(lines) + "\n"


def main(argv: Sequence[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0] if __doc__ else None)
    ap.add_argument("--run-dir", required=True, type=Path)
    ap.add_argument("--out", type=Path, default=None)
    ap.add_argument("--bank-dir", type=Path, default=None)
    ap.add_argument("--p-model", type=Path, default=DEFAULT_P_MODEL)
    ap.add_argument("--sampling-config", type=Path, default=DEFAULT_SAMPLING)
    ap.add_argument("--no-schedule-rebuild", action="store_true")
    args = ap.parse_args(argv)
    out: Path = args.out or args.run_dir / "qa" / "independent_qa.json"
    report = run_qa(
        args.run_dir,
        bank_dir=args.bank_dir,
        p_model=args.p_model,
        sampling_config=args.sampling_config,
        rebuild_schedule=not args.no_schedule_rebuild,
    )
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, indent=1, sort_keys=True, ensure_ascii=False) + "\n", "utf-8")
    out.with_suffix(".md").write_text(markdown_summary(report), "utf-8")
    summary = {k: v["status"] for k, v in report["checks"].items()}
    sys.stdout.write(json.dumps({"overall": report["overall"], "checks": summary}, indent=1) + "\n")
    return 0 if report["overall"] != "FAIL" else 1


if __name__ == "__main__":
    os.environ.setdefault("PYTHONIOENCODING", "utf-8")
    raise SystemExit(main())
