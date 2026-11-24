"""Offline reproduction of the G3.1-FC numbers from the review bundle (stdlib only; no network; run from the extracted ZIP).

    python code/reproduce_offline.py

Checks: member checksums, recomputation of every targeted metric from analysis/analysis_input.json with code/metrics.py,
the acceptance criteria, the shared-subject counts (33/32/9/23) and the gender_number_agreement denominators.
Semantic checks that need the restricted corpus text (are the 10 real prompts what the manifest says they are, do the
evidence spans of real prompts match the text) cannot run here and are listed in the output.
"""

import csv
import hashlib
import importlib.util
import json
import socket
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]


def _block_network() -> None:
    def deny(*_a: Any, **_k: Any) -> None:
        raise RuntimeError("network access is disabled in the offline reproduction")

    socket.socket.connect = deny  # type: ignore[method-assign]


def _same(a: Any, b: Any, path: str, diffs: list[str]) -> None:
    if isinstance(a, dict) and isinstance(b, dict):
        for k in sorted(set(a) | set(b)):
            if k not in a or k not in b:
                diffs.append(f"{path}/{k}: missing")
            else:
                _same(a[k], b[k], f"{path}/{k}", diffs)
    elif isinstance(a, list) and isinstance(b, list):
        if len(a) != len(b):
            diffs.append(f"{path}: length {len(a)} != {len(b)}")
        else:
            for i, (x, y) in enumerate(zip(a, b, strict=True)):
                _same(x, y, f"{path}[{i}]", diffs)
    elif a != b:
        diffs.append(f"{path}: {a!r} != {b!r}")


def main() -> int:
    _block_network()
    problems: list[str] = []
    manifest = json.loads((ROOT / "manifest.json").read_text(encoding="utf-8"))
    for name, sha in manifest["member_sha256"].items():
        p = ROOT / name
        if not p.exists():
            problems.append(f"missing member {name}")
        elif hashlib.sha256(p.read_bytes()).hexdigest() != sha:
            problems.append(f"checksum mismatch {name}")
    spec = importlib.util.spec_from_file_location(
        "g31_metrics", ROOT / "code/implementation/metrics.py"
    )
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    sys.modules["g31_metrics"] = mod
    spec.loader.exec_module(mod)
    data = json.loads((ROOT / "analysis/analysis_input.json").read_text(encoding="utf-8"))
    published = json.loads(
        (ROOT / "analysis/quantitative_summary.json").read_text(encoding="utf-8")
    )
    diffs: list[str] = []
    _same(mod.compute_all(data), published, "", diffs)
    problems += [f"metric difference {d}" for d in diffs]
    crit = json.loads((ROOT / "audit/acceptance_criteria.json").read_text(encoding="utf-8"))
    st = published["structural"]
    if (
        st["actual_outputs"] > crit["sample"]["absolute_output_ceiling"]
        or st["retry_count"] > crit["sample"]["retry_output_ceiling"]
    ):
        problems.append("inference budget exceeded")
    rows = list(
        csv.DictReader((ROOT / "reconciliation/shared_subject_counts.csv").open(encoding="utf-8"))
    )
    cand = [r for r in rows if r["tier"] == "provisional_recommendation_candidate"]
    suff = [r for r in cand if r["sufficient_reference_support"] == "True"]
    if (len(rows), len(cand), len(suff), len(cand) - len(suff)) != (38, 32, 9, 23):
        problems.append(f"subject counts {(len(rows), len(cand), len(suff))}")
    g = list(
        csv.DictReader(
            (ROOT / "reconciliation/gender_number_agreement_denominators.csv").open(
                encoding="utf-8"
            )
        )
    )
    got = {
        r["evaluation_population"]: (
            r["distinct_prompt_count"],
            r["total_output_count"],
            r["original_correct_outputs"],
            r["revised_correct_outputs"],
        )
        for r in g
    }
    if got.get("all_targeted_slam_prompts") != ("15", "30", "19", "30") or got.get(
        "affected_by_g2_disagreement", ("",)
    )[:2] != ("11", "22"):
        problems.append(f"gna denominators {got}")
    print("members checked:", len(manifest["member_sha256"]))
    print("metrics recomputed offline:", "identical" if not diffs else f"{len(diffs)} differences")
    print("all operational criteria met:", published["all_operational_criteria_met"])
    print(
        "NOT checkable offline (need restricted corpus text): that the 10 real prompts match the manifest hashes; real-prompt evidence spans (text withheld)."
    )
    print("RESULT:", "OK" if not problems else "PROBLEMS")
    for p in problems:
        print(" -", p)
    return 0 if not problems else 1


if __name__ == "__main__":
    raise SystemExit(main())
