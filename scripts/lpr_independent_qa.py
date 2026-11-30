"""LP-R independent verification workstream (WQA).

    .venv\\Scripts\\python.exe scripts\\lpr_independent_qa.py pre-freeze [--out DIR]
    .venv\\Scripts\\python.exe scripts\\lpr_independent_qa.py post-lp2 --run-dir DIR   (stub)

Every check recomputes its expected values with formulas written in THIS file. Repository
code is imported only to load data, build contract objects and obtain the objects under test
(simulator, adapters, metrics, ledger); it is never used to compute an expected value.

Each check returns PASS / FAIL / NOT_VERIFIABLE with the evidence that supports the verdict.
Outputs go to ``runs/longitudinal-pilot-v2/qa/pre_freeze/`` (``qa_report.json`` and
``qa_report.md``). The LP1 run and ``data/`` are opened read-only; a tree hash of the LP1 run is
taken before and after the checks and reported.
"""

from __future__ import annotations

import argparse
import ast
import hashlib
import inspect
import json
import math
import multiprocessing as mp
import random
import re
import subprocess
import sys
import tempfile
import time
import traceback
from collections import defaultdict
from collections.abc import Callable, Mapping, Sequence
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
LP1_RUN = ROOT / "runs" / "longitudinal-pilot-v1"
V2_RUN = ROOT / "runs" / "longitudinal-pilot-v2"
OUT_PRE = V2_RUN / "qa" / "pre_freeze"
PROFILES_V2 = ROOT / "configs" / "longitudinal" / "profiles_v2.json"
SCHEMA = "lpr-independent-qa-v1"

PASS, FAIL, NV = "PASS", "FAIL", "NOT_VERIFIABLE"

EXP_BUNDLE_SHA = "50ea97925e7367e44bc261c2e26ead18506f798c550075f29c22d7166895772e"
EXP_FREEZE_SHA = "62ff7dd2ac7e02d332efdf693469ed5cfa95e5eba2a3a6cae0d182ac88ec9554"
EXP_P_MODEL_SHA = "9ed355c359c9f63c6ef9fd23ca3b195529f78ae10de50cd083ec87a29852cd19"
EXP_P_MANIFEST_SHA = "908d6c1f66e140d5b41ca9d4a859830210532fab01df903402b5f6c2e66ccef8"
EXP_CONCORDANCE = {"P": 0.6301546392, "JEV": 0.6005154639, "QWEN": 0.5141752577}
EXP_PAIRS = {"ALL": 388, "A": 179, "D": 209}
PRIOR_P = 110244 / 1291189
B2_K = 5.0
B3_M = 10.0
AGENDA_SEED = 20261201
SECONDS_PER_DAY = 86_400
LESSON_OFFSET_S = 9 * 3_600

# ============================================================================================
# Independent helper formulas (unit-tested in tests/longitudinal/test_lpr_independent_qa.py)
# ============================================================================================


def canon(value: object) -> str:
    """Sorted-key compact JSON (the repository identity convention, rewritten here)."""
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def fp(value: object) -> str:
    return hashlib.sha256(canon(value).encode("utf-8")).hexdigest()


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def day_start(elapsed_day: int) -> int:
    return (elapsed_day - 1) * SECONDS_PER_DAY + LESSON_OFFSET_S


def tie_aware_concordance(
    outcomes: Mapping[str, Sequence[int | None]], scores: Mapping[str, float]
) -> tuple[float, int, int, int]:
    """(credit, comparable pairs, predicted ties, observed ties) of one subject-day.

    Subject rate = mean of assessable outcomes; subjects without one are dropped. Pairs with
    equal observed rates are skipped; equal scores earn 0.5; risk-oriented scores.
    """
    rates = {}
    for s, ys in outcomes.items():
        obs = [y for y in ys if y is not None]
        if obs:
            rates[s] = sum(obs) / len(obs)
    names = list(rates)
    credit, pairs, pties, oties = 0.0, 0, 0, 0
    for i in range(len(names)):
        for j in range(i + 1, len(names)):
            a, b = names[i], names[j]
            if rates[a] == rates[b]:
                oties += 1
                continue
            pairs += 1
            hi, lo = (a, b) if rates[a] > rates[b] else (b, a)
            if scores[hi] == scores[lo]:
                credit += 0.5
                pties += 1
            elif scores[hi] > scores[lo]:
                credit += 1.0
    return credit, pairs, pties, oties


def id_tiebreak_concordance(
    outcomes: Mapping[str, Sequence[int | None]], scores: Mapping[str, float]
) -> float:
    """LP1-style credit: strict ranking with ties broken by ascending subject id (H1)."""
    order = sorted(scores, key=lambda s: (-scores[s], s))
    strict = {s: -float(i) for i, s in enumerate(order)}
    return tie_aware_concordance(outcomes, strict)[0]


def laplace_prevalence(errors: int, n: int) -> float:
    return (errors + 1) / (n + 2)


def shrunk_rate(errors: int, n: int, strength: float, center: float) -> float:
    return (errors + strength * center) / (n + strength)


def my_baselines(
    events: Sequence[tuple[str, int | None]], subjects: Sequence[str]
) -> dict[str, dict[str, float]]:
    """B0-B3 from (target_subject, y) of a strictly prior prefix (co-tags never passed in)."""
    n = e = 0
    per: dict[str, list[int]] = {s: [0, 0] for s in subjects}
    for target, y in events:
        if y is None:
            continue
        n += 1
        e += y
        per.setdefault(target, [0, 0])
        per[target][0] += 1
        per[target][1] += y
    prev = laplace_prevalence(e, n)
    return {
        "null": dict.fromkeys(subjects, 0.0),
        "prevalence": dict.fromkeys(subjects, prev),
        "frequency": {s: shrunk_rate(per[s][1], per[s][0], B2_K, prev) for s in subjects},
        "alpha": {s: shrunk_rate(per[s][1], per[s][0], B3_M, PRIOR_P) for s in subjects},
    }


def gap_bin(gap: int | None) -> str:
    if gap is None:
        return "first"
    if gap < 1:
        raise ValueError("gap must be >= 1")
    return "1" if gap == 1 else "2-3" if gap <= 3 else "4-7" if gap <= 7 else "8+"


def calendar_members(events: Sequence[tuple[str, int]], anchor_day: int, n_days: int) -> list[str]:
    """Event ids whose elapsed day lies in [anchor_day - n_days, anchor_day - 1]."""
    return [eid for eid, d in events if anchor_day - n_days <= d <= anchor_day - 1]


def lesson_members(events: Sequence[tuple[str, int]], anchor_lesson: int, n: int) -> list[str]:
    """Event ids of the last ``n`` lessons strictly before ``anchor_lesson``."""
    return [eid for eid, li in events if anchor_lesson - n <= li <= anchor_lesson - 1]


def recall_value(floor: float, mastery: float, half_life: float, gap_days: float) -> float:
    r = 1.0 if gap_days <= 0 else 2.0 ** (-gap_days / half_life)
    return floor + (mastery - floor) * r


def e_star_value(delta_days: float | None, h: float) -> float:
    return 0.0 if delta_days is None else 1.0 - 2.0 ** (-delta_days / h)


def log_loss_value(p: float, y: int, eps: float = 1e-6) -> float:
    q = min(1 - eps, max(eps, p))
    return -math.log(q) if y == 1 else -math.log(1 - q)


def expected_subject_update(
    subj: Mapping[str, float],
    params: Mapping[str, Any],
    t_day: int,
    outcomes: Sequence[str],
    feedback: bool = True,
) -> dict[str, float]:
    """Documented ``lp-simulator-state-v1`` update of ONE subject (target weight 1)."""
    lr, rt = params["learning"], params["retention"]
    m, b, h, last = subj["mastery"], subj["floor"], subj["half_life_days"], subj["last_day"]
    r_pre = 1.0 if t_day - last <= 0 else 2.0 ** (-(t_day - last) / h)
    r = b + (m - b) * r_pre
    correct = errors = 0
    for i, out in enumerate(outcomes):
        r_now = r_pre if i == 0 else 1.0
        if out == "CORRECT":
            correct += 1
            r += lr["gain_correct"] * (1 - r)
            share = rt["massed_growth_share"]
            growth = 1 + (rt["stability_growth_on_success"] - 1) * (
                share + (1 - share) * (1 - r_now)
            )
            h = min(rt["max_half_life_days"], h * growth)
            b += lr["consolidation_rate"] * (r - b)
        elif out == "INCORRECT":
            errors += 1
            g = lr["gain_error_with_feedback"] if feedback else lr["gain_error_without_feedback"]
            r += g * (1 - r)
            h = max(rt["min_half_life_days"], h * rt["lapse_factor_on_error"])
        else:
            r += lr["gain_not_assessable"] * (1 - r)
    r = min(max(r, 0.0), 1.0)
    b = min(b, r)
    return {
        "mastery": r,
        "floor": b,
        "half_life_days": h,
        "last_day": t_day,
        "attempts": subj["attempts"] + len(outcomes),
        "correct": subj["correct"] + correct,
        "errors": subj["errors"] + errors,
    }


def close(a: float | None, b: float | None, tol: float = 1e-12) -> bool:
    if a is None or b is None:
        return a is None and b is None
    return abs(a - b) <= tol


def tree_hash(root: Path) -> dict[str, Any]:
    files = sorted(p for p in root.rglob("*") if p.is_file())
    h = hashlib.sha256()
    for p in files:
        h.update(p.relative_to(root).as_posix().encode("utf-8") + b"\0")
        h.update(sha256_file(p).encode("ascii"))
    return {"files": len(files), "sha256": h.hexdigest()}


# ============================================================================================
# Check bookkeeping
# ============================================================================================


class Check:
    def __init__(self, cid: str, title: str) -> None:
        self.cid, self.title = cid, title
        self.items: list[dict[str, Any]] = []
        self.defects: list[dict[str, Any]] = []
        self.notes: list[str] = []
        self.forced: str | None = None

    def expect(self, name: str, ok: bool, **evidence: Any) -> bool:
        self.items.append({"name": name, "ok": bool(ok), **evidence})
        return bool(ok)

    def not_verifiable(self, name: str, reason: str, **evidence: Any) -> None:
        self.items.append({"name": name, "ok": None, "reason": reason, **evidence})

    def defect(self, location: str, description: str, failing_input: Any) -> None:
        self.defects.append(
            {"location": location, "description": description, "failing_input": failing_input}
        )

    def result(self) -> dict[str, Any]:
        oks = [i["ok"] for i in self.items]
        if any(o is False for o in oks):
            status = FAIL
        elif not any(o is True for o in oks):
            status = NV
        else:
            status = PASS
        if self.forced is not None and status != FAIL:
            status = self.forced
        return {
            "id": self.cid,
            "title": self.title,
            "status": status,
            "n_items": len(oks),
            "n_failed": sum(1 for o in oks if o is False),
            "n_not_verifiable": sum(1 for o in oks if o is None),
            "items": self.items,
            "defects": self.defects,
            "notes": self.notes,
        }


def _jsonl(path: Path) -> list[dict[str, Any]]:
    return [json.loads(x) for x in path.read_text("utf-8").splitlines() if x.strip()]


def _load_script(name: str) -> Any:
    import importlib.util

    spec = importlib.util.spec_from_file_location(f"_wqa_{name}", ROOT / "scripts" / f"{name}.py")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


# Shared fixture builders -------------------------------------------------------------------


def _item(eid: str, tags: Sequence[str], prompt: str = "I eat bread every day.") -> Any:
    from buildarticle.longitudinal.contracts import ExerciseItem

    return ExerciseItem(
        exercise_id=eid,
        prompt=prompt,
        reference_answer="Eu como pão todos os dias.",
        accepted_answers=("Eu como pão todos os dias.",),
        all_tags=tuple(sorted(tags)),
        source_language="en",
        target_language="pt",
        provenance={"source": "wqa-fixture"},
    )


def _event(
    tid: str,
    lesson: int,
    pos: int,
    t: int,
    target: str,
    tags: Sequence[str],
    y: int | None,
    dur: float = 12.0,
) -> Any:
    from buildarticle.longitudinal.contracts import HistoricalEvent

    status = {0: "CORRECT", 1: "INCORRECT", None: "NOT_ASSESSABLE"}[y]
    return HistoricalEvent(
        event_id=f"{tid}/L{lesson:02d}/p{pos:02d}",
        trajectory_id=tid,
        lesson_id=f"{tid}/L{lesson:02d}",
        day=lesson,
        position=pos,
        t_seconds=t,
        target_subject=target,
        all_tags=tuple(sorted(set(tags) | {target})),
        exercise_id=f"ex-{lesson}-{pos}",
        y=y,
        outcome_status=status,  # type: ignore[arg-type]
        duration_s=dur,
    )


def _sim_request(
    tid: str,
    profile_id: str,
    day: int,
    slots: Sequence[tuple[int, str, str, Sequence[str]]],
    state: Mapping[str, Any],
    elapsed_day: int | None = None,
) -> Any:
    from buildarticle.longitudinal.contracts import (
        ExerciseSlot,
        LessonPlan,
        LessonSimulationRequest,
    )

    ex_slots = tuple(ExerciseSlot(p, tgt, eid, tuple(sorted(tags))) for p, tgt, eid, tags in slots)
    items = {eid: _item(eid, tags) for _, _, eid, tags in slots}
    targets = tuple(dict.fromkeys(s.target_subject for s in ex_slots))
    plan = LessonPlan(tid, day, f"{tid}/d{day:02d}", targets, ex_slots)
    return LessonSimulationRequest(
        tid, profile_id, day, plan, tuple(items.values()), dict(state), (), elapsed_day
    )


def _correction(eid: str, outcome: str) -> Any:
    from buildarticle.longitudinal.contracts import CorrectionResult

    return CorrectionResult(eid, "x", outcome, None, "wqa", "wqa")  # type: ignore[arg-type]


def _state_mapping(
    profiles: Any, profile_id: str, tid: str, subjects: Sequence[str], day_completed: int = 0
) -> dict[str, Any]:
    from buildarticle.longitudinal.simulator.state import initial_state

    st = initial_state(
        profiles.profile(profile_id),
        trajectory_id=tid,
        seed=7,
        subject_ids=subjects,
        profile_fingerprint=profiles.fingerprint,
    )
    m = st.to_mapping()
    m["day_completed"] = day_completed
    m["attribution_version"] = "target-only-v2"
    return m


# ============================================================================================
# Check 1 - LP1 integrity
# ============================================================================================


def check_1_lp1_integrity() -> dict[str, Any]:
    from buildarticle.longitudinal.history import TrajectoryStore

    c = Check("1", "LP1 integrity (bundle, freeze, seals, P checkpoint)")
    bundle = ROOT / "data" / "reports" / "LONGITUDINAL_COMPARISON_PILOT_AUDIT_BUNDLE.zip"
    h = sha256_file(bundle)
    c.expect("audit_bundle_sha256", h == EXP_BUNDLE_SHA, observed=h, expected=EXP_BUNDLE_SHA)
    side = bundle.with_name(bundle.name + ".sha256")
    if side.exists():
        declared = side.read_text("utf-8").split()[0]
        c.expect("bundle_sidecar_matches", declared == h, sidecar=declared)
    freeze = ROOT / "data" / "manifests" / "lp1_freeze_v1.json"
    hf = sha256_file(freeze)
    c.expect("freeze_file_sha256", hf == EXP_FREEZE_SHA, observed=hf, expected=EXP_FREEZE_SHA)
    run_copy = LP1_RUN / "manifests" / "freeze_v1.json"
    c.expect(
        "freeze_copy_in_run_byte_identical",
        run_copy.read_bytes() == freeze.read_bytes(),
        run_copy_sha256=sha256_file(run_copy),
    )
    doc = json.loads(freeze.read_text("utf-8"))
    p_decl = doc["models"]["P"]
    model = ROOT / "runs" / "p-m2m3-final-v1" / "model.json"
    manifest = ROOT / "runs" / "p-m2m3-final-v1" / "model_manifest.json"
    hm, hman = sha256_file(model), sha256_file(manifest)
    c.expect(
        "p_model_sha256_vs_freeze_and_expected",
        hm == p_decl["model_sha256"] == EXP_P_MODEL_SHA,
        field="models.P.model_sha256",
        observed=hm,
        declared=p_decl["model_sha256"],
    )
    c.expect(
        "p_manifest_sha256_vs_freeze_and_expected",
        hman == p_decl["manifest_sha256"] == EXP_P_MANIFEST_SHA,
        field="models.P.manifest_sha256",
        observed=hman,
        declared=p_decl["manifest_sha256"],
    )
    ledger = json.loads((LP1_RUN / "execution_ledger.json").read_text("utf-8"))
    for tdir in sorted((LP1_RUN / "trajectories").iterdir()):
        tid = tdir.name
        stored = json.loads((tdir / "seal.json").read_text("utf-8"))
        # (a) repository verifier
        try:
            verified = TrajectoryStore.open(tdir).verify_seal()
            ok_repo = verified == stored
        except Exception as exc:  # noqa: BLE001
            ok_repo, verified = False, {"error": repr(exc)}
        # (b) own recomputation from raw bytes
        rows = _jsonl(tdir / "events.jsonl")
        by_day: dict[int, list[dict[str, Any]]] = defaultdict(list)
        for r in rows:
            by_day[int(r["day"])].append(r)
        body = {
            "seal_version": stored.get("seal_version"),
            "contract": stored.get("contract"),
            "trajectory_id": tid,
            "n_days": max(by_day),
            "n_events": len(rows),
            "meta_sha256": sha256_file(tdir / "meta.json"),
            "events_sha256": sha256_file(tdir / "events.jsonl"),
            "lessons": [
                {
                    "day": d,
                    "lesson_id": f"{tid}/d{d:02d}",
                    "n_events": len(ev),
                    "sha256": fp(ev),
                }
                for d, ev in sorted(by_day.items())
            ],
        }
        own = {**body, "seal_id": fp(body)}
        c.expect(
            f"seal_{tid}",
            ok_repo and own == stored and ledger["trajectories"][tid]["seal_id"] == own["seal_id"],
            repo_verify_seal_ok=ok_repo,
            own_recomputation_equals_seal=own == stored,
            seal_id=stored.get("seal_id"),
            execution_ledger_seal_id=ledger["trajectories"][tid]["seal_id"],
            n_events=len(rows),
            n_days=max(by_day),
        )
    c.notes.append(
        "Freeze logical fingerprint 70e7c740... not recomputed: its canonical body is not "
        "documented (fingerprint of the document without the 'fingerprint' key differs)."
    )
    return c.result()


# ============================================================================================
# Check 2 - LP1 tie-aware concordance
# ============================================================================================


def lp1_concordance_from_associations(
    rows: Sequence[Mapping[str, Any]], score_field: str = "raw_score"
) -> dict[str, dict[str, Any]]:
    groups: dict[tuple[str, str, int], dict[str, dict[str, Any]]] = defaultdict(dict)
    profile_of: dict[str, str] = {}
    inconsistent = 0
    for r in rows:
        if r["prediction_status"] != "OK" or r[score_field] is None:
            continue
        model, tid, day, sid = r["model_key"], r["trajectory_id"], int(r["day"]), r["subject_id"]
        profile_of[tid] = r["profile_id"]
        score = float(r[score_field]) if score_field == "raw_score" else -float(r[score_field])
        cell = groups[(model, tid, day)].setdefault(sid, {"score": score, "ys": []})
        if cell["score"] != score:
            inconsistent += 1
        cell["ys"].append(r["y"])
    out: dict[str, dict[str, Any]] = {}
    for (model, tid, _day), subj in sorted(groups.items()):
        credit, pairs, pties, _ = tie_aware_concordance(
            {s: v["ys"] for s, v in subj.items()}, {s: v["score"] for s, v in subj.items()}
        )
        acc = out.setdefault(
            model,
            {"credit": 0.0, "pairs": 0, "ties": 0, "A": [0.0, 0], "D": [0.0, 0], "bad": 0},
        )
        acc["credit"] += credit
        acc["pairs"] += pairs
        acc["ties"] += pties
        acc[profile_of[tid]][0] += credit
        acc[profile_of[tid]][1] += pairs
    for acc in out.values():
        acc["bad"] = inconsistent
    return out


def check_2_lp1_concordance() -> dict[str, Any]:
    c = Check("2", "Independent LP1 tie-aware concordance recomputation")
    rows = _jsonl(LP1_RUN / "evaluation" / "associations.jsonl")
    own = lp1_concordance_from_associations(rows)
    idb = lp1_concordance_from_associations(rows, score_field="rank_position")
    repro_path = V2_RUN / "preflight" / "lp1_reproduction" / "lp1_reproduction.json"
    repro = json.loads(repro_path.read_text("utf-8")) if repro_path.exists() else None
    for model, expected in EXP_CONCORDANCE.items():
        acc = own[model]
        value = acc["credit"] / acc["pairs"]
        c.expect(
            f"{model}_tie_aware_concordance",
            abs(value - expected) <= 5e-11
            and acc["pairs"] == EXP_PAIRS["ALL"]
            and acc["A"][1] == EXP_PAIRS["A"]
            and acc["D"][1] == EXP_PAIRS["D"]
            and acc["bad"] == 0,
            observed=value,
            expected=expected,
            pairs=acc["pairs"],
            pairs_A=acc["A"][1],
            pairs_D=acc["D"][1],
            concordance_A=acc["A"][0] / acc["A"][1],
            concordance_D=acc["D"][0] / acc["D"][1],
            prediction_tied_pairs=acc["ties"],
            inconsistent_subject_day_scores=acc["bad"],
            lp1_id_tiebreak_concordance_context=idb[model]["credit"] / idb[model]["pairs"],
        )
        if repro is None:
            c.not_verifiable(f"{model}_vs_lp1_reproduction", f"missing {repro_path}")
            continue
        s = repro["corrected_summary"][model]
        ok = (
            close(s["micro"], value)
            and s["pairs"] == acc["pairs"]
            and s["by_profile"]["A"]["pairs"] == acc["A"][1]
            and s["by_profile"]["D"]["pairs"] == acc["D"][1]
            and close(s["by_profile"]["A"]["concordance"], acc["A"][0] / acc["A"][1])
            and close(s["by_profile"]["D"]["concordance"], acc["D"][0] / acc["D"][1])
            and s["prediction_tied_pairs"] == acc["ties"]
        )
        c.expect(
            f"{model}_vs_lp1_reproduction_json",
            ok,
            reproduction_micro=s["micro"],
            abs_diff=abs(s["micro"] - value),
            reproduction_pairs=s["pairs"],
            reproduction_tied_pairs=s["prediction_tied_pairs"],
        )
    return c.result()


# ============================================================================================
# Check 3 - target-only attribution (simulator + P adapter)
# ============================================================================================


def _profile_params(pid: str) -> dict[str, Any]:
    doc = json.loads(PROFILES_V2.read_text("utf-8"))
    return doc["profiles"][pid]


def check_3_target_only() -> dict[str, Any]:
    from buildarticle.longitudinal.adapters.p_adapter import PAdapter, exposures_from_history
    from buildarticle.longitudinal.contracts import HistorySnapshot
    from buildarticle.longitudinal.evaluation_v2 import prequential_baselines
    from buildarticle.longitudinal.scientific_v2 import target_depths_from_events
    from buildarticle.longitudinal.simulator.lesson import finish_lesson, prepare_lesson
    from buildarticle.longitudinal.simulator.profiles import load_profiles

    c = Check("3", "Target-only attribution (simulator state and P features)")
    profiles = load_profiles(PROFILES_V2)
    params = _profile_params("A")
    feedback = bool(json.loads(PROFILES_V2.read_text("utf-8"))["shared"]["feedback_on_error"])
    tid = "wqa-target"
    tags = ("sa", "sb", "sc")

    def run(
        state: dict[str, Any],
        slots: Sequence[tuple[int, str, str, Sequence[str]]],
        outcomes: Mapping[int, str],
        day: int = 1,
        elapsed: int | None = None,
    ) -> tuple[dict[str, Any], tuple[Any, ...]]:
        req = _sim_request(tid, "A", day, slots, state, elapsed)
        plans = prepare_lesson(profiles, req)
        corr = {p: _correction(eid, outcomes[p]) for p, _, eid, _ in slots}
        after, _ = finish_lesson(profiles, req, plans, corr, attribution_version="target-only-v2")
        return after, plans

    # (a) B, C without prior state; (b) B, C with existing state
    for label, subjects in (("cotags_absent", ["sa"]), ("cotags_existing", list(tags))):
        st = _state_mapping(profiles, "A", tid, subjects)
        if label == "cotags_existing":
            st["subjects"]["sb"] = {
                "mastery": 0.55,
                "floor": 0.3,
                "half_life_days": 3.0,
                "last_day": 0,
                "attempts": 4,
                "correct": 2,
                "errors": 2,
            }
        before = json.loads(json.dumps(st["subjects"]))
        after, _ = run(st, [(0, "sa", "e1", tags)], {0: "INCORRECT"})
        exp_a = expected_subject_update(before["sa"], params, 1, ["INCORRECT"], feedback)
        got_a = after["subjects"]["sa"]
        a_ok = all(close(float(got_a[k]), float(v)) for k, v in exp_a.items())
        others_ok = all(after["subjects"].get(s) == before.get(s) for s in ("sb", "sc"))
        c.expect(
            f"incorrect_target_only_{label}",
            a_ok and others_ok and set(after["subjects"]) == set(before),
            target_expected=exp_a,
            target_observed=got_a,
            cotags_before={s: before.get(s) for s in ("sb", "sc")},
            cotags_after={s: after["subjects"].get(s) for s in ("sb", "sc")},
        )

    # (c) NOT_ASSESSABLE target -> no update at all
    st = _state_mapping(profiles, "A", tid, list(tags))
    before = json.loads(json.dumps(st["subjects"]))
    after, _ = run(st, [(0, "sa", "e1", tags)], {0: "NOT_ASSESSABLE"})
    c.expect(
        "not_assessable_target_no_update",
        after["subjects"] == before and after["day_completed"] == 1,
        target_after=after["subjects"]["sa"],
        target_before=before["sa"],
    )

    # (d) repeated target within one lesson (CORRECT then INCORRECT), co-tags untouched
    st = _state_mapping(profiles, "A", tid, list(tags))
    before = json.loads(json.dumps(st["subjects"]))
    after, _ = run(
        st,
        [(0, "sa", "e1", ("sa", "sb")), (1, "sa", "e2", ("sa", "sc"))],
        {0: "CORRECT", 1: "INCORRECT"},
    )
    exp_a = expected_subject_update(before["sa"], params, 1, ["CORRECT", "INCORRECT"], feedback)
    got_a = after["subjects"]["sa"]
    c.expect(
        "repeated_target_within_lesson",
        all(close(float(got_a[k]), float(v)) for k, v in exp_a.items())
        and after["subjects"]["sb"] == before["sb"]
        and after["subjects"]["sc"] == before["sc"],
        target_expected=exp_a,
        target_observed=got_a,
    )

    # (e) long gap: last practice elapsed day 1, next lesson (index 2) on elapsed day 30
    st = _state_mapping(profiles, "A", tid, list(tags), day_completed=1)
    st["subjects"]["sa"].update(
        {"mastery": 0.9, "floor": 0.4, "half_life_days": 2.5, "last_day": 1, "attempts": 3}
    )
    before = json.loads(json.dumps(st["subjects"]))
    after, plans = run(st, [(0, "sa", "e1", tags)], {0: "CORRECT"}, day=2, elapsed=30)
    exp_r = recall_value(0.4, 0.9, 2.5, 29)
    exp_a = expected_subject_update(before["sa"], params, 30, ["CORRECT"], feedback)
    got_a = after["subjects"]["sa"]
    c.expect(
        "long_gap_update",
        close(plans[0].recall_target, exp_r)
        and plans[0].gap_days == 29
        and all(close(float(got_a[k]), float(v)) for k, v in exp_a.items())
        and after["subjects"]["sb"] == before["sb"],
        recall_expected=exp_r,
        recall_observed=plans[0].recall_target,
        gap_days=plans[0].gap_days,
        target_observed=got_a,
        target_expected=exp_a,
    )

    # (f) sensitivity control: v1 profiles + lp1 attribution DO update co-tags
    v1 = load_profiles()
    st1 = _state_mapping(v1, "A", tid, list(tags))
    st1.pop("attribution_version")
    req = _sim_request(tid, "A", 1, [(0, "sa", "e1", tags)], st1)
    pl = prepare_lesson(v1, req)
    after1, _ = finish_lesson(v1, req, pl, {0: _correction("e1", "INCORRECT")})
    c.expect(
        "control_lp1_v1_updates_cotags",
        after1["subjects"]["sb"] != st1["subjects"]["sb"],
        note="shows the fixture detects co-tag updates when they exist",
    )

    # ---- P adapter: features must use only target events ------------------------------------
    model_doc = json.loads((ROOT / "runs" / "p-m2m3-final-v1" / "model.json").read_text("utf-8"))
    h, m = float(model_doc["h"]), float(model_doc["m"])
    ptid = "wqa-p"
    subjects = ("sa", "sb", "sc")
    spec = [  # (lesson, elapsed_day, pos, target, tags, y, duration)
        (1, 1, 0, "sa", ("sa", "sb", "sc"), 1, 10.0),
        (1, 1, 1, "sb", ("sb",), 0, 20.0),
        (1, 1, 2, "sa", ("sa", "sc"), 0, 30.0),
        (2, 3, 0, "sa", ("sa", "sb"), 1, 12.0),
        (2, 3, 1, "sb", ("sa", "sb"), None, 15.0),
        (2, 3, 2, "sc", ("sc",), 1, 40.0),
        (2, 3, 3, "sb", ("sb", "sc"), 1, 18.0),
    ]
    pred_t = day_start(5)

    def snap(tag_fn: Callable[[tuple[Any, ...]], Sequence[str]]) -> Any:
        evs = tuple(
            _event(ptid, li, pos, day_start(d) + 60 * (pos + 1), tgt, tag_fn(row), y, dur)
            for row in spec
            for (li, d, pos, tgt, _tags, y, dur) in [row]
        )
        return HistorySnapshot(ptid, 3, pred_t, subjects, evs)

    base = snap(lambda r: r[4])
    stripped = snap(lambda r: (r[3],))
    everything = snap(lambda r: subjects)
    adapter = PAdapter(attribution_version="target-only-v2", measure_memory=False)

    def own_features(s: str) -> tuple[float, float, float | None, float | None]:
        tgt = [
            (day_start(d) + 60 * (pos + 1), y, dur)
            for (_li, d, pos, t, _tg, y, dur) in spec
            if t == s and y is not None
        ]
        ys = [y for _, y, _ in tgt]
        n, e = len(ys), sum(ys)
        alpha = (e + m * PRIOR_P) / (n + m)
        last = max((t for t, _, _ in tgt), default=None)
        estar = e_star_value(None if last is None else (pred_t - last) / SECONDS_PER_DAY, h)
        v = 0.0 if n < 2 else sum(1 for a, b in zip(ys, ys[1:], strict=False) if a != b) / (n - 1)
        t = sum(d for _, _, d in tgt) / n if n else None
        return alpha, estar, v, t

    traces = {k: adapter.trace(s) for k, s in (("base", base), ("stripped", stripped))}
    traces["all_tags"] = adapter.trace(everything)
    feat_ok = True
    details: dict[str, Any] = {}
    for row in traces["base"].subjects:
        exp = own_features(row.subject_id)
        got = row.raw_x
        ok = all(close(a, b, 1e-12) for a, b in zip(exp, got, strict=True))
        feat_ok &= ok
        details[row.subject_id] = {"expected": exp, "observed": list(got), "ok": ok}
    c.expect("p_features_equal_own_target_only_recomputation", feat_ok, subjects=details)
    same = all(
        [r.raw_x for r in traces[k].subjects] == [r.raw_x for r in traces["base"].subjects]
        and [r.p for r in traces[k].subjects] == [r.p for r in traces["base"].subjects]
        for k in ("stripped", "all_tags")
    )
    c.expect(
        "p_cotag_metadata_invariance",
        same,
        variants=["co-tags stripped", "every subject tagged on every event"],
    )
    n_assessable = sum(1 for r in spec if r[5] is not None)
    exposures = {
        k: len(exposures_from_history(s, attribution_version="target-only-v2"))
        for k, s in (("base", base), ("stripped", stripped), ("all_tags", everything))
    }
    outcomes_total = {k: sum(r.n_outcomes for r in t.subjects) for k, t in traces.items()}
    depths = {
        k: target_depths_from_events(list(s.events))
        for k, s in (("base", base), ("all_tags", everything))
    }

    def bl(s: Any) -> Any:
        return prequential_baselines(
            s.events,
            subjects,
            trajectory_id=ptid,
            prediction_t_seconds=pred_t,
            prediction_lesson_index=3,
            prior=PRIOR_P,
            frequency_strength=B2_K,
        )

    c.expect(
        "cotags_create_no_extra_supervised_observation",
        set(exposures.values()) == {n_assessable}
        and set(outcomes_total.values()) == {n_assessable}
        and depths["base"] == depths["all_tags"]
        and bl(base) == bl(everything),
        assessable_target_events=n_assessable,
        p_exposures=exposures,
        p_outcomes_total=outcomes_total,
    )
    lp1_adapter = PAdapter(attribution_version="lp1", measure_memory=False)
    lp1_diff = [r.raw_x for r in lp1_adapter.trace(base).subjects] != [
        r.raw_x for r in lp1_adapter.trace(stripped).subjects
    ]
    c.expect(
        "control_lp1_mapping_is_cotag_sensitive",
        lp1_diff,
        note="LP1 mapping changes features when co-tags change; fixture has detection power",
    )
    return c.result()


# ============================================================================================
# Check 4 - calendar
# ============================================================================================

CAL_DAYS = {1: 1, 2: 2, 3: 6, 4: 7, 5: 12}
CAL_SPEC = [  # (lesson, pos, target, y)
    (1, 0, "sa", 1),
    (1, 1, "sb", 0),
    (2, 0, "sa", 0),
    (2, 1, "sc", None),
    (3, 0, "sb", 1),
    (3, 1, "sc", 1),
    (4, 0, "sa", 1),
    (4, 1, "sb", None),
]


def check_4_calendar() -> dict[str, Any]:
    from buildarticle.longitudinal.adapters.p_adapter import PAdapter
    from buildarticle.longitudinal.calendar_v2 import LessonTime, TargetObservation, pre_lesson_gaps
    from buildarticle.longitudinal.contracts import HistorySnapshot, serialize_history_calendar_v2
    from buildarticle.longitudinal.history_windows import calendar_window, window_at_lesson
    from buildarticle.longitudinal.simulator.lesson import finish_lesson, prepare_lesson
    from buildarticle.longitudinal.simulator.profiles import load_profiles

    c = Check("4", "Irregular calendar: gaps, windows, simulator decay, P elapsed time")
    subjects = ("sa", "sb", "sc", "sd")

    def lt(li: int) -> Any:
        return LessonTime(li, CAL_DAYS[li], day_start(CAL_DAYS[li]))

    def obs_t(li: int, pos: int) -> int:
        return day_start(CAL_DAYS[li]) + 60 * (pos + 1)

    # pre_lesson_gaps for every anchor lesson 2..5
    all_ok, ev = True, {}
    for anchor in range(1, 6):
        obs = [
            TargetObservation(li, CAL_DAYS[li], obs_t(li, p), s, y)
            for li, p, s, y in CAL_SPEC
            if li < anchor
        ]
        usage, gaps = pre_lesson_gaps(
            lt(anchor), lt(anchor - 1) if anchor > 1 else None, obs, subjects
        )
        exp_usage = None if anchor == 1 else CAL_DAYS[anchor] - CAL_DAYS[anchor - 1]
        last: dict[str, int] = {}
        last_lesson: dict[str, int] = {}
        for li, _p, s, y in CAL_SPEC:
            if li < anchor and y is not None:
                last[s] = CAL_DAYS[li]
                last_lesson[s] = li
        exp_gaps = {s: (CAL_DAYS[anchor] - last[s]) if s in last else None for s in subjects}
        lesson_gaps = {s: (anchor - last_lesson[s]) if s in last_lesson else None for s in subjects}
        ok = usage == exp_usage and gaps == exp_gaps
        all_ok &= ok
        ev[f"lesson_{anchor}"] = {
            "usage_gap": usage,
            "expected_usage_gap": exp_usage,
            "target_gaps": gaps,
            "expected_target_gaps": exp_gaps,
            "lesson_index_gaps_for_contrast": lesson_gaps,
        }
    c.expect("pre_lesson_gaps_irregular_calendar", all_ok, anchors=ev)

    # calendar windows at anchor lesson 5 (elapsed day 12)
    tid = "wqa-cal"
    events = tuple(_event(tid, li, p, obs_t(li, p), s, (s,), y) for li, p, s, y in CAL_SPEC)
    prefix = HistorySnapshot(tid, 5, day_start(12), subjects, events)
    id_day = [(e.event_id, e.t_seconds // SECONDS_PER_DAY + 1) for e in events]
    id_lesson = [(e.event_id, e.day) for e in events]
    win_ok, wins = True, {}
    for n in range(1, 13):
        w = calendar_window(prefix, elapsed_day=12, days=n)
        mine = calendar_members(id_day, 12, n)
        win_ok &= list(w.member_event_ids) == mine
        wins[n] = len(mine)
    full = calendar_window(prefix, elapsed_day=12, days=None)
    wal = window_at_lesson(prefix, anchor=lt(5), days=5)
    win_ok &= list(full.member_event_ids) == [e.event_id for e in events]
    win_ok &= list(wal.member_event_ids) == calendar_members(id_day, 12, 5)
    c.expect("calendar_window_membership", win_ok, members_per_window_days=wins)
    cal2 = calendar_members(id_day, 12, 2)
    les2 = lesson_members(id_lesson, 5, 2)
    c.expect(
        "calendar_vs_lesson_window_differ",
        cal2 != les2
        and list(calendar_window(prefix, elapsed_day=12, days=2).member_event_ids) == cal2,
        calendar_2_days=cal2,
        last_2_lessons=les2,
    )
    rejected = {}
    for label, t in (("same_day", 11 * SECONDS_PER_DAY + 100), ("future", day_start(12) + 10)):
        bad = HistorySnapshot(
            tid, 5, day_start(12), subjects, (*events, _event(tid, 4, 9, t, "sa", ("sa",), 1))
        )
        try:
            calendar_window(bad, elapsed_day=12, days=None)
            rejected[label] = False
        except ValueError:
            rejected[label] = True
    c.expect("same_day_and_future_events_rejected", all(rejected.values()), rejected=rejected)

    # calendar serialization lists lessons, not days
    ser = json.loads(serialize_history_calendar_v2(prefix))
    c.expect(
        "calendar_serialization_coordinates",
        [(x["lesson_index"], x["elapsed_day"]) for x in ser["lessons"]]
        == [(li, CAL_DAYS[li]) for li in range(1, 5)]
        and ser["prediction_elapsed_day"] == 12
        and ser["prediction_lesson_index"] == 5,
        lessons=[(x["lesson_index"], x["elapsed_day"]) for x in ser["lessons"]],
    )

    # simulator: recall decays with elapsed days, not with lesson index
    profiles = load_profiles(PROFILES_V2)
    stid = "wqa-sim-cal"
    st = _state_mapping(profiles, "A", stid, ["sa", "sb"], day_completed=1)
    st["subjects"]["sa"].update(
        {"mastery": 0.9, "floor": 0.5, "half_life_days": 2.0, "last_day": 1, "attempts": 2}
    )
    slots = [(0, "sa", "e1", ("sa",)), (1, "sa", "e2", ("sa",))]
    recalls = {}
    for el in (None, 2, 6):
        req = _sim_request(stid, "A", 2, slots, st, el)
        plans = prepare_lesson(profiles, req)
        recalls[str(el)] = (plans[0].recall_target, plans[0].gap_days)
    exp2, exp6 = recall_value(0.5, 0.9, 2.0, 1), recall_value(0.5, 0.9, 2.0, 5)
    c.expect(
        "simulator_recall_uses_elapsed_day",
        close(recalls["None"][0], exp2)
        and close(recalls["2"][0], exp2)
        and close(recalls["6"][0], exp6)
        and recalls["6"][1] == 5,
        observed=recalls,
        expected={"elapsed_2": exp2, "elapsed_6": exp6},
    )
    req = _sim_request(stid, "A", 2, slots, st, 6)
    plans = prepare_lesson(profiles, req)
    after, _ = finish_lesson(
        profiles,
        req,
        plans,
        {0: _correction("e1", "CORRECT"), 1: _correction("e2", "CORRECT")},
        attribution_version="target-only-v2",
    )
    c.expect(
        "no_events_on_days_without_lessons",
        after["day_completed"] == 2
        and after["subjects"]["sa"]["last_day"] == 6
        and after["subjects"]["sa"]["attempts"] == 4
        and after["subjects"]["sb"] == st["subjects"]["sb"],
        day_completed=after["day_completed"],
        target_last_day=after["subjects"]["sa"]["last_day"],
        target_attempts=after["subjects"]["sa"]["attempts"],
    )

    # P: moving the same lessons to later elapsed days changes E* only
    h = float(json.loads((ROOT / "runs" / "p-m2m3-final-v1" / "model.json").read_text())["h"])
    ptid = "wqa-p-cal"
    p_spec = [
        (1, 0, "sa", 1, 10.0),
        (1, 1, "sb", 0, 20.0),
        (2, 0, "sa", 0, 30.0),
        (2, 1, "sb", 1, 25.0),
    ]

    def p_snap(days: Mapping[int, int], pred_day: int) -> Any:
        evs = tuple(
            _event(ptid, li, p, day_start(days[li]) + 60 * (p + 1), s, ("sa", "sb"), y, d)
            for li, p, s, y, d in p_spec
        )
        return HistorySnapshot(ptid, 3, day_start(pred_day), ("sa", "sb"), evs)

    adapter = PAdapter(attribution_version="target-only-v2", measure_memory=False)
    variants = {"daily": ({1: 1, 2: 2}, 3), "irregular": ({1: 1, 2: 4}, 9)}
    traces = {k: adapter.trace(p_snap(*v)) for k, v in variants.items()}
    ok, ev = True, {}
    for k, (days, pred_day) in variants.items():
        for r in traces[k].subjects:
            last = max(
                day_start(days[li]) + 60 * (p + 1)
                for li, p, s, _y, _d in p_spec
                if s == r.subject_id
            )
            delta = (day_start(pred_day) - last) / SECONDS_PER_DAY
            exp = e_star_value(delta, h)
            ok &= close(r.raw_x[1], exp) and close(r.delta_days, delta, 1e-9)
            ev[f"{k}/{r.subject_id}"] = {"e_star": r.raw_x[1], "expected": exp, "delta": delta}
    for a, b in zip(traces["daily"].subjects, traces["irregular"].subjects, strict=True):
        ok &= (a.raw_x[0], a.raw_x[2], a.raw_x[3]) == (b.raw_x[0], b.raw_x[2], b.raw_x[3])
        ok &= a.raw_x[1] != b.raw_x[1]
    c.expect("p_e_star_uses_elapsed_time_only", ok, p_half_life_h=h, values=ev)
    return c.result()


# ============================================================================================
# Check 5 - baselines
# ============================================================================================


def check_5_baselines() -> dict[str, Any]:
    from buildarticle.longitudinal.evaluation_v2 import concordance, prequential_baselines

    c = Check("5", "Prequential baselines B0-B3 (own formulas)")
    rng = random.Random(20261130)
    max_diff, n_cases, rejected, cotag_inv = 0.0, 0, 0, True
    b0_values = []
    for case in range(300):
        tid = f"wqa-b{case}"
        subjects = [f"s{i}" for i in range(rng.randint(2, 7))]
        n_lessons = rng.randint(1, 8)
        events, t = [], 0
        for li in range(1, n_lessons + 1):
            for pos in range(rng.randint(1, 5)):
                t = max(t + 1, day_start(li) + 60 * pos)
                tgt = rng.choice(subjects)
                tags = rng.sample(subjects, rng.randint(1, len(subjects)))
                y = rng.choice([0, 1, 1, None])
                events.append(_event(tid, li, pos, t, tgt, tags, y))
        pred_lesson = n_lessons + 1
        kw = {
            "trajectory_id": tid,
            "prediction_t_seconds": day_start(pred_lesson),
            "prediction_lesson_index": pred_lesson,
            "prior": PRIOR_P,
            "frequency_strength": B2_K,
            "alpha_strength": B3_M,
        }
        got = prequential_baselines(events, subjects, **kw)
        mine = my_baselines([(e.target_subject, e.y) for e in events], subjects)
        for name in ("null", "prevalence", "frequency", "alpha"):
            for s in subjects:
                max_diff = max(max_diff, abs(getattr(got, name)[s] - mine[name][s]))
        retagged = [replace(e, all_tags=(e.target_subject,)) for e in events]
        cotag_inv &= prequential_baselines(retagged, subjects, **kw) == got
        future = [
            *events,
            _event(tid, pred_lesson, 0, day_start(pred_lesson) + 5, subjects[0], (), 1),
        ]
        try:
            prequential_baselines(future, subjects, **kw)
        except ValueError:
            rejected += 1
        outcomes = {s: [rng.choice([0, 1])] for s in subjects}
        conc = concordance(outcomes, got.null)
        mine_b0 = tie_aware_concordance(outcomes, mine["null"])
        if conc.pairs:
            b0_values.append((conc.value, mine_b0[0] / mine_b0[1]))
        n_cases += 1
    c.expect(
        "formulas_match_on_random_fixtures", max_diff <= 1e-12, cases=n_cases, max_abs_diff=max_diff
    )
    c.expect("cotag_changes_do_not_alter_baselines", cotag_inv)
    c.expect("non_prefix_event_rejected", rejected == n_cases, rejected=rejected, cases=n_cases)
    c.expect(
        "b0_null_concordance_is_half",
        all(a == 0.5 and b == 0.5 for a, b in b0_values),
        days_with_pairs=len(b0_values),
    )

    # Real LP1 data: own baselines vs lpr_lp1_reproduce outputs
    repro_path = V2_RUN / "preflight" / "lp1_reproduction" / "lp1_reproduction.json"
    if not repro_path.exists():
        c.not_verifiable("lp1_baselines_vs_reproduction", f"missing {repro_path}")
        return c.result()
    repro = json.loads(repro_path.read_text("utf-8"))
    totals: dict[str, list[float]] = defaultdict(lambda: [0.0, 0])
    for tdir in sorted((LP1_RUN / "trajectories").iterdir()):
        evs = _jsonl(tdir / "events.jsonl")
        preds = {
            int(r["record"]["day"]): r["record"]
            for r in _jsonl(LP1_RUN / "predictions" / "P" / f"{tdir.name}.jsonl")
        }
        for day in sorted({int(e["day"]) for e in evs}):
            prefix = [(e["target_subject"], e["y"]) for e in evs if int(e["day"]) < day]
            today = [e for e in evs if int(e["day"]) == day]
            subjects = sorted(preds[day]["eligible_subject_ids"])
            mine = my_baselines(prefix, subjects)
            n = sum(1 for _, y in prefix if y is not None)
            e = sum(y for _, y in prefix if y is not None)
            prev = laplace_prevalence(e, n)
            counts: dict[str, list[int]] = defaultdict(lambda: [0, 0])
            for tgt, y in prefix:
                if y is not None:
                    counts[tgt][0] += 1
                    counts[tgt][1] += y
            retro = {s: shrunk_rate(counts[s][1], counts[s][0], 2.0, prev) for s in subjects}
            outcomes: dict[str, list[int | None]] = defaultdict(list)
            for ev_ in today:
                outcomes[ev_["target_subject"]].append(ev_["y"])
            for name, scores in (
                ("B0_NULL", mine["null"]),
                ("B1_PREVALENCE", mine["prevalence"]),
                ("B2_FREQUENCY", mine["frequency"]),
                ("B3_ALPHA", mine["alpha"]),
                ("RETROSPECTIVE_FREQUENCY", retro),
            ):
                cr, pr, _, _ = tie_aware_concordance(outcomes, scores)
                totals[name][0] += cr
                totals[name][1] += pr
    ok, ev = True, {}
    for name, (cr, pr) in totals.items():
        theirs = repro["baselines"][name]["summary"]
        mine_v = cr / pr
        ok &= close(theirs["micro"], mine_v) and theirs["pairs"] == pr
        ev[name] = {"own": mine_v, "reproduction": theirs["micro"], "pairs": pr}
    c.expect("lp1_baseline_concordance_vs_reproduction", ok, values=ev)
    return c.result()


# ============================================================================================
# Check 6 - aggregation
# ============================================================================================


def check_6_aggregation() -> dict[str, Any]:
    from buildarticle.longitudinal.scientific_v2 import (
        ScoredOutcome,
        aggregate_day_concordances,
        aggregate_probabilistic,
        day_concordances,
    )

    c = Check("6", "Individual / macro / micro aggregation")
    rng = random.Random(6)
    trajectories = {"tA1": "A", "tA2": "A", "tA3": "A", "tD1": "D"}
    rows = []
    for tid, prof in trajectories.items():
        n_lessons = {"tA1": 12, "tA2": 3, "tA3": 6, "tD1": 25}[tid]
        for li in range(1, n_lessons + 1):
            for s in rng.sample([f"s{i}" for i in range(8)], 4):
                score = rng.choice([0.1, 0.3, 0.5, 0.7, 0.9])
                for _ in range(rng.randint(1, 2)):
                    rows.append(
                        ScoredOutcome(tid, prof, "M", li, li, s, score, score, rng.choice([0, 1]))
                    )
    # own concordance aggregation
    per_traj: dict[str, list[float]] = defaultdict(lambda: [0.0, 0])
    cells: dict[tuple[str, int], dict[str, Any]] = defaultdict(dict)
    for r in rows:
        cells[(r.trajectory_id, r.lesson_index)].setdefault(r.subject_id, [r.score, []])[1].append(
            r.y
        )
    for (tid, _li), subj in cells.items():
        cr, pr, _, _ = tie_aware_concordance(
            {s: v[1] for s, v in subj.items()}, {s: v[0] for s, v in subj.items()}
        )
        per_traj[tid][0] += cr
        per_traj[tid][1] += pr
    indiv = {t: v[0] / v[1] for t, v in per_traj.items()}
    prof_macro = {
        p: sum(indiv[t] for t in trajectories if trajectories[t] == p)
        / sum(1 for t in trajectories if trajectories[t] == p)
        for p in ("A", "D")
    }
    macro = (prof_macro["A"] + prof_macro["D"]) / 2
    micro = sum(v[0] for v in per_traj.values()) / sum(v[1] for v in per_traj.values())
    agg = aggregate_day_concordances(day_concordances(rows))
    ok = (
        all(close(agg["individual"][t], indiv[t]) for t in trajectories)
        and all(close(agg["profile_macro"][p], prof_macro[p]) for p in prof_macro)
        and close(agg["macro"], macro)
        and close(agg["micro"], micro)
    )
    c.expect(
        "concordance_individual_macro_micro",
        ok and abs(micro - macro) > 1e-6,
        own={"individual": indiv, "profile_macro": prof_macro, "macro": macro, "micro": micro},
        implementation={
            "individual": agg["individual"],
            "profile_macro": agg["profile_macro"],
            "macro": agg["macro"],
            "micro": agg["micro"],
        },
    )
    # own probabilistic aggregation
    by_t: dict[str, list[tuple[float, int]]] = defaultdict(list)
    for r in rows:
        by_t[r.trajectory_id].append((r.probability, r.y))
    ind_ll = {t: sum(log_loss_value(p, y) for p, y in v) / len(v) for t, v in by_t.items()}
    ind_br = {t: sum((p - y) ** 2 for p, y in v) / len(v) for t, v in by_t.items()}
    pm_ll = {
        p: sum(ind_ll[t] for t in trajectories if trajectories[t] == p)
        / sum(1 for t in trajectories if trajectories[t] == p)
        for p in ("A", "D")
    }
    macro_ll = (pm_ll["A"] + pm_ll["D"]) / 2
    allp = [x for v in by_t.values() for x in v]
    micro_ll = sum(log_loss_value(p, y) for p, y in allp) / len(allp)
    micro_br = sum((p - y) ** 2 for p, y in allp) / len(allp)
    pa = aggregate_probabilistic(rows)
    ok = (
        all(close(pa["individual"][t]["log_loss"], ind_ll[t], 1e-12) for t in trajectories)
        and all(close(pa["individual"][t]["brier"], ind_br[t], 1e-12) for t in trajectories)
        and all(close(pa["profile_macro"][p]["log_loss"], pm_ll[p], 1e-12) for p in pm_ll)
        and close(pa["macro"]["log_loss"], macro_ll, 1e-12)
        and close(pa["micro"]["log_loss"], micro_ll, 1e-12)
        and close(pa["micro"]["brier"], micro_br, 1e-12)
    )
    c.expect(
        "probabilistic_individual_macro_micro",
        ok and abs(micro_ll - macro_ll) > 1e-6,
        own={"macro_log_loss": macro_ll, "micro_log_loss": micro_ll, "micro_brier": micro_br},
        implementation={"macro": pa["macro"], "micro": pa["micro"]},
    )
    return c.result()


# ============================================================================================
# Check 7 - agenda exogeneity
# ============================================================================================


class _RecordingBank:
    def __init__(self, inner: Any) -> None:
        self.inner = inner
        self.bank_fingerprint = inner.bank_fingerprint
        self.calls: set[str] = set()

    def eligible_subjects(self) -> tuple[str, ...]:
        self.calls.add("eligible_subjects")
        return self.inner.eligible_subjects()  # type: ignore[no-any-return]

    def item(self, exercise_id: str) -> Any:
        self.calls.add("item")
        return self.inner.item(exercise_id)

    def retrieve(self, *a: Any, **k: Any) -> Any:
        self.calls.add("retrieve")
        return self.inner.retrieve(*a, **k)


def check_7_agenda() -> dict[str, Any]:
    from buildarticle.longitudinal import agenda_v2, staple

    c = Check("7", "Agenda exogeneity on the real STAPLE bank")
    bank = staple.load_bank(LP1_RUN / "bank")
    rec = _RecordingBank(bank)
    pa = agenda_v2.paired_exercise_agenda(rec, seed=AGENDA_SEED, replica=1)
    pa2 = agenda_v2.paired_exercise_agenda(bank, seed=AGENDA_SEED, replica=1)
    c.expect(
        "deterministic_and_bank_only_inputs",
        pa == pa2 and rec.calls <= {"eligible_subjects", "item", "retrieve"},
        bank_methods_called=sorted(rec.calls),
    )
    a, d = pa.plans_a, pa.plans_d
    same = len(a) == len(d) == 50 and all(
        x.day == y.day and x.sampled_subjects == y.sampled_subjects and x.slots == y.slots
        for x, y in zip(a, d, strict=True)
    )
    c.expect("A_D_identical_subjects_exercises_positions", same, lessons=len(a))
    shape_ok, dup_within, targets_bad = True, 0, 0
    for plan in a:
        targets = plan.sampled_subjects
        shape_ok &= len(targets) == 4 == len(set(targets)) and len(plan.slots) == 8
        shape_ok &= [s.position for s in plan.slots] == list(range(8))
        counts = defaultdict(int)
        for s in plan.slots:
            counts[s.target_subject] += 1
            if s.target_subject not in bank.item(s.exercise_id).all_tags:
                targets_bad += 1
        shape_ok &= set(counts) == set(targets) and set(counts.values()) == {2}
        eids = [s.exercise_id for s in plan.slots]
        dup_within += len(eids) - len(set(eids))
    c.expect(
        "4_targets_x_2_exercises_no_duplicates",
        shape_ok and dup_within == 0 and targets_bad == 0,
        duplicates_within_lesson=dup_within,
        items_missing_target_tag=targets_bad,
        reuse_events=len(pa.reuse),
    )
    # signature and source inspection
    sig = {
        n: list(inspect.signature(f).parameters)
        for n, f in (
            ("paired_exercise_agenda", agenda_v2.paired_exercise_agenda),
            ("subject_agenda", agenda_v2.subject_agenda),
        )
    }
    forbidden = {
        "predict", "prediction", "predictions", "outcome", "outcomes", "risk", "score", "scores",
        "ranking", "metric", "metrics", "mastery", "private_state", "state", "simulator",
        "snapshot", "history", "events", "HistoricalEvent", "PredictionRecord", "y",
    }  # fmt: skip
    used: set[str] = set()
    for f in (agenda_v2.paired_exercise_agenda, agenda_v2.subject_agenda):
        tree = ast.parse(inspect.getsource(f))
        for node in ast.walk(tree):
            if isinstance(node, ast.Name):
                used.add(node.id)
            elif isinstance(node, ast.Attribute):
                used.add(node.attr)
            elif isinstance(node, ast.arg):
                used.add(node.arg)
    mod_tree = ast.parse(Path(inspect.getfile(agenda_v2)).read_text("utf-8"))
    imports = sorted(
        {n.module or "" for n in ast.walk(mod_tree) if isinstance(n, ast.ImportFrom)}
        | {a.name for n in ast.walk(mod_tree) if isinstance(n, ast.Import) for a in n.names}
    )
    c.expect(
        "inputs_contain_no_prediction_outcome_or_state",
        not (used & forbidden)
        and sig["paired_exercise_agenda"] == ["bank", "seed", "replica"]
        and all(
            m
            in (
                "re",
                "collections",
                "collections.abc",
                "dataclasses",
                "buildarticle.longitudinal.contracts",
            )
            for m in imports
        ),  # fmt: skip
        signatures=sig,
        forbidden_names_used=sorted(used & forbidden),
        module_imports=imports,
    )
    # own gap-support recomputation
    last: dict[str, int] = {}
    bins: dict[str, int] = dict.fromkeys(("first", "1", "2-3", "4-7", "8+"), 0)
    exposures: dict[str, int] = defaultdict(int)
    for li, plan in enumerate(a, 1):
        for s in plan.sampled_subjects:
            bins[gap_bin(li - last[s] if s in last else None)] += 1
            last[s] = li
            exposures[s] += 1
    audit = agenda_v2.audit_agenda([p.sampled_subjects for p in a])
    c.expect(
        "gap_support_bins_recomputed",
        audit["gap_support"] == bins and sum(bins.values()) == 200,
        own_bins=bins,
        implementation_bins=audit["gap_support"],
        exposures_min=min(exposures.values()),
        exposures_max=max(exposures.values()),
        subjects=len(exposures),
    )
    return c.result()


# ============================================================================================
# Check 8 - simulator isolation
# ============================================================================================


def _numeric_leaves(value: Any, out: list[float]) -> None:
    if isinstance(value, bool):
        return
    if isinstance(value, int | float):
        out.append(float(value))
    elif isinstance(value, Mapping):
        for k, v in value.items():
            if k != "documentation":
                _numeric_leaves(v, out)
    elif isinstance(value, list | tuple):
        for v in value:
            _numeric_leaves(v, out)


def check_8_isolation() -> dict[str, Any]:
    from buildarticle.longitudinal import staple
    from buildarticle.longitudinal.adapters.jev_adapter import (
        JevConfig,
        build_requests,
        history_glossary,
    )
    from buildarticle.longitudinal.adapters.llm_v2 import LlmAdapterConfig, build_request
    from buildarticle.longitudinal.contracts import HistorySnapshot, serialize_history_calendar_v2
    from buildarticle.longitudinal.correction import AcceptedAnswerCorrector
    from buildarticle.longitudinal.simulator.external import ExternalFileSimulator
    from buildarticle.longitudinal.simulator.profiles import load_profiles

    c = Check("8", "Simulator isolation and predictor-input hygiene")
    profiles = load_profiles(PROFILES_V2)
    doc = json.loads(PROFILES_V2.read_text("utf-8"))
    bank = staple.load_bank(LP1_RUN / "bank")
    subj = list(bank.eligible_subjects())
    sim = ExternalFileSimulator(
        profiles, AcceptedAnswerCorrector(), attribution_version="target-only-v2"
    )
    word_bans = re.compile(
        r"half_life|\bfloor\b|gain_|lapse|consolidation|profile_fingerprint|profile_id|"
        r"trajectory_id|SIMULATOR_PRIVATE|lp-simulator-state|lp2-[AD]-r|\bJev\b|\bQwen\b|"
        r"DeepSeek|\bP\b|concordance|log_loss|brier|\bauc\b",
        re.IGNORECASE,
    )
    texts = {}
    with tempfile.TemporaryDirectory() as tmp:
        for pid in ("A", "D"):
            tid = f"lp2-{pid}-r1"
            st = _state_mapping(profiles, pid, tid, subj, day_completed=0)
            items = [
                bank.item(e)
                for e in bank.retrieve(subj[0], trajectory_id=tid, lesson_id="x", seed=1, n=2)
            ]
            slots = [(i, subj[0], it.exercise_id, it.all_tags) for i, it in enumerate(items)]
            req = _sim_request(tid, pid, 1, slots, st)
            req = replace(req, items=tuple(items))
            path = sim.write_request(req, Path(tmp) / pid)
            text = path.read_text("utf-8")
            texts[pid] = text
            numbers: list[float] = []
            for s in st["subjects"].values():
                numbers += [s["mastery"], s["floor"], s["half_life_days"]]
            _numeric_leaves(doc["profiles"][pid], numbers)
            hits = sorted(
                {
                    rep
                    for v in numbers
                    if v not in (0.0, 1.0) and not (v.is_integer() and abs(v) < 100)
                    for rep in (repr(v), f"{v:.4f}")
                    if rep in text
                }
            )
            words = sorted({m.group(0) for m in word_bans.finditer(text)})
            c.expect(
                f"simulator_request_{pid}_clean",
                not hits and not words,
                numeric_hits=hits,
                forbidden_words=words,
                numbers_checked=len(numbers),
                bytes=len(text.encode("utf-8")),
            )
    c.notes.append(
        "persona_text is identical for A and D in profiles_v2: "
        + str(doc["profiles"]["A"]["persona_text"] == doc["profiles"]["D"]["persona_text"])
    )
    # predictor inputs
    tid = "lp2-D-r1"
    evs = []
    for li, d in ((1, 1), (2, 3), (3, 4)):
        for p in range(4):
            tgt = subj[(li * 4 + p) % len(subj)]
            evs.append(
                _event(
                    tid, li, p, day_start(d) + 60 * (p + 1), tgt, (tgt, subj[p]), [0, 1, None, 1][p]
                )
            )
    snap = HistorySnapshot(tid, 4, day_start(6), tuple(subj), tuple(evs))
    inputs = {"calendar_v2": serialize_history_calendar_v2(snap)}
    glossary = history_glossary(snap)
    for mode in ("PROBABILITY", "DIRECT_RANKING"):
        cfg = LlmAdapterConfig(output_mode=mode, history_serialization="calendar-v2")  # type: ignore[arg-type]
        inputs[f"llm_v2_{mode}"] = json.dumps(build_request(cfg, snap, glossary).payload)
    for _, body in build_requests(snap, JevConfig(calendar_serialization_v2=True), glossary):
        inputs["jev_calendar_v2"] = body.decode("utf-8")
    bans = ("intended", "mastery", "profile", "simulator_private", "lp2-d-r1", "half_life")
    for name, text in inputs.items():
        low = text.lower()
        found = [b for b in bans if b in low]
        c.expect(f"predictor_input_{name}_clean", not found, forbidden_found=found, chars=len(text))
    return c.result()


# ============================================================================================
# Check 9 - budget ledger
# ============================================================================================

LEDGER_CAPS = {"JEV": 10.0, "SIMULATOR": 0.35, "QWEN": 10.0}
LEDGER_GLOBAL = 1.0


def _ledger_worker(args: tuple[str, int, int, float, str, float]) -> dict[str, Any]:
    from buildarticle.longitudinal.contracts import BudgetExceeded
    from buildarticle.longitudinal.ledger_v2 import SQLiteBudgetLedger

    path, worker, n, start_at, component, usd = args
    led = SQLiteBudgetLedger(Path(path), LEDGER_CAPS, global_cap_usd=LEDGER_GLOBAL)
    while time.time() < start_at:
        time.sleep(0.001)
    out = {"ok": 0, "refused": 0, "contended": None}
    try:
        led.reserve(component, usd, key=f"contended-{component}")
        out["contended"] = "won"
    except ValueError:
        out["contended"] = "duplicate"
    except BudgetExceeded:
        out["contended"] = "refused"
    for i in range(n):
        try:
            led.reserve(component, usd, key=f"{component}-w{worker}-{i}")
            out["ok"] += 1
        except BudgetExceeded:
            out["refused"] += 1
    return out


def _db_totals(path: Path) -> dict[str, Any]:
    import sqlite3

    db = sqlite3.connect(path)
    try:
        rows = db.execute(
            "SELECT key, component, reserved, status, charged FROM reservations"
        ).fetchall()
        events = dict(db.execute("SELECT kind, COUNT(*) FROM events GROUP BY kind").fetchall())
    finally:
        db.close()
    committed = sum(
        r[2] if r[3] == "reserved" else (r[4] or 0) if r[3] == "settled" else 0 for r in rows
    )
    return {"rows": rows, "committed_nano": committed, "events": events}


def check_9_budget_ledger() -> dict[str, Any]:
    from buildarticle.longitudinal.contracts import BudgetExceeded, UsageRecord
    from buildarticle.longitudinal.ledger_v2 import SQLiteBudgetLedger

    c = Check("9", "SQLite budget ledger: multi-process cap, keys, settle/release")
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        ctx = mp.get_context("spawn")
        for scenario, component, cap_nano, n_proc in (
            ("global_cap", "JEV", round(LEDGER_GLOBAL * 1e9), 8),
            ("component_cap", "SIMULATOR", round(LEDGER_CAPS["SIMULATOR"] * 1e9), 6),
        ):
            path = Path(tmp) / f"{scenario}.sqlite3"
            SQLiteBudgetLedger(path, LEDGER_CAPS, global_cap_usd=LEDGER_GLOBAL)
            start = time.time() + 3.0
            with ctx.Pool(n_proc) as pool:
                res = pool.map(
                    _ledger_worker,
                    [(str(path), w, 6, start, component, 0.1) for w in range(n_proc)],
                )
            tot = _db_totals(path)
            won = sum(1 for r in res if r["contended"] == "won")
            dups = sum(1 for r in res if r["contended"] == "duplicate")
            ok_total = sum(r["ok"] for r in res) + won
            expected_max = cap_nano // 100_000_000
            c.expect(
                f"concurrent_{scenario}",
                tot["committed_nano"] <= cap_nano
                and ok_total == expected_max
                and len(tot["rows"]) == ok_total
                and won <= 1
                and won + dups + sum(1 for r in res if r["contended"] == "refused") == n_proc,
                processes=n_proc,
                attempts=n_proc * 7,
                successful_reservations=ok_total,
                expected_successes=expected_max,
                committed_usd=tot["committed_nano"] / 1e9,
                cap_usd=cap_nano / 1e9,
                contended_key_winners=won,
                contended_key_duplicates=dups,
                event_counts=tot["events"],
            )
        # single-process semantics
        path = Path(tmp) / "semantics.sqlite3"
        led = SQLiteBudgetLedger(path, LEDGER_CAPS, global_cap_usd=LEDGER_GLOBAL)
        sem: dict[str, Any] = {}

        def raises(exc: type[BaseException], fn: Callable[[], Any]) -> bool:
            try:
                fn()
            except exc:
                return True
            return False

        def usage(**kw: Any) -> Any:
            return UsageRecord(component=kw.pop("component", "JEV"), category="COMPETITOR", **kw)

        led.reserve("JEV", 0.2, key="k1")
        sem["duplicate_key_rejected"] = raises(
            ValueError, lambda: led.reserve("JEV", 0.1, key="k1")
        )
        led.settle("k1", usage(cost_usd_observed=0.05))
        sem["settle_charges_observed"] = _db_totals(path)["committed_nano"] == 50_000_000
        sem["settle_idempotent_same_usage"] = not raises(
            Exception, lambda: led.settle("k1", usage(cost_usd_observed=0.05))
        )
        sem["settle_conflicting_usage_rejected"] = raises(
            ValueError, lambda: led.settle("k1", usage(cost_usd_observed=0.06))
        )
        sem["release_after_settle_rejected"] = raises(ValueError, lambda: led.release("k1"))
        led.reserve("JEV", 0.2, key="k2")
        led.release("k2")
        sem["release_frees_budget"] = _db_totals(path)["committed_nano"] == 50_000_000
        sem["release_idempotent"] = not raises(Exception, lambda: led.release("k2"))
        sem["settle_after_release_rejected"] = raises(
            ValueError, lambda: led.settle("k2", usage(cost_usd_observed=0.01))
        )
        led.reserve("JEV", 0.3, key="k3")
        led.settle("k3", usage())
        k3 = next(r for r in _db_totals(path)["rows"] if r[0] == "k3")
        sem["unknown_charge_keeps_reservation"] = (
            k3[3] == "settled" and k3[4] == k3[2] == 300_000_000
        )
        sem["settle_unknown_key_rejected"] = raises(KeyError, lambda: led.settle("nope", usage()))
        led.reserve("JEV", 0.1, key="k4")
        sem["component_mismatch_rejected"] = raises(
            ValueError, lambda: led.settle("k4", usage(component="QWEN", cost_usd_observed=0.01))
        )
        sem["config_change_rejected"] = raises(
            ValueError, lambda: SQLiteBudgetLedger(path, LEDGER_CAPS, global_cap_usd=2.0)
        )
        reopened = SQLiteBudgetLedger(path, LEDGER_CAPS, global_cap_usd=LEDGER_GLOBAL)
        sem["reopened_instance_sees_commitments"] = math.isclose(
            reopened.remaining_usd("JEV"), LEDGER_GLOBAL - 0.05 - 0.3 - 0.1, abs_tol=1e-9
        )
        led.settle("k4", usage(cost_usd_observed=0.5))
        sem["overrun_halts_new_reservations"] = raises(
            BudgetExceeded, lambda: led.reserve("JEV", 0.001, key="k5")
        )
        sem["refused_key_not_persisted"] = "k5" not in {r[0] for r in _db_totals(path)["rows"]}
        c.expect("settle_release_semantics", all(sem.values()), results=sem)
    return c.result()


# ============================================================================================
# Check 10 - simulator attempt ledger
# ============================================================================================


def check_10_attempt_ledger() -> dict[str, Any]:
    from buildarticle.longitudinal.simulator.attempt_manifest_v2 import validate_attempt_manifest
    from buildarticle.longitudinal.simulator.external import ExternalFileSimulator

    c = Check("10", "lp2_gen_step validation mirror and attempt manifest")
    gen = _load_script("lp2_gen_step")
    slots = [(0, "sa", "e0", ("sa",)), (1, "sb", "e1", ("sb",))]
    from buildarticle.longitudinal.simulator.profiles import load_profiles

    profiles = load_profiles(PROFILES_V2)
    req = _sim_request("wqa-att", "A", 1, slots, _state_mapping(profiles, "A", "wqa-att", ["sa"]))
    req_doc = {
        "expected": [{"position": 0, "exercise_id": "e0"}, {"position": 1, "exercise_id": "e1"}]
    }

    def resp(rows: Any) -> str:
        return json.dumps({"responses": rows}, ensure_ascii=False)

    good = [
        {"position": 0, "exercise_id": "e0", "response_text": "Eu como pão."},
        {"position": 1, "exercise_id": "e1", "response_text": "Ela lê."},
    ]
    fixtures = {
        "good": resp(good),
        "bom": "﻿" + resp(good),
        "not_json": "{responses: [}",
        "extra_top_key": json.dumps({"responses": good, "x": 1}),
        "wrong_count": resp(good[:1]),
        "extra_entry_key": resp([{**good[0], "note": "x"}, good[1]]),
        "wrong_order": resp([good[1], good[0]]),
        "wrong_exercise": resp([{**good[0], "exercise_id": "zz"}, good[1]]),
        "empty_text": resp([{**good[0], "response_text": ""}, good[1]]),
        "blank_text": resp([{**good[0], "response_text": "   "}, good[1]]),
        "control_char": resp([{**good[0], "response_text": "a\tb"}, good[1]]),
        "del_char": resp([{**good[0], "response_text": "a\x7fb"}, good[1]]),
        "non_string_text": resp([{**good[0], "response_text": 5}, good[1]]),
        "position_bool_false": resp([{**good[0], "position": False}, good[1]]),
        "position_float": resp([{**good[0], "position": 0.0}, good[1]]),
        "duplicate_json_key": (
            '{"responses":[{"position":0,"exercise_id":"e0","response_text":"a",'
            '"response_text":"b"},{"position":1,"exercise_id":"e1","response_text":"c"}]}'
        ),
        "too_long_601": resp([{**good[0], "response_text": "a" * 601}, good[1]]),
        "exactly_600": resp([{**good[0], "response_text": "a" * 600}, good[1]]),
        "unicode_ok": resp([{**good[0], "response_text": "Você não está aí."}, good[1]]),
    }
    decisions, mismatches = {}, []
    for name, text in fixtures.items():
        try:
            ExternalFileSimulator.parse_response_text(text, req)
            sim_ok = True
        except Exception:  # noqa: BLE001
            sim_ok = False
        gen_ok = gen.validate_response(text, req_doc) is None
        decisions[name] = {"simulator_accepts": sim_ok, "gen_step_accepts": gen_ok}
        if sim_ok != gen_ok:
            mismatches.append(name)
    c.expect(
        "validate_response_mirrors_parse_response_text",
        not mismatches,
        fixtures=len(fixtures),
        mismatches=mismatches,
        decisions=decisions,
    )
    if mismatches:
        c.defect(
            "scripts/lp2_gen_step.py:62-86 (validate_response)",
            "Not a faithful mirror of ExternalFileSimulator.parse_response_text "
            "(simulator/external.py:173-215): accepts inputs the simulator rejects, so the "
            "attempt ledger records 'accepted' and writes a manifest for a response that "
            "lp_run.py generate will then refuse (no rejected-file preservation on that path).",
            {m: fixtures[m][:120] for m in mismatches},
        )
    # manifests written by write_manifest validate
    with tempfile.TemporaryDirectory() as tmp:
        sim_dir = Path(tmp)
        rsha = hashlib.sha256(fixtures["good"].encode("utf-8")).hexdigest()
        qsha = "ab" * 32
        now = datetime.now(UTC)
        cases = {
            "single_accepted": [("t/d01/a1", "accepted", rsha)],
            "rejected_then_accepted": [
                ("t/d01/a1", "schema_error", "cd" * 32),
                ("t/d01/a2", "accepted", rsha),
            ],
            "transport_error_then_accepted": [
                ("t/d01/a1", "transport_error", None),
                ("t/d01/a2", "accepted", rsha),
            ],
        }
        results = {}
        for name, rows in cases.items():
            atts = [
                {
                    "attempt_id": aid,
                    "dispatched_at": now.replace(second=i).isoformat(),
                    "status": st,
                    "response_sha256": sh,
                }
                for i, (aid, st, sh) in enumerate(rows)
            ]
            gen.write_manifest(sim_dir, 1, qsha, atts)
            try:
                validate_attempt_manifest(
                    sim_dir / "d01_attempts.json", request_sha256=qsha, response_sha256=rsha
                )
                results[name] = True
            except ValueError as exc:
                results[name] = f"rejected: {exc}"
        c.expect(
            "write_manifest_output_validates",
            all(v is True for v in results.values()),
            cases=results,
        )

        # end-to-end: record_dispatch -> reject -> redispatch -> accept -> manifest validates
        run = Path(tmp) / "run"
        sd = run / "simulator" / "lp2-A-r1"
        sd.mkdir(parents=True)
        core_sha = "ef" * 32
        (sd / "d01_request.json").write_text(
            json.dumps({**req_doc, "request_core_sha256": core_sha, "steering_mode": "X"}), "utf-8"
        )
        gen.record_dispatch(run, "lp2-A-r1", 1)
        (sd / "d01_response.json").write_text(fixtures["wrong_count"], "utf-8")
        r1 = gen.process_response(run, "lp2-A-r1")
        gen.record_dispatch(run, "lp2-A-r1", 1)
        (sd / "d01_response.json").write_bytes(fixtures["good"].encode("utf-8"))
        r2 = gen.process_response(run, "lp2-A-r1")
        try:
            validate_attempt_manifest(
                sd / "d01_attempts.json", request_sha256=core_sha, response_sha256=rsha
            )
            e2e = True
        except ValueError as exc:
            e2e = f"rejected: {exc}"
        ledger_rows = [
            json.loads(x)
            for x in (run / "simulator_attempts" / "ledger.jsonl").read_text("utf-8").splitlines()
        ]
        c.expect(
            "end_to_end_reject_then_accept",
            r1.startswith("REJECTED")
            and r2.startswith("ACCEPTED")
            and e2e is True
            and (sd / "d01_response.rejected1.json").exists()
            and [r["event"] for r in ledger_rows]
            == ["dispatched", "response_rejected", "dispatched", "response_accepted"],
            first=r1,
            second=r2,
            manifest_validation=e2e,
            ledger_events=[r["event"] for r in ledger_rows],
        )
    return c.result()


# ============================================================================================
# Check 11 - tie handling
# ============================================================================================


def check_11_ties() -> dict[str, Any]:
    import buildarticle.longitudinal.evaluation_v2 as ev2
    import buildarticle.longitudinal.scientific_v2 as sci

    c = Check("11", "Tie handling: no ID tie-break anywhere in V2 metrics")
    conc = ev2.concordance({"a": [0], "b": [1]}, {"a": 0.4, "b": 0.4})
    c.expect(
        "evaluation_v2_equal_scores_half_credit",
        conc.credit == 0.5 and conc.pairs == 1 and conc.prediction_ties == 1,
        credit=conc.credit,
        pairs=conc.pairs,
    )

    def rows_for(names: tuple[str, str, str]) -> list[Any]:
        lo, hi, other = names  # lo: rate 0, hi: rate 1, tied scores; other: low score
        spec = [(lo, 0.5, 0), (hi, 0.5, 1), (other, 0.1, 0)]
        return [sci.ScoredOutcome("t", "A", "M", 1, 1, s, sc, None, y) for s, sc, y in spec]

    out = {}
    for label, names in (("tie_alpha_favours_correct", ("a", "b", "c")),
                         ("tie_alpha_favours_error", ("b", "a", "c"))):  # fmt: skip
        rows = rows_for(names)
        d = sci.day_concordances(rows)[0]
        auc = sci.within_day_auc(rows)
        pk = sci.precision_recall_at_k(rows, k=1)
        outcomes = {r.subject_id: [r.y] for r in rows}
        scores = {r.subject_id: r.score for r in rows}
        mine = tie_aware_concordance(outcomes, scores)
        idb = id_tiebreak_concordance(outcomes, scores)
        out[label] = {
            "day_concordance_credit": d.credit,
            "pairs": d.pairs,
            "own_tie_aware_credit": mine[0],
            "id_tiebreak_credit": idb,
            "auc": auc["value"],
            "precision_at_1": pk["precision_mean"],
        }
    # own expectations: pairs (hi,lo) tie 0.5; (hi,other) concordant 1 -> credit 1.5 of 2
    ok = all(
        v["day_concordance_credit"] == 1.5 == v["own_tie_aware_credit"]
        and v["pairs"] == 2
        and math.isclose(v["auc"], 0.75)
        and math.isclose(v["precision_at_1"], 0.5)
        for v in out.values()
    )
    differs = (
        out["tie_alpha_favours_correct"]["id_tiebreak_credit"]
        != out["tie_alpha_favours_error"]["id_tiebreak_credit"]
    )
    c.expect("relabelling_tied_subjects_does_not_change_metrics", ok and differs, fixtures=out)

    # random relabelling invariance on tie-heavy data
    rng = random.Random(11)
    base_rows = []
    for li in range(1, 31):
        for s in rng.sample([f"s{i:02d}" for i in range(10)], 5):
            sc = rng.choice([0.2, 0.5, 0.8])
            for _ in range(rng.randint(1, 2)):
                base_rows.append(
                    sci.ScoredOutcome("t", "A", "M", li, li, s, sc, sc, rng.choice([0, 1]))
                )
    perm = [f"s{i:02d}" for i in range(10)]
    shuffled = perm[:]
    rng.shuffle(shuffled)
    mapping = dict(zip(perm, shuffled, strict=True))
    relabelled = [replace(r, subject_id=mapping[r.subject_id]) for r in base_rows]

    def summary(rs: list[Any]) -> dict[str, Any]:
        agg = sci.aggregate_day_concordances(sci.day_concordances(rs))
        return {
            "micro": agg["micro"],
            "auc": sci.within_day_auc(rs)["value"],
            "tau": sci.rank_correlations(rs)["kendall_tau_b_mean"],
            "rho": sci.rank_correlations(rs)["spearman_rho_mean"],
            "p_at_2": sci.precision_recall_at_k(rs, k=2)["precision_mean"],
        }

    s1, s2 = summary(base_rows), summary(relabelled)
    c.expect(
        "random_relabelling_invariance",
        all(close(s1[k], s2[k], 1e-12) for k in s1),
        original=s1,
        relabelled=s2,
    )
    sources = {m.__name__: inspect.getsource(m) for m in (sci, ev2)}
    hits = {n: [w for w in ("order_by_risk", "rank_position", "ordered_subject_ids") if w in s]
            for n, s in sources.items()}  # fmt: skip
    c.expect("no_id_ranking_primitives_in_v2_metric_sources", not any(hits.values()), hits=hits)
    return c.result()


# ============================================================================================
# Check 12 - Jev ordinal semantics
# ============================================================================================


def check_12_jev_ordinal() -> dict[str, Any]:
    from buildarticle.longitudinal import staple
    from buildarticle.longitudinal.adapters.jev_adapter import (
        JevAdapter,
        JevConfig,
        MockJevTransport,
    )
    from buildarticle.longitudinal.contracts import HistorySnapshot
    from buildarticle.longitudinal.ledger_v2 import SQLiteBudgetLedger

    c = Check("12", "Jev ordinal semantics")
    c.expect("default_score_semantics_ordinal", JevConfig().score_semantics == "ORDINAL",
             observed=JevConfig().score_semantics)  # fmt: skip
    bank = staple.load_bank(LP1_RUN / "bank")
    subj = list(bank.eligible_subjects())
    tid = "lp2-A-r1"
    evs = []
    for li in (1, 2):
        for p in range(4):
            tgt = subj[(li * 3 + p) % len(subj)]
            evs.append(
                _event(tid, li, p, day_start(li) + 60 * (p + 1), tgt, (tgt,), [0, 1, 1, 0][p])
            )
    snaps = {
        "day1_empty": HistorySnapshot(tid, 1, day_start(1), tuple(subj), ()),
        "day3_history": HistorySnapshot(tid, 3, day_start(3), tuple(subj), tuple(evs)),
    }
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        ledger = SQLiteBudgetLedger(Path(tmp) / "j.sqlite3", {"JEV": 1.0}, global_cap_usd=1.0)
        for cal in (False, True):
            adapter = JevAdapter(
                MockJevTransport(), ledger, JevConfig(calendar_serialization_v2=cal)
            )
            for name, snap in snaps.items():
                label = f"{'calendar_v2' if cal else 'lp1'}/{name}"
                try:
                    rec = adapter.predict(snap)
                except Exception as exc:  # noqa: BLE001
                    open_reservations = [
                        r[0]
                        for r in _db_totals(Path(tmp) / "j.sqlite3")["rows"]
                        if r[3] == "reserved"
                    ]
                    c.expect(
                        f"predict_never_raises_{label}",
                        False,
                        raised=repr(exc)[:300],
                        ledger_reservations_left_open=len(open_reservations),
                        note="ordinal semantics not observable on this path: no record produced",
                    )
                    c.defect(
                        "src/buildarticle/longitudinal/adapters/jev_adapter.py:376 "
                        "(MockJevTransport.send) / :683 (JevAdapter._ask)",
                        "MockJevTransport reads history['lessons'][i]['x'] (compact-v2 layout) "
                        "and raises KeyError on calendar-v2 history; JevAdapter._ask catches only "
                        "TransportError/PermissionError, so predict() raises instead of "
                        "returning a FAILED record and leaves its ledger reservation open. "
                        "wiring.build_jev_adapter selects this mock with "
                        "calendar_serialization_v2=True for target-only-v2 mock runs.",
                        {
                            "config": "JevConfig(calendar_serialization_v2=True)",
                            "snapshot": "lesson-index 3 with 8 prior events",
                        },  # fmt: skip
                    )
                    continue
                c.expect(
                    f"ordinal_record_{label}",
                    rec.status == "OK"
                    and rec.score_semantics == "ORDINAL"
                    and rec.risk_by_subject is None
                    and rec.raw_scores is not None
                    and rec.document()["risk_by_subject"] is None,
                    status=rec.status,
                    score_semantics=rec.score_semantics,
                    risk_by_subject=rec.risk_by_subject,
                    n_raw_scores=len(rec.raw_scores or {}),
                )
    try:
        JevConfig(score_semantics="PROBABILITY")
        c.notes.append(
            "JevConfig still accepts score_semantics='PROBABILITY' when set explicitly; "
            "wiring.build_jev_adapter uses the ORDINAL default (not enforced by type)."
        )
    except ValueError:
        c.notes.append("JevConfig rejects PROBABILITY semantics.")
    return c.result()


# ============================================================================================
# POST-LP2 verification (run on a sealed LP2 run; every expected value recomputed here)
# ============================================================================================

LP2_FREEZE = ROOT / "data" / "manifests" / "lp2_freeze_v2.json"
OUT_POST = V2_RUN / "qa" / "post_lp2"
LP2_MODELS = ("P", "JEV", "QWEN")
BASELINE_NAMES = ("B0_null", "B1_prevalence", "B2_frequency", "B3_alpha")
WINDOW_NAMES = ("days_5", "days_10", "days_20", "full")
METRIC_TOL = 1e-9


def elapsed_of(t_seconds: int) -> int:
    return int(t_seconds) // SECONDS_PER_DAY + 1


def own_snapshot_id(
    tid: str, lesson: int, t_pred: int, subjects: Sequence[str], events: Sequence[Mapping[str, Any]]
) -> str:
    """Snapshot identity rebuilt from raw event dicts (contract ``lp-contracts-v1``)."""
    return fp(
        {
            "contract": "lp-contracts-v1",
            "trajectory_id": tid,
            "as_of_day": lesson,
            "prediction_t_seconds": t_pred,
            "eligible_subject_ids": list(subjects),
            "events": [dict(e) for e in events],
        }
    )


def own_seal(tdir: Path, stored: Mapping[str, Any]) -> dict[str, Any]:
    rows = _jsonl(tdir / "events.jsonl")
    by_day: dict[int, list[dict[str, Any]]] = defaultdict(list)
    for r in rows:
        by_day[int(r["day"])].append(r)
    tid = tdir.name
    body = {
        "seal_version": stored.get("seal_version"),
        "contract": stored.get("contract"),
        "trajectory_id": tid,
        "n_days": max(by_day),
        "n_events": len(rows),
        "meta_sha256": sha256_file(tdir / "meta.json"),
        "events_sha256": sha256_file(tdir / "events.jsonl"),
        "lessons": [
            {"day": d, "lesson_id": f"{tid}/d{d:02d}", "n_events": len(ev), "sha256": fp(ev)}
            for d, ev in sorted(by_day.items())
        ],
    }
    return {**body, "seal_id": fp(body)}


def response_schema_ok(raw: bytes, expected: Sequence[Mapping[str, Any]]) -> str | None:
    """Own strict simulator-response schema check; returns a reason or None."""
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError:
        return "not UTF-8"
    if text.startswith("﻿"):
        return "BOM"

    def unique(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
        if len({k for k, _ in pairs}) != len(pairs):
            raise ValueError("duplicate key")
        return dict(pairs)

    try:
        doc = json.loads(text, object_pairs_hook=unique)
    except ValueError as exc:
        return f"json: {exc}"
    if not isinstance(doc, dict) or set(doc) != {"responses"}:
        return "top level"
    rows = doc["responses"]
    if not isinstance(rows, list) or len(rows) != len(expected):
        return "count"
    for want, row in zip(expected, rows, strict=True):
        if not isinstance(row, dict) or set(row) != {"position", "exercise_id", "response_text"}:
            return "entry keys"
        pos = row["position"]
        if type(pos) is not int or pos != want["position"]:
            return "position"
        if row["exercise_id"] != want["exercise_id"]:
            return "exercise_id"
        txt = row["response_text"]
        if not isinstance(txt, str) or not txt.strip() or len(txt) > 600:
            return "response_text"
        if any(ord(ch) < 32 or ord(ch) == 127 for ch in txt):
            return "control char"
    return None


class Lp2:
    """Read-only view of an LP2 run directory plus its freeze."""

    def __init__(
        self, run: Path, freeze_path: Path = LP2_FREEZE, models: Sequence[str] = LP2_MODELS
    ) -> None:
        self.run = run
        self.freeze: dict[str, Any] = json.loads(freeze_path.read_text("utf-8"))
        self.tids: list[str] = list(self.freeze["lp2"]["trajectories"])
        self.meta: dict[str, dict[str, Any]] = {}
        self.events: dict[str, list[dict[str, Any]]] = {}
        self.profile: dict[str, str] = {}
        self.subjects: dict[str, list[str]] = {}
        for tid in self.tids:
            tdir = run / "trajectories" / tid
            self.meta[tid] = json.loads((tdir / "meta.json").read_text("utf-8"))
            self.events[tid] = sorted(
                _jsonl(tdir / "events.jsonl"), key=lambda e: (int(e["day"]), int(e["position"]))
            )
            self.profile[tid] = str(self.meta[tid]["profile_id"])
            self.subjects[tid] = list(self.meta[tid]["eligible_subject_ids"])
        self.n_lessons = {t: max(int(e["day"]) for e in self.events[t]) for t in self.tids}
        self.lines: dict[str, dict[str, list[dict[str, Any]]]] = {
            m: {t: self._pred_lines(m, t) for t in self.tids} for m in models
        }
        mpath = run / "analysis" / "metrics.json"
        self.metrics: dict[str, Any] | None = (
            json.loads(mpath.read_text("utf-8")) if mpath.exists() else None
        )
        self.anchors = [int(a) for a in self.freeze["historical_ablation"]["anchor_lessons"]]
        self.windows = [int(w) for w in self.freeze["historical_ablation"]["calendar_windows_days"]]

    def _pred_lines(self, model: str, tid: str) -> list[dict[str, Any]]:
        path = self.run / "predictions" / model / f"{tid}.jsonl"
        return _jsonl(path) if path.exists() else []

    def record(self, model: str, tid: str, lesson: int) -> dict[str, Any] | None:
        recs = [x["record"] for x in self.lines[model][tid] if int(x["record"]["day"]) == lesson]
        ok = [r for r in recs if r["status"] == "OK"]
        return ok[-1] if ok else (recs[-1] if recs else None)

    def lesson(self, tid: str, lesson: int) -> list[dict[str, Any]]:
        return [e for e in self.events[tid] if int(e["day"]) == lesson]

    def prefix(self, tid: str, lesson: int) -> list[dict[str, Any]]:
        return [e for e in self.events[tid] if int(e["day"]) < lesson]

    def pred_t(self, tid: str, lesson: int) -> int:
        return day_start(elapsed_of(min(int(e["t_seconds"]) for e in self.lesson(tid, lesson))))

    def window_members(self, tid: str, lesson: int, days: int) -> list[dict[str, Any]]:
        d = elapsed_of(self.pred_t(tid, lesson))
        return [
            e for e in self.prefix(tid, lesson) if d - days <= elapsed_of(e["t_seconds"]) <= d - 1
        ]

    def ablation_record(self, tid: str, lesson: int, days: int, model: str) -> Any:
        path = self.run / "ablation" / tid / f"L{lesson:02d}" / f"w{days:02d}" / f"{model}.json"
        return json.loads(path.read_text("utf-8")) if path.exists() else None


def _record_scores(rec: Mapping[str, Any]) -> tuple[dict[str, float], dict[str, float] | None]:
    raw = {str(k): float(v) for k, v in (rec.get("raw_scores") or {}).items()}
    probs = rec.get("risk_by_subject") if rec.get("score_semantics") == "PROBABILITY" else None
    return raw, ({str(k): float(v) for k, v in probs.items()} if probs else None)


def _own_baselines(
    prefix: Sequence[Mapping[str, Any]], subjects: Sequence[str]
) -> dict[str, tuple[dict[str, float], dict[str, float] | None]]:
    b = my_baselines([(e["target_subject"], e["y"]) for e in prefix], subjects)
    return {
        "B0_null": (b["null"], None),
        "B1_prevalence": (b["prevalence"], b["prevalence"]),
        "B2_frequency": (b["frequency"], b["frequency"]),
        "B3_alpha": (b["alpha"], b["alpha"]),
    }


Row = tuple[str, str, int, str, int | None, float, float | None]


def own_evaluation(rows: Sequence[Row]) -> dict[str, Any]:
    """Tie-aware subject-day concordance + clipped LL / Brier; profile, macro and micro."""
    cells: dict[tuple[str, int], dict[str, list[Any]]] = defaultdict(dict)
    prof_of: dict[str, str] = {}
    for tid, prof, lesson, subj, y, score, _p in rows:
        prof_of[tid] = prof
        cell = cells[(tid, lesson)].setdefault(subj, [score, []])
        if cell[0] != score:
            raise ValueError("inconsistent subject-day score")
        cell[1].append(y)
    per_prof: dict[str, list[float]] = defaultdict(lambda: [0.0, 0, 0])
    for (tid, _lesson), subj in cells.items():
        cr, pr, pt, _ = tie_aware_concordance(
            {s: v[1] for s, v in subj.items()}, {s: v[0] for s, v in subj.items()}
        )
        acc = per_prof[prof_of[tid]]
        acc[0] += cr
        acc[1] += pr
        acc[2] += pt
    out: dict[str, Any] = {
        "profiles": {
            p: {"credit": v[0], "pairs": v[1], "ties": v[2], "concordance": v[0] / v[1]}
            for p, v in sorted(per_prof.items())
            if v[1]
        }
    }
    vals = [v["concordance"] for v in out["profiles"].values()]
    out["macro"] = sum(vals) / len(vals) if vals else None
    tot_c, tot_p = sum(v[0] for v in per_prof.values()), sum(v[1] for v in per_prof.values())
    out["micro"] = tot_c / tot_p if tot_p else None
    out["pairs"] = tot_p
    pts = [(prof, p, y) for _t, prof, _l, _s, y, _sc, p in rows if y is not None]
    if pts and all(p is not None for _, p, _ in pts):
        out["log_loss"] = sum(log_loss_value(p, y) for _, p, y in pts) / len(pts)
        out["brier"] = sum((p - y) ** 2 for _, p, y in pts) / len(pts)
        for prof in sorted({x[0] for x in pts}):
            sel = [(p, y) for pr, p, y in pts if pr == prof]
            out["profiles"].setdefault(prof, {})["log_loss"] = sum(
                log_loss_value(p, y) for p, y in sel
            ) / len(sel)
            out["profiles"][prof]["brier"] = sum((p - y) ** 2 for p, y in sel) / len(sel)
    return out


def _cmp(c: Check, name: str, own: Any, theirs: Any, tol: float = METRIC_TOL, **ev: Any) -> None:
    ok = (own is None and theirs is None) or (
        own is not None and theirs is not None and abs(float(own) - float(theirs)) <= tol
    )
    c.expect(name, ok, own=own, analysis=theirs, **ev)


# -- check 1 -----------------------------------------------------------------------------------


def post_1_freeze(r: Lp2) -> dict[str, Any]:
    from buildarticle.longitudinal.history import TrajectoryStore

    c = Check("1", "Freeze integrity, pre-execution commit, schedule and seals")
    h = sha256_file(LP2_FREEZE)
    side = LP2_FREEZE.with_name(LP2_FREEZE.name + ".sha256").read_text("utf-8").split()[0]
    c.expect("freeze_sha256_matches_sidecar", h == side, sha256=h, sidecar=side)
    added = _git(
        "log", "--diff-filter=A", "--format=%H %cI", "--", "data/manifests/lp2_freeze_v2.json"
    ).splitlines()
    if not added:
        c.expect("freeze_committed", False, note="no commit adds the freeze file")
        return c.result()
    commit, ctime = added[-1].split()
    blob = subprocess.run(
        ["git", "show", f"{commit}:data/manifests/lp2_freeze_v2.json"],
        cwd=ROOT,
        capture_output=True,
        check=False,
    ).stdout
    later = _git("log", "--format=%H", f"{commit}..HEAD", "--", "data/manifests/lp2_freeze_v2.json")
    sim_rows = _jsonl(r.run / "simulator_attempts" / "ledger.jsonl")
    first_dispatch = min(x["at"] for x in sim_rows if x["event"] == "dispatched")
    abl_times = [
        json.loads(p.read_text("utf-8")).get("at")
        for p in (r.run / "ablation").rglob("*.json")
        if p.name in ("P.json", "JEV.json", "QWEN.json")
    ]
    first_abl = min((t for t in abl_times if t), default=None)
    t_commit = datetime.fromisoformat(ctime)
    c.expect(
        "freeze_committed_before_first_dispatch",
        hashlib.sha256(blob).hexdigest() == h
        and not later.strip()
        and t_commit < datetime.fromisoformat(first_dispatch)
        and datetime.fromisoformat(r.freeze["created_at"]) < datetime.fromisoformat(first_dispatch)
        and (first_abl is None or t_commit < datetime.fromisoformat(first_abl)),
        commit=commit,
        commit_time=ctime,
        committed_blob_equals_file=hashlib.sha256(blob).hexdigest() == h,
        later_commits_touching_freeze=later.split(),
        first_simulator_dispatch=first_dispatch,
        first_ablation_prediction=first_abl,
        freeze_created_at=r.freeze["created_at"],
    )
    sched = json.loads((r.run / "schedule" / "schedule_v1.json").read_text("utf-8"))
    sfp = json.loads((r.run / "schedule" / "schedule_v1.fingerprint.json").read_text("utf-8"))
    own = fp(sched)
    per_tid = {t: fp(sched["trajectories"][t]) for t in r.tids}
    c.expect(
        "schedule_fingerprint",
        own == sfp["schedule_sha256"] == r.freeze["agenda"]["schedule_sha256"]
        and all(per_tid[t] == r.meta[t]["schedule_fingerprint"] for t in r.tids),
        own=own,
        run_file=sfp["schedule_sha256"],
        freeze=r.freeze["agenda"]["schedule_sha256"],
        per_trajectory=per_tid,
    )
    prof_path = ROOT / r.freeze["profiles"]["path"]
    c.expect(
        "profiles_file_matches_freeze",
        sha256_file(prof_path) == r.freeze["profiles"]["file_sha256"]
        and json.loads(prof_path.read_text("utf-8")) == r.freeze["profiles"]["document"],
        file_sha256=sha256_file(prof_path),
    )
    for tid in r.tids:
        tdir = r.run / "trajectories" / tid
        stored = json.loads((tdir / "seal.json").read_text("utf-8"))
        try:
            ok_repo = TrajectoryStore.open(tdir).verify_seal() == stored
        except Exception:  # noqa: BLE001
            ok_repo = False
        mine = own_seal(tdir, stored)
        c.expect(
            f"seal_{tid}",
            ok_repo and mine == stored and stored["n_days"] == 50,
            seal_id=stored.get("seal_id"),
            repo_verify=ok_repo,
            own_recomputation=mine == stored,
            n_days=stored.get("n_days"),
            n_events=stored.get("n_events"),
        )
    return c.result()


# -- check 2 -----------------------------------------------------------------------------------


def post_2_schedule(r: Lp2) -> dict[str, Any]:
    from buildarticle.longitudinal import agenda_v2, staple

    c = Check("2", "Exogenous schedule executed as frozen")
    sched = json.loads((r.run / "schedule" / "schedule_v1.json").read_text("utf-8"))
    a_tid, d_tid = (t for p in ("A", "D") for t in r.tids if r.profile[t] == p)
    mism_ad, mism_plan, shape_bad = [], [], []
    for lesson in range(1, 51):
        keys = {
            t: [
                (int(e["position"]), e["target_subject"], e["exercise_id"], tuple(e["all_tags"]))
                for e in r.lesson(t, lesson)
            ]
            for t in (a_tid, d_tid)
        }
        if keys[a_tid] != keys[d_tid]:
            mism_ad.append(lesson)
        for t in (a_tid, d_tid):
            plan = sched["trajectories"][t][lesson - 1]
            eligible = set(r.subjects[t])
            # public history keeps only eligible tags (frozen history.public_tags rule)
            slots = [
                (
                    s["position"],
                    s["target_subject"],
                    s["exercise_id"],
                    tuple(sorted(set(s["all_tags"]) & eligible)),
                )
                for s in plan["slots"]
            ]
            if slots != keys[t] or plan["day"] != lesson:
                mism_plan.append(f"{t}/{lesson}")
            targets = [k[1] for k in keys[t]]
            counts = {s: targets.count(s) for s in set(targets)}
            if (
                len(keys[t]) != 8
                or len(counts) != 4
                or set(counts.values()) != {2}
                or set(counts) != set(plan["sampled_subjects"])
                or len({k[2] for k in keys[t]}) != 8
            ):
                shape_bad.append(f"{t}/{lesson}")
    c.expect("A_D_events_identical", not mism_ad, mismatching_lessons=mism_ad)
    c.expect(
        "events_equal_frozen_schedule",
        not mism_plan,
        mismatches=mism_plan[:10],
        tag_rule="event all_tags == schedule all_tags restricted to eligible subjects",
        public_tags_rule=r.freeze.get("historical_serialization", {}),
    )
    c.expect("4_targets_x_2_exercises_distinct", not shape_bad, bad=shape_bad[:10])
    bank = staple.load_bank(LP1_RUN / "bank")
    pa = agenda_v2.paired_exercise_agenda(
        bank, seed=int(r.freeze["agenda"]["seed"]), replica=int(r.freeze["agenda"]["replica"])
    )
    regen = [
        [(s.position, s.target_subject, s.exercise_id, tuple(s.all_tags)) for s in p.slots]
        for p in pa.plans_a
    ]
    stored = [
        [
            (s["position"], s["target_subject"], s["exercise_id"], tuple(s["all_tags"]))
            for s in p["slots"]
        ]
        for p in sched["trajectories"][a_tid]
    ]
    c.expect(
        "schedule_regenerates_from_bank_seed_replica",
        regen == stored and bank.bank_fingerprint == r.meta[a_tid]["bank_fingerprint"],
        bank_fingerprint=bank.bank_fingerprint,
    )
    return c.result()


# -- check 3 -----------------------------------------------------------------------------------


def post_3_states(r: Lp2) -> dict[str, Any]:
    c = Check("3", "Target-only state transitions in the executed run")
    doc = r.freeze["profiles"]["document"]
    feedback = bool(doc["shared"]["feedback_on_error"])
    for tid in r.tids:
        params = doc["profiles"][r.profile[tid]]
        sdir = r.run / "simulator" / tid
        s0 = json.loads((sdir / "state_d00.json").read_text("utf-8"))["subjects"]
        prev = s0
        targeted: dict[str, list[tuple[int, int]]] = defaultdict(list)
        max_diff, bad_untouched, bad_never, bad_targeted, bad_meta = 0.0, [], [], [], []
        for lesson in range(1, r.n_lessons[tid] + 1):
            st = json.loads((sdir / f"state_d{lesson:02d}.json").read_text("utf-8"))
            if st.get("day_completed") != lesson or st.get("attribution_version") != (
                "target-only-v2"
            ):
                bad_meta.append(lesson)
            cur = st["subjects"]
            evs = r.lesson(tid, lesson)
            t_day = elapsed_of(evs[0]["t_seconds"])
            outs: dict[str, list[str]] = defaultdict(list)
            for e in evs:
                if e["y"] is not None:
                    outs[e["target_subject"]].append("INCORRECT" if e["y"] else "CORRECT")
                    targeted[e["target_subject"]].append((t_day, int(e["y"])))
            for s in sorted(set(cur) | set(prev)):
                if s in outs:
                    exp = expected_subject_update(prev[s], params, t_day, outs[s], feedback)
                    for k, v in exp.items():
                        max_diff = max(max_diff, abs(float(cur[s][k]) - float(v)))
                elif cur.get(s) != prev.get(s):
                    bad_untouched.append(f"{lesson}/{s}")
            for s in cur:
                if s not in targeted and cur[s] != s0.get(s):
                    bad_never.append(f"{lesson}/{s}")
                elif s in targeted:
                    hist = targeted[s]
                    if (
                        cur[s]["last_day"] != hist[-1][0]
                        or cur[s]["attempts"] != len(hist)
                        or cur[s]["errors"] != sum(y for _, y in hist)
                    ):
                        bad_targeted.append(f"{lesson}/{s}")
            prev = cur
        c.expect(
            f"state_transitions_{tid}",
            max_diff <= 1e-12
            and not (bad_untouched or bad_never or bad_targeted or bad_meta)
            and set(s0) == set(r.subjects[tid]),
            lessons=r.n_lessons[tid],
            max_abs_diff_vs_own_update=max_diff,
            untouched_changed=bad_untouched[:10],
            never_targeted_changed=bad_never[:10],
            targeted_counter_or_last_day_mismatch=bad_targeted[:10],
            day_or_attribution_mismatch=bad_meta,
            subjects_never_targeted=sorted(set(s0) - set(targeted)),
        )
    return c.result()


# -- check 4 -----------------------------------------------------------------------------------


def post_4_attempts(r: Lp2) -> dict[str, Any]:
    from buildarticle.longitudinal.simulator.attempt_manifest_v2 import validate_attempt_manifest

    c = Check("4", "Simulator attempt ledger completeness")
    lpath = r.run / "simulator_attempts" / "ledger.jsonl"
    raw_lines = [x for x in lpath.read_text("utf-8").splitlines() if x.strip()]
    rows = [json.loads(x) for x in raw_lines]
    dup_lines = len(raw_lines) - len(set(raw_lines))
    max_attempts = int(r.freeze["simulator"]["attempt_policy"]["max_attempts_per_lesson"])
    problems: list[str] = []
    n_attempts, n_rejected, rejected_detail = 0, 0, []
    for tid in r.tids:
        sdir = r.run / "simulator" / tid
        for lesson in range(1, r.n_lessons[tid] + 1):
            tag = f"{tid}/d{lesson:02d}"
            req_path, resp_path = (
                sdir / f"d{lesson:02d}_request.json",
                sdir / f"d{lesson:02d}_response.json",
            )
            req = json.loads(req_path.read_text("utf-8"))
            resp = resp_path.read_bytes()
            rsha = hashlib.sha256(resp).hexdigest()
            mine = [x for x in rows if x.get("trajectory_id") == tid and x.get("day") == lesson]
            disp = [x for x in mine if x["event"] == "dispatched"]
            acc = [x for x in mine if x["event"] == "response_accepted"]
            rej = [x for x in mine if x["event"] == "response_rejected"]
            other = {x["event"] for x in mine} - {
                "dispatched", "response_accepted", "response_rejected", "harness_usage"
            }  # fmt: skip
            n_attempts += len(disp)
            n_rejected += len(rej)
            if len(acc) != 1 or other or len(disp) > max_attempts:
                problems.append(f"{tag}: accepted={len(acc)} other={sorted(other)} n={len(disp)}")
                continue
            if acc[0]["response_sha256"] != rsha or acc[0]["attempt"] != max(
                x["attempt"] for x in disp
            ):
                problems.append(f"{tag}: accepted sha/attempt mismatch")
            if any(x["request_core_sha256"] != req["request_core_sha256"] for x in disp):
                problems.append(f"{tag}: dispatched request differs")
            if disp[-1].get("request_file_sha256") != sha256_file(req_path):
                problems.append(f"{tag}: request file changed after dispatch")
            if response_schema_ok(resp, req["expected"]) is not None:
                problems.append(f"{tag}: accepted response fails own schema check")
            for x in rej:
                kept = sdir / str(x.get("preserved_as", ""))
                reason = (
                    response_schema_ok(kept.read_bytes(), req["expected"])
                    if kept.is_file()
                    else "missing"
                )
                rejected_detail.append(
                    {"lesson": tag, "status": x.get("status"), "own_reason": reason}
                )
                if x.get("status") != "schema_error" or reason is None or reason == "missing":
                    problems.append(f"{tag}: rejection not explained by schema ({reason})")
            man_path = sdir / f"d{lesson:02d}_attempts.json"
            man = json.loads(man_path.read_text("utf-8"))
            atts = man.get("attempts", [])
            own_ok = (
                man.get("version") == "lp-simulator-attempts-v2"
                and man.get("complete") is True
                and man.get("request_sha256") == req["request_core_sha256"]
                and [a["number"] for a in atts] == list(range(1, len(disp) + 1))
                and atts[-1]["status"] == "accepted"
                and atts[-1]["response_sha256"] == rsha
                and all(a["status"] != "accepted" for a in atts[:-1])
            )
            try:
                validate_attempt_manifest(
                    man_path, request_sha256=req["request_core_sha256"], response_sha256=rsha
                )
                repo_ok = True
            except ValueError:
                repo_ok = False
            if not (own_ok and repo_ok):
                problems.append(f"{tag}: attempts manifest invalid (own={own_ok}, repo={repo_ok})")
    c.expect(
        "every_lesson_dispatched_accepted_and_manifested",
        not problems,
        lessons=sum(r.n_lessons.values()),
        attempts=n_attempts,
        rejected=n_rejected,
        problems=problems[:15],
    )
    c.expect(
        "no_outcome_motivated_retries",
        all(d["own_reason"] not in (None, "missing") for d in rejected_detail),
        rejections=rejected_detail,
    )
    if dup_lines:
        c.notes.append(f"simulator ledger has {dup_lines} exact duplicate line(s) (harness_usage)")
    # intended vs observed, and private trace consistent with public history
    dis: dict[str, list[int]] = defaultdict(lambda: [0, 0])
    trace_bad = 0
    for tid in r.tids:
        ev = {(int(e["day"]), int(e["position"])): e for e in r.events[tid]}
        for lesson in range(1, r.n_lessons[tid] + 1):
            st = json.loads(
                (r.run / "simulator" / tid / f"state_d{lesson:02d}.json").read_text("utf-8")
            )
            for t in st["last_lesson_trace"]:
                e = ev[(int(t["day"]), int(t["position"]))]
                if t["y"] != e["y"] or t["target_subject"] != e["target_subject"]:
                    trace_bad += 1
                if t["y"] is not None:
                    dis[r.profile[tid]][1] += 1
                    dis[r.profile[tid]][0] += int(bool(t["intended_correct"]) != (t["y"] == 0))
    c.expect("private_trace_matches_public_outcomes", trace_bad == 0, mismatches=trace_bad)
    ev_dis = {
        p: {"disagreements": v[0], "assessable": v[1], "rate": v[0] / v[1]} for p, v in dis.items()
    }
    if r.metrics is None:
        c.not_verifiable(
            "intended_observed_vs_analysis", "analysis/metrics.json absent", own=ev_dis
        )
    else:
        theirs = {
            p: r.metrics["c4_v2"]["profiles"][p]["intended_observed_disagreements"] for p in dis
        }
        c.expect(
            "intended_observed_vs_analysis",
            all(theirs[p] == dis[p][0] for p in dis),
            own=ev_dis,
            analysis=theirs,
        )
    return c.result()


# -- check 5 -----------------------------------------------------------------------------------


def _history_from_request(kind: str, body: Mapping[str, Any]) -> dict[str, Any]:
    if kind == "JEV":
        return dict(body["state"]["history"])
    user = body["messages"][1]["content"]
    part = user.split("OBSERVED HISTORY (JSON, format ", 1)[1].split("\n", 1)[1]
    return dict(json.loads(part.split("\n\n", 1)[0]))


def post_5_causal(r: Lp2) -> dict[str, Any]:
    from buildarticle.longitudinal.history import HistoryAccess, TrajectoryStore

    c = Check("5", "Causal prefix of every model input")
    coverage, bad_ids, n_records = {}, [], 0
    for tid in r.tids:
        access = HistoryAccess(TrajectoryStore.open(r.run / "trajectories" / tid))
        own_ids = {
            L: own_snapshot_id(tid, L, r.pred_t(tid, L), r.subjects[tid], r.prefix(tid, L))
            for L in range(1, r.n_lessons[tid] + 1)
        }
        repo_ids = {L: access.snapshot(L).snapshot_id for L in own_ids}
        if repo_ids != own_ids:
            bad_ids.append(f"{tid}: HistoryAccess differs from own recomputation")
        for m in LP2_MODELS:
            ok_days = set()
            for line in r.lines[m][tid]:
                rec = line["record"]
                n_records += 1
                L = int(rec["day"])
                if rec["snapshot_id"] != own_ids.get(L):
                    bad_ids.append(f"{m}/{tid}/L{L}")
                if rec["status"] == "OK":
                    ok_days.add(L)
            coverage[f"{m}/{tid}"] = {"lines": len(r.lines[m][tid]), "ok_lessons": len(ok_days)}
    complete = all(v["ok_lessons"] == 50 for v in coverage.values())
    c.expect(
        "prediction_snapshot_ids_equal_own_prefix", not bad_ids, records=n_records, bad=bad_ids[:10]
    )
    if not complete:
        c.expect("full_history_coverage_50_per_model", False, coverage=coverage)
    else:
        c.expect("full_history_coverage_50_per_model", True, coverage=coverage)
    classes, problems, _ = raw_request_audit(r, r.run / "raw", ("JEV", "LLM"))
    c.expect(
        "raw_external_inputs_causal",
        not problems,
        request_classes=dict(sorted(classes.items())),
        problems=problems[:10],
    )
    return c.result()


def raw_request_audit(
    r: Lp2, raw_root: Path, kinds: Sequence[str]
) -> tuple[dict[str, int], list[str], int]:
    """Every stored external request: events strictly before the prediction instant and equal
    to the full prefix or to one frozen calendar window. Returns (classes, problems, n_legend)."""
    alias = {
        "student-" + hashlib.sha256(("lp1-alias:" + t).encode()).hexdigest()[:10]: t for t in r.tids
    }
    by_t = {t: {int(e["t_seconds"]): e for e in r.events[t]} for t in r.tids}
    classes: dict[str, int] = defaultdict(int)
    problems: list[str] = []
    n_legend = 0
    for kind in kinds:
        for path in sorted((raw_root / kind / "requests").glob("*.json")):
            body = json.loads(path.read_text("utf-8"))
            hist = _history_from_request(kind, body)
            n_legend += int("1 = ERROR" in json.dumps(hist.get("legend", {}), ensure_ascii=False))
            tid = alias.get(hist.get("student", ""))
            if tid is None:
                problems.append(f"{kind}/{path.name}: unknown student alias")
                continue
            L, T = int(hist["prediction_lesson_index"]), int(hist["prediction_timestamp_seconds"])
            codes = hist["subject_codes"]
            stamps = set()
            for les in hist["lessons"]:
                if les["lesson_index"] >= L or les["elapsed_day"] >= hist["prediction_elapsed_day"]:
                    problems.append(f"{kind}/{path.name}: lesson at/after prediction")
                for ev in les["events"]:
                    ts = int(ev["timestamp_seconds"])
                    e = by_t[tid].get(ts)
                    if (
                        ts >= T
                        or e is None
                        or e["y"] != ev["outcome"]
                        or codes[ev["target"]] != e["target_subject"]
                    ):
                        problems.append(f"{kind}/{path.name}: event {ts} not a valid prefix event")
                    stamps.add(ts)
            if r.pred_t(tid, L) != T:
                problems.append(f"{kind}/{path.name}: prediction instant differs")
            if stamps == {int(e["t_seconds"]) for e in r.prefix(tid, L)}:
                classes[f"{kind}/full"] += 1
            else:
                hit = [
                    w
                    for w in r.windows
                    if stamps == {int(e["t_seconds"]) for e in r.window_members(tid, L, w)}
                ]
                if hit and L in r.anchors:
                    classes[f"{kind}/window_{hit[0]}"] += 1
                else:
                    problems.append(f"{kind}/{path.name}: history neither prefix nor window")
    return dict(classes), problems, n_legend


# -- check 6 -----------------------------------------------------------------------------------


def post_6_ablation(r: Lp2) -> dict[str, Any]:
    c = Check("6", "Ablation window isolation")
    problems: list[str] = []
    files = defaultdict(int)
    for tid in r.tids:
        for L in r.anchors:
            adir = r.run / "ablation" / tid / f"L{L:02d}"
            tg = json.loads((adir / "targets.json").read_text("utf-8"))
            d, t_pred = elapsed_of(r.pred_t(tid, L)), r.pred_t(tid, L)
            prefix = r.prefix(tid, L)
            own_targets = [
                {"event_id": e["event_id"], "subject_id": e["target_subject"],
                 "t_seconds": int(e["t_seconds"]), "y": e["y"]}
                for e in r.lesson(tid, L)
            ]  # fmt: skip
            full_id = own_snapshot_id(tid, L, t_pred, r.subjects[tid], prefix)
            if (
                tg["targets"] != own_targets
                or tg["full_prefix_event_ids"] != [e["event_id"] for e in prefix]
                or tg["full_prefix_snapshot_id"] != full_id
                or tg["elapsed_day"] != d
                or tg["prediction_t_seconds"] != t_pred
                or tg["lesson_index"] != L
            ):
                problems.append(f"{tid}/L{L}: targets.json differs from own recomputation")
            for m in LP2_MODELS:
                rec = r.record(m, tid, L)
                if rec is not None and rec["snapshot_id"] != full_id:
                    problems.append(f"{tid}/L{L}: main {m} snapshot differs from full control")
            target_ids = {t["event_id"] for t in own_targets}
            for w in r.windows:
                wdir = adir / f"w{w:02d}"
                win = json.loads((wdir / "window.json").read_text("utf-8"))
                members = r.window_members(tid, L, w)
                ids = [e["event_id"] for e in members]
                sid = own_snapshot_id(tid, L, t_pred, r.subjects[tid], members)
                if (
                    win["member_event_ids"] != ids
                    or win["n_events"] != len(ids)
                    or list(win["admissible_elapsed_days"]) != [d - w, d - 1]
                    or win["snapshot_id"] != sid
                    or win["days"] != w
                    or target_ids & set(win["member_event_ids"])
                ):
                    problems.append(f"{tid}/L{L}/w{w}: window differs from own recomputation")
                for m in LP2_MODELS:
                    doc = r.ablation_record(tid, L, w, m)
                    if doc is None:
                        continue
                    files[m] += 1
                    if doc["snapshot_id"] != sid or doc["record"]["snapshot_id"] != sid:
                        problems.append(f"{tid}/L{L}/w{w}/{m}: snapshot differs from window")
    complete = all(files[m] == 36 for m in LP2_MODELS)
    c.expect("windows_targets_and_inputs_isolated", not problems, problems=problems[:15])
    c.expect("ablation_files_36_per_model", complete, files=dict(files))
    return c.result()


# -- checks 7 / 8 ------------------------------------------------------------------------------


def _main_rows(r: Lp2) -> dict[str, list[Row]]:
    rows: dict[str, list[Row]] = defaultdict(list)
    for tid in r.tids:
        prof = r.profile[tid]
        for L in range(1, r.n_lessons[tid] + 1):
            evs = r.lesson(tid, L)
            scored = dict(_own_baselines(r.prefix(tid, L), r.subjects[tid]))
            for m in LP2_MODELS:
                rec = r.record(m, tid, L)
                if rec is not None and rec["status"] == "OK":
                    scored[m] = _record_scores(rec)
            for name, (sc, pr) in scored.items():
                for e in evs:
                    s = e["target_subject"]
                    rows[name].append(
                        (tid, prof, L, s, e["y"], sc[s], None if pr is None else pr[s])
                    )
    return rows


def _check_frozen_baseline_params(c: Check, r: Lp2) -> None:
    b = r.freeze["baselines"]
    c.expect(
        "frozen_baseline_parameters_equal_script",
        float(b["B2_frequency"]["strength"]) == B2_K
        and float(b["B3_alpha"]["m"]) == B3_M
        and float(b["B3_alpha"]["prior"]) == PRIOR_P,
        freeze=b,
    )


def post_7_metrics(r: Lp2) -> dict[str, Any]:
    c = Check("7", "Independent recomputation of primary and probabilistic metrics")
    _check_frozen_baseline_params(c, r)
    rows = _main_rows(r)
    own = {name: own_evaluation(rows[name]) for name in (*LP2_MODELS, *BASELINE_NAMES)}
    summary = {
        name: {
            "micro": v["micro"],
            "macro": v["macro"],
            "pairs": v["pairs"],
            **{f"conc_{p}": x.get("concordance") for p, x in v["profiles"].items()},
            "log_loss": v.get("log_loss"),
            "brier": v.get("brier"),
        }
        for name, v in own.items()
    }
    c.expect(
        "own_recomputation_complete",
        all(len(rows[m]) == len(rows["B0_null"]) for m in LP2_MODELS),
        rows_per_model={k: len(v) for k, v in rows.items()},
        own=summary,
    )
    if r.metrics is None:
        c.not_verifiable("comparison_with_analysis", "analysis/metrics.json absent")
        c.forced = NV
        return c.result()
    for name, v in own.items():
        m = r.metrics["main"][name]
        conc = m["concordance"]
        _cmp(c, f"{name}_micro", v["micro"], conc["micro"])
        _cmp(c, f"{name}_macro", v["macro"], conc["macro"])
        for p in ("A", "D"):
            _cmp(
                c,
                f"{name}_{p}",
                v["profiles"][p]["concordance"],
                conc["profile_contributions"][p]["pooled_within_profile"],
                pairs=v["profiles"][p]["pairs"],
            )
        prob = m["probabilistic"]
        if name == "JEV" or name == "B0_null":
            c.expect(
                f"{name}_probabilistic_not_applicable",
                prob.get("status") == "NOT_APPLICABLE" and "log_loss" not in v,
                analysis_status=prob.get("status"),
            )
            continue
        _cmp(c, f"{name}_log_loss", v.get("log_loss"), prob.get("log_loss"))
        _cmp(c, f"{name}_brier", v.get("brier"), prob.get("brier"))
        for p in ("A", "D"):
            agg = m["probabilistic_aggregation"]["profile_macro"][p]
            _cmp(c, f"{name}_{p}_log_loss", v["profiles"][p]["log_loss"], agg["log_loss"])
            _cmp(c, f"{name}_{p}_brier", v["profiles"][p]["brier"], agg["brier"])
    return c.result()


def post_8_ablation_metrics(r: Lp2) -> dict[str, Any]:
    c = Check("8", "Ablation metric recomputation per window and model")
    own: dict[str, dict[str, Any]] = {}
    missing: dict[str, int] = defaultdict(int)
    for wname in WINDOW_NAMES:
        rows: dict[str, list[Row]] = defaultdict(list)
        for tid in r.tids:
            prof = r.profile[tid]
            for L in r.anchors:
                if wname == "full":
                    prefix = r.prefix(tid, L)
                else:
                    prefix = r.window_members(tid, L, int(wname.split("_")[1]))
                scored = dict(_own_baselines(prefix, r.subjects[tid]))
                for m in LP2_MODELS:
                    if wname == "full":
                        rec = r.record(m, tid, L)
                    else:
                        doc = r.ablation_record(tid, L, int(wname.split("_")[1]), m)
                        rec = None if doc is None else doc["record"]
                    if rec is None or rec["status"] != "OK":
                        missing[f"{wname}/{m}"] += 1
                        continue
                    scored[m] = _record_scores(rec)
                for name, (sc, pr) in scored.items():
                    for e in r.lesson(tid, L):
                        s = e["target_subject"]
                        rows[name].append(
                            (tid, prof, L, s, e["y"], sc[s], None if pr is None else pr[s])
                        )
        own[wname] = {
            name: own_evaluation(rows[name])["micro"] if rows[name] else None
            for name in (*LP2_MODELS, *BASELINE_NAMES)
        }
    c.expect("own_ablation_recomputation", not missing, missing=dict(missing), own=own)
    if r.metrics is None:
        c.not_verifiable("comparison_with_analysis", "analysis/metrics.json absent")
        c.forced = NV
        return c.result()
    for wname, per in own.items():
        for name, value in per.items():
            ev = r.metrics["historical_ablation"]["windows"][wname][name]["evaluation"]
            _cmp(
                c,
                f"{wname}/{name}_micro",
                value,
                None if ev is None else ev["concordance"]["micro"],
            )
    return c.result()


# -- check 9 -----------------------------------------------------------------------------------


def own_c4(r: Lp2) -> dict[str, Any]:
    cfg = r.freeze["c4_v2"]
    lo, hi = (int(x) for x in cfg["short_gap_days"])
    long_min, min_cell = int(cfg["long_gap_min_days"]), int(cfg["min_assessable_per_cell"])
    recs: list[tuple[str, int, int | None, int | None, int]] = []
    for tid in r.tids:
        last: dict[str, int] = {}
        depth: dict[str, int] = defaultdict(int)
        for L in range(1, r.n_lessons[tid] + 1):
            evs = r.lesson(tid, L)
            d = elapsed_of(evs[0]["t_seconds"])
            for e in evs:
                s = e["target_subject"]
                recs.append(
                    (r.profile[tid], L, None if s not in last else d - last[s], e["y"], depth[s])
                )
            for e in evs:
                if e["y"] is not None:
                    last[e["target_subject"]] = d
                    depth[e["target_subject"]] += 1

    def rate(sel: list[tuple[str, int, int | None, int | None, int]]) -> tuple[float | None, int]:
        ys = [x[3] for x in sel if x[3] is not None]
        return (sum(ys) / len(ys) if ys else None), len(ys)

    out: dict[str, Any] = {"profiles": {}}
    support = True
    for p in ("A", "D"):
        sub = [x for x in recs if x[0] == p]
        short = [x for x in sub if x[2] is not None and lo <= x[2] <= hi]
        long_ = [x for x in sub if x[2] is not None and x[2] >= long_min]
        first = [x for x in sub if x[2] is None]
        (rs, ns), (rl, nl), (rf, nf) = rate(short), rate(long_), rate(first)
        support &= min(ns, nl) >= min_cell
        strata = {}
        for period in ("1-25", "26-50"):
            for dep in ("1-3", "4+"):

                def keep(x: Any, period: str = period, dep: str = dep) -> bool:
                    return (x[1] <= 25) == (period == "1-25") and (x[4] <= 3) == (dep == "1-3")

                s_r, _ = rate([x for x in short if keep(x)])
                l_r, _ = rate([x for x in long_ if keep(x)])
                strata[f"{period}|{dep}"] = None if s_r is None or l_r is None else l_r - s_r
        out["profiles"][p] = {
            "short_rate": rs, "short_n": ns, "long_rate": rl, "long_n": nl,
            "first_rate": rf, "first_n": nf, "overall": rate(sub),
            "F": None if rs is None or rl is None else rl - rs, "strata": strata,
        }  # fmt: skip
    fa, fd = out["profiles"]["A"]["F"], out["profiles"]["D"]["F"]
    inter = None if fa is None or fd is None else fd - fa
    diffs = [
        out["profiles"]["D"]["strata"][k] - out["profiles"]["A"]["strata"][k]
        for k in out["profiles"]["A"]["strata"]
        if out["profiles"]["A"]["strata"][k] is not None
        and out["profiles"]["D"]["strata"][k] is not None
    ]
    strat = sum(diffs) / len(diffs) if diffs else None
    if not support or inter is None:
        verdict = "NOT_EVALUABLE"
    elif (
        inter >= float(cfg["min_relevant_interaction"])
        and fd is not None
        and fd >= float(cfg["min_F_D"])
        and strat is not None
        and strat > 0
    ):
        verdict = "MET"
    elif inter < 0 or (fd is not None and fd <= 0):
        verdict = "NOT_MET"
    else:
        verdict = "INCONCLUSIVE"
    out.update(
        {"F_A": fa, "F_D": fd, "I": inter, "I_stratified": strat, "support_ok": support,
         "verdict": verdict, "rule": cfg["verdict_rule"]}
    )  # fmt: skip
    return out


def post_9_c4(r: Lp2) -> dict[str, Any]:
    c = Check("9", "C4-V2 forgetting contrast and frozen verdict")
    own = own_c4(r)
    ranges = r.freeze["c4_v2"]["plausible_prevalence_ranges"]
    c.expect(
        "own_c4_computed",
        own["F_A"] is not None and own["F_D"] is not None,
        **{k: v for k, v in own.items() if k != "rule"},
        prevalence_in_plausible_range={
            p: ranges[p][0] <= own["profiles"][p]["overall"][0] <= ranges[p][1] for p in ranges
        },
    )
    if r.metrics is None:
        c.not_verifiable("comparison_with_analysis", "analysis/metrics.json absent")
        c.forced = NV
        return c.result()
    m = r.metrics["c4_v2"]
    _cmp(c, "F_A", own["F_A"], m["F_A"])
    _cmp(c, "F_D", own["F_D"], m["F_D"])
    _cmp(c, "I_forgetting", own["I"], m["I_forgetting"])
    _cmp(c, "I_stratified", own["I_stratified"], m["I_stratified_period_x_depth"])
    for p in ("A", "D"):
        mp_ = m["profiles"][p]
        o = own["profiles"][p]
        c.expect(
            f"support_{p}",
            (o["short_n"], o["long_n"], o["first_n"])
            == (mp_["short"]["n"], mp_["long"]["n"], mp_["first_exposure"]["n"]),
            own=[o["short_n"], o["long_n"], o["first_n"]],
            analysis=[mp_["short"]["n"], mp_["long"]["n"], mp_["first_exposure"]["n"]],
        )
    c.expect(
        "verdict",
        own["verdict"] == m["verdict"] and own["support_ok"] == m["support_ok"],
        own=own["verdict"],
        analysis=m["verdict"],
    )
    return c.result()


# -- check 10 ----------------------------------------------------------------------------------


def _cost(rec: Mapping[str, Any]) -> float | None:
    u = rec.get("usage") or {}
    if u.get("cost_usd_observed") is not None:
        return float(u["cost_usd_observed"])
    if u.get("cost_usd_estimated") is not None:
        return float(u["cost_usd_estimated"])
    return None


def post_10_costs(r: Lp2) -> dict[str, Any]:
    import sqlite3

    c = Check("10", "Shared cost ledger consistency")
    path = Path(ROOT / r.freeze["budget"]["ledger_path"])
    db = sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)
    try:
        rows = db.execute(
            "SELECT key, component, reserved, status, charged FROM reservations"
        ).fetchall()
        cfg = json.loads(db.execute("SELECT value FROM config WHERE id=1").fetchone()[0])
        binds = dict(
            db.execute("SELECT key, MIN(at) FROM events WHERE kind='bind_run' GROUP BY key")
        )
        reserve_at = dict(
            db.execute("SELECT key, MIN(at) FROM events WHERE kind='reserve' GROUP BY key")
        )
    finally:
        db.close()
    # Each bound run directory: the snapshot ids and trajectories its records can claim.
    run_snaps: dict[str, set[str]] = {}
    run_tids: dict[str, set[str]] = {}
    run_records: dict[str, list[tuple[str, Mapping[str, Any]]]] = {}
    for rk in binds:
        rdir = ROOT / rk
        label = rdir.name
        snaps: set[str] = set()
        recs: list[tuple[str, Mapping[str, Any]]] = []
        tids: set[str] = set()
        for pf in sorted((rdir / "predictions").glob("*/*.jsonl")):
            for line in _jsonl(pf):
                snaps.add(line["record"]["snapshot_id"])
                recs.append((pf.parent.name, line["record"]))
                tids.add(line["record"]["trajectory_id"])
        for pf in (
            sorted((rdir / "ablation").rglob("*.json")) if (rdir / "ablation").exists() else []
        ):
            if pf.name in ("JEV.json", "QWEN.json", "P.json"):
                doc = json.loads(pf.read_text("utf-8"))
                snaps.add(doc["snapshot_id"])
                recs.append((pf.stem, doc["record"]))
        tdirs = (
            sorted((rdir / "trajectories").iterdir()) if (rdir / "trajectories").exists() else []
        )
        for tdir in tdirs:  # also every prefix of the run's own trajectories (smoke has no records)
            meta = json.loads((tdir / "meta.json").read_text("utf-8"))
            evs = sorted(
                _jsonl(tdir / "events.jsonl"), key=lambda e: (int(e["day"]), int(e["position"]))
            )
            tids.add(tdir.name)
            for L in range(1, max((int(e["day"]) for e in evs), default=0) + 2):
                pre = [e for e in evs if int(e["day"]) < L]
                subj = meta["eligible_subject_ids"]
                snaps.add(own_snapshot_id(tdir.name, L, day_start(L), subj, pre))
                for n in range(1, L if not recs else 1):  # record-less runs (smoke): all windows
                    win = [e for e in pre if elapsed_of(e["t_seconds"]) >= L - n]
                    snaps.add(own_snapshot_id(tdir.name, L, day_start(L), subj, win))
        run_snaps[label], run_tids[label], run_records[label] = snaps, tids, recs
    bind_label = {Path(rk).name: at for rk, at in binds.items()}

    def latest_bound(cands: Sequence[str], at: str | None) -> str:
        ok = [x for x in cands if at is None or bind_label[x] <= at]
        return max(ok, key=lambda x: bind_label[x]) if ok else "unattributed"

    def attribute(key: str, comp: str) -> str:
        parts = key.split("/")
        at = reserve_at.get(key)
        if comp == "QWEN" and len(parts) > 2:
            tid = parts[2]
            if tid.startswith(("lp1-", "lpr3-")):
                return f"llm_dev/{parts[1]}"
            return latest_bound([x for x in run_tids if tid in run_tids[x]], at)
        if comp == "JEV" and len(parts) > 1:
            return latest_bound([x for x in run_snaps if parts[1] in run_snaps[x]], at)
        return "unattributed"

    c.notes.append(
        "Attribution: QWEN keys by trajectory id (lp1-/lpr3- = llm_dev variant); JEV keys by "
        "snapshot id, and when several bound runs share it (V2 and the V2.1 copy), by the most "
        "recent run binding not later than the reservation time (second resolution)."
    )

    ledger: dict[tuple[str, str], list[float]] = defaultdict(lambda: [0.0, 0, 0])
    open_keys, committed = [], 0
    for key, comp, reserved, status, charged in rows:
        run = attribute(key, comp)
        acc = ledger[(run, comp)]
        if status == "settled":
            acc[0] += charged / 1e9
            acc[1] += 1
            committed += charged
        elif status == "reserved":
            acc[2] += 1
            open_keys.append(key)
            committed += reserved
    records: dict[tuple[str, str], list[float]] = defaultdict(lambda: [0.0, 0, 0])
    for label, recs in run_records.items():
        for model, rec in recs:
            if model not in ("JEV", "QWEN"):
                continue
            cost = _cost(rec)
            acc = records[(label, model)]
            acc[1] += 1
            if cost is None:
                acc[2] += 1
            else:
                acc[0] += cost
    for vdir in sorted((V2_RUN / "llm_dev").iterdir()):
        pf = vdir / "predictions.jsonl"
        if not pf.exists():
            continue
        for line in _jsonl(pf):
            cost = _cost(line["record"])
            acc = records[(f"llm_dev/{vdir.name}", "QWEN")]
            acc[1] += 1
            if cost is None:
                acc[2] += 1
            else:
                acc[0] += cost
    table = {}
    for key in sorted(set(ledger) | set(records)):
        lg, rc = ledger.get(key, [0.0, 0, 0]), records.get(key)
        table[f"{key[0]}|{key[1]}"] = {
            "ledger_settled_usd": lg[0],
            "ledger_settled_n": lg[1],
            "ledger_open_n": lg[2],
            "records_usd": None if rc is None else rc[0],
            "records_n": None if rc is None else rc[1],
            "records_unknown_cost_n": None if rc is None else rc[2],
        }
    mismatch = [
        k
        for k, v in table.items()
        if v["records_usd"] is not None
        and abs(v["ledger_settled_usd"] - v["records_usd"]) > 1e-9 * max(1, v["ledger_settled_n"])
    ]
    c.expect("ledger_vs_record_costs_per_run", not mismatch, mismatches=mismatch, table=table)
    no_records = [k for k, v in table.items() if v["records_usd"] is None]
    if no_records:
        c.notes.append("Ledger-only (no prediction records to reconcile): " + ", ".join(no_records))
    c.expect("no_open_reservations", not open_keys, open_keys=open_keys)
    caps = {k: v / 1e9 for k, v in cfg["caps"].items() if v}
    per_comp = defaultdict(float)
    for (_run, comp), v in ledger.items():
        per_comp[comp] += v[0]
    c.expect(
        "committed_within_caps",
        committed <= int(cfg["global"]) <= 3_000_000_000
        and all(per_comp[k] <= caps[k] + 1e-12 for k in per_comp),
        global_committed_usd=committed / 1e9,
        global_cap_usd=int(cfg["global"]) / 1e9,
        settled_by_component=dict(per_comp),
        caps=caps,
    )
    return c.result()


# -- check 11 ----------------------------------------------------------------------------------


def post_11_parallel(r: Lp2) -> dict[str, Any]:
    from buildarticle.longitudinal.adapters.p_adapter import PAdapter
    from buildarticle.longitudinal.history import HistoryAccess, TrajectoryStore

    c = Check("11", "P sequential re-run equals stored parallel replay")
    adapter = PAdapter(attribution_version="target-only-v2", measure_memory=False)
    a_tid, d_tid = (t for p in ("A", "D") for t in r.tids if r.profile[t] == p)
    picks = [(a_tid, L) for L in (1, 10, 20, 30, 50)] + [(d_tid, L) for L in (5, 15, 25, 40, 50)]
    results = {}
    ok_all = True
    for tid, L in picks:
        snap = HistoryAccess(TrajectoryStore.open(r.run / "trajectories" / tid)).snapshot(L)
        rec = adapter.predict(snap)
        stored = r.record("P", tid, L)
        same = (
            stored is not None
            and rec.status == "OK"
            and rec.snapshot_id == stored["snapshot_id"]
            and dict(rec.raw_scores or {}) == {k: float(v) for k, v in stored["raw_scores"].items()}
            and list(rec.ordered_subject_ids) == list(stored["ordered_subject_ids"])
        )
        ok_all &= same
        results[f"{tid}/L{L}"] = same
    c.expect("bit_identical_raw_scores", ok_all, snapshots=results)
    return c.result()


# -- check 12 ----------------------------------------------------------------------------------

LP2_FREEZE_V21 = ROOT / "data" / "manifests" / "lp2_freeze_v2_1_jev.json"


def _jev_rows(q: Lp2, r: Lp2) -> list[Row]:
    rows: list[Row] = []
    for tid in r.tids:
        for L in range(1, r.n_lessons[tid] + 1):
            rec = q.record("JEV", tid, L)
            if rec is None or rec["status"] != "OK":
                continue
            sc, pr = _record_scores(rec)
            for e in r.lesson(tid, L):
                s = e["target_subject"]
                rows.append(
                    (tid, r.profile[tid], L, s, e["y"], sc[s], None if pr is None else pr[s])
                )
    return rows


def post_12_jev_v21(r: Lp2) -> dict[str, Any]:
    import sqlite3

    c = Check("12", "Post-hoc Jev V2.1 rerun on copied sealed trajectories")
    if not LP2_FREEZE_V21.exists():
        c.not_verifiable("v21_freeze_present", f"missing {LP2_FREEZE_V21}")
        return c.result()
    v21 = json.loads(LP2_FREEZE_V21.read_text("utf-8"))
    rd = ROOT / v21["lp2"]["run_dir"]
    h = sha256_file(LP2_FREEZE_V21)
    side = LP2_FREEZE_V21.with_name(LP2_FREEZE_V21.name + ".sha256").read_text("utf-8").split()[0]
    added = _git(
        "log", "--diff-filter=A", "--format=%H %cI", "--", "data/manifests/lp2_freeze_v2_1_jev.json"
    ).splitlines()
    commit, ctime = added[-1].split() if added else (None, None)
    ledger_path = ROOT / r.freeze["budget"]["ledger_path"]
    db = sqlite3.connect(ledger_path.resolve().as_uri() + "?mode=ro", uri=True)
    try:
        bind = db.execute(
            "SELECT MIN(at) FROM events WHERE kind='bind_run' AND key=?", (v21["lp2"]["run_dir"],)
        ).fetchone()[0]
    finally:
        db.close()
    bind_dt = None if bind is None else datetime.fromisoformat(bind).replace(tzinfo=UTC)
    c.expect(
        "v21_freeze_integrity_and_timing",
        h == side
        and v21.get("parent_freeze_sha256") == sha256_file(LP2_FREEZE)
        and v21.get("post_hoc") is True
        and ctime is not None
        and bind_dt is not None
        and datetime.fromisoformat(ctime) < bind_dt,
        sha256=h,
        sidecar=side,
        parent_matches_v2=v21.get("parent_freeze_sha256") == sha256_file(LP2_FREEZE),
        post_hoc=v21.get("post_hoc"),
        commit=commit,
        commit_time=ctime,
        v21_run_bound_in_ledger_at_utc=bind,
        label=v21.get("labels"),
    )
    # (a) copied trajectories byte-identical and seals verify
    ident: dict[str, Any] = {}
    for tid in r.tids:
        a, b = r.run / "trajectories" / tid, rd / "trajectories" / tid
        same = {
            fn: (b / fn).exists() and sha256_file(a / fn) == sha256_file(b / fn)
            for fn in ("events.jsonl", "meta.json", "seal.json")
        }
        stored = json.loads((b / "seal.json").read_text("utf-8"))
        ident[tid] = {
            **same,
            "own_seal_ok": own_seal(b, stored) == stored,
            "seal_id": stored["seal_id"],
        }
    c.expect(
        "copied_trajectories_byte_identical",
        all(all(v for k, v in x.items() if k != "seal_id") for x in ident.values()),
        trajectories=ident,
    )
    # (b) identical snapshot ids (main + ablation), coverage, ordinal semantics
    q = Lp2(rd, LP2_FREEZE_V21, models=("JEV",))
    bad, sem_bad, cov = [], 0, {}
    for tid in r.tids:
        own_ids = {
            L: own_snapshot_id(tid, L, r.pred_t(tid, L), r.subjects[tid], r.prefix(tid, L))
            for L in range(1, r.n_lessons[tid] + 1)
        }
        ok_days = set()
        for line in q.lines["JEV"][tid]:
            rec = line["record"]
            L = int(rec["day"])
            v2 = r.record("JEV", tid, L)
            if (
                rec["snapshot_id"] != own_ids[L]
                or v2 is None
                or v2["snapshot_id"] != rec["snapshot_id"]
            ):
                bad.append(f"{tid}/L{L}")
            if rec["score_semantics"] != "ORDINAL" or rec["risk_by_subject"] is not None:
                sem_bad += 1
            if rec["status"] == "OK":
                ok_days.add(L)
        cov[tid] = len(ok_days)
    abl_files, abl_bad = 0, []
    for tid in r.tids:
        for L in r.anchors:
            for w in r.windows:
                doc = q.ablation_record(tid, L, w, "JEV")
                if doc is None:
                    continue
                abl_files += 1
                members = r.window_members(tid, L, w)
                sid = own_snapshot_id(tid, L, r.pred_t(tid, L), r.subjects[tid], members)
                if doc["snapshot_id"] != sid or doc["record"]["snapshot_id"] != sid:
                    abl_bad.append(f"{tid}/L{L}/w{w}")
    c.expect(
        "v21_snapshot_ids_identical_to_v2",
        not bad and not abl_bad and all(v == 50 for v in cov.values()) and abl_files == 36,
        full_history_ok_lessons=cov,
        ablation_files=abl_files,
        mismatching=bad[:10] + abl_bad[:10],
    )
    c.expect("v21_jev_ordinal_no_probabilities", sem_bad == 0, violations=sem_bad)
    classes, problems, n_legend = raw_request_audit(r, rd / "raw", ("JEV",))
    n_req = sum(classes.values()) + len(problems)
    c.expect(
        "v21_raw_requests_causal_and_carry_outcome_legend",
        not problems and n_legend == n_req and n_req > 0,
        request_classes=classes,
        requests_with_outcome_legend=n_legend,
        problems=problems[:10],
    )
    # (c) V2.1 Jev concordance recomputed, V2 Jev kept alongside
    v21_eval = own_evaluation(_jev_rows(q, r))
    v2_eval = own_evaluation(_jev_rows(r, r))

    def brief(ev: Mapping[str, Any]) -> dict[str, Any]:
        return {
            "micro": ev["micro"],
            "macro": ev["macro"],
            "pairs": ev["pairs"],
            **{p: ev["profiles"][p]["concordance"] for p in ev["profiles"]},
        }

    c.expect(
        "own_v21_and_v2_jev_concordance",
        v21_eval["pairs"] == v2_eval["pairs"] > 0,
        v21=brief(v21_eval),
        v2_as_measured=brief(v2_eval),
    )
    mpath = rd / "analysis" / "metrics.json"
    if not mpath.exists():
        c.not_verifiable("v21_vs_analysis", f"missing {mpath}")
        return c.result()
    m = json.loads(mpath.read_text("utf-8"))
    conc = m["main"]["JEV"]["concordance"]
    _cmp(c, "v21_JEV_micro", v21_eval["micro"], conc["micro"])
    _cmp(c, "v21_JEV_macro", v21_eval["macro"], conc["macro"])
    for p in ("A", "D"):
        _cmp(
            c,
            f"v21_JEV_{p}",
            v21_eval["profiles"][p]["concordance"],
            conc["profile_contributions"][p]["pooled_within_profile"],
        )
    for w in r.windows:
        rows: list[Row] = []
        for tid in r.tids:
            for L in r.anchors:
                doc = q.ablation_record(tid, L, w, "JEV")
                if doc is None or doc["record"]["status"] != "OK":
                    continue
                sc, _ = _record_scores(doc["record"])
                for e in r.lesson(tid, L):
                    s = e["target_subject"]
                    rows.append((tid, r.profile[tid], L, s, e["y"], sc[s], None))
        ev = m["historical_ablation"]["windows"][f"days_{w}"]["JEV"]["evaluation"]
        _cmp(
            c,
            f"v21_days_{w}/JEV_micro",
            own_evaluation(rows)["micro"] if rows else None,
            None if ev is None else ev["concordance"]["micro"],
        )
    return c.result()


POST_LP2_CHECKS: tuple[Callable[[Lp2], dict[str, Any]], ...] = (
    post_1_freeze,
    post_2_schedule,
    post_3_states,
    post_4_attempts,
    post_5_causal,
    post_6_ablation,
    post_7_metrics,
    post_8_ablation_metrics,
    post_9_c4,
    post_10_costs,
    post_11_parallel,
    post_12_jev_v21,
)


# ============================================================================================
# Driver
# ============================================================================================

PRE_FREEZE_CHECKS: tuple[Callable[[], dict[str, Any]], ...] = (
    check_1_lp1_integrity,
    check_2_lp1_concordance,
    check_3_target_only,
    check_4_calendar,
    check_5_baselines,
    check_6_aggregation,
    check_7_agenda,
    check_8_isolation,
    check_9_budget_ledger,
    check_10_attempt_ledger,
    check_11_ties,
    check_12_jev_ordinal,
)


def _git(*args: str) -> str:
    try:
        return subprocess.run(
            ["git", *args], cwd=ROOT, capture_output=True, text=True, check=False
        ).stdout.strip()
    except OSError:
        return ""


def run_checks(checks: Sequence[Callable[..., dict[str, Any]]], *args: Any) -> list[dict[str, Any]]:
    out = []
    for fn in checks:
        t0 = time.perf_counter()
        try:
            res = fn(*args)
        except Exception as exc:  # noqa: BLE001
            cid = fn.__name__.split("_")[1]
            res = {
                "id": cid,
                "title": fn.__name__,
                "status": FAIL,
                "n_items": 0,
                "n_failed": 1,
                "n_not_verifiable": 0,
                "items": [],
                "defects": [],
                "notes": [],
                "harness_error": "".join(traceback.format_exception(exc))[-3000:],
            }
        res["seconds"] = round(time.perf_counter() - t0, 2)
        print(f"[{res['status']}] {res['id']}: {res['title']} ({res['seconds']} s)", flush=True)
        out.append(res)
    return out


def _short(item: Mapping[str, Any]) -> str:
    keys = [k for k in item if k not in ("name", "ok")]
    parts = []
    for k in keys[:4]:
        v = item[k]
        if isinstance(v, float):
            v = f"{v:.10g}"
        elif isinstance(v, dict | list):
            v = json.dumps(v, ensure_ascii=False)
            v = v if len(v) <= 90 else v[:87] + "..."
        parts.append(f"{k}={v}")
    return "; ".join(parts)


STATUS_PT = {PASS: "APROVADO", FAIL: "REPROVADO", NV: "NÃO VERIFICÁVEL"}


def render_markdown(report: Mapping[str, Any]) -> str:
    lines = [
        f"# LP-R — QA independente (WQA), etapa {report.get('stage_title_ptbr', 'pré-freeze')}",
        "",
        f"Gerado em {report['generated_utc']} sobre o HEAD `{report['git_head'][:12]}` "
        "(árvore de trabalho com alterações não commitadas; ver JSON). Todas as expectativas "
        "foram recalculadas com fórmulas próprias de `scripts/lpr_independent_qa.py`; o código "
        "do repositório foi usado só para carregar dados e obter os objetos testados.",
        "",
        f"Resumo: {report['summary']['PASS']} aprovados, {report['summary']['FAIL']} reprovados, "
        f"{report['summary']['NOT_VERIFIABLE']} não verificáveis (de {len(report['checks'])}).",
        "",
        "| # | Verificação | Resultado | Itens (falhas) |",
        "|---|---|---|---|",
    ]
    for ch in report["checks"]:
        lines.append(
            f"| {ch['id']} | {ch['title']} | {STATUS_PT[ch['status']]} | "
            f"{ch['n_items']} ({ch['n_failed']}) |"
        )
    lines += ["", "## Evidências principais", ""]
    for ch in report["checks"]:
        lines.append(f"**{ch['id']}. {ch['title']}** — {STATUS_PT[ch['status']]}")
        for it in ch["items"]:
            mark = {True: "ok", False: "FALHA", None: "n/v"}[it["ok"]]
            lines.append(f"- [{mark}] `{it['name']}`: {_short(it)}")
        for n in ch.get("notes", []):
            lines.append(f"- Nota: {n}")
        if ch.get("harness_error"):
            lines.append("- Erro do harness (ver JSON).")
        lines.append("")
    defects = [d for ch in report["checks"] for d in ch["defects"]]
    lines += ["## Defeitos encontrados na implementação", ""]
    if not defects:
        lines.append("Nenhum.")
    for d in defects:
        lines.append(f"- `{d['location']}`: {d['description']}")
        lines.append(
            f"  Entrada que falha: `{json.dumps(d['failing_input'], ensure_ascii=False)[:300]}`"
        )
    for label, g in report["read_only_guards"].items():
        lines += [
            "",
            f"## Guarda de somente-leitura: `{label}`",
            "",
            f"Hash da árvore antes/depois: `{g['before']['sha256'][:16]}` / "
            f"`{g['after']['sha256'][:16]}` ({g['before']['files']} arquivos) — "
            f"{'inalterada' if g['unchanged'] else 'ALTERADA'}.",
        ]
    lines += ["", report.get("closing_ptbr", "")]
    return "\n".join(lines) + "\n"


def _write_report(out: Path, report: dict[str, Any]) -> None:
    out.mkdir(parents=True, exist_ok=True)
    (out / "qa_report.json").write_text(
        json.dumps(report, indent=1, sort_keys=True, ensure_ascii=False, default=str) + "\n",
        encoding="utf-8",
    )
    (out / "qa_report.md").write_text(render_markdown(report), encoding="utf-8")


def _report_header(stage: str) -> dict[str, Any]:
    return {
        "schema": SCHEMA,
        "stage": stage,
        "generated_utc": datetime.now(UTC).replace(microsecond=0).isoformat(),
        "git_head": _git("rev-parse", "HEAD"),
        "git_branch": _git("rev-parse", "--abbrev-ref", "HEAD"),
        "git_status_porcelain": _git("status", "--porcelain", "--untracked-files=no").splitlines(),
        "python": sys.version.split()[0],
        "independence": (
            "expected values computed by formulas in this script; repository code used only to "
            "load data and build the objects under test"
        ),
    }


def cmd_pre_freeze(out: Path) -> int:
    out = out.resolve()
    if out.is_relative_to(LP1_RUN.resolve()) or out.is_relative_to((ROOT / "data").resolve()):
        print("refusing to write inside the LP1 run or data/", file=sys.stderr)
        return 2
    before = tree_hash(LP1_RUN)
    checks = run_checks(PRE_FREEZE_CHECKS)
    after = tree_hash(LP1_RUN)
    summary = {s: sum(1 for c in checks if c["status"] == s) for s in (PASS, FAIL, NV)}
    report = {
        **_report_header("pre-freeze"),
        "read_only_guards": {
            "runs/longitudinal-pilot-v1": {
                "before": before,
                "after": after,
                "unchanged": before == after,
            }
        },
        "closing_ptbr": "Este relatório não constitui freeze nem autorização para LP2.",
        "summary": summary,
        "checks": checks,
    }
    _write_report(out, report)
    print(json.dumps({"summary": summary, "lp1_unchanged": before == after, "out": str(out)}))
    return 0 if summary[FAIL] == 0 and before == after else 1


def cmd_post_lp2(run_dir: Path, out: Path = OUT_POST) -> int:
    """Post-LP2 verification of a sealed run (read-only); writes qa_report.{json,md}."""
    run_dir, out = run_dir.resolve(), out.resolve()
    if out.is_relative_to(run_dir) or out.is_relative_to((ROOT / "data").resolve()):
        print("refusing to write inside the analysed run or data/", file=sys.stderr)
        return 2
    guarded = [run_dir, LP1_RUN]
    if LP2_FREEZE_V21.exists():
        v21_dir = ROOT / json.loads(LP2_FREEZE_V21.read_text("utf-8"))["lp2"]["run_dir"]
        if v21_dir.exists():
            guarded.append(v21_dir)
    guards_before = {str(p): tree_hash(p) for p in guarded}
    lp2 = Lp2(run_dir)
    checks = run_checks(POST_LP2_CHECKS, lp2)
    guards = {
        Path(p).relative_to(ROOT).as_posix(): {
            "before": b,
            "after": tree_hash(Path(p)),
            "unchanged": b == tree_hash(Path(p)),
        }
        for p, b in guards_before.items()
    }
    summary = {s: sum(1 for c in checks if c["status"] == s) for s in (PASS, FAIL, NV)}
    report = {
        **_report_header("post-lp2"),
        "stage_title_ptbr": "pós-LP2",
        "run_dir": run_dir.relative_to(ROOT).as_posix(),
        "freeze": {"path": "data/manifests/lp2_freeze_v2.json", "sha256": sha256_file(LP2_FREEZE)},
        "analysis_metrics_present": lp2.metrics is not None,
        "read_only_guards": guards,
        "closing_ptbr": (
            "Verificação descritiva; uma trajetória por perfil. Este relatório não autoriza L6."
        ),
        "summary": summary,
        "checks": checks,
    }
    _write_report(out, report)
    unchanged = all(g["unchanged"] for g in guards.values())
    print(json.dumps({"summary": summary, "inputs_unchanged": unchanged, "out": str(out)}))
    return 0 if summary[FAIL] == 0 and unchanged else 1


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="LP-R independent QA (WQA)")
    sub = parser.add_subparsers(dest="command", required=True)
    pre = sub.add_parser("pre-freeze", help="run the pre-freeze verification checks")
    pre.add_argument("--out", type=Path, default=OUT_PRE)
    post = sub.add_parser("post-lp2", help="verify a sealed LP2 run (read-only)")
    post.add_argument("--run-dir", type=Path, required=True)
    post.add_argument("--out", type=Path, default=OUT_POST)
    args = parser.parse_args(argv)
    if args.command == "pre-freeze":
        return cmd_pre_freeze(args.out)
    return cmd_post_lp2(args.run_dir, args.out)


if __name__ == "__main__":
    raise SystemExit(main())
