"""Check restricted projection graph fields against authorized raw reader.

Output aggregate counters only; does not export sentences, identifiers or outcomes.
"""

import json
from collections import Counter

from buildarticle.data.c064 import outcome_guard
from buildarticle.data.c064.g6.source import _iter_authorized
from buildarticle.data.c064.g6.store import STORE


def main() -> None:
    counts: Counter[str] = Counter()
    with outcome_guard.outcome_audit(), outcome_guard._g6_store_connection(STORE) as conn:
        rows = conn.execute(
            "SELECT event_id, student_ref, provider, payload FROM events ORDER BY rowid"
        )
        for row, (provider, event) in zip(rows, _iter_authorized(), strict=True):
            event_id, student, stored_provider, payload = row
            data = json.loads(payload)
            counts["events"] += 1
            if (event_id, student, stored_provider) != (
                event.event_id, event.student_ref, provider
            ):
                counts["identity_mismatch_events"] += 1
            source = [(t.token_id, t.head, t.dependency) for t in event.tokens]
            stored = [(t["token_id"], t["head"], t["dependency"]) for t in data["tokens"]]
            if source != stored:
                counts["graph_mismatch_events"] += 1
            counts["tokens"] += len(stored)
    print(json.dumps(dict(counts), sort_keys=True))


if __name__ == "__main__":
    main()
