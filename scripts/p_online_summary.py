"Complementary validation diagnostics for the selected FULL online model."

from __future__ import annotations

import json
import sqlite3
import sys
from contextlib import closing
from pathlib import Path
from typing import Any

import numpy as np
from p_experimental import PROTOCOL, read, restricted, verify_full
from p_science import bootstrap
from p_train import dump, losses, predict, student_stats, summarize

from buildarticle.data.v0.store import ObservableHistory, PredictionInputs, ValidationEvaluation


def main(run: Path) -> None:
    cfg = read(PROTOCOL)
    selected = read(run / "online_validation.json")["selection"]
    base = verify_full()
    db_path = run / f"val-FULL-eta{selected['eta']}-lambda{selected['lambda']}.sqlite3"
    with closing(sqlite3.connect(db_path.resolve().as_uri() + "?mode=ro", uri=True)) as db:
        predictions = dict(db.execute("SELECT snapshot,p FROM predictions"))
        terminal = db.execute(
            "SELECT a.student,a.post,b.n FROM batch_journal a JOIN "
            "(SELECT student,MAX(batch) batch,SUM(n_supervised>0) n "
            "FROM batch_journal GROUP BY student) b USING(student,batch)"
        ).fetchall()
    with PredictionInputs() as inputs, ObservableHistory() as obs:
        ids, x = inputs.numeric_matrix(base["m"], base["h"])
        rows = inputs.db.execute(
            "SELECT snapshot_id,student_id,subject_id,days,n_outcomes FROM input_snapshots "
            "ORDER BY snapshot_key"
        ).fetchall()
        origin = dict(
            obs.db.execute(
                "SELECT student_id,MIN(days) FROM event_ledger WHERE days IS NOT NULL GROUP BY 1"
            )
        )
    with ValidationEvaluation() as evaluation:
        targets = evaluation.h1_targets()
    if set(ids) != predictions.keys() or ids != [r[0] for r in rows]:
        raise ValueError("Replay predictions do not reconcile with V0 snapshot identity")
    keep = np.array([sid in targets for sid in ids])
    y = np.asarray([targets[sid] for sid in ids if sid in targets], dtype=np.float64)
    deltas = losses(predict(np.asarray(x)[keep], base), y, cfg["epsilon"]) - losses(
        np.asarray([predictions[sid] for sid in ids if sid in targets]), y, cfg["epsilon"]
    )
    students, u = np.unique([r[1] for r in rows], return_inverse=True)
    _, c = np.unique([r[2] for r in rows], return_inverse=True)
    days = np.asarray([r[3] - origin[r[1]] for r in rows])[keep]
    n_history = np.asarray([r[4] for r in rows])[keep]
    u, c = u[keep], c[keep]

    def evaluate(mask: np.ndarray[Any, Any]) -> dict[str, Any]:
        if not mask.any():
            return {"outcomes": 0, "students": 0}
        micro, macro = student_stats(deltas[mask], u[mask], c[mask])
        available = micro[:, 0] > 0
        individual_ll = macro[available, 0]
        tolerance = 1e-12
        return {
            "outcomes": int(mask.sum()),
            "students": int(available.sum()),
            "frozen_minus_online": summarize(deltas[mask], u[mask], c[mask]),
            "nominal_95": bootstrap(deltas[mask], u[mask], c[mask], cfg["bootstrap"]),
            "student_macro_LL": {
                "mean": float(individual_ll.mean()),
                "quantiles": np.quantile(
                    individual_ll, [0, 0.05, 0.25, 0.5, 0.75, 0.95, 1]
                ).tolist(),
                "improved": int((individual_ll > tolerance).sum()),
                "deteriorated": int((individual_ll < -tolerance).sum()),
                "unchanged_within_1e_12": int((np.abs(individual_ll) <= tolerance).sum()),
            },
        }

    masks = {"all": np.ones(len(y), dtype=bool), "<=20": days <= 20, ">20": days > 20}
    time = np.searchsorted(cfg["elapsed_day_upper_bounds"], days)
    labels = ("0-5", ">5-10", ">10-20", ">20-30", ">30")
    histories = {"1-19": (n_history >= 1) & (n_history <= 19), "20+": n_history >= 20}
    repeated = []
    for cut in (days <= 20, days > 20):
        totals, averages = student_stats(deltas[cut], u[cut], c[cut])
        padding = ((0, len(students) - len(totals)), (0, 0))
        repeated.append((np.pad(totals, padding), np.pad(averages, padding)))
    (early, early_macro), (late, late_macro) = repeated
    common = (early[:, 0] > 0) & (late[:, 0] > 0)
    samples = np.random.default_rng(cfg["bootstrap"]["seed"]).integers(
        int(common.sum()), size=(cfg["bootstrap"]["replicates"], int(common.sum()))
    )
    early_draws = early[common][samples].sum(axis=1)
    late_draws = late[common][samples].sum(axis=1)
    change = late_draws[:, 1:] / late_draws[:, :1] - early_draws[:, 1:] / early_draws[:, :1]
    macro_change = (late_macro[common] - early_macro[common])[samples].mean(axis=1)
    drift = np.asarray([json.loads(row[1]) for row in terminal])
    assert len(terminal) == len(students)
    dump(
        run / "online_diagnostics.json",
        {
            "population": "PROJECT_VALIDATION",
            "model": "FULL",
            "chosen": selected,
            "metric_order": cfg["metrics"],
            "overall_and_day20": {key: evaluate(mask) for key, mask in masks.items()},
            "day_intervals": {key: evaluate(time == i) for i, key in enumerate(labels)},
            "history": {key: evaluate(mask) for key, mask in histories.items()},
            "cross": {
                key: {h: evaluate((time == i) & hm) for h, hm in histories.items()}
                for i, key in enumerate(labels)
            },
            "paired_late_minus_early": {
                "students": int(common.sum()),
                "micro": (
                    late[common, 1:].sum(axis=0) / late[common, :1].sum()
                    - early[common, 1:].sum(axis=0) / early[common, :1].sum()
                ).tolist(),
                "macro": (late_macro[common] - early_macro[common]).mean(axis=0).tolist(),
                "micro_nominal_95": np.quantile(change, [0.025, 0.975], axis=0).T.tolist(),
                "macro_nominal_95": np.quantile(macro_change, [0.025, 0.975], axis=0).T.tolist(),
            },
            "drift_norm_quantiles": np.quantile(
                np.linalg.norm(drift[:, :-1] - base["weights"], axis=1), [0, 0.25, 0.5, 0.75, 1]
            ).tolist(),
            "updates_quantiles": np.quantile(
                [r[2] for r in terminal], [0, 0.25, 0.5, 0.75, 1]
            ).tolist(),
        },
    )


if __name__ == "__main__":
    main(restricted(Path(sys.argv[1])))
