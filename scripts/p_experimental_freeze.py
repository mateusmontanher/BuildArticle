"Create the PT3 manifest after validation selection and before reserved processing."

from __future__ import annotations

import itertools
import platform
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path

import numpy as np
from p_experimental import BASE, FULL_SHA, PROTOCOL, read, restricted, verify_full
from p_integrity import sha
from p_online_validation import UNIT
from p_train import ROOT, dump


def freeze(run: Path, authorization: Path) -> None:
    approval = read(authorization)
    if (
        approval.get("causal_update_unit") != UNIT
        or approval.get("validation_online_replay") != "AUTHORIZED"
        or not approval.get("researcher_decision_reference")
    ):
        raise PermissionError("The causal update unit must be approved before PT3")
    verify_full()
    design = read(PROTOCOL)
    online = read(run / "online_validation.json")
    remaining = {(r["eta"], r["lambda"]) for r in online["grid"]}
    if remaining != set(itertools.product(design["eta"], design["lambda"])):
        raise ValueError("Validation online selection did not cover all nine candidates")
    selected = min(
        online["grid"], key=lambda r: (r["validation"]["micro"][0], r["eta"], r["lambda"])
    )
    if selected != online["selection"] or online["unit"] != UNIT:
        raise ValueError("Online selection or update unit disagrees with the protocol")
    evidence = read(run / "ablation_manifest.json")["checkpoints"]
    for model, record in evidence.items():
        path = BASE / "model.json" if model == "FULL" else run / record["path"]
        if sha(path) != record["sha256"]:
            raise ValueError(f"Checkpoint fingerprint disagrees: {model}")
    evidence_files = (
        "development_paired.json",
        "synthetic_replay_qa.json",
        "online_validation.json",
        "integrity.json",
    )
    if read(run / "integrity.json")["status"] != "PASS":
        raise ValueError("Protected fingerprints must pass before freezing")
    manifest = run / "pt3_freeze.json"
    dump(
        manifest,
        {
            "version": "pt3-freeze-v1",
            "frozen_at_utc": datetime.now(UTC).isoformat(),
            "git_commit": subprocess.check_output(
                ["git", "rev-parse", "HEAD"], cwd=ROOT, text=True
            ).strip(),
            "python": platform.python_version(),
            "numpy": np.__version__,
            "lock_sha256": sha(ROOT / "uv.lock"),
            "full_sha256": FULL_SHA,
            "protocol": design,
            "protocol_sha256": sha(PROTOCOL),
            "evidence": {name: sha(run / name) for name in evidence_files},
            "checkpoints": evidence,
            "selected_eta": selected["eta"],
            "selected_lambda": selected["lambda"],
            "unit": UNIT,
            "approval": approval,
            "approval_sha256": sha(authorization),
            "gradient": "mean((p-y)*z) + lambda*(w-w_base); intercept gradient mean(p-y)",
            "ordering": "predict from pre-batch inputs, observe outcomes, apply one SGD step",
            "no_supervision": "retain exposure and prediction; keep clone state",
            "failure_policy": "atomic rollback and explicit failure; no clipping",
            "eligibility": "frozen P30 event-subject semantics; H=1 joined by snapshot",
            "horizon_controls": [1, 3, 5, 10],
            "adaptive_horizon": "frozen V0 H(P), H_budget=9",
            "project_test_access_at_freeze": False,
            "post_freeze_local_test_authorized": approval.get("local_reserved_processing")
            == "AUTHORIZED",
            "new_external_inference_authorized": False,
        },
    )
    (run / "pt3_freeze.sha256").write_text(sha(manifest) + "\n", encoding="ascii")


if __name__ == "__main__":
    freeze(restricted(Path(sys.argv[1])), restricted(Path(sys.argv[2])))
