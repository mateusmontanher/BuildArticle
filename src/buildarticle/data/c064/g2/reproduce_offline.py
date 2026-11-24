"""Offline reproduction inside the review bundle (stdlib only; sockets are blocked).

Usage (from the extracted bundle root): ``python code/reproduce_offline.py``.
Checks: file hashes against manifest.json, cross-artifact consistency, and recomputation of every reported table
from ``pilot/pass_{1,2}_outputs.jsonl`` + reference + diagnostic expectations + taxonomy status. Semantic checks
that need the restricted dataset text (evidence-vs-text equality, prompt content) are NOT reproducible here.
"""

import csv
import hashlib
import json
import socket
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "code" / "implementation"))


def _block_network() -> None:
    def refuse(*_a: Any, **_k: Any) -> None:
        raise RuntimeError("network access is disabled during offline reproduction")

    setattr(socket.socket, "connect", refuse)  # noqa: B010
    setattr(socket, "create_connection", refuse)  # noqa: B010


def jl(path: Path) -> list[dict[str, Any]]:
    return [json.loads(x) for x in path.read_text(encoding="utf-8").splitlines() if x.strip()]


def flatten(row: dict[str, Any]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for k, v in row.items():
        if isinstance(v, dict) and set(v) == {"numerator", "denominator", "value"}:
            out[f"{k}_num"], out[f"{k}_den"], out[k] = v["numerator"], v["denominator"], v["value"]
        elif isinstance(v, (list, dict)):
            out[k] = json.dumps(v, ensure_ascii=False, sort_keys=True)
        else:
            out[k] = v
    return out


def csv_text(rows: list[dict[str, Any]]) -> list[dict[str, str]]:
    """What a CSV round trip of ``rows`` looks like (every cell a string, None -> '')."""
    return [{k: ("" if v is None else str(v)) for k, v in flatten(r).items()} for r in rows]


def read_csv(path: Path) -> list[dict[str, str]]:
    with path.open(encoding="utf-8", newline="") as fh:
        return list(csv.DictReader(fh))


def main() -> int:
    _block_network()
    import metrics as mt  # type: ignore[import-not-found]  # noqa: PLC0415

    checks: list[tuple[str, bool, str]] = []
    manifest = json.loads((ROOT / "manifest.json").read_text(encoding="utf-8"))
    for rel, meta in sorted(manifest["files"].items()):
        p = ROOT / rel
        ok = p.exists() and hashlib.sha256(p.read_bytes()).hexdigest() == meta["sha256"]
        checks.append((f"hash {rel}", ok, ""))
    p1, p2 = jl(ROOT / "pilot/pass_1_outputs.jsonl"), jl(ROOT / "pilot/pass_2_outputs.jsonl")
    ref = jl(ROOT / "pilot/provisional_reference_export.jsonl")
    diag = jl(ROOT / "pilot/diagnostic_expected_labels.jsonl")
    tax = jl(ROOT / "taxonomy/subject_status.jsonl")
    units = {
        r["unit_id"]: {
            "kind": r["kind"],
            "dataset": r["dataset"],
            "language": r["language"],
            "prompt_key": r["prompt_key"],
            "prompt_length": r["prompt_length"],
        }
        for r in p1
    }
    data = {
        "units": units,
        "passes": {"1": {r["unit_id"]: r for r in p1}, "2": {r["unit_id"]: r for r in p2}},
        "initial_valid": {
            "1": {r["unit_id"]: r["initial_valid"] for r in p1},
            "2": {r["unit_id"]: r["initial_valid"] for r in p2},
        },
        "initial_outcome": {
            "1": {r["unit_id"]: r["initial_outcome"] for r in p1},
            "2": {r["unit_id"]: r["initial_outcome"] for r in p2},
        },
        "reference": {r["pilot_id"]: r for r in ref},
        "diagnostics_expected": {
            r["diagnostic_id"]: {
                "pair_id": r["pair_id"],
                "language": r["prompt_language"],
                "core": r["expected_core"],
                "absent": r["expected_absent"],
            }
            for r in diag
        },
        "taxonomy_status": {r["subject_id"]: r["equivalence_status"] for r in tax},
        "subject_languages": {r["subject_id"]: r["languages"] for r in tax},
    }
    tables = mt.compute_all(data)
    files = {
        "agreement_by_language": "agreement_by_language.csv",
        "agreement_by_subject": "agreement_by_subject.csv",
        "coverage": "coverage.csv",
        "label_density": "label_density.csv",
        "subject_frequencies": "subject_frequencies.csv",
        "evidence_integrity": "evidence_integrity.csv",
        "bilingual_diagnostics": "bilingual_diagnostics.csv",
        "provisional_reference_comparison": "provisional_reference_comparison.csv",
        "disputed_labels": "disputed_labels.csv",
    }
    n_cells = 0
    for key, name in files.items():
        shipped = read_csv(ROOT / "analysis" / name)
        recomputed = csv_text(tables[key])
        ok = len(shipped) == len(recomputed) and all(
            a == b for a, b in zip(shipped, recomputed, strict=True)
        )
        n_cells += sum(len(r) for r in shipped)
        checks.append((f"recompute {name}", ok, f"{len(shipped)} rows"))
    summary = json.loads((ROOT / "analysis/quantitative_summary.json").read_text(encoding="utf-8"))
    checks.append(
        (
            "recompute quantitative_summary.json",
            json.loads(json.dumps(tables["agreement_by_language"]))
            == summary["agreement_by_language"]
            and json.loads(json.dumps(tables["diagnostic_summary"]))
            == summary["diagnostic_summary"],
            "",
        )
    )
    # cross-artifact consistency
    sample = read_csv(ROOT / "pilot/sample_manifest.csv")
    real_ids = {r["pilot_id"] for r in sample}
    checks.append(
        (
            "sample manifest == real units in outputs",
            real_ids == {u for u, v in units.items() if v["kind"] == "real"},
            f"{len(real_ids)} prompts",
        )
    )
    checks.append(
        (
            "24 diagnostic prompts present",
            sum(1 for v in units.values() if v["kind"] == "diagnostic") == 24,
            "",
        )
    )
    checks.append(
        (
            "no evidence text or prompt text in pass outputs",
            all(
                set(e) <= {"subject_id", "start", "end", "text_length", "occurrences_in_prompt"}
                for r in p1 + p2
                for e in r["evidence"]
            ),
            "",
        )
    )
    checks.append(
        (
            "only valid subject IDs",
            all(
                s in data["taxonomy_status"]
                for r in p1 + p2
                if r["subjects"]
                for s in r["subjects"]
            ),
            "",
        )
    )
    ledger_outputs = sum(
        r["batch_size"]
        for r in json.loads((ROOT / "pilot/execution_manifest.json").read_text(encoding="utf-8"))[
            "ledger"
        ]
    )
    em = json.loads((ROOT / "pilot/execution_manifest.json").read_text(encoding="utf-8"))
    checks.append(
        ("budget: total classification outputs <= 260", ledger_outputs <= 260, f"{ledger_outputs}")
    )
    checks.append(
        ("budget: retry outputs <= 12", em["retry_outputs"] <= 12, f"{em['retry_outputs']}")
    )
    failed = [c for c in checks if not c[1]]
    for name, ok, note in checks:
        print(("PASS " if ok else "FAIL ") + name + (f"  [{note}]" if note else ""))
    print(
        f"\n{len(checks) - len(failed)}/{len(checks)} checks passed; {n_cells} table cells compared"
    )
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
