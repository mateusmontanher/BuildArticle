"""Offline reproduction of the C0.6.4 scale pre-execution quantities from the review ZIP (stdlib only; no network).

    python code/reproduce_offline.py

Checks member checksums, recomputes the production-protocol and production-manifest fingerprints from their content,
re-derives the budget arithmetic and batch counts, verifies that no phase is marked executed or authorised without a
recorded researcher confirmation, that the protected-artifact digests are unchanged and that no restricted text is in
the archive. Anything that needs the restricted local corpus (inventory recomputation) is listed as NOT checkable here.
"""

import csv
import hashlib
import json
import re
import socket
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]


def _block_network() -> None:
    def deny(*_a: Any, **_k: Any) -> None:
        raise RuntimeError("network access is disabled in the offline reproduction")

    socket.socket.connect = deny  # type: ignore[method-assign]


def canon(obj: object) -> str:
    return json.dumps(
        obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False
    )


def sha(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def load(rel: str) -> Any:
    return json.loads((ROOT / rel).read_text(encoding="utf-8"))


def ceil20(n: int) -> int:
    return -(-n // 20)


def main() -> int:
    _block_network()
    problems: list[str] = []
    manifest = load("manifest.json")
    for name, digest in manifest["member_sha256"].items():
        p = ROOT / name
        if not p.exists():
            problems.append(f"missing member {name}")
        elif hashlib.sha256(p.read_bytes()).hexdigest() != digest:
            problems.append(f"checksum mismatch {name}")
    prot = load("audit/production_protocol.json")
    body = {k: v for k, v in prot.items() if k != "production_protocol_fingerprint"}
    if sha(canon(body)) != prot["production_protocol_fingerprint"]:
        problems.append("production protocol fingerprint does not recompute")
    if sha(canon(prot["semantic_contract"])) != prot["semantic_contract_sha256"]:
        problems.append("semantic contract hash does not recompute")
    if (
        prot["production_protocol_fingerprint"]
        == prot["derived_from"]["classification_protocol_sha256"]
    ):
        problems.append("production fingerprint must differ from the G3.1 fingerprint")
    pm = load("production_manifest.json")
    if sha(canon(pm["semantic"])) != pm["production_manifest_fingerprint"]:
        problems.append("production manifest fingerprint does not recompute")
    sem = pm["semantic"]
    if sem["production_protocol_fingerprint"] != prot["production_protocol_fingerprint"]:
        problems.append("manifest and protocol fingerprints disagree")
    a1 = sem["phase_A1_inventory"]["unique_training_present_prompts"]
    a2 = sem["phase_A2_inventory"]["unique_prompts"]
    b = prot["execution_budgets"]
    expect = {
        "A1": (a1, ceil20(a1), a1 + ceil20(a1)),
        "A2": (a2, ceil20(a2), a2 + 25 + ceil20(a2)),
    }
    for ph, (prim, retry, mx) in expect.items():
        got = (
            b[ph]["primary_outputs"],
            b[ph]["maximum_technical_retry_outputs"],
            b[ph]["maximum_requested_outputs"],
        )
        if got != (prim, retry, mx):
            problems.append(f"budget arithmetic {ph}: {got} != {(prim, retry, mx)}")
    if b["combined"]["absolute_maximum_requested_outputs"] != expect["A1"][2] + expect["A2"][2]:
        problems.append("combined ceiling does not recompute")
    rows = list(csv.DictReader((ROOT / "execution/batch_statistics.csv").open(encoding="utf-8")))
    prim = [r for r in rows if r["pass_kind"] == "primary"]
    for ph, n in (("A1", a1), ("A2", a2)):
        mine = [r for r in prim if r["phase"] == ph]
        if sum(int(r["size"]) for r in mine) != n or len(mine) != -(-n // 25):
            problems.append(
                f"batch plan of {ph} does not cover {n} prompts in {-(-n // 25)} batches"
            )
    auth = load("authorization/phase_authorization.json")
    verdict = load("audit/final_qa_verdict.json")
    for ph in ("A1", "A2"):
        rec = auth["record"]["records"][ph]
        flags = [
            v
            for k, v in rec.items()
            if k.startswith("authorize_")
            or k
            in (
                "noncommercial_academic_purpose",
                "required_attribution_preserved",
                "external_processing_conditions_verified",
            )
        ]
        confirmed = all(v is True for v in flags) and bool(rec.get("provenance"))
        status = verdict["phase_status"][ph]
        if status in ("COMPLETE", "PARTIAL") and not confirmed:
            problems.append(f"{ph} reported {status} without a recorded researcher confirmation")
        if verdict["requested_outputs"][ph] and not confirmed:
            problems.append(f"{ph} has requested outputs without confirmation")
    if verdict["phase_status"]["B"] != "DEFERRED":
        problems.append("phase B must remain DEFERRED")
    prot_sums = load("audit/protected_artifact_checksums.json")
    if prot_sums["changed"] or prot_sums["removed"]:
        problems.append(f"protected artefacts changed: {prot_sums['changed'][:3]}")
    rec_rows = list(
        csv.DictReader((ROOT / "audit/independent_recomputation.csv").open(encoding="utf-8"))
    )
    if not rec_rows or any(r["match"] != "True" for r in rec_rows):
        problems.append("independent recomputation table has mismatches")
    leaked = [
        name
        for name in manifest["member_sha256"]
        if name.endswith((".json", ".csv", ".md"))
        and re.search(
            r'"original_prompt"\s*:\s*"(?!text")', (ROOT / name).read_text(encoding="utf-8")
        )
        and not name.startswith("code/")
    ]
    if leaked:
        problems.append(f"restricted prompt field present in: {leaked}")
    print("members checked:", len(manifest["member_sha256"]))
    print("production protocol fingerprint:", prot["production_protocol_fingerprint"])
    print("production manifest fingerprint:", pm["production_manifest_fingerprint"])
    print("phase status:", verdict["phase_status"])
    print(
        "independent recomputation rows:",
        len(rec_rows),
        "all match:",
        all(r["match"] == "True" for r in rec_rows),
    )
    print(
        "NOT checkable offline (need the restricted local G1 corpus): re-running code/independent_recompute.py."
    )
    print("RESULT:", "OK" if not problems else "PROBLEMS")
    for p in problems:
        print(" -", p)
    return 0 if not problems else 1


if __name__ == "__main__":
    raise SystemExit(main())
