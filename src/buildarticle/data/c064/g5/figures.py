"""Deterministic SVG figures for G5 (no plotting dependency). Every figure states its unit and denominator.

Inputs are the sanitized tables only, so the figures are reproducible offline from the bundle.
"""

import csv
import json
import math
from pathlib import Path
from typing import Any
from xml.sax.saxutils import escape

C1, C2, C3, GRID, TXT = "#2a6f97", "#d1495b", "#66a182", "#d9d9d9", "#222222"
FONT = "font-family='Helvetica, Arial, sans-serif'"


def _rd(p: Path) -> list[dict[str, str]]:
    with p.open(encoding="utf-8") as fh:
        return list(csv.DictReader(fh))


def _f(x: str | None) -> float | None:
    return None if x in (None, "", "NA") else float(x)


def _short(s: str) -> str:
    return s.split(".", 1)[1]


class Svg:
    def __init__(self, w: int, h: int, title: str, subtitle: str) -> None:
        self.w, self.h = w, h
        self.parts = [
            f"<svg xmlns='http://www.w3.org/2000/svg' width='{w}' height='{h}' viewBox='0 0 {w} {h}'>",
            f"<rect width='{w}' height='{h}' fill='white'/>",
            f"<text x='12' y='22' {FONT} font-size='15' font-weight='bold' fill='{TXT}'>{escape(title)}</text>",
            f"<text x='12' y='40' {FONT} font-size='11' fill='#555'>{escape(subtitle)}</text>",
        ]

    def text(self, x: float, y: float, s: str, size: int = 10, anchor: str = "start", rot: int = 0, color: str = TXT) -> None:
        tr = f" transform='rotate({rot} {x:.1f} {y:.1f})'" if rot else ""
        self.parts.append(f"<text x='{x:.1f}' y='{y:.1f}' {FONT} font-size='{size}' text-anchor='{anchor}' fill='{color}'{tr}>{escape(s)}</text>")

    def rect(self, x: float, y: float, w: float, h: float, color: str, title: str = "") -> None:
        t = f"<title>{escape(title)}</title>" if title else ""
        self.parts.append(f"<rect x='{x:.1f}' y='{y:.1f}' width='{max(0.0, w):.1f}' height='{max(0.0, h):.1f}' fill='{color}'>{t}</rect>")

    def line(self, x1: float, y1: float, x2: float, y2: float, color: str = GRID, width: float = 1, dash: str = "") -> None:
        d = f" stroke-dasharray='{dash}'" if dash else ""
        self.parts.append(f"<line x1='{x1:.1f}' y1='{y1:.1f}' x2='{x2:.1f}' y2='{y2:.1f}' stroke='{color}' stroke-width='{width}'{d}/>")

    def circle(self, x: float, y: float, r: float, color: str, title: str = "") -> None:
        t = f"<title>{escape(title)}</title>" if title else ""
        self.parts.append(f"<circle cx='{x:.1f}' cy='{y:.1f}' r='{r}' fill='{color}' fill-opacity='0.8'>{t}</circle>")

    def polyline(self, pts: list[tuple[float, float]], color: str) -> None:
        p = " ".join(f"{x:.1f},{y:.1f}" for x, y in pts)
        self.parts.append(f"<polyline points='{p}' fill='none' stroke='{color}' stroke-width='2'/>")

    def save(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("\n".join([*self.parts, "</svg>"]) + "\n", encoding="utf-8", newline="\n")


def legend(svg: Svg, x: float, y: float, items: list[tuple[str, str]]) -> None:
    for i, (lab, col) in enumerate(items):
        svg.rect(x, y + i * 15 - 9, 10, 10, col)
        svg.text(x + 15, y + i * 15, lab)


def grouped_hbars(path: Path, title: str, subtitle: str, labels: list[str], series: list[tuple[str, str, list[float | None]]],
                  xmax: float, xlabel: str, fmt: str = "{:.0%}") -> None:
    row_h = 6 + 7 * len(series)
    top, left, right = 70, 190, 40
    h = top + row_h * len(labels) + 50
    w = 820
    svg = Svg(w, h, title, subtitle)
    pw = w - left - right
    for k in range(5):
        x = left + pw * k / 4
        svg.line(x, top - 5, x, top + row_h * len(labels), GRID)
        svg.text(x, top + row_h * len(labels) + 14, fmt.format(xmax * k / 4), 9, "middle")
    svg.text(left + pw / 2, h - 12, xlabel, 10, "middle")
    for i, lab in enumerate(labels):
        y0 = top + i * row_h
        svg.text(left - 6, y0 + row_h / 2 + 3, lab, 9, "end")
        for j, (name, col, vals) in enumerate(series):
            v = vals[i]
            if v is None:
                svg.text(left + 2, y0 + 3 + j * 7 + 6, "n/a", 7, color="#888")
                continue
            svg.rect(left, y0 + 3 + j * 7, pw * min(v, xmax) / xmax, 6, col, f"{lab} {name}: {v:.4g}")
    legend(svg, w - 230, 56, [(n, c) for n, c, _ in series])
    svg.save(path)


def scatter(path: Path, title: str, subtitle: str, pts: list[tuple[str, float, float]], xl: str, yl: str, log: bool = True,
            diag: bool = True) -> None:
    w, h, left, top, pw, ph = 760, 620, 80, 60, 620, 480
    svg = Svg(w, h, title, subtitle)
    def tr(v: float) -> float:
        return math.log10(max(v, 1e-4)) if log else v
    xs = [tr(x) for _, x, _ in pts]
    ys = [tr(y) for _, _, y in pts]
    lo, hi = min(xs + ys), max(xs + ys)
    lo, hi = math.floor(lo), math.ceil(hi)
    def px(v: float) -> float:
        return left + pw * (tr(v) - lo) / (hi - lo)
    def py(v: float) -> float:
        return top + ph - ph * (tr(v) - lo) / (hi - lo)
    for k in range(lo, hi + 1):
        x = left + pw * (k - lo) / (hi - lo)
        y = top + ph - ph * (k - lo) / (hi - lo)
        svg.line(x, top, x, top + ph)
        svg.line(left, y, left + pw, y)
        lab = f"{10 ** k:g}" if log else str(k)
        svg.text(x, top + ph + 14, lab, 9, "middle")
        svg.text(left - 6, y + 3, lab, 9, "end")
    if diag:
        svg.line(left, top + ph, left + pw, top, "#999", 1, "4 3")
    for lab, x, y in pts:
        svg.circle(px(x), py(y), 3.5, C1, f"{lab}: x={x:.4g}, y={y:.4g}")
        svg.text(px(x) + 5, py(y) - 3, lab, 8)
    svg.text(left + pw / 2, h - 18, xl, 10, "middle")
    svg.text(18, top + ph / 2, yl, 10, "middle", -90)
    svg.save(path)


def heatmap(path: Path, title: str, subtitle: str, subjects: list[str], vals: dict[tuple[str, str], float | None]) -> None:
    n = len(subjects)
    cell, left, top = 14, 200, 210
    w, h = left + cell * n + 40, top + cell * n + 50
    svg = Svg(w, h, title, subtitle)
    for i, s in enumerate(subjects):
        svg.text(left - 4, top + i * cell + 10, _short(s), 8, "end")
        svg.text(left + i * cell + 9, top - 4, _short(s), 8, "start", -60)
        for j, t in enumerate(subjects):
            v = 1.0 if s == t else vals.get((s, t), vals.get((t, s)))
            if v is None:
                col = "#f2f2f2"
            else:
                a = max(0.0, min(1.0, v))
                r, g, b = int(255 - a * (255 - 42)), int(255 - a * (255 - 111)), int(255 - a * (255 - 151))
                col = f"#{r:02x}{g:02x}{b:02x}"
            svg.rect(left + j * cell, top + i * cell, cell - 1, cell - 1, col,
                     f"{_short(s)} x {_short(t)}: {'NA' if v is None else f'{v:.3f}'}")
    svg.text(left, h - 14, "cell shade = Jaccard similarity of prompt incidence (white 0, dark 1; grey = NA, undefined)", 9)
    svg.save(path)


def lines(path: Path, title: str, subtitle: str, xs: list[float], series: list[tuple[str, str, list[float]]], xl: str,
          yl: str, ymax: float) -> None:
    w, h, left, top, pw, ph = 760, 460, 70, 60, 520, 330
    svg = Svg(w, h, title, subtitle)
    for k in range(6):
        y = top + ph - ph * k / 5
        svg.line(left, y, left + pw, y)
        svg.text(left - 6, y + 3, f"{ymax * k / 5:.0f}", 9, "end")
    for i, x in enumerate(xs):
        px = left + pw * i / (len(xs) - 1)
        svg.line(px, top, px, top + ph)
        svg.text(px, top + ph + 14, f"{x:g}", 9, "middle")
    cols = [C1, C2, C3, "#8d6a9f", "#e09f3e", "#555"]
    for si, (_name, _, ys) in enumerate(series):
        pts = [(left + pw * i / (len(xs) - 1), top + ph - ph * y / ymax) for i, y in enumerate(ys)]
        svg.polyline(pts, cols[si % len(cols)])
        for x, y in pts:
            svg.circle(x, y, 2.5, cols[si % len(cols)])
    legend(svg, left + pw + 15, top + 10, [(n, cols[i % len(cols)]) for i, (n, _, _) in enumerate(series)])
    svg.text(left + pw / 2, h - 16, xl, 10, "middle")
    svg.text(18, top + ph / 2, yl, 10, "middle", -90)
    svg.save(path)


def stacked(path: Path, title: str, subtitle: str, groups: list[str], cats: list[tuple[str, str]],
            counts: list[dict[str, int]], notes: list[str]) -> None:
    w, h, left, top, pw = 820, 120 + 60 * len(groups), 150, 70, 520
    svg = Svg(w, h, title, subtitle)
    tot = 38
    for k in range(0, 39, 5):
        x = left + pw * k / tot
        svg.line(x, top - 5, x, top + 60 * len(groups) - 20)
        svg.text(x, top + 60 * len(groups) - 6, str(k), 9, "middle")
    for i, g in enumerate(groups):
        y = top + i * 60
        svg.text(left - 6, y + 18, g, 10, "end")
        x = left
        for cname, col in cats:
            n = counts[i].get(cname, 0)
            svg.rect(x, y, pw * n / tot, 28, col, f"{g} {cname}: {n}")
            if n:
                svg.text(x + pw * n / tot / 2, y + 18, str(n), 9, "middle", color="white")
            x += pw * n / tot
        svg.text(left, y + 42, notes[i], 9)
    legend(svg, left + pw + 15, top, list(cats))
    svg.text(left + pw / 2, h - 10, "number of taxonomy subjects (of 38) by shared-operational status", 10, "middle")
    svg.save(path)


def make_all(s: Path, out: Path) -> list[str]:
    cov = _rd(s / "subject_coverage.csv")
    ids = [r["subject_id"] for r in cov]
    lab = [_short(i) for i in ids]
    made = []

    def p(name: str) -> Path:
        made.append(name)
        return out / name

    grouped_hbars(p("fig01_subject_frequency_by_corpus.svg"), "Subject prompt prevalence by corpus",
                  "share of prompts carrying the subject; SLAM denominator 5,098 train-present prompts, STAPLE 5,000 bank prompts; n/a = not applicable",
                  lab, [("SLAM (es) prompts", C1, [_f(r["slam_prompt_prevalence"]) for r in cov]),
                        ("STAPLE (en) prompts", C2, [_f(r["staple_prompt_prevalence"]) if r["applicable_en"] == "true" else None for r in cov])],
                  1.0, "prompt prevalence")
    grouped_hbars(p("fig02_prompt_vs_event_prevalence.svg"), "SLAM prompt vs event-weighted prevalence",
                  "prompt denominator 5,098; event denominator 535,638 training events (a multilabel event counts for each of its subjects)",
                  lab, [("prompt prevalence", C1, [_f(r["slam_prompt_prevalence"]) for r in cov]),
                        ("event prevalence", C3, [_f(r["slam_event_prevalence"]) for r in cov])], 1.0, "prevalence")
    ex = {r["subject_id"]: r for r in _rd(s / "student_subject_exposure_summary.csv")}
    tp = {r["subject_id"]: r for r in _rd(s / "temporal_support.csv")}
    grouped_hbars(p("fig03_student_coverage_by_subject.svg"), "Training students exposed to each subject",
                  "denominator 1,815 training students; exposure = at least one training event carrying the subject (not correctness)",
                  lab, [(">= 1 exposure", C1, [_f(ex[i]["students_ge_1_exposures"]) for i in ids]),
                        (">= 5 exposures", C3, [_f(ex[i]["students_ge_5_exposures"]) for i in ids]),
                        (">= 3 active days", C2, [_f(tp[i]["students_ge_3_active_days"]) for i in ids])],
                  1815, "students", "{:.0f}")
    grouped_hbars(p("fig04_longitudinal_exposure_distribution.svg"), "Exposures per exposed student",
                  "median and 90th percentile of n[u,c] among students with n[u,c] >= 1 (exposure counts, not outcomes)",
                  lab, [("median", C1, [_f(ex[i]["exposed_q50"]) for i in ids]), ("90th percentile", C2, [_f(ex[i]["exposed_q90"]) for i in ids])],
                  max(_f(ex[i]["exposed_q90"]) or 0 for i in ids), "exposures per exposed student", "{:.0f}")
    cc = {r["subject_id"]: r for r in _rd(s / "exposure_concentration.csv")}
    grouped_hbars(p("fig05_exposure_concentration.svg"), "Exposure concentration",
                  "share of a subject's exposures from the top 10% (182) of the 1,815 training students, and N_eff / exposed students (concentration index, not a sample size)",
                  lab, [("top-10% share", C2, [_f(cc[i]["top10pct_students_share"]) for i in ids]),
                        ("N_eff / exposed students", C1, [_f(cc[i]["n_eff_over_exposed_students"]) for i in ids])], 1.0, "share")
    for lvl, fname in (("SLAM_prompt", "fig06a_cooccurrence_heatmap_slam.svg"), ("STAPLE_prompt", "fig06b_cooccurrence_heatmap_staple.svg")):
        rows = _rd(s / f"cooccurrence_{lvl}.csv")
        subs = sorted({r["subject_a"] for r in rows} | {r["subject_b"] for r in rows})
        heatmap(p(fname), f"Subject co-occurrence ({lvl.replace('_', ' ')})",
                f"Jaccard over {rows[0]['units']} prompts; applicable subjects only", subs,
                {(r["subject_a"], r["subject_b"]): _f(r["jaccard"]) for r in rows})
    xc = [r for r in _rd(s / "cross_corpus_compatibility.csv") if r["applicable_en"] == "true"]
    scatter(p("fig07_cross_corpus_support.svg"), "Cross-corpus prompt prevalence (33 subjects applicable in both)",
            "log scale; x = SLAM (es) prompt prevalence over 5,098; y = STAPLE (en) over 5,000; zero plotted at 1e-4; dashed = equal prevalence",
            [(_short(r["subject_id"]), _f(r["slam_prompt_prevalence"]) or 0.0, _f(r["staple_prompt_prevalence"]) or 0.0) for r in xc],
            "SLAM prompt prevalence", "STAPLE prompt prevalence")
    sens = _rd(s / "sensitivity_analysis.csv")
    smins = [25, 50, 100, 200]
    ser = []
    for e in (2, 5, 10):
        ys = [float(next(r for r in sens if int(r["min_students"]) == sm and int(r["min_exposures_per_student"]) == e
                         and int(r["min_active_days"]) == 3 and int(r["min_staple_exercises"]) == 25)["training_subjects_retained"])
              for sm in smins]
        ser.append((f"training, >= {e} exposures", "", ys))
    for x in (10, 50, 100):
        ys = [float(next(r for r in sens if int(r["min_students"]) == sm and int(r["min_exposures_per_student"]) == 5
                         and int(r["min_active_days"]) == 3 and int(r["min_staple_exercises"]) == x)["shared_subjects_retained"])
              for sm in smins]
        ser.append((f"shared, >= {x} STAPLE ex.", "", ys))
    lines(p("fig08_eligibility_sensitivity.svg"), "Eligibility sensitivity (exploratory probes, not rules)",
          "subjects retained vs minimum distinct students; active days >= 3; training curves use STAPLE >= 25, shared curves use >= 5 exposures",
          [float(x) for x in smins], ser, "minimum distinct training students", "subjects retained (of 38)", 40)
    sc = json.loads((s / "proposed_eligibility_scenarios.json").read_text(encoding="utf-8"))["scenarios"]
    names = list(sc)
    stacked(p("fig09_scenario_tradeoffs.svg"), "Scenario trade-offs (PROPOSED_NOT_FROZEN)",
            "shared-operational status per scenario; note = union SLAM event coverage of training candidates (denominator 535,638)",
            names, [("CANDIDATE_SHARED", C1), ("CANDIDATE_SLAM_ONLY", C3), ("BANK_ONLY", "#e09f3e"),
                    ("SEMANTIC_REVIEW_REQUIRED", C2), ("INSUFFICIENT_SUPPORT", "#888")],
            [sc[n]["counts"]["shared_operational"] for n in names],
            [f"training candidates {len(sc[n]['training_candidates'])}; event coverage {sc[n]['training_coverage']['event_coverage']:.1%}; "
             f"STAPLE coverage of shared {sc[n]['shared_coverage']['staple_exercise_coverage']:.1%}" for n in names])
    return made


def run(s: Path, out: Path) -> dict[str, Any]:
    return {"figures": make_all(s, out)}
