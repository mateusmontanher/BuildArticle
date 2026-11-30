"Check reserved predictions independently and select restricted audit trajectories."

from __future__ import annotations

import json
import math
import sqlite3
import sys
from contextlib import closing
from pathlib import Path
from typing import Any

import numpy as np
from p_experimental import read, restricted
from p_integrity import sha
from p_train import dump

from buildarticle.data.v0.store import ObservableHistory, PredictionInputs, ValidationEvaluation


def main(run: Path) -> None:
    directory = run / "project_test_final"
    frozen = read(run / "pt3_freeze.json")
    metrics = read(run / "reserved_metrics.json")
    with PredictionInputs(directory) as inputs:
        rows = inputs.db.execute(
            "SELECT snapshot_id,student_id,subject_id,days FROM input_snapshots "
            "ORDER BY snapshot_key"
        ).fetchall()
    with ObservableHistory(directory) as history:
        origin = dict(
            history.db.execute(
                "SELECT student_id,MIN(days) FROM event_ledger WHERE days IS NOT NULL GROUP BY 1"
            )
        )
    with ValidationEvaluation(directory) as evaluation:
        y = evaluation.h1_targets()
    ids = [r[0] for r in rows]
    students = sorted({r[1] for r in rows})
    sample = set(np.random.default_rng(20261129).choice(students, 10, replace=False))
    dump(
        run / "reserved_sample_index.json",
        {
            "population": len(students),
            "seed": 20261129,
            "snapshot_ids": [row[0] for row in rows if row[1] in sample],
            "access": "RESTRICTED_LOCAL",
        },
    )
    discrepancies = {}
    replay_qa: dict[str, Any] = {}
    eligible_rows = [row for row in rows if row[0] in y]
    u = np.searchsorted(students, [r[1] for r in eligible_rows])
    subjects = np.unique([r[2] for r in rows])
    c = np.searchsorted(subjects, [r[2] for r in eligible_rows])
    group = (u * len(subjects) + c) * 2 + np.asarray(
        [r[3] - origin[r[1]] > 20 for r in eligible_rows], dtype=np.int64
    )
    width = len(students) * len(subjects) * 2
    counts_by_group = np.bincount(group, minlength=width)
    statistics: dict[str, Any] = {}
    with np.load(run / "reserved_predictions.npz", allow_pickle=False) as data:
        assert ids == data["snapshot_id"].tolist()
        assert len(set(ids)) == len(ids) and y.keys() <= set(ids)
        for key, scores in metrics["overall"]["arms"].items():
            p = data[key]
            assert np.isfinite(p).all() and ((p >= 0) & (p <= 1)).all()
            likelihood, square = [], []
            for i, sid in enumerate(ids):
                if sid not in y:
                    continue
                label = y[sid]
                prob = float(p[i])
                clipped = max(1e-6, min(1 - 1e-6, prob))
                likelihood.append(-math.log(clipped) if label else -math.log1p(-clipped))
                square.append((prob - label) ** 2)
            observed = [math.fsum(loss) / len(y) for loss in (likelihood, square)]
            error = max(abs(a - b) for a, b in zip(observed, scores["micro"], strict=True))
            assert error < 2e-12
            discrepancies[key] = error
            statistics[key] = np.column_stack(
                [np.bincount(group, weights=loss, minlength=width) for loss in (likelihood, square)]
            ).tolist()
            if not key.endswith("_ONLINE"):
                continue
            arm = key.removesuffix("_ONLINE")
            path = run / "reserved_replay" / f"{arm}.sqlite3"
            with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)) as db:
                assert db.execute("PRAGMA integrity_check").fetchone() == ("ok",)
                p_db = dict(db.execute("SELECT snapshot,p FROM predictions"))
                np.testing.assert_array_equal(p, [p_db[sid] for sid in ids])
                counts = db.execute(
                    "SELECT COUNT(*),SUM(n_inputs),SUM(n_supervised),COUNT(DISTINCT student),"
                    "SUM(n_supervised>0) FROM batch_journal"
                ).fetchone()
                assert counts[1:4] == (len(ids), len(y), 259)
                initial = db.execute(
                    "SELECT pre FROM batch_journal JOIN "
                    "(SELECT student,MIN(batch) batch FROM batch_journal GROUP BY student) "
                    "USING(student,batch)"
                ).fetchall()
                assert len(initial) == 259 and len(set(initial)) == 1
                terminal = db.execute(
                    "SELECT j.post,s.updates FROM batch_journal j JOIN "
                    "(SELECT student,MAX(batch) batch,SUM(n_supervised>0) updates "
                    "FROM batch_journal GROUP BY student) s USING(student,batch)"
                ).fetchall()
                first = np.asarray(json.loads(initial[0][0]))
                last = np.asarray([json.loads(row[0]) for row in terminal])
                drift = np.linalg.norm(last[:, :-1] - first[:-1], axis=1)
                replay_qa[arm] = {
                    "batches": counts[0],
                    "updates": counts[-1],
                    "sha256": sha(path),
                    "checkpoint": frozen["checkpoints"][arm]["sha256"],
                    "parameter_drift_quantiles": np.quantile(
                        drift, [0, 0.25, 0.5, 0.75, 1]
                    ).tolist(),
                    "updates_quantiles": np.quantile(
                        [row[1] for row in terminal], [0, 0.25, 0.5, 0.75, 1]
                    ).tolist(),
                }
    dump(
        run / "reserved_student_subject_sufficient_statistics.json",
        {
            "shape": [len(students), len(subjects), 2],
            "period_order": ["<=20", ">20"],
            "metric_order": ["log_loss", "brier"],
            "subject_order": subjects.tolist(),
            "counts": counts_by_group.tolist(),
            "loss_sums": statistics,
            "access": "RESTRICTED_LOCAL",
        },
    )
    dump(
        run / "reserved_qa.json",
        {
            "status": "PASS",
            "micro_metric_max_error": discrepancies,
            "clones": replay_qa,
            "targets": len(y),
            "snapshots": len(ids),
            "sample_sha256": sha(run / "reserved_sample_index.json"),
        },
    )


if __name__ == "__main__":
    main(restricted(Path(sys.argv[1])))
