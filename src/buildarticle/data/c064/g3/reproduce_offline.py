"""Offline reproduction of the G3 metrics and readiness criteria from the review bundle (no network, stdlib only).

Run from the extracted bundle root:  python code/reproduce_offline.py
It re-computes every metric in ``analysis/quantitative_summary.json`` from ``analysis/analysis_input.json`` with
``code/metrics.py``, re-evaluates the frozen acceptance criteria, and checks every member checksum in ``manifest.json``.
Semantic and evidence-span checks that need the restricted prompt text cannot be reproduced from this archive.
"""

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
        raise RuntimeError("network access is disabled in offline reproduction")

    socket.socket.connect = deny  # type: ignore[method-assign]
    socket.create_connection = deny  # type: ignore[assignment]


def _load_metrics() -> Any:
    spec = importlib.util.spec_from_file_location("g3_metrics", ROOT / "code/metrics.py")
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    sys.modules["g3_metrics"] = mod
    spec.loader.exec_module(mod)
    return mod


def _same(a: Any, b: Any, path: str, diffs: list[str]) -> None:
    if isinstance(a, dict) and isinstance(b, dict):
        for k in sorted(set(a) | set(b)):
            if k not in a or k not in b:
                diffs.append(f"{path}/{k}: missing on one side")
            else:
                _same(a[k], b[k], f"{path}/{k}", diffs)
    elif isinstance(a, list) and isinstance(b, list):
        if len(a) != len(b):
            diffs.append(f"{path}: length {len(a)} != {len(b)}")
        else:
            for i, (x, y) in enumerate(zip(a, b, strict=True)):
                _same(x, y, f"{path}[{i}]", diffs)
    elif isinstance(a, float) or isinstance(b, float):
        if a is None or b is None or abs(float(a) - float(b)) > 1e-9:
            diffs.append(f"{path}: {a} != {b}")
    elif a != b:
        diffs.append(f"{path}: {a!r} != {b!r}")


def _check(op: str, v: float, ref: float) -> bool:
    return {">=": v >= ref, "<=": v <= ref, "==": v == ref}[op]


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
    mt = _load_metrics()
    data = json.loads((ROOT / "analysis/analysis_input.json").read_text(encoding="utf-8"))
    stored = json.loads((ROOT / "analysis/quantitative_summary.json").read_text(encoding="utf-8"))
    fresh = mt.compute_all(data)
    diffs: list[str] = []
    _same(json.loads(json.dumps(fresh)), stored["metrics"], "metrics", diffs)
    problems += diffs
    verdict = json.loads(
        (ROOT / "readiness/final_readiness_verdict.json").read_text(encoding="utf-8")
    )
    crit = json.loads((ROOT / "readiness/acceptance_criteria.json").read_text(encoding="utf-8"))
    cc = crit["classifier_criteria_fresh_sample"]
    dc = crit["diagnostic_criteria"]
    m = fresh
    st = m["structural"]["fresh:combined"]
    sb = m["stability"]["fresh:combined"]["full_raw_taxonomy"]
    values = {
        "post_retry_structural_validity": st["post_retry_validity"]["value"],
        "first_attempt_structural_validity_strict": st["first_attempt_validity_strict"]["value"],
        "combined_exact_set_agreement": sb["exact_subject_set_agreement"]["value"],
        "combined_mean_jaccard": sb["mean_jaccard"],
        "mean_jaccard_slam_es": m["stability"]["fresh:slam_es"]["full_raw_taxonomy"][
            "mean_jaccard"
        ],
        "mean_jaccard_staple_en": m["stability"]["fresh:staple_en"]["full_raw_taxonomy"][
            "mean_jaccard"
        ],
        "combined_micro_f1_strict": m["reference"]["combined"]["strict"]["micro_f1"],
        "diagnostic_expected_shared_concept_recovery": m["diagnostics"]["pooled"][
            "expected_shared_concepts_recovered"
        ]["value"],
        "diagnostic_prohibited_subject_assignment_rate": m["diagnostics"]["pooled"][
            "prohibited_subject_assignment_rate"
        ]["value"],
    }
    specs = {
        "post_retry_structural_validity": cc["post_retry_structural_validity"],
        "first_attempt_structural_validity_strict": cc["first_attempt_structural_validity"],
        "combined_exact_set_agreement": cc["combined_exact_set_agreement_between_passes"],
        "combined_mean_jaccard": cc["combined_mean_jaccard_between_passes"],
        "mean_jaccard_slam_es": cc["mean_jaccard_per_language"],
        "mean_jaccard_staple_en": cc["mean_jaccard_per_language"],
        "combined_micro_f1_strict": cc["combined_micro_f1_vs_fresh_provisional_reference"],
        "diagnostic_expected_shared_concept_recovery": dc["expected_shared_concept_recovery"],
        "diagnostic_prohibited_subject_assignment_rate": dc["prohibited_subject_assignment_rate"],
    }
    stored_crit = {r["criterion"]: r for r in verdict["criteria_results"]}
    for cid, v in values.items():
        ok = _check(specs[cid]["op"], v, specs[cid]["value"])
        sr = stored_crit[cid]
        if bool(sr["passed"]) != ok or abs(sr["value"] - v) > 1e-5:
            problems.append(
                f"criterion {cid}: recomputed {v} passed={ok}, stored {sr['value']} passed={sr['passed']}"
            )
    print(
        f"members checked: {len(manifest['member_sha256'])}; metric groups recomputed: {len(fresh)}; criteria re-evaluated: {len(values)}"
    )
    if problems:
        print("OFFLINE REPRODUCTION FAILED")
        for p in problems[:30]:
            print(" -", p)
        return 1
    print(
        "OFFLINE REPRODUCTION OK: all metrics and acceptance criteria reproduced; all member checksums match"
    )
    print(
        "Not reproducible from this archive: semantic judgements and evidence-span checks that need the restricted prompt text."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
