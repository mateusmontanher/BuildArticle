"Evaluate frozen predictions against the two stored V0 window policies."

from __future__ import annotations

import itertools
import json
import sys
from collections import Counter
from pathlib import Path
from typing import Any

import numpy as np
from p_science import bootstrap, calibrate
from p_train import Float, dump, losses

from buildarticle.data.v0 import contract
from buildarticle.data.v0.store import ObservableHistory, PredictionInputs, ValidationEvaluation


def collect(
    evaluation: ValidationEvaluation,
    rule: str,
    ids: list[str],
    horizons: list[int],
    adaptive: np.ndarray[Any, Any],
    days: Float,
    causal_batches: np.ndarray[Any, Any],
    items: list[str],
    students: np.ndarray[Any, Any],
    subjects: np.ndarray[Any, Any],
) -> dict[str, np.ndarray[Any, Any]]:
    n = len(ids)
    by_id = {sid: i for i, sid in enumerate(ids)}
    shape = (n, len(horizons) + 1)
    result = {key: np.full(shape, np.nan) for key in ("rate", "days", "batches")}
    result["distinct_items"] = np.zeros(shape, dtype=np.bool_)
    result["nonoverlap"] = np.zeros(shape, dtype=np.bool_)
    result["status"] = np.empty(shape, dtype="<U24")
    records = evaluation.db.execute(
        "SELECT a.snapshot_id,h.h1,h.h2,h.h3,h.h4,h.h5,h.h6,h.h7,h.h8,h.h9,h.h10 "
        "FROM anchor_targets a JOIN horizon_status h USING(snapshot_key) WHERE h.rule=?",
        (rule,),
    )
    members = evaluation.db.execute(
        "SELECT m.snapshot_key,a.snapshot_id,t.snapshot_id,m.pos_hi,t.y "
        "FROM window_members m JOIN anchor_targets a ON a.snapshot_key=m.snapshot_key "
        "JOIN anchor_targets t ON t.snapshot_key=m.member_key "
        "WHERE m.rule=? AND m.role IN ('ANCHOR','ANCHOR_BATCH_SUCCESSOR','SUBSEQUENT') "
        "AND m.pos_hi IS NOT NULL ORDER BY m.snapshot_key",
        (rule,),
    )
    result["status"].fill("MISSING")
    for sid, *status in records:
        i = by_id[sid]
        result["status"][i] = [status[h - 1] for h in (*horizons, int(adaptive[i]))]
    occupied: dict[tuple[int, int, int], set[int]] = {}
    batch_counts = Counter(zip(students, subjects, causal_batches, strict=True))
    last_batch: dict[tuple[int, int, int], int] = {}
    for _, group in itertools.groupby(members, key=lambda r: r[0]):
        rows = list(group)
        i = by_id[rows[0][1]]
        for col, h in enumerate((*horizons, int(adaptive[i]))):
            if result["status"][i, col] != "COMPLETE":
                continue
            selected = [(by_id[sid], y) for _, _, sid, pos, y in rows if pos <= h]
            if len(selected) != h:
                raise ValueError("Horizon membership mismatch")
            indices, outcomes = zip(*selected, strict=True)
            if i not in indices or len(set(indices)) != h:
                raise ValueError("Horizon has duplicate members or no anchor")
            result["rate"][i, col] = sum(outcomes) / h
            result["days"][i, col] = max(days[j] for j in indices) - days[i]
            result["batches"][i, col] = max(causal_batches[j] for j in indices) - causal_batches[i]
            result["distinct_items"][i, col] = len({items[j] for j in indices}) == h
            pair = (int(students[i]), int(subjects[i]))
            key = (*pair, col)
            batch = int(causal_batches[i])
            if batch < last_batch.get(key, batch):
                raise ValueError("Nonoverlap candidates are not in causal batch order")
            last_batch[key] = batch
            seen = occupied.setdefault(key, set())
            if batch_counts[(*pair, batch)] == 1 and seen.isdisjoint(indices):
                result["nonoverlap"][i, col] = True
                seen.update(indices)
    np.testing.assert_array_equal(np.isfinite(result["rate"]), result["status"] == "COMPLETE")
    return result


def main() -> None:
    out = Path(sys.argv[1])
    reserved = sys.argv[2:] == ["--reserved"]
    if reserved:
        cfg = json.loads((out / "pt3_freeze.json").read_text())["protocol"]
        selected, archive = "FULL_FROZEN", "reserved_predictions.npz"
        directory = out / "project_test_final"
    else:
        cfg = json.loads((out / "configuration.json").read_text())
        selected = json.loads((out / "primary.json").read_text())["selected"]
        archive, directory = "predictions.npz", None
    with PredictionInputs(directory) as inputs:
        metadata = inputs.db.execute(
            "SELECT snapshot_id,student_id,subject_id,days,causal_batch_index,event_id "
            "FROM input_snapshots ORDER BY snapshot_key"
        ).fetchall()
    ids = [r[0] for r in metadata]
    days = np.asarray([r[3] for r in metadata])
    batches = np.asarray([r[4] for r in metadata])
    with ObservableHistory(directory) as history:
        prompt_keys = dict(history.db.execute("SELECT event_id,prompt_key FROM event_ledger"))
    items = [prompt_keys[r[5]] for r in metadata]
    _, students = np.unique([r[1] for r in metadata], return_inverse=True)
    _, subjects = np.unique([r[2] for r in metadata], return_inverse=True)
    with np.load(out / archive) as data:
        np.testing.assert_array_equal(ids, data["snapshot_id"])
        p = data[selected]
    with ValidationEvaluation(directory) as evaluation:
        targets = evaluation.h1_targets()
        origin = np.asarray([sid in targets for sid in ids])
        adaptive = np.fromiter(map(contract.adaptive_horizon, p), dtype=np.int64)
        budget = 9 if reserved else round(float(adaptive[origin].mean()))
        horizons = [3, 5, 10, budget]
        labels = ["H3", "H5", "H10", "budget", "adaptive"]
        all_rules = {}
        for rule in sorted(contract.HORIZON_RULES):
            all_rules[rule] = collect(
                evaluation, rule, ids, horizons, adaptive, days, batches, items, students, subjects
            )
            print(rule, "complete", flush=True)
    eps = cfg["epsilon"]

    def compare(mask: np.ndarray[Any, Any], rate: Float) -> dict[str, Any]:
        if not mask.any():
            return {"n": 0}
        loss = losses(p[mask], rate[mask], eps)
        return {
            "n": int(mask.sum()),
            "metrics": loss.mean(axis=0).tolist(),
            "mean_rate": float(rate[mask].mean()),
            "rate_sd": float(rate[mask].std()),
            "bootstrap": bootstrap(loss, students[mask], subjects[mask], cfg["bootstrap"]),
        }

    rules: dict[str, Any] = {}
    statistics: dict[str, Any] = {}
    for rule, data in all_rules.items():
        rule_results: dict[str, Any] = {}
        complete = np.isfinite(data["rate"])
        for col, (label, h) in enumerate(zip(labels, (*horizons, None), strict=True)):
            eligible = complete[:, col]
            rate = data["rate"][:, col]
            actual = adaptive if h is None else np.full(len(p), h)
            values, counts = np.unique(data["status"][:, col], return_counts=True)
            rule_results[label] = {
                "statuses": dict(zip(values.tolist(), counts.tolist(), strict=True)),
                "complete": compare(eligible, rate),
                "outcomes_consumed_mean": float(actual[eligible].mean()),
                "calendar_days_mean": float(data["days"][eligible, col].mean()),
                "causal_batches_mean": float(data["batches"][eligible, col].mean()),
                "calibration": calibrate(p[eligible], rate[eligible], students[eligible], eps),
                "p_le_0_1": compare(eligible & (p <= 0.1), rate),
                "p_ge_0_9": compare(eligible & (p >= 0.9), rate),
                "no_repeated_items": compare(eligible & data["distinct_items"][:, col], rate),
                "nonoverlapping": compare(eligible & data["nonoverlap"][:, col], rate),
            }
            statistics[f"{rule}_{label}_rate"] = rate
            statistics[f"{rule}_{label}_status"] = data["status"][:, col]
        common = complete[:, [1, 3, 4]].all(axis=1)
        common_arms = {
            label: compare(common, data["rate"][:, col])
            | {
                "outcomes_consumed_mean": float(adaptive[common].mean())
                if col == 4
                else horizons[col]
            }
            for label, col in zip(("H5", "budget", "adaptive"), (1, 3, 4), strict=True)
        }
        pair_deltas = {}
        for one, two in itertools.combinations((("H5", 1), ("budget", 3), ("adaptive", 4)), 2):
            left = losses(p[common], data["rate"][common, one[1]], eps)
            right = losses(p[common], data["rate"][common, two[1]], eps)
            delta = right - left
            pair_deltas[f"{two[0]}_minus_{one[0]}"] = {
                "micro": delta.mean(axis=0).tolist(),
                "bootstrap": bootstrap(delta, students[common], subjects[common], cfg["bootstrap"]),
            }
        rule_results["common_H5_budget_adaptive"] = common_arms
        rule_results["common_pair_differences"] = pair_deltas
        rules[rule] = rule_results

    refined = all_rules[contract.HORIZON_RULE]["rate"]
    other = next(v["rate"] for k, v in all_rules.items() if k != contract.HORIZON_RULE)
    matched: dict[str, Any] = {}
    for col, label in enumerate(labels):
        left, right = refined[:, col], other[:, col]
        common = np.isfinite(left) & np.isfinite(right)
        delta = losses(p[common], left[common], eps) - losses(p[common], right[common], eps)
        matched[label] = {
            "refined": compare(common, left),
            "conservative": compare(common, right),
            "difference_refined_minus_conservative": delta.mean(axis=0).tolist(),
            "paired_bootstrap": bootstrap(
                delta, students[common], subjects[common], cfg["bootstrap"]
            ),
        }
    dump(
        out / ("reserved_longitudinal.json" if reserved else "longitudinal.json"),
        {
            "budget": budget,
            "origin_count": int(origin.sum()),
            "mean_requested_horizon": float(adaptive[origin].mean()),
            "adaptive_distribution": np.bincount(adaptive[origin], minlength=11).tolist(),
            "rules": rules,
            "matched_policy": matched,
            "squared_error_target": "observed future error rate",
            "nonoverlap": "greedy by student-subject batch; exclude multiple anchors per batch",
        },
    )
    np.savez_compressed(
        out / ("reserved_horizon_evidence.npz" if reserved else "horizon_evidence.npz"),
        allow_pickle=False,
        snapshot_id=np.asarray(ids),
        **statistics,
    )


if __name__ == "__main__":
    main()
