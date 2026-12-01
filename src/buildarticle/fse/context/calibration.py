"""Calibration of billed prompt tokens against serialized history bytes from LP2 (FSE0-B2, B2.4).

Source: the raw LP2 records under ``runs/longitudinal-pilot-v2``. The module only reads them;
no file
larger than 50 MB is opened, and nothing is written there. Two routes are calibrated:

- ``openrouter_deepseek``: every OK DeepSeek call in ``lp2/raw/LLM/attempts.jsonl``. Each attempt
  names its exact request body (``requests/<request_sha256>.json``, verified by hash) and carries
  ``usage.prompt_tokens``. The history is the ``lp-history-calendar-v2`` JSON in the user message.
- ``typesafe_jev``: the OK predictions of the main run. Each prediction is joined to its request
  body by the student alias and the lesson index (the candidate with the full history is chosen
  when several requests share the key) and to its response by ``raw_response_sha256``. The response
  ``usage.input_tokens`` must equal the prediction usage. The history is ``state.history``.

Byte measure: UTF-8 length of the history JSON only (instructions and glossary are not counted).
Ratio: billed prompt tokens divided by history bytes. The projection bounds are the affine slope
(low), the pooled ratio (central) and the 95th percentile of the per-call ratio (high), bracketed
in sorted order. The calibration covers LP2 histories of at most 49 lessons and 392 events, so
projections beyond that range are extrapolations.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import random
import statistics
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any, Final

from buildarticle.fse.contracts import canonical_json, derive_seed, sha256_of_json
from buildarticle.fse.ledger.authorization import REPO_ROOT
from buildarticle.longitudinal.contracts import student_alias

CALIBRATION_VERSION: Final[str] = "fse-context-calibration-v1"
MAX_READ_BYTES: Final[int] = 50 * 1024 * 1024
DEFAULT_LP2_ROOT: Final[Path] = REPO_ROOT / "runs" / "longitudinal-pilot-v2"
DEFAULT_OUTPUT: Final[Path] = REPO_ROOT / "runs" / "fse-v1" / "context" / "calibration_lp2.json"
HISTORY_FORMAT: Final[str] = "lp-history-calendar-v2"
HISTORY_MARKER: Final[str] = '{"format":"lp-history-calendar-v2"'
BOOTSTRAP_RESAMPLES: Final[int] = 2000
# LP-R report, docs/longitudinal/lpr/final_report_v2_ptbr.md section E (approximate, as reported).
LP_R_REPORTED_LESSON50_TOKENS: Final[Mapping[str, float]] = {
    "typesafe_jev": 26300.0,
    "openrouter_deepseek": 13700.0,
}


class CalibrationError(RuntimeError):
    """The LP2 records do not satisfy a calibration precondition."""


def _read_bytes(path: Path) -> bytes:
    if path.stat().st_size > MAX_READ_BYTES:
        raise CalibrationError(f"{path.name} is larger than 50 MB; sample it instead")
    return path.read_bytes()


def _read_jsonl(path: Path) -> list[Any]:
    text = _read_bytes(path).decode("utf-8")
    return [json.loads(line) for line in text.splitlines() if line.strip()]


def _balanced_object(text: str, start: int) -> str:
    """The JSON object that starts at ``text[start]``, honouring string literals and escapes."""
    depth = 0
    in_string = False
    escape = False
    for index in range(start, len(text)):
        char = text[index]
        if in_string:
            if escape:
                escape = False
            elif char == "\\":
                escape = True
            elif char == '"':
                in_string = False
            continue
        if char == '"':
            in_string = True
        elif char == "{":
            depth += 1
        elif char == "}":
            depth -= 1
            if depth == 0:
                return text[start : index + 1]
    raise CalibrationError("unbalanced JSON object in a DeepSeek request body")


def _history_stats(history: Mapping[str, Any]) -> dict[str, Any]:
    lessons = history.get("lessons", [])
    durations = [
        float(event["duration_seconds"]) for lesson in lessons for event in lesson.get("events", [])
    ]
    return {
        "lessons": len(lessons),
        "events": len(durations),
        "duration_sum_s": sum(durations),
    }


def _deepseek_pairs(root: Path) -> tuple[list[dict[str, Any]], dict[str, int]]:
    raw = root / "lp2" / "raw" / "LLM"
    attempts = _read_jsonl(raw / "attempts.jsonl")
    counts = {"attempts_read": len(attempts), "not_ok_excluded": 0}
    pairs: list[dict[str, Any]] = []
    for attempt in attempts:
        if attempt.get("outcome") != "OK":
            counts["not_ok_excluded"] += 1
            continue
        body = _read_bytes(raw / "requests" / f"{attempt['request_sha256']}.json")
        if hashlib.sha256(body).hexdigest() != attempt["request_sha256"]:
            raise CalibrationError("a DeepSeek request body does not hash to its attempt record")
        content = json.loads(body.decode("utf-8"))["messages"][-1]["content"]
        start = content.find(HISTORY_MARKER)
        if start < 0:
            raise CalibrationError("history marker missing from a DeepSeek request body")
        history_text = _balanced_object(content, start)
        history = json.loads(history_text)
        if history.get("format") != HISTORY_FORMAT:
            raise CalibrationError("unexpected history format in a DeepSeek request body")
        usage = attempt["usage"]
        pairs.append(
            {
                "source": f"deepseek:{attempt['request_sha256'][:12]}",
                "trajectory": attempt["trajectory_id"],
                "day": int(attempt["day"]),
                "history_bytes": len(history_text.encode("utf-8")),
                "body_bytes": len(body),
                "prompt_tokens": int(usage["prompt_tokens"]),
                "cached_tokens": None
                if usage.get("cached_tokens") is None
                else int(usage["cached_tokens"]),
                "history_lessons": len(history["lessons"]),
                "history_events": sum(len(lesson["events"]) for lesson in history["lessons"]),
            }
        )
    return pairs, counts


def _jev_pairs(root: Path) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    jev = root / "lp2" / "raw" / "JEV"
    predictions: list[dict[str, Any]] = []
    subject_ids: set[str] = set()
    for path in sorted((root / "lp2" / "predictions" / "JEV").glob("*.jsonl")):
        for row in _read_jsonl(path):
            predictions.append(row["record"])
            subject_ids.update(row["record"].get("eligible_subject_ids", []))
    bodies: dict[str, dict[str, Any]] = {}
    index: dict[tuple[str, int], list[str]] = {}
    duration_sum = 0.0
    duration_n = 0
    for path in sorted((jev / "requests").glob("*.json")):
        raw_text = _read_bytes(path).decode("utf-8")
        request_body = json.loads(raw_text)
        history = request_body["state"]["history"]
        history_text = canonical_json(history)
        if history_text not in raw_text:
            raise CalibrationError("a JEV history is not stored verbatim in its request body")
        stats = _history_stats(history)
        duration_sum += stats["duration_sum_s"]
        duration_n += stats["events"]
        bodies[path.stem] = {
            "history_bytes": len(history_text.encode("utf-8")),
            "body_bytes": len(raw_text.encode("utf-8")),
            "lessons": stats["lessons"],
            "events": stats["events"],
            "questions": len(request_body["questions"]),
        }
        key = (str(history["student"]), int(history["prediction_lesson_index"]))
        index.setdefault(key, []).append(path.stem)
    responses = {
        path.stem: json.loads(_read_bytes(path).decode("utf-8"))
        for path in (jev / "responses").glob("*.json")
    }
    counts = {
        "predictions_read": len(predictions),
        "not_ok_excluded": 0,
        "no_unique_request": 0,
        "no_response": 0,
        "usage_mismatch": 0,
    }
    pairs: list[dict[str, Any]] = []
    for record in predictions:
        if record.get("status") != "OK":
            counts["not_ok_excluded"] += 1
            continue
        lesson = int(record["day"])
        key = (student_alias(str(record["trajectory_id"])), lesson)
        candidates = [stem for stem in index.get(key, []) if bodies[stem]["lessons"] == lesson - 1]
        if len(candidates) != 1:
            counts["no_unique_request"] += 1
            continue
        shas = record.get("raw_response_sha256") or []
        response = responses.get(shas[0]) if shas else None
        if response is None:
            counts["no_response"] += 1
            continue
        tokens = int(record["usage"]["input_tokens"])
        if int(response["usage"]["input_tokens"]) != tokens:
            counts["usage_mismatch"] += 1
            continue
        body = bodies[candidates[0]]
        pairs.append(
            {
                "source": f"jev:{candidates[0][:12]}",
                "trajectory": str(record["trajectory_id"]),
                "day": lesson,
                "history_bytes": body["history_bytes"],
                "body_bytes": body["body_bytes"],
                "prompt_tokens": tokens,
                "cached_tokens": None,
                "history_lessons": body["lessons"],
                "history_events": body["events"],
            }
        )
    meta: dict[str, Any] = {
        "counts": counts,
        "subject_ids": sorted(subject_ids),
        "questions_per_request": sorted({int(b["questions"]) for b in bodies.values()}),
        "duration_mean_s": duration_sum / duration_n if duration_n else None,
        "request_files_read": len(bodies),
        "response_files_read": len(responses),
    }
    return pairs, meta


def _percentile(sorted_values: Sequence[float], q: float) -> float:
    rank = max(1, math.ceil(q * len(sorted_values)))
    return sorted_values[rank - 1]


def route_statistics(pairs: Sequence[Mapping[str, Any]], *, route: str) -> dict[str, Any]:
    """Pooled ratio, per-call spread, affine fit and a seeded bootstrap interval for one route."""
    if len(pairs) < 3:
        raise CalibrationError(f"{route}: at least three calls are needed")
    x = [float(p["history_bytes"]) for p in pairs]
    y = [float(p["prompt_tokens"]) for p in pairs]
    n = len(pairs)
    pooled = sum(y) / sum(x)
    per_call = sorted(yi / xi for xi, yi in zip(x, y, strict=True))
    slope, intercept = statistics.linear_regression(x, y)
    mean_y = sum(y) / n
    ss_tot = sum((yi - mean_y) ** 2 for yi in y)
    ss_res = sum((yi - (intercept + slope * xi)) ** 2 for xi, yi in zip(x, y, strict=True))
    rng = random.Random(derive_seed("bootstrap", replica=1))
    resampled: list[float] = []
    for _ in range(BOOTSTRAP_RESAMPLES):
        picks = [rng.randrange(n) for _ in range(n)]
        resampled.append(sum(y[i] for i in picks) / sum(x[i] for i in picks))
    resampled.sort()
    low_ci = resampled[int(0.025 * BOOTSTRAP_RESAMPLES)]
    high_ci = resampled[min(BOOTSTRAP_RESAMPLES - 1, int(0.975 * BOOTSTRAP_RESAMPLES))]
    p95 = _percentile(per_call, 0.95)
    bounds = {"low": low_ci, "central": pooled, "high": high_ci}
    rng_affine = random.Random(derive_seed("bootstrap", replica=2))
    intercepts: list[float] = []
    slopes: list[float] = []
    skipped = 0
    for _ in range(BOOTSTRAP_RESAMPLES):
        picks = [rng_affine.randrange(n) for _ in range(n)]
        try:
            fit = statistics.linear_regression([x[i] for i in picks], [y[i] for i in picks])
        except statistics.StatisticsError:
            skipped += 1
            continue
        slopes.append(fit.slope)
        intercepts.append(fit.intercept)
    slopes.sort()
    intercepts.sort()
    affine = {
        "method": (
            "OLS of prompt_tokens on history_bytes; central from all calls; 2.5 and 97.5 percent "
            "bootstrap percentiles over calls (seed derive_seed('bootstrap', replica=2)), each "
            "bound taken separately; resamples with no byte variation are skipped and counted"
        ),
        "bootstrap_resamples_used": len(slopes),
        "bootstrap_resamples_skipped": skipped,
        "intercept_tokens": {
            "central": intercept,
            "low": intercepts[int(0.025 * len(intercepts))],
            "high": intercepts[min(len(intercepts) - 1, int(0.975 * len(intercepts)))],
        },
        "slope_tokens_per_byte": {
            "central": slope,
            "low": slopes[int(0.025 * len(slopes))],
            "high": slopes[min(len(slopes) - 1, int(0.975 * len(slopes)))],
        },
    }
    return {
        "n_calls": n,
        "history_bytes_min": int(min(x)),
        "history_bytes_max": int(max(x)),
        "prompt_tokens_min": int(min(y)),
        "prompt_tokens_max": int(max(y)),
        "pooled_ratio_tokens_per_byte": pooled,
        "pooled_ratio_bootstrap_95ci": [low_ci, high_ci],
        "per_call_ratio_quantiles": {
            "min": per_call[0],
            "p05": _percentile(per_call, 0.05),
            "p50": _percentile(per_call, 0.50),
            "p95": p95,
            "max": per_call[-1],
        },
        "affine_fit": {
            "slope_tokens_per_byte": slope,
            "intercept_tokens": intercept,
            "r_squared": 1 - ss_res / ss_tot if ss_tot > 0 else None,
        },
        "body_bytes_ratio_tokens_per_byte": sum(y) / sum(p["body_bytes"] for p in pairs),
        "bounds_for_projection": bounds,
        "affine_for_projection": affine,
    }


def calibrate_lp2(root: Path = DEFAULT_LP2_ROOT) -> dict[str, Any]:
    """Build the calibration document from the raw LP2 records (read-only)."""
    deepseek, deepseek_counts = _deepseek_pairs(root)
    jev, jev_meta = _jev_pairs(root)
    full_day50 = {
        "typesafe_jev": [p["prompt_tokens"] for p in jev if p["day"] == 50],
        "openrouter_deepseek": [
            p["prompt_tokens"] for p in deepseek if p["day"] == 50 and p["history_lessons"] == 49
        ],
    }
    routes: dict[str, Any] = {
        "typesafe_jev": {
            "tokens_field": "response usage.input_tokens (equals prediction usage)",
            "sample": {"description": "main run OK predictions joined to request bodies"},
            **route_statistics(jev, route="typesafe_jev"),
        },
        "openrouter_deepseek": {
            "tokens_field": "attempts usage.prompt_tokens (billed, includes cached tokens)",
            "sample": {"description": "all OK attempts (main run and ablations)"},
            "cached_share_of_prompt_tokens": (
                sum(p["cached_tokens"] or 0 for p in deepseek)
                / sum(p["prompt_tokens"] for p in deepseek)
            ),
            **route_statistics(deepseek, route="openrouter_deepseek"),
        },
    }
    file_manifest = _manifest(root)
    return {
        "artifact": "calibration_lp2",
        "contract": CALIBRATION_VERSION,
        "created_by": "implementation agent B2 (FSE0-B2, task B2.4)",
        "source_root": "runs/longitudinal-pilot-v2",
        "read_only": True,
        "no_file_over_50_mb_opened": True,
        "manifest_sha256_of_files_read": sha256_of_json(file_manifest),
        "files_read": len(file_manifest),
        "byte_measure": (
            "UTF-8 bytes of the lp-history-calendar-v2 JSON only; the instructions, glossary and "
            "question set are not counted, so the ratio includes their tokens implicitly"
        ),
        "ratio_definition": "billed prompt tokens / history bytes",
        "counts": {"deepseek": deepseek_counts, "jev": jev_meta["counts"]},
        "subject_ids": jev_meta["subject_ids"],
        "jev_questions_per_request": jev_meta["questions_per_request"],
        "duration_mean_s": jev_meta["duration_mean_s"],
        "routes": routes,
        "bounds_for_projection_note": (
            "central = pooled ratio; low and high = 2.5 and 97.5 percent bootstrap limits of the "
            "pooled ratio over calls (LP2 sampling uncertainty only). The projection also uses the "
            "affine estimate intercept + slope x bytes and widens its bounds to include it."
        ),
        "lp_r_reference_check": {
            route: {
                "lp_r_reported_lesson50_tokens": LP_R_REPORTED_LESSON50_TOKENS[route],
                "raw_day50_full_history_tokens": values,
                "raw_median": statistics.median(values) if values else None,
            }
            for route, values in full_day50.items()
        },
        "per_call_pairs": {
            "typesafe_jev": jev,
            "openrouter_deepseek": deepseek,
        },
        "limitations": [
            "LP2 histories reach 49 lessons and 392 events; FSE worst case is 200 lessons and "
            "1,600 "
            "events, so projections are extrapolations of an affine or proportional model.",
            "Jev calibration uses the 100 main-run predictions; the 36 ablation requests have no "
            "request-to-usage join and are excluded.",
            "The DeepSeek instruction set (system prompt, glossary, schema) is fixed in the ratio; "
            "the FSE prompt may differ in size.",
            "Cached tokens are included in the DeepSeek prompt_tokens; the context limit applies "
            "to "
            "the total prompt, not to the uncached part.",
        ],
    }


def _manifest(root: Path) -> list[dict[str, str]]:
    """SHA-256 of the raw files the calibration reads (names relative to the LP2 root)."""
    files = [
        root / "lp2" / "raw" / "LLM" / "attempts.jsonl",
        *sorted((root / "lp2" / "raw" / "LLM" / "requests").glob("*.json")),
        *sorted((root / "lp2" / "raw" / "JEV" / "requests").glob("*.json")),
        *sorted((root / "lp2" / "raw" / "JEV" / "responses").glob("*.json")),
        *sorted((root / "lp2" / "predictions" / "JEV").glob("*.jsonl")),
    ]
    return [
        {
            "path": str(path.relative_to(root)).replace("\\", "/"),
            "sha256": hashlib.sha256(_read_bytes(path)).hexdigest(),
        }
        for path in files
    ]


def write_calibration(document: Mapping[str, Any], path: Path = DEFAULT_OUTPUT) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(document, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    return path


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Calibrate prompt tokens against LP2 history bytes."
    )
    parser.add_argument("--root", type=Path, default=DEFAULT_LP2_ROOT)
    parser.add_argument("--out", type=Path, default=DEFAULT_OUTPUT)
    args = parser.parse_args(argv)
    document = calibrate_lp2(args.root)
    written = write_calibration(document, args.out)
    print(f"wrote {written}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
