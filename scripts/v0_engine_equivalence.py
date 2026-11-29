"""Prove that the V0 engine extension leaves every frozen C2 training output unchanged.

The C2 engine gained one keyword (``emit_all``, default ``False``) for V0. This read-only check
replays all PROJECT_TRAIN students from the frozen C2 store with

1. the current engine in default mode,
2. the original engine source of the C2 closure commit (``git show ed5a718:...``),
3. the current engine with ``emit_all=True`` restricted to supervised snapshots,

and requires the three to agree with each other and with every stored ``feature_rows`` counter
and factual feature value. Writes only an aggregate JSON report (no identifiers).

Usage: ``uv run python scripts/v0_engine_equivalence.py [report.json]``
"""

from __future__ import annotations

import json
import subprocess
import sys
import types
from collections import defaultdict
from decimal import Decimal
from pathlib import Path
from typing import Any

from buildarticle.data.c2 import engine
from buildarticle.data.c2.access import connect_ro
from buildarticle.data.v0 import contract as v0

ROOT = Path(__file__).resolve().parents[1]
FIELDS = (
    "n_outcomes", "n_errors", "n_exposures", "delta_days", "n_outcome_groups",
    "n_valid_transitions", "n_alternations", "n_tie_excluded_boundaries",
    "n_internal_tied_outcomes", "n_response_times", "n_imputed_response_times",
)  # fmt: skip


def original_engine() -> types.ModuleType:
    source = subprocess.run(
        ["git", "show", f"{v0.C2_COMMIT}:src/buildarticle/data/c2/engine.py"],
        cwd=ROOT,
        capture_output=True,
        check=True,
        text=True,
        encoding="utf-8",
    ).stdout
    module = types.ModuleType("c2_engine_ed5a718")
    module.__dict__["__name__"] = "c2_engine_ed5a718"
    sys.modules["c2_engine_ed5a718"] = module
    exec(compile(source, "c2_engine_ed5a718", "exec"), module.__dict__)  # noqa: S102
    return module


def snapshot_key(s: Any) -> tuple[Any, ...]:
    return (
        s.event_id, s.subject_id, s.days, s.batch_index, s.y,
        *(getattr(s, f) for f in FIELDS), s.last_exposure_days, s.sum_response_times,
    )  # fmt: skip


def main(argv: list[str]) -> int:
    old = original_engine()
    db = connect_ro(ROOT / v0.C2_STORE)
    ledger = {
        e: (s, Decimal(text), dur, status)
        for e, s, text, dur, status in db.execute(
            "SELECT event_id, student_id, days_original, effective_duration, duration_status "
            "FROM event_ledger WHERE temporal_status = 'PLACED'"
        )
    }
    ranks: dict[str, dict[Decimal, int]] = defaultdict(dict)
    for s, text, b in db.execute(
        "SELECT student_id, days_original, causal_batch_index FROM event_ledger "
        "WHERE temporal_status = 'PLACED'"
    ):
        ranks[s][Decimal(text)] = b
    stored: dict[tuple[str, str], tuple[Any, ...]] = {}
    for row in db.execute(
        "SELECT event_id, subject_id, y, alpha, e_star, v_raw, t_raw, " + ", ".join(FIELDS)
        + " FROM feature_rows"
    ):  # fmt: skip
        stored[(row[0], row[1])] = tuple(row[2:])
    exposures: dict[str, list[Any]] = defaultdict(list)
    old_exposures: dict[str, list[Any]] = defaultdict(list)
    for student, event, subject, y in db.execute(
        "SELECT student_id, event_id, subject_id, y FROM subject_history "
        "WHERE exposure_confirmed = 1"
    ):
        _, clock, dur, status = ledger[event]
        imputed = status == "IMPUTED_NEGATIVE_C1_1"
        exposures[student].append(engine.Exposure(event, subject, clock, dur, imputed, y))
        old_exposures[student].append(old.Exposure(event, subject, clock, dur, imputed, y))
    db.close()
    prior = v0.PI_TRAIN
    counts: dict[str, int] = defaultdict(int)
    for student in sorted(exposures):
        new = engine.replay_student(exposures[student], ranks[student])
        ref = old.replay_student(old_exposures[student], ranks[student])
        emit = engine.replay_student(exposures[student], ranks[student], emit_all=True)
        a = [snapshot_key(s) for s in new.snapshots]
        b = [snapshot_key(s) for s in ref.snapshots]
        c = [snapshot_key(s) for s in emit.snapshots if s.y is not None]
        if a != b or a != c:
            raise SystemExit("engine divergence")
        counts["exposure_only_snapshots_emit_all"] += sum(1 for s in emit.snapshots if s.y is None)
        for s in new.snapshots:
            f = s.features(prior=prior, m=v0.DEFAULT_M, h=v0.DEFAULT_H)
            got = (s.y, f.alpha, f.e_star, f.v, f.t, *(getattr(s, n) for n in FIELDS))
            if got != stored[(s.event_id, s.subject_id)]:
                raise SystemExit("stored C2 feature row differs from the current engine")
            counts["rows_compared"] += 1
        counts["students"] += 1
    if counts["rows_compared"] != len(stored):
        raise SystemExit("row count mismatch")
    report = {
        "check": "v0-c2-engine-equivalence",
        "status": "PASS",
        "original_engine": f"git show {v0.C2_COMMIT}:src/buildarticle/data/c2/engine.py",
        "students": counts["students"],
        "feature_rows_compared": counts["rows_compared"],
        "stored_feature_rows": len(stored),
        "exposure_only_snapshots_emit_all": counts["exposure_only_snapshots_emit_all"],
        "compared": ["y", "alpha (global prior)", "e_star", "v_raw", "t_raw", *FIELDS],
        "result": "current engine (default and emit_all filtered) == ed5a718 engine == stored C2 "
        "feature_rows for every PROJECT_TRAIN row",
    }
    text = json.dumps(report, indent=1, sort_keys=True)
    if argv:
        Path(argv[0]).write_text(text + "\n", encoding="utf-8", newline="\n")
    print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
