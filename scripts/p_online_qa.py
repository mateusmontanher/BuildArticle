"Independent scalar audit of stored validation clone updates and online selection."

from __future__ import annotations

import json
import math
import sqlite3
import sys
from contextlib import closing
from pathlib import Path

import numpy as np
from p_experimental import read, restricted, verify_full
from p_train import dump

from buildarticle.data.v0.store import PredictionInputs, ValidationEvaluation


def main(run: Path) -> None:
    grid = read(run / "online_validation.json")
    winning = min(
        grid["grid"], key=lambda row: (row["validation"]["micro"][0], row["eta"], row["lambda"])
    )
    assert len(grid["grid"]) == 9 and winning == grid["selection"]
    base = verify_full()
    eta, penalty = winning["eta"], winning["lambda"]
    path = run / f"val-FULL-eta{eta}-lambda{penalty}.sqlite3"
    with PredictionInputs() as inputs:
        ids, xs = inputs.numeric_matrix(base["m"], base["h"])
    ref = dict(zip(ids, xs, strict=True))
    with ValidationEvaluation() as evaluation:
        targets = evaluation.h1_targets()
    max_error = 0.0
    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)) as db:
        assert db.execute("PRAGMA integrity_check").fetchone() == ("ok",)
        observed = dict(db.execute("SELECT snapshot,p FROM predictions"))
        assert set(observed) == set(ref)
        log_loss = math.fsum(
            -(y * math.log(q) + (1 - y) * math.log1p(-q))
            for sid, y in targets.items()
            for q in (min(1 - 1e-6, max(1e-6, observed[sid])),)
        ) / len(targets)
        brier = math.fsum((observed[sid] - y) ** 2 for sid, y in targets.items()) / len(targets)
        np.testing.assert_allclose(
            [log_loss, brier], winning["validation"]["micro"], atol=2e-12, rtol=0
        )
        journal = db.execute(
            "SELECT student,batch,n_inputs,n_supervised,pre,post,gradient FROM batch_journal "
            "ORDER BY student,batch"
        ).fetchall()
        assert sum(row[3] for row in journal) == len(targets)
        assert sum(row[2] for row in journal) == len(ref)
        previous: dict[str, list[float]] = {}
        sampled = set(np.random.default_rng(20261129).choice(len(journal), 600, replace=False))
        for row_index, (student, batch, n_inputs, n_y, pre, post, gradient) in enumerate(journal):
            w = json.loads(pre)
            post_w = json.loads(post)
            assert w == previous.get(student, [*base["weights"], base["intercept"]])
            previous[student] = post_w
            if row_index not in sampled:
                continue
            projections = []
            result = db.execute(
                "SELECT snapshot,p FROM predictions WHERE student=? AND batch=?", (student, batch)
            ).fetchall()
            assert len(result) == n_inputs
            for sid, p in result:
                z = [
                    (x - mean) / scale
                    for x, mean, scale in zip(ref[sid], base["mean"], base["scale"], strict=True)
                ]
                margin = math.fsum(a * b for a, b in zip(w[:-1], z, strict=True)) + w[-1]
                q = (
                    1 / (1 + math.exp(-margin))
                    if margin >= 0
                    else math.exp(margin) / (1 + math.exp(margin))
                )
                max_error = max(max_error, abs(p - q))
                if sid in targets:
                    projections.append((q - targets[sid], z))
            assert len(projections) == n_y
            if projections:
                expected = [
                    math.fsum(error * z[j] for error, z in projections) / n_y
                    + penalty * (w[j] - base["weights"][j])
                    for j in range(len(w) - 1)
                ] + [math.fsum(error for error, _ in projections) / n_y]
                np.testing.assert_allclose(json.loads(gradient), expected, atol=2e-12, rtol=0)
                np.testing.assert_allclose(
                    post_w,
                    [x - eta * g for x, g in zip(w, expected, strict=True)],
                    atol=2e-12,
                    rtol=0,
                )
            else:
                assert post_w == w and gradient is None
        assert len(previous) == 519 and max_error < 2e-12
    dump(
        run / "online_independent_qa.json",
        {
            "status": "PASS",
            "validated_batches": len(journal),
            "scalar_audited_batches": len(sampled),
            "prediction_max_absolute_error": max_error,
            "reproduced_LL": log_loss,
            "reproduced_Brier": brier,
            "validation_only": True,
            "tolerance": 2e-12,
        },
    )


if __name__ == "__main__":
    main(restricted(Path(sys.argv[1])))
