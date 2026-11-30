"Freeze a portable model and build a restricted audit bundle with an integrity inventory."

from __future__ import annotations

import hashlib
import json
import subprocess
import sys
from pathlib import Path
from typing import Any
from zipfile import ZIP_DEFLATED, ZipFile

from p_integrity import sha
from p_train import ROOT, dump


def read(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def main() -> None:
    out = Path(sys.argv[1]).resolve()
    verification = Path(sys.argv[2]).resolve()
    if ROOT / "runs" not in out.parents:
        raise ValueError("Model and audit bundle are restricted to the local runs directory")
    candidate = read(out / "selected_candidate.json")
    qa = read(out / "independent_qa.json")
    integrity = read(verification / "integrity.json")
    review = out / "consulting_report.md"
    if qa["status"] != "PASS" or integrity["status"] != "PASS" or not review.is_file():
        raise ValueError("Model freeze requires numerical QA, fingerprints and independent review")
    commit = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
    fields = (
        "version",
        "id",
        "m",
        "h",
        "C",
        "feature_order",
        "preprocessing_version",
        "mean",
        "scale",
        "variance",
        "weights",
        "intercept",
        "raw_weights",
        "raw_intercept",
    )
    dump(
        out / "model.json",
        {k: candidate[k] for k in fields}
        | {
            "class_order": [0, 1],
            "fitted_on": "PROJECT_TRAIN",
            "serialization": "JSON float64",
            "equation": "sigmoid(intercept + sum_j weights[j] * (x[j]-mean[j])/scale[j])",
        },
    )
    restricted_members = [
        out / "predictions.npz",
        out / "horizon_evidence.npz",
        out / "audit_sample_index.json",
        out / "student_sufficient_statistics.json",
        *sorted((out / "audit_sample_restricted").glob("*.json")),
    ]
    withheld = {p.relative_to(out).as_posix(): sha(p) for p in restricted_members}
    dump(
        out / "model_manifest.json",
        {
            "version": candidate["version"],
            "access": "RESTRICTED_LOCAL_EXPERIMENTAL",
            "git_commit": commit,
            "model_sha256": sha(out / "model.json"),
            "configuration_sha256": sha(out / "configuration.json"),
            "prediction_archive_sha256": withheld["predictions.npz"],
            "configuration_id": candidate["id"],
            "selection": read(out / "configuration.json")["selection"],
            "horizon_policies": [
                "SESSION_INDEX_PARTIAL_ORDER_V1",
                "ANCHOR_INCLUSIVE_SUBSEQUENT_BATCHES_V1",
            ],
            "input_fingerprints": {k: integrity[k] for k in ("c1", "c2", "v0", "g68", "p30")},
            "researcher_authorization": [
                "RESEARCHER_AUTHORIZED",
                "CONTRACTUAL_INTERPRETATION_UNCONFIRMED",
            ],
            "online": "conditional: no approved SLAM lesson unit",
            "project_test": "NOT ACCESSED",
        },
    )
    dump(out / "local_evidence_sha256.json", withheld)
    sources = {
        "00_inventory/model_manifest.json": out / "model_manifest.json",
        "00_inventory/local_evidence_sha256.json": out / "local_evidence_sha256.json",
        "01_contracts/reproduction.md": ROOT / "docs/p_training_validation_v1_ptbr.md",
        "01_contracts/researcher_specification.txt": out / "researcher_specification.txt",
        "01_contracts/prior_blocker.md": ROOT / "docs/p_training_validation_blocker_ptbr.md",
        "02_experiment/configuration.json": out / "configuration.json",
        "02_experiment/environment.json": out / "environment.json",
        "02_experiment/runtime_profile.json": out / "runtime_profile.json",
        "02_experiment/uv.lock": ROOT / "uv.lock",
        "04_grid/fits.json": out / "fits.json",
        "04_grid/grid.json": out / "grid.json",
        "05_model/model.json": out / "model.json",
        "07_scientific/primary.json": out / "primary.json",
        "07_scientific/scientific.json": out / "scientific.json",
        "07_scientific/report_ptbr.md": out / "report_ptbr.md",
        "08_longitudinal/longitudinal.json": out / "longitudinal.json",
        "10_figures/figures.html": out / "figures.html",
        "11_qa/independent_qa.json": out / "independent_qa.json",
        "12_reproducibility/integrity.json": verification / "integrity.json",
        "13_consulting/consulting_report.md": review,
        "14_audit_sample/synthetic_example.json": out / "synthetic_example.json",
    }
    for name in (
        "c1_contract_v1",
        "c2_dataset_manifest_v1",
        "v0_validation_manifest_v1",
        "c2_residual_decisions_v1",
        "v0_decision_register_v1",
    ):
        sources[f"01_contracts/{name}.json"] = ROOT / f"data/manifests/{name}.json"
    for path in sorted((ROOT / "scripts").glob("p_*.py")):
        sources[f"03_implementation/{path.name}"] = path
    for name in (
        "test_c1_contract.py",
        "test_c2_engine.py",
        "test_v0_ordering.py",
        "test_v0_snapshots.py",
    ):
        sources[f"11_qa/test_source/{name}"] = ROOT / "tests" / name
    for path in sorted(verification.glob("*.txt")):
        sources[f"11_qa/{path.name}"] = path
    inventory = {
        name: {"sha256": sha(path), "bytes": path.stat().st_size}
        for name, path in sorted(sources.items())
    }
    dump(
        out / "bundle_inventory.json",
        {
            "schema": "p-training-validation-audit-bundle-v1",
            "local_access": "RESTRICTED",
            "commit": commit,
            "members": inventory,
            "inventory_integrity": "Manifest covers other members. ZIP SHA covers inventory.",
        },
    )
    sources["00_inventory/inventory.json"] = out / "bundle_inventory.json"
    bundle = out / "P_TRAINING_VALIDATION_AUDIT_BUNDLE.zip"
    with ZipFile(bundle, "x", compression=ZIP_DEFLATED, compresslevel=6) as archive:
        for name, path in sorted(sources.items()):
            archive.write(path, name)
    with ZipFile(bundle) as archive:
        assert archive.testzip() is None and set(archive.namelist()) == set(sources)
        for name, metadata in inventory.items():
            assert hashlib.sha256(archive.read(name)).hexdigest() == metadata["sha256"]
    checksum = sha(bundle)
    (out / "P_TRAINING_VALIDATION_AUDIT_BUNDLE.zip.sha256").write_text(
        f"{checksum}  {bundle.name}\n", encoding="ascii"
    )
    print(f"{bundle} {checksum}", flush=True)


if __name__ == "__main__":
    main()
