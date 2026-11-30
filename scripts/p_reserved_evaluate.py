"Frozen PT3 paired evaluation on the completed reserved population."

from __future__ import annotations

import itertools
import sqlite3
import sys
from pathlib import Path
from typing import Any

import numpy as np
from p_clone_replay import Arm, Batch, Replay
from p_experimental import read, restricted, verify_full
from p_integrity import sha
from p_online_validation import causal_batches
from p_science import bootstrap, calibrate
from p_train import dump, losses, predict, student_stats, summarize

from buildarticle.data.v0.store import ObservableHistory, PredictionInputs, ValidationEvaluation


def main(run: Path) -> None:
    frozen = read(run / "pt3_freeze.json")
    inventory = read(run / "pt4_final_inventory.json")
    if not inventory["final_experiments_allowed"] or inventory["pt3_sha256"] != sha(
        run / "pt3_freeze.json"
    ):
        raise ValueError("Reserved evaluation requires completed preparation bound to PT3")
    config = frozen["protocol"]
    epsilon = config["epsilon"]
    directory = run / "project_test_final"
    with PredictionInputs(directory) as inputs, ObservableHistory(directory) as history:
        ids, numeric = inputs.numeric_matrix(10, 1)
        rows = inputs.db.execute(
            "SELECT snapshot_id,student_id,subject_id,causal_batch_index,days,n_outcomes "
            "FROM input_snapshots ORDER BY snapshot_key"
        ).fetchall()
        origins = dict(
            history.db.execute(
                "SELECT student_id,MIN(days) FROM event_ledger WHERE days IS NOT NULL GROUP BY 1"
            )
        )
        if inputs.meta["project_partition"] != "PROJECT_TEST" or inputs.status != "COMPLETE":
            raise ValueError("Wrong prediction population")
    assert ids == [r[0] for r in rows] and len(ids) == len(set(ids))
    with ValidationEvaluation(directory) as evaluator:
        targets = evaluator.h1_targets()
    assert targets.keys() <= set(ids)
    grouped = causal_batches([row[:5] for row in rows])
    matrix = np.asarray(numeric)
    prediction = {"A_RAW": matrix[:, 0]}
    checkpoints = frozen["checkpoints"]
    journals = run / "reserved_replay"
    journals.mkdir(exist_ok=True)

    def observe(batch_ids: tuple[str, ...]) -> dict[str, int]:
        return {sid: targets[sid] for sid in batch_ids if sid in targets}

    for arm, retained in config["features"].items():
        checkpoint = checkpoints[arm]
        if arm != "FULL" and sha(run / checkpoint["path"]) != checkpoint["sha256"]:
            raise ValueError("Frozen ablation changed")
        model = verify_full() if arm == "FULL" else read(run / checkpoint["path"])
        assert model["feature_order"] == retained
        x = matrix[:, [config["features"]["FULL"].index(key) for key in retained]]
        prediction[f"{arm}_FROZEN"] = predict(x, model)
        z = (x - model["mean"]) / model["scale"]
        replay = Replay(
            journals / f"{arm}.sqlite3",
            Arm(
                arm,
                tuple(model["weights"]),
                model["intercept"],
                frozen["selected_eta"],
                frozen["selected_lambda"],
                checkpoint["sha256"],
            ),
        )
        disk = replay.db
        scratch = sqlite3.connect(":memory:", isolation_level=None)
        try:
            disk.backup(scratch)
            scratch.execute("PRAGMA foreign_keys=ON")
            replay.db = scratch
            online = np.empty(len(ids))
            for number, (_, trajectory) in enumerate(
                itertools.groupby(grouped, key=lambda row: row[0]), start=1
            ):
                scratch.execute("BEGIN IMMEDIATE")
                for student, index, positions in trajectory:
                    batch = Batch(student, index, tuple(ids[i] for i in positions), z[positions])
                    result = replay.step(batch, observe)
                    online[positions] = [result[sid] for sid in batch.snapshots]
                scratch.commit()
                if number % 128 == 0:
                    scratch.backup(disk)
            scratch.backup(disk)
            prediction[f"{arm}_ONLINE"] = online
        finally:
            scratch.close()
            disk.close()
        print(arm, "complete", flush=True)

    np.savez_compressed(
        run / "reserved_predictions.npz",
        allow_pickle=False,
        snapshot_id=np.asarray(ids),
        **prediction,
    )
    mask = np.array([sid in targets for sid in ids])
    target = np.asarray([targets[sid] for sid in ids if sid in targets], dtype=np.float64)
    names, students = np.unique([r[1] for r in rows], return_inverse=True)
    subjects, subject = np.unique([r[2] for r in rows], return_inverse=True)
    assert len(names) == 259 and len(subjects) == 22
    students, subject = students[mask], subject[mask]
    days = np.asarray([r[4] - origins[r[1]] for r in rows])[mask]
    count = np.asarray([r[5] for r in rows])[mask]
    observed = {key: losses(value[mask], target, epsilon) for key, value in prediction.items()}
    historical = {
        "1-4": (count >= 1) & (count <= 4),
        "5-9": (count >= 5) & (count <= 9),
        "10-19": (count >= 10) & (count <= 19),
        "20-49": (count >= 20) & (count <= 49),
        "50+": count >= 50,
        "1-19": (count >= 1) & (count <= 19),
        "20+": count >= 20,
    }
    bins = np.searchsorted(config["elapsed_day_upper_bounds"], days)
    time = dict(
        zip(("0-5", ">5-10", ">10-20", ">20-30", ">30"), (bins == k for k in range(5)), strict=True)
    )
    contrasts = {}
    for arm in config["features"]:
        contrasts[f"{arm}_adaptation"] = observed[f"{arm}_FROZEN"] - observed[f"{arm}_ONLINE"]
        if arm.startswith("DROP"):
            off = observed[f"{arm}_FROZEN"] - observed["FULL_FROZEN"]
            on = observed[f"{arm}_ONLINE"] - observed["FULL_ONLINE"]
            contrasts[f"{arm}_frozen"], contrasts[f"{arm}_online"] = off, on
            contrasts[f"{arm}_interaction"] = on - off
    contrasts["A_RAW_minus_A_ONLY"] = observed["A_RAW"] - observed["A_ONLY_FROZEN"]
    for regime in ("FROZEN", "ONLINE"):
        contrasts[f"A_ONLY_minus_FULL_{regime}"] = (
            observed[f"A_ONLY_{regime}"] - observed[f"FULL_{regime}"]
        )

    def score(keep: np.ndarray[Any, Any], *, intervals: bool = True) -> dict[str, Any]:
        if not keep.any():
            return {"n": 0, "students": 0}
        u, c = students[keep], subject[keep]
        return {
            "n": int(keep.sum()),
            "students": len(np.unique(u)),
            "errors": int(target[keep].sum()),
            "arms": {key: summarize(value[keep], u, c) for key, value in observed.items()},
            "contrasts": {
                key: summarize(value[keep], u, c)
                | (
                    {"nominal_95": bootstrap(value[keep], u, c, config["bootstrap"])}
                    if intervals
                    else {}
                )
                for key, value in contrasts.items()
            },
        }

    def clone_evidence(keep: np.ndarray[Any, Any]) -> dict[str, Any]:
        result = {}
        for arm in config["features"]:
            micro, macro = student_stats(
                contrasts[f"{arm}_adaptation"][keep], students[keep], subject[keep]
            )
            supported = micro[:, 0] > 0
            delta = macro[supported, 0]
            result[arm] = {
                "students": len(delta),
                "improved": int((delta > 1e-12).sum()),
                "worsened": int((delta < -1e-12).sum()),
                "tied": int((np.abs(delta) <= 1e-12).sum()),
                "mean": float(delta.mean()),
                "quantiles": np.quantile(delta, [0, 0.05, 0.25, 0.5, 0.75, 0.95, 1]).tolist(),
                "micro": micro.tolist(),
                "macro": macro.tolist(),
            }
        return result

    all_rows = np.ones(len(target), dtype=bool)
    early = days <= 20

    def paired_change(
        delta: np.ndarray[Any, Any],
        first_mask: np.ndarray[Any, Any],
        last_mask: np.ndarray[Any, Any],
    ) -> dict[str, Any]:
        if not first_mask.any() or not last_mask.any():
            return {"students": 0}
        periods = []
        for period in (first_mask, last_mask):
            totals, macro = student_stats(delta[period], students[period], subject[period])
            padding = ((0, len(names) - len(totals)), (0, 0))
            periods.append((np.pad(totals, padding), np.pad(macro, padding)))
        (before, before_macro), (after, after_macro) = periods
        common = (before[:, 0] > 0) & (after[:, 0] > 0)
        n_common = int(common.sum())
        if not n_common:
            return {"students": 0}
        draw = np.random.default_rng(config["bootstrap"]["seed"]).integers(
            n_common, size=(config["bootstrap"]["replicates"], n_common)
        )
        first, last = before[common][draw].sum(axis=1), after[common][draw].sum(axis=1)
        change = last[:, 1:] / last[:, :1] - first[:, 1:] / first[:, :1]
        macro_change = after_macro[common] - before_macro[common]
        return {
            "students": n_common,
            "micro": (
                after[common, 1:].sum(axis=0) / after[common, 0].sum()
                - before[common, 1:].sum(axis=0) / before[common, 0].sum()
            ).tolist(),
            "macro": macro_change.mean(axis=0).tolist(),
            "micro_nominal_95": np.quantile(change, [0.025, 0.975], axis=0).T.tolist(),
            "macro_nominal_95": np.quantile(
                macro_change[draw].mean(axis=1), [0.025, 0.975], axis=0
            ).T.tolist(),
        }

    dump(
        run / "reserved_clone_statistics.json",
        {
            "all": clone_evidence(all_rows),
            ">20": clone_evidence(days > 20),
        },
    )
    dump(
        run / "reserved_metrics.json",
        {
            "pt3_sha256": inventory["pt3_sha256"],
            "snapshots": len(ids),
            "overall": score(all_rows),
            "paired_late_minus_early": {
                arm: paired_change(contrasts[f"{arm}_adaptation"], early, ~early)
                for arm in config["features"]
            },
            "paired_extensive_minus_intermediate": {
                key: paired_change(delta, historical["1-19"], historical["20+"])
                for key, delta in contrasts.items()
                if key.startswith("DROP")
            },
            "history": {k: score(v) for k, v in historical.items()},
            "time": {
                k: score(v) for k, v in (time | {"<=20": days <= 20, ">20": days > 20}).items()
            },
            "cross": {
                k: {h: score(t & v, intervals=False) for h, v in historical.items()}
                for k, t in time.items()
            },
            "subject": {
                str(s): score(subject == i, intervals=False) for i, s in enumerate(subjects)
            },
            "calibration": {
                k: calibrate(v[mask], target, students, epsilon) for k, v in prediction.items()
            },
        },
    )


if __name__ == "__main__":
    main(restricted(Path(sys.argv[1])))
