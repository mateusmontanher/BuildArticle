"""Sanitized V0 closure bundle: code, tests, docs, manifests, aggregate reports, checksums and a
synthetic worked example. No corpus text, learner identifiers or row-level outcomes.

The bundle is refused when any validation/test student reference (from ``split-v1.csv``) or any
restricted path content appears inside it.

Usage: ``uv run python scripts/v0_bundle.py COMMIT``
"""

from __future__ import annotations

import csv
import hashlib
import io
import json
import sys
import zipfile
from pathlib import Path

from buildarticle.data.v0 import contract as v0
from buildarticle.data.v0.contract import TargetStatus
from buildarticle.data.v0.snapshots import AnchorRef, build_window

ROOT = Path(__file__).resolve().parents[1]
BUNDLE = ROOT / "data/reports/m2_v0_VALIDATION_PREPARATION_CLOSURE_BUNDLE.zip"
V0_SRC = ROOT / "src/buildarticle/data/v0"
FILES = [
    "docs/v0_validation_preparation_ptbr.md",
    "docs/v0_closure_ptbr.md",
    "docs/adr/ADR-0025-v0-validation-snapshots-and-horizon-order.md",
    "data/manifests/v0_validation_manifest_v1.json",
    "data/manifests/v0_decision_register_v1.json",
    "data/manifests/v0_validation_authorization_v1.json",
    "data/manifests/v0_g66_execution_protocol.json",
    "data/reports/v0_independent_qa.json",
    "data/reports/v0_validation_report.json",
    "data/reports/v0_engine_equivalence.json",
    "data/reports/v0_attribution_progress.json",
    "src/buildarticle/data/c2/engine.py",
    *sorted(p.relative_to(ROOT).as_posix() for p in V0_SRC.glob("*.py")),
    "scripts/v0_materialize.py",
    "scripts/v0_attribution.py",
    "scripts/v0_independent_qa.py",
    "scripts/v0_reports.py",
    "scripts/v0_engine_equivalence.py",
    "scripts/v0_freeze_manifest.py",
    "scripts/v0_bundle.py",
    "tests/test_v0_snapshots.py",
    "tests/test_v0_pipeline.py",
    "tests/test_v0_ordering.py",
]  # fmt: skip


def synthetic_example() -> dict[str, object]:
    """The specification example (outcomes 0,1,0,1,0,0,1) plus a tied batch, both rules."""
    y = [0, 1, 0, 1, 0, 0, 1]
    refs = [AnchorRef(i + 1, i + 1, TargetStatus.ELIGIBLE, "s:A", 1) for i in range(len(y))]
    window = build_window(refs[2], refs)
    tied = [
        AnchorRef(1, 1, TargetStatus.ELIGIBLE, "s:A", 1),
        AnchorRef(2, 2, TargetStatus.ELIGIBLE, "s:B", 1),
        AnchorRef(3, 2, TargetStatus.ELIGIBLE, "s:B", 2),
        AnchorRef(4, 3, TargetStatus.ELIGIBLE, "s:C", 1),
    ]
    plain = [AnchorRef(r.key, r.batch, r.status) for r in tied]
    return {
        "note": "synthetic, author-written; no real learner data",
        "ordered_sequence_outcomes": y,
        "anchor_third_outcome": {
            "statuses_h1_h10": [s.value for s in window.statuses],
            "h5_members_outcomes": [
                y[m.member_key - 1]
                for m in window.members
                if m.pos_hi is not None and m.pos_hi <= 5
            ],
        },
        "tied_batch_one_session": {
            v0.HORIZON_RULE: [s.value for s in build_window(tied[0], tied).statuses[:4]],
            v0.HORIZON_RULE_SENSITIVITY: [
                s.value for s in build_window(plain[0], plain).statuses[:4]
            ],
        },
    }


def main(argv: list[str]) -> int:
    commit = argv[0] if argv else "UNCOMMITTED"
    refs: set[str] = set()
    with (ROOT / "data/manifests/split-v1.csv").open(encoding="utf-8", newline="") as handle:
        for row in csv.DictReader(handle):
            if row["split"] in ("validation", "test"):
                refs.add(row["student_ref"])
    members: dict[str, bytes] = {f: (ROOT / f).read_bytes() for f in FILES}
    members["examples/synthetic_window_example.json"] = (
        json.dumps(synthetic_example(), indent=1, sort_keys=True) + "\n"
    ).encode()
    readme = (
        "# V0 closure bundle (sanitized)\n\n"
        f"Commit: {commit}. Status: see data/manifests/v0_validation_manifest_v1.json.\n"
        "Contents: code, synthetic tests, documentation (pt-BR), manifests, aggregate reports, "
        "a synthetic worked example and SHA-256 checksums. Restricted stores "
        "(data/processed/m2_validation/restricted) are NOT included: they hold learner "
        "identifiers and outcomes and stay local.\n"
    )
    members["README_FIRST.md"] = readme.encode()
    for name, body in members.items():
        text = body.decode("utf-8", errors="ignore")
        leaked = [r for r in refs if r in text]
        if leaked:
            raise SystemExit(f"REFUSED: {len(leaked)} held-out student reference(s) in {name}")
        if "m2_validation/restricted/v1/" in text and name.endswith(".jsonl"):
            raise SystemExit(f"REFUSED: restricted content in {name}")
    checksums = {n: hashlib.sha256(b).hexdigest() for n, b in sorted(members.items())}
    members["CHECKSUMS.json"] = (json.dumps(checksums, indent=1, sort_keys=True) + "\n").encode()
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        for name in sorted(members):
            info = zipfile.ZipInfo(name, date_time=(2026, 11, 29, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            archive.writestr(info, members[name])
    BUNDLE.write_bytes(buffer.getvalue())
    with zipfile.ZipFile(BUNDLE) as archive:
        if archive.testzip() is not None:
            raise SystemExit("bundle CRC failure")
    print(json.dumps({"bundle": BUNDLE.name, "files": len(members),
                      "sha256": hashlib.sha256(BUNDLE.read_bytes()).hexdigest()}))  # fmt: skip
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
