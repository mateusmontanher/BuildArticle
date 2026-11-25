"""Offline reproduction of the G5 review bundle (standard library only; run from the unzipped bundle root).

    python reproduce_offline.py

Recomputes from the sanitized aggregates only: member checksums, probabilistic agreement metrics (exact, mean
Jaccard, Wilson interval) from the opaque per-prompt subject sets, scenario subject counts from the decision matrix,
the scenario training sets from the support grid and reliability flags, sensitivity retention counts and
monotonicity, and the absence of restricted content markers. Raw-data recomputation needs the restricted local store.
"""

import csv
import hashlib
import json
import math
import sys
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
BASE = HERE.parent if HERE.name == "code" else HERE


def rd(rel: str) -> list[dict[str, str]]:
    with (BASE / rel).open(encoding="utf-8") as fh:
        return list(csv.DictReader(fh))


def wilson(k: int, n: int, z: float = 1.959964) -> tuple[float, float]:
    p = k / n
    den = 1 + z * z / n
    c = (p + z * z / (2 * n)) / den
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / den
    return max(0.0, c - h), min(1.0, c + h)


def main() -> int:
    checks: list[tuple[str, bool, str]] = []
    sums = json.loads((BASE / "checksums.json").read_text(encoding="utf-8"))
    for rel, sha in sums.items():
        p = BASE / rel
        checks.append((f"checksum {rel}", p.exists() and hashlib.sha256(p.read_bytes()).hexdigest() == sha, ""))

    agg = {(x["corpus"], x["stratum"]): x for x in json.loads((BASE / "tables/semantic_audit_aggregates.json").read_text(encoding="utf-8"))["strata"]}
    pairs = rd("tables/semantic_review_pairs_sanitized.csv")
    for corpus in ("SLAM", "STAPLE"):
        rows = [r for r in pairs if r["corpus"] == corpus and "A" in json.loads(r["membership"])]
        ex = jac = 0.0
        for r in rows:
            a, b = set(json.loads(r["production_subjects"])), set(json.loads(r["reviewer_subjects"]))
            ex += a == b
            jac += 1.0 if not (a | b) else len(a & b) / len(a | b)
        a_ = agg[(corpus, "A_probabilistic")]
        checks.append((f"{corpus} A n=100", len(rows) == 100, str(len(rows))))
        checks.append((f"{corpus} A exact", abs(ex / len(rows) - a_["exact_set_agreement"]) < 1e-9, f"{ex / len(rows):.4f}"))
        checks.append((f"{corpus} A mean Jaccard", abs(jac / len(rows) - a_["mean_jaccard"]) < 1e-9, f"{jac / len(rows):.4f}"))
        lo, hi = wilson(int(ex), len(rows))
        got = a_["exact_set_agreement_ci95_wilson"]
        checks.append((f"{corpus} A Wilson", abs(lo - got[0]) < 1e-9 and abs(hi - got[1]) < 1e-9, f"[{lo:.4f}, {hi:.4f}]"))

    scen = json.loads((BASE / "tables/proposed_eligibility_scenarios.json").read_text(encoding="utf-8"))
    dm = rd("tables/subject_decision_matrix.csv")
    checks.append(("decision matrix has 38 subjects", len(dm) == 38, str(len(dm))))
    for name, v in scen["scenarios"].items():
        cnt = Counter(r[f"{name}_shared_operational"] for r in dm)
        checks.append((f"{name} status counts", dict(sorted(cnt.items())) == v["counts"]["shared_operational"], str(dict(cnt))))
    grid = {r["subject_id"]: r for r in rd("tables/subject_support_grid.csv")}
    rel = {r["subject_id"]: r for r in rd("tables/subject_reliability.csv")}
    for name, smin, emin, dmin, block in (("A_permissive", 25, 2, 2, set()), ("B_intermediate", 100, 5, 3, {"SEMANTIC_REVIEW_REQUIRED"})):
        train = sorted(s for s, g in grid.items() if int(g[f"students_n_ge_{emin}_days_ge_{dmin}"]) >= smin
                       and rel[s].get("SLAM_reliability_flag") not in block)
        checks.append((f"{name} training set from grid", train == scen["scenarios"][name]["training_candidates"], str(len(train))))
    sens = rd("tables/sensitivity_analysis.csv")
    for r in sens:
        e, dd, s = int(r["min_exposures_per_student"]), int(r["min_active_days"]), int(r["min_students"])
        n = sum(1 for g in grid.values() if int(g[f"students_n_ge_{e}_days_ge_{dd}"]) >= s)
        if n != int(r["training_subjects_retained"]):
            checks.append((f"sensitivity row {s}/{e}/{dd}", False, str(n)))
            break
    else:
        checks.append(("sensitivity retained counts (144 rows) from grid", True, str(len(sens))))
    checks.append(("monotonicity recorded with 0 violations", scen["monotonicity"]["violations"] == 0, str(scen["monotonicity"])))
    checks.append(("policy PROPOSED_NOT_FROZEN", scen["status"] == "PROPOSED_NOT_FROZEN", scen["status"]))

    leak_markers = ('"original_prompt":', '"evidence":', '"student_id":', '"prompt_key":', '"reference_answer":',
                    '"uncertainty":', '"reason":')
    leaks = []
    for rel_ in sums:
        if rel_.endswith((".csv", ".json", ".md")):
            t = (BASE / rel_).read_text(encoding="utf-8")
            leaks += [f"{rel_}:{m}" for m in leak_markers if m in t]
    checks.append(("no restricted field markers in tables/report", not leaks, ";".join(leaks[:5])))

    ok = all(x[1] for x in checks)
    out = {"result": "PASS" if ok else "FAIL", "checks": len(checks), "failed": [x for x in checks if not x[1]]}
    print(json.dumps(out, indent=1))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
