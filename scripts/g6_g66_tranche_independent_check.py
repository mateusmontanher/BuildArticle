"""Independent QA of G6.6 Tranche I (raw SQL + re-validation; prints PASS/FAIL per check)."""

from __future__ import annotations

import hashlib
import json
import pickle
import sqlite3
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src")]

from buildarticle.data.c064.g6.contract import (  # noqa: E402
    FORBIDDEN_KEY_WORDS,
    ContractViolation,
    parse_output,
    validate_output,
)

G66 = ROOT / "data/processed/m1_1_c064_g6/restricted/g66"
TRANCHE = int(sys.argv[1]) if len(sys.argv) > 1 else 1
T = G66 / f"tranche{TRANCHE}"
results: list[tuple[str, bool, str]] = []


def check(name: str, ok: bool, detail: object = "") -> None:
    results.append((name, bool(ok), str(detail)))


def ro(path: Path) -> sqlite3.Connection:
    return sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)


patterns = pickle.load((G66 / "patterns.pkl").open("rb"))
selection_text = (T / "selection.json").read_text(encoding="utf-8")
selection = json.loads(selection_text)["patterns"]
public_sel = json.loads(
    (ROOT / f"data/manifests/c064_g66_tranche{TRANCHE}_selection.json").read_text("utf-8")
)
others: set[str] = set()
for n in (1, 2, 3, 4):
    path = G66 / f"tranche{n}" / "selection.json"
    if n != TRANCHE and path.exists():
        others |= set(json.loads(path.read_text("utf-8"))["patterns"])
routes = json.loads((G66 / "routes_optimistic_v1.json").read_text("utf-8"))
remaining = set(routes["semantic_classifications_remaining"])

check("selection sha matches public manifest",
      hashlib.sha256(selection_text.encode()).hexdigest()
      == public_sel["restricted_selection_sha256"])
check("selection = 5,373 distinct patterns", len(selection) == len(set(selection)) == 5373)
check("selection subset of remaining erroneous inventory", set(selection) <= remaining)
check("no fully correct pattern selected",
      all(any(patterns[p].request.error_mask) for p in selection))
check("zero overlap with every other tranche manifest", not set(selection) & others,
      len(others))
check("remaining inventory 21,492; tranches never exceed it",
      len(remaining) == 21492 and len(set(selection) | others) <= 21492)

db = ro(T / "ledger_production.sqlite3")
scope = {r[0] for r in db.execute("SELECT cache_key FROM g6_scope")}
check("ledger scope = selection", scope == set(selection))
succ = db.execute("SELECT cache_key, raw_response, model, prompt_version, billing, cost_nano_usd "
                  "FROM g6_attempts WHERE status='success'").fetchall()
per_key = Counter(r[0] for r in succ)
check("exactly one success per tranche pattern",
      set(per_key) == set(selection) and set(per_key.values()) == {1})
check("subscription billing, zero cost, haiku alias, batch prompt",
      all(r[2] == "haiku" and r[3] == "g6.6-haiku-batch-prompt-v1" and r[4] == "subscription"
          and r[5] == 0 for r in succ))
invalid = 0
projections: Counter[str] = Counter()
for key, raw, *_ in succ:
    obj = json.loads(bytes(raw))
    body = {k: v for k, v in obj.items() if k != "item_id"}
    try:
        out = parse_output(json.dumps(body))
        validate_output(patterns[key].request, out)
    except ContractViolation:
        invalid += 1
        continue
    n_tok = len(patterns[key].request.error_mask)
    for s in out.subjects:
        # evidence positions inside the reference; ABSTAIN projection from the raw state
        if any(not 0 <= p < n_tok for p in s.direct_positions + s.relational_positions):
            invalid += 1
        y = {"ERROR_SUPPORTED": "1", "CORRECT_SUPPORTED": "0"}.get(s.state.value, "abstain")
        projections[y] += 1
check("every stored success re-validates against its own pattern (schema, candidates, "
      "positions)", invalid == 0, invalid)
check("raw output preserved for every success", all(raw for _, raw, *_ in succ))
attempts = Counter(s for (s,) in db.execute("SELECT status FROM g6_attempts"))
check("no quarantine, no in-flight reservation",
      attempts.get("quarantined", 0) == 0 and attempts.get("reserved", 0) == 0, dict(attempts))
retry_ok = db.execute("SELECT count(*) FROM g6_attempts WHERE attempt_no > 2").fetchone()[0]
check("at most one retry per pattern", retry_ok == 0)
fails = db.execute("SELECT count(*) FROM g6_attempts WHERE status='invalid_output'").fetchone()[0]
check("validity after retry >= 0.95 and primary invalid rate <= 0.20",
      len(per_key) / len(selection) >= 0.95 and fails / len(selection) <= 0.20,
      f"{fails} invalid primary outputs")

batches = db.execute("SELECT batch_id, plan, transcript, results FROM g66_batches").fetchall()
models: Counter[str] = Counter()
contamination = spurious = corrected = corrected_kept = 0
for _, _, transcript, res in batches:
    tr = json.loads(transcript or "null") or {}
    for m in tr.get("models", []):
        models[m] += 1
    if tr.get("self_corrected"):
        corrected += 1
        corrected_kept += bool(tr.get("initial_write"))
    r = json.loads(res or "{}")
    spurious += r.get("spurious_empty_unknown_lines", 0)
    contamination += r.get("unknown_item", 0) - r.get("spurious_empty_unknown_lines", 0) \
        + r.get("duplicate_item", 0)
check("all transcripts identify claude-haiku-5-5 only",
      set(models) - {"<synthetic>"} == {"claude-haiku-5-5"}, dict(models))
check("no batch contamination (duplicates or unknown items carrying subjects)",
      contamination == 0, f"contamination={contamination} spurious_empty={spurious}")
check("self-corrected batches keep their raw initial write",
      corrected == corrected_kept, f"{corrected_kept}/{corrected}")
print("ABSTAIN projection of stored subject rows:", dict(projections))

forbidden = 0
for path in (T / "runs").glob("*/input.jsonl"):
    for line in path.read_text(encoding="utf-8").splitlines():
        for key in json.loads(line):
            if set(key.lower().split("_")) & FORBIDDEN_KEY_WORDS:
                forbidden += 1
check("no forbidden (student/time/split/...) key in any production input", forbidden == 0)

cdb = ro(G66 / "tranche1" / "ledger_canary.sqlite3")
canary_keys = [
    r[0] for r in cdb.execute("SELECT cache_key FROM g6_attempts WHERE status='success'")
]
check("canaries are separate from production", not set(canary_keys) & scope, len(canary_keys))
progress = json.loads(
    (ROOT / f"data/reports/c064_g66_tranche{TRANCHE}_progress.json").read_text("utf-8")
)
check("checkpoints 250/1,000/2,500/5,373 recorded",
      set(progress["checkpoints"]) == {"250", "1000", "2500", "5373"})
check("canary ABSTAIN agreement >= 0.90",
      progress["current"]["canary"]["abstain_agreement"] >= 0.90,
      progress["current"]["canary"]["abstain_agreement"])

for name, ok, detail in results:
    print(f"{'PASS' if ok else 'FAIL'}  {name}  {detail}")
passed = sum(ok for _, ok, _ in results)
print(f"{passed}/{len(results)} checks passed")
(ROOT / f"data/reports/c064_g66_tranche{TRANCHE}_independent_check.json").write_text(
    json.dumps({"passed": passed, "total": len(results),
                "checks": [{"name": n, "pass": ok} for n, ok, _ in results]}, indent=2) + "\n",
    encoding="utf-8")
sys.exit(0 if passed == len(results) else 1)
