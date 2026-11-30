"M2/M3 global P training. Restricted outputs go beneath the ignored runs tree."

from __future__ import annotations

import importlib.metadata
import itertools
import json
import os
import platform
import shutil
import sys
import time
from pathlib import Path
from typing import Any

import numpy as np
from numpy.typing import NDArray

from buildarticle.data.c2.store import C2Store
from buildarticle.data.v0.store import PredictionInputs, ValidationEvaluation

Float = NDArray[np.float64]
Int = NDArray[np.int64]
ROOT = Path(__file__).resolve().parents[1]
CONFIG = ROOT / "configs/p_training_v1.json"


def dump(path: Path, data: Any) -> None:
    with path.open("x", encoding="utf-8", newline="\n") as handle:
        json.dump(data, handle, indent=2, allow_nan=False)
        handle.write("\n")


def peak_working_set() -> int | None:
    if sys.platform != "win32":
        return None
    import ctypes
    from ctypes import wintypes

    class ProcessMemoryCounters(ctypes.Structure):
        _fields_ = [
            ("cb", wintypes.DWORD),
            ("page_faults", wintypes.DWORD),
            ("peak_working_set", ctypes.c_size_t),
            ("working_set", ctypes.c_size_t),
            ("quota_paged_peak", ctypes.c_size_t),
            ("quota_paged", ctypes.c_size_t),
            ("quota_nonpaged_peak", ctypes.c_size_t),
            ("quota_nonpaged", ctypes.c_size_t),
            ("pagefile", ctypes.c_size_t),
            ("pagefile_peak", ctypes.c_size_t),
        ]

    get_process = ctypes.windll.kernel32.GetCurrentProcess
    get_process.restype = wintypes.HANDLE
    get_memory = ctypes.windll.psapi.GetProcessMemoryInfo
    get_memory.argtypes = [wintypes.HANDLE, ctypes.POINTER(ProcessMemoryCounters), wintypes.DWORD]
    counters = ProcessMemoryCounters()
    counters.cb = ctypes.sizeof(counters)
    if not get_memory(get_process(), ctypes.byref(counters), counters.cb):
        raise OSError("GetProcessMemoryInfo failed")
    return int(counters.peak_working_set)


def sigmoid(value: Float) -> Float:
    return np.exp(-np.logaddexp(0.0, -value))


def losses(p: Float, y: Float, eps: float) -> Float:
    q = np.clip(p, eps, 1 - eps)
    return np.column_stack((-y * np.log(q) - (1 - y) * np.log1p(-q), (p - y) ** 2))


def training_rows() -> tuple[Float, Float, Float]:
    with C2Store() as store:
        rows = np.asarray(
            store.db.execute(
                "SELECT x.alpha,x.e_star,x.v,x.t,y.y,f.n_errors,f.n_outcomes,"
                "COALESCE(f.delta_days,0),s.prior_loso FROM model_rows r "
                "JOIN model_x x USING(row_id) JOIN model_y y USING(row_id) "
                "JOIN feature_rows f USING(student_id,event_id,subject_id) "
                "JOIN student_prior s USING(student_id) "
                "WHERE f.project_partition='PROJECT_TRAIN' ORDER BY r.row_id"
            ).fetchall(),
            dtype=np.float64,
        )
        published_rows = store.db.execute("SELECT count(*) FROM model_y").fetchone()[0]
    if len(rows) != published_rows or len(rows) != 1291189 or rows[:, 4].sum() != 110244:
        raise ValueError("Training projection failed frozen population reconciliation")
    x, y, counters = rows[:, :4].copy(), rows[:, 4].copy(), rows[:, 5:].copy()
    np.testing.assert_allclose(project(x, counters, 5, 7), x, atol=5e-16, rtol=0)
    return x, y, counters


def project(x: Float, counters: Float, m: int, h: int) -> Float:
    errors, observations, delta, prior = counters.T
    result = x.copy()
    result[:, 0] = (errors + m * prior) / (observations + m)
    result[:, 1] = 1 - np.exp2(-delta / h)
    return result


def fit(x: Float, y: Float, c: float, config: dict[str, Any]) -> dict[str, Any]:
    started = time.perf_counter()
    mean, variance = x.mean(axis=0), x.var(axis=0)
    scale = np.where(variance == 0, 1.0, np.sqrt(variance))
    z = np.column_stack(((x - mean) / scale, np.ones(len(x))))
    dimensions = x.shape[1]
    penalty = np.array([1 / (len(x) * c)] * dimensions + [0.0])
    w = np.zeros(dimensions + 1)
    prevalence = y.mean()
    w[-1] = np.log(prevalence / (1 - prevalence))

    def objective(weights: Float) -> float:
        score = z @ weights
        return float(np.logaddexp(0, (1 - 2 * y) * score).mean() + np.dot(penalty, weights**2) / 2)

    value = objective(w)
    for iteration in range(config["max_iterations"] + 1):
        p = sigmoid(z @ w)
        gradient = (z.T @ (p - y)) / len(x) + penalty * w
        residual = float(np.linalg.norm(gradient, ord=np.inf))
        if residual <= config["tolerance"] or iteration == config["max_iterations"]:
            break
        hessian = (z.T @ (z * (p * (1 - p))[:, None])) / len(x) + np.diag(penalty)
        step = np.linalg.solve(hessian, gradient)
        decrement = float(gradient @ step)
        for backtracks in range(40):
            fraction = 0.5**backtracks
            candidate = w - fraction * step
            proposed = objective(candidate)
            if proposed <= value - 1e-4 * fraction * decrement + 1e-15:
                w, value = candidate, proposed
                break
        else:
            raise RuntimeError("Newton line search failed")
    return {
        "mean": mean.tolist(),
        "variance": variance.tolist(),
        "scale": scale.tolist(),
        "weights": w[:-1].tolist(),
        "intercept": float(w[-1]),
        "iterations": iteration,
        "gradient_inf_norm": residual,
        "converged": residual <= config["tolerance"],
        "objective_per_row": value,
        "train_micro": losses(p, y, config["epsilon"]).mean(axis=0).tolist(),
        "fit_seconds": time.perf_counter() - started,
        "process_peak_working_set_bytes": peak_working_set(),
    }


def predict(x: Float, model: dict[str, Any]) -> Float:
    return sigmoid(((x - model["mean"]) / model["scale"]) @ model["weights"] + model["intercept"])


def grouped(values: Float, group: Int, size: int) -> Float:
    return np.column_stack([np.bincount(group, weights=v, minlength=size) for v in values.T])


def student_stats(values: Float, students: Int, subjects: Int) -> tuple[Float, Float]:
    n = int(np.max(students)) + 1
    k = int(np.max(subjects)) + 1
    pair = students * k + subjects
    counts = np.bincount(pair, minlength=n * k).reshape(n, k)
    totals = grouped(values, pair, n * k).reshape(n, k, -1)
    averages = totals / np.maximum(counts[..., None], 1)
    macro = averages.sum(axis=1) / np.maximum((counts > 0).sum(axis=1)[:, None], 1)
    micro = grouped(np.column_stack((np.ones(len(values)), values)), students, n)
    return micro, macro


def summarize(values: Float, students: Int, subjects: Int) -> dict[str, Any]:
    micro, macro = student_stats(values, students, subjects)
    return {
        "micro": values.mean(axis=0).tolist(),
        "macro": macro[micro[:, 0] > 0].mean(axis=0).tolist(),
    }


def main() -> None:
    started = time.perf_counter()
    disk_at_start = shutil.disk_usage(ROOT).free
    out = Path(sys.argv[1]).resolve()
    if ROOT / "runs" not in out.parents:
        raise ValueError("Output must be under the restricted, ignored runs directory")
    out.mkdir(parents=True)
    config = json.loads(CONFIG.read_text(encoding="utf-8"))
    dump(out / "configuration.json", config)
    dump(
        out / "environment.json",
        {
            "python": platform.python_version(),
            "platform": platform.platform(),
            "packages": sorted(
                (d.metadata["Name"], d.version) for d in importlib.metadata.distributions()
            ),
            "numpy": np.__version__,
            "blas": np.show_config(mode="dicts"),
            "threads": {k: os.environ.get(k) for k in ("OPENBLAS_NUM_THREADS", "OMP_NUM_THREADS")},
        },
    )
    x, train_y, counters = training_rows()
    grid: list[dict[str, Any]] = []
    for m, h, c in itertools.product(config["m"], config["h"], config["C"]):
        train_x = project(x, counters, m, h)
        record = {"id": f"m{m}-h{h}-c{c}", "m": m, "h": h, "C": c}
        try:
            record.update(fit(train_x, train_y, c, config))
        except (ArithmeticError, ValueError, RuntimeError, np.linalg.LinAlgError) as exc:
            record.update(converged=False, failure=str(exc))
        grid.append(record)
        print(record["id"], record.get("iterations"), record["converged"], flush=True)
    dump(out / "fits.json", grid)
    del x, train_y, counters, train_x
    predictions: dict[str, Float] = {}
    baseline: dict[int, Float] = {}
    with PredictionInputs() as inputs:
        metadata = inputs.db.execute(
            "SELECT snapshot_id,student_id,subject_id,n_outcomes,n_exposures,v_raw,t_raw,"
            "causal_batch_index,event_id,exercise_id,days FROM input_snapshots "
            "ORDER BY snapshot_key"
        ).fetchall()
        ids = [row[0] for row in metadata]
        if len(ids) != 372258 or len(set(ids)) != len(ids):
            raise ValueError("Unexpected input snapshot coverage or duplicated identities")
        for m, h in itertools.product(config["m"], config["h"]):
            numeric_ids, values = inputs.numeric_matrix(m, h)
            if numeric_ids != ids:
                raise ValueError("V0 numeric and input identities disagree")
            validation_x = np.asarray(values)
            baseline[m] = validation_x[:, 0].copy()
            for record in grid:
                if (record["m"], record["h"]) == (m, h) and "weights" in record:
                    predictions[record["id"]] = predict(validation_x, record)
        if not all(np.isfinite(p).all() for p in predictions.values()):
            raise ValueError("Non-finite predictions")
    np.savez(
        out / "predictions.npz",
        allow_pickle=False,
        snapshot_id=np.asarray(ids),
        **predictions,
        **{f"alpha-{m}": p for m, p in baseline.items()},
    )
    with ValidationEvaluation() as evaluation:
        targets = evaluation.h1_targets()
    mask = np.asarray([sid in targets for sid in ids])
    y = np.asarray([targets[sid] for sid in ids if sid in targets], dtype=np.float64)
    if int(mask.sum()) != len(targets) or len(y) != 354946 or y.sum() != 30277:
        raise ValueError("Validation target identity/label reconciliation failed")
    students, student_index = np.unique([row[1] for row in metadata], return_inverse=True)
    subjects, subject_index = np.unique([row[2] for row in metadata], return_inverse=True)
    if len(students) != 519 or len(subjects) != 22:
        raise ValueError("Unexpected student or subject population")
    uv, cv = student_index[mask], subject_index[mask]
    eps = config["epsilon"]
    for record in grid:
        if record["id"] in predictions:
            p = predictions[record["id"]][mask]
            record.update(
                validation=summarize(losses(p, y, eps), uv, cv),
                coverage={"predictions": len(ids), "H1": len(y)},
                mean_prediction=float(p.mean()),
            )
    dump(out / "grid.json", grid)
    winner = min(
        (r for r in grid if r["converged"]),
        key=lambda r: (r["validation"]["micro"][0], r["m"], r["h"], r["C"]),
    )
    baseline_results = {m: summarize(losses(p[mask], y, eps), uv, cv) for m, p in baseline.items()}
    best_m = min(baseline_results, key=lambda m: (baseline_results[m]["micro"][0], m))
    raw = np.asarray(winner["weights"]) / winner["scale"]
    winner.update(
        raw_weights=raw.tolist(),
        raw_intercept=float(winner["intercept"] - raw @ winner["mean"]),
        feature_order=config["features"],
        version=config["version"],
        preprocessing_version="c2-fills-train-standardization-v1",
    )
    dump(out / "selected_candidate.json", winner)
    dump(
        out / "primary.json",
        {
            "metric_order": config["metrics"],
            "selected": winner["id"],
            "selected_alpha": best_m,
            "alpha": baseline_results,
            "P": winner["validation"],
            "prevalence": float(y.mean()),
            "input_snapshots": len(ids),
            "targets": len(y),
            "exposure_only": len(ids) - len(y),
            "seconds": time.perf_counter() - started,
            "process_peak_working_set_bytes": peak_working_set(),
            "free_disk_at_start_bytes": disk_at_start,
            "free_disk_at_end_bytes": shutil.disk_usage(ROOT).free,
        },
    )
    print(winner["id"], winner["validation"], "best alpha", best_m, flush=True)


if __name__ == "__main__":
    main()
