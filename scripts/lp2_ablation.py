"""LP-R4 historical information ablation on sealed LP2 trajectories.

    python scripts/lp2_ablation.py --run-dir RUN --freeze FREEZE.json --lp-run-args "<common>"
        [--models P,JEV,QWEN] [--workers 3]

For every frozen anchor lesson and every frozen calendar window (last N calendar days before
the anchor) the complete pre-lesson prefix of the sealed trajectory is truncated with
``history_windows.window_at_lesson``; each model predicts from that window only. The complete
history control is the main full-history replay prediction at the same anchor (identical
snapshot), referenced by snapshot id. Evaluation targets (the anchor lesson's corrected
outcomes) are written separately and never shown to any model. Results are write-once.
"""

from __future__ import annotations

import argparse
import json
import shlex
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import lp_run  # noqa: E402

from buildarticle.longitudinal.calendar_v2 import LessonTime  # noqa: E402
from buildarticle.longitudinal.contracts import (  # noqa: E402
    SECONDS_PER_DAY,
    canonical_json,
    sha256_text,
)
from buildarticle.longitudinal.history import HistoryAccess, TrajectoryStore, plain  # noqa: E402
from buildarticle.longitudinal.history_windows import window_at_lesson  # noqa: E402

_LOCK = threading.Lock()


def _now() -> str:
    return datetime.now(UTC).isoformat()


def build_wiring(run_dir: Path, lp_args: list[str]) -> lp_run.Wiring:
    parser = lp_run.build_parser()
    args = parser.parse_args(["--run-dir", str(run_dir), *lp_args, "status"])
    table = dict(lp_run.REAL_WIRING)
    table.update(lp_run._kv(args.wire))
    ledger = lp_run.open_ledger(run_dir, args.budget, args.ledger_version, args.ledger_dir)
    options = lp_run._kv(args.option)
    if args.providers == "real":
        lp_run.verify_v2_freeze(options, run_dir)
    return lp_run.Wiring(table, run_dir, options, ledger)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--run-dir", type=Path, required=True)
    ap.add_argument("--freeze", type=Path, required=True)
    ap.add_argument("--lp-run-args", required=True)
    ap.add_argument("--models", default="P,JEV,QWEN")
    ap.add_argument("--workers", type=int, default=3)
    args = ap.parse_args()
    freeze = json.loads(args.freeze.read_text("utf-8"))
    abl = freeze["historical_ablation"]
    windows: list[int] = [int(w) for w in abl["calendar_windows_days"]]
    anchors: list[int] = [int(a) for a in abl["anchor_lessons"]]
    trajectories: list[str] = list(freeze["lp2"]["trajectories"])
    models = [m for m in args.models.split(",") if m]
    wiring = build_wiring(args.run_dir, shlex.split(args.lp_run_args, posix=True))
    adapters = {m: wiring.build(f"adapter.{m}") for m in models}
    out_root = args.run_dir / "ablation"
    tasks: list[tuple[str, int, int, str]] = []
    for tid in trajectories:
        store = TrajectoryStore.open(args.run_dir / "trajectories" / tid)
        access = HistoryAccess(store, require_seal=True)
        for lesson in anchors:
            prefix = access.snapshot(lesson)
            anchor = LessonTime(
                lesson,
                prefix.prediction_t_seconds // SECONDS_PER_DAY + 1,
                prefix.prediction_t_seconds,
            )
            adir = out_root / tid / f"L{lesson:02d}"
            adir.mkdir(parents=True, exist_ok=True)
            targets = [
                {
                    "event_id": e.event_id,
                    "subject_id": e.target_subject,
                    "y": e.y,
                    "t_seconds": e.t_seconds,
                }
                for e in store.lesson_events(lesson)
            ]
            tpath = adir / "targets.json"
            tdoc = {
                "trajectory_id": tid,
                "lesson_index": lesson,
                "elapsed_day": anchor.elapsed_day,
                "prediction_t_seconds": anchor.timestamp_seconds,
                "full_prefix_snapshot_id": prefix.snapshot_id,
                "full_prefix_event_ids": [e.event_id for e in prefix.events],
                "targets": targets,
                "visibility": "EVALUATION_ONLY_NEVER_SENT_TO_MODELS",
            }
            if not tpath.exists():
                tpath.write_text(json.dumps(tdoc, indent=1, sort_keys=True), "utf-8")
            for w in windows:
                win = window_at_lesson(prefix, anchor=anchor, days=w)
                wdir = adir / f"w{w:02d}"
                wdir.mkdir(exist_ok=True)
                wpath = wdir / "window.json"
                wdoc = {
                    "window_version": "lp-r-calendar-window-v1",
                    "days": w,
                    "elapsed_day": win.elapsed_day,
                    "admissible_elapsed_days": [
                        max(1, anchor.elapsed_day - w),
                        anchor.elapsed_day - 1,
                    ],
                    "window_id": win.window_id,
                    "snapshot_id": win.snapshot.snapshot_id,
                    "member_event_ids": list(win.member_event_ids),
                    "n_events": len(win.member_event_ids),
                    "excluded_prefix_events": len(prefix.events) - len(win.member_event_ids),
                }
                if not wpath.exists():
                    wpath.write_text(json.dumps(wdoc, indent=1, sort_keys=True), "utf-8")
                for m in models:
                    tasks.append((tid, lesson, w, m))

    def run(task: tuple[str, int, int, str]) -> str:
        tid, lesson, w, m = task
        path = out_root / tid / f"L{lesson:02d}" / f"w{w:02d}" / f"{m}.json"
        if path.exists():
            prior = json.loads(path.read_text("utf-8"))
            if prior["record"]["status"] == "OK":
                return "skip"
        store = TrajectoryStore.open(args.run_dir / "trajectories" / tid)
        prefix = HistoryAccess(store, require_seal=True).snapshot(lesson)
        anchor = LessonTime(
            lesson, prefix.prediction_t_seconds // SECONDS_PER_DAY + 1, prefix.prediction_t_seconds
        )
        win = window_at_lesson(prefix, anchor=anchor, days=w)
        t0 = time.perf_counter()
        rec = adapters[m].predict(win.snapshot)
        doc = {
            "trajectory_id": tid,
            "lesson_index": lesson,
            "window_days": w,
            "window_id": win.window_id,
            "snapshot_id": win.snapshot.snapshot_id,
            "input_fingerprint": sha256_text(canonical_json(plain(win.snapshot))),
            "model_key": m,
            "wall_s": time.perf_counter() - t0,
            "at": _now(),
            "record": plain(rec),
        }
        if path.exists():
            path.rename(path.with_suffix(f".superseded{int(time.time())}.json"))
        path.write_text(json.dumps(doc, indent=1, sort_keys=True), "utf-8")
        return str(rec.status)

    started = _now()
    by_model: dict[str, list[tuple[str, int, int, str]]] = {m: [] for m in models}
    for t in tasks:
        by_model[t[3]].append(t)

    def run_model(m: str) -> dict[str, int]:
        counts: dict[str, int] = {}
        for t in by_model[m]:
            s = run(t)
            counts[s] = counts.get(s, 0) + 1
        return counts

    with ThreadPoolExecutor(max_workers=max(1, min(args.workers, len(models)))) as pool:
        result = dict(zip(models, pool.map(run_model, models), strict=True))
    log = {"started": started, "finished": _now(), "result": result, "tasks": len(tasks)}
    with _LOCK, (out_root / "execution_log.jsonl").open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(log, sort_keys=True) + "\n")
    print(json.dumps(log, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
