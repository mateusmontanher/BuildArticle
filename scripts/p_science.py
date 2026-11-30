"Scientific summaries for the immutable P prediction archive."

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

import numpy as np
from p_train import Float, Int, dump, losses, student_stats

from buildarticle.data.v0.store import PredictionInputs, ValidationEvaluation


def calibrate(p: Float, y: Float, student: Int, epsilon: float) -> list[dict[str, Any]]:
    edges = np.unique(np.quantile(p, np.linspace(0, 1, 11)))
    bins = np.searchsorted(edges[1:-1], p, side="right")
    result = []
    for group in np.unique(bins):
        keep = bins == group
        values, outcomes = p[keep], y[keep]
        score = losses(values, outcomes, epsilon)
        result.append(
            {
                "min_p": float(values.min()),
                "max_p": float(values.max()),
                "n": len(values),
                "students": len(np.unique(student[keep])),
                "mean_p": float(values.mean()),
                "observed": float(outcomes.mean()),
                "gap": float(values.mean() - outcomes.mean()),
                "sum_p": float(values.sum()),
                "sum_y": float(outcomes.sum()),
                "loss_sums": score.sum(axis=0).tolist(),
                "metrics": score.mean(axis=0).tolist(),
            }
        )
    return result


def bootstrap(values: Float, student: Int, subject: Int, config: dict[str, Any]) -> dict[str, Any]:
    micro, macro = student_stats(values, student, subject)
    supported = micro[:, 0] > 0
    micro, macro = micro[supported], macro[supported]
    rng = np.random.default_rng(config["seed"])
    sample = rng.integers(len(micro), size=(config["replicates"], len(micro)))
    totals = micro[sample].sum(axis=1)
    distribution = totals[:, 1:] / totals[:, :1]
    macro_distribution = macro[sample].mean(axis=1)
    return {
        "micro": np.quantile(distribution, [0.025, 0.975], axis=0).T.tolist(),
        "macro": np.quantile(macro_distribution, [0.025, 0.975], axis=0).T.tolist(),
        "students": len(micro),
        "exploratory": len(micro) < 30,
    }


def main() -> None:
    out = Path(sys.argv[1])
    config = json.loads((out / "configuration.json").read_text())
    eps = config["epsilon"]
    primary = json.loads((out / "primary.json").read_text())
    with PredictionInputs() as inputs:
        rows = inputs.db.execute(
            "SELECT snapshot_id,student_id,subject_id,n_outcomes,n_exposures,v_raw,t_raw,"
            "causal_batch_index,event_id,n_imputed_response_times,history_status,"
            "n_response_times,sum_response_times FROM input_snapshots ORDER BY snapshot_key"
        ).fetchall()
        train_prior = float(inputs.parameters["pi_train"])
    with ValidationEvaluation() as evaluation:
        targets = evaluation.h1_targets()
        status = dict(
            evaluation.db.execute(
                "SELECT a.snapshot_id,h.h10 FROM anchor_targets a JOIN horizon_status h "
                "USING(snapshot_key) WHERE h.rule='SESSION_INDEX_PARTIAL_ORDER_V1'"
            )
        )
    ids = [r[0] for r in rows]
    mask = np.asarray([sid in targets for sid in ids])
    y = np.array([targets[sid] for sid in ids if sid in targets], dtype=np.float64)
    selected = [row for row, keep in zip(rows, mask, strict=True) if keep]
    student_names, student = np.unique([r[1] for r in selected], return_inverse=True)
    subject_names, subject = np.unique([r[2] for r in selected], return_inverse=True)
    with np.load(out / "predictions.npz") as archive:
        np.testing.assert_array_equal(archive["snapshot_id"], ids)
        all_p = archive[primary["selected"]]
        p = all_p[mask]
        alpha = archive[f"alpha-{primary['selected_alpha']}"][mask]
        default = archive["alpha-5"][mask]
        m = json.loads((out / "selected_candidate.json").read_text())["m"]
        matched = archive[f"alpha-{m}"][mask]
    p_loss, a_loss = losses(p, y, eps), losses(alpha, y, eps)
    paired = np.column_stack((p_loss, a_loss, a_loss - p_loss))
    compare = {
        key: {
            "metrics": losses(probs, y, eps).mean(axis=0).tolist(),
            "delta_alpha_minus_P": (losses(probs, y, eps) - p_loss).mean(axis=0).tolist(),
            "relative": (
                (losses(probs, y, eps) - p_loss).sum(axis=0) / losses(probs, y, eps).sum(axis=0)
            ).tolist(),
            "confidence": bootstrap(
                np.column_stack((p_loss, losses(probs, y, eps), losses(probs, y, eps) - p_loss)),
                student,
                subject,
                config["bootstrap"],
            ),
        }
        for key, probs in {"default": default, "matched": matched, "selected": alpha}.items()
    }
    n = np.array([r[3] for r in selected])
    exposure = np.array([r[4] for r in selected])
    v_ok = np.array([r[5] is not None for r in selected])
    t_ok = np.array([r[6] is not None for r in selected])
    # Count distinct preceding supervised exercises across subjects, per student and batch.
    history: dict[tuple[str, int], int] = {}
    counts: dict[str, int] = {}
    last_key: tuple[str, int] | None = None
    batch_events: set[str] = set()
    for row in sorted(selected, key=lambda r: (r[1], r[7])):
        key = (row[1], row[7])
        if key != last_key:
            if last_key is not None:
                counts[last_key[0]] = counts.get(last_key[0], 0) + len(batch_events)
            batch_events.clear()
            history[key] = counts.get(key[0], 0)
            last_key = key
        batch_events.add(row[8])
    total_history = np.array([history[(r[1], r[7])] for r in selected])
    # Long-tail diagnostic threshold is the training-independent descriptive validation p99.
    observed_t = np.array([float(r[6]) if r[6] is not None else -1 for r in selected])
    threshold = float(np.quantile(observed_t[t_ok], 0.99))
    horizon = np.array([status[r[0]] == "COMPLETE" for r in selected])
    groups = {
        "subject": {str(name): subject == i for i, name in enumerate(subject_names)},
        "history_subject": {
            "0": n == 0,
            "1-4": (n >= 1) & (n <= 4),
            "5-9": (n >= 5) & (n <= 9),
            "10-19": (n >= 10) & (n <= 19),
            "20-49": (n >= 20) & (n <= 49),
            "50+": n >= 50,
        },
        "history_student": {
            "0-9": total_history < 10,
            "10-49": (total_history >= 10) & (total_history < 50),
            "50+": total_history >= 50,
        },
        "availability": {
            "V_available": v_ok,
            "V_unavailable": ~v_ok,
            "T_available": t_ok,
            "T_unavailable": ~t_ok,
            "cold_start": n == 0,
            "prior_exposure_only": (exposure > 0) & (n == 0),
            "T_at_or_above_p99": observed_t >= threshold,
            "prior_imputed_duration": np.array([r[9] > 0 for r in selected]),
        },
    }
    strata: dict[str, Any] = {}
    for family, partitions in groups.items():
        strata[family] = {}
        for name, keep in partitions.items():
            if not keep.any():
                strata[family][name] = {"n": 0}
                continue
            a, b = p[keep], y[keep]
            strata[family][name] = {
                "n": len(a),
                "students": len(np.unique(student[keep])),
                "correct": int((1 - b).sum()),
                "errors": int(b.sum()),
                "prevalence": float(b.mean()),
                "mean_p": float(a.mean()),
                "min_p": float(a.min()),
                "max_p": float(a.max()),
                "V_available": int(v_ok[keep].sum()),
                "T_available": int(t_ok[keep].sum()),
                "cold_start": int((n[keep] == 0).sum()),
                "H10_complete": int(horizon[keep].sum()),
                "sums": paired[keep].sum(axis=0).tolist(),
                "means": paired[keep].mean(axis=0).tolist(),
                "calibration": (
                    calibrate(a, b, student[keep], eps)
                    if len(np.unique(student[keep])) >= 30
                    else []
                ),
                "confidence": bootstrap(
                    paired[keep], student[keep], subject[keep], config["bootstrap"]
                ),
            }
    micro, macro = student_stats(paired, student, subject)
    dump(
        out / "student_sufficient_statistics.json",
        {
            "metric_order": ["n", "P_LL", "P_BS", "alpha_LL", "alpha_BS", "delta_LL", "delta_BS"],
            "micro": micro.tolist(),
            "macro_student_means": macro.tolist(),
        },
    )
    sample = np.random.default_rng(config["audit_sample_seed"]).choice(
        len(student_names), 10, replace=False
    )
    # References stay in the restricted run directory. No student identifiers in report tables.
    dump(
        out / "audit_sample_index.json",
        {
            "population": len(student_names),
            "seed": config["audit_sample_seed"],
            "snapshot_ids": [r[0] for r in rows if r[1] in set(student_names[sample])],
        },
    )
    dump(
        out / "scientific.json",
        {
            "comparison": compare,
            "clipping": eps,
            "pi_train": train_prior,
            "strata": strata,
            "student_history_unit": "distinct previously supervised P30 attempts, pre-batch",
            "T_extreme_threshold_seconds": threshold,
            "calibration": {
                "P": calibrate(p, y, student, eps),
                "alpha": calibrate(alpha, y, student, eps),
            },
            "histogram": {
                "edges": np.linspace(0, 1, 21).tolist(),
                "P": np.histogram(all_p, bins=np.linspace(0, 1, 21))[0].tolist(),
                "P_H1": np.histogram(p, bins=np.linspace(0, 1, 21))[0].tolist(),
                "alpha_H1": np.histogram(alpha, bins=np.linspace(0, 1, 21))[0].tolist(),
            },
            "online_status": "CONDITIONAL: no approved pedagogical lesson boundary in SLAM",
        },
    )


if __name__ == "__main__":
    main()
