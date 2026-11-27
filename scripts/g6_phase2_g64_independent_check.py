"""Independent QA of the G6.4/G6.5 report: re-derive key counts straight from the ledgers.

Deliberately does not import the analysis script: it re-reads the historical Opus ledger,
the GPT V3.5 ledger and the classifier ledgers with plain SQL/JSON and compares a set of
headline counts with the published aggregate report. It also checks the report for
restricted identifiers (unit ids, pattern ids, payload fingerprints, row-level fields).
Prints aggregate PASS/FAIL lines only.
"""

from __future__ import annotations

import hashlib
import json
import re
import sqlite3
import sys
from collections import Counter
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
R = ROOT / "data/processed/m1_1_c064_g6/restricted/g63"
ADJ = R / "adjudication"
FINAL = ROOT / "data/reports/c064_g6_phase2_g64_g65_analysis.json"
PARTIAL = ROOT / "data/reports/c064_g6_phase2_g64_g65_partial_analysis.json"
PARTIAL_PREFIX = "partial:"
APPROVED = "b8bd6d65c522a4e2300b1e006db88e08c7a058aff7fdfeb142be62c9dbdad961"
S0_SHA = "eec5834a5ebe9b8ef6eb49d4d420a1b7fc76bf5cea36e2b3e67dd68a615fac7a"


def ro(path: Path) -> sqlite3.Connection:
    return sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)


def classifier(name: str) -> set[str]:
    with ro(R / name) as db:
        return {
            pfp
            for (pfp,) in db.execute(
                "SELECT payload_fp FROM g6_attempts WHERE status='success' AND repeat_index=0"
            )
        }


def main() -> int:
    partial = "--partial" in sys.argv[1:]
    path = PARTIAL if partial else FINAL
    report: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
    checks: list[tuple[str, bool]] = []
    expected = "PARTIAL_AUDIT_NOT_FINAL" if partial else "COMPLETE_AI_ADJUDICATED"
    checks.append(
        (
            "report_status_and_protocol",
            report["status"] == expected and report["protocol_fingerprint"] == APPROVED,
        )
    )
    with ro(ADJ / "adjudication.sqlite3") as db:
        units = db.execute(
            "SELECT unit_id, segment, payload_fp, a_is, status, stage2 FROM units "
            "WHERE segment IN ('S-AUD-P','S-AUD-D')"
        ).fetchall()
    with ro(ADJ / "v3_5_audit.sqlite3") as db:
        outcomes = dict(
            db.execute("SELECT unit, status FROM outcomes WHERE protocol=?", (APPROVED,))
        )
        answers: dict[tuple[str, str, int], dict[str, Any]] = {}
        for uid, effort, stage, answer, model in db.execute(
            "SELECT unit, effort, stage, answer, model FROM attempts WHERE protocol=? AND "
            "answer IS NOT NULL",
            (APPROVED,),
        ):
            if model != "gpt-6.2-sol":
                checks.append(("gpt_model_identity", False))
            answers[uid, effort, stage] = json.loads(answer)
    pending = [u for u in units if u[4] in ("pending", "needs_medium")]
    if not partial:
        checks.append(
            (
                "every_remaining_unit_done_by_gpt",
                all(outcomes.get(u[0]) == "done" for u in pending),
            )
        )
    checks.append(("no_gpt_quarantine", all(s == "done" for s in outcomes.values())))
    checks.append(
        ("no_gpt_outcome_outside_remaining_roster", set(outcomes) <= {u[0] for u in pending})
    )
    provenance: Counter[str] = Counter()
    ratings: dict[str, Counter[str]] = {
        f"{a}:{arm}": Counter() for a in ("opus", "gpt") for arm in ("haiku", "jev")
    }
    all_supported: Counter[str] = Counter()
    for uid, segment, _, a_is, status, stage2 in units:
        if status == "no_subjects":
            provenance[f"{segment}:no_candidate_subjects"] += 1
            continue
        if status == "done":
            adjudicator, second = "opus", json.loads(stage2)
        elif outcomes.get(uid) != "done":
            provenance[f"{segment}:pending"] += 1
            continue
        else:
            effort = "medium" if (uid, "medium", 2) in answers else "low"
            adjudicator, second = "gpt", answers[uid, effort, 2]
            provenance[f"{segment}:gpt:{effort}"] += 1
        if adjudicator == "opus":
            provenance[f"{segment}:opus:low"] += 1
        b_is = "jev" if a_is == "haiku" else "haiku"
        for side, arm in (("A", a_is), ("B", b_is)):
            values = [item["rating"] for item in second[side]]
            if segment == "S-AUD-P":
                ratings[f"{adjudicator}:{arm}"].update(values)
            all_supported[f"{adjudicator}:{segment}:{arm}"] += all(v == "SUPPORTED" for v in values)
    published = {k: v for k, v in report["provenance"].items() if not k.startswith(PARTIAL_PREFIX)}
    checks.append(("provenance_counts_match", dict(provenance) == published))
    metrics = report["arm_metrics"]
    for key, counter in ratings.items():
        adjudicator, arm = key.split(":")
        checks.append(
            (
                f"probability_subject_ratings_{adjudicator}_{arm}",
                dict(counter) == metrics[adjudicator]["S-AUD-P"][arm]["subject_ratings"],
            )
        )
    for key, value in all_supported.items():
        adjudicator, segment, arm = key.split(":")
        published = metrics[adjudicator][segment][arm]["pattern_indicators_unweighted"]
        checks.append(
            (
                f"all_supported_{adjudicator}_{segment}_{arm}",
                published["all_supported"]["k"] == value,
            )
        )
    both = classifier("ledger_v3_1.sqlite3") & classifier("ledger_v3_2_jev.sqlite3")
    checks.append(
        (
            "every_adjudicated_unit_has_both_arms",
            all(u[2] in both for u in units if u[4] != "no_subjects"),
        )
    )
    snapshot = (R / "g64/s0_pre_event_snapshots.json").read_bytes()
    checks.append(("s0_snapshot_fingerprint", hashlib.sha256(snapshot).hexdigest() == S0_SHA))
    text = path.read_text(encoding="utf-8")
    identifiers = {u[0] for u in units} | {u[2] for u in units}
    manifest = json.loads((R / "sample_manifest.json").read_text(encoding="utf-8"))
    identifiers |= {e["pattern_id"] for e in manifest["entries"]}
    long_ids = {i for i in identifiers if len(i) >= 16}
    checks.append(
        ("no_pattern_or_payload_fingerprints_in_report", not any(i in text for i in long_ids))
    )
    checks.append(("no_unit_ids_as_values", not re.search(r'"[PD]\d{3}(#\d+)?"', text)))
    checks.append(
        (
            "no_row_level_fields",
            not re.search(
                r'"(?:error_mask|token_error_labels|student_ref|student_id|reference_tokens)"', text
            ),
        )
    )
    checks.append(("human_validation_disclaimer", report["human_validation"].startswith("NONE")))
    failed = [name for name, ok in checks if not ok]
    print(
        json.dumps(
            {"checks": len(checks), "passed": len(checks) - len(failed), "failed": failed}, indent=1
        )
    )
    return int(bool(failed))


if __name__ == "__main__":
    sys.exit(main())
