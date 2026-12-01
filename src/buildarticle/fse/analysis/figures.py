"""Analysis E: data-backed figures. Every figure is written with the exact plotted rows as CSV.

Backend: matplotlib (PNG, Agg, PNG ``Software`` metadata removed so re-runs are byte-identical)
when it is importable; otherwise the dependency-free SVG renderer of
``buildarticle.longitudinal.figures``. The backend used is recorded in ``results.json``. A figure
without any finite data point is not drawn: a ``.note.txt`` states why.
"""

from __future__ import annotations

import io
import math
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any, Final

from buildarticle.fse.analysis.io import OutputWriter, csv_text

PLOT_FIELDS: Final[tuple[str, ...]] = ("figure", "series", "x", "x_label", "y")


@dataclass
class Plot:
    number: int
    slug: str
    title: str
    kind: str  # line | bar | scatter
    x_label: str
    y_label: str
    series: list[tuple[str, list[tuple[float, float | None]]]] = field(default_factory=list)
    categories: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    ref_y: float | None = None
    diagonal: bool = False

    @property
    def name(self) -> str:
        return f"fig{self.number:02d}_{self.slug}"

    def has_data(self) -> bool:
        return any(y is not None and math.isfinite(y) for _, pts in self.series for _, y in pts)

    def rows(self) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        for name, pts in self.series:
            for x, y in pts:
                label = self.categories[int(x)] if self.kind == "bar" and self.categories else None
                out.append({"figure": self.name, "series": name, "x": x, "x_label": label, "y": y})
        return out


def backend(requested: str) -> str:
    if requested in ("png", "svg"):
        if requested == "png":
            import matplotlib  # noqa: F401  (fail loudly when PNG is demanded but unavailable)
        return requested
    try:
        import matplotlib  # noqa: F401
    except ImportError:
        return "svg"
    return "png"


def _svg(plot: Plot) -> bytes:
    from buildarticle.longitudinal import figures as lf

    series = []
    for i, (name, pts) in enumerate(plot.series):
        series.append(
            lf.Series(
                name=name,
                points=list(pts),
                slot=i % 3,
                dash=lf.DASHES[(i // 3) % len(lf.DASHES)],
                markers=True,
                line=plot.kind == "line",
                shape="square" if (i // 3) % 2 else "circle",
            )
        )
    panel = lf.Panel(
        title=plot.title,
        x_label=plot.x_label,
        y_label=plot.y_label,
        kind=plot.kind,
        series=series,
        categories=list(plot.categories),
        notes=list(plot.notes),
        ref_y=plot.ref_y,
        diagonal=plot.diagonal,
    )
    fig = lf.Figure(number=plot.number, slug=plot.slug, title=plot.title, panels=[panel])
    return lf.render_svg(fig).encode("utf-8")


def _png(plot: Plot) -> bytes:  # pragma: no cover - exercised only where matplotlib exists
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    fig, ax = plt.subplots(figsize=(9, 5), dpi=100)
    markers = ("o", "s", "^", "D", "v", "P", "X", "*")
    if plot.kind == "bar":
        n = max(len(plot.series), 1)
        width = 0.8 / n
        for i, (name, pts) in enumerate(plot.series):
            xs = [x - 0.4 + width * (i + 0.5) for x, y in pts if y is not None]
            ys = [y for _, y in pts if y is not None]
            ax.bar(xs, ys, width=width, label=name)
        ax.set_xticks(range(len(plot.categories)))
        ax.set_xticklabels(plot.categories, rotation=30, ha="right")
    else:
        for i, (name, pts) in enumerate(plot.series):
            xs = [x for x, y in pts if y is not None]
            ys = [y for _, y in pts if y is not None]
            if plot.kind == "line":
                ax.plot(xs, ys, marker=markers[i % len(markers)], markersize=3, label=name)
            else:
                ax.scatter(xs, ys, marker=markers[i % len(markers)], label=name)
                for x, y in zip(xs, ys, strict=True):
                    ax.annotate(name, (x, y), fontsize=7, xytext=(3, 3), textcoords="offset points")
    if plot.ref_y is not None:
        ax.axhline(plot.ref_y, color="grey", linestyle="--", linewidth=1)
    if plot.diagonal:
        ax.plot([0, 1], [0, 1], color="grey", linestyle="--", linewidth=1)
    ax.set_title(plot.title, fontsize=11)
    ax.set_xlabel(plot.x_label)
    ax.set_ylabel(plot.y_label)
    ax.grid(True, alpha=0.3)
    ax.legend(fontsize=8, loc="best")
    if plot.notes:
        fig.text(0.01, 0.01, " | ".join(plot.notes), fontsize=7)
    fig.tight_layout()
    buf = io.BytesIO()
    fig.savefig(buf, format="png", metadata={"Software": None})
    plt.close(fig)
    return buf.getvalue()


def write_plots(plots: Sequence[Plot], writer: OutputWriter, fmt: str) -> list[dict[str, Any]]:
    """Render every plot; returns one status entry per figure."""
    status: list[dict[str, Any]] = []
    for plot in plots:
        base = f"figures/{plot.name}"
        if not plot.has_data():
            reason = "; ".join(plot.notes) or "no finite data point for this figure"
            writer.text(f"{base}.note.txt", f"{plot.title}\nNOT DRAWN: {reason}\n")
            status.append(
                {"figure": plot.name, "status": "NOT_DRAWN", "reason": reason, "files": []}
            )
            continue
        writer.text(f"{base}.csv", csv_text(PLOT_FIELDS, plot.rows()))
        data = _png(plot) if fmt == "png" else _svg(plot)
        writer.bytes(f"{base}.{fmt}", data)
        status.append(
            {
                "figure": plot.name,
                "status": "DRAWN",
                "reason": None,
                "files": [f"{base}.{fmt}", f"{base}.csv"],
                "notes": list(plot.notes),
            }
        )
    return status
