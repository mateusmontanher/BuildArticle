"""Analysis D: economics of the paid competitors, local compute of P/B2, and Pareto fronts.

Cost natures are never mixed:

* ``cost_observed_usd``: provider-reported charge of the call (OpenRouter ``usage.cost``); Jev
  reports none, so its observed cost is unknown (None), never zero.
* ``cost_estimated_usd``: tokens x frozen public rates of ``configs/fse/providers_v1.json``
  (input and output tokens only; reasoning tokens are assumed to be included in output tokens and
  cached tokens are not discounted). An estimate, never an invoice.
* Local models: CPU seconds per prediction from the local benchmark JSON (``MEASURED_LOCAL_CPU``),
  labelled LOCAL_COMPUTE_ESTIMATE; never converted to USD.

Totals follow ``stats.economics``: a total over a set containing an unknown cost is None, and the
number of unknown calls is reported beside it. Spend totals count each request key once
(a repeated, cached request is not charged twice). Latency statistics use
``economics.latency_summary`` over live calls with a measured latency.

Pareto fronts use ``stats.pareto``: performance = macro concordance at 100 elapsed days on the
common intersection. On a USD axis local models are placed at their API spend, 0 USD (no API call;
their local compute is excluded and reported on its own CPU-seconds front), so B2 appears on every
front. Loss fronts include probabilistic models only.
"""

from __future__ import annotations

import math
from collections import defaultdict
from collections.abc import Mapping, Sequence
from typing import Any, Final

from buildarticle.fse.analysis.inputs import (
    LOCAL_MODELS,
    PAID_MODELS,
    PROBABILISTIC_MODELS,
    LocalTiming,
    PaidCall,
)
from buildarticle.fse.stats import economics, pareto, reduced
from buildarticle.fse.stats.milestones import MilestoneSpec

OBSERVED: Final = "OBSERVED_PROVIDER_REPORTED"
ESTIMATED: Final = "ESTIMATED_TOKENS_X_FROZEN_RATES"
UNKNOWN: Final = "UNKNOWN"
LOCAL: Final = "LOCAL_COMPUTE_ESTIMATE"
NO_API: Final = "NO_API_CALL_LOCAL_COMPUTE_EXCLUDED"


def _total(values: Sequence[float | None]) -> tuple[float | None, int]:
    unknown = sum(1 for v in values if v is None)
    return (None if unknown else math.fsum(v for v in values if v is not None)), unknown


def _ratio(num: float | None, den: int) -> float | None:
    return None if num is None or not den else num / den


def _mean(values: Sequence[float]) -> float | None:
    return math.fsum(values) / len(values) if values else None


def call_rows(
    calls: Sequence[PaidCall],
    lesson_days: Mapping[tuple[str, int], int],
    rates: Mapping[str, Mapping[str, float]],
) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    seen: set[tuple[str, str]] = set()
    ordered = sorted(
        calls, key=lambda x: (x.model, x.trajectory_id, x.lesson_index, x.request_key or "")
    )
    for call in ordered:
        rate = rates[call.model]
        estimated: float | None = None
        if call.input_tokens is not None and (
            call.output_tokens is not None or rate["output_usd_per_mtok"] == 0.0
        ):
            estimated = (
                call.input_tokens * rate["input_usd_per_mtok"]
                + (call.output_tokens or 0) * rate["output_usd_per_mtok"]
            ) / 1_000_000
        duplicate = False
        if call.request_key:
            duplicate = (call.model, call.request_key) in seen
            seen.add((call.model, call.request_key))
        rows.append(
            {
                "model": call.model,
                "route": call.route,
                "trajectory": call.trajectory_id,
                "lesson_index": call.lesson_index,
                "elapsed_day": lesson_days.get((call.trajectory_id, call.lesson_index)),
                "request_key": call.request_key,
                "duplicate_request_key": duplicate,
                "input_tokens": call.input_tokens,
                "output_tokens": call.output_tokens,
                "reasoning_tokens": call.reasoning_tokens,
                "cache_tokens": call.cache_tokens,
                "cost_observed_usd": call.cost_usd,
                "cost_estimated_usd": estimated,
                "cost_nature": OBSERVED
                if call.cost_usd is not None
                else (ESTIMATED if estimated is not None else UNKNOWN),
                "from_cache": call.from_cache,
                "latency_s": call.latency_s,
                "http_status": call.http_status,
                "source": call.source,
            }
        )
    return rows


def _in(spec: MilestoneSpec, row: Mapping[str, Any]) -> bool:
    day = row["elapsed_day"]
    return day is not None and spec.contains(day)


def _block_stats(rows: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    est, est_unknown = _total([r["cost_estimated_usd"] for r in rows])
    obs, obs_unknown = _total([r["cost_observed_usd"] for r in rows])
    tokens_in = [r["input_tokens"] for r in rows if r["input_tokens"] is not None]
    tokens_out = [r["output_tokens"] for r in rows if r["output_tokens"] is not None]
    return {
        "calls": len(rows),
        "estimated_usd": est,
        "estimated_unknown_calls": est_unknown,
        "observed_usd": obs,
        "observed_unknown_calls": obs_unknown,
        "estimated_usd_per_call": _ratio(est, len(rows)),
        "observed_usd_per_call": _ratio(obs, len(rows)),
        "input_tokens_sum": sum(tokens_in),
        "input_tokens_mean": _mean([float(t) for t in tokens_in]),
        "output_tokens_sum": sum(tokens_out),
        "output_tokens_mean": _mean([float(t) for t in tokens_out]),
    }


def summaries(
    rows: Sequence[Mapping[str, Any]], effective_lessons: Mapping[str, int]
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]]]:
    """Per-model summary, per-milestone table and per-lesson context growth."""
    summary: list[dict[str, Any]] = []
    milestones_out: list[dict[str, Any]] = []
    growth: list[dict[str, Any]] = []
    cal_specs = [s for s in reduced.milestone_specs() if s.axis == "calendar_days"]
    for model in PAID_MODELS:
        own = [r for r in rows if r["model"] == model]
        unique = [r for r in own if not r["duplicate_request_key"]]
        stats = _block_stats(unique)
        live = [r["latency_s"] for r in unique if r["latency_s"] is not None]
        lat = economics.latency_summary(live)
        eff = effective_lessons.get(model, 0)
        row: dict[str, Any] = {
            "model": model,
            "calls_total": len(own),
            "calls_unique": len(unique),
            "duplicate_request_keys": len(own) - len(unique),
            "from_cache_true": sum(1 for r in own if r["from_cache"] is True),
            "from_cache_unknown": sum(1 for r in own if r["from_cache"] is None),
            "effective_lessons": eff,
            **stats,
            "observed_usd_per_effective_lesson": _ratio(stats["observed_usd"], eff),
            "estimated_usd_per_effective_lesson": _ratio(stats["estimated_usd"], eff),
            "observed_cost_nature": OBSERVED,
            "estimated_cost_nature": ESTIMATED,
            "reasoning_tokens_sum": sum(
                r["reasoning_tokens"] for r in unique if r["reasoning_tokens"] is not None
            ),
            "cache_tokens_sum": sum(
                r["cache_tokens"] for r in unique if r["cache_tokens"] is not None
            ),
            "latency_n": lat["n"],
            "latency_mean_s": lat["mean_s"],
            "latency_median_s": lat["median_s"],
            "latency_p95_s": lat["p95_s"],
            "latency_max_s": lat["max_s"],
            "throughput_calls_per_s": lat["throughput_calls_per_s"],
            "http_non_200": sum(
                1 for r in unique if r["http_status"] is not None and r["http_status"] != 200
            ),
        }
        for spec in cal_specs:
            block = _block_stats([r for r in unique if _in(spec, r)])
            milestones_out.append(
                {"model": model, "axis": spec.axis, "spec": spec.label, "kind": spec.kind, **block}
            )
            tag = (
                f"day_le_{spec.milestone}"
                if spec.block is None
                else f"day_{spec.block[0]}_{spec.block[1]}"
            )
            for key in ("estimated_usd", "observed_usd", "estimated_usd_per_call"):
                row[f"{key}__{tag}"] = block[key]
        summary.append(row)
        by_lesson: dict[int, list[Mapping[str, Any]]] = defaultdict(list)
        for r in unique:
            by_lesson[r["lesson_index"]].append(r)
        for k in sorted(by_lesson):
            b = _block_stats(by_lesson[k])
            growth.append(
                {
                    "model": model,
                    "lesson_index": k,
                    "calls": b["calls"],
                    "input_tokens_mean": b["input_tokens_mean"],
                    "output_tokens_mean": b["output_tokens_mean"],
                    "estimated_usd_per_call": b["estimated_usd_per_call"],
                    "observed_usd_per_call": b["observed_usd_per_call"],
                }
            )
    return summary, milestones_out, growth


SUMMARY_KEYS_FIXED: Final[tuple[str, ...]] = (
    "model",
    "calls_total",
    "calls_unique",
    "duplicate_request_keys",
    "from_cache_true",
    "from_cache_unknown",
    "effective_lessons",
    "calls",
    "estimated_usd",
    "estimated_unknown_calls",
    "observed_usd",
    "observed_unknown_calls",
    "estimated_usd_per_call",
    "observed_usd_per_call",
    "observed_usd_per_effective_lesson",
    "estimated_usd_per_effective_lesson",
    "observed_cost_nature",
    "estimated_cost_nature",
    "input_tokens_sum",
    "input_tokens_mean",
    "output_tokens_sum",
    "output_tokens_mean",
    "reasoning_tokens_sum",
    "cache_tokens_sum",
    "latency_n",
    "latency_mean_s",
    "latency_median_s",
    "latency_p95_s",
    "latency_max_s",
    "throughput_calls_per_s",
    "http_non_200",
)


def local_rows(
    benchmark: Mapping[str, Any] | None, timings: Sequence[LocalTiming]
) -> list[dict[str, Any]]:
    """Local compute of P/B0-B3: benchmark measurements and the in-run P timings of commits."""
    rows: list[dict[str, Any]] = []
    bench_models = (benchmark or {}).get("models", {})
    for model in LOCAL_MODELS:
        block = bench_models.get(model)
        row: dict[str, Any] = {
            "model": model,
            "source": "benchmark_json" if block else "none",
            "cost_nature": LOCAL if block else UNKNOWN,
            "cost_unit": "cpu_seconds" if block else None,
            "cost_usd": None,
            "cpu_seconds_per_prediction_median": None,
            "cpu_seconds_per_prediction_mean": None,
            "wall_seconds_per_prediction_median": None,
            "per_call_latency_median_s": None,
            "per_call_latency_p95_s": None,
            "throughput_predictions_per_s_median": None,
            "inrun_calls": None,
            "inrun_wall_median_s": None,
            "inrun_wall_p95_s": None,
            "inrun_cpu_median_s": None,
            "note": "no local benchmark for this model"
            if not block
            else str((benchmark or {}).get("scope", "")),
        }
        if block:
            row.update(
                {
                    "cpu_seconds_per_prediction_median": block["per_prediction_cpu_ms"]["median"]
                    / 1e3,
                    "cpu_seconds_per_prediction_mean": block["per_prediction_cpu_ms"]["mean"] / 1e3,
                    "wall_seconds_per_prediction_median": block["per_prediction_wall_ms"]["median"]
                    / 1e3,
                    "per_call_latency_median_s": block["per_call_latency_s"]["median_s"],
                    "per_call_latency_p95_s": block["per_call_latency_s"]["p95_s"],
                    "throughput_predictions_per_s_median": block[
                        "throughput_predictions_per_s_wall"
                    ]["median"],
                }
            )
        own = [t for t in timings if t.model == model]
        if own:
            wall = economics.latency_summary(
                [t.wall_ms / 1e3 for t in own if t.wall_ms is not None]
            )
            cpu = sorted(t.cpu_ms / 1e3 for t in own if t.cpu_ms is not None)
            row.update(
                {
                    "inrun_calls": len(own),
                    "inrun_wall_median_s": wall["median_s"],
                    "inrun_wall_p95_s": wall["p95_s"],
                    "inrun_cpu_median_s": economics.latency_summary(cpu)["median_s"]
                    if cpu
                    else None,
                }
            )
        rows.append(row)
    return rows


def _front_rows(
    name: str,
    points: Sequence[pareto.Point],
    front: Sequence[pareto.Point],
    dominated: Mapping[str, list[str]],
    natures: Mapping[str, str],
    y_metric: str,
    excluded: Mapping[str, str],
) -> list[dict[str, Any]]:
    on = {p.label for p in front}
    rows = [
        {
            "front": name,
            "model": p.label,
            "x": p.x,
            "x_unit": p.x_unit,
            "x_nature": natures.get(p.label),
            "y": p.y,
            "y_metric": y_metric,
            "on_front": p.label in on,
            "dominated_by": ";".join(dominated.get(p.label, [])),
            "excluded_reason": None,
        }
        for p in points
    ]
    rows += [
        {
            "front": name,
            "model": model,
            "x": None,
            "x_unit": None,
            "x_nature": None,
            "y": None,
            "y_metric": y_metric,
            "on_front": None,
            "dominated_by": None,
            "excluded_reason": reason,
        }
        for model, reason in sorted(excluded.items())
    ]
    return rows


def pareto_rows(
    performance: Mapping[str, float | None],
    probabilistic: Mapping[str, Mapping[str, Any]],
    summary: Sequence[Mapping[str, Any]],
    local: Sequence[Mapping[str, Any]],
) -> tuple[list[dict[str, Any]], dict[str, list[str]]]:
    """All Pareto fronts: rows for the table and the front membership per front."""
    by_model = {r["model"]: r for r in summary}
    local_by = {r["model"]: r for r in local}
    out: list[dict[str, Any]] = []
    fronts: dict[str, list[str]] = {}

    def add(
        name: str,
        xs: Mapping[str, tuple[float | None, str, str]],
        ys: Mapping[str, float | None],
        y_metric: str,
        kind: str,
    ) -> None:
        points: list[pareto.Point] = []
        natures: dict[str, str] = {}
        excluded: dict[str, str] = {}
        for model in sorted(set(xs) | set(ys)):
            x, unit, nature = xs.get(model, (None, "", ""))
            y = ys.get(model)
            if y is None:
                excluded[model] = f"{y_metric} unavailable on the common intersection"
            elif x is None:
                excluded[model] = f"x unavailable ({nature or 'no measurement'})"
            else:
                points.append(pareto.Point(label=model, x=float(x), y=float(y), x_unit=unit))
                natures[model] = nature
        if kind == "performance":
            front = pareto.performance_cost_front(points)
            dominated = pareto.dominated_by(points, x_sense="min", y_sense="max")
        else:
            front = pareto.loss_cost_front(points)
            dominated = pareto.dominated_by(points, x_sense="min", y_sense="min")
        fronts[name] = [p.label for p in front]
        out.extend(_front_rows(name, points, front, dominated, natures, y_metric, excluded))

    def api_usd(key: str) -> dict[str, tuple[float | None, str, str]]:
        xs: dict[str, tuple[float | None, str, str]] = {
            m: (0.0, "usd", NO_API) for m in LOCAL_MODELS
        }
        for m in PAID_MODELS:
            row = by_model.get(m)
            value = None if row is None else row.get(key)
            nature = OBSERVED if key.startswith("observed") else ESTIMATED
            xs[m] = (value, "usd", nature if value is not None else f"{nature} unknown")
        return xs

    perf = dict(performance)
    add(
        "concordance_vs_api_usd_estimated_per_inference",
        api_usd("estimated_usd_per_call"),
        perf,
        "macro_concordance_day100",
        "performance",
    )
    add(
        "concordance_vs_api_usd_observed_per_inference",
        api_usd("observed_usd_per_call"),
        perf,
        "macro_concordance_day100",
        "performance",
    )
    cpu = {
        m: (r["cpu_seconds_per_prediction_median"], "cpu_seconds", LOCAL)
        for m, r in local_by.items()
        if r["cpu_seconds_per_prediction_median"] is not None
    }
    add(
        "concordance_vs_local_cpu_seconds_per_prediction",
        cpu,
        {m: perf.get(m) for m in LOCAL_MODELS},
        "macro_concordance_day100",
        "performance",
    )
    latency: dict[str, tuple[float | None, str, str]] = {}
    for m in LOCAL_MODELS:
        r = local_by.get(m)
        value = None if r is None else r["per_call_latency_median_s"]
        latency[m] = (value, "seconds", "LOCAL_BENCHMARK_MEDIAN_WALL" if value is not None else "")
    for m in PAID_MODELS:
        r = by_model.get(m)
        value = None if r is None else r["latency_median_s"]
        latency[m] = (value, "seconds", "LIVE_HTTPS_MEDIAN_WALL" if value is not None else "")
    add("concordance_vs_median_latency_s", latency, perf, "macro_concordance_day100", "performance")
    est = api_usd("estimated_usd_per_call")
    for loss in ("log_loss", "brier"):
        entries = {
            m: {
                "status": "EVALUABLE" if m in probabilistic else "NOT_APPLICABLE",
                "log_loss": probabilistic.get(m, {}).get("log_loss"),
                "brier": probabilistic.get(m, {}).get("brier"),
                "cost": est.get(m, (None, "", ""))[0],
                "cost_unit": "usd",
            }
            for m in sorted(set(probabilistic) | set(perf))
            if m in probabilistic and est.get(m, (None,))[0] is not None
        }
        pts, _ = pareto.probabilistic_points(entries, loss_key=loss, cost_key="cost")  # type: ignore[arg-type]
        excluded = {
            m: (
                "not a probabilistic model (no log loss / Brier)"
                if m not in PROBABILISTIC_MODELS
                else "no probabilistic metrics or cost"
            )
            for m in sorted(set(perf) | set(probabilistic))
            if m not in entries
        }
        front = pareto.loss_cost_front(pts)
        dominated = pareto.dominated_by(pts, x_sense="min", y_sense="min")
        name = f"{loss}_vs_api_usd_estimated_per_inference"
        fronts[name] = [p.label for p in front]
        natures = {p.label: est[p.label][2] for p in pts}
        out.extend(_front_rows(name, pts, front, dominated, natures, loss, excluded))
    return out, fronts
