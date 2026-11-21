"""Bias audit of the exercise target ``Y_exercise = max(token_error_labels)`` (spec 11.2).

Pure functions over the per-track statistics JSON of ``slam-parse`` (``stats/{track}.json``).
The target definition is NOT changed here. The report separates:

1. descriptive rates with Wilson 95 percent intervals, per track, partition, length band, exact
   length and format;
2. the *mechanical* expectation: if every token errs independently with one constant rate
   ``p`` (fitted per track on TRAIN tokens only), an exercise of ``n`` tokens has
   ``Y = 1`` with probability ``1 - (1 - p)^n``. Token errors inside an exercise are NOT
   independent in practice, so the comparison is a diagnostic, not a model of the learner;
3. a within-item / format-stratified view;
4. a clearly labelled TRAIN-only sensitivity table of alternative targets. No alternative is
   adopted and nothing is computed on the official test partition for it.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from typing import Any

from buildarticle.data.slam.policy import PARTITION_ORDER
from buildarticle.data.slam.stats import (
    EX,
    FIRST_ERR,
    TOKEN_ERRORS,
    Y1,
    YMISS,
    band_index,
    band_labels,
    wilson_interval,
)

NA = "n/a"


def pct(x: float | None, digits: int = 1) -> str:
    return NA if x is None or math.isnan(x) else f"{100 * x:.{digits}f}%"


def pp(x: float | None, digits: int = 1) -> str:
    return NA if x is None or math.isnan(x) else f"{100 * x:+.{digits}f} pp"


def rate_ci(successes: int, n: int) -> str:
    if n <= 0:
        return NA
    lo, hi = wilson_interval(successes, n)
    return f"{pct(successes / n)} [{pct(lo)}, {pct(hi)}]"


def table(headers: Sequence[str], rows: Sequence[Sequence[object]]) -> str:
    lines = ["| " + " | ".join(headers) + " |", "| " + " | ".join("---" for _ in headers) + " |"]
    lines.extend("| " + " | ".join(str(c) for c in row) + " |" for row in rows)
    return "\n".join(lines)


def reference_partition(stats: dict[str, Any]) -> str:
    """TRAIN when the track has it; otherwise the earliest present partition (es_en: dev)."""
    present = [p for p in PARTITION_ORDER if p in stats["partitions"]]
    return "train" if "train" in present else present[0]


def token_rate(partition_stats: dict[str, Any]) -> float | None:
    labels = partition_stats["token_labels"]
    known = labels.get("0", 0) + labels.get("1", 0)
    return labels.get("1", 0) / known if known else None


def expected_y(n: int, p: float) -> float:
    """Probability that at least one of ``n`` independent tokens errs at constant rate ``p``."""
    return 1.0 - (1.0 - p) ** n


def expected_multi_given_any(n: int, p: float) -> float | None:
    """Binomial ``P(k >= 2 | k >= 1)`` for ``n`` tokens at rate ``p``."""
    any_error = expected_y(n, p)
    if any_error <= 0:
        return None
    return max(0.0, 1.0 - (n * p * (1.0 - p) ** (n - 1)) / any_error)


def _rows_by_n(ps: dict[str, Any]) -> dict[int, list[int]]:
    return {int(n): v for n, v in ps["by_n"].items()}


def band_table(ps: dict[str, Any], bounds: Sequence[int], p: float) -> list[list[Any]]:
    """Per band: exercises, labelled, Y=1, observed, expected under ``p`` (length mix kept)."""
    labels = band_labels(bounds)
    acc = [[0] * 5 for _ in labels]  # ex, labelled, y1, tok_err, tokens
    exp_sums = [0.0] * len(labels)
    for n, row in _rows_by_n(ps).items():
        b = band_index(n, bounds)
        if b is None:
            continue
        labelled = row[EX] - row[YMISS]
        acc[b][0] += row[EX]
        acc[b][1] += labelled
        acc[b][2] += row[Y1]
        acc[b][3] += row[TOKEN_ERRORS]
        acc[b][4] += row[EX] * n
        exp_sums[b] += labelled * expected_y(n, p)
    out: list[list[Any]] = []
    for label, (ex, labelled, y1, tok_err, tokens), exp_sum in zip(
        labels, acc, exp_sums, strict=True
    ):
        observed = y1 / labelled if labelled else None
        expected = exp_sum / labelled if labelled else None
        out.append(
            [
                label,
                ex,
                labelled,
                y1,
                observed,
                expected,
                None if observed is None or expected is None else observed - expected,
                tok_err / tokens if tokens else None,
            ]
        )
    return out


def render_band_rows(rows: list[list[Any]]) -> list[list[str]]:
    rendered = []
    for label, ex, labelled, y1, _observed, expected, diff, tok in rows:
        rendered.append(
            [
                label,
                f"{ex:,}",
                f"{labelled:,}",
                rate_ci(y1, labelled),
                pct(expected),
                pp(diff),
                pct(tok),
            ]
        )
    return rendered


def _overview(all_stats: dict[str, dict[str, Any]]) -> str:
    rows = []
    for track, stats in sorted(all_stats.items()):
        for part in PARTITION_ORDER:
            ps = stats["partitions"].get(part)
            if ps is None:
                continue
            labelled = ps["exercises"] - ps["y"].get("missing", 0)
            known = ps["token_labels"].get("0", 0) + ps["token_labels"].get("1", 0)
            rows.append(
                [
                    track,
                    part,
                    f"{ps['exercises']:,}",
                    f"{ps['tokens']:,}",
                    rate_ci(ps["y"].get("1", 0), labelled),
                    ps["y"].get("missing", 0),
                    rate_ci(ps["token_labels"].get("1", 0), known),
                    ps["token_labels"].get("?", 0),
                ]
            )
    return table(
        [
            "track",
            "partition",
            "exercises",
            "tokens",
            "Y=1 rate [95% CI]",
            "Y missing",
            "token error rate [95% CI]",
            "tokens without label",
        ],
        rows,
    )


def _exact_length_table(ps: dict[str, Any], p: float) -> str:
    rows = []
    k_hist = {int(n): {int(k): c for k, c in h.items()} for n, h in ps["k_hist"].items()}
    for n, row in sorted(_rows_by_n(ps).items()):
        labelled = row[EX] - row[YMISS]
        hist = k_hist.get(n, {})
        any_err = sum(c for k, c in hist.items() if k >= 1)
        multi = sum(c for k, c in hist.items() if k >= 2)
        exp_multi = expected_multi_given_any(n, p)
        tokens_known = n * labelled
        rows.append(
            [
                n,
                f"{row[EX]:,}",
                rate_ci(row[Y1], labelled),
                pct(expected_y(n, p)),
                pp(row[Y1] / labelled - expected_y(n, p) if labelled else None),
                pct(row[TOKEN_ERRORS] / tokens_known if tokens_known else None),
                pct(multi / any_err if any_err else None),
                pct(exp_multi),
            ]
        )
    return table(
        [
            "tokens",
            "exercises",
            "observed Y=1 [95% CI]",
            "expected (constant p)",
            "observed - expected",
            "token error rate",
            "P(2+ errors | 1+) observed",
            "P(2+ errors | 1+) independent",
        ],
        rows,
    )


def _format_table(ps: dict[str, Any], bounds: Sequence[int]) -> str:
    labels = band_labels(bounds)
    rows = []
    for fmt, by_n in sorted(ps["by_format_n"].items()):
        acc = [[0, 0] for _ in labels]
        for n_text, (ex, y1, ymiss) in by_n.items():
            b = band_index(int(n_text), bounds)
            if b is not None:
                acc[b][0] += ex - ymiss
                acc[b][1] += y1
        rows.append([fmt, *(f"{rate_ci(a[1], a[0])} (n={a[0]:,})" for a in acc)])
    return table(["format", *(f"{label} tokens" for label in labels)], rows)


def _item_level_table(stats: dict[str, Any], part: str, bounds: Sequence[int]) -> str:
    level = stats["item_level"].get(part)
    if not level:
        return "No item-level data."
    rows = []
    ps = stats["partitions"][part]
    pooled_by_band = {b[0]: b for b in band_table(ps, bounds, 0.0)}
    for label in band_labels(bounds):
        row = level[label]
        pooled = pooled_by_band[label]
        rows.append(
            [
                label,
                pct(pooled[4]),
                f"{row['items_with_min_support']:,}",
                pct(row["mean_item_rate"]),
                pct(row["median_item_rate"]),
            ]
        )
    return table(
        [
            "tokens",
            "exercise-level Y=1 (practice-weighted)",
            f"items with >= {stats['item_level_min_exercises']} labelled exercises",
            "mean of item Y=1 rates (each item counts once)",
            "median item Y=1 rate",
        ],
        rows,
    )


def _sensitivity_table(ps: dict[str, Any], bounds: Sequence[int]) -> str:
    labels = band_labels(bounds)
    acc = [[0] * 4 for _ in labels]  # labelled, y1, first-token error, 2+ errors
    fractions = [0.0] * len(labels)
    k_hist = {int(n): {int(k): c for k, c in h.items()} for n, h in ps["k_hist"].items()}
    for n, row in _rows_by_n(ps).items():
        b = band_index(n, bounds)
        if b is None:
            continue
        labelled = row[EX] - row[YMISS]
        acc[b][0] += labelled
        acc[b][1] += row[Y1]
        acc[b][2] += row[FIRST_ERR]
        hist = k_hist.get(n, {})
        acc[b][3] += sum(c for k, c in hist.items() if k >= 2)
        fractions[b] += sum(c * k / n for k, c in hist.items())
    rows = []
    for label, (labelled, y1, first, multi), frac in zip(labels, acc, fractions, strict=True):
        rows.append(
            [
                label,
                f"{labelled:,}",
                pct(y1 / labelled if labelled else None),
                pct(first / labelled if labelled else None),
                pct(multi / labelled if labelled else None),
                pct(frac / labelled if labelled else None),
            ]
        )
    return table(
        [
            "tokens",
            "labelled exercises",
            "official: any token error",
            "alt: first token errs",
            "alt: 2+ token errors",
            "alt: mean token-error fraction",
        ],
        rows,
    )


def _verdict(rows: list[list[Any]], labels: Sequence[str]) -> str:
    """Factual one-paragraph reading of observed against expected per band (no causal claim)."""
    usable = [r for r in rows if r[4] is not None and r[5] is not None]
    if len(usable) < 2:
        return "Too few bands to compare."
    observed_span = usable[-1][4] - usable[0][4]
    expected_span = usable[-1][5] - usable[0][5]
    parts = ", ".join(f"{r[0]}: {pp(r[6])}" for r in usable)
    token_rates = ", ".join(f"{r[0]}: {pct(r[7])}" for r in usable)
    relation = "exceeds or equals" if observed_span >= expected_span else "is smaller than"
    return (
        f"Observed minus expected per band: {parts}. The observed rise from the shortest to the "
        f"longest band is {pp(observed_span)}; the rise implied by the constant-rate "
        f"expectation is {pp(expected_span)}; the observed rise {relation} the expected one. "
        f"The token error rate itself differs by band ({token_rates}); a constant rate would "
        "make it equal."
    )


def render_bias_report(all_stats: dict[str, dict[str, Any]], bounds: Sequence[int]) -> str:
    labels = band_labels(bounds)
    out: list[str] = []
    out.append("# SLAM label bias audit (milestone M1, spec 11.2)\n")
    out.append(
        "Generated by `uv run python -m buildarticle.data slam-report` from the streamed "
        "statistics of `slam-parse`; no timestamp, so a rerun on unchanged data is "
        "byte-identical. The target is `Y_exercise = max(token_error_labels)` "
        "(1 = at least one token error, 0 = correct) and it is **not changed** here "
        "(`needs_empirical_validation.exercise_target`, status `proposed_not_measured`). "
        f"Length bands (config): {', '.join(labels)} tokens. Intervals are Wilson 95 percent "
        "intervals and treat exercises as independent, which they are not (the same learners "
        "and sentences repeat), so they are optimistic.\n"
    )
    incomplete = sorted(t for t, s in all_stats.items() if not s["history_complete"])
    if incomplete:
        out.append(
            f"> **Incomplete track(s): {', '.join(incomplete)}.** The train file of these tracks "
            "is absent from the source folder (`data/reports/source-audit.md` section 8); "
            "partitions shown are the ones present and their histories start mid-course. "
            "For these tracks the constant per-token rate `p` is fitted on the earliest "
            "present partition (dev), clearly marked below.\n"
        )
    out.append("## 1. Overview\n")
    out.append(_overview(all_stats))
    out.append("\n")
    out.append("## 2. Length bands against the mechanical expectation\n")
    out.append(
        "`expected` = `1 - (1 - p)^n` averaged over the observed length mix of the row, with `p` "
        "the token error rate of the track's reference partition (TRAIN tokens only; the "
        "official dev and test partitions are only compared against it, never used to fit). "
        "`observed - expected` > 0 means more exercises with an error than a constant "
        "independent token rate would produce.\n"
    )
    for track, stats in sorted(all_stats.items()):
        ref = reference_partition(stats)
        p = token_rate(stats["partitions"][ref]) or 0.0
        flag = "" if ref == "train" else " (**no train file: fitted on dev**)"
        out.append(f"### {track}: p = {pct(p, 2)} fitted on `{ref}` tokens{flag}\n")
        for part in PARTITION_ORDER:
            ps = stats["partitions"].get(part)
            if ps is None:
                continue
            rows = band_table(ps, bounds, p)
            out.append(f"**{track} / {part}**\n")
            out.append(
                table(
                    [
                        "tokens",
                        "exercises",
                        "labelled",
                        "observed Y=1 [95% CI]",
                        "expected (constant p)",
                        "observed - expected",
                        "token error rate in band",
                    ],
                    render_band_rows(rows),
                )
            )
            out.append("\n" + _verdict(rows, labels) + "\n")
    out.append("## 3. Exact length (reference partition of each track)\n")
    out.append(
        "Columns `P(2+ errors | 1+)` compare the share of erroneous exercises with two or more "
        "wrong tokens with its value under independence at the fitted `p`: a larger observed "
        "share means token errors cluster inside an exercise, so `Y` is lower than the "
        "independent expectation predicts and the mechanical comparison above is only "
        "indicative.\n"
    )
    for track, stats in sorted(all_stats.items()):
        ref = reference_partition(stats)
        p = token_rate(stats["partitions"][ref]) or 0.0
        out.append(f"### {track} / {ref}\n")
        out.append(_exact_length_table(stats["partitions"][ref], p))
        out.append("\n")
    out.append("## 4. Within-item and format-stratified views\n")
    out.append(
        "Item = format plus token sequence (`item_key`). Length is a property of the item, so "
        "the length effect cannot be separated *within* an item; two honest controls are "
        "reported: the rate by length band **inside each exercise format** (formats differ in "
        "task and in the length mix), and the **item-level** view in which every item counts "
        "once (a few frequently practised short sentences cannot dominate it). Neither removes "
        "the confounding of length with sentence difficulty, learner level and lesson stage.\n"
    )
    for track, stats in sorted(all_stats.items()):
        ref = reference_partition(stats)
        out.append(f"### {track} / {ref}: by format\n")
        out.append(_format_table(stats["partitions"][ref], bounds))
        out.append("\n")
        out.append(f"### {track} / {ref}: item level\n")
        out.append(_item_level_table(stats, ref, bounds))
        out.append("\n")
    out.append("## 5. Sensitivity of alternative target definitions (validation use only)\n")
    out.append(
        "**Labelled sensitivity analysis. Computed on the TRAIN partition only (for `es_en`, "
        "which has no train file, on dev and marked). No alternative is adopted; the official "
        "target stays `max(token_error_labels)`. Nothing here is computed on the official test "
        "partition (spec 11.2: alternatives are tested on validation only).**\n"
    )
    for track, stats in sorted(all_stats.items()):
        ref = reference_partition(stats)
        suffix = "" if ref == "train" else " (dev: no train file)"
        out.append(f"### {track} / {ref}{suffix}\n")
        out.append(_sensitivity_table(stats["partitions"][ref], bounds))
        out.append("\n")
    out.append("## 6. How this report was produced\n")
    out.append(
        "```\nuv run python -m buildarticle.data slam-parse\n"
        "uv run python -m buildarticle.data slam-report\n```\n"
    )
    return "\n".join(out).rstrip() + "\n"
