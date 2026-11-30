"Restricted evidence archive for PT1 and synthetic PT2 while approvals are pending."

from __future__ import annotations

import hashlib
import subprocess
import sys
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

from p_experimental import PROTOCOL, read, restricted, verify_full
from p_figures import HTML
from p_integrity import sha
from p_train import ROOT, dump


def figures(run: Path) -> Path:
    import json

    frozen = read(run / "development_paired.json")["frozen_arms"]
    charts = []
    for label, title in (("1-19", "Histórico de 1–19"), ("20+", "Histórico de 20 ou mais")):
        group = frozen[label]
        contrasts = {
            k.removesuffix("_minus_FULL"): v
            for k, v in group["contrasts"].items()
            if k.startswith("DROP_")
        }
        charts.append(
            {
                "title": title,
                "labels": list(contrasts),
                "format": ".6",
                "series": {"DROP − FULL": [v["scores"]["micro"][0] for v in contrasts.values()]},
                "intervals": [v["nominal_95"]["micro"][0] for v in contrasts.values()],
                "note": f"Log Loss micro H=1 · {group['support']['rows']} alvos · IC95% nominal.",
            }
        )
    target = run / "development_figures.html"
    body = json.dumps(charts, ensure_ascii=False, allow_nan=False).replace("<", "\\u003c")
    target.write_text(HTML.replace("__DATA__", body), encoding="utf-8")
    return target


def main() -> None:
    run = restricted(Path(sys.argv[1]))
    verify_full()
    fixed = {
        PROTOCOL,
        ROOT / "uv.lock",
        ROOT / "docs/p_experimental_pt1_ptbr.md",
        *(
            ROOT / "scripts" / name
            for name in (
                "p_experimental.py",
                "p_train.py",
                "p_clone_replay.py",
                "p_online_validation.py",
                "p_experimental_freeze.py",
                "p_experimental_audit.py",
                "p_figures.py",
                "p_science.py",
                "p_integrity.py",
            )
        ),
    }
    evidence = {
        "ablation_manifest.json",
        "protocol_draft.json",
        "development_feasibility.json",
        "development_paired.json",
        "synthetic_replay_qa.json",
        "integrity.json",
        "consulting_report.md",
        "status_ptbr.md",
        "researcher_specification.txt",
        "DROP_A.json",
        "DROP_E.json",
        "DROP_V.json",
        "DROP_T.json",
        "A_ONLY.json",
    }
    sources = {p.relative_to(ROOT).as_posix(): p for p in fixed}
    sources.update({f"evidence/{name}": run / name for name in evidence})
    sources["evidence/development_figures.html"] = figures(run)
    sources.update({f"verification/{p.name}": p for p in run.glob("*.log")})
    checksums = {name: sha(path) for name, path in sorted(sources.items())}
    inventory = run / "partial_inventory.json"
    dump(
        inventory,
        {
            "status": "PARTIAL",
            "scope": "PT1 and synthetic PT2",
            "access": "RESTRICTED_LOCAL",
            "commit": subprocess.check_output(
                ["git", "rev-parse", "HEAD"], cwd=ROOT, text=True
            ).strip(),
            "project_test_accessed": False,
            "member_sha256": checksums,
            "inventory_integrity": "Verified by the external ZIP checksum",
        },
    )
    bundle = run / "P_EXPERIMENTAL_TEST_AUDIT_PARTIAL.zip"
    with ZipFile(bundle, "x", compression=ZIP_DEFLATED) as archive:
        for name, path in sorted(sources.items()):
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
    main()
