"""Independent recomputation of the remaining S0/S1 diagnostics (macro, coverage, support).

Complements ``g6_independent_replay_check.py`` (micro metrics only). Does not import the
ranking or comparison modules. Compares with the committed diagnostics JSON and prints
check names, PASS/FAIL and aggregate numbers only. Does not expand the experiment: same
arms, prior, normalization, tie policy and training population.
"""

from __future__ import annotations

import hashlib
import json
import math
import unicodedata
from collections import defaultdict
from itertools import groupby
from pathlib import Path

from buildarticle.data.c064 import outcome_guard
from buildarticle.data.c064.g6.store import STORE

ROOT = Path(__file__).resolve().parents[1]
REPORT = ROOT / "data/reports/c064_g6_comparison_complete_diagnostics.json"
OUTPUT = ROOT / "data/processed/m1_1_c064_g6/sanitized/independent_replay_full_check.json"
EXPECTED_STORE = "6ed4f9b25f4ba3a4deb0f828fd908ee8f29d27624962d3d9e640bb9946b52938"
TOL = 1e-9


def band(n: int) -> str:
    for limit, name in ((1, "0"), (3, "1-2"), (5, "3-4"), (10, "5-9"), (20, "10-19")):
        if n < limit:
            return name
    return "20+"


def main() -> None:
    committed = json.loads(REPORT.read_text(encoding="utf-8"))
    state: list[defaultdict[tuple[str | None, ...], list[int]]] = [
        defaultdict(lambda: [0, 0]),
        defaultdict(lambda: [0, 0]),
    ]
    student: defaultdict[str, list[list[float]]] = defaultdict(
        lambda: [[0, 0.0, 0.0], [0, 0.0, 0.0]]
    )
    supports: list[list[int]] = [[], []]
    accuracy = [0, 0]
    bands: list[defaultdict[str, list[float]]] = [
        defaultdict(lambda: [0, 0.0, 0.0]),
        defaultdict(lambda: [0, 0.0, 0.0]),
    ]
    digest = hashlib.sha256()
    with outcome_guard.outcome_audit(), outcome_guard._g6_store_connection(STORE) as db:
        for row in db.execute(
            "SELECT event_id, student_ref, provider, replay_order, payload "
            "FROM events ORDER BY rowid"
        ):
            digest.update(
                (json.dumps(row, ensure_ascii=False, separators=(",", ":")) + "\n").encode()
            )
        rows = db.execute(
            "SELECT student_ref, json_extract(payload, '$.header.days'), payload "
            "FROM events ORDER BY student_ref, replay_order, event_id"
        )
        for (ref, _), group in groupby(rows, lambda r: (r[0], float(r[1]))):
            pending = []
            for _, _, payload in group:
                for token in json.loads(payload)["tokens"]:
                    word = unicodedata.normalize("NFC", token["surface"])
                    keys = ((ref, word), (ref, word, token["pos"] or None))
                    y_correct = 1 - token["outcome"]
                    for arm in range(2):
                        c, f = state[arm][keys[arm]]
                        p = (c + 1) / (c + f + 2)
                        brier = (p - y_correct) ** 2
                        loss = -math.log(p if y_correct else 1 - p)
                        cell = student[ref][arm]
                        cell[0] += 1
                        cell[1] += brier
                        cell[2] += loss
                        supports[arm].append(c + f)
                        accuracy[arm] += int((p >= 0.5) == bool(y_correct))
                        b = bands[arm][band(c + f)]
                        b[0] += 1
                        b[1] += brier
                        b[2] += loss
                    pending.append((keys, token["outcome"]))
            for keys, error in pending:
                for arm in range(2):
                    state[arm][keys[arm]][error] += 1
    checks: dict[str, bool] = {"store_fingerprint": digest.hexdigest() == EXPECTED_STORE}
    summary: dict[str, dict[str, float]] = {}
    for arm, name in enumerate(("S0", "S1")):
        ref_arm = committed["arms"][name]
        cells = [v[arm] for v in student.values()]
        total = sum(c[0] for c in cells)
        ordered = sorted(supports[arm])
        values = {
            "brier_student_macro": sum(c[1] / c[0] for c in cells) / len(cells),
            "log_loss_student_macro": sum(c[2] / c[0] for c in cells) / len(cells),
            "accuracy_micro": accuracy[arm] / total,
            "support_mean": sum(ordered) / len(ordered),
            "stored_keys": len(state[arm]),
        }
        for key, value in values.items():
            checks[f"{name}.{key}"] = abs(ref_arm[key] - value) <= TOL
        checks[f"{name}.support_at_least"] = all(
            abs(ref_arm["support_at_least"][str(k)] - sum(n >= k for n in ordered) / total) <= TOL
            for k in (1, 3, 5, 10, 20)
        )
        checks[f"{name}.support_quantiles"] = all(
            ref_arm["support_quantiles"][str(q)] == ordered[int((len(ordered) - 1) * q)]
            for q in (0.0, 0.25, 0.5, 0.75, 0.9, 0.99, 1.0)
        )
        checks[f"{name}.support_bands"] = all(
            committed["strata"][f"support_{label}"][name]["observations"] == cell[0]
            and abs(committed["strata"][f"support_{label}"][name]["brier"] - cell[1] / cell[0])
            <= TOL
            and abs(committed["strata"][f"support_{label}"][name]["log_loss"] - cell[2] / cell[0])
            <= TOL
            for label, cell in bands[arm].items()
        )
        summary[name] = {k: float(v) for k, v in values.items()}
    differences = [(v[1][1] / v[1][0]) - (v[0][1] / v[0][0]) for v in student.values()]
    paired = committed["student_paired_differences"]["brier"]
    n = len(differences)
    checks["paired.brier_fractions"] = (
        abs(paired["fraction_s0_better"] - sum(d > 0 for d in differences) / n) <= TOL
        and abs(paired["fraction_s1_better"] - sum(d < 0 for d in differences) / n) <= TOL
    )
    checks["paired.student_count"] = n == committed["students"] == 1815
    result = {
        "schema": "g6-independent-replay-full-check-v1",
        "checks": dict(sorted(checks.items())),
        "passed": sum(checks.values()),
        "total": len(checks),
        "recomputed": summary,
    }
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps(result, sort_keys=True))
    if not all(checks.values()):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
