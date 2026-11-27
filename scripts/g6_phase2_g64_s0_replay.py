"""Materialize causal pre-event S0 snapshots for the frozen G6.3 audit patterns (restricted).

Replays the fingerprint-verified training projection in the approved chronological order
(student, day batch), evaluates the S0 history *before* each day batch is applied, and keeps
the per-position (correct, incorrect) support only for events whose exact pattern belongs to
the frozen audit sample. Student references never leave this process; events are written
under opaque per-pattern indices. The output lives in the restricted G6.3 directory and is
never a sanitized artifact. No model is called.
"""

from __future__ import annotations

import hashlib
import json
import math
from collections import Counter
from itertools import groupby
from typing import Any

from g6_phase2_g63_adjudication import R

import buildarticle.data.c064.g6.inventory as inventory
from buildarticle.data.c064 import outcome_guard
from buildarticle.data.c064.g6.ranking import Event, History, Token
from buildarticle.data.c064.g6.store import STORE, VerifiedRows

OUT = R / "g64" / "s0_pre_event_snapshots.json"
SCHEMA = "c064-g6-phase2-g64-s0-snapshots-v1"


def main() -> None:
    manifest = json.loads((R / "sample_manifest.json").read_text(encoding="utf-8"))
    audit = {e["pattern_id"] for e in manifest["entries"] if e["split"] == "audit"}
    metadata, annotations, _ = inventory.load_inputs()
    pattern_of: dict[str, str] = {}
    counts: Counter[str] = Counter()
    with outcome_guard.outcome_audit(), outcome_guard._g6_store_connection(STORE) as cx:
        verified = VerifiedRows(cx)
        for event_id, _, _, _, raw in verified:
            payload = json.loads(raw)
            try:
                pattern = inventory._pattern(payload, annotations[metadata[event_id][0]])
            except (ValueError, TypeError, KeyError):
                counts["quarantined"] += 1
                continue
            fp = pattern.fingerprint()
            if fp in audit:
                pattern_of[event_id] = fp
        verified.check()
        if verified.count != len(metadata):
            raise ValueError("training event reconciliation failure")
        history = History("S0")
        snapshots: dict[str, list[dict[str, Any]]] = {fp: [] for fp in audit}
        rows = cx.execute(
            "SELECT student_ref, replay_order, payload, json_extract(payload, '$.header.days'), "
            "event_id FROM events ORDER BY student_ref, replay_order, event_id"
        )
        last_day: dict[str, float] = {}

        def day_key(row: Any) -> tuple[str, float]:
            day = float(row[3])
            if not math.isfinite(day) or day < 0:
                raise ValueError("invalid event timestamp")
            return row[0], day

        for (student, day), group in groupby(rows, key=day_key):
            if student in last_day and day <= last_day[student]:
                raise ValueError("event timestamps not chronological")
            last_day[student] = day
            grouped = list(group)
            order = grouped[0][1]
            events, ids = [], []
            for _, _, raw, _, event_id in grouped:
                data = json.loads(raw)
                if data.get("event_id") != event_id:
                    raise ValueError("store payload identity mismatch")
                events.append(
                    Event(
                        student,
                        order,
                        tuple(
                            Token(t["surface"], t["pos"] or None, int(t["outcome"]))
                            for t in data["tokens"]
                        ),
                    )
                )
                ids.append(event_id)
            estimates = history.evaluate_batch(tuple(events))
            for event_id, event, estimate in zip(ids, events, estimates, strict=True):
                owner = pattern_of.get(event_id)
                if owner is None:
                    continue
                counts["audit_events"] += 1
                snapshots[owner].append(
                    {
                        "event_has_errors": any(t.error for t in event.tokens),
                        "support": [[e.correct, e.incorrect] for e in estimate],
                    }
                )
    missing = sorted(fp for fp, rows_ in snapshots.items() if not rows_)
    if missing:
        raise ValueError(f"{len(missing)} audit patterns have no training events")
    OUT.parent.mkdir(parents=True, exist_ok=True)
    document = {
        "schema": SCHEMA,
        "sample_fingerprint": manifest["sample_fingerprint"],
        "representation": "S0",
        "prior": "Beta(1,1)",
        "batching": "per student and day; snapshot evaluated before the batch update",
        "patterns": {fp: snapshots[fp] for fp in sorted(snapshots)},
    }
    text = json.dumps(document, sort_keys=True, separators=(",", ":"))
    OUT.write_text(text, encoding="utf-8")
    print(
        json.dumps(
            {
                "audit_patterns": len(audit),
                "audit_events": counts["audit_events"],
                "quarantined_store_events": counts["quarantined"],
                "sha256": hashlib.sha256(text.encode("utf-8")).hexdigest(),
            }
        )
    )


if __name__ == "__main__":
    main()
