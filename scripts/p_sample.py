"Reconstruct sampled validation trajectories inside the restricted run directory."

from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path
from typing import Any

import numpy as np
from p_train import dump

from buildarticle.data.v0 import contract
from buildarticle.data.v0.store import PredictionInputs, ValidationEvaluation


def main() -> None:
    out = Path(sys.argv[1])
    sample = json.loads((out / "audit_sample_index.json").read_text())
    model = json.loads((out / "selected_candidate.json").read_text())
    chosen = set(sample["snapshot_ids"])
    with PredictionInputs() as inputs:
        ids, all_x = inputs.numeric_matrix(model["m"], model["h"])
        fields = (
            "snapshot_id,student_id,subject_id,causal_batch_index,days,n_errors,"
            "n_outcomes,n_exposures,delta_days,v_availability_reason,t_availability_reason,"
            "t_raw"
        )
        rows = inputs.db.execute(f"SELECT {fields} FROM input_snapshots ORDER BY snapshot_key")
        cases: dict[str, str] = {}
        selected: dict[str, dict[str, Any]] = {}
        seen: set[tuple[str, str, int]] = set()
        with np.load(out / "predictions.npz") as archive:
            assert archive["snapshot_id"].tolist() == ids
            p_values = archive[model["id"]]
        audited_students = set()
        for i, row in enumerate(rows):
            sid, student, subject, batch, day, e, n, exposure, dt, vs, ts, t = row
            assert ids[i] == sid
            conditions = {
                "cold_start": n == 0,
                "V_UNAVAILABLE": vs != "AVAILABLE" and n >= 2,
                "T_UNAVAILABLE": t is None,
                "extreme_T": t is not None and t >= 10000,
                "same_causal_batch": (student, subject, batch) in seen,
            }
            seen.add((student, subject, batch))
            for name, matches in conditions.items():
                if matches:
                    cases.setdefault(name, sid)
            if sid in chosen:
                audited_students.add(student)
            if sid in chosen or sid in cases.values():
                selected[sid] = {
                    "student": student,
                    "subject": subject,
                    "batch": batch,
                    "days": day,
                    "n_errors": e,
                    "n_outcomes": n,
                    "n_exposures": exposure,
                    "delta_days": dt,
                    "v_status": vs,
                    "t_status": ts,
                    "x": all_x[i],
                    "z": [
                        (x - m) / s
                        for x, m, s in zip(all_x[i], model["mean"], model["scale"], strict=True)
                    ],
                    "p": float(p_values[i]),
                }
    assert len(audited_students) == 10 and chosen <= selected.keys()

    # The sample is local-only, so pseudonyms are useful for linking across JSON files.
    def alias(value: str) -> str:
        return hashlib.sha256(f"p-audit-v1:{value}".encode()).hexdigest()[:24]

    outcomes = {}
    window_records: dict[str, Any] = {}
    with ValidationEvaluation() as evaluation:
        for sid, record in selected.items():
            target = evaluation.target(sid)
            outcomes[alias(sid)] = {"status": target["target_status"], "y": target["y"]}
            by_rule = {}
            for rule in contract.HORIZON_RULES:
                by_h = {}
                for h in {1, 3, 5, 10, contract.adaptive_horizon(record["p"])}:
                    status, members = evaluation.window(sid, h, rule)
                    by_h[str(h)] = {
                        "status": status.value,
                        "members": [alias(m["member_snapshot_id"]) for m in members],
                    }
                by_rule[rule] = by_h
            window_records[alias(sid)] = by_rule
            record["student"] = alias(record["student"])
            if target["y"] is None:
                cases.setdefault("exposure_only", sid)
            h10 = [v["10"]["status"] for v in by_rule.values()]
            if "COMPLETE" in h10:
                cases.setdefault("H10_complete", sid)
            if "INCOMPLETE_HORIZON" in h10:
                cases.setdefault("H10_incomplete", sid)
            if h10[0] != h10[1]:
                cases.setdefault("ordering_disagreement", sid)
    folder = out / "audit_sample_restricted"
    folder.mkdir()
    dump(
        folder / "inputs_and_predictions.json",
        {
            "seed": sample["seed"],
            "population": sample["population"],
            "sampled_students": 10,
            "sampled_snapshots": len(chosen),
            "model_version": model["version"],
            "configuration": model["id"],
            "features": model["feature_order"],
            "diagnostics": {name: alias(sid) for name, sid in cases.items()},
            "trajectories": {alias(sid): value for sid, value in selected.items()},
        },
    )
    dump(folder / "outcomes.json", outcomes)
    dump(folder / "windows.json", window_records)


if __name__ == "__main__":
    main()
