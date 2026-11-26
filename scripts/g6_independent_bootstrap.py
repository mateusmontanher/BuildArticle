"""Independent clustered bootstrap check over the authorized local G6 projection."""

import json
import math
import random
import unicodedata
from collections import defaultdict
from itertools import groupby

from buildarticle.data.c064 import outcome_guard
from buildarticle.data.c064.g6.store import STORE


def main() -> None:
    counts: dict[tuple[str, str, str | None], list[int]] = defaultdict(lambda: [0, 0])
    student_totals: dict[str, list[float]] = defaultdict(lambda: [0.0] * 5)
    with outcome_guard.outcome_audit(), outcome_guard._g6_store_connection(STORE) as db:
        rows = db.execute("SELECT student_ref, json_extract(payload, '$.header.days'), payload "
                          "FROM events ORDER BY student_ref, replay_order, event_id")
        for (student, _), group in groupby(rows, lambda r: (r[0], float(r[1]))):
            pending = []
            for _, _, payload in group:
                for token in json.loads(payload)["tokens"]:
                    surface = unicodedata.normalize("NFC", token["surface"])
                    pos = token["pos"] or None
                    # Prefixes distinguish S0 and S1 even if POS is missing.
                    keys = ((student, "0" + surface, None), (student, "1" + surface, pos))
                    error = token["outcome"]
                    total = student_totals[student]
                    total[0] += 1
                    for arm, key in enumerate(keys):
                        c, f = counts[key]
                        p = (c + 1) / (c + f + 2)
                        total[1 + arm] += (p - (1 - error)) ** 2
                        total[3 + arm] -= math.log(p if not error else 1 - p)
                    pending.append((keys, error))
            for keys, error in pending:
                for key in keys:
                    counts[key][error] += 1
    students = list(student_totals.values())
    rng = random.Random(6201)
    intervals = {}
    for label, left, right in (("brier", 1, 2), ("log_loss", 3, 4)):
        diffs = []
        for _ in range(1000):
            sample = rng.choices(students, k=len(students))
            diffs.append(sum(x[right] - x[left] for x in sample) / sum(x[0] for x in sample))
        diffs.sort()
        intervals[label] = [diffs[int(999 * q)] for q in (0.025, 0.975)]
    print(json.dumps(intervals, sort_keys=True))


if __name__ == "__main__":
    main()
