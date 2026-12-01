"""Clean-room numerical reproduction of the FSE-3 headline numbers (independent audit).

Standard library only. Nothing from ``buildarticle`` is imported: file formats and frozen
definitions were learned by reading the frozen code and docs, and every computation below is
re-implemented here. Inputs are opened read-only; the only file written is ``--out``.

Subcommands
-----------
``compute``  reads FSE-1 lessons and FSE-2 prediction commits and writes one JSON document.
``compare``  matches that document against an FSE-3 ``results.json`` (and, when present, its
             sibling ``tables/longitudinal_groups.csv`` and
             ``tables/paired_trajectory_differences.csv``)
             and exits non-zero on any mismatch beyond ``--tol``.

Definitions implemented (sources read, not imported)
---------------------------------------------------
* Prediction commit envelope: ``{"body": {...}, "sha256": hex}``; ``sha256`` is SHA-256 of
  ``json.dumps(body, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False)``
  (UTF-8); ``body.format == "fse-local-prediction-commit-v1"``; only ``phase == "PRIMARY_COMPLETE"``
  commits are scored (``replay/local.py`` read_commit/commit_predictions, ``analysis/inputs.py``).
* Scores: ``P_FULL`` -> ``predictions.P_FULL.risk_by_subject`` (a probability only when
  ``status == "OK"`` and ``score_semantics == "PROBABILITY"``); every other model -> the
  ``{subject: value}`` dict. All scores are risk oriented (higher = more error risk).
  Probabilistic models: P_FULL, B1, B2, B3, DEEPSEEK_PROB. B0 (constant 0.0) and JEV_V2_1
  (ordinal "noul") never get log loss / Brier.
* Anchor validity per model (first failing reason): MISSING (no commit or model absent),
  INCOMPLETE (a target subject lacks a value), INVALID_SCORE (non-finite / non-numeric),
  INVALID_PROBABILITY (probabilistic model with value outside [0, 1] or P_FULL not OK/PROBABILITY).
  Primary population = common intersection of anchors VALID for every model present.
* Lesson concordance: population = the lesson's target subjects with >= 1 assessable outcome
  (``observed_y`` not null); rate = mean of assessable ``observed_y`` (1 = INCORRECT). Pairs with
  equal rates are observed ties (excluded); a comparable pair earns 1 if the higher-rate subject
  has the strictly higher score, 0.5 on an exact score tie, else 0.
* Trajectory value = sum(credit)/sum(pairs) over member lessons (None without pairs).
  Cell value = unweighted mean of the replicas' trajectory values (frozen); ``pooled_value`` =
  pooled pairs inside the cell (descriptive). Macro = mean of the four cell values, defined only
  when every cell has both replicas supported (frozen ``reduced.macro_micro``). Micro = pooled.
* Milestones: cumulative ``axis <= M`` (right-closed); blocks closed ``lo <= axis <= hi``.
  Calendar axis uses ``elapsed_day``; lesson-index axis only up to the common support S.
* Log loss: clip to [1e-6, 1 - 1e-6]; Brier unclipped; one term per assessable exposure.
* Paired contrasts (D-06/D-23): trajectory difference A - B; estimate = mean over cells of the
  replica-mean difference; replica-block difference r = mean over cells of the replica-r
  difference. Not evaluable unless all eight trajectories are supported for both models.
  No p-values, no bootstrap.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
import re
import sys
import time
from collections import Counter, defaultdict
from itertools import combinations
from pathlib import Path
from typing import Any

SCHEMA = "fse-independent-reproduction-v1"
COMMIT_FORMAT = "fse-local-prediction-commit-v1"
PRIMARY_PHASE = "PRIMARY_COMPLETE"
DAY_S = 86400
CELLS = ("A1", "A2", "D1", "D2")
REPLICAS = (1, 2)
TRAJECTORIES = tuple(f"{c}-R{r}" for c in CELLS for r in REPLICAS)
MODELS = ("P_FULL", "B0", "B1", "B2", "B3", "JEV_V2_1", "DEEPSEEK_PROB")
PROBABILISTIC = frozenset({"P_FULL", "B1", "B2", "B3", "DEEPSEEK_PROB"})
CONTRASTS = (
    ("P_minus_B2", "P_FULL", "B2"),
    ("P_minus_DEEPSEEK_PROB", "P_FULL", "DEEPSEEK_PROB"),
    ("P_minus_JEV_V2_1", "P_FULL", "JEV_V2_1"),
    ("P_minus_B3", "P_FULL", "B3"),
)
EPS = 1e-6
SUBJECTS_PER_LESSON = 4
EXERCISES_PER_SUBJECT = 2
CAL = "calendar_days"
LES = "lesson_index"
CAL_MILESTONES = (50, 100)
CAL_BLOCKS = ((1, 50), (51, 100))
PRIMARY_SPEC = f"{CAL}<=100"
REPO_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_DESIGN = REPO_ROOT / "configs" / "fse" / "design_100day_v1.json"
_LESSON_RE = re.compile(r"^d(\d{3})\.json$")
_COMMIT_RE = re.compile(r"^L(\d{3})\.json$")


# ------------------------------------------------------------------------------------------
# small helpers
# ------------------------------------------------------------------------------------------


def canonical(value: object) -> str:
    return json.dumps(
        value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False
    )


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def fsum_ratio(num: float, den: float) -> float | None:
    return num / den if den else None


def mean_or_none(values: list[float]) -> float | None:
    return math.fsum(values) / len(values) if values else None


def cell_of(tid: str) -> str:
    return tid.split("-R")[0]


def replica_of(tid: str) -> int:
    return int(tid.split("-R")[1])


def as_number(value: object) -> float | None:
    """Finite float or None; booleans and non-numbers are not scores."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    x = float(value)
    return x if math.isfinite(x) else None


# ------------------------------------------------------------------------------------------
# inputs
# ------------------------------------------------------------------------------------------


def load_design(path: Path) -> dict[str, int]:
    doc = json.loads(path.read_text(encoding="utf-8"))
    out = {
        tid: int(e["n_lessons"]) for tid, e in doc["trajectories"].items() if tid in TRAJECTORIES
    }
    if set(out) != set(TRAJECTORIES):
        raise ValueError(
            f"design lacks active trajectories: {sorted(set(TRAJECTORIES) - set(out))}"
        )
    return dict(sorted(out.items()))


def load_lessons(traj_dir: Path) -> tuple[dict[tuple[str, int], dict[str, Any]], dict[str, Any]]:
    """(tid, k) -> {elapsed_day, outcomes: {subject: [observed_y,...]}}."""
    gen = traj_dir / "generation"
    if not gen.is_dir():
        raise FileNotFoundError(f"no generation directory under {traj_dir}")
    lessons: dict[tuple[str, int], dict[str, Any]] = {}
    qa: dict[str, Any] = {"lesson_files": 0, "exposures": 0, "not_assessable_exposures": 0}
    for tid in TRAJECTORIES:
        ldir = gen / tid / "lessons"
        if not ldir.is_dir():
            continue
        files = {int(m.group(1)): p for p in ldir.iterdir() if (m := _LESSON_RE.match(p.name))}
        idx = sorted(files)
        if idx != list(range(1, len(idx) + 1)):
            raise ValueError(f"{tid}: lessons not contiguous from 1")
        prev_day = 0
        for k in idx:
            rec = json.loads(files[k].read_text(encoding="utf-8"))
            qa["lesson_files"] += 1
            if rec.get("trajectory_id") != tid or rec.get("lesson_index") != k:
                raise ValueError(f"{tid}/d{k:03d}: identity mismatch")
            day = rec["elapsed_day"]
            if type(day) is not int or day <= prev_day:
                raise ValueError(f"{tid}/d{k:03d}: elapsed days must strictly increase")
            prev_day = day
            exps = rec["exposures"]
            if len(exps) != SUBJECTS_PER_LESSON * EXERCISES_PER_SUBJECT:
                raise ValueError(f"{tid}/d{k:03d}: expected 8 exposures")
            outcomes: dict[str, list[int | None]] = defaultdict(list)
            for e in exps:
                if e["lesson_index"] != k or e["elapsed_day"] != day:
                    raise ValueError(f"{tid}/d{k:03d}: exposure identity mismatch")
                y = e["observed_y"]
                if y is not None and y not in (0, 1):
                    raise ValueError(f"{tid}/d{k:03d}: observed_y must be 0, 1 or null")
                outcomes[str(e["subject_id"])].append(None if y is None else int(y))
                qa["exposures"] += 1
                qa["not_assessable_exposures"] += y is None
            if len(outcomes) != SUBJECTS_PER_LESSON or any(
                len(v) != EXERCISES_PER_SUBJECT for v in outcomes.values()
            ):
                raise ValueError(f"{tid}/d{k:03d}: expected 4 subjects x 2 exercises")
            lessons[(tid, k)] = {"elapsed_day": day, "outcomes": dict(sorted(outcomes.items()))}
    return lessons, qa


def load_commits(pred_dir: Path) -> tuple[dict[tuple[str, int], dict[str, Any]], dict[str, Any]]:
    """(tid, k) -> verified body of a PRIMARY_COMPLETE commit."""
    commits: dict[tuple[str, int], dict[str, Any]] = {}
    qa: dict[str, Any] = {
        "commit_files": 0,
        "envelope_digest_ok": 0,
        "envelope_digest_failures": [],
        "envelope_bytes_canonical": 0,
        "envelope_bytes_noncanonical": [],
        "wrong_format": [],
        "other_phase": [],
        "identity_mismatch": [],
        "unreadable": [],
        "other_json_files": 0,
    }
    if not pred_dir.is_dir():
        raise FileNotFoundError(f"predictions directory not found: {pred_dir}")
    for path in sorted(pred_dir.rglob("*.json")):
        m = _COMMIT_RE.match(path.name)
        tid = path.parent.name
        if not m or tid not in TRAJECTORIES or path.parent.parent != pred_dir:
            qa["other_json_files"] += 1
            continue
        k = int(m.group(1))
        rel = f"{tid}/{path.name}"
        qa["commit_files"] += 1
        try:
            raw = path.read_bytes()
            doc = json.loads(raw.decode("utf-8"))
            body, digest = doc["body"], doc["sha256"]
        except (OSError, ValueError, KeyError, TypeError):
            qa["unreadable"].append(rel)
            continue
        if not isinstance(body, dict) or body.get("format") != COMMIT_FORMAT:
            qa["wrong_format"].append(rel)
            continue
        if not (
            isinstance(digest, str) and re.fullmatch(r"[0-9a-f]{64}", digest)
        ) or digest != sha256_text(canonical(body)):
            qa["envelope_digest_failures"].append(rel)
            continue
        qa["envelope_digest_ok"] += 1
        if raw == (canonical({"body": body, "sha256": digest}) + "\n").encode("utf-8"):
            qa["envelope_bytes_canonical"] += 1
        else:
            qa["envelope_bytes_noncanonical"].append(rel)
        if body.get("trajectory_id") != tid or body.get("prediction_lesson_index") != k:
            qa["identity_mismatch"].append(rel)
            continue
        if body.get("phase") != PRIMARY_PHASE:
            qa["other_phase"].append(rel)
            continue
        commits[(tid, k)] = body
    return commits, qa


# ------------------------------------------------------------------------------------------
# anchor validity
# ------------------------------------------------------------------------------------------


def model_entry(body: dict[str, Any], model: str) -> tuple[dict[str, Any] | None, bool]:
    """(subject -> raw value, probability-semantics-ok) for one model of one commit."""
    preds = body.get("predictions") or {}
    if model not in preds:
        return None, False
    entry = preds[model]
    if model == "P_FULL":
        if not isinstance(entry, dict):
            return None, False
        ok = entry.get("status") == "OK" and entry.get("score_semantics") == "PROBABILITY"
        scores = entry.get("risk_by_subject") or {}
        return (scores if isinstance(scores, dict) else {}), ok
    return (entry if isinstance(entry, dict) else {}), True


def validate(
    model: str, body: dict[str, Any] | None, subjects: list[str]
) -> tuple[str, dict[str, float]]:
    if body is None:
        return "MISSING", {}
    raw, semantic_ok = model_entry(body, model)
    if raw is None or not raw:
        return "MISSING", {}
    if any(s not in raw for s in subjects):
        return "INCOMPLETE", {}
    scores: dict[str, float] = {}
    for s in subjects:
        x = as_number(raw[s])
        if x is None:
            return "INVALID_SCORE", {}
        scores[s] = x
    if model in PROBABILISTIC and (
        not semantic_ok or any(not 0.0 <= scores[s] <= 1.0 for s in subjects)
    ):
        return "INVALID_PROBABILITY", {}
    return "VALID", scores


# ------------------------------------------------------------------------------------------
# metrics
# ------------------------------------------------------------------------------------------


def lesson_concordance(
    outcomes: dict[str, list[int | None]], scores: dict[str, float]
) -> dict[str, Any]:
    rates: dict[str, float] = {}
    for s, ys in outcomes.items():
        obs = [y for y in ys if y is not None]
        if obs:
            rates[s] = sum(obs) / len(obs)
    credit, pairs, pred_ties, obs_ties = 0.0, 0, 0, 0
    for a, b in combinations(sorted(rates), 2):
        if rates[a] == rates[b]:
            obs_ties += 1
            continue
        hi, lo = (a, b) if rates[a] > rates[b] else (b, a)
        pairs += 1
        if scores[hi] == scores[lo]:
            credit += 0.5
            pred_ties += 1
        elif scores[hi] > scores[lo]:
            credit += 1.0
    return {
        "credit": credit,
        "pairs": pairs,
        "prediction_ties": pred_ties,
        "observed_ties": obs_ties,
        "n_observed_subjects": len(rates),
    }


def in_spec(spec: tuple[str, int | None, tuple[int, int] | None], k: int, day: int) -> bool:
    axis, milestone, block = spec
    v = day if axis == CAL else k
    if milestone is not None:
        return v <= milestone
    assert block is not None
    return block[0] <= v <= block[1]


def spec_label(spec: tuple[str, int | None, tuple[int, int] | None]) -> str:
    axis, milestone, block = spec
    if milestone is not None:
        return f"{axis}<={milestone}"
    assert block is not None
    return f"{axis} in [{block[0]},{block[1]}]"


def aggregate(lesson_rows: list[dict[str, Any]], spec: Any) -> dict[str, Any]:
    members = [r for r in lesson_rows if in_spec(spec, r["lesson_index"], r["elapsed_day"])]
    traj: dict[str, dict[str, Any]] = {}
    for tid in TRAJECTORIES:
        rows = [r for r in members if r["trajectory_id"] == tid]
        credit = math.fsum(r["credit"] for r in rows)
        pairs = sum(r["pairs"] for r in rows)
        traj[tid] = {
            "lessons": len(rows),
            "lessons_with_pairs": sum(1 for r in rows if r["pairs"] > 0),
            "credit": credit,
            "pairs": pairs,
            "value": fsum_ratio(credit, pairs),
        }
    cells: dict[str, dict[str, Any]] = {}
    for cell in CELLS:
        reps = [traj[f"{cell}-R{r}"] for r in REPLICAS]
        vals = [t["value"] for t in reps if t["value"] is not None]
        credit = math.fsum(t["credit"] for t in reps)
        pairs = sum(t["pairs"] for t in reps)
        cells[cell] = {
            "supported_replicas": len(vals),
            "value": mean_or_none(vals),
            "pooled_value": fsum_ratio(credit, pairs),
            "credit": credit,
            "pairs": pairs,
        }
    all_supported = all(c["supported_replicas"] == len(REPLICAS) for c in cells.values())
    macro = math.fsum(c["value"] for c in cells.values()) / len(CELLS) if all_supported else None
    pooled_cells = [c["pooled_value"] for c in cells.values()]
    credit = math.fsum(t["credit"] for t in traj.values())
    pairs = sum(t["pairs"] for t in traj.values())
    profile_calendar = {}
    for level, groups in (
        ("profile", {"A": ("A1", "A2"), "D": ("D1", "D2")}),
        ("calendar", {"daily": ("A1", "D1"), "irregular": ("A2", "D2")}),
    ):
        for g, cs in groups.items():
            vs = [cells[c]["value"] for c in cs]
            profile_calendar[f"{level}:{g}"] = (
                None if any(v is None for v in vs) else math.fsum(vs) / 2
            )
    return {
        "trajectory": traj,
        "cell": cells,
        "profile_calendar": profile_calendar,
        "macro": macro,
        "macro_definition": (
            "mean of 4 cell values (replicate mean); None unless all 8 trajectories supported"
        ),
        "macro_of_pooled_cells": None
        if any(v is None for v in pooled_cells)
        else math.fsum(pooled_cells) / len(CELLS),
        "micro": fsum_ratio(credit, pairs),
        "credit": credit,
        "pairs": pairs,
        "lessons": len(members),
        "lessons_with_pairs": sum(1 for r in members if r["pairs"] > 0),
    }


def probabilistic(points: list[tuple[str, float, int]]) -> dict[str, Any]:
    """points: (trajectory_id, p, y). Micro over all outcomes plus trajectory/cell/macro."""

    def block(pts: list[tuple[float, int]]) -> dict[str, Any] | None:
        if not pts:
            return None
        n = len(pts)
        ll = (
            math.fsum(
                -math.log(min(1 - EPS, max(EPS, p)))
                if y == 1
                else -math.log1p(-min(1 - EPS, max(EPS, p)))
                for p, y in pts
            )
            / n
        )
        return {
            "n": n,
            "log_loss": ll,
            "brier": math.fsum((p - y) ** 2 for p, y in pts) / n,
            "n_clipped": sum(1 for p, _ in pts if p < EPS or p > 1 - EPS),
        }

    micro = block([(p, y) for _, p, y in points])
    traj = {tid: block([(p, y) for t, p, y in points if t == tid]) for tid in TRAJECTORIES}
    cells: dict[str, dict[str, Any]] = {}
    for cell in CELLS:
        reps = [traj[f"{cell}-R{r}"] for r in REPLICAS]
        sup = [r for r in reps if r is not None]
        cells[cell] = {
            "supported_replicas": len(sup),
            "log_loss": mean_or_none([r["log_loss"] for r in sup]),
            "brier": mean_or_none([r["brier"] for r in sup]),
        }
    full = all(c["supported_replicas"] == len(REPLICAS) for c in cells.values())
    return {
        "micro": micro,
        "trajectory": traj,
        "cell": cells,
        "macro": None
        if not full
        else {
            "log_loss": math.fsum(c["log_loss"] for c in cells.values()) / len(CELLS),
            "brier": math.fsum(c["brier"] for c in cells.values()) / len(CELLS),
        },
        "note": (
            "frozen FSE-3 reports only the micro block (per_model log_loss/brier); "
            "trajectory/cell/macro are additional"
        ),
    }


def paired(agg_a: dict[str, Any], agg_b: dict[str, Any]) -> dict[str, Any]:
    tdiff: dict[str, float | None] = {}
    for tid in TRAJECTORIES:
        a, b = agg_a["trajectory"][tid]["value"], agg_b["trajectory"][tid]["value"]
        tdiff[tid] = None if a is None or b is None else a - b
    missing = sorted(t for t, d in tdiff.items() if d is None)
    out: dict[str, Any] = {
        "trajectory_differences": tdiff,
        "macro_A_minus_macro_B": None
        if agg_a["macro"] is None or agg_b["macro"] is None
        else agg_a["macro"] - agg_b["macro"],
    }
    if missing:
        out.update(
            status="NOT_EVALUABLE",
            reason=f"unsupported trajectories: {missing}",
            estimate=None,
            replicate_blocks=None,
        )
        return out
    cell_means = [math.fsum(tdiff[f"{c}-R{r}"] for r in REPLICAS) / len(REPLICAS) for c in CELLS]
    out.update(
        status="EVALUABLE",
        reason=None,
        estimate=math.fsum(cell_means) / len(CELLS),
        cell_mean_differences=dict(zip(CELLS, cell_means, strict=True)),
        replicate_blocks={
            f"R{r}": math.fsum(tdiff[f"{c}-R{r}"] for c in CELLS) / len(CELLS) for r in REPLICAS
        },
    )
    return out


# ------------------------------------------------------------------------------------------
# compute
# ------------------------------------------------------------------------------------------


def compute(traj_dir: Path, pred_dir: Path, design_path: Path) -> dict[str, Any]:
    t0 = time.perf_counter()
    expected_n = load_design(design_path)
    lessons, lesson_qa = load_lessons(traj_dir)
    commits, commit_qa = load_commits(pred_dir)
    expected = [(tid, k) for tid in TRAJECTORIES for k in range(1, expected_n[tid] + 1)]
    expected_set = set(expected)
    extra = sorted(a for a in lessons if a not in expected_set)
    if extra:
        raise ValueError(f"committed lessons outside the design: {extra[:5]}")
    orphan_commits = sorted(f"{t}/L{k:03d}" for t, k in commits if (t, k) not in lessons)

    # elapsed-day consistency of the prediction instant (frozen loader raises on mismatch)
    day_mismatch = []
    for (tid, k), body in commits.items():
        if (tid, k) in lessons:
            pday = int(body["prediction_timestamp_seconds"]) // DAY_S + 1
            if pday != lessons[(tid, k)]["elapsed_day"]:
                day_mismatch.append(f"{tid}/L{k:03d}")
    if day_mismatch:
        raise ValueError(f"prediction elapsed day differs from lesson record: {day_mismatch[:5]}")

    # validity of every expected anchor for every model
    status: dict[str, dict[tuple[str, int], str]] = {m: {} for m in MODELS}
    scores: dict[str, dict[tuple[str, int], dict[str, float]]] = {m: {} for m in MODELS}
    for anchor in expected:
        if anchor not in lessons:
            for m in MODELS:
                status[m][anchor] = "NO_OUTCOMES"
            continue
        subjects = list(lessons[anchor]["outcomes"])
        body = commits.get(anchor)
        for m in MODELS:
            st, sc = validate(m, body, subjects)
            status[m][anchor] = st
            if st == "VALID":
                scores[m][anchor] = sc
    models_present = [
        m for m in MODELS if any(s != "MISSING" and s != "NO_OUTCOMES" for s in status[m].values())
    ]
    valid = {m: sorted(a for a, s in status[m].items() if s == "VALID") for m in MODELS}
    intersection = (
        sorted(set.intersection(*(set(valid[m]) for m in models_present))) if models_present else []
    )

    # coverage
    committed_per_tid = Counter(t for t, _ in lessons)
    commits_per_tid = Counter(t for t, _ in commits)
    inter_per_tid = Counter(t for t, _ in intersection)
    missing_by_anchor = {}
    for anchor in expected:
        bad = {m: status[m][anchor] for m in MODELS if status[m][anchor] != "VALID"}
        if bad and anchor in commits:
            missing_by_anchor[f"{anchor[0]}/L{anchor[1]:03d}"] = bad
    coverage = {
        "expected_anchors_total": len(expected),
        "expected_anchors_by_trajectory": expected_n,
        "committed_lessons_total": len(lessons),
        "committed_lessons_by_trajectory": {t: committed_per_tid.get(t, 0) for t in TRAJECTORIES},
        "anchors_with_primary_commit_total": sum(1 for a in expected if a in commits),
        "anchors_with_primary_commit_by_trajectory": {
            t: commits_per_tid.get(t, 0) for t in TRAJECTORIES
        },
        "anchors_without_commit_total": sum(1 for a in expected if a not in commits),
        "orphan_commits_without_lesson": orphan_commits,
        "models_present": models_present,
        "status_counts_by_model": {
            m: dict(sorted(Counter(status[m].values()).items())) for m in MODELS
        },
        "valid_anchors_by_model": {m: len(valid[m]) for m in MODELS},
        "common_intersection_anchors": len(intersection),
        "common_intersection_by_trajectory": {t: inter_per_tid.get(t, 0) for t in TRAJECTORIES},
        "committed_anchors_with_invalid_models": missing_by_anchor,
    }

    support = min(committed_per_tid.get(t, 0) for t in TRAJECTORIES)
    specs: list[tuple[str, int | None, tuple[int, int] | None]] = [
        (CAL, m, None) for m in CAL_MILESTONES
    ]
    specs += [(CAL, None, b) for b in CAL_BLOCKS]
    specs += [(LES, m, None) for m in CAL_MILESTONES if m <= support]
    specs += [(LES, None, b) for b in CAL_BLOCKS if b[1] <= support]
    if support >= 1 and support not in CAL_MILESTONES:
        specs.append((LES, support, None))

    def population(anchors_of: dict[str, list[tuple[str, int]]]) -> dict[str, Any]:
        lesson_rows: dict[str, list[dict[str, Any]]] = {}
        prob: dict[str, Any] = {}
        totals: dict[str, Any] = {}
        for m in models_present:
            rows = []
            pts: list[tuple[str, float, int]] = []
            for tid, k in anchors_of[m]:
                les = lessons[(tid, k)]
                sc = scores[m][(tid, k)]
                c = lesson_concordance(les["outcomes"], sc)
                rows.append(
                    {
                        "trajectory_id": tid,
                        "lesson_index": k,
                        "elapsed_day": les["elapsed_day"],
                        **c,
                    }
                )
                if m in PROBABILISTIC:
                    for s, ys in les["outcomes"].items():
                        pts.extend((tid, sc[s], y) for y in ys if y is not None)
            lesson_rows[m] = rows
            totals[m] = {
                "anchors": len(rows),
                "comparable_pairs": sum(r["pairs"] for r in rows),
                "credit": math.fsum(r["credit"] for r in rows),
                "prediction_ties": sum(r["prediction_ties"] for r in rows),
                "observed_ties": sum(r["observed_ties"] for r in rows),
                "lessons_without_pairs": sum(1 for r in rows if r["pairs"] == 0),
            }
            if m in PROBABILISTIC:
                prob[m] = probabilistic(pts)
        conc = {
            spec_label(sp): {m: aggregate(lesson_rows[m], sp) for m in models_present}
            for sp in specs
        }
        contrasts = {
            label: {
                name: paired(by_model[a], by_model[b])
                for name, a, b in CONTRASTS
                if a in by_model and b in by_model
            }
            for label, by_model in conc.items()
        }
        return {
            "totals": totals,
            "concordance": conc,
            "probabilistic": prob,
            "paired": contrasts,
            "lessons": {m: rows for m, rows in lesson_rows.items()},
        }

    result = {
        "schema": SCHEMA,
        "inputs": {
            "trajectories_dir": str(traj_dir),
            "predictions_dir": str(pred_dir),
            "design_json": str(design_path),
        },
        "conventions": {
            "score_orientation": "higher score = higher predicted error risk (all models)",
            "probabilistic_models": sorted(PROBABILISTIC),
            "non_probabilistic_models": ["B0 (constant 0.0 null)", "JEV_V2_1 (ordinal noul)"],
            "milestone_membership": "cumulative: axis <= M; block: lo <= axis <= hi (closed)",
            "primary_spec": PRIMARY_SPEC,
            "primary_population": "common_intersection",
            "log_loss_clip": [EPS, 1 - EPS],
            "brier": "unclipped",
            "common_lesson_support": support,
            "specs": [spec_label(s) for s in specs],
        },
        "qa": {"lessons": lesson_qa, "commits": commit_qa},
        "coverage": coverage,
        "populations": {
            "common_intersection": population({m: intersection for m in models_present}),
            "own_coverage": population(
                {m: [a for a in valid[m] if a in lessons] for m in models_present}
            ),
        },
    }
    result["runtime_seconds"] = time.perf_counter() - t0
    return result


# ------------------------------------------------------------------------------------------
# compare
# ------------------------------------------------------------------------------------------


def _num(v: object) -> float | None:
    if v is None or v == "":
        return None
    if isinstance(v, str):
        if v.strip().lower() in {"none", "null", "nan"}:
            return None
        return float(v)
    if isinstance(v, bool):
        return float(v)
    return float(v)  # type: ignore[arg-type]


def compare(
    mine: dict[str, Any], results: dict[str, Any], results_path: Path, tol: float, hide: bool
) -> int:
    rows: list[tuple[str, Any, Any]] = []  # (key, mine, theirs)
    unmapped: list[str] = []
    cov = mine["coverage"]
    design = results.get("design", {})
    rows.append(
        ("design.expected_anchors", cov["expected_anchors_total"], design.get("expected_anchors"))
    )
    rows.append(
        (
            "design.committed_anchors",
            cov["committed_lessons_total"],
            design.get("committed_anchors"),
        )
    )
    rows.append(
        (
            "design.common_lesson_index_support",
            mine["conventions"]["common_lesson_support"],
            design.get("common_lesson_index_support"),
        )
    )
    a = results.get("analysis_A", {})
    rows.append(
        (
            "analysis_A.common_intersection_anchors",
            cov["common_intersection_anchors"],
            a.get("common_intersection_anchors"),
        )
    )

    pop_key = {"common_intersection": "common_intersection", "own_coverage": "own_coverage"}
    for r in a.get("per_model", []):
        model, pop = r.get("model"), r.get("population")
        if pop not in pop_key or model not in mine["populations"][pop]["totals"]:
            unmapped.append(f"analysis_A.per_model[{model},{pop}]")
            continue
        P = mine["populations"][pop]
        prim = P["concordance"][PRIMARY_SPEC][model]
        tot = P["totals"][model]
        base = f"A.per_model[{model}|{pop}]"
        rows += [
            (
                f"{base}.valid_anchors_model",
                cov["valid_anchors_by_model"][model],
                r.get("valid_anchors_model"),
            ),
            (f"{base}.anchors_evaluated", tot["anchors"], r.get("anchors_evaluated")),
            (f"{base}.macro_day100", prim["macro"], r.get("macro_day100")),
            (f"{base}.micro_day100", prim["micro"], r.get("micro_day100")),
            (f"{base}.comparable_pairs", tot["comparable_pairs"], r.get("comparable_pairs")),
            (f"{base}.credit", tot["credit"], r.get("credit")),
            (f"{base}.prediction_ties", tot["prediction_ties"], r.get("prediction_ties")),
            (f"{base}.observed_ties", tot["observed_ties"], r.get("observed_ties")),
            (
                f"{base}.lessons_without_pairs",
                tot["lessons_without_pairs"],
                r.get("lessons_without_pairs"),
            ),
        ]
        sc = cov["status_counts_by_model"][model]
        for key, st in (
            ("failures_missing", "MISSING"),
            ("failures_incomplete", "INCOMPLETE"),
            ("failures_invalid_score", "INVALID_SCORE"),
            ("failures_invalid_probability", "INVALID_PROBABILITY"),
            ("no_outcomes", "NO_OUTCOMES"),
        ):
            rows.append((f"{base}.{key}", sc.get(st, 0), r.get(key)))
        pm = P["probabilistic"].get(model)
        micro = pm["micro"] if pm else None
        rows += [
            (f"{base}.log_loss", None if micro is None else micro["log_loss"], r.get("log_loss")),
            (f"{base}.brier", None if micro is None else micro["brier"], r.get("brier")),
            (
                f"{base}.n_probabilistic_outcomes",
                None if micro is None else micro["n"],
                r.get("n_probabilistic_outcomes"),
            ),
        ]

    inter = mine["populations"]["common_intersection"]
    by_spec = results.get("analysis_B", {}).get("by_spec", {})
    for label, block in by_spec.items():
        if label not in inter["concordance"]:
            unmapped.append(f"analysis_B.by_spec[{label}]")
            continue
        for model, vals in block.get("models", {}).items():
            agg = inter["concordance"][label].get(model)
            if agg is None:
                unmapped.append(f"analysis_B.by_spec[{label}].models[{model}]")
                continue
            for key in ("macro", "micro", "pairs"):
                rows.append((f"B[{label}].{model}.{key}", agg[key], vals.get(key)))
        for c in block.get("contrasts", []):
            mc = inter["paired"][label].get(c.get("name"))
            if mc is None:
                unmapped.append(f"analysis_B.by_spec[{label}].contrast[{c.get('name')}]")
                continue
            rows.append((f"B[{label}].{c['name']}.status", mc["status"], c.get("status")))
            rows.append((f"B[{label}].{c['name']}.estimate", mc["estimate"], c.get("estimate")))
    for label in inter["concordance"]:
        if label not in by_spec:
            unmapped.append(f"mine-only spec {label}")

    tables = results_path.parent / "tables"
    groups = tables / "longitudinal_groups.csv"
    if groups.is_file():
        with groups.open(encoding="utf-8-sig", newline="") as fh:
            for r in csv.DictReader(fh):
                label, model, level, group = r["spec"], r["model"], r["level"], r["group"]
                agg = inter["concordance"].get(label, {}).get(model)
                if agg is None:
                    unmapped.append(f"longitudinal_groups[{model},{label},{level},{group}]")
                    continue
                if level == "trajectory":
                    t = agg["trajectory"].get(group)
                    vals = {
                        "value": t["value"],
                        "pooled_value": t["value"],
                        "credit": t["credit"],
                        "pairs": t["pairs"],
                        "lessons": t["lessons"],
                    }
                elif level == "cell":
                    cc = agg["cell"].get(group)
                    vals = {
                        "value": cc["value"],
                        "pooled_value": cc["pooled_value"],
                        "credit": cc["credit"],
                        "pairs": cc["pairs"],
                    }
                elif level in ("profile", "calendar"):
                    vals = {"value": agg["profile_calendar"].get(f"{level}:{group}")}
                elif level in ("macro", "micro"):
                    vals = {
                        "value": agg[level],
                        "credit": agg["credit"],
                        "pairs": agg["pairs"],
                        "lessons": agg["lessons"],
                    }
                else:
                    unmapped.append(f"longitudinal_groups level {level}")
                    continue
                for key, v in vals.items():
                    rows.append((f"groups[{label}|{model}|{level}:{group}].{key}", v, r.get(key)))
    else:
        unmapped.append(f"{groups} (absent; trajectory/cell levels not compared)")
    diffs = tables / "paired_trajectory_differences.csv"
    if diffs.is_file():
        with diffs.open(encoding="utf-8-sig", newline="") as fh:
            for r in csv.DictReader(fh):
                mc = inter["paired"].get(r["spec"], {}).get(r["name"])
                if mc is None:
                    unmapped.append(f"paired_trajectory_differences[{r['name']},{r['spec']}]")
                    continue
                rows.append(
                    (
                        f"tdiff[{r['spec']}|{r['name']}|{r['trajectory']}]",
                        mc["trajectory_differences"].get(r["trajectory"]),
                        r.get("difference"),
                    )
                )
    else:
        unmapped.append(f"{diffs} (absent; per-trajectory differences not compared)")

    n_ok = n_bad = 0
    out_lines = []
    for key, mv, tv in rows:
        if isinstance(mv, str) or isinstance(tv, str) and not _is_numeric_text(tv):
            ok = (mv or None) == (tv or None)
            diff = None
        else:
            m_, t_ = (None if mv is None else float(mv)), _num(tv)
            if m_ is None or t_ is None:
                ok, diff = m_ is None and t_ is None, None
            else:
                diff = abs(m_ - t_)
                ok = diff <= tol
        n_ok += ok
        n_bad += not ok
        if hide:
            out_lines.append(
                f"{'OK ' if ok else 'MISMATCH'}  {key}"
                + ("" if diff is None else f"  |d|={'<=tol' if ok else '>tol'}")
            )
        else:
            out_lines.append(
                f"{'OK ' if ok else 'MISMATCH'}  {key}  mine={mv!r}  fse3={tv!r}"
                + ("" if diff is None else f"  |d|={diff:.3e}")
            )
    print("\n".join(out_lines))
    print(f"\ncompared={len(rows)} match={n_ok} mismatch={n_bad} tol={tol}")
    if unmapped:
        print(f"unmapped ({len(unmapped)}):")
        for u in unmapped:
            print(f"  - {u}")
    return 1 if n_bad else 0


def _is_numeric_text(s: str) -> bool:
    try:
        float(s)
        return True
    except ValueError:
        return s.strip().lower() in {"", "none", "null", "nan"}


# ------------------------------------------------------------------------------------------
# CLI
# ------------------------------------------------------------------------------------------


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = p.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("compute", help="recompute headline numbers from raw inputs")
    c.add_argument("--trajectories-dir", type=Path, required=True)
    c.add_argument("--predictions-dir", type=Path, required=True)
    c.add_argument("--design-json", type=Path, default=DEFAULT_DESIGN)
    c.add_argument("--out", type=Path, required=True)
    c.add_argument(
        "--summary-only", action="store_true", help="print coverage only (no metric values)"
    )
    k = sub.add_parser("compare", help="compare a compute output with an FSE-3 results.json")
    k.add_argument("--mine", type=Path, required=True)
    k.add_argument("--results", type=Path, required=True)
    k.add_argument("--tol", type=float, default=1e-9)
    k.add_argument("--hide-values", action="store_true", help="print match status without numbers")
    args = p.parse_args(argv)
    if args.cmd == "compute":
        for d in (args.trajectories_dir, args.predictions_dir):
            if args.out.resolve().is_relative_to(d.resolve()):
                raise SystemExit("--out must not lie inside an input directory")
        res = compute(args.trajectories_dir, args.predictions_dir, args.design_json)
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(
            json.dumps(res, indent=1, sort_keys=False, allow_nan=False) + "\n", encoding="utf-8"
        )
        cov = res["coverage"]
        print(
            f"expected_anchors={cov['expected_anchors_total']} "
            f"committed_lessons={cov['committed_lessons_total']} "
            f"primary_commits={cov['anchors_with_primary_commit_total']} "
            f"common_intersection={cov['common_intersection_anchors']} "
            f"models_present={','.join(cov['models_present'])} "
            f"runtime_s={res['runtime_seconds']:.2f}"
        )
        q = res["qa"]["commits"]
        print(
            f"commit_files={q['commit_files']} digest_ok={q['envelope_digest_ok']} "
            f"digest_fail={len(q['envelope_digest_failures'])} "
            f"noncanonical_bytes={len(q['envelope_bytes_noncanonical'])} "
            f"other_phase={len(q['other_phase'])} identity_mismatch={len(q['identity_mismatch'])}"
        )
        return 0
    mine = json.loads(args.mine.read_text(encoding="utf-8"))
    results = json.loads(args.results.read_text(encoding="utf-8"))
    return compare(mine, results, args.results, args.tol, args.hide_values)


if __name__ == "__main__":
    sys.exit(main())
