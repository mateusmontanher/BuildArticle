"PT2 validation-only selection; the real replay entry point requires the recorded approval."

from __future__ import annotations

import itertools
import json
import sqlite3
import sys
from pathlib import Path

import numpy as np
from p_clone_replay import Arm, Batch, Replay, verify
from p_experimental import PROTOCOL, read, restricted, verify_full
from p_train import dump, losses, predict, summarize

from buildarticle.data.v0.store import PredictionInputs, ValidationEvaluation

UNIT = "one SGD update per student x exact days after observing the entire supervised batch"


def causal_batches(
    rows: list[tuple[str, str, str, int, float]],
) -> list[tuple[str, int, list[int]]]:
    def key(position: int) -> tuple[str, int]:
        return rows[position][1], rows[position][3]

    groups = []
    for (student, index), indices in itertools.groupby(sorted(range(len(rows)), key=key), key):
        positions = list(indices)
        if len({rows[i][4] for i in positions}) != 1:
            raise ValueError("Causal batch contains more than one exact time coordinate")
        groups.append((student, index, positions))
    return groups


def select(
    run: Path,
    authorization: Path,
    *,
    shard: int = 0,
    shards: int = 1,
) -> None:
    approval = read(authorization)
    if (
        approval.get("causal_update_unit") != UNIT
        or approval.get("validation_online_replay") != "AUTHORIZED"
        or not approval.get("researcher_decision_reference")
    ):
        raise PermissionError("Real online replay requires the recorded researcher approval")
    cfg = read(PROTOCOL)
    full = verify_full()
    with PredictionInputs() as inputs:
        ids, values = inputs.numeric_matrix(full["m"], full["h"])
        rows = inputs.db.execute(
            "SELECT snapshot_id,student_id,subject_id,causal_batch_index,days "
            "FROM input_snapshots ORDER BY snapshot_key"
        ).fetchall()
    assert ids == [r[0] for r in rows]
    x = np.asarray(values)
    z = (x - full["mean"]) / full["scale"]
    frozen_p = predict(x, full)
    _, subjects = np.unique([r[2] for r in rows], return_inverse=True)
    _, students = np.unique([r[1] for r in rows], return_inverse=True)
    groups = [
        (Batch(student, index, tuple(ids[i] for i in positions), z[positions]), positions)
        for student, index, positions in causal_batches(rows)
    ]

    candidates = list(itertools.product(cfg["eta"], cfg["lambda"]))
    with ValidationEvaluation() as evaluation:
        # Keep the frozen index in the evaluation harness. The clone receives only the
        # callback result for the current batch, after inserting its predictions.
        target_index = evaluation.h1_targets()

        def observe(batch_ids: tuple[str, ...]) -> dict[str, int]:
            return {sid: target_index[sid] for sid in batch_ids if sid in target_index}

        for eta, shrinkage in candidates[shard::shards]:
            record_path = run / f"val-FULL-eta{eta}-lambda{shrinkage}.json"
            if record_path.exists():
                continue
            arm = Arm(
                "FULL", tuple(full["weights"]), full["intercept"], eta, shrinkage, full["version"]
            )
            replay = Replay(run / f"val-FULL-eta{eta}-lambda{shrinkage}.sqlite3", arm)
            durable = replay.db
            scratch = sqlite3.connect(":memory:", isolation_level=None)
            try:
                # Retain completed snapshots in a private transaction journal and
                # checkpoint the journal on disk without per-batch disk traffic.
                durable.backup(scratch)
                scratch.execute("PRAGMA foreign_keys=ON")
                replay.db = scratch
                p = np.empty(len(ids))
                trajectories = itertools.groupby(groups, key=lambda row: row[0].student)
                for number, (_, trajectory) in enumerate(trajectories, start=1):
                    replay.db.execute("BEGIN IMMEDIATE")
                    try:
                        for batch, positions in trajectory:
                            observed = replay.step(batch, observe)
                            p[positions] = [observed[sid] for sid in batch.snapshots]
                        replay.db.commit()
                    except BaseException:
                        replay.db.rollback()
                        raise
                    if number % 128 == 0:
                        scratch.backup(durable)
                scratch.backup(durable)
                keep = np.array([sid in target_index for sid in ids])
                y = np.array(
                    [target_index[sid] for sid in ids if sid in target_index], dtype=np.float64
                )
                assert len(target_index) == int(keep.sum()) == 354946
                online = losses(p[keep], y, cfg["epsilon"])
                frozen = losses(frozen_p[keep], y, cfg["epsilon"])
                terminal = replay.db.execute(
                    "SELECT j.post FROM batch_journal j JOIN "
                    "(SELECT student,MAX(batch) AS batch FROM batch_journal GROUP BY student) "
                    "USING(student,batch)"
                ).fetchall()
                drift = np.linalg.norm(
                    np.asarray([json.loads(r[0]) for r in terminal])[:, :-1] - full["weights"],
                    axis=1,
                )
                record = {
                    "eta": eta,
                    "lambda": shrinkage,
                    "validation": summarize(online, students[keep], subjects[keep]),
                    "frozen_minus_online_micro": (frozen - online).mean(axis=0).tolist(),
                    "prediction_count": len(p),
                    "target_count": len(y),
                    "drift_quantiles": np.quantile(drift, [0, 0.25, 0.5, 0.75, 1]).tolist(),
                }
                dump(record_path, record)
                print(eta, shrinkage, record["validation"]["micro"], flush=True)
            finally:
                scratch.close()
                durable.close()
    if shards == 1:
        assemble(run)


def assemble(run: Path) -> None:
    cfg = read(PROTOCOL)
    grid = [
        read(run / f"val-FULL-eta{eta}-lambda{shrinkage}.json")
        for eta, shrinkage in itertools.product(cfg["eta"], cfg["lambda"])
    ]
    selected = min(grid, key=lambda r: (r["validation"]["micro"][0], r["eta"], r["lambda"]))
    dump(run / "online_validation.json", {"grid": grid, "selection": selected, "unit": UNIT})


if __name__ == "__main__":
    run = restricted(Path(sys.argv[1]))
    if len(sys.argv) == 2:
        dump(run / "synthetic_replay_qa.json", verify(run / "synthetic_replay.sqlite3"))
    elif sys.argv[2] == "--assemble":
        assemble(run)
    elif len(sys.argv) == 5:
        shard, shards = map(int, sys.argv[3:5])
        if shards <= 0 or not 0 <= shard < shards:
            raise ValueError("Invalid validation shard")
        select(run, restricted(Path(sys.argv[2])), shard=shard, shards=shards)
    else:
        select(run, restricted(Path(sys.argv[2])))
