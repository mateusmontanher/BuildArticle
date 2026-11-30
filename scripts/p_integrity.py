"Recompute protected fingerprints locally, without opening the reserved test artifacts."

from __future__ import annotations

import hashlib
import json
import shutil
import sys
from contextlib import closing
from pathlib import Path

from p_train import ROOT, dump

from buildarticle.data.c064.g6.g67 import logical_fingerprint
from buildarticle.data.c2.access import load_p30, open_g67, verify_contracts, verify_pinned
from buildarticle.data.c2.materialize import logical_fingerprints
from buildarticle.data.c2.store import C2Store
from buildarticle.data.v0.materialize import stored_fingerprints
from buildarticle.data.v0.store import PredictionInputs, revision_dir


def sha(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def main() -> None:
    manifest_dir = ROOT / "data/manifests"
    c2 = json.loads((manifest_dir / "c2_dataset_manifest_v1.json").read_text(encoding="utf-8"))
    v0 = json.loads((manifest_dir / "v0_validation_manifest_v1.json").read_text(encoding="utf-8"))
    c1 = json.loads((manifest_dir / "c1_contract_v1.json").read_text(encoding="utf-8"))
    verify_contracts()
    pinned = verify_pinned()
    for path, digest in c2["inputs"].items():
        if sha(ROOT / path) != digest:
            raise ValueError(f"Protected physical hash mismatch: {path}")
    with closing(open_g67()) as g67:
        g68 = logical_fingerprint(g67)
        if g68 != c2["g67_logical_sha256"]:
            raise ValueError("G6.8 protected logical hash mismatch")
    with C2Store() as c2_store, PredictionInputs() as inputs:
        recovered_c2 = logical_fingerprints(c2_store.db)
        train = set(c2_store.db.execute("SELECT student_id FROM student_prior"))
        validation = set(inputs.db.execute("SELECT DISTINCT student_id FROM input_snapshots"))
        if train & validation or (len(train), len(validation)) != (1815, 519):
            raise ValueError("Student partition reconciliation failed")
    if any(c2["store"][k] != v for k, v in recovered_c2.items()):
        raise ValueError("C2 protected logical hash mismatch")
    recovered_v0 = stored_fingerprints(revision_dir())
    if recovered_v0 != v0["logical_fingerprints"]:
        raise ValueError("V0 protected logical hash mismatch")
    dump(
        Path(sys.argv[1]),
        {
            "status": "PASS",
            "pinned_inputs": pinned,
            "c1": c1["contract_fingerprint"],
            "g68": g68,
            "p30": c2["p30_policy_fingerprint"],
            "p30_subjects": len(load_p30()),
            "c2": recovered_c2,
            "v0": recovered_v0,
            "heldout": "PROJECT_TEST NOT ACCESSED",
            "free_disk_bytes": shutil.disk_usage(ROOT).free,
        },
    )


if __name__ == "__main__":
    main()
