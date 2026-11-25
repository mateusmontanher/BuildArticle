"""Offline reproduction of the sanitized G5.1-R bundle (standard library only; run from the bundle root).

    python reproduce_offline.py

Recomputes, from the sanitized tables alone: checksums; candidate counts per defect; disposition counts; the 1:1 link
between approved dispositions, corrections and the annotation diff; the before/after per-subject deltas implied by the
corrections; and the absence of restricted columns. Prints one JSON object; exit 0 on PASS.
"""

import csv
import hashlib
import json
import sys
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
T = HERE / "tables"
SUBJECT = {"D1": ("STAPLE", "verb_forms.person_number_agreement"), "D2": ("SLAM", "pronouns.formal_informal_address")}
FORBIDDEN_COLUMNS = {"prompt_key", "original_prompt", "evidence", "evidence_text", "student_id", "reason", "criterion"}


def rows(name: str) -> list[dict[str, str]]:
    with (T / name).open(encoding="utf-8", newline="") as fh:
        return list(csv.DictReader(fh))


def main() -> int:
    checks: dict[str, bool] = {}
    sums = json.loads((HERE / "checksums.json").read_text(encoding="utf-8"))
    checks["checksums"] = all(
        hashlib.sha256((HERE / k).read_bytes()).hexdigest() == v for k, v in sums.items() if (HERE / k).exists()
    ) and all((HERE / k).exists() for k in sums)
    cand, adj, corr, diff = (rows(n) for n in ("candidate_manifest_sanitized.csv", "adjudication_sanitized.csv",
                                               "correction_manifest_sanitized.csv",
                                               "dry_run_annotation_diff_sanitized.csv"))  # fmt: skip
    summ = json.loads((T / "candidate_manifest_summary.json").read_text(encoding="utf-8"))
    cc = Counter(r["defect"] for r in cand)
    checks["candidate_counts_match_summary"] = all(cc[d] == summ["counts"][d]["candidates"] for d in SUBJECT)
    checks["every_candidate_has_one_disposition"] = sorted(r["candidate_id"] for r in cand) == sorted(
        r["candidate_id"] for r in adj
    )
    approved = {r["candidate_id"] for r in adj if r["approved_for_correction"] == "true"}
    checks["corrections_equal_approved_dispositions"] = approved == {r["candidate_id"] for r in corr}
    checks["corrections_are_confirmed_decisions"] = all(
        r["decision"] in ("CONFIRMED_OMISSION", "CONFIRMED_INCORRECT_INCLUSION") for r in corr
    )
    checks["diff_rows_equal_corrections"] = sorted(r["opaque_prompt"] for r in diff) == sorted(
        r["opaque_prompt"] for r in corr
    )
    checks["diff_has_no_removals"] = all(json.loads(r["removed"]) == [] for r in diff)
    stats = json.loads((T / "before_after_statistics.json").read_text(encoding="utf-8"))
    per = {(r["corpus"], r["subject_id"]): r for r in stats["per_subject"]}
    for d, (corpus, sid) in SUBJECT.items():
        n = sum(1 for r in corr if r["defect"] == d)
        checks[f"{d}_prompt_delta_equals_corrections"] = per[(corpus, sid)]["prompts_delta"] == n
        checks[f"{d}_incidence_delta_equals_corrections"] = stats["corpora"][corpus]["scalar"]["subject_incidences"][
            "delta"] == n  # fmt: skip
    others = [r for k, r in per.items() if k not in {(c, s) for c, s in SUBJECT.values()}]
    checks["no_other_subject_changed"] = all(r.get("prompts_delta", 0) == 0 for r in others)
    cols = set()
    for p in T.glob("*.csv"):
        with p.open(encoding="utf-8", newline="") as fh:
            cols |= set(next(csv.reader(fh), []))
    checks["no_restricted_columns"] = not (cols & FORBIDDEN_COLUMNS)
    failed = sorted(k for k, v in checks.items() if not v)
    print(json.dumps({"result": "FAIL" if failed else "PASS", "checks": len(checks), "failed": failed}, indent=1))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
