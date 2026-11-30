"Independent H=1 verifier using scalar arithmetic and isolated frozen inputs."

from __future__ import annotations

import json
import math
import sqlite3
import sys
from collections import defaultdict
from pathlib import Path
from statistics import fmean
from typing import Any

import numpy as np

from buildarticle.data.c2.store import C2Store
from buildarticle.data.v0 import contract
from buildarticle.data.v0.store import PredictionInputs, ValidationEvaluation


def assert_close(observed: float, expected: float, tol: float = 2e-12) -> float:
    difference = abs(observed - expected)
    if not difference <= tol:
        raise AssertionError((observed, expected, tol))
    return difference


def metrics(p: float, y: int) -> tuple[float, float]:
    q = min(max(p, 1e-6), 1 - 1e-6)
    return -(math.log(q) if y else math.log1p(-q)), (p - y) ** 2


def main() -> None:
    out = Path(sys.argv[1])
    replica = Path(sys.argv[2])
    primary = json.loads((out / "primary.json").read_text())
    science = json.loads((out / "scientific.json").read_text())
    model = json.loads((out / "selected_candidate.json").read_text())
    grid = json.loads((out / "grid.json").read_text())
    replica_grid = json.loads((replica / "grid.json").read_text())
    longitudinal = json.loads((out / "longitudinal.json").read_text())
    candidate = min(
        (row for row in grid if row["converged"]),
        key=lambda row: (row["validation"]["micro"][0], row["m"], row["h"], row["C"]),
    )
    assert len(grid) == 27 and candidate["id"] == model["id"]
    assert model["feature_order"] == ["alpha", "e_star", "v", "t"]
    replica_error = 0.0
    for a, b in zip(grid, replica_grid, strict=True):
        assert a["id"] == b["id"] and a["converged"] == b["converged"]
        for key in ("mean", "scale", "variance", "weights", "intercept"):
            error = float(np.max(np.abs(np.asarray(a[key]) - np.asarray(b[key]))))
            if not np.allclose(a[key], b[key], atol=1e-12, rtol=1e-13):
                raise AssertionError((a["id"], key, error))
            replica_error = max(replica_error, error)
    replica_primary = json.loads((replica / "primary.json").read_text())
    assert replica_primary["selected"] == candidate["id"]
    replica_p_error = 0.0
    with np.load(out / "predictions.npz") as actual, np.load(replica / "predictions.npz") as other:
        assert set(actual.files) == set(other.files)
        np.testing.assert_array_equal(actual["snapshot_id"], other["snapshot_id"])
        for key in actual.files:
            if key == "snapshot_id":
                continue
            np.testing.assert_allclose(actual[key], other[key], atol=2e-12, rtol=0)
            replica_p_error = max(replica_p_error, float(np.max(np.abs(actual[key] - other[key]))))
    with C2Store() as train:
        rows = train.db.execute(
            "SELECT AVG(f.project_partition='PROJECT_TRAIN'), COUNT(DISTINCT f.student_id) "
            "FROM feature_rows f"
        ).fetchone()
        assert rows == (1.0, 1815)

    sums: dict[tuple[str, str], list[list[float]]] = defaultdict(lambda: [[], [], [], [], [], []])
    with PredictionInputs() as inputs:
        query_only = False
        try:
            inputs.db.execute("ATTACH DATABASE ':memory:' AS isolated")
        except sqlite3.DatabaseError:
            query_only = True
        assert query_only
        sql = (
            "SELECT s.snapshot_id,s.student_id,s.subject_id,s.n_errors,s.n_outcomes,"
            "s.delta_days,n.v,n.t FROM input_snapshots s "
            "JOIN numeric_snapshots n USING(snapshot_key) ORDER BY snapshot_key"
        )
        records = inputs.db.execute(sql).fetchall()
        prior = inputs.parameters["pi_train"]
    maximum = raw_maximum = alpha_maximum = 0.0
    with ValidationEvaluation() as evaluation, np.load(out / "predictions.npz") as archive:
        ids = archive["snapshot_id"].tolist()
        assert ids == [r[0] for r in records]
        assert len(set(ids)) == len(ids) == 372258
        targets = evaluation.h1_targets()
        p_full, a_full = archive[model["id"]], archive[f"alpha-{primary['selected_alpha']}"]
        for i, (sid, student, subject, errors, n, days, v, t) in enumerate(records):
            x = (
                (errors + model["m"] * prior) / (n + model["m"]),
                1 - 2 ** (-(days or 0) / model["h"]),
                v,
                t,
            )
            score = model["intercept"] + math.fsum(
                (xj - mean) * w / scale
                for xj, mean, w, scale in zip(
                    x, model["mean"], model["weights"], model["scale"], strict=True
                )
            )
            p = 1 / (1 + math.exp(-score))
            raw = model["raw_intercept"] + math.fsum(
                a * b for a, b in zip(x, model["raw_weights"], strict=True)
            )
            maximum = max(maximum, assert_close(p, float(p_full[i])))
            raw_maximum = max(raw_maximum, assert_close(p, 1 / (1 + math.exp(-raw))))
            m = primary["selected_alpha"]
            a = (errors + m * prior) / (n + m)
            alpha_maximum = max(alpha_maximum, assert_close(a, float(a_full[i])))
            if sid in targets:
                y = targets[sid]
                ll, bs = metrics(p, y)
                all_, abs_ = metrics(a, y)
                for col, number in enumerate((ll, bs, all_, abs_, all_ - ll, abs_ - bs)):
                    sums[student, subject][col].append(number)

        with np.load(out / "horizon_evidence.npz") as windows:
            assert windows["snapshot_id"].tolist() == ids
            rows = np.random.default_rng(20261129).choice(len(ids), 240, replace=False)
            checked = 0
            for rule in contract.HORIZON_RULES:
                protocols = (
                    ("H3", 3),
                    ("H5", 5),
                    ("H10", 10),
                    ("adaptive", None),
                    ("budget", longitudinal["budget"]),
                )
                for label, fixed in protocols:
                    statuses = windows[f"{rule}_{label}_status"]
                    rates = windows[f"{rule}_{label}_rate"]
                    for i in rows:
                        h = fixed if fixed is not None else contract.adaptive_horizon(p_full[i])
                        status, members = evaluation.window(ids[i], h, rule)
                        assert status.value == statuses[i]
                        if status.value == "COMPLETE":
                            assert members[0]["member_snapshot_id"] == ids[i]
                            assert_close(sum(int(m["y"]) for m in members) / h, rates[i])
                        else:
                            assert math.isnan(rates[i])
                        checked += 1

    by_student: dict[str, list[tuple[int, list[float]]]] = defaultdict(list)
    for (student, _), columns in sums.items():
        by_student[student].append((len(columns[0]), [math.fsum(c) for c in columns]))
    total = sum(len(cols[0]) for cols in sums.values())
    assert total == 354946
    names = sorted(by_student)
    student_totals = np.asarray(
        [
            [
                sum(n for n, _ in by_student[name]),
                *[math.fsum(values[col] for _, values in by_student[name]) for col in range(6)],
            ]
            for name in names
        ]
    )
    macro = np.asarray(
        [
            [fmean(vals[col] / n for n, vals in by_student[name]) for col in range(6)]
            for name in names
        ]
    )
    total_means = student_totals[:, 1:].sum(axis=0) / total
    np.testing.assert_allclose(total_means[:2], primary["P"]["micro"], atol=2e-12, rtol=0)
    np.testing.assert_allclose(macro.mean(axis=0)[:2], primary["P"]["macro"], atol=2e-12, rtol=0)
    np.testing.assert_allclose(
        total_means[2:4],
        primary["alpha"][str(primary["selected_alpha"])]["micro"],
        atol=2e-12,
        rtol=0,
    )
    draws = np.random.default_rng(20261129).integers(len(names), size=(2000, len(names)))
    multiplicities = np.asarray([np.bincount(row, minlength=len(names)) for row in draws])
    aggregated = multiplicities @ student_totals
    check = science["comparison"]["selected"]["confidence"]
    np.testing.assert_allclose(
        np.quantile(aggregated[:, 1:] / aggregated[:, :1], [0.025, 0.975], axis=0).T,
        check["micro"],
        atol=2e-12,
        rtol=0,
    )
    np.testing.assert_allclose(
        np.quantile(multiplicities @ macro / len(names), [0.025, 0.975], axis=0).T,
        check["macro"],
        atol=2e-12,
        rtol=0,
    )
    result: dict[str, Any] = {
        "status": "PASS",
        "probability_max_abs": maximum,
        "raw_form_max_abs": raw_maximum,
        "alpha_max_abs": alpha_maximum,
        "refit_max_abs": replica_error,
        "refit_prediction_max_abs": replica_p_error,
        "tolerance_metrics": 2e-12,
        "validate_windows_sample_checks": checked,
        "H1_rows": total,
        "selected": candidate["id"],
        "validation_attach_denied": query_only,
        "bootstrap_method": "Student draw multiplicity matrix applied to independent sums",
        "bootstrap_replicates": 2000,
    }
    (out / "independent_qa.json").write_text(json.dumps(result, indent=2) + "\n", encoding="utf8")
    profile = replica_primary | {
        "source": "independent reproduction run",
        "per_fit": [
            {key: row[key] for key in ("id", "fit_seconds", "process_peak_working_set_bytes")}
            for row in replica_grid
        ],
    }
    (out / "runtime_profile.json").write_text(
        json.dumps(profile, indent=2) + "\n", encoding="utf-8"
    )
    print(result, flush=True)


if __name__ == "__main__":
    main()
