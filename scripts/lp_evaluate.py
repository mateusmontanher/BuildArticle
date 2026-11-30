"""W7 - evaluate the longitudinal pilot run and write metrics, tables and figures.

Reads ``<run>/evaluation/associations.jsonl``, ``<run>/predictions/<MODEL>/*.jsonl`` and
``<run>/ledger/usage.jsonl``; writes under ``<run>/evaluation/``:

* ``metrics.json`` (canonical JSON), ``rules.json`` (frozen rule set + fingerprint)
* ``tables/*.csv`` + ``tables/summary.md``
* ``figures/<view>/figNN_*.svg|.csv|.json`` + ``figures/<view>/index.html``
* ``outputs_manifest.json`` (SHA-256 of every input and output)
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

from buildarticle.longitudinal.contracts import (
    MODEL_KEYS,
    EvaluationAssociation,
    PredictionRecord,
    UsageRecord,
    canonical_json,
)
from buildarticle.longitudinal.evaluation import (
    VIEWS,
    association_from_dict,
    evaluate,
    frozen_rules,
    ledger_entry_from_dict,
    prediction_from_dict,
)
from buildarticle.longitudinal.figures import build_figures, render_html, render_svg, rows_csv

DEFAULT_RUN = Path("runs/longitudinal-pilot-v1")


def _jsonl(path: Path) -> list[dict[str, Any]]:
    out = []
    with path.open(encoding="utf-8") as fh:
        for n, line in enumerate(fh, 1):
            if line.strip():
                doc = json.loads(line)
                if not isinstance(doc, dict):
                    raise ValueError(f"{path}:{n} is not a JSON object")
                out.append(doc)
    return out


def load_inputs(
    run: Path,
) -> tuple[list[EvaluationAssociation], list[PredictionRecord], list[UsageRecord], list[Path]]:
    assoc_path = run / "evaluation" / "associations.jsonl"
    if not assoc_path.exists():
        raise SystemExit(f"missing {assoc_path}")
    inputs = [assoc_path]
    associations = [association_from_dict(d) for d in _jsonl(assoc_path)]
    predictions: list[PredictionRecord] = []
    pred_root = run / "predictions"
    if pred_root.exists():
        for path in sorted(pred_root.glob("*/*.jsonl")):
            inputs.append(path)
            predictions.extend(prediction_from_dict(d) for d in _jsonl(path))
    ledger: list[UsageRecord] = []
    ledger_path = run / "ledger" / "usage.jsonl"
    if ledger_path.exists():
        inputs.append(ledger_path)
        parsed = (ledger_entry_from_dict(d) for d in _jsonl(ledger_path))
        ledger = [entry[0] for entry in parsed if entry is not None]
    return associations, predictions, ledger, inputs


def _cell_str(v: Any) -> str:
    if v is None:
        return ""
    if isinstance(v, float):
        return f"{v:.6g}"
    if isinstance(v, dict | list):
        return canonical_json(v)
    return str(v)


def to_csv(rows: Sequence[Mapping[str, Any]], columns: Sequence[str] | None = None) -> str:
    cols = list(columns or (rows[0].keys() if rows else []))
    buf = io.StringIO()
    writer = csv.writer(buf, lineterminator="\n")
    writer.writerow(cols)
    for r in rows:
        writer.writerow([_cell_str(r.get(c)) for c in cols])
    return buf.getvalue()


def to_markdown(rows: Sequence[Mapping[str, Any]], columns: Sequence[str]) -> str:
    def cell(v: Any) -> str:
        return _cell_str(v).replace("|", "/") or "NA"

    lines = ["| " + " | ".join(columns) + " |", "|" + "---|" * len(columns)]
    lines += ["| " + " | ".join(cell(r.get(c)) for c in columns) + " |" for r in rows]
    return "\n".join(lines)


def flat_cells(metrics: Mapping[str, Any], predicate: Any) -> list[dict[str, Any]]:
    rows = []
    for c in metrics["cells"]:
        if not predicate(c):
            continue
        prob, rank, cov = c["probabilistic"], c["ranking"], c["coverage"]
        at_k = rank.get("at_k") or {}
        rows.append(
            {
                "model": c["model"],
                "view": c["view"],
                "profile": c["profile"],
                "time": c["time"],
                "subject": c["subject"],
                "score_semantics": c["score_semantics"],
                "n_intended": cov["n_intended"],
                "n_assessable": cov["n_assessable"],
                "n_scored": cov["n_scored"],
                "n_failed_or_missing": cov["n_failed_or_missing"],
                "coverage_scored_of_assessable": cov["coverage_scored_of_assessable"],
                "prob_status": prob.get("status"),
                "micro_log_loss": prob.get("micro_log_loss"),
                "macro_log_loss_by_subject": prob.get("macro_log_loss_by_subject"),
                "macro_log_loss_by_subject_day": prob.get("macro_log_loss_by_subject_day"),
                "brier": prob.get("brier"),
                "ece": prob.get("ece"),
                "mean_predicted_probability": prob.get("mean_predicted_probability"),
                "observed_prevalence": prob.get("observed_prevalence"),
                "concordance_pooled": rank.get("concordance_pooled"),
                "concordance_pairs": rank.get("concordance_pairs"),
                "concordance_days_evaluable": rank.get("concordance_days_evaluable"),
                "concordance_days_unevaluable": rank.get("concordance_days_unevaluable"),
                "auc": rank.get("auc"),
                "auc_kind": rank.get("auc_kind"),
                "precision_at_1": at_k.get("1", {}).get("precision"),
                "recall_at_1": at_k.get("1", {}).get("recall"),
                "precision_at_2": at_k.get("2", {}).get("precision"),
                "recall_at_2": at_k.get("2", {}).get("recall"),
                "at_k_days_evaluable": at_k.get("1", {}).get("days_evaluable"),
                "spearman_mean": rank.get("spearman_mean"),
                "spearman_days_evaluable": rank.get("spearman_days_evaluable"),
            }
        )
    return rows


def _write(path: Path, text: str, written: list[Path]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8", newline="\n")
    written.append(path)


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run-dir", type=Path, default=DEFAULT_RUN)
    parser.add_argument("--models", default=",".join(MODEL_KEYS))
    parser.add_argument("--no-bootstrap", action="store_true")
    args = parser.parse_args(argv)
    run: Path = args.run_dir
    associations, predictions, ledger, inputs = load_inputs(run)
    models = [m for m in args.models.split(",") if m]
    metrics = evaluate(
        associations, predictions, ledger, models=models, bootstrap=not args.no_bootstrap
    )
    out = run / "evaluation"
    written: list[Path] = []
    _write(out / "metrics.json", canonical_json(metrics), written)
    _write(out / "rules.json", canonical_json(frozen_rules()), written)

    tables = out / "tables"
    summary_cols = [
        "model", "profile", "view", "score_semantics", "n_scored",
        "coverage_scored_of_assessable", "n_failed_or_missing", "micro_log_loss", "brier",
        "ece", "concordance_pooled", "auc", "precision_at_1", "spearman_mean",
        "total_cost_usd_best", "n_days_cost_unknown", "mean_latency_ms",
    ]  # fmt: skip
    _write(tables / "performance_cost.csv", to_csv(metrics["performance_cost"]), written)
    agg = flat_cells(
        metrics,
        lambda c: c["subject"] is None and not c["time"].startswith(("day:", "cum:")),
    )
    _write(tables / "aggregates.csv", to_csv(agg), written)
    daily = flat_cells(metrics, lambda c: c["time"].startswith(("day:", "cum:")))
    _write(tables / "daily_cumulative.csv", to_csv(daily), written)
    subjects = flat_cells(metrics, lambda c: c["subject"] is not None)
    _write(tables / "subjects.csv", to_csv(subjects), written)
    _write(tables / "bootstrap.csv", to_csv(metrics["bootstrap"]), written)
    ops = metrics["operations"]
    _write(tables / "operations_per_day.csv", to_csv(ops["per_day"]), written)
    _write(tables / "concurrency.csv", to_csv(ops["concurrency"]), written)
    _write(tables / "ledger_summary.csv", to_csv(ops["ledger_summary"]), written)
    _write(tables / "outcome_progression.csv", to_csv(metrics["outcome_progression"]), written)
    _write(tables / "subject_exposure.csv", to_csv(metrics["subject_exposure"]), written)

    window_cols = [
        "model", "view", "profile", "time", "n_scored", "micro_log_loss", "brier", "ece",
        "concordance_pooled", "concordance_days_evaluable", "auc", "spearman_mean",
    ]  # fmt: skip
    boot_cols = [
        "view", "trajectory_id", "model", "metric", "point", "lower", "upper", "n_days",
        "replicates_defined", "interval_kind",
    ]  # fmt: skip
    md = [
        "# Longitudinal pilot - evaluation summary",
        "",
        f"Rule set `{metrics['rule_set']}` fingerprint `{metrics['rules_fingerprint']}`.",
        f"Intended observations {metrics['population']['n_intended_observations']}; "
        f"common intersection {metrics['population']['n_common_intersection']}.",
        "Score semantics: "
        + ", ".join(f"{k}={v['score_semantics']}" for k, v in metrics["models"].items())
        + ".",
        "",
        "## Performance and cost (all days)",
        "",
        to_markdown(metrics["performance_cost"], summary_cols),
        "",
        "## Windows and early/late split",
        "",
        to_markdown(
            [r for r in agg if r["time"].startswith(("window", "half")) or r["time"] == "all"],
            window_cols,
        ),
        "",
        "## Day-block bootstrap intervals",
        "",
        "DESCRIPTIVE_WITHIN_TRAJECTORY: one trajectory per profile; these intervals describe "
        "day-to-day variability inside a trajectory and are NOT inferential.",
        "",
        to_markdown(metrics["bootstrap"], boot_cols),
        "",
    ]
    _write(tables / "summary.md", "\n".join(md), written)

    for view in VIEWS:
        folder = out / "figures" / view.lower()
        figures = build_figures(metrics, view)
        for fig in figures:
            _write(folder / f"{fig.name}.svg", render_svg(fig), written)
            _write(folder / f"{fig.name}.csv", rows_csv(fig.rows), written)
            _write(folder / f"{fig.name}.json", canonical_json(fig.rows), written)
        preamble = [
            f"Population view: {view}. Rule set {metrics['rule_set']} "
            f"({metrics['rules_fingerprint'][:12]}).",
            "Durations are SIMULATED. One trajectory per profile: all values descriptive.",
        ]
        _write(
            folder / "index.html",
            render_html(figures, f"Longitudinal pilot figures - {view}", preamble),
            written,
        )

    manifest = {
        "rules_fingerprint": metrics["rules_fingerprint"],
        "inputs": {p.as_posix(): _sha(p) for p in inputs},
        "outputs": {p.as_posix(): _sha(p) for p in written},
    }
    (out / "outputs_manifest.json").write_text(canonical_json(manifest), encoding="utf-8")
    print(
        f"wrote {len(written)} files under {out}; rules {metrics['rules_fingerprint'][:12]}; "
        f"intended {metrics['population']['n_intended_observations']}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
