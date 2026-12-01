"""Supersede replay addendum V1 by rebinding stale replay-artifact hashes (decision D-34).

    python scripts/fse_replay_addendum_v2.py --v1 <ADDENDUM.json> --v1-sha256 HEX --out <ADDENDUM_V2.json>

The generation freeze FSE0_FREEZE.json (commit 5a10f97) copied ``replay_contract.artifact_sha256``
from the preparation commit f79d1b0 without refreshing two files that changed before the freeze
commit: ``src/buildarticle/fse/ledger/ledger.py`` and ``src/buildarticle/fse/replay/paid_ledger.py``
(reviewed cost-reconciliation and ledger-integrity controls, commits 6f1ed4d and 1c7b62f). Replay
therefore refuses the code that actually existed at the freeze commit. This script copies V1 and
replaces ONLY those two hashes with the SHA-256 of the file bytes at the freeze commit, after
checking that the working-tree bytes are identical to the committed bytes. Nothing else changes.
"""

from __future__ import annotations

import argparse
import copy
import hashlib
import json
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
STALE = (
    "src/buildarticle/fse/ledger/ledger.py",
    "src/buildarticle/fse/replay/paid_ledger.py",
)


def _blob(commit: str, rel: str) -> bytes:
    return subprocess.run(
        ["git", "show", f"{commit}:{rel}"], cwd=REPO, check=True, capture_output=True
    ).stdout


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--v1", type=Path, required=True)
    parser.add_argument("--v1-sha256", required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args(argv)
    raw = args.v1.read_bytes()
    if hashlib.sha256(raw).hexdigest() != args.v1_sha256.lower():
        raise SystemExit("V1 addendum differs from retained hash")
    if args.out.exists():
        raise SystemExit("V2 addendum already exists; refusing to overwrite")
    v1 = json.loads(raw)
    commit = v1["commit"]
    doc = copy.deepcopy(v1)
    artifacts = doc["replay_contract"]["artifact_sha256"]
    changes = {}
    for rel in STALE:
        committed = _blob(commit, rel)
        disk = (REPO / rel).read_bytes()
        if committed != disk:
            raise SystemExit(f"{rel}: working tree differs from freeze commit {commit}")
        new = hashlib.sha256(committed).hexdigest()
        changes[rel] = {"old": artifacts[rel], "new": new}
        artifacts[rel] = new
    for rel, expected in artifacts.items():
        actual = hashlib.sha256((REPO / rel).read_bytes()).hexdigest()
        if actual != expected:
            raise SystemExit(f"{rel}: still differs after rebinding")
    doc["freeze_id"] = "fse-100d-r2-v1-replay-addendum-v2-20261201"
    doc["supersedes"] = {
        "freeze_id": v1["freeze_id"],
        "sha256": args.v1_sha256.lower(),
        "rebound_artifacts": changes,
        "reason": "replay artifact hashes were stale from preparation commit f79d1b0",
        "decision": "D-34 (docs/fse/DECISION_LOG.md)",
    }
    doc["addendum_v2_created_at_utc"] = datetime.now(UTC).isoformat()
    data = (json.dumps(doc, indent=2, ensure_ascii=False) + "\n").encode("utf-8")
    args.out.write_bytes(data)
    digest = hashlib.sha256(data).hexdigest()
    args.out.with_suffix(".sha256").write_text(f"{digest}  {args.out.name}\n", encoding="ascii")
    print(json.dumps({"addendum_v2": str(args.out), "sha256": digest, "rebound": changes}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
