"""Offline reproduction of the G4 annotation-closure quantities from the review ZIP (stdlib only; network blocked).

    python code/g4_reproduce_offline.py

Re-checks, using only the ZIP: member checksums; production protocol / manifest fingerprints; per-phase ledger
arithmetic before and after G4 (validated + quarantined = units; quarantine 0 before COMPLETE); that the G4 recoveries
equal the pre-G4 quarantines and explain the validated-count delta; that every subject-frequency delta equals
after - before; the G4 inference budget; the independent-verification table; phase B DEFERRED; and that no data member
carries prompt text, evidence spans or identifier columns. The restricted recomputation (``g4_verify.py``) needs the
local store and G1 corpus and is listed as NOT checkable here.
"""

import csv
import hashlib
import json
import re
import socket
from collections.abc import Iterable
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
FORBIDDEN_COLUMNS = {
    "original_prompt",
    "evidence",
    "student_id",
    "canonical_item_hash",
    "event_id",
    "raw_output",
}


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


def rows(rel: str) -> list[dict[str, str]]:
    with (ROOT / rel).open(encoding="utf-8", newline="") as fh:
        return list(csv.DictReader(fh))


def restricted_findings(root: Path, names: Iterable[str]) -> list[str]:
    out: list[str] = []
    for name in names:
        if name.startswith("code/") or not name.endswith((".json", ".csv", ".md")):
            continue
        text = (root / name).read_text(encoding="utf-8")
        if re.search(r'"original_prompt"\s*:\s*"(?!text")', text):
            out.append(f"restricted prompt field present in: {name}")
        if re.search(r'"(evidence|raw_output)"\s*:\s*(\{\s*"|"[^"]|\[\s*\{)', text):
            out.append(f"evidence/raw field present in: {name}")
        if name.endswith(".csv") and text:
            header = set(next(csv.reader([text.splitlines()[0]])))
            if header & FORBIDDEN_COLUMNS:
                out.append(f"restricted column {sorted(header & FORBIDDEN_COLUMNS)} in {name}")
    return out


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
    g4m = load("g4_execution_manifest.json")
    if g4m["production_protocol_fingerprint"] != prot["production_protocol_fingerprint"]:
        problems.append("G4 manifest and production protocol disagree")
    if g4m["taxonomy_sha256"] != "0f33b8ecf8e385d322f4f469fcb976bbadc72d6e71467b211e93b5b61b195081":
        problems.append("taxonomy fingerprint differs from the frozen v2.1 hash")

    rec = load("reconciliation/final_reconciliation.json")
    recoveries = load("changes/recovery_records.json")
    for ph, n in (("A1", 5098), ("A2", 5000)):
        b, a = rec[ph]["before"], rec[ph]["after"]
        for tag, s in (("before", b), ("after", a)):
            if s["validated"] + s["quarantined"] + s["pending"] + s["inflight"] != n:
                problems.append(f"{ph} {tag}: counters do not add up to {n}")
            if s["valid_classified"] + s["valid_none"] != s["validated"]:
                problems.append(f"{ph} {tag}: classified + none != validated")
        rec_n = sum(1 for r in recoveries if r["phase"] == ph)
        if a["validated"] - b["validated"] != rec_n or b["quarantined"] - a["quarantined"] != rec_n:
            problems.append(
                f"{ph}: validated/quarantine delta is not explained by the {rec_n} recovery records"
            )
        status = rec[ph]["status_after"]
        if status == "COMPLETE" and (
            a["validated"] != n or a["quarantined"] or a["pending"] or a["inflight"]
        ):
            problems.append(f"{ph} reported COMPLETE without {n}/{n} validated")
    if sum(
        r["original_error_type"] in ("invalid_schema", "invalid_evidence") for r in recoveries
    ) != len(recoveries):
        problems.append("a recovery record does not start from a quarantined failure")
    if len(recoveries) != g4m["pre_g4_quarantined"]:
        problems.append("recovery records != pre-G4 quarantined prompts")

    for r in rows("deltas/subject_frequency_deltas.csv"):
        for unit in ("prompts", "exercises", "events", "students"):
            if (
                f"{unit}_delta" in r
                and r[f"{unit}_delta"] != ""
                and int(r[f"{unit}_after"]) - int(r[f"{unit}_before"]) != int(r[f"{unit}_delta"])
            ):
                problems.append(f"delta arithmetic {r['phase']} {r['subject_id']} {unit}")

    use, cap = g4m["g4_inference"]["usage"], g4m["g4_inference"]["budget"]
    if any(use[k] > cap[k] for k in cap):
        problems.append(f"G4 inference budget exceeded: {use} vs {cap}")
    authorised = g4m["g4_inference"]["authorised"]
    if any(
        use[k] > authorised.get(k, 0)
        for k in ("recovery_primary", "recovery_retry", "alert_primary", "alert_retry")
    ):
        problems.append("G4 inference exceeds the recorded authorisation")
    ver = rows("audit/g4_independent_verification.csv")
    if not ver or any(r["ok"] != "True" for r in ver):
        problems.append("independent G4 verification has failing checks")
    rec2 = rows("audit/independent_recomputation.csv")
    if not rec2 or any(r["match"] != "True" for r in rec2):
        problems.append("independent recomputation has mismatches")
    verdict = load("audit/final_qa_verdict.json")
    if verdict["phase_status"]["B"] != "DEFERRED":
        problems.append("phase B must remain DEFERRED")
    prot_sums = load("audit/protected_artifact_checksums.json")
    if prot_sums["changed"]:
        problems.append(f"protected artefacts changed: {prot_sums['changed'][:3]}")
    problems += restricted_findings(ROOT, manifest["member_sha256"])

    print("members checked:", len(manifest["member_sha256"]))
    print("production protocol fingerprint:", prot["production_protocol_fingerprint"])
    print("phase status:", verdict["phase_status"])
    print("G4 inference usage:", use)
    print("independent G4 checks:", len(ver), "all ok:", all(r["ok"] == "True" for r in ver))
    print(
        "NOT checkable offline (need the restricted local store and G1 corpus): code/g4_verify.py."
    )
    print("RESULT:", "OK" if not problems else "PROBLEMS")
    for p in problems:
        print(" -", p)
    return 0 if not problems else 1


if __name__ == "__main__":
    raise SystemExit(main())
