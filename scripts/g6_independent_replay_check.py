"""Independent aggregate replay check; reads only the guarded G6 training store."""

import json
import math
import unicodedata
from collections import defaultdict
from itertools import groupby

from buildarticle.data.c064 import outcome_guard
from buildarticle.data.c064.g6.store import STORE


def main() -> None:
    sums = [[0, 0.0, 0.0, 0], [0, 0.0, 0.0, 0]]
    state: list[defaultdict[tuple[str | None, ...], list[int]]] = [
        defaultdict(lambda: [0, 0]), defaultdict(lambda: [0, 0])
    ]
    with outcome_guard.outcome_audit(), outcome_guard._g6_store_connection(STORE) as db:
        rows = db.execute("SELECT student_ref, json_extract(payload, '$.header.days'), payload "
                          "FROM events ORDER BY student_ref, replay_order, event_id")
        for (student, _), group in groupby(rows, lambda r: (r[0], float(r[1]))):
            pending = []
            for _, _, payload in group:
                for token in json.loads(payload)["tokens"]:
                    word = unicodedata.normalize("NFC", token["surface"])
                    keys = ((student, word), (student, word, token["pos"] or None))
                    error = token["outcome"]
                    for arm in range(2):
                        correct, incorrect = state[arm][keys[arm]]
                        p = (correct + 1) / (correct + incorrect + 2)
                        sums[arm][0] += 1
                        sums[arm][1] += (p - (1 - error)) ** 2
                        sums[arm][2] -= math.log(p if not error else 1 - p)
                        sums[arm][3] += int(correct + incorrect == 0)
                    pending.append((keys, error))
            for keys, error in pending:
                for arm in range(2):
                    state[arm][keys[arm]][error] += 1
    print(json.dumps({name: {"observations": s[0], "brier": s[1] / s[0],
                                  "log_loss": s[2] / s[0], "cold_start_rate": s[3] / s[0]}
                      for name, s in zip(("S0", "S1"), sums, strict=True)}, sort_keys=True))


if __name__ == "__main__":
    main()
