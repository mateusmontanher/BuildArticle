"""Independent C1 closure QA (does not import the freeze script).

Re-hashes every file the C1 manifest binds, re-derives the contract fingerprint from the stored
document, parses the config TOML without the project loader, checks the C1-A..C1-F matrix in the
module and in the approval report, scans active code for R conventions and re-reads the C1-R
evidence. Writes one aggregate QA JSON; reads no outcome rows.

Usage:
    .venv\\Scripts\\python.exe -B scripts/c1_verify_closure.py MANIFEST OUT
"""

from __future__ import annotations

import hashlib
import json
import re
import sys
import tomllib
from pathlib import Path
from typing import Any

HISTORICAL_R_CODE = {"src/buildarticle/data/micro_pilot_ml.py"}
EXPECTED_VECTOR = ["alpha", "e_star", "v", "t"]


def sha(path: Path) -> str:
    with path.open("rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()


def main() -> None:
    manifest_path, out = Path(sys.argv[1]), Path(sys.argv[2])
    if out.exists():
        raise SystemExit(f"refusing to overwrite {out}")
    manifest: dict[str, Any] = json.loads(manifest_path.read_text(encoding="utf-8"))
    checks: dict[str, bool] = {}
    details: dict[str, Any] = {}

    bound = {**manifest["historical_fingerprints_verified"], **manifest["evidence_sha256"]}
    mismatched = sorted(name for name, value in bound.items() if sha(Path(name)) != value)
    checks["bound_files_rehash"] = not mismatched
    details["bound_files"] = len(bound)
    details["mismatched"] = mismatched

    document = manifest["contract"]
    text = json.dumps(document, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    checks["contract_fingerprint_rederived"] = (
        hashlib.sha256(text.encode("utf-8")).hexdigest() == manifest["contract_fingerprint"]
    )
    from buildarticle.data.c1.contract import contract_fingerprint

    checks["contract_module_matches_manifest"] = (
        contract_fingerprint() == manifest["contract_fingerprint"]
    )

    with Path("configs/default.toml").open("rb") as handle:
        raw = tomllib.load(handle)
    checks["config_vector_raw_toml"] = raw["locked"]["p_features"]["vector"] == EXPECTED_VECTOR
    checks["config_has_no_r_convention"] = (
        "r_before_comparable_pair" not in raw["engineering_defaults"]["cold_start_conventions"]
    )
    checks["vector_consistent_everywhere"] = (
        document["p_features"] == EXPECTED_VECTOR
        and manifest["p_features"] == EXPECTED_VECTOR
        and [rule["name"] for rule in document["feature_rules"]] == EXPECTED_VECTOR
        and document["p_feature_symbols"] == ["alpha", "E*", "V", "T"]
    )
    gates = {gate["gate"]: gate["status"] for gate in document["gates"]}
    checks["gate_matrix_module"] = list(gates) == [f"C1-{x}" for x in "ABCDEF"] and all(
        status.startswith("APPROVED") for status in gates.values()
    )
    report = Path("data/reports/c1_final_closure_approval_20261129.md").read_text("utf-8")
    rows = re.findall(r"^\| ([A-F]) \| ([^|]+) \|", report, flags=re.MULTILINE)
    checks["gate_matrix_report"] = [g for g, _ in rows] == list("ABCDEF") and all(
        status.strip().startswith("Aprovado") for _, status in rows
    )
    checks["report_status_complete"] = "**Status: C1 COMPLETE" in report
    details["report_rows"] = {g: s.strip() for g, s in rows}

    offenders = []
    for base in (Path("src"), Path("configs")):
        for path in base.rglob("*"):
            if path.suffix not in {".py", ".toml"} or path.as_posix() in HISTORICAL_R_CODE:
                continue
            body = path.read_text(encoding="utf-8")
            if "r_before_comparable_pair" in body or "lesson_delta" in body:
                offenders.append(path.as_posix())
    checks["no_active_r_component"] = not offenders
    details["active_r_offenders"] = offenders
    readme = Path("README.md").read_text("utf-8")
    checks["readme_four_vector"] = "`[alpha, E*, V, T]`" in readme and (
        "[alpha, E*, T, V, R]" not in readme
    )
    adr = Path("docs/adr/ADR-0023-c1-p-feature-vector-without-r.md")
    checks["adr_accepted"] = "Status: **Accepted" in adr.read_text("utf-8")

    audit_path = Path("data/reports/c1_r_availability_audit_20261129.json")
    audit = json.loads(audit_path.read_text("utf-8"))
    a0 = audit["A0_approved_rule"]
    checks["c1r_evidence"] = (
        a0["global"]["total"] == 1291189
        and a0["global"]["available"] == 0
        and all(item["available"] == 0 for item in a0["subject"].values())
        and len(a0["subject"]) == 22
        and a0["alternative_A_keep_R_only_available"]["retained"] == 0
        and a0["alternative_B_remove_R"]["retained"] == 1291189
    )
    checks["manifest_scope_limits"] = len(manifest["scope_limits"]) == 5

    result = {
        "schema": "c1-closure-qa-v1",
        "manifest": manifest_path.as_posix(),
        "manifest_sha256": sha(manifest_path),
        "checks": checks,
        "details": details,
        "passed": sum(checks.values()),
        "total": len(checks),
        "status": "PASS" if all(checks.values()) else "FAIL",
    }
    with out.open("x", encoding="utf-8", newline="\n") as handle:
        handle.write(json.dumps(result, indent=2, sort_keys=True) + "\n")
    print(json.dumps(result, indent=1))
    if not all(checks.values()):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
