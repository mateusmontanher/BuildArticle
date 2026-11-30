"""W7 - the 12 pilot figures as hand-built, dependency-free SVG (plus a combined HTML page).

Every figure is produced from the ``metrics`` document returned by
:func:`buildarticle.longitudinal.evaluation.evaluate` and carries its underlying numbers as
long-format rows (``figure, panel, series, model, profile, x, y, note``). Missing metrics are
annotated ``UNAVAILABLE`` explicitly; nothing is interpolated or imputed.

Colours: categorical slots 1-3 of the validated reference palette (blue, orange, aqua: the
three-slot set that passes the all-pairs CVD checks in light and dark mode). Profiles are
distinguished by dash pattern, so identity is never colour-alone.
"""

from __future__ import annotations

import csv
import html
import io
import math
from collections import defaultdict
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

from buildarticle.longitudinal.evaluation import ALL

WIDTH = 860
PANEL_H = 330
MARGIN_L, MARGIN_R, MARGIN_T, MARGIN_B = 72, 200, 64, 56
MODEL_SLOT = {"P": 0, "JEV": 1, "QWEN": 2}
DASHES = ("", "7 4", "2 3", "10 3 2 3")

STYLE = """
<style>
.viz{--surface:#ffffff;--text:#191919;--text2:#666666;--grid:#e6e6e6;--axis:#9c9c9c;
--s0:#257de0;--s1:#f47230;--s2:#00b894;--warn:#b3261e}
@media (prefers-color-scheme: dark){:root:where(:not([data-theme="light"])) .viz{
--surface:#191919;--text:#efefef;--text2:#9c9c9c;--grid:#2e2e2e;--axis:#666666;
--s0:#338ced;--s1:#e76624;--s2:#00a888;--warn:#f2b8b5}}
:root[data-theme="dark"] .viz{--surface:#191919;--text:#efefef;--text2:#9c9c9c;
--grid:#2e2e2e;--axis:#666666;--s0:#338ced;--s1:#e76624;--s2:#00a888;--warn:#f2b8b5}
.viz .bg{fill:var(--surface)} .viz text{font-family:system-ui,-apple-system,Segoe UI,sans-serif}
.viz .t{fill:var(--text);font-size:12px} .viz .t2{fill:var(--text2);font-size:11px}
.viz .h{fill:var(--text);font-size:15px;font-weight:600}
.viz .ph{fill:var(--text);font-size:13px;font-weight:600}
.viz .na{fill:var(--warn);font-size:11px;font-weight:600}
.viz .grid{stroke:var(--grid);stroke-width:1} .viz .axis{stroke:var(--axis);stroke-width:1}
.viz .ref{stroke:var(--axis);stroke-width:1;stroke-dasharray:4 4}
.viz .l0{stroke:var(--s0)} .viz .l1{stroke:var(--s1)} .viz .l2{stroke:var(--s2)}
.viz .f0{fill:var(--s0)} .viz .f1{fill:var(--s1)} .viz .f2{fill:var(--s2)}
.viz .line{fill:none;stroke-width:2;stroke-linejoin:round;stroke-linecap:round}
.viz .mk{stroke:var(--surface);stroke-width:2}
</style>
"""


@dataclass
class Series:
    name: str
    points: Sequence[tuple[float, float | None]]
    slot: int = 0
    dash: str = ""
    markers: bool = False
    line: bool = True
    shape: str = "circle"  # circle | square


@dataclass
class Panel:
    title: str
    x_label: str
    y_label: str
    kind: str = "line"  # line | scatter | bar
    series: list[Series] = field(default_factory=list)
    categories: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    unavailable: list[str] = field(default_factory=list)
    ref_y: float | None = None
    diagonal: bool = False
    y_min: float | None = None
    y_max: float | None = None
    x_min: float | None = None
    x_max: float | None = None


@dataclass
class Figure:
    number: int
    slug: str
    title: str
    panels: list[Panel]
    rows: list[dict[str, Any]] = field(default_factory=list)

    @property
    def name(self) -> str:
        return f"fig{self.number:02d}_{self.slug}"


# --------------------------------------------------------------------------------------------
# SVG primitives
# --------------------------------------------------------------------------------------------


def _fmt(v: float) -> str:
    if v == 0:
        return "0"
    if abs(v) >= 1e5 or abs(v) < 1e-3:
        return f"{v:.2e}"
    return f"{v:.4g}"


def nice_ticks(lo: float, hi: float, n: int = 5) -> list[float]:
    if not (math.isfinite(lo) and math.isfinite(hi)):
        return [0.0, 1.0]
    if hi <= lo:
        pad = abs(lo) * 0.1 or 1.0
        lo, hi = lo - pad, hi + pad
    raw = (hi - lo) / n
    mag = 10 ** math.floor(math.log10(raw))
    step = mag
    for m in (1, 2, 2.5, 5, 10):
        step = m * mag
        if (hi - lo) / step <= n:
            break
    start = math.floor(lo / step) * step
    ticks = []
    v = start
    while v <= hi + step * 1e-9:
        ticks.append(round(v, 12))
        v += step
    if ticks[-1] < hi:
        ticks.append(round(ticks[-1] + step, 12))
    return ticks


def _esc(text: str) -> str:
    return html.escape(text, quote=True)


def _marker(s: Series, cx: float, cy: float, r: float, tip: str) -> str:
    """Circle for the first profile, square for the second (identity never colour-alone)."""
    if s.shape == "square":
        return (
            f'<rect class="f{s.slot % 3} mk" x="{cx - r:.1f}" y="{cy - r:.1f}" '
            f'width="{2 * r:.1f}" height="{2 * r:.1f}">{tip}</rect>'
        )
    return f'<circle class="f{s.slot % 3} mk" cx="{cx:.1f}" cy="{cy:.1f}" r="{r}">{tip}</circle>'


def _panel_svg(panel: Panel, y0: float) -> list[str]:
    out: list[str] = []
    x_left, x_right = MARGIN_L, WIDTH - MARGIN_R
    header = 22 + 14 * (len(panel.notes) + len(panel.unavailable))
    top = y0 + header + 18
    bottom = y0 + PANEL_H - MARGIN_B + header
    out.append(f'<text class="ph" x="{x_left}" y="{y0 + 16}">{_esc(panel.title)}</text>')
    yy = y0 + 32
    for note in panel.notes:
        out.append(f'<text class="t2" x="{x_left}" y="{yy}">{_esc(note)}</text>')
        yy += 14
    for note in panel.unavailable:
        out.append(f'<text class="na" x="{x_left}" y="{yy}">UNAVAILABLE: {_esc(note)}</text>')
        yy += 14
    pts = [(x, y) for s in panel.series for x, y in s.points if y is not None]
    if not pts:
        mid = (top + bottom) / 2
        out.append(f'<rect x="{x_left}" y="{top}" width="{x_right - x_left}" '
                   f'height="{bottom - top}" fill="none" class="axis"/>')  # fmt: skip
        out.append(f'<text class="na" x="{(x_left + x_right) / 2}" y="{mid}" '
                   f'text-anchor="middle">UNAVAILABLE - no data for this panel</text>')  # fmt: skip
        return out
    ys = [y for _, y in pts]
    if panel.ref_y is not None:
        ys.append(panel.ref_y)
    y_lo = panel.y_min if panel.y_min is not None else min(0.0, min(ys))
    y_hi = panel.y_max if panel.y_max is not None else max(ys)
    yt = nice_ticks(y_lo, y_hi)
    y_lo, y_hi = yt[0], yt[-1]
    if panel.kind == "bar":
        n_cat = max(len(panel.categories), 1)

        def xs(v: float) -> float:
            return x_left + (v + 0.5) * (x_right - x_left) / n_cat

        xt: list[float] = []
    else:
        xv = [x for x, _ in pts]
        x_lo = panel.x_min if panel.x_min is not None else min(xv)
        x_hi = panel.x_max if panel.x_max is not None else max(xv)
        xt = nice_ticks(x_lo, x_hi, 8)
        x_lo, x_hi = xt[0], xt[-1]

        def xs(v: float) -> float:
            return x_left + (v - x_lo) / ((x_hi - x_lo) or 1.0) * (x_right - x_left)

    def ys_(v: float) -> float:
        return bottom - (v - y_lo) / ((y_hi - y_lo) or 1.0) * (bottom - top)

    for t in yt:
        out.append(f'<line class="grid" x1="{x_left}" x2="{x_right}" y1="{ys_(t):.1f}" '
                   f'y2="{ys_(t):.1f}"/>')  # fmt: skip
        out.append(f'<text class="t2" x="{x_left - 6}" y="{ys_(t) + 4:.1f}" '
                   f'text-anchor="end">{_fmt(t)}</text>')  # fmt: skip
    for t in xt:
        out.append(f'<text class="t2" x="{xs(t):.1f}" y="{bottom + 16}" '
                   f'text-anchor="middle">{_fmt(t)}</text>')  # fmt: skip
    out.append(f'<line class="axis" x1="{x_left}" x2="{x_right}" y1="{bottom}" y2="{bottom}"/>')
    x_label_y = bottom + (54 if panel.kind == "bar" else 40)
    out.append(f'<text class="t" x="{(x_left + x_right) / 2}" y="{x_label_y}" '
               f'text-anchor="middle">{_esc(panel.x_label)}</text>')  # fmt: skip
    out.append(f'<text class="t" transform="translate({x_left - 52},{(top + bottom) / 2}) '
               f'rotate(-90)" text-anchor="middle">{_esc(panel.y_label)}</text>')  # fmt: skip
    if panel.ref_y is not None:
        out.append(f'<line class="ref" x1="{x_left}" x2="{x_right}" y1="{ys_(panel.ref_y):.1f}" '
                   f'y2="{ys_(panel.ref_y):.1f}"/>')  # fmt: skip
    if panel.diagonal and panel.kind != "bar":
        lo_d, hi_d = max(xt[0], y_lo), min(xt[-1], y_hi)
        out.append(f'<line class="ref" x1="{xs(lo_d):.1f}" y1="{ys_(lo_d):.1f}" '
                   f'x2="{xs(hi_d):.1f}" y2="{ys_(hi_d):.1f}"/>')  # fmt: skip
    if panel.kind == "bar":
        n_ser = max(len(panel.series), 1)
        slot_w = (x_right - x_left) / max(len(panel.categories), 1)
        bar_w = max(min(slot_w * 0.8 / n_ser - 2, 28), 2)
        for i, cat in enumerate(panel.categories):
            cx = xs(i)
            label_y = bottom + 12
            out.append(f'<text class="t2" transform="translate({cx:.1f},{label_y}) rotate(35)" '
                       f'text-anchor="start">{_esc(cat[:22])}</text>')  # fmt: skip
        for j, s in enumerate(panel.series):
            for x, y in s.points:
                if y is None:
                    continue
                bx = xs(x) - (n_ser * (bar_w + 2)) / 2 + j * (bar_w + 2)
                yv, y_base = ys_(y), ys_(max(y_lo, 0.0))
                out.append(
                    f'<rect class="f{s.slot % 3}" x="{bx:.1f}" y="{min(yv, y_base):.1f}" '
                    f'width="{bar_w:.1f}" height="{abs(y_base - yv):.1f}" rx="2">'
                    f"<title>{_esc(s.name)} - {_esc(panel.categories[int(x)])}: {_fmt(y)}"
                    "</title></rect>"
                )
    else:
        for s in panel.series:
            if s.line and panel.kind == "line":
                seg: list[str] = []
                for x, y in [*s.points, (math.nan, None)]:
                    if y is None:
                        if len(seg) >= 2:
                            dash = f' stroke-dasharray="{s.dash}"' if s.dash else ""
                            out.append(f'<polyline class="line l{s.slot % 3}"{dash} '
                                       f'points="{" ".join(seg)}"/>')  # fmt: skip
                        seg = []
                    else:
                        seg.append(f"{xs(x):.1f},{ys_(y):.1f}")
            if s.markers or panel.kind == "scatter" or s.line is False:
                for x, y in s.points:
                    if y is None:
                        continue
                    tip = f"<title>{_esc(s.name)}: x={_fmt(x)}, y={_fmt(y)}</title>"
                    out.append(
                        _marker(s, xs(x), ys_(y), 5 if panel.kind == "scatter" else 3.5, tip)
                    )
    ly = top
    for s in panel.series:
        lx = x_right + 16
        dash = f' stroke-dasharray="{s.dash}"' if s.dash else ""
        if panel.kind == "bar":
            out.append(f'<rect class="f{s.slot % 3}" x="{lx}" y="{ly - 6}" width="18" height="10" '
                       f'rx="2"/>')  # fmt: skip
        elif s.line and panel.kind == "line":
            out.append(f'<line class="line l{s.slot % 3}"{dash} x1="{lx}" x2="{lx + 22}" '
                       f'y1="{ly - 1}" y2="{ly - 1}"/>')  # fmt: skip
        else:
            out.append(_marker(s, lx + 10, ly - 1, 4.5, ""))
        out.append(f'<text class="t" x="{lx + 28}" y="{ly + 3}">{_esc(s.name[:24])}</text>')
        ly += 18
    return out


def render_svg(fig: Figure) -> str:
    heights = [PANEL_H + 22 + 14 * (len(p.notes) + len(p.unavailable)) + 20 for p in fig.panels]
    total = 40 + sum(heights)
    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" class="viz" viewBox="0 0 {WIDTH} {total}" '
        f'width="{WIDTH}" height="{total}" role="img" aria-label="{_esc(fig.title)}">',
        f"<title>{_esc(fig.title)}</title>",
        STYLE,
        f'<rect class="bg" x="0" y="0" width="{WIDTH}" height="{total}"/>',
        f'<text class="h" x="{MARGIN_L}" y="26">Figure {fig.number}. {_esc(fig.title)}</text>',
    ]
    y = 40.0
    for panel, h in zip(fig.panels, heights, strict=True):
        parts.extend(_panel_svg(panel, y))
        y += h
    parts.append("</svg>")
    return "\n".join(parts)


ROW_FIELDS = ("figure", "panel", "series", "model", "profile", "x", "y", "note")


def rows_csv(rows: Sequence[Mapping[str, Any]]) -> str:
    buf = io.StringIO()
    writer = csv.DictWriter(buf, fieldnames=ROW_FIELDS, lineterminator="\n")
    writer.writeheader()
    for r in rows:
        writer.writerow({k: ("" if r.get(k) is None else r.get(k)) for k in ROW_FIELDS})
    return buf.getvalue()


def render_html(figures: Sequence[Figure], title: str, preamble: Sequence[str] = ()) -> str:
    body = "\n".join(
        f'<section id="{f.name}">{render_svg(f)}<p class="cap">Data: {f.name}.csv / '
        f"{f.name}.json</p></section>"
        for f in figures
    )
    notes = "".join(f"<p>{_esc(p)}</p>" for p in preamble)
    return (
        '<!doctype html><html lang="en"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1">'
        f"<title>{_esc(title)}</title><style>"
        ":root{--bg:#ffffff;--fg:#191919}"
        '@media (prefers-color-scheme: dark){:root:not([data-theme="light"]){'
        '--bg:#191919;--fg:#efefef}}:root[data-theme="dark"]{--bg:#191919;--fg:#efefef}'
        "body{background:var(--bg);color:var(--fg);font-family:system-ui,sans-serif;"
        "margin:0 auto;max-width:900px;padding:16px}svg{max-width:100%;height:auto}"
        ".cap{font-size:12px;opacity:.75}</style></head><body>"
        f"<h1>{_esc(title)}</h1>{notes}{body}</body></html>"
    )


# --------------------------------------------------------------------------------------------
# Figure builders
# --------------------------------------------------------------------------------------------


def _profiles(metrics: Mapping[str, Any]) -> list[str]:
    return list(metrics["population"]["profiles"])


def _models(metrics: Mapping[str, Any]) -> list[str]:
    return list(metrics["models"])


def _is_prob(metrics: Mapping[str, Any], model: str) -> bool:
    return bool(metrics["models"][model]["score_semantics"] == "PROBABILITY")


def _index(metrics: Mapping[str, Any]) -> dict[tuple[str, str, str, str], Mapping[str, Any]]:
    return {
        (c["model"], c["view"], c["profile"], c["time"]): c
        for c in metrics["cells"]
        if c["subject"] is None
    }


def _get(cell: Mapping[str, Any] | None, block: str, key: str) -> float | None:
    if cell is None:
        return None
    value = cell.get(block, {}).get(key)
    return float(value) if isinstance(value, int | float) else None


def _day_series(
    fig: Figure,
    panel: Panel,
    metrics: Mapping[str, Any],
    view: str,
    prefix: str,
    block: str,
    key: str,
    *,
    prob_only: bool,
    markers: bool = False,
) -> None:
    idx = _index(metrics)
    days = metrics["population"]["days"]
    for model in _models(metrics):
        if prob_only and not _is_prob(metrics, model):
            sem = metrics["models"][model]["score_semantics"]
            panel.unavailable.append(f"{model} - {sem} score semantics (no probabilistic metric)")
            fig.rows.append(
                {"figure": fig.name, "panel": panel.title, "model": model,
                 "note": f"UNAVAILABLE {sem} semantics"}
            )  # fmt: skip
            continue
        for pi, prof in enumerate(_profiles(metrics)):
            pts: list[tuple[float, float | None]] = []
            for d in days:
                v = _get(idx.get((model, view, prof, f"{prefix}:{d:02d}")), block, key)
                pts.append((float(d), v))
                fig.rows.append(
                    {"figure": fig.name, "panel": panel.title, "series": f"{model} {prof}",
                     "model": model, "profile": prof, "x": d, "y": v,
                     "note": "" if v is not None else "UNDEFINED (unevaluable or no data)"}
                )  # fmt: skip
            panel.series.append(
                Series(f"{model} · {prof}", pts, MODEL_SLOT.get(model, 0),
                       DASHES[pi % len(DASHES)], markers=markers,
                       shape="circle" if pi % 2 == 0 else "square")
            )  # fmt: skip


def fig_performance_vs_day(m: Mapping[str, Any], view: str) -> Figure:
    fig = Figure(1, "performance_vs_day", "Performance vs day (per-day micro Log Loss)", [])
    p = Panel("Per-day micro Log Loss (lower is better)", "simulated day", "Log Loss",
              notes=[f"view {view}; eps = 1e-6 clipping inside the metric"])  # fmt: skip
    _day_series(fig, p, m, view, "day", "probabilistic", "micro_log_loss", prob_only=True,
                markers=True)  # fmt: skip
    fig.panels.append(p)
    return fig


def fig_cumulative(m: Mapping[str, Any], view: str, number: int, key: str, label: str) -> Figure:
    fig = Figure(number, f"cumulative_{key}", f"Cumulative {label} through day d", [])
    p = Panel(f"Cumulative micro {label} (days 1..d)", "simulated day", label,
              notes=[f"view {view}"])  # fmt: skip
    _day_series(fig, p, m, view, "cum", "probabilistic", key, prob_only=True)
    fig.panels.append(p)
    return fig


def fig_ranking(m: Mapping[str, Any], view: str) -> Figure:
    fig = Figure(4, "ranking_vs_day", "Ranking performance vs day (observed subjects only)", [])
    a = Panel("Per-day pairwise concordance", "simulated day", "concordance", ref_y=0.5,
              y_min=0.0, y_max=1.0,
              notes=[f"view {view}; dashed line = 0.5 (uninformative)",
                     "gaps = unevaluable days (counted, never imputed)"])  # fmt: skip
    _day_series(fig, a, m, view, "day", "ranking", "concordance_pooled", prob_only=False,
                markers=True)  # fmt: skip
    b = Panel("Cumulative pooled pairwise concordance", "simulated day", "concordance",
              ref_y=0.5, y_min=0.0, y_max=1.0, notes=[f"view {view}"])  # fmt: skip
    _day_series(fig, b, m, view, "cum", "ranking", "concordance_pooled", prob_only=False)
    fig.panels += [a, b]
    return fig


def _ops_series(
    fig: Figure, panel: Panel, m: Mapping[str, Any], key: str, scale: float = 1.0
) -> None:
    rows = m["operations"]["per_day"]
    for model in _models(m):
        for pi, prof in enumerate(_profiles(m)):
            mine = sorted(
                (r for r in rows if r["model"] == model and r["profile_id"] == prof),
                key=lambda r: r["day"],
            )
            pts: list[tuple[float, float | None]] = []
            for r in mine:
                v = r.get(key)
                y = float(v) * scale if isinstance(v, int | float) else None
                pts.append((float(r["day"]), y))
                fig.rows.append(
                    {"figure": fig.name, "panel": panel.title, "series": f"{model} {prof}",
                     "model": model, "profile": prof, "x": r["day"], "y": y,
                     "note": "" if y is not None else "UNAVAILABLE (not reported)"}
                )  # fmt: skip
            if not mine or all(y is None for _, y in pts):
                panel.unavailable.append(f"{model} · {prof} - {key} not reported")
                continue
            panel.series.append(
                Series(f"{model} · {prof}", pts, MODEL_SLOT.get(model, 0),
                       DASHES[pi % len(DASHES)])
            )  # fmt: skip


def fig_cost(m: Mapping[str, Any]) -> Figure:
    fig = Figure(5, "cumulative_cost", "Cumulative operational cost (competitors)", [])
    unknown = sum(
        1 for r in m["operations"]["per_day"] if r["cost_source"] in ("UNKNOWN", "PARTIAL")
    )
    p = Panel("Cumulative best-available cost", "simulated day", "USD",
              notes=["observed cost, else estimated; unknown never invented",
                     f"prediction-days with unknown cost: {unknown}"])  # fmt: skip
    _ops_series(fig, p, m, "cumulative_cost_usd_best")
    fig.panels.append(p)
    return fig


def fig_latency(m: Mapping[str, Any]) -> Figure:
    fig = Figure(6, "latency_vs_day", "Prediction latency vs day", [])
    p = Panel("Latency per prediction (sum over records of the day)", "simulated day", "seconds",
              notes=["latency_ms of PredictionRecord / 1000"])  # fmt: skip
    _ops_series(fig, p, m, "latency_ms", 1e-3)
    fig.panels.append(p)
    return fig


def fig_context(m: Mapping[str, Any]) -> Figure:
    fig = Figure(7, "context_growth", "Historical context growth", [])
    a = Panel("Public history events available before the lesson", "simulated day", "events",
              notes=["model-independent; count of observed exercises with day < d"])  # fmt: skip
    by_traj: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for r in m["outcome_progression"]:
        by_traj[r["profile_id"]].append(r)
    for pi, prof in enumerate(_profiles(m)):
        running, pts = 0, []
        for r in sorted(by_traj[prof], key=lambda r: r["day"]):
            pts.append((float(r["day"]), float(running)))
            fig.rows.append(
                {"figure": fig.name, "panel": a.title, "series": f"history {prof}",
                 "profile": prof, "x": r["day"], "y": running}
            )  # fmt: skip
            running += r["n_exercises"]
        a.series.append(Series(f"profile {prof}", pts, pi % 3, DASHES[pi % len(DASHES)]))
    b = Panel("Model input tokens per prediction day", "simulated day", "input tokens",
              notes=["provider-reported input tokens (P has no token context)"])  # fmt: skip
    _ops_series(fig, b, m, "input_tokens")
    fig.panels += [a, b]
    return fig


def fig_perf_cost(m: Mapping[str, Any], view: str) -> Figure:
    fig = Figure(8, "performance_cost", "Performance-cost comparison", [])
    panels = [
        Panel("Pooled concordance vs total cost", "total best-available cost (USD)",
              "pooled concordance", kind="scatter", ref_y=0.5, notes=[f"view {view}"]),
        Panel("Micro Log Loss vs total cost", "total best-available cost (USD)",
              "micro Log Loss", kind="scatter", notes=[f"view {view}; probabilistic models"]),
    ]  # fmt: skip
    for row in m["performance_cost"]:
        if row["view"] != view or row["profile"] == ALL:
            continue
        for panel, key in zip(panels, ("concordance_pooled", "micro_log_loss"), strict=True):
            x, y = row["total_cost_usd_best"], row[key]
            fig.rows.append(
                {"figure": fig.name, "panel": panel.title,
                 "series": f"{row['model']} {row['profile']}", "model": row["model"],
                 "profile": row["profile"], "x": x, "y": y,
                 "note": "" if x is not None and y is not None else "UNAVAILABLE"}
            )  # fmt: skip
            label = f"{row['model']} · {row['profile']}"
            if x is None or y is None:
                if x is None:
                    why = "cost unknown"
                elif key == "micro_log_loss" and row["score_semantics"] != "PROBABILITY":
                    why = f"{row['score_semantics']} score semantics"
                else:
                    why = f"{key} undefined"
                panel.unavailable.append(f"{label} - {why}")
                continue
            shape = "circle" if _profiles(m).index(row["profile"]) % 2 == 0 else "square"
            panel.series.append(
                Series(label, [(float(x), float(y))], MODEL_SLOT.get(row["model"], 0),
                       line=False, shape=shape)
            )  # fmt: skip
    fig.panels += panels
    return fig


def fig_outcomes(m: Mapping[str, Any]) -> Figure:
    fig = Figure(9, "outcome_progression", "Profile-specific outcome progression", [])
    p = Panel("Observed error rate per day (markers) and cumulative (line)", "simulated day",
              "error rate", y_min=0.0, y_max=1.0,
              notes=["assessable exercises only; not-assessable counted in the CSV"])  # fmt: skip
    for pi, prof in enumerate(_profiles(m)):
        rows = sorted((r for r in m["outcome_progression"] if r["profile_id"] == prof),
                      key=lambda r: r["day"])  # fmt: skip
        daily = [(float(r["day"]), r["error_rate"]) for r in rows]
        cum = [(float(r["day"]), r["cumulative_error_rate"]) for r in rows]
        for r in rows:
            fig.rows.append(
                {"figure": fig.name, "panel": p.title, "series": f"daily {prof}",
                 "profile": prof, "x": r["day"], "y": r["error_rate"],
                 "note": f"n_assessable={r['n_assessable']};"
                         f"n_not_assessable={r['n_not_assessable']}"}
            )  # fmt: skip
            fig.rows.append(
                {"figure": fig.name, "panel": p.title, "series": f"cumulative {prof}",
                 "profile": prof, "x": r["day"], "y": r["cumulative_error_rate"]}
            )  # fmt: skip
        shape = "circle" if pi % 2 == 0 else "square"
        p.series.append(Series(f"{prof} daily", daily, pi % 3, line=False, shape=shape))
        p.series.append(Series(f"{prof} cumulative", cum, pi % 3, DASHES[pi % len(DASHES)]))
    fig.panels.append(p)
    return fig


def fig_exposure(m: Mapping[str, Any]) -> Figure:
    fig = Figure(10, "exposure_coverage", "Subject exposure and evaluation coverage", [])
    subjects = sorted({r["subject_id"] for r in m["subject_exposure"]})
    a = Panel("Days each subject was sampled", "subject", "days sampled", kind="bar",
              categories=subjects)  # fmt: skip
    for pi, prof in enumerate(_profiles(m)):
        by_sid = {r["subject_id"]: r for r in m["subject_exposure"] if r["profile_id"] == prof}
        pts: list[tuple[float, float | None]] = []
        for i, sid in enumerate(subjects):
            v = by_sid[sid]["n_days_sampled"] if sid in by_sid else 0
            pts.append((float(i), float(v)))
            fig.rows.append(
                {"figure": fig.name, "panel": a.title, "series": f"profile {prof}",
                 "profile": prof, "x": sid, "y": v}
            )  # fmt: skip
        a.series.append(Series(f"profile {prof}", pts, pi % 3))
    b = Panel("Scored coverage of assessable observations per day", "simulated day",
              "coverage", y_min=0.0, y_max=1.0,
              notes=["view FULL_INTENDED",
                     "failures and missing associations lower coverage"])  # fmt: skip
    _day_series(fig, b, m, "FULL_INTENDED", "day", "coverage", "coverage_scored_of_assessable",
                prob_only=False)  # fmt: skip
    fig.panels += [a, b]
    return fig


def fig_calibration(m: Mapping[str, Any], view: str) -> Figure:
    fig = Figure(11, "calibration", "Calibration comparison (10 equal-width bins)", [])
    p = Panel("Reliability diagram, all days", "mean predicted probability", "observed error rate",
              kind="line", diagonal=True, y_min=0.0, y_max=1.0, x_min=0.0, x_max=1.0,
              notes=[f"view {view}; dashed diagonal = perfect calibration"])  # fmt: skip
    idx = _index(m)
    for model in _models(m):
        if not _is_prob(m, model):
            sem = m["models"][model]["score_semantics"]
            p.unavailable.append(f"{model} - {sem} semantics (no calibration)")
            continue
        for pi, prof in enumerate(_profiles(m)):
            cell = idx.get((model, view, prof, "all"))
            prob = (cell or {}).get("probabilistic", {})
            bins = prob.get("reliability") or []
            pts = [
                (float(b["mean_predicted"]), float(b["observed_rate"])) for b in bins if b["n"] > 0
            ]
            for b in bins:
                fig.rows.append(
                    {"figure": fig.name, "panel": p.title, "series": f"{model} {prof}",
                     "model": model, "profile": prof, "x": b["mean_predicted"],
                     "y": b["observed_rate"], "note": f"bin={b['bin']};n={b['n']}"}
                )  # fmt: skip
            if not pts:
                p.unavailable.append(f"{model} · {prof} - no scored observations")
                continue
            ece = prob.get("ece")
            label = f"{model} · {prof} ECE {_fmt(ece) if ece is not None else 'NA'}"
            p.series.append(
                Series(label, pts, MODEL_SLOT.get(model, 0), DASHES[pi % len(DASHES)],
                       markers=True)
            )  # fmt: skip
    fig.panels.append(p)
    return fig


def fig_concurrency(m: Mapping[str, Any]) -> Figure:
    fig = Figure(12, "concurrency_resources", "Execution concurrency and resource utilization", [])
    a = Panel("Idealized concurrency ratio per day (sum / max model latency)", "simulated day",
              "ratio",
              notes=["IDEALIZED: measured overlap not recorded by lp-contracts-v1"])  # fmt: skip
    for pi, prof in enumerate(_profiles(m)):
        rows = sorted((r for r in m["operations"]["concurrency"] if r["profile_id"] == prof),
                      key=lambda r: r["day"])  # fmt: skip
        pts = [(float(r["day"]), r["idealized_concurrency_ratio"]) for r in rows]
        for r in rows:
            fig.rows.append(
                {"figure": fig.name, "panel": a.title, "series": f"profile {prof}",
                 "profile": prof, "x": r["day"], "y": r["idealized_concurrency_ratio"],
                 "note": f"n_models={r['n_models']}"}
            )  # fmt: skip
        a.series.append(Series(f"profile {prof}", pts, pi % 3, DASHES[pi % len(DASHES)]))
    models = _models(m)
    panels = [a]
    for key, label, unit, scale in (
        ("cpu_ms", "Mean CPU time per prediction day", "ms", 1.0),
        ("peak_memory_bytes", "Max peak memory per model", "MiB", 1.0 / 2**20),
    ):
        panel = Panel(label, "model", unit, kind="bar", categories=models)
        for pi, prof in enumerate(_profiles(m)):
            pts = []
            for i, model in enumerate(models):
                vals = [
                    float(r[key])
                    for r in m["operations"]["per_day"]
                    if r["model"] == model and r["profile_id"] == prof and r[key] is not None
                ]
                if key == "cpu_ms":
                    v = math.fsum(vals) / len(vals) if vals else None
                else:
                    v = max(vals) if vals else None
                y = v * scale if v is not None else None
                pts.append((float(i), y))
                fig.rows.append(
                    {"figure": fig.name, "panel": label, "series": f"profile {prof}",
                     "model": model, "profile": prof, "x": model, "y": y,
                     "note": "" if y is not None else "UNAVAILABLE (not reported)"}
                )  # fmt: skip
                if y is None:
                    panel.unavailable.append(f"{model} · {prof} - {key} not reported")
            panel.series.append(Series(f"profile {prof}", pts, pi % 3))
        panels.append(panel)
    fig.panels += panels
    return fig


def build_figures(metrics: Mapping[str, Any], view: str = "COMMON_INTERSECTION") -> list[Figure]:
    """All 12 figures for one population view (coverage panel always uses FULL_INTENDED)."""
    return [
        fig_performance_vs_day(metrics, view),
        fig_cumulative(metrics, view, 2, "micro_log_loss", "Log Loss"),
        fig_cumulative(metrics, view, 3, "brier", "Brier"),
        fig_ranking(metrics, view),
        fig_cost(metrics),
        fig_latency(metrics),
        fig_context(metrics),
        fig_perf_cost(metrics, view),
        fig_outcomes(metrics),
        fig_exposure(metrics),
        fig_calibration(metrics, view),
        fig_concurrency(metrics),
    ]
