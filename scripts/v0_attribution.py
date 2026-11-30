"""V0 external attribution driver (decision D1 of data/manifests/v0_decision_register_v1.json).

Re-applies, unchanged, the frozen A1 source-only protocol and the frozen G6.6 batched attribution
protocol to the PROJECT_VALIDATION cache misses. Every artifact is written under
``data/processed/m2_validation/restricted/attribution`` (git-ignored); nothing is written to any
training cache. Inference is performed by native Claude Code Haiku subagents on the prepared run
directories; this script never calls a model and never spends API credit.

    a1-prepare [--count K]          prepare A1 run dirs (233 validation-only prompts)
    a1-ingest BATCH... --model M    validate and record A1 outputs
    a1-status
    g66-inventory                   validation error patterns without a frozen G6.6 attribution
    g66-freeze                      freeze the V0 G6.6 execution protocol (from tranche 4)
    g66-prepare [--count K]         prepare G6.6 run dirs (25 items; canary every 10th batch)
    g66-wave K                      ingest finished G6.6 batches, then prepare K more
    g66-status
"""

from __future__ import annotations

import argparse
import contextlib
import csv
import gzip
import hashlib
import io
import json
import pickle
import sqlite3
import sys
import time
from collections import Counter
from collections.abc import Callable
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))

import g6_g66_tranche as tr  # noqa: E402

import buildarticle.data.c064.g6.batch as bt  # noqa: E402
from buildarticle.data.c064.g6 import ledger  # noqa: E402
from buildarticle.data.c064.g6.contract import payload_fingerprint  # noqa: E402
from buildarticle.data.c064.g31 import taxonomy_v21 as t21  # noqa: E402
from buildarticle.data.c064.scale import batching, offline, runner  # noqa: E402
from buildarticle.data.c064.scale import protocol as scale_protocol  # noqa: E402
from buildarticle.data.v0 import access  # noqa: E402
from buildarticle.data.v0 import contract as v0  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / v0.OUTPUT_ROOT / "attribution"
A1_DIR = OUT / "a1"
A1_STORE = A1_DIR / "store.sqlite"
A1_RUNS = A1_DIR / "runs"
G66_DIR = OUT / "g66"
PATTERNS = G66_DIR / "patterns.pkl"
SELECTION = G66_DIR / "selection.json"
RUNS = G66_DIR / "runs"
LEDGER = G66_DIR / "ledger_production.sqlite3"
CANARY = G66_DIR / "ledger_canary.sqlite3"
REGISTER = ROOT / "data/manifests/v0_decision_register_v1.json"
PROTOCOL = ROOT / "data/manifests/v0_g66_execution_protocol.json"
BASE_PROTOCOL = ROOT / "data/manifests/c064_g66_tranche4_execution_protocol.json"
PROGRESS = ROOT / "data/reports/v0_attribution_progress.json"
INVENTORY = ROOT / "data/processed/m1_1_c064_g1/slam/slam_prompt_inventory.csv.gz"
SEED = "v0-validation-attribution-20261129"
CANARY_EVERY = 10
BATCH = 25


def _canonical_fp(doc: Any) -> str:
    text = json.dumps(doc, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _h(*parts: str) -> str:
    return hashlib.sha256("|".join(parts).encode("utf-8")).hexdigest()


def register() -> dict[str, Any]:
    doc: dict[str, Any] = json.loads(REGISTER.read_text(encoding="utf-8"))
    body = {k: v for k, v in doc.items() if k != "fingerprint"}
    if doc.get("fingerprint") != _canonical_fp(body):
        raise SystemExit("REFUSED: V0 decision register fingerprint mismatch")
    if doc["decisions"]["D1_external_attribution"]["status"] != "AUTHORIZED_CONDITIONAL":
        raise SystemExit("REFUSED: external attribution not authorized for V0")
    auth = access.load_authorization(ROOT)
    if (
        not auth.external_inference
        or auth.document["decision_register"]["fingerprint"] != doc["fingerprint"]
    ):
        raise SystemExit("REFUSED: V0 authorization manifest does not bind the decision register")
    return doc


# ------------------------------------------------------------------------------------------ A1


def a1_units() -> dict[str, dict[str, str]]:
    """Validation-present prompts without a training A1 annotation (never a test-only prompt)."""
    trained = access.load_a1_annotations(ROOT)
    units: dict[str, dict[str, str]] = {}
    with gzip.open(INVENTORY, "rt", encoding="utf-8", newline="") as handle:
        for row in csv.DictReader(handle):
            if int(row["event_count_validation"]) == 0 or row["prompt_key"] in trained:
                continue
            if (row["language"], row["direction"]) != ("es", "es_to_en"):
                raise SystemExit("A1 language/direction mismatch")
            units[row["prompt_key"]] = {
                "prompt_key": row["prompt_key"],
                "language": row["language"],
                "original_prompt": row["original_prompt"],
                "provider_partition": "validation",
            }
    if len(units) != 233:
        raise SystemExit(f"unexpected A1 validation miss inventory: {len(units)}")
    return units


def a1_supervisor() -> runner.Supervisor:
    reg = register()
    d1 = reg["decisions"]["D1_external_attribution"]
    record = {
        "records": {
            "A1": {
                "corpus": "slam",
                "authorize_A1_SLAM": True,
                "noncommercial_academic_purpose": True,
                "required_attribution_preserved": True,
                "external_processing_conditions_verified": True,
                "provenance": {
                    "source": d1["source"],
                    "statement": "V0 External Attribution - CONDITIONAL AUTHORIZATION APPROVED "
                    "(233 A1 source-only prompts; frozen A1 protocol; subscription; batch 25; "
                    "USD 0 API ceiling)",
                    "recorded_at": d1["date"],
                },
            }
        }
    }
    doc = scale_protocol.load_frozen()
    store = offline.open_store(doc, path=A1_STORE)
    units = a1_units()
    order = batching.order_keys(sorted(units), batching.phase_seed("A1"))
    store.seed_units(
        "A1",
        "primary",
        [{"prompt_key": k, "language": "es", "ordinal": i} for i, k in enumerate(order, 1)],
    )
    return runner.Supervisor(
        "A1",
        store,
        t21.load_frozen(),
        units,
        run_root=A1_RUNS,
        manifest_fingerprint=reg["fingerprint"],
        reserved=frozenset(),
        record=record,
        checkpoint_dir=A1_DIR / "checkpoints",
    )


def a1_prepare(count: int) -> None:
    sup = a1_supervisor()
    plan = batching.plan_batches("A1", sorted(sup.units), {k: "es" for k in sup.units})
    prepared = []
    for _ in range(count):
        fresh, retry = sup.pending()
        todo = set(fresh or retry)
        batch = next((b for b in plan if set(b["members"]) & todo), None)
        if batch is None:
            break
        info = sup.prepare([k for k in batch["members"] if k in todo])
        prepared.append({"batch_id": info["batch_id"], "size": info["size"],
                         "task": info["task_message"]})  # fmt: skip
    print(json.dumps(prepared, indent=1))


def a1_ingest(batches: list[str], model: str) -> None:
    sup = a1_supervisor()
    print(json.dumps([sup.ingest(b, observable_model=model) for b in batches], indent=1))


def a1_status() -> None:
    sup = a1_supervisor()
    print(json.dumps({"resume": sup.resume(), "usage": sup.store.usage("A1")}, indent=1))


# ---------------------------------------------------------------------------------------- G6.6


def g66_inventory() -> None:
    """Validation erroneous patterns with candidates but no frozen G6.6 attribution."""
    from buildarticle.data.v0.observations import build_observations

    register()
    inp = access.open_inputs(ROOT, verify_store=False)
    annotations = access.load_a1_annotations(ROOT, include_validation=True)
    g67 = access.open_g67(ROOT)
    try:
        cache = access.load_pattern_cache(g67)
    finally:
        g67.close()
    obs = build_observations(
        access.iter_validation_events(inp.population, ROOT),
        inp.population.events,
        annotations,
        cache,
        frozenset(inp.p30),
        inp.np5,
        inp.parameters.negative_duration_fill,
        attributions={},
        keep_patterns=True,
        a1_quarantined=access.load_v0_a1_quarantined(ROOT),
    )
    patterns = obs.pattern_objects
    G66_DIR.mkdir(parents=True, exist_ok=True)
    with PATTERNS.open("wb") as handle:
        pickle.dump(patterns, handle)
    order = sorted(patterns, key=lambda pid: _h(SEED, "dispatch", pid))
    SELECTION.write_text(json.dumps({"seed": SEED, "patterns": order}), encoding="utf-8")
    print(json.dumps({
        "pending_patterns": len(patterns),
        "pending_events": obs.counts["pending_semantic_events"],
        "pending_source_prompts": obs.counts["pending_source_prompts"],
        "selection_sha256": hashlib.sha256(SELECTION.read_bytes()).hexdigest(),
        "patterns_pkl_sha256": hashlib.sha256(PATTERNS.read_bytes()).hexdigest(),
    }, indent=1))  # fmt: skip


def g66_freeze() -> None:
    reg = register()
    base = json.loads(BASE_PROTOCOL.read_text(encoding="utf-8"))
    if base["fingerprint"] != _canonical_fp(base["protocol"]):
        raise SystemExit("base G6.6 protocol fingerprint mismatch")
    selection = json.loads(SELECTION.read_text(encoding="utf-8"))["patterns"]
    protocol = {
        **base["protocol"],
        "name": "V0 validation G6.6 execution protocol (frozen Tranche 4 protocol applied to "
        "PROJECT_VALIDATION cache misses; no change to semantic inputs, model, prompt, output "
        "contract, validation, retry or halts)",
        "base_protocol_fingerprint": base["fingerprint"],
        "authorization_fingerprint": reg["fingerprint"],
        "selection_sha256": hashlib.sha256(SELECTION.read_bytes()).hexdigest(),
        "population": f"PROJECT_VALIDATION error patterns without frozen attribution: "
        f"{len(selection)}",
        "namespace": "data/processed/m2_validation/restricted/attribution/g66 (never a "
        "training cache)",
        "canary": "one adjudicated training audit pattern in every 10th batch (V0 canary "
        "ledger; reference-only, never a result)",
    }
    doc = {"status": "FROZEN", "fingerprint": _canonical_fp(protocol), "protocol": protocol,
           "frozen_at_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}  # fmt: skip
    if PROTOCOL.exists():
        old = json.loads(PROTOCOL.read_text(encoding="utf-8"))
        if old["fingerprint"] != doc["fingerprint"]:
            raise SystemExit("REFUSED: a different V0 G6.6 protocol is already frozen")
        print(json.dumps({"frozen": old["fingerprint"], "unchanged": True}))
        return
    PROTOCOL.write_text(
        json.dumps(doc, indent=2, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n"
    )
    print(json.dumps({"frozen": doc["fingerprint"]}))


_PATTERNS: dict[str, Any] | None = None


def _patterns() -> dict[str, Any]:
    global _PATTERNS
    if _PATTERNS is None:
        with PATTERNS.open("rb") as handle:
            _PATTERNS = pickle.load(handle)
    return _PATTERNS


def _payload(pid: str, source: str) -> dict[str, Any]:
    pattern = _patterns()[pid] if source == "main" else tr._patterns()[pid]
    import g6_phase2_g63 as g63

    from buildarticle.data.c064.g6.contract import load_definitions

    if tr._DEFS is None:
        tr._DEFS = load_definitions(json.loads(g63.TAXONOMY.read_text(encoding="utf-8")))
    return g63._payload(pattern, tr._DEFS)


def _protocol_fp() -> str:
    if not PROTOCOL.exists():
        raise SystemExit("REFUSED: V0 G6.6 execution protocol not frozen")
    return str(json.loads(PROTOCOL.read_text(encoding="utf-8"))["fingerprint"])


def _ledger(which: str) -> sqlite3.Connection:
    path = LEDGER if which == "main" else CANARY
    scope = (set(json.loads(SELECTION.read_text(encoding="utf-8"))["patterns"])
             if which == "main" else set(tr._adjudicated()))  # fmt: skip
    db = ledger.open_ledger(path)
    db.executescript(tr.EXTRA)
    ledger.bind_protocol(db, _protocol_fp(), scope)
    return db


def _reserve(db: sqlite3.Connection, pid: str, payload: dict[str, Any]) -> int:
    return ledger.reserve_attempt(
        db, cache_key=pid, payload_fp=payload_fingerprint(payload), provider=tr.PROVIDER,
        model=tr.MODEL, prompt_version=bt.PROMPT_VERSION, repeat_index=0, billing="subscription",
        reserve_nano_usd=0, budget_nano_usd=0,
    )  # fmt: skip


def g66_prepare(
    count: int, *, authorize: Callable[[], Any] = register
) -> list[dict[str, Any]]:
    authorize()
    main_db, canary_db = _ledger("main"), _ledger("canary")
    order = json.loads(SELECTION.read_text(encoding="utf-8"))["patterns"]
    queue = [p for p in order if p in set(tr._open_keys(main_db))]
    canary_open = set(tr._open_keys(canary_db))
    canary_queue = [p for p in sorted(tr._scope("canary"), key=lambda p: _h(SEED, "canary", p))
                    if p in canary_open]  # fmt: skip
    done = main_db.execute("SELECT count(*) FROM g66_batches").fetchone()[0]
    prepared = []
    for k in range(count):
        n_canary = int((done + k) % CANARY_EVERY == 0 and bool(canary_queue))
        members = queue[: BATCH - n_canary]
        queue = queue[BATCH - n_canary :]
        if not members:
            break
        items = [("main", pid) for pid in members]
        if n_canary:
            items.append(("canary", canary_queue.pop(0)))
        bid = f"v{done + k + 1:04d}-" + _h(SEED, *[i[1] for i in items])[:8]
        run = RUNS / bid
        lines, plan, payloads = [], {}, []
        for index, (which, pid) in enumerate(items, start=1):
            payload = _payload(pid, which)
            attempt = _reserve(main_db if which == "main" else canary_db, pid, payload)
            item_id = f"i{index:02d}"
            lines.append(json.dumps(bt.item_line(item_id, payload), ensure_ascii=False))
            plan[item_id] = {"ledger": which, "pattern": pid, "attempt": attempt}
            payloads.append(payload)
        run.mkdir(parents=True, exist_ok=True)
        (run / "instructions.md").write_text(bt.render_instructions(payloads), encoding="utf-8")
        (run / "input.jsonl").write_text("\n".join(lines) + "\n", encoding="utf-8")
        (run / "plan.json").write_text(json.dumps(plan, indent=1), encoding="utf-8")
        main_db.execute(
            "INSERT INTO g66_batches (batch_id, mode, size, plan, prepared_at) VALUES (?,?,?,?,?)",
            (bid, "v0", len(items), json.dumps(plan), time.time()),
        )
        main_db.commit()
        prepared.append({"batch_id": bid, "items": len(items), "canary": n_canary,
                         "task": bt.TASK_MESSAGE.format(d=run.as_posix())})  # fmt: skip
    main_db.close()
    canary_db.close()
    return prepared


def _ingest(bid: str) -> dict[str, Any]:
    main_db = _ledger("main")
    row = main_db.execute("SELECT plan, ingested_at FROM g66_batches WHERE batch_id = ?",
                          (bid,)).fetchone()  # fmt: skip
    if row is None or row[1] is not None:
        raise SystemExit(f"unknown or already ingested batch {bid}")
    plan = json.loads(row[0])
    canary_db = _ledger("canary")
    run = RUNS / bid
    transcript = tr._transcript(run)
    if transcript and any(not m.startswith("claude-haiku") for m in transcript["models"]
                          if m != "<synthetic>"):  # fmt: skip
        raise SystemExit(f"HALT: model identity mismatch in {bid}: {transcript['models']}")
    out = run / "output.jsonl"
    raw_lines = out.read_text(encoding="utf-8").splitlines() if out.exists() else []
    requests = {
        item: (_patterns() if meta["ledger"] == "main" else tr._patterns())[meta["pattern"]].request
        for item, meta in plan.items()
    }
    results, counters = bt.parse_lines(raw_lines, requests)
    summary: Counter[str] = Counter()
    for item_id, meta in plan.items():
        target = main_db if meta["ledger"] == "main" else canary_db
        res = results[item_id]
        if res.ok and res.raw is not None:
            ledger.record_success(
                target,
                meta["attempt"],
                raw_response=res.raw.encode("utf-8"),
                input_tokens=None,
                output_tokens=None,
                cost_nano_usd=0,
            )
            summary[f"{meta['ledger']}:valid"] += 1
        elif res.code == "missing_item" and not raw_lines:
            ledger.record_failure(
                target, meta["attempt"], kind="technical_failure", error_code="no_output_file"
            )
            summary[f"{meta['ledger']}:technical"] += 1
        else:
            ledger.record_failure(
                target,
                meta["attempt"],
                kind="invalid_output",
                error_code=str(res.code)[:120],
                raw_response=res.raw.encode("utf-8") if res.raw else None,
            )
            summary[f"{meta['ledger']}:invalid:{res.code}"] += 1
    spurious = 0
    for line in raw_lines:
        with contextlib.suppress(json.JSONDecodeError):
            obj = json.loads(line)
            if isinstance(obj, dict) and obj.get("item_id") not in plan and not obj.get("subjects"):
                spurious += 1
    counters["spurious_empty_unknown_lines"] = spurious
    contamination = counters["unknown_item"] - spurious + counters["duplicate_item"]
    main_db.execute(
        "UPDATE g66_batches SET ingested_at = ?, usage = ?, transcript = ?, results = ? "
        "WHERE batch_id = ?",
        (time.time(), "{}", json.dumps(transcript), json.dumps({**summary, **counters}), bid),
    )
    main_db.commit()
    halt = ledger.halt_reason(ledger.totals(main_db), tr.HALT)
    if contamination:
        halt = f"batch contamination: {counters}"
    main_db.close()
    canary_db.close()
    return {"batch": bid, "results": dict(summary), "halt": halt,
            "models": transcript["models"] if transcript else None}  # fmt: skip


def _canary() -> dict[str, Any]:
    db = _ledger("canary")
    reference = tr._adjudicated()
    c: Counter[str] = Counter()
    for key, raw in db.execute(
        "SELECT cache_key, raw_response FROM g6_attempts WHERE status = 'success'"
    ):
        out = json.loads(bytes(raw))
        ref = {k: (v["state"], v["assessability"]) for k, v in reference[key]["stage1"].items()}
        c += tr._compare(tr._states(out), ref)
    db.close()
    agreement = c["abstain_agree"] / c["both_labelled"] if c["both_labelled"] else None
    return {**dict(c), "abstain_agreement": agreement}


def g66_status(write: bool = True) -> dict[str, Any]:
    db = _ledger("main")
    totals = ledger.totals(db)
    plan = ledger.resume_plan(db)
    batches = db.execute(
        "SELECT count(*), sum(ingested_at IS NOT NULL) FROM g66_batches"
    ).fetchone()
    models: Counter[str] = Counter()
    for (t,) in db.execute("SELECT transcript FROM g66_batches WHERE ingested_at IS NOT NULL"):
        for m in (json.loads(t) or {}).get("models", []) if t else []:
            models[m] += 1
    db.close()
    canary = _canary()
    doc = {
        "schema": "v0-attribution-progress-v1",
        "protocol_fingerprint": _protocol_fp(),
        "selection_patterns": len(json.loads(SELECTION.read_text(encoding="utf-8"))["patterns"]),
        "validated": len(plan.completed),
        "quarantined": len(plan.quarantined),
        "pending": len([p for p in plan.pending if p.attempts_remaining > 0]),
        "totals": totals,
        "batches_prepared": batches[0],
        "batches_ingested": batches[1] or 0,
        "observed_models": dict(models),
        "canary": canary,
        "api_spend_usd": 0.0,
        "recorded_at_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
    }
    if write:
        PROGRESS.write_text(
            json.dumps(doc, indent=1, sort_keys=True) + "\n", encoding="utf-8", newline="\n"
        )
    return doc


def g66_wave(count: int) -> None:
    db = _ledger("main")
    pending = [
        r[0]
        for r in db.execute(
            "SELECT batch_id FROM g66_batches WHERE ingested_at IS NULL ORDER BY prepared_at"
        )
    ]
    db.close()
    waiting = [b for b in pending if not (RUNS / b / "output.jsonl").exists()]
    if waiting:
        print("REDISPATCH " + " ".join(waiting))
    agg: Counter[str] = Counter()
    for bid in [b for b in pending if b not in waiting]:
        report = _ingest(bid)
        agg.update(report["results"])
        agg["missing_transcript"] += report["models"] is None
        if report["halt"]:
            print(json.dumps(report))
            raise SystemExit(f"HALT: {report['halt']}")
    print(f"INGESTED {len(pending) - len(waiting)} {dict(agg)}")
    status = g66_status()
    print(json.dumps({k: status[k] for k in ("validated", "quarantined", "pending", "canary")}))
    canary = status["canary"]
    if (
        canary.get("both_labelled", 0)
        and canary.get("patterns", 0) >= 10
        and (canary["abstain_agreement"] or 0) < 0.90
    ):
        raise SystemExit("HALT: canary ABSTAIN agreement < 0.90")
    if status["pending"] == 0 and not waiting:
        print("ATTRIBUTION_COMPLETE")
        return
    if count and not waiting:
        with contextlib.redirect_stdout(io.StringIO()):
            prepared = g66_prepare(count)
        print("NEXT " + " ".join(b["batch_id"] for b in prepared))


def main() -> None:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("a1-prepare")
    p.add_argument("--count", type=int, default=20)
    i = sub.add_parser("a1-ingest")
    i.add_argument("batches", nargs="+")
    i.add_argument("--model", required=True)
    sub.add_parser("a1-status")
    sub.add_parser("g66-inventory")
    sub.add_parser("g66-freeze")
    g = sub.add_parser("g66-prepare")
    g.add_argument("--count", type=int, default=1)
    w = sub.add_parser("g66-wave")
    w.add_argument("count", type=int)
    sub.add_parser("g66-status")
    args = ap.parse_args()
    if args.cmd == "a1-prepare":
        a1_prepare(args.count)
    elif args.cmd == "a1-ingest":
        a1_ingest(args.batches, args.model)
    elif args.cmd == "a1-status":
        a1_status()
    elif args.cmd == "g66-inventory":
        g66_inventory()
    elif args.cmd == "g66-freeze":
        g66_freeze()
    elif args.cmd == "g66-prepare":
        print(json.dumps(g66_prepare(args.count), indent=1))
    elif args.cmd == "g66-wave":
        g66_wave(args.count)
    else:
        print(json.dumps(g66_status(), indent=1))


if __name__ == "__main__":
    main()
