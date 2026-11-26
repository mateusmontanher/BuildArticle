"""Aggregate, descriptive summary of the G6.3 Haiku arm (no identifiers, no adjudication).

Reads the restricted V3.1 ledger, the frozen sample manifest and the payloads; writes
data/reports/c064_g6_phase2_g63_haiku_interim.json. These are classifier outputs only:
EXPERIMENTAL, not validated, never labels. Quality (unsupported / missed / fabricated) needs
the blinded adjudication or human review and is not estimated here.
"""

from __future__ import annotations

import json
import sqlite3
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
RESTRICTED = ROOT / "data/processed/m1_1_c064_g6/restricted/g63"
OUT = ROOT / "data/reports/c064_g6_phase2_g63_haiku_interim.json"
PROTOCOL_FP = "d9ae0ed3fdf1dbcca9014a990f45712d3a096d8ec2765ca0db3970b500dc5b57"


def main() -> None:
    manifest = json.loads((RESTRICTED / "sample_manifest.json").read_text(encoding="utf-8"))
    by_fp = {e["payload_fp"]: e for e in manifest["entries"]}
    db = sqlite3.connect(RESTRICTED / "ledger_v3_1.sqlite3")
    bound = db.execute("SELECT fingerprint FROM g6_protocol").fetchone()[0]
    if bound != PROTOCOL_FP:
        raise SystemExit("ledger bound to another protocol")
    status: Counter[str] = Counter()
    failures: Counter[str] = Counter()
    for st, code, n in db.execute(
            "SELECT status, error_code, count(*) FROM g6_attempts GROUP BY status, error_code"):
        status[st] += n
        if code:
            failures[code] += n
    cells: dict[str, Counter[str]] = defaultdict(Counter)
    prior_cells: dict[str, Counter[str]] = defaultdict(Counter)
    detector: Counter[str] = Counter()
    for pfp, rep, raw in db.execute(
            "SELECT payload_fp, repeat_index, raw_response FROM g6_attempts "
            "WHERE status = 'success'"):
        if rep:
            continue
        entry = by_fp[pfp]
        out = json.loads(bytes(raw).decode("utf-8"))
        payload = json.loads((RESTRICTED / "payloads" / f"{pfp}.json").read_text(encoding="utf-8"))
        subjects = {s["subject_id"]: s for s in payload["candidate_subjects"]}
        key = f"{entry['split']}|{entry['kind']}"
        c = cells[key]
        c["events"] += 1
        c["subject_judgements"] += len(out["subjects"])
        states = [s["state"] for s in out["subjects"]]
        c["events_with_error_supported"] += int("ERROR_SUPPORTED" in states)
        c["events_without_candidates"] += int(not out["subjects"])
        for flag in ("error_outside_taxonomy", "unattributable_error", "insufficient_evidence",
                     "possible_annotation_defect"):
            c[f"event_flag:{flag}"] += int(bool(out["event"][flag]))
        for s in out["subjects"]:
            c[f"state:{s['state']}"] += 1
            c[f"assessability:{s['assessability']}"] += 1
            prior = subjects[s["subject_id"]]["correspondence_prior"]
            pc = prior_cells[f"{entry['kind']}|prior={prior}"]
            pc["judgements"] += 1
            pc[f"assessability:{s['assessability']}"] += 1
            pc[f"state:{s['state']}"] += 1
            if entry["kind"] == "correct":
                has_det = bool(subjects[s["subject_id"]]["detector_positions"])
                detector[f"detector={'yes' if has_det else 'no'}|haiku={s['state']}"] += 1
    obs = db.execute("""SELECT count(*), avg(cache_creation_tokens), avg(cache_read_tokens),
                        avg(output_tokens), avg(assistant_messages)
                        FROM g63_observed WHERE transcript IS NOT NULL""").fetchone()
    report = {
        "schema": "c064-g6-phase2-g63-haiku-interim-v1",
        "status": "INTERIM_DESCRIPTIVE_EXPERIMENTAL (classifier outputs; not adjudicated; "
        "never labels)",
        "protocol_fingerprint": PROTOCOL_FP,
        "sample_fingerprint": manifest["sample_fingerprint"],
        "ledger_status": dict(status),
        "failure_codes": dict(failures),
        "by_split_kind_primary_success": {k: dict(sorted(v.items())) for k, v in
                                          sorted(cells.items())},
        "by_correspondence_prior": {k: dict(sorted(v.items())) for k, v in
                                    sorted(prior_cells.items())},
        "correct_events_local_detector_vs_haiku_state": dict(sorted(detector.items())),
        "observed_usage_per_request": {
            "requests_with_transcript": obs[0],
            "mean_cache_creation_tokens": round(obs[1] or 0),
            "mean_cache_read_tokens": round(obs[2] or 0),
            "mean_output_tokens": round(obs[3] or 0),
            "mean_assistant_turns": round(obs[4] or 0, 2),
        },
    }
    OUT.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=1)[:6000])


if __name__ == "__main__":
    main()
