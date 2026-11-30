"Package verified PT2-PT4 evidence without learner rows or raw classifier payloads."

from __future__ import annotations

import hashlib
import sys
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

from p_experimental import read, restricted, verify_full
from p_integrity import sha
from p_train import ROOT, dump


def main(run: Path) -> None:
    verify_full()
    pt4 = read(run / "pt4_inventory.json")
    wanted = (
        "approval.json",
        "online_validation.json",
        "online_diagnostics.json",
        "online_independent_qa.json",
        "pt3_freeze.json",
        "pt3_freeze.sha256",
        "pt4_inventory.json",
        "development_paired.json",
        "ablation_manifest.json",
        "A_ONLY.json",
        "DROP_A.json",
        "DROP_E.json",
        "DROP_V.json",
        "DROP_T.json",
        "status_ptbr.md",
    )
    files = {f"evidence/{name}": run / name for name in wanted}
    review = run / "consulting_report.md"
    if review.is_file():
        files["evidence/consulting_report.md"] = review
    for name in (
        "configs/p_experimental_v1.json",
        "scripts/p_clone_replay.py",
        "scripts/p_online_validation.py",
        "scripts/p_online_summary.py",
        "scripts/p_online_qa.py",
        "scripts/p_experimental_freeze.py",
        "scripts/p_reserved_prepare.py",
        "scripts/p_reserved_audit.py",
        "src/buildarticle/data/v0/access.py",
        "src/buildarticle/data/v0/materialize.py",
    ):
        files[name] = ROOT / name
    inventory = run / "pt4_audit_inventory.json"
    checksums = {name: sha(path) for name, path in files.items()}
    dump(
        inventory,
        {
            "scope": "PT2, PT3 and reserved preparation",
            "status": "PARTIAL",
            "access": "RESTRICTED_LOCAL",
            "members": checksums,
            "test_preparation_status": pt4["store"]["status"],
            "test_stores": pt4["store"]["fingerprints"],
            "pt3_sha256": pt4["pt3_sha256"],
            "local_replay_journals": {
                p.name: sha(p) for p in sorted(run.glob("val-FULL-*.sqlite3"))
            },
        },
    )
    bundle = run / "P_EXPERIMENTAL_PT4_AUDIT_PARTIAL.zip"
    with ZipFile(bundle, "x", compression=ZIP_DEFLATED) as archive:
        for name, path in sorted(files.items()):
            archive.write(path, name)
        archive.write(inventory, "inventory.json")
    with ZipFile(bundle) as archive:
        assert archive.testzip() is None
        for name, digest in checksums.items():
            assert hashlib.sha256(archive.read(name)).hexdigest() == digest
    checksum = sha(bundle)
    bundle.with_suffix(".zip.sha256").write_text(f"{checksum}  {bundle.name}\n", encoding="ascii")
    print(checksum)


if __name__ == "__main__":
    main(restricted(Path(sys.argv[1])))
