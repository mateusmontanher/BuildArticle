"""LP2 figures 1-18 as dependency-free SVG, each with its machine-readable data (CSV + JSON).

    python scripts/lp2_figures.py --metrics RUN/analysis/metrics.json --dev DEV/analysis.json \
        --parallel-log RUN/../parallel/workstream_log.jsonl --out RUN/analysis/figures

Unavailable values are written as ``UNAVAILABLE`` in the data and annotated on the figure;
nothing is interpolated or invented.
"""

from __future__ import annotations

import argparse
import csv
import html
import json
from collections.abc import Sequence
from datetime import datetime
from pathlib import Path
from typing import Any

PALETTE = ["#2a6fdb", "#e07b00", "#1a9e8f", "#8a5cc2", "#c23b5a", "#5f7f1f", "#7a7a7a", "#b38600"]
W, H = 900, 420
ML, MR, MT, MB = 70, 230, 56, 60
LABEL = {"QWEN": "LLM (DeepSeek V4.1 Flash)", "JEV": "Jev (ordinal)", "P": "P"}


def label(name: str) -> str:
    return LABEL.get(name, name)


class Fig:
    def __init__(self, fid: str, title: str, xlabel: str, ylabel: str) -> None:
        self.fid, self.title, self.xlabel, self.ylabel = fid, title, xlabel, ylabel
        self.rows: list[dict[str, Any]] = []
        self.notes: list[str] = []

    def add(self, series: str, x: Any, y: float | None, note: str = "") -> None:
        self.rows.append(
            {"series": series, "x": x, "y": "UNAVAILABLE" if y is None else y, "note": note}
        )


def _num(v: Any) -> float | None:
    return float(v) if isinstance(v, int | float) else None


def _scale(lo: float, hi: float, a: float, b: float):  # type: ignore[no-untyped-def]
    span = hi - lo or 1.0
    return lambda v: a + (v - lo) / span * (b - a)


def _frame(fig: Fig, ylo: float, yhi: float) -> list[str]:
    out = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}" '
        'font-family="Segoe UI, Arial, sans-serif" font-size="12">',
        f'<rect width="{W}" height="{H}" fill="#ffffff"/>',
        f'<text x="{ML}" y="24" font-size="15" font-weight="600">{html.escape(fig.title)}</text>',
        f'<text x="{ML + (W - ML - MR) / 2}" y="{H - 14}" text-anchor="middle">{html.escape(fig.xlabel)}</text>',
        f'<text transform="translate(16 {MT + (H - MT - MB) / 2}) rotate(-90)" text-anchor="middle">'
        f"{html.escape(fig.ylabel)}</text>",
    ]
    sy = _scale(ylo, yhi, H - MB, MT)
    for i in range(6):
        v = ylo + (yhi - ylo) * i / 5
        y = sy(v)
        out.append(f'<line x1="{ML}" y1="{y:.1f}" x2="{W - MR}" y2="{y:.1f}" stroke="#e5e5e5"/>')
        out.append(f'<text x="{ML - 6}" y="{y + 4:.1f}" text-anchor="end">{v:.3g}</text>')
    out.append(f'<line x1="{ML}" y1="{H - MB}" x2="{W - MR}" y2="{H - MB}" stroke="#555"/>')
    return out


def _notes(fig: Fig, out: list[str]) -> None:
    for i, n in enumerate(fig.notes[:4]):
        out.append(
            f'<text x="{W - MR + 10}" y="{H - MB - 60 + i * 14}" font-size="10" fill="#666">'
            f"{html.escape(n[:40])}</text>"
        )


def line_svg(fig: Fig, ylo: float | None = None, yhi: float | None = None) -> str:
    series: dict[str, list[tuple[float, float]]] = {}
    xs_all: list[float] = []
    for r in fig.rows:
        if isinstance(r["y"], int | float) and isinstance(r["x"], int | float):
            series.setdefault(r["series"], []).append((float(r["x"]), float(r["y"])))
            xs_all.append(float(r["x"]))
    ys = [y for pts in series.values() for _, y in pts]
    if not ys:
        fig.notes.append("NO DATA AVAILABLE")
        ys, xs_all = [0.0, 1.0], [0.0, 1.0]
    lo = min(ys) if ylo is None else ylo
    hi = max(ys) if yhi is None else yhi
    if hi - lo < 1e-9:
        hi = lo + 1.0
    out = _frame(fig, lo, hi)
    sx = _scale(min(xs_all), max(xs_all), ML, W - MR)
    sy = _scale(lo, hi, H - MB, MT)
    for x in sorted(set(xs_all))[:: max(1, len(set(xs_all)) // 10)]:
        out.append(f'<text x="{sx(x):.1f}" y="{H - MB + 16}" text-anchor="middle">{x:g}</text>')
    for i, (name, pts) in enumerate(sorted(series.items())):
        pts.sort()
        color = PALETTE[i % len(PALETTE)]
        d = " ".join(
            f"{'M' if j == 0 else 'L'}{sx(x):.1f},{sy(y):.1f}" for j, (x, y) in enumerate(pts)
        )
        dash = "" if i < 4 else ' stroke-dasharray="6 3"'
        out.append(f'<path d="{d}" fill="none" stroke="{color}" stroke-width="2"{dash}/>')
        for x, y in pts if len(pts) <= 12 else []:
            out.append(f'<circle cx="{sx(x):.1f}" cy="{sy(y):.1f}" r="3" fill="{color}"/>')
        out.append(
            f'<text x="{W - MR + 10}" y="{MT + 14 + i * 16}" fill="{color}">{html.escape(name[:34])}</text>'
        )
    _notes(fig, out)
    out.append("</svg>")
    return "\n".join(out)


def bar_svg(fig: Fig, ylo: float | None = None, yhi: float | None = None) -> str:
    groups = list(dict.fromkeys(str(r["x"]) for r in fig.rows))
    series = list(dict.fromkeys(r["series"] for r in fig.rows))
    vals = [float(r["y"]) for r in fig.rows if isinstance(r["y"], int | float)]
    if not vals:
        fig.notes.append("NO DATA AVAILABLE")
        vals = [0.0, 1.0]
    lo = min(0.0, min(vals)) if ylo is None else ylo
    hi = max(vals) * 1.08 if yhi is None else yhi
    if hi - lo < 1e-12:
        hi = lo + 1.0
    out = _frame(fig, lo, hi)
    sy = _scale(lo, hi, H - MB, MT)
    gw = (W - ML - MR) / max(1, len(groups))
    bw = gw * 0.8 / max(1, len(series))
    for gi, g in enumerate(groups):
        out.append(
            f'<text x="{ML + gi * gw + gw / 2:.1f}" y="{H - MB + 16}" text-anchor="middle" font-size="11">'
            f"{html.escape(g[:22])}</text>"
        )
        for si, s in enumerate(series):
            row = next((r for r in fig.rows if str(r["x"]) == g and r["series"] == s), None)
            if row is None:
                continue
            x = ML + gi * gw + gw * 0.1 + si * bw
            if not isinstance(row["y"], int | float):
                out.append(
                    f'<text x="{x:.1f}" y="{H - MB - 4}" font-size="9" fill="#999">N/A</text>'
                )
                continue
            y0, y1 = sy(max(lo, 0.0)), sy(float(row["y"]))
            out.append(
                f'<rect x="{x:.1f}" y="{min(y0, y1):.1f}" width="{bw * 0.92:.1f}" '
                f'height="{abs(y1 - y0):.1f}" fill="{PALETTE[si % len(PALETTE)]}"/>'
            )
    for si, s in enumerate(series):
        out.append(
            f'<text x="{W - MR + 10}" y="{MT + 14 + si * 16}" fill="{PALETTE[si % len(PALETTE)]}">'
            f"{html.escape(s[:34])}</text>"
        )
    _notes(fig, out)
    out.append("</svg>")
    return "\n".join(out)


def save(fig: Fig, svg: str, out: Path) -> dict[str, Any]:
    out.mkdir(parents=True, exist_ok=True)
    (out / f"{fig.fid}.svg").write_text(svg, "utf-8")
    with (out / f"{fig.fid}.csv").open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=["series", "x", "y", "note"])
        w.writeheader()
        w.writerows(fig.rows)
    doc = {
        "figure": fig.fid,
        "title": fig.title,
        "x": fig.xlabel,
        "y": fig.ylabel,
        "notes": fig.notes,
        "rows": fig.rows,
    }
    (out / f"{fig.fid}.json").write_text(json.dumps(doc, indent=1), "utf-8")
    return {"figure": fig.fid, "title": fig.title, "rows": len(fig.rows), "notes": fig.notes}


def build(
    metrics: dict[str, Any], dev: dict[str, Any], plog: list[dict[str, Any]], out: Path
) -> list[dict[str, Any]]:
    main = metrics["main"]
    models: list[str] = metrics["competitors"]
    base: list[str] = metrics["baselines"]
    allm = [*models, *base]
    index = []

    f = Fig(
        "fig01_concordance_by_model_profile",
        "Tie-aware concordance by model and profile",
        "model",
        "concordance",
    )
    for m in allm:
        c = main[m]["concordance"]
        for p, v in sorted(c["profile_macro"].items()):
            f.add(f"profile {p}", label(m), _num(v))
        f.add("micro pooled", label(m), _num(c["micro"]))
    index.append(save(f, bar_svg(f, 0.0, 1.0), out))

    f = Fig(
        "fig02_vs_baselines",
        "Micro concordance minus baselines (positive = better)",
        "competitor",
        "difference",
    )
    for m in models:
        for b in base:
            a, bb = _num(main[m]["concordance"]["micro"]), _num(main[b]["concordance"]["micro"])
            f.add(f"vs {b}", label(m), None if a is None or bb is None else a - bb)
    index.append(save(f, bar_svg(f), out))

    def series_daily(model: str, key: str) -> list[dict[str, Any]]:
        lon = main[model].get("longitudinal") or {}
        return list(lon.get("daily", []))

    f = Fig(
        "fig03_longitudinal_concordance",
        "Cumulative micro concordance by lesson",
        "lesson",
        "cumulative concordance",
    )
    for m in allm:
        for d in series_daily(m, "daily"):
            f.add(label(m), d.get("lesson_index"), _num(d["cumulative"].get("concordance")))
    index.append(save(f, line_svg(f, 0.0, 1.0), out))

    f = Fig(
        "fig04_cumulative_log_loss",
        "Cumulative log loss (probabilistic models only)",
        "lesson",
        "log loss",
    )
    for m in allm:
        rows = series_daily(m, "daily")
        if not any(_num(d["cumulative"].get("log_loss")) is not None for d in rows):
            f.notes.append(f"{label(m)}: N/A (ordinal or no probabilities)")
            continue
        for d in rows:
            f.add(label(m), d.get("lesson_index"), _num(d["cumulative"].get("log_loss")))
    index.append(save(f, line_svg(f), out))

    f = Fig(
        "fig05_calibration",
        "Calibration (mean predicted vs observed error, 10 bins)",
        "mean predicted probability",
        "observed error rate",
    )
    for m in allm:
        prob = main[m].get("probabilistic") or {}
        if prob.get("status") not in (None, "OK") and not prob.get("calibration"):
            f.notes.append(f"{label(m)}: N/A")
            continue
        for b in prob.get("calibration", []) or []:
            if b.get("count"):
                f.add(
                    f"{label(m)} (Brier {prob.get('brier', 0):.3f})",
                    _num(b.get("mean_p")),
                    _num(b.get("observed_rate")),
                )
    index.append(save(f, line_svg(f, 0.0, 1.0), out))

    f = Fig(
        "fig06_by_historical_depth",
        "Concordance by prior target observations (pair shares)",
        "depth bucket",
        "concordance",
    )
    for m in allm:
        lon = main[m].get("longitudinal") or {}
        for bucket, v in (lon.get("historical_depth") or {}).items():
            f.add(label(m), bucket, _num(v.get("concordance")) if isinstance(v, dict) else None)
    index.append(save(f, bar_svg(f, 0.0, 1.0), out))

    abl = metrics["historical_ablation"]["windows"]
    order = [k for k in ("days_5", "days_10", "days_20", "full") if k in abl]
    xpos = {"days_5": 5, "days_10": 10, "days_20": 20, "full": 50}
    f = Fig(
        "fig07_window_vs_performance",
        "Historical window vs concordance (anchors 25-50; full plotted at 50)",
        "window (calendar days)",
        "micro concordance",
    )
    f8 = Fig(
        "fig08_window_vs_cost",
        "Historical window vs mean cost per prediction",
        "window (calendar days)",
        "USD per call",
    )
    f9 = Fig(
        "fig09_window_vs_context",
        "Historical window vs mean input tokens",
        "window (calendar days)",
        "input tokens",
    )
    for k in order:
        for m in allm:
            e = abl[k].get(m) or {}
            ev = e.get("evaluation") or {}
            f.add(label(m), xpos[k], _num((ev.get("concordance") or {}).get("micro")))
            ops = e.get("operations") or {}
            if m in models:
                calls = ops.get("calls") or 0
                tot = _num(ops.get("cost_usd_total"))
                f8.add(label(m), xpos[k], None if tot is None or not calls else tot / calls)
                f9.add(label(m), xpos[k], _num(ops.get("input_tokens_mean")))
    f8.notes.append("P: no API charge (CPU estimate in tables)")
    f9.notes.append("P: tokens N/A (numeric features)")
    index.append(save(f, line_svg(f, 0.0, 1.0), out))
    index.append(save(f8, line_svg(f8), out))
    index.append(save(f9, line_svg(f9), out))

    f = Fig(
        "fig10_cumulative_cost",
        "Cumulative observed/estimated cost by lesson (full-history replay)",
        "lesson",
        "USD",
    )
    for m in models:
        for d in metrics.get("cost_series", {}).get(m, []):
            f.add(label(m), d["lesson_index"], _num(d["cumulative_usd"]))
    if not metrics.get("cost_series"):
        f.notes.append("cost series unavailable")
    index.append(save(f, line_svg(f), out))

    f = Fig("fig11_latency", "Latency per prediction (ms)", "model", "milliseconds")
    for m in models:
        ops = main[m]["operations"]
        for stat in ("latency_ms_mean", "latency_ms_p50", "latency_ms_max"):
            f.add(stat.replace("latency_ms_", ""), label(m), _num(ops.get(stat)))
    index.append(save(f, bar_svg(f), out))

    f = Fig(
        "fig12_degeneracy_ties",
        "Score degeneracy: tied comparable pairs and all-equal days",
        "model",
        "share / count",
    )
    for m in allm:
        sd = main[m]["score_diagnostics"]
        f.add("tied comparable pair share", label(m), _num(sd.get("tied_pair_fraction")))
        md = sd.get("model_days") or 0
        f.add(
            "all-subject-equal day share",
            label(m),
            (sd.get("all_subject_degenerate_model_days") or 0) / md if md else None,
        )
    index.append(save(f, bar_svg(f, 0.0, 1.0), out))

    c4 = metrics["c4_v2"]
    f = Fig(
        "fig13_error_prevalence_over_time",
        "Observed error prevalence by lesson (5-lesson rolling)",
        "lesson",
        "error rate",
    )
    for p, series in sorted(metrics.get("prevalence_series", {}).items()):
        for d in series:
            f.add(f"profile {p}", d["lesson_index"], _num(d["rolling5"]))
    index.append(save(f, line_svg(f, 0.0, 1.0), out))

    f = Fig(
        "fig14_error_by_target_gap",
        "Error rate by pre-lesson target gap",
        "gap bin (days)",
        "error rate",
    )
    for p, doc in sorted(c4["profiles"].items()):
        for b in ("first", "1", "2-3", "4-7", "8+"):
            f.add(f"profile {p} observed", b, _num(doc["bins"][b]["observed_error_rate"]))
    index.append(save(f, bar_svg(f, 0.0, 1.0), out))

    f = Fig(
        "fig15_c4_interaction",
        f"C4-V2 retention interaction (verdict {c4['verdict']})",
        "quantity",
        "error-rate difference",
    )
    f.add("observed", "F_A", _num(c4["F_A"]))
    f.add("observed", "F_D", _num(c4["F_D"]))
    f.add("observed", "I = F_D - F_A", _num(c4["I_forgetting"]))
    f.add("observed", "I stratified", _num(c4["I_stratified_period_x_depth"]))
    ci = c4.get("bootstrap_subject_cluster_90ci")
    if ci:
        f.add("bootstrap 90% (subjects)", "I low", _num(ci[0]))
        f.add("bootstrap 90% (subjects)", "I high", _num(ci[1]))
    f.add("frozen threshold", "I = F_D - F_A", 0.05)
    index.append(save(f, bar_svg(f), out))

    f = Fig(
        "fig16_subject_exposure_coverage",
        "Assessable target outcomes per subject (short+long gaps)",
        "subject",
        "outcomes",
    )
    for p, doc in sorted(c4["profiles"].items()):
        for s, v in sorted(doc["by_subject"].items()):
            f.add(f"profile {p}", s.split(".")[-1], float((v["short_n"] or 0) + (v["long_n"] or 0)))
    index.append(save(f, bar_svg(f), out))

    f = Fig(
        "fig17_llm_dev_comparison",
        "LP-R3 development: Qwen vs DeepSeek variants (LP1 dev snapshots)",
        "variant",
        "value",
    )
    for v, r in sorted(dev["results"].items()):
        f.add("dev concordance", v, _num(r.get("pooled_concordance")))
        f.add("tied pair share", v, _num(r.get("tied_pair_share")))
        f.add("validity", v, _num(r.get("validity")))
        f.add("input-order tau", v, _num(r.get("input_order_tau_mean")))
    f.notes.append(f"selected: {dev.get('final_selection', dev.get('selected_variant'))}")
    index.append(save(f, bar_svg(f, -0.4, 1.05), out))

    f = Fig(
        "fig18_parallel_execution",
        "Workstream execution intervals (actual, from the workstream log)",
        "minutes since first start",
        "workstream",
    )
    starts: dict[str, datetime] = {}
    t0 = None
    for e in plog:
        t = datetime.fromisoformat(e["at"])
        t0 = t if t0 is None or t < t0 else t0
    for e in plog:
        t = datetime.fromisoformat(e["at"])
        ws = e["workstream"]
        if e["event"] == "start" and ws not in starts:
            starts[ws] = t
        elif e["event"] == "complete" and ws in starts and t0 is not None:
            f.add(ws, (starts[ws] - t0).total_seconds() / 60, None, "start")
            f.rows[-1]["y"] = (t - starts[ws]).total_seconds() / 60
            f.rows[-1]["note"] = (
                f"start_min={(starts[ws] - t0).total_seconds() / 60:.1f}; duration_min"
            )
    index.append(save(f, bar_svg(f), out))
    (out / "index.json").write_text(json.dumps(index, indent=1), "utf-8")
    return index


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--metrics", type=Path, required=True)
    ap.add_argument("--dev", type=Path, required=True)
    ap.add_argument("--selection", type=Path, required=True)
    ap.add_argument("--parallel-log", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    args = ap.parse_args()
    metrics = json.loads(args.metrics.read_text("utf-8"))
    dev = json.loads(args.dev.read_text("utf-8"))
    dev["final_selection"] = json.loads(args.selection.read_text("utf-8"))["final_selection"]
    plog = [json.loads(x) for x in args.parallel_log.read_text("utf-8").splitlines() if x.strip()]
    index = build(metrics, dev, plog, args.out)
    print(json.dumps([(i["figure"], i["rows"]) for i in index]))
    return 0


def _unused(_: Sequence[Any]) -> None:  # pragma: no cover
    return None


if __name__ == "__main__":
    raise SystemExit(main())
