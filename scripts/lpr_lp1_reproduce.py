"""LP-R W2: non-destructive reproduction of LP1 ranking metrics with corrected tie handling.

Reads the sealed LP1 run READ-ONLY and writes only to ``--out`` (never inside the LP1 run):

* ``lp1_reproduction.json``  ORIGINAL LP1 metrics as reported, kept apart from CORRECTED
  tie-aware values, the RETROSPECTIVE frequency baseline, LP1-DEVELOPMENT V2 baselines, Qwen
  degeneracy diagnostics and the SHA-256 of every input file;
* ``lp1_reproduction.md``    a short human summary.

``--check`` recomputes and compares byte-for-byte against existing outputs without writing.
Deterministic: no timestamps, sorted keys, fixed iteration order.

Usage::

    .venv\\Scripts\\python.exe scripts\\lpr_lp1_reproduce.py [--run DIR] [--out DIR] [--check]
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import Any, Final

from buildarticle.longitudinal.contracts import HistoricalEvent
from buildarticle.longitudinal.evaluation_v2 import prequential_baselines
from buildarticle.longitudinal.history import event_from_dict
from buildarticle.longitudinal.scientific_v2 import (
    ModelDayScores,
    ScoredOutcome,
    aggregate_day_concordances,
    day_concordances,
    evaluate_model,
    target_depths_from_events,
    value_share,
)

ROOT: Final = Path(__file__).resolve().parents[1]
LP1_RUN: Final = ROOT / "runs" / "longitudinal-pilot-v1"
DEFAULT_OUT: Final = ROOT / "runs" / "longitudinal-pilot-v2" / "preflight" / "lp1_reproduction"
SCHEMA: Final = "lpr-lp1-reproduction-v1"
MODELS: Final = ("P", "JEV", "QWEN")
JSON_NAME: Final = "lp1_reproduction.json"
MD_NAME: Final = "lp1_reproduction.md"

# Frozen P prior (PROJECT_TRAIN global error rate 110244/1291189 ~= 0.0854, lp1 p_adapter).
B3_PRIOR: Final = 110244 / 1291189
B2_FREQUENCY_STRENGTH: Final = 5.0
B3_ALPHA_STRENGTH: Final = 10.0
# Strength 2 reproduces the consulting review's LL 0.670 / Brier 0.237 for this baseline.
RETRO_FREQUENCY_STRENGTH: Final = 2.0

EXPECTED: Final[dict[str, tuple[float, float]]] = {
    # name: (expected value, absolute tolerance); sources: docs/longitudinal LP-R0 preflight
    # (10-decimal values) and consulting review H1/H3 (rounded values).
    "corrected_concordance.P": (0.6301546392, 5e-11),
    "corrected_concordance.JEV": (0.6005154639, 5e-11),
    "corrected_concordance.QWEN": (0.5141752577, 5e-11),
    "comparable_pairs.ALL": (388.0, 0.0),
    "comparable_pairs.A": (179.0, 0.0),
    "comparable_pairs.D": (209.0, 0.0),
    "retrospective_frequency_concordance": (0.61469, 5e-6),
    "B0_null_concordance": (0.5, 0.0),
    "qwen.share_scores_equal_0_5": (0.881, 5e-4),
    "qwen.tied_comparable_pair_fraction": (0.863, 5e-4),
    "qwen.all_subject_degenerate_model_days": (21.0, 0.0),
}


class OutputLocationError(ValueError):
    """Raised when ``--out`` would write inside the immutable LP1 run."""


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _jsonl(path: Path) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            row = json.loads(line)
            if not isinstance(row, dict):
                raise ValueError(f"{path}: non-object line")
            rows.append(row)
    return rows


def check_out_location(out: Path, run: Path) -> None:
    """Refuse any output directory inside the analysed run or the LP1 run."""
    resolved = out.resolve()
    for protected in {run.resolve(), LP1_RUN.resolve()}:
        if resolved == protected or resolved.is_relative_to(protected):
            raise OutputLocationError(f"refusing to write inside {protected}")


# --------------------------------------------------------------------------------------------
# Loading
# --------------------------------------------------------------------------------------------


class Inputs:
    def __init__(self, run: Path) -> None:
        self.run = run
        self.files: list[Path] = []
        assoc_path = run / "evaluation" / "associations.jsonl"
        metrics_path = run / "evaluation" / "metrics.json"
        self.files += [assoc_path, metrics_path]
        self.associations = _jsonl(assoc_path)
        self.metrics: dict[str, Any] = json.loads(metrics_path.read_text(encoding="utf-8"))
        self.profile_of: dict[str, str] = {}
        for a in self.associations:
            tid, prof = str(a["trajectory_id"]), str(a["profile_id"])
            if self.profile_of.setdefault(tid, prof) != prof:
                raise ValueError(f"trajectory {tid} has several profiles")
        self.trajectories = sorted(self.profile_of)
        self.events: dict[str, list[HistoricalEvent]] = {}
        for tid in self.trajectories:
            path = run / "trajectories" / tid / "events.jsonl"
            self.files.append(path)
            self.events[tid] = sorted(
                (event_from_dict(e) for e in _jsonl(path)), key=lambda e: (e.day, e.position)
            )
        self.predictions: dict[str, dict[tuple[str, int], dict[str, Any]]] = {}
        for model in MODELS:
            per_day: dict[tuple[str, int], dict[str, Any]] = {}
            for tid in self.trajectories:
                path = run / "predictions" / model / f"{tid}.jsonl"
                self.files.append(path)
                for line in _jsonl(path):
                    rec = line["record"]
                    key = (str(rec["trajectory_id"]), int(rec["day"]))
                    if key in per_day:
                        raise ValueError(f"duplicate prediction record {model} {key}")
                    per_day[key] = rec
            self.predictions[model] = per_day

    def input_hashes(self) -> dict[str, str]:
        return {p.relative_to(self.run).as_posix(): _sha256(p) for p in sorted(self.files)}


def model_rows(inputs: Inputs, model: str) -> tuple[list[ScoredOutcome], dict[str, int]]:
    """Corrected rows from associations: score = raw_score, probability = risk (or None)."""
    rows: list[ScoredOutcome] = []
    checks = {"not_ok_skipped": 0, "raw_score_mismatch_vs_prediction": 0}
    for a in inputs.associations:
        if a["model_key"] != model:
            continue
        if a["prediction_status"] != "OK" or a["raw_score"] is None:
            checks["not_ok_skipped"] += 1
            continue
        tid, day, sid = str(a["trajectory_id"]), int(a["day"]), str(a["subject_id"])
        rec = inputs.predictions[model][(tid, day)]
        if rec["raw_scores"][sid] != a["raw_score"]:
            checks["raw_score_mismatch_vs_prediction"] += 1
        rows.append(
            ScoredOutcome(
                trajectory_id=tid,
                profile_id=str(a["profile_id"]),
                model_key=model,
                lesson_index=day,
                elapsed_day=day,  # LP1: one lesson per simulated day
                subject_id=sid,
                score=float(a["raw_score"]),
                probability=None if a["risk"] is None else float(a["risk"]),
                y=None if a["y"] is None else int(a["y"]),
            )
        )
    return rows, checks


def model_day_scores(inputs: Inputs, model: str) -> tuple[list[ModelDayScores], int]:
    """Eligible-subject raw scores per model-day, plus orientation violations.

    A violation is a consecutive pair in ``ordered_subject_ids`` whose raw score increases,
    i.e. evidence that raw scores are not risk-oriented.
    """
    out: list[ModelDayScores] = []
    violations = 0
    for (tid, day), rec in sorted(inputs.predictions[model].items()):
        if rec["status"] != "OK":
            continue
        scores = {str(s): float(v) for s, v in rec["raw_scores"].items()}
        order = rec["ordered_subject_ids"]
        violations += sum(
            1 for a, b in zip(order, order[1:], strict=False) if scores[a] < scores[b]
        )
        out.append(ModelDayScores(tid, inputs.profile_of[tid], model, day, scores))
    return out, violations


def baseline_rows(
    inputs: Inputs,
) -> tuple[dict[str, list[ScoredOutcome]], dict[str, list[ModelDayScores]]]:
    """Prequential baselines from target-only, strictly-prior prefixes of each trajectory."""
    names = ("RETROSPECTIVE_FREQUENCY", "B0_NULL", "B1_PREVALENCE", "B2_FREQUENCY", "B3_ALPHA")
    rows: dict[str, list[ScoredOutcome]] = {n: [] for n in names}
    days_out: dict[str, list[ModelDayScores]] = {n: [] for n in names}
    for tid in inputs.trajectories:
        events = inputs.events[tid]
        for day in sorted({e.day for e in events}):
            today = [e for e in events if e.day == day]
            prefix = [e for e in events if e.day < day]
            t0 = min(e.t_seconds for e in today)
            subjects = sorted(inputs.predictions["P"][(tid, day)]["eligible_subject_ids"])
            v2, retro = (
                prequential_baselines(
                    prefix,
                    subjects,
                    trajectory_id=tid,
                    prediction_t_seconds=t0,
                    prediction_lesson_index=day,
                    prior=B3_PRIOR,
                    frequency_strength=strength,
                    alpha_strength=B3_ALPHA_STRENGTH,
                )
                for strength in (B2_FREQUENCY_STRENGTH, RETRO_FREQUENCY_STRENGTH)
            )
            scored = {
                "RETROSPECTIVE_FREQUENCY": (retro.frequency, True),
                "B0_NULL": (v2.null, False),
                "B1_PREVALENCE": (v2.prevalence, True),
                "B2_FREQUENCY": (v2.frequency, True),
                "B3_ALPHA": (v2.alpha, True),
            }
            for name, (scores, is_prob) in scored.items():
                days_out[name].append(
                    ModelDayScores(tid, inputs.profile_of[tid], name, day, dict(scores))
                )
                for e in today:
                    s = scores[e.target_subject]
                    rows[name].append(
                        ScoredOutcome(
                            tid,
                            inputs.profile_of[tid],
                            name,
                            day,
                            day,
                            e.target_subject,
                            s,
                            s if is_prob else None,
                            e.y,
                        )  # fmt: skip
                    )
    return rows, days_out


# --------------------------------------------------------------------------------------------
# Original LP1 metrics (as reported)
# --------------------------------------------------------------------------------------------


def original_metrics(metrics: dict[str, Any]) -> dict[str, Any]:
    field = (
        "metrics.json cells[view=FULL_INTENDED, time=all, subject=null].ranking.concordance_pooled"
    )
    out: dict[str, Any] = {
        "label": "ORIGINAL_LP1_AS_REPORTED",
        "field": field,
        "rule_set": metrics.get("rule_set"),
        "rules_fingerprint": metrics.get("rules_fingerprint"),
        "definition": (
            "lp-eval-rules-v1 pairwise concordance on -rank_position of the full 21-subject "
            "ranking; rank positions are distinct after the ID tie-break, so raw-score ties "
            "are resolved alphabetically (finding H1)"
        ),
        "values": {},
    }
    for cell in metrics.get("cells", []):
        if (
            cell.get("view") != "FULL_INTENDED"
            or cell.get("time") != "all"
            or cell.get("subject") is not None
        ):
            continue
        rk, pr = cell.get("ranking", {}), cell.get("probabilistic", {})
        out["values"].setdefault(cell["model"], {})[cell["profile"]] = {
            "concordance_pooled": rk.get("concordance_pooled"),
            "concordance_credit": rk.get("concordance_credit"),
            "concordance_pairs": rk.get("concordance_pairs"),
            "score_tied_pairs": rk.get("score_tied_pairs"),
            "concordance_days_evaluable": rk.get("concordance_days_evaluable"),
            "auc": rk.get("auc"),
            "auc_kind": rk.get("auc_kind"),
            "spearman_mean": rk.get("spearman_mean"),
            "micro_log_loss": pr.get("micro_log_loss"),
            "brier": pr.get("brier"),
        }
    return out


# --------------------------------------------------------------------------------------------
# Computation
# --------------------------------------------------------------------------------------------


def _profile_split(rows: Sequence[ScoredOutcome]) -> dict[str, Any]:
    days = day_concordances(rows)
    agg = aggregate_day_concordances(days)
    by_profile = {
        prof: {
            "concordance": c["pooled_within_profile"],
            "pairs": c["pairs"],
            "credit": c["credit"],
            "share_of_micro_pairs": c["share_of_micro_pairs"],
        }
        for prof, c in agg["profile_contributions"].items()
    }
    return {
        "micro": agg["micro"],
        "macro_equal_profiles": agg["macro"],
        "individual": agg["individual"],
        "credit": agg["credit"],
        "pairs": agg["pairs"],
        "prediction_tied_pairs": agg["prediction_ties"],
        "observed_tied_pairs": agg["observed_ties"],
        "trajectory_days": agg["trajectory_days"],
        "trajectory_days_without_comparable_pairs": agg["trajectory_days_without_pairs"],
        "by_profile": by_profile,
    }


def compute(run: Path) -> dict[str, Any]:
    inputs = Inputs(run)
    events_all = [e for tid in inputs.trajectories for e in inputs.events[tid]]
    depths = target_depths_from_events(events_all)
    corrected: dict[str, Any] = {}
    summary: dict[str, Any] = {}
    integrity: dict[str, Any] = {}
    qwen_scores: list[ModelDayScores] = []
    for model in MODELS:
        rows, checks = model_rows(inputs, model)
        day_scores, violations = model_day_scores(inputs, model)
        if model == "QWEN":
            qwen_scores = day_scores
        integrity[model] = {
            **checks,
            "rows": len(rows),
            "ordered_ids_raw_score_increases": violations,
        }
        corrected[model] = evaluate_model(rows, day_scores=day_scores, depths=depths)
        summary[model] = _profile_split(rows)
    b_rows, b_days = baseline_rows(inputs)
    labels = {
        "RETROSPECTIVE_FREQUENCY": (
            "RETROSPECTIVE (post hoc, not pre-registered)",
            "per-subject target-only error frequency shrunk to the trajectory's current "
            "Laplace prevalence: (e_s + 2*prev)/(n_s + 2), prev = (E+1)/(N+2) over all "
            "assessable target outcomes of strictly earlier lessons; reconstructed from the "
            "consulting review (H3 'frequencia por subject (Laplace, shrink a prevalencia "
            "corrente)'); strength 2 matches its LL 0.670 / Brier 0.237",
        ),
        "B0_NULL": ("LP1-DEVELOPMENT (post hoc on LP1)", "constant 0 for every subject"),
        "B1_PREVALENCE": (
            "LP1-DEVELOPMENT (post hoc on LP1)",
            "Laplace prevalence (E+1)/(N+2) of the target-only prefix, same for all subjects",
        ),
        "B2_FREQUENCY": (
            "LP1-DEVELOPMENT (post hoc on LP1)",
            "(e_s + 5*prev)/(n_s + 5), target-only prefix",
        ),
        "B3_ALPHA": (
            "LP1-DEVELOPMENT (post hoc on LP1)",
            f"(e_s + 10*pi)/(n_s + 10), pi = 110244/1291189 = {B3_PRIOR!r}, target-only prefix",
        ),
    }
    baselines: dict[str, Any] = {}
    for name, (label, definition) in labels.items():
        rows = b_rows[name]
        baselines[name] = {
            "label": label,
            "definition": definition,
            "prefix_rule": (
                "events of the same trajectory with lesson < d and t_seconds < first attempt "
                "of lesson d; target subject only; y=None ignored"
            ),
            "summary": _profile_split(rows),
            "metrics": evaluate_model(rows, day_scores=b_days[name], depths=depths),
        }
    q_diag = corrected["QWEN"]["score_diagnostics"]
    qwen = {
        "share_scores_equal_0_5": value_share(qwen_scores, 0.5),
        "n_subject_scores": q_diag.get("subject_scores"),
        "tied_comparable_pairs": q_diag["tied_comparable_pairs"],
        "comparable_pairs": q_diag["comparable_pairs"],
        "tied_comparable_pair_fraction": q_diag["tied_pair_fraction"],
        "all_subject_degenerate_model_days": q_diag.get("all_subject_degenerate_model_days"),
        "model_days": q_diag.get("model_days"),
        "distinct_scores_per_model_day": q_diag.get("distinct_scores_per_model_day"),
        "mode_score": q_diag.get("mode_score"),
        "mode_score_share": q_diag.get("mode_score_share"),
    }
    observed: dict[str, float | None] = {
        "corrected_concordance.P": summary["P"]["micro"],
        "corrected_concordance.JEV": summary["JEV"]["micro"],
        "corrected_concordance.QWEN": summary["QWEN"]["micro"],
        "comparable_pairs.ALL": float(summary["P"]["pairs"]),
        "comparable_pairs.A": float(summary["P"]["by_profile"].get("A", {}).get("pairs", -1)),
        "comparable_pairs.D": float(summary["P"]["by_profile"].get("D", {}).get("pairs", -1)),
        "retrospective_frequency_concordance": baselines["RETROSPECTIVE_FREQUENCY"]["summary"][
            "micro"
        ],
        "B0_null_concordance": baselines["B0_NULL"]["summary"]["micro"],
        "qwen.share_scores_equal_0_5": qwen["share_scores_equal_0_5"],
        "qwen.tied_comparable_pair_fraction": qwen["tied_comparable_pair_fraction"],
        "qwen.all_subject_degenerate_model_days": (
            None
            if qwen["all_subject_degenerate_model_days"] is None
            else float(qwen["all_subject_degenerate_model_days"])
        ),
    }
    expected_checks = {
        name: {
            "expected": exp,
            "tolerance": tol,
            "observed": observed[name],
            "match": observed[name] is not None and abs(float(observed[name] or 0) - exp) <= tol,
        }
        for name, (exp, tol) in EXPECTED.items()
    }
    return {
        "schema": SCHEMA,
        "status": "LP-R DEVELOPMENT REPRODUCTION; not a V2 freeze; LP1 artifacts read-only",
        "inputs_sha256": inputs.input_hashes(),
        "conventions": {
            "score": "raw_score from associations (risk-oriented, higher = more error risk)",
            "probability": "association risk; None for JEV (ORDINAL)",
            "concordance": "per subject-day observed rates; observed ties excluded; "
            "prediction ties credit 0.5; no ID tie-break",
            "lesson_index": "LP1 day (one lesson per simulated day)",
        },
        "lp1_original_reported": original_metrics(inputs.metrics),
        "corrected_summary": summary,
        "corrected_metrics": corrected,
        "baselines": baselines,
        "qwen_degeneracy": qwen,
        "integrity_checks": integrity,
        "expected_checks": expected_checks,
    }


# --------------------------------------------------------------------------------------------
# Rendering and CLI
# --------------------------------------------------------------------------------------------


def to_json(result: dict[str, Any]) -> str:
    return json.dumps(result, sort_keys=True, indent=1, ensure_ascii=False, allow_nan=False) + "\n"


def _f(value: Any, digits: int = 10) -> str:
    return "NA" if value is None else f"{float(value):.{digits}f}"


def to_markdown(result: dict[str, Any]) -> str:
    orig = result["lp1_original_reported"]["values"]
    lines = [
        "# LP1 reproduction (LP-R W2, development)",
        "",
        "ORIGINAL = LP1 `metrics.json` as reported (ID tie-break). CORRECTED = tie-aware",
        "subject-day concordance on raw scores (ties 0.5). Inputs are read-only; see the JSON",
        "for SHA-256 of every input.",
        "",
        "| Model | ORIGINAL ALL | CORRECTED micro | A | D | macro | pairs A/D | tied pairs |"
        " days w/o pairs |",
        "|---|---|---|---|---|---|---|---|---|",
    ]
    rows = [(m, result["corrected_summary"][m]) for m in MODELS]
    rows += [(n, b["summary"]) for n, b in result["baselines"].items()]
    for name, s in rows:
        bp = s["by_profile"]
        o = orig.get(name, {}).get("ALL", {}).get("concordance_pooled")
        lines.append(
            f"| {name} | {_f(o)} | {_f(s['micro'])} | {_f(bp.get('A', {}).get('concordance'))}"
            f" | {_f(bp.get('D', {}).get('concordance'))} | {_f(s['macro_equal_profiles'])}"
            f" | {bp.get('A', {}).get('pairs')}/{bp.get('D', {}).get('pairs')}"
            f" | {s['prediction_tied_pairs']} | {s['trajectory_days_without_comparable_pairs']} |"
        )
    q = result["qwen_degeneracy"]
    lines += [
        "",
        "Baseline labels: RETROSPECTIVE_FREQUENCY is RETROSPECTIVE (post hoc, not",
        "pre-registered); B0-B3 are LP1-DEVELOPMENT (frozen-formula candidates applied post hoc).",
        "",
        "## Qwen degeneracy",
        "",
        f"- share of eligible subject-day scores equal to 0.5: {_f(q['share_scores_equal_0_5'], 4)}"
        f" ({q['n_subject_scores']} scores)",
        f"- tied comparable pairs: {q['tied_comparable_pairs']}/{q['comparable_pairs']}"
        f" = {_f(q['tied_comparable_pair_fraction'], 4)}",
        f"- model-days with all eligible subjects identical: "
        f"{q['all_subject_degenerate_model_days']}/{q['model_days']}",
        "",
        "## Expected-value checks",
        "",
        "| Check | expected | observed | match |",
        "|---|---|---|---|",
    ]
    for name, c in result["expected_checks"].items():
        lines.append(f"| {name} | {c['expected']} | {_f(c['observed'])} | {c['match']} |")
    return "\n".join(lines) + "\n"


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0] if __doc__ else None)
    parser.add_argument("--run", type=Path, default=LP1_RUN)
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT)
    parser.add_argument("--check", action="store_true", help="recompute and compare only")
    args = parser.parse_args(argv)
    run: Path = args.run
    out: Path = args.out
    try:
        check_out_location(out, run)
    except OutputLocationError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2
    result = compute(run)
    texts = {JSON_NAME: to_json(result), MD_NAME: to_markdown(result)}
    if args.check:
        ok = True
        for name, text in texts.items():
            path = out / name
            same = path.exists() and path.read_bytes() == text.encode("utf-8")
            print(f"{'MATCH' if same else 'DIFFERS'}: {path}")
            ok = ok and same
        return 0 if ok else 1
    out.mkdir(parents=True, exist_ok=True)
    for name, text in texts.items():
        (out / name).write_bytes(text.encode("utf-8"))
        print(f"wrote {out / name}")
    failed = [n for n, c in result["expected_checks"].items() if not c["match"]]
    print("expected checks: " + ("all match" if not failed else f"MISMATCH {failed}"))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
