"PT1 train-only feature ablations and development-set feasibility."

from __future__ import annotations

import json
import platform
import sys
from pathlib import Path
from typing import Any

import numpy as np
from p_integrity import sha
from p_science import bootstrap
from p_train import CONFIG, ROOT, dump, fit, losses, predict, project, summarize, training_rows

from buildarticle.data.v0.store import ObservableHistory, PredictionInputs, ValidationEvaluation

PROTOCOL = ROOT / "configs/p_experimental_v1.json"
BASE = ROOT / "runs/p-m2m3-final-v1"
FULL_SHA = "9ed355c359c9f63c6ef9fd23ca3b195529f78ae10de50cd083ec87a29852cd19"
BUNDLE_SHA = "b48a0c8410b69ff3257fcbf1e005a15eaa30dda63843842759462e25afd8fcc7"


def read(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def restricted(path: Path) -> Path:
    path = path.resolve()
    if ROOT / "runs" not in path.parents:
        raise ValueError("Experimental evidence is restricted to the local runs tree")
    return path


def verify_full() -> dict[str, Any]:
    model = BASE / "model.json"
    manifest = read(BASE / "model_manifest.json")
    if sha(model) != FULL_SHA or manifest["model_sha256"] != FULL_SHA:
        raise ValueError("Frozen FULL fingerprint disagrees")
    if sha(BASE / "P_TRAINING_VALIDATION_AUDIT_BUNDLE.zip") != BUNDLE_SHA:
        raise ValueError("Previous audit bundle fingerprint disagrees")
    value: dict[str, Any] = read(model)
    return value


def train(out: Path, protocol: dict[str, Any]) -> dict[str, list[int]]:
    full = verify_full()
    config = read(CONFIG)
    previous = read(ROOT / "data/manifests/c2_dataset_manifest_v1.json")
    m, h, c = (protocol["fit"][k] for k in ("m", "h", "C"))
    if (m, h, c) != (full["m"], full["h"], full["C"]):
        raise ValueError("Experimental fit differs from frozen FULL")
    x, y, counters = training_rows()
    x = project(x, counters, m, h)
    cols = {
        arm: [full["feature_order"].index(f) for f in features]
        for arm, features in protocol["features"].items()
    }
    evidence: dict[str, Any] = {
        "FULL": {
            "original": "runs/p-m2m3-final-v1/model.json",
            "sha256": FULL_SHA,
            "feature_order": full["feature_order"],
        }
    }
    for arm, indices in cols.items():
        if arm == "FULL":
            continue
        result = fit(x[:, indices], y, c, config)
        if not result["converged"]:
            raise RuntimeError(f"{arm} did not converge")
        np.testing.assert_allclose(result["mean"], np.asarray(full["mean"])[indices], atol=1e-11)
        np.testing.assert_allclose(result["scale"], np.asarray(full["scale"])[indices], atol=1e-11)
        path = out / f"{arm}.json"
        dump(
            path,
            result
            | {
                "arm": arm,
                "feature_order": protocol["features"][arm],
                "class_order": [0, 1],
                "m": m,
                "h": h,
                "C": c,
                "fit_population": "PROJECT_TRAIN",
                "fit_rows": len(y),
                "fit_errors": int(y.sum()),
                "c2_fingerprint": previous["store"]["logical_sha256"],
                "preprocessing": config["preprocessing"],
                "solver": config["solver"],
                "regularization": config["regularization"],
                "weighting": config["weighting"],
                "tolerance": config["tolerance"],
                "max_iterations": config["max_iterations"],
            },
        )
        evidence[arm] = {
            "path": path.name,
            "sha256": sha(path),
            "feature_order": (protocol["features"][arm]),
        }
        print(arm, result["iterations"], result["train_micro"], flush=True)
    dump(
        out / "ablation_manifest.json",
        {
            "checkpoints": evidence,
            "python": platform.python_version(),
            "numpy": np.__version__,
            "full_verified_after": sha(BASE / "model.json") == FULL_SHA,
            "fit_scope": "PROJECT_TRAIN only",
            "config_sha256": sha(PROTOCOL),
        },
    )
    return cols


def validation(
    out: Path,
    columns: dict[str, list[int]],
    protocol: dict[str, Any],
    evidence_name: str = "development_feasibility.json",
) -> None:
    with PredictionInputs() as inputs, ObservableHistory() as observations:
        ids, values = inputs.numeric_matrix(10, 1)
        rows = inputs.db.execute(
            "SELECT snapshot_id,student_id,subject_id,n_outcomes,days "
            "FROM input_snapshots ORDER BY snapshot_key"
        ).fetchall()
        origin = dict(
            observations.db.execute(
                "SELECT student_id, MIN(days) FROM event_ledger GROUP BY student_id"
            )
        )
    assert ids == [r[0] for r in rows]
    x = np.asarray(values)
    predictions = {"A_RAW": x[:, 0]}
    for arm, indices in columns.items():
        model = verify_full() if arm == "FULL" else read(out / f"{arm}.json")
        predictions[arm] = predict(x[:, indices], model)
    with ValidationEvaluation() as evaluation:
        targets = evaluation.h1_targets()
    mask = np.array([sid in targets for sid in ids])
    y = np.array([targets[sid] for sid in ids if sid in targets], dtype=np.float64)
    assert int(mask.sum()) == len(targets) == 354946 and y.sum() == 30277
    _, student = np.unique([r[1] for r in rows], return_inverse=True)
    _, subject = np.unique([r[2] for r in rows], return_inverse=True)
    elapsed = np.asarray([r[4] - origin[r[1]] for r in rows])[mask]
    count = np.asarray([r[3] for r in rows])[mask]
    if np.any(elapsed < 0):
        raise ValueError("Invalid observation origins")
    losses_by_arm = {k: losses(p[mask], y, protocol["epsilon"]) for k, p in predictions.items()}
    historical = {
        "1-4": (count >= 1) & (count <= 4),
        "5-9": (count >= 5) & (count <= 9),
        "10-19": (count >= 10) & (count <= 19),
        "20-49": (count >= 20) & (count <= 49),
        "50+": count >= 50,
        "1-19": (count >= 1) & (count <= 19),
        "20+": count >= 20,
    }
    temporal_index = np.searchsorted(protocol["elapsed_day_upper_bounds"], elapsed)
    temporal = {
        label: temporal_index == i
        for i, label in enumerate(("0-5", ">5-10", ">10-20", ">20-30", ">30"))
    }

    def support(keep: np.ndarray[Any, Any]) -> dict[str, int]:
        return {"rows": int(keep.sum()), "students": len(np.unique(student[mask][keep]))}

    scopes = {"all": np.ones(len(y), dtype=bool), **historical}
    aggregates = {}
    pairs = {
        **{f"{arm}_minus_FULL": (arm, "FULL") for arm in columns if arm.startswith("DROP")},
        "A_RAW_minus_A_ONLY": ("A_RAW", "A_ONLY"),
        "A_ONLY_minus_FULL": ("A_ONLY", "FULL"),
    }
    for label, keep in scopes.items():
        aggregates[label] = {
            "support": support(keep),
            "arms": {
                arm: summarize(value[keep], student[mask][keep], subject[mask][keep])
                for arm, value in losses_by_arm.items()
            },
            "drop_minus_full_micro": {
                arm: (value[keep] - losses_by_arm["FULL"][keep]).mean(axis=0).tolist()
                for arm, value in losses_by_arm.items()
                if arm.startswith("DROP")
            },
            "contrasts": {
                name: {
                    "scores": summarize(delta[keep], student[mask][keep], subject[mask][keep]),
                    "nominal_95": bootstrap(
                        delta[keep], student[mask][keep], subject[mask][keep], protocol["bootstrap"]
                    ),
                }
                for name, (left, right) in pairs.items()
                for delta in (losses_by_arm[left] - losses_by_arm[right],)
            },
        }
    dump(
        out / evidence_name,
        {
            "population": "PROJECT_VALIDATION",
            "test_access": False,
            "snapshots": len(ids),
            "H1_outcomes": len(y),
            "frozen_arms": aggregates,
            "time": {k: support(v) for k, v in temporal.items()},
            "time_history_cross": {
                t: {h: support(tm & hm) for h, hm in historical.items()}
                for t, tm in temporal.items()
            },
            "paired_period_students": len(
                np.intersect1d(student[mask][elapsed <= 20], student[mask][elapsed > 20])
            ),
        },
    )


if __name__ == "__main__":
    output = restricted(Path(sys.argv[1]))
    design = read(PROTOCOL)
    if sys.argv[2:] == ["--recheck-validation"]:
        full_order = verify_full()["feature_order"]
        columns = {
            arm: [full_order.index(f) for f in features]
            for arm, features in design["features"].items()
        }
        validation(output, columns, design, "development_paired.json")
    else:
        output.mkdir(parents=True)
        dump(output / "protocol_draft.json", design)
        validation(output, train(output, design), design)
