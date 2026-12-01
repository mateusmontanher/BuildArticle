"""Read-only loaders of FSE-1 trajectories and FSE-2 replay outputs.

Trajectories (``--trajectories-dir``, the FSE-1 run directory of ``TrajectoryLayout``):

* ``generation/<TID>/lessons/dNNN.json``: committed lesson records; one exposure per exercise
  (``subject_id`` is the target subject; ``intended_y``/``observed_y``: 1 INCORRECT, 0 CORRECT,
  ``observed_y`` None = NOT_ASSESSABLE).
* ``private/<TID>/state_dNNN.json``: private simulator state AFTER lesson NNN; its
  ``last_lesson_trace`` holds the pre-lesson ``p_correct`` of each position of lesson NNN, so the
  latent error probability of an exposure is ``1 - p_correct``.

Replay (``--replay-dir``):

* ``tables/predictions_long.csv`` (stable contract) and ``tables/paid_calls.csv``.
* Prediction commits written by ``replay.workflow.commit_primary`` (envelope ``{"body", "sha256"}``
  with ``body.format == replay.local.FORMAT`` and ``phase == "PRIMARY_COMPLETE"``), found by
  content anywhere under the replay directory; checksums are verified with ``read_commit``.
* Evaluation documents of ``evaluate_primary`` (keys ``prediction_sha256``, ``trajectory_id``,
  ``lesson_index``, ``concordance``), used only as a cross-check.

Nothing here writes a file. Every consumed file is hashed into an ``InputLog``.
"""

from __future__ import annotations

import csv
import io
import json
import math
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Final

from buildarticle.fse import contracts as c
from buildarticle.fse.analysis.io import sha256_bytes
from buildarticle.fse.replay.local import FORMAT as COMMIT_FORMAT
from buildarticle.fse.replay.local import read_commit
from buildarticle.fse.stats.records import CALENDAR_OF_CELL, PROFILE_OF_CELL, parse_trajectory_id

MODELS: Final[tuple[str, ...]] = (
    "P_FULL",
    "B0",
    "B1",
    "B2",
    "B3",
    "JEV_V2_1",
    "DEEPSEEK_PROB",
)
PROBABILISTIC_MODELS: Final[frozenset[str]] = frozenset(
    {"P_FULL", "B1", "B2", "B3", "DEEPSEEK_PROB"}
)
"""Models whose scores are probabilities of error. B0 is the null baseline (constant 0.0 for every
subject, ``evaluation_v2.prequential_baselines``): a constant ranking score, not a calibrated
probability estimate. JEV_V2_1 is ordinal (providers_v1.json ``output_mode``). Neither receives
log loss, Brier or calibration, whatever an input table claims."""
LOCAL_MODELS: Final[tuple[str, ...]] = ("P_FULL", "B0", "B1", "B2", "B3")
PAID_MODELS: Final[tuple[str, ...]] = ("JEV_V2_1", "DEEPSEEK_PROB")
ROUTE_OF_MODEL: Final[Mapping[str, str]] = {
    "JEV_V2_1": "typesafe_jev",
    "DEEPSEEK_PROB": "openrouter_deepseek",
}
MODEL_OF_ROUTE: Final[Mapping[str, str]] = {v: k for k, v in ROUTE_OF_MODEL.items()}

_LESSON_FILE = re.compile(r"^d(\d{3})\.json$")
_STATE_FILE = re.compile(r"^state_d(\d{3})\.json$")


# --------------------------------------------------------------------------------------------
# Provenance
# --------------------------------------------------------------------------------------------


@dataclass
class InputLog:
    """Every input file consumed, with its SHA-256 (paths relative to their labelled root)."""

    roots: dict[str, str] = field(default_factory=dict)
    files: list[dict[str, Any]] = field(default_factory=list)

    def read(self, label: str, root: Path, path: Path) -> bytes:
        data = path.read_bytes()
        self.roots.setdefault(label, str(root.resolve()))
        try:
            rel = path.resolve().relative_to(root.resolve()).as_posix()
        except ValueError:
            rel = str(path.resolve())
        self.files.append(
            {"root": label, "path": rel, "sha256": sha256_bytes(data), "bytes": len(data)}
        )
        return data

    def sorted_files(self) -> list[dict[str, Any]]:
        return sorted(self.files, key=lambda f: (f["root"], f["path"]))


# --------------------------------------------------------------------------------------------
# Trajectories
# --------------------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Exposure:
    trajectory_id: str
    cell: str
    profile: str
    calendar: str
    replicate: int
    lesson_index: int
    elapsed_day: int
    position: int
    subject_id: str
    intended_y: int
    observed_y: int | None
    observed_status: str | None
    divergence: bool
    target_gap: int | None
    usage_gap: int | None
    latent_error: float | None
    """1 - p_correct from the private trace; None when the private state is unavailable."""


@dataclass
class TrajectorySet:
    trajectories: list[str]
    exposures: list[Exposure]
    lesson_days: dict[tuple[str, int], int]
    targets: dict[tuple[str, int], tuple[str, ...]]
    qa: dict[str, Any]

    def lessons_of(self, tid: str) -> list[int]:
        return sorted(k for t, k in self.lesson_days if t == tid)


def _identity(tid: str) -> tuple[str, str, str, int]:
    cell, replicate = parse_trajectory_id(tid)
    return cell, PROFILE_OF_CELL[cell], CALENDAR_OF_CELL[cell], replicate


def load_trajectories(traj_dir: Path, log: InputLog) -> TrajectorySet:
    """All committed lessons (and private traces when present) of the active trajectories."""
    gen_root = traj_dir / "generation"
    if not gen_root.is_dir():
        raise FileNotFoundError(f"no generation directory under {traj_dir}")
    tids: list[str] = []
    for child in sorted(gen_root.iterdir()):
        if not child.is_dir() or not (child / "lessons").is_dir():
            continue
        try:
            cell, _ = parse_trajectory_id(child.name)
        except ValueError:
            continue
        if cell in c.ACTIVE_CELLS:
            tids.append(child.name)
    exposures: list[Exposure] = []
    lesson_days: dict[tuple[str, int], int] = {}
    targets: dict[tuple[str, int], tuple[str, ...]] = {}
    qa: dict[str, Any] = {
        "private_states_missing": 0,
        "private_trace_mismatches": 0,
        "lesson_files": 0,
        "state_files": 0,
    }
    for tid in tids:
        cell, profile, calendar, replicate = _identity(tid)
        files: dict[int, Path] = {}
        for path in (gen_root / tid / "lessons").iterdir():
            m = _LESSON_FILE.match(path.name)
            if m:
                files[int(m.group(1))] = path
        if not files:
            continue
        indices = sorted(files)
        if indices != list(range(1, len(indices) + 1)):
            raise ValueError(f"{tid}: committed lessons are not contiguous from 1: {indices[:5]}…")
        private_dir = traj_dir / "private" / tid
        previous_day = 0
        for k in indices:
            record = json.loads(log.read("trajectories", traj_dir, files[k]).decode("utf-8"))
            qa["lesson_files"] += 1
            if record.get("trajectory_id") != tid or record.get("lesson_index") != k:
                raise ValueError(f"{tid}/d{k:03d}: record identity mismatch")
            day = record["elapsed_day"]
            if type(day) is not int or day <= previous_day:
                raise ValueError(f"{tid}/d{k:03d}: elapsed days must increase")
            previous_day = day
            raw = record["exposures"]
            if len(raw) != c.OUTCOMES_PER_LESSON:
                raise ValueError(f"{tid}/d{k:03d}: expected {c.OUTCOMES_PER_LESSON} exposures")
            trace = _trace(traj_dir, private_dir, k, log, qa)
            subjects: dict[str, int] = {}
            for e in raw:
                if e["lesson_index"] != k or e["elapsed_day"] != day:
                    raise ValueError(f"{tid}/d{k:03d}: exposure identity mismatch")
                subjects[e["subject_id"]] = subjects.get(e["subject_id"], 0) + 1
                latent = None
                if trace is not None:
                    t = trace.get(int(e["position"]))
                    if t is None or t.get("target_subject") != e["subject_id"]:
                        qa["private_trace_mismatches"] += 1
                    else:
                        if (
                            bool(t.get("intended_correct")) != (e["intended_y"] == 0)
                            or t.get("y") != e["observed_y"]
                        ):
                            qa["private_trace_mismatches"] += 1
                        latent = 1.0 - float(t["p_correct"])
                exposures.append(
                    Exposure(
                        trajectory_id=tid,
                        cell=cell,
                        profile=profile,
                        calendar=calendar,
                        replicate=replicate,
                        lesson_index=k,
                        elapsed_day=day,
                        position=int(e["position"]),
                        subject_id=str(e["subject_id"]),
                        intended_y=int(e["intended_y"]),
                        observed_y=None if e["observed_y"] is None else int(e["observed_y"]),
                        observed_status=e.get("observed_status"),
                        divergence=bool(e["divergence"]),
                        target_gap=e.get("target_gap"),
                        usage_gap=e.get("usage_gap"),
                        latent_error=latent,
                    )
                )
            if len(subjects) != c.SUBJECTS_PER_LESSON or any(
                n != c.EXERCISES_PER_SUBJECT for n in subjects.values()
            ):
                raise ValueError(f"{tid}/d{k:03d}: expected 4 subjects x 2 exercises")
            lesson_days[(tid, k)] = day
            targets[(tid, k)] = tuple(sorted(subjects))
    present = sorted({e.trajectory_id for e in exposures})
    qa["latent_available"] = bool(exposures) and all(e.latent_error is not None for e in exposures)
    exposures.sort(key=lambda e: (e.trajectory_id, e.lesson_index, e.position))
    return TrajectorySet(present, exposures, lesson_days, targets, qa)


def _trace(
    traj_dir: Path, private_dir: Path, k: int, log: InputLog, qa: dict[str, Any]
) -> dict[int, dict[str, Any]] | None:
    path = private_dir / f"state_d{k:03d}.json"
    if not path.is_file():
        qa["private_states_missing"] += 1
        return None
    state = json.loads(log.read("trajectories", traj_dir, path).decode("utf-8"))
    qa["state_files"] += 1
    if state.get("day_completed") != k:
        raise ValueError(f"{path.name}: day_completed differs from the lesson index")
    trace = state.get("last_lesson_trace")
    if not isinstance(trace, list):
        qa["private_trace_mismatches"] += 1
        return None
    return {int(t["position"]): t for t in trace}


def expected_lessons(design_json: Path | None, log: InputLog) -> dict[str, int] | None:
    """Design lesson count per active trajectory (``design_100day_v1.json``), when given."""
    if design_json is None:
        return None
    doc = json.loads(log.read("design", design_json.parent, design_json).decode("utf-8"))
    out: dict[str, int] = {}
    for tid, entry in doc["trajectories"].items():
        cell, _ = parse_trajectory_id(tid)
        if cell in c.ACTIVE_CELLS:
            out[tid] = int(entry["n_lessons"])
    return dict(sorted(out.items()))


# --------------------------------------------------------------------------------------------
# Predictions
# --------------------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class PredRow:
    trajectory_id: str
    lesson_index: int
    elapsed_day: int | None
    model: str
    subject_id: str
    score: float | None
    probability: float | None
    probability_valid: bool


def _opt_float(text: object) -> float | None:
    if text is None:
        return None
    if isinstance(text, (int, float)) and not isinstance(text, bool):
        return float(text)
    s = str(text).strip()
    if s == "" or s.lower() in {"null", "none", "nan", "na"}:
        return None
    return float(s)


def _opt_int(text: object) -> int | None:
    value = _opt_float(text)
    if value is None:
        return None
    if not math.isfinite(value) or value != int(value):
        raise ValueError(f"not an integer: {text!r}")
    return int(value)


def _opt_bool(text: object) -> bool | None:
    if text is None or isinstance(text, bool):
        return text
    s = str(text).strip().lower()
    if s in {"true", "1", "yes", "y", "t"}:
        return True
    if s in {"false", "0", "no", "n", "f"}:
        return False
    if s in {"", "null", "none"}:
        return None
    raise ValueError(f"not a boolean: {text!r}")


PREDICTION_COLUMNS: Final[tuple[str, ...]] = (
    "trajectory",
    "cell",
    "profile",
    "calendar",
    "replicate",
    "lesson_index",
    "elapsed_day",
    "model",
    "subject_id",
    "score",
    "rank_within_anchor",
    "probability_or_null",
    "is_probability_valid",
)


def _read_csv(data: bytes) -> tuple[list[str], list[dict[str, str]]]:
    reader = csv.DictReader(io.StringIO(data.decode("utf-8-sig")))
    return list(reader.fieldnames or []), list(reader)


def load_predictions_csv(
    path: Path, root: Path, log: InputLog
) -> tuple[list[PredRow], dict[str, Any]]:
    header, rows = _read_csv(log.read("replay", root, path))
    required = {
        "trajectory",
        "lesson_index",
        "elapsed_day",
        "model",
        "subject_id",
        "score",
        "probability_or_null",
        "is_probability_valid",
    }
    missing = sorted(required - set(header))
    if missing:
        raise ValueError(f"predictions_long.csv lacks columns {missing}")
    qa: dict[str, Any] = {
        "rows": len(rows),
        "identity_mismatches": 0,
        "unknown_models": [],
        "score_semantics_column": "score_semantics" in header,
        "score_semantics_disagreements": {},
    }
    disagreements: dict[str, int] = {}
    unknown: set[str] = set()
    out: list[PredRow] = []
    for r in rows:
        tid = r["trajectory"].strip()
        cell, profile, calendar, replicate = _identity(tid)
        if (
            ("cell" in r and r["cell"] and r["cell"] != cell)
            or ("profile" in r and r["profile"] and r["profile"] != profile)
            or ("calendar" in r and r["calendar"] and r["calendar"] != calendar)
            or (
                "replicate" in r and r["replicate"] and r["replicate"].lstrip("R") != str(replicate)
            )
        ):
            qa["identity_mismatches"] += 1
        model = r["model"].strip()
        if model not in MODELS:
            unknown.add(model)
        semantics = (r.get("score_semantics") or "").strip()
        if semantics and (semantics == "PROBABILITY") != (model in PROBABILISTIC_MODELS):
            disagreements[model] = disagreements.get(model, 0) + 1
        flag = _opt_bool(r["is_probability_valid"])
        out.append(
            PredRow(
                trajectory_id=tid,
                lesson_index=int(r["lesson_index"]),
                elapsed_day=_opt_int(r["elapsed_day"]),
                model=model,
                subject_id=r["subject_id"].strip(),
                score=_opt_float(r["score"]),
                probability=_opt_float(r["probability_or_null"]),
                probability_valid=bool(flag),
            )
        )
    qa["unknown_models"] = sorted(unknown)
    qa["score_semantics_disagreements"] = dict(sorted(disagreements.items()))
    return out, qa


@dataclass(frozen=True, slots=True)
class PaidCall:
    trajectory_id: str
    lesson_index: int
    model: str
    route: str
    request_key: str | None
    input_tokens: int | None
    output_tokens: int | None
    reasoning_tokens: int | None
    cache_tokens: int | None
    cost_usd: float | None
    """Provider-reported (observed) charge; None when the provider did not report one."""
    from_cache: bool | None
    latency_s: float | None
    http_status: int | None
    source: str


@dataclass(frozen=True, slots=True)
class LocalTiming:
    trajectory_id: str
    lesson_index: int
    model: str
    wall_ms: float | None
    cpu_ms: float | None


@dataclass
class ReplayCommits:
    predictions: list[PredRow]
    paid_calls: list[PaidCall]
    local_timings: list[LocalTiming]
    evaluations: list[dict[str, Any]]
    qa: dict[str, Any]


def _in_unit(value: float | None) -> float | None:
    if value is None or not math.isfinite(value) or not 0.0 <= value <= 1.0:
        return None
    return value


def load_replay_json(replay_dir: Path, log: InputLog) -> ReplayCommits:
    """Prediction commits and evaluation documents found by content under the replay directory."""
    preds: list[PredRow] = []
    paid: list[PaidCall] = []
    timings: list[LocalTiming] = []
    evaluations: list[dict[str, Any]] = []
    seen: dict[tuple[str, int], str] = {}
    qa: dict[str, Any] = {
        "json_files_scanned": 0,
        "unreadable_json": 0,
        "commits_primary_complete": 0,
        "commits_other_phase": 0,
        "duplicate_identical_commits": 0,
        "evaluation_documents": 0,
        "ignored_json": 0,
    }
    for path in sorted(replay_dir.rglob("*.json")):
        if not path.is_file():
            continue
        qa["json_files_scanned"] += 1
        raw = path.read_bytes()
        try:
            doc = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, ValueError):
            qa["unreadable_json"] += 1
            continue
        if (
            isinstance(doc, dict)
            and isinstance(doc.get("body"), dict)
            and doc["body"].get("format") == COMMIT_FORMAT
        ):
            body = read_commit(path)  # checksum and format verification
            log.read("replay", replay_dir, path)
            if body.get("phase") != "PRIMARY_COMPLETE":
                qa["commits_other_phase"] += 1
                continue
            tid = str(body["trajectory_id"])
            k = int(body["prediction_lesson_index"])
            if (tid, k) in seen:
                if seen[(tid, k)] != doc["sha256"]:
                    raise ValueError(f"two different primary commits for {tid} lesson {k}")
                qa["duplicate_identical_commits"] += 1
                continue
            seen[(tid, k)] = str(doc["sha256"])
            qa["commits_primary_complete"] += 1
            _commit_rows(body, tid, k, preds, paid, timings)
        elif (evaluation := _evaluation_body(doc, qa)) is not None:
            log.read("replay", replay_dir, path)
            qa["evaluation_documents"] += 1
            evaluations.append(evaluation)
        else:
            qa["ignored_json"] += 1
    return ReplayCommits(preds, paid, timings, evaluations, qa)


EVALUATION_KEYS: Final = frozenset({"prediction_sha256", "trajectory_id", "lesson_index"})
EVALUATION_ENVELOPE_FORMAT: Final = "fse-replay-evaluation-v1"
"""Envelope written by ``replay.runner`` around an ``evaluate_primary`` result; its ``sha256`` is
the digest of ``json.dumps(body, sort_keys=True, separators=(",", ":"), allow_nan=False)``."""


def _evaluation_body(doc: object, qa: dict[str, Any]) -> dict[str, Any] | None:
    """An ``evaluate_primary`` result, bare or in the runner envelope (checksum verified)."""
    if not isinstance(doc, dict):
        return None
    if doc.get("format") == EVALUATION_ENVELOPE_FORMAT and isinstance(doc.get("body"), dict):
        body = doc["body"]
        text = json.dumps(body, sort_keys=True, separators=(",", ":"), allow_nan=False)
        if sha256_bytes(text.encode("utf-8")) != doc.get("sha256"):
            qa["evaluation_checksum_failures"] = qa.get("evaluation_checksum_failures", 0) + 1
            return None
        doc = body
    if set(doc) >= EVALUATION_KEYS and isinstance(doc.get("concordance"), dict):
        return doc
    return None


def _commit_rows(
    body: Mapping[str, Any],
    tid: str,
    k: int,
    preds: list[PredRow],
    paid: list[PaidCall],
    timings: list[LocalTiming],
) -> None:
    day = int(body["prediction_timestamp_seconds"]) // c.DAY_S + 1
    predictions = body["predictions"]
    for model in MODELS:
        if model not in predictions:
            continue
        entry = predictions[model]
        if model == "P_FULL":
            scores = entry.get("risk_by_subject") or {}
            semantic_ok = entry.get("status") == "OK" and entry.get("score_semantics") == (
                "PROBABILITY"
            )
            usage = entry.get("usage") or {}
            timings.append(
                LocalTiming(
                    tid,
                    k,
                    model,
                    _opt_float(usage.get("wall_ms", entry.get("latency_ms"))),
                    _opt_float(usage.get("cpu_ms")),
                )
            )
        else:
            scores = entry
            semantic_ok = True
        for subject, value in sorted(scores.items()):
            score = _opt_float(value)
            prob = _in_unit(score) if model in PROBABILISTIC_MODELS and semantic_ok else None
            preds.append(PredRow(tid, k, day, model, str(subject), score, prob, prob is not None))
    for model, req in sorted((body.get("paid_requests") or {}).items()):
        usage = req.get("usage") or {}
        obs = req.get("transport_observation") or {}
        paid.append(
            PaidCall(
                trajectory_id=tid,
                lesson_index=k,
                model=model,
                route=ROUTE_OF_MODEL.get(model, ""),
                request_key=req.get("request_key"),
                input_tokens=_opt_int(usage.get("input_tokens")),
                output_tokens=_opt_int(usage.get("output_tokens")),
                reasoning_tokens=None,
                cache_tokens=None,
                cost_usd=_opt_float(usage.get("cost_usd")),
                from_cache=None,
                latency_s=_opt_float(obs.get("wall_seconds")),
                http_status=_opt_int(obs.get("http_status")),
                source="commit",
            )
        )


PAID_CALL_ALIASES: Final[Mapping[str, tuple[str, ...]]] = {
    "trajectory": ("trajectory", "trajectory_id"),
    "lesson_index": ("lesson_index", "lesson", "anchor_lesson", "prediction_lesson_index"),
    "model": ("model", "model_key"),
    "route": ("route",),
    "request_key": ("request_key",),
    "input_tokens": ("input_tokens", "prompt_tokens"),
    "output_tokens": ("output_tokens", "completion_tokens"),
    "reasoning_tokens": ("reasoning_tokens",),
    "cache_tokens": ("cache_tokens", "cached_tokens", "cache_read_tokens", "cached_input_tokens"),
    "cost_usd": (
        "cost_usd_reported",
        "cost_usd",
        "observed_cost_usd",
        "cost_usd_observed",
        "cost_usd_or_null",
    ),
    "from_cache": ("from_cache",),
    "latency_s": ("latency_s", "latency_seconds", "wall_seconds", "latency"),
    "http_status": ("http_status", "status"),
}


def resolve_columns(header: Sequence[str]) -> dict[str, str | None]:
    lowered = {h.strip().lower(): h for h in header}
    return {
        key: next((lowered[a] for a in aliases if a in lowered), None)
        for key, aliases in PAID_CALL_ALIASES.items()
    }


def load_paid_calls_csv(
    path: Path, root: Path, log: InputLog
) -> tuple[list[PaidCall], dict[str, Any]]:
    header, rows = _read_csv(log.read("replay", root, path))
    cols = resolve_columns(header)
    if cols["trajectory"] is None or cols["lesson_index"] is None:
        raise ValueError("paid_calls.csv needs trajectory and lesson columns")
    if cols["model"] is None and cols["route"] is None:
        raise ValueError("paid_calls.csv needs a model or route column")

    def get(r: Mapping[str, str], key: str) -> str | None:
        name = cols[key]
        return None if name is None else r.get(name)

    out: list[PaidCall] = []
    unknown: set[str] = set()
    for r in rows:
        model_text = (get(r, "model") or "").strip()
        route_text = (get(r, "route") or "").strip()
        model = (
            model_text
            if model_text in PAID_MODELS
            else MODEL_OF_ROUTE.get(model_text) or MODEL_OF_ROUTE.get(route_text) or ""
        )
        if model not in PAID_MODELS:
            unknown.add(model_text or route_text)
            continue
        out.append(
            PaidCall(
                trajectory_id=str(get(r, "trajectory")).strip(),
                lesson_index=int(str(get(r, "lesson_index"))),
                model=model,
                route=route_text or ROUTE_OF_MODEL[model],
                request_key=(get(r, "request_key") or None),
                input_tokens=_opt_int(get(r, "input_tokens")),
                output_tokens=_opt_int(get(r, "output_tokens")),
                reasoning_tokens=_opt_int(get(r, "reasoning_tokens")),
                cache_tokens=_opt_int(get(r, "cache_tokens")),
                cost_usd=_opt_float(get(r, "cost_usd")),
                from_cache=_opt_bool(get(r, "from_cache")),
                latency_s=_opt_float(get(r, "latency_s")),
                http_status=_opt_int(get(r, "http_status")),
                source="paid_calls.csv",
            )
        )
    qa = {
        "rows": len(rows),
        "resolved_columns": cols,
        "unresolved_columns": sorted(k for k, v in cols.items() if v is None),
        "unrecognised_models_or_routes": sorted(unknown),
    }
    return out, qa


# --------------------------------------------------------------------------------------------
# Configuration inputs
# --------------------------------------------------------------------------------------------


def load_json(label: str, path: Path, log: InputLog) -> dict[str, Any]:
    doc = json.loads(log.read(label, path.parent, path).decode("utf-8"))
    if not isinstance(doc, dict):
        raise ValueError(f"{path.name} is not a JSON object")
    return doc


def frozen_rates(providers: Mapping[str, Any]) -> dict[str, dict[str, float]]:
    """USD per million tokens from providers_v1.json ``public_facts`` (free output = 0)."""
    out: dict[str, dict[str, float]] = {}
    for model, route in ROUTE_OF_MODEL.items():
        facts = providers["routes"][route]["public_facts"]
        rate_in = float(facts["price_input_usd_per_mtok"])
        raw_out = facts.get("price_output_usd_per_mtok", facts.get("price_output"))
        if isinstance(raw_out, str):
            if "free" not in raw_out.lower():
                raise ValueError(f"{route}: unparsed output price {raw_out!r}")
            rate_out = 0.0
        else:
            rate_out = float(raw_out)
        out[model] = {"input_usd_per_mtok": rate_in, "output_usd_per_mtok": rate_out}
    return out
