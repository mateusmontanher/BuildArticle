"""G6.6 production Tranche I: batched Haiku attribution through the subscription (no paid API).

    authorize                      record the researcher's Tranche I decision + conditions
    select                         reproducible stratified 5,373-pattern tranche (25% of 21,492)
    prepare MODE [--size B] [--count K]
                                   MODE = bridge | production; writes K run directories
                                   (instructions.md + input.jsonl + plan.json) and reserves
                                   one ledger attempt per item; production batches carry one
                                   adjudicated canary item every CANARY_EVERY batches
    ingest BATCH [--usage JSON]    validate output.jsonl item by item and record the ledger
    bridge-report                  batching bridge: batched vs individual Haiku vs AI reference
    freeze SIZE                    freeze the amended execution protocol (batch size)
    checkpoint                     cumulative progress / usage report (aggregates only)
    status                         short JSON status

Inference is performed by native Claude Code Haiku subagents on the prepared directories;
this script never calls a model. Every prompt in a run directory is a minimized payload
(``contract.assert_minimized``); no student, time, ranking or split information is written.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import pickle
import sqlite3
import statistics
import time
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

import g6_g66_production as g66
from g6_phase2_g63_adjudication import ROOT, R

import buildarticle.data.c064.g6.batch as bt
from buildarticle.data.c064.g6 import ledger
from buildarticle.data.c064.g6.contract import payload_fingerprint
from buildarticle.data.c064.g6.policies import Observation, Policy, State, project

T = g66.OUT / "tranche1"
RUNS = T / "runs"
SELECTION = T / "selection.json"
PUBLIC_SELECTION = ROOT / "data/manifests/c064_g66_tranche1_selection.json"
AUTH_PUBLIC = ROOT / "data/manifests/c064_g66_tranche1_authorization.json"
PROTOCOL = ROOT / "data/manifests/c064_g66_tranche1_execution_protocol.json"
PROGRESS = ROOT / "data/reports/c064_g66_tranche1_progress.json"
BRIDGE_REPORT = ROOT / "data/reports/c064_g66_tranche1_bridge.json"
LEDGERS = {
    "production": T / "ledger_production.sqlite3",
    "bridge": T / "ledger_bridge.sqlite3",
    "canary": T / "ledger_canary.sqlite3",
}
SEED = "g6.6-tranche1-20261127"
TRANCHE_SIZE = 5_373
EXPECTED_REMAINING = 21_492
CANARY_EVERY = 10
PROVIDER = "anthropic-via-claude-code-agent-tool"
MODEL = "haiku"
SESSION_ROOT = Path.home() / ".claude/projects/C--Users-leand-projects-BuildArticle"
HALT = ledger.HaltCondition(
    max_schema_violation_rate=0.20, max_technical_failure_rate=0.20, min_sample=50
)
CHECKPOINTS = (250, 1_000, 2_500, 5_373)
TRANCHE = 1
CANARY_LEDGER = LEDGERS["canary"]  # shared by every tranche (each canary key used once)
CONTINUATION_SEED = "g6.6-tranches2-4-20261127"
CONTINUATION_AUTH = ROOT / "data/manifests/c064_g66_tranches2_4_authorization.json"
CONTINUATION_TRANCHES = (2, 3, 4)
LEAN_AGENT = "g6-batch-classifier (project agent; tools Read, Write; model haiku)"


def configure(n: int) -> None:
    """Point every path at tranche ``n`` (1 = Tranche I; 2-4 = continuation tranches)."""
    global TRANCHE, T, RUNS, SELECTION, PUBLIC_SELECTION, PROTOCOL, PROGRESS, LEDGERS
    TRANCHE = n
    T = g66.OUT / f"tranche{n}"
    RUNS = T / "runs"
    SELECTION = T / "selection.json"
    PUBLIC_SELECTION = ROOT / f"data/manifests/c064_g66_tranche{n}_selection.json"
    PROTOCOL = ROOT / f"data/manifests/c064_g66_tranche{n}_execution_protocol.json"
    PROGRESS = ROOT / f"data/reports/c064_g66_tranche{n}_progress.json"
    LEDGERS = {
        "production": T / "ledger_production.sqlite3",
        "bridge": g66.OUT / "tranche1" / "ledger_bridge.sqlite3",
        "canary": CANARY_LEDGER,
    }


EXTRA = """
CREATE TABLE IF NOT EXISTS g66_batches (
    batch_id TEXT PRIMARY KEY, mode TEXT NOT NULL, size INTEGER NOT NULL, plan TEXT NOT NULL,
    prepared_at REAL NOT NULL, ingested_at REAL, usage TEXT, transcript TEXT, results TEXT
);
"""


def _read(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def _write(path: Path, doc: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(doc, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def _h(*parts: str) -> str:
    return hashlib.sha256("|".join(parts).encode("utf-8")).hexdigest()


def _ratio(a: float, b: float) -> float | None:
    return a / b if b else None


def _canonical_fp(doc: Any) -> str:
    text = json.dumps(doc, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


# ------------------------------------------------------------------------------ inputs


_PATTERNS: dict[str, Any] | None = None
_DEFS: Any = None


def _patterns() -> dict[str, Any]:
    global _PATTERNS
    if _PATTERNS is None:
        with g66.PATTERNS.open("rb") as handle:
            _PATTERNS = pickle.load(handle)
    return _PATTERNS


def _payload(pid: str) -> dict[str, Any]:
    import g6_phase2_g63 as g63

    from buildarticle.data.c064.g6.contract import load_definitions

    global _DEFS
    if _DEFS is None:
        _DEFS = load_definitions(json.loads(g63.TAXONOMY.read_text(encoding="utf-8")))
    return g63._payload(_patterns()[pid], _DEFS)


# --------------------------------------------------------------------------- authorize


def authorize() -> None:
    doc = {
        "researcher_authorization": "Researcher decision 2026-11-27 (G6.6 Production Tranche I "
        "and Subscription Usage Measurement): approves deterministic optimistic correct "
        "attribution; Haiku 5.5 as primary semantic classifier for erroneous events; ABSTAIN "
        "primary, ABSTAIN_PARTIAL sensitivity; S0 descriptive only; exclusion of the five "
        "structurally NOT_PRESERVED subjects from primary supervised outcomes (raw records "
        "kept); no further Jev contract experiments; complete training population preserved; "
        "bounded first production tranche of 5,373 erroneous patterns through the existing "
        "official subscription route.",
        "provider": "Anthropic Claude Haiku 5.5 via native Claude Code Agent tool "
        "(researcher's own subscription; Claude Code hosted by T3 Code)",
        "spending_cap_usd": "0.00 (subscription quota only; paid API inference NOT authorized; "
        "no credit purchase; no automatic fallback to API billing)",
        "downstream_use": "Outputs are experimental semantic records with provenance; their "
        "projection into supervised outcomes for the academic, non-commercial predictor P "
        "(not a competing AI model; no imitation or distillation of Claude) is authorized by "
        "the researcher subject to Anthropic's applicable terms; promotion happens only at "
        "G6.7.",
        "population": "tranche1_v1",
        "conditions_recorded": [
            "unmodified Claude Code binary signed in with the researcher's own subscription "
            "(Claude Code legal page permits this, including where a platform hosts Claude "
            "Code); no OAuth token extraction, no scripts outside Claude Code, no routing to "
            "third parties (BLK-3 resolution, Gate B Phase II)",
            "usage limits respected: on HTTP 429 / 5-hour or weekly limit stop dispatch, keep "
            "in-flight units, resume only after reset; never switch account or channel",
            "minimized payloads only (no student, time, ranking, split or validation/test data)",
            "provider data-use setting as recorded in C0.6.4 Scale (not re-verified today)",
            "SLAM CC BY-NC 4.0: non-commercial academic purpose, attribution preserved",
            "residual uncertainty (recorded, not blocking): whether a research batch counts as "
            "ordinary individual usage under the consumer terms",
        ],
        "recorded_at_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
    }
    _write(g66.EXECUTION, doc)
    _write(AUTH_PUBLIC, {"fingerprint": _canonical_fp(doc), **doc})
    g66.dispatch_check()


# ------------------------------------------------------------------------------ select


def _features(pid: str, events: int) -> dict[str, Any]:
    p = _payload(pid)
    inc = p["incorrect_positions"]
    heads = {t["i"]: t["head"] for t in p["reference_tokens"]}
    priors = [s["correspondence_prior"].split(":", 1)[0] for s in p["candidate_subjects"]]
    size = len(json.dumps(bt.item_line("x", p), ensure_ascii=False).encode("utf-8"))
    return {
        "n_errors": min(len(inc), 4),
        "n_candidates": min(len(p["candidate_subjects"]), 5),
        "ref_length": sum(len(heads) > cut for cut in (4, 6, 9)),
        "dependency_linked": any(heads[a] == b for a in inc for b in inc if a != b),
        "payload_bytes": size,
        "frequency": 0 if events <= 1 else 1 if events <= 3 else 2 if events <= 10 else 3,
        "has_not_preserved_prior": "NOT_PRESERVED" in priors,
        "has_partial_prior": "PARTIAL_CANDIDATE" in priors,
    }


def select() -> None:
    routes = _read(g66.ROUTES)
    remaining = sorted(routes["semantic_classifications_remaining"])
    if len(remaining) != EXPECTED_REMAINING:
        raise SystemExit(f"remaining inventory {len(remaining)} != {EXPECTED_REMAINING}")
    if set(remaining) & g66._pilot_cache():
        raise SystemExit("remaining inventory overlaps the pilot cache")
    db = sqlite3.connect(g66.INDEX.resolve().as_uri() + "?mode=ro", uri=True)
    events = Counter(
        fp for (fp,) in db.execute("SELECT pattern_fp FROM events WHERE pattern_fp IS NOT NULL")
    )
    feats = {pid: _features(pid, events[pid]) for pid in remaining}
    sizes = sorted(f["payload_bytes"] for f in feats.values())
    cuts = [sizes[len(sizes) * q // 4] for q in (1, 2, 3)]
    for f in feats.values():
        f["payload_quartile"] = sum(f["payload_bytes"] >= c for c in cuts)
    keys = ("n_errors", "n_candidates", "ref_length", "dependency_linked", "payload_quartile",
            "frequency", "has_not_preserved_prior", "has_partial_prior")
    ordered = sorted(
        remaining, key=lambda pid: (tuple(feats[pid][k] for k in keys), _h(SEED, "order", pid))
    )
    interval = len(ordered) / TRANCHE_SIZE
    start = int(_h(SEED, "start"), 16) % 10_000 / 10_000 * interval
    chosen = [ordered[int(start + i * interval)] for i in range(TRANCHE_SIZE)]
    if len(set(chosen)) != TRANCHE_SIZE:
        raise SystemExit("systematic sample produced duplicates")
    dispatch_order = sorted(chosen, key=lambda pid: _h(SEED, "dispatch", pid))
    doc = {"seed": SEED, "patterns": dispatch_order}
    text = json.dumps(doc, sort_keys=True)
    SELECTION.parent.mkdir(parents=True, exist_ok=True)
    SELECTION.write_text(text, encoding="utf-8")

    def dist(pids: list[str], key: str) -> dict[str, float]:
        c = Counter(str(feats[p][key]) for p in pids)
        return {k: round(v / len(pids), 4) for k, v in sorted(c.items())}

    representation = {}
    for key in keys:
        pop, tr = dist(remaining, key), dist(chosen, key)
        representation[key] = {
            "population": pop,
            "tranche": tr,
            "total_variation": round(
                0.5 * sum(abs(pop.get(k, 0) - tr.get(k, 0)) for k in set(pop) | set(tr)), 4
            ),
        }
    chosen_events = sum(events[p] for p in chosen)
    public = {
        "schema": "c064-g66-tranche1-selection-v1",
        "seed": SEED,
        "method": "implicit stratification: the 21,492 remaining erroneous patterns are "
        "sorted by (errors, candidates, reference length, dependency-linked errors, payload "
        "quartile, frequency band, NOT_PRESERVED prior, PARTIAL prior, sha256 tie-break) and "
        "a systematic sample with interval 21,492/5,373 = 4 and a seeded start is taken; "
        "outcome-blind (no classifier output used); dispatch order = sha256(seed|dispatch|id)",
        "remaining_inventory": len(remaining),
        "tranche_patterns": TRANCHE_SIZE,
        "tranche_events": chosen_events,
        "population_events": sum(events[p] for p in remaining),
        "payload_quartile_cuts_bytes": cuts,
        "representation": representation,
        "restricted_selection_sha256": hashlib.sha256(text.encode("utf-8")).hexdigest(),
        "remaining_after_tranche": len(remaining) - TRANCHE_SIZE,
        "note": "Selected patterns stay in the full production population; the other 16,119 "
        "remain pending for later tranches.",
    }
    _write(PUBLIC_SELECTION, public)
    print(json.dumps({k: public[k] for k in ("tranche_patterns", "tranche_events",
                                             "restricted_selection_sha256")}))
    print(json.dumps({k: v["total_variation"] for k, v in representation.items()}))


# ----------------------------------------------------------------------------- ledgers


def _scope(mode: str) -> set[str]:
    if mode == "production":
        return set(_read(SELECTION)["patterns"])
    return set(_adjudicated())


def _adjudicated() -> dict[str, dict[str, Any]]:
    """Adjudicated erroneous audit patterns: pattern id -> {payload_fp, uid, stage1}."""
    import g6_phase2_g64_analysis as g64

    units, _, _, _, _ = g64.load(False)
    return {
        u.pattern_id: {"payload_fp": u.payload_fp, "uid": u.uid, "stage1": u.stage1,
                       "adjudicator": u.adjudicator}
        for u in units
        if u.kind == "error"
    }


def _protocol_fp(mode: str) -> str:
    if mode == "production":
        if not PROTOCOL.exists():
            raise SystemExit("REFUSED: execution protocol not frozen (run the bridge, then freeze)")
        return str(_read(PROTOCOL)["fingerprint"])
    return _canonical_fp({"mode": mode, "prompt": bt.PROMPT_VERSION, "seed": SEED})


def _ledger(mode: str, scope: set[str] | None = None) -> sqlite3.Connection:
    db = ledger.open_ledger(LEDGERS[mode])
    db.executescript(EXTRA)
    ledger.bind_protocol(db, _protocol_fp(mode), scope if scope is not None else _scope(mode))
    return db


def _open_keys(db: sqlite3.Connection) -> list[str]:
    plan = ledger.resume_plan(db)
    for key in plan.awaiting_quarantine:
        ledger.quarantine(db, key)
    return [p.cache_key for p in plan.pending
            if p.attempts_remaining > 0 and not p.in_flight_attempt_ids]


# ----------------------------------------------------------------------------- prepare


def _reserve(db: sqlite3.Connection, pid: str, payload: dict[str, Any]) -> int:
    return ledger.reserve_attempt(
        db, cache_key=pid, payload_fp=payload_fingerprint(payload), provider=PROVIDER,
        model=MODEL, prompt_version=bt.PROMPT_VERSION, repeat_index=0, billing="subscription",
        reserve_nano_usd=0, budget_nano_usd=0,
    )


def prepare(mode: str, size: int, count: int) -> None:
    g66.dispatch_check()
    if mode == "production":
        frozen = _read(PROTOCOL)["protocol"]["batch_size"]
        if size != frozen:
            raise SystemExit(f"REFUSED: frozen batch size is {frozen}")
    main_db = _ledger(mode)
    canary_db = _ledger("canary") if mode == "production" else None
    order = (_read(SELECTION)["patterns"] if mode == "production"
             else sorted(_scope(mode), key=lambda p: _h(SEED, "bridge", p)))
    open_keys = set(_open_keys(main_db))
    queue = [p for p in order if p in open_keys]
    canary_queue: list[str] = []
    if canary_db is not None:
        canary_open = set(_open_keys(canary_db))
        canary_queue = [p for p in sorted(_scope("canary"), key=lambda p: _h(SEED, "canary", p))
                        if p in canary_open]
    done_batches = main_db.execute("SELECT count(*) FROM g66_batches").fetchone()[0]
    prepared = []
    for k in range(count):
        n_canary = 1 if canary_db is not None and (done_batches + k) % CANARY_EVERY == 0 \
            and canary_queue else 0
        members = queue[: size - n_canary]
        queue = queue[size - n_canary:]
        if not members:
            break
        items: list[tuple[str, str, str]] = [("main", pid, "") for pid in members]
        if n_canary:
            items.append(("canary", canary_queue.pop(0), ""))
        prefix = mode[0] if TRANCHE == 1 else f"t{TRANCHE}p"
        bid = f"{prefix}{done_batches + k + 1:04d}-" + _h(SEED, mode, *[i[1] for i in items])[:8]
        run = RUNS / bid
        lines, plan, payloads = [], {}, []
        for index, (which, pid, _) in enumerate(items, start=1):
            payload = _payload(pid)
            db = main_db if which == "main" else canary_db
            assert db is not None
            attempt = _reserve(db, pid, payload)
            item_id = f"i{index:02d}"
            lines.append(json.dumps(bt.item_line(item_id, payload), ensure_ascii=False))
            plan[item_id] = {"ledger": mode if which == "main" else "canary", "pattern": pid,
                             "attempt": attempt}
            payloads.append(payload)
        run.mkdir(parents=True, exist_ok=True)
        (run / "instructions.md").write_text(bt.render_instructions(payloads), encoding="utf-8")
        (run / "input.jsonl").write_text("\n".join(lines) + "\n", encoding="utf-8")
        (run / "plan.json").write_text(json.dumps(plan, indent=1), encoding="utf-8")
        main_db.execute(
            "INSERT INTO g66_batches (batch_id, mode, size, plan, prepared_at) VALUES (?,?,?,?,?)",
            (bid, mode, len(items), json.dumps(plan), time.time()),
        )
        main_db.commit()
        prepared.append({"batch_id": bid, "items": len(items), "canary": n_canary,
                         "task": bt.TASK_MESSAGE.format(d=run.as_posix())})
    print(json.dumps(prepared, indent=1))


# ------------------------------------------------------------------------------ ingest


def _transcript(run: Path, *, scan_all: bool = False) -> dict[str, Any] | None:
    needle = run.as_posix()
    files = sorted(SESSION_ROOT.glob("*/subagents/*.jsonl"), key=lambda p: p.stat().st_mtime,
                   reverse=True)
    if not scan_all:
        files = files[:300]
    for path in files:
        text = path.read_text(encoding="utf-8", errors="replace")
        if needle not in "\n".join(text.split("\n", 3)[:3]):
            continue
        models: set[str] = set()
        usage: Counter[str] = Counter()
        seen: set[str] = set()
        stamps: list[str] = []
        file_ops: list[dict[str, Any]] = []
        op_ids: set[str] = set()
        for line in text.splitlines():
            try:
                obj = json.loads(line)
            except json.JSONDecodeError:
                continue
            if obj.get("timestamp"):
                stamps.append(str(obj["timestamp"]))
            msg = obj.get("message") or {}
            if obj.get("type") != "assistant":
                continue
            # one message may be split over several lines: collect tool calls from every line
            for block in msg.get("content") or []:
                if isinstance(block, dict) and block.get("type") == "tool_use" \
                        and block.get("name") in ("Write", "Edit") \
                        and str(block.get("id")) not in op_ids:
                    op_ids.add(str(block.get("id")))
                    file_ops.append({"tool": block["name"],
                                     "input": block.get("input") or {}})
            if str(msg.get("id")) in seen:
                continue
            seen.add(str(msg.get("id")))
            if msg.get("model"):
                models.add(msg["model"])
            u = msg.get("usage") or {}
            for k in ("input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens",
                      "output_tokens"):
                usage[k] += int(u.get(k) or 0)
            usage["assistant_messages"] += 1
        duration = None
        if len(stamps) >= 2:
            from datetime import datetime

            first, last = (datetime.fromisoformat(s.replace("Z", "+00:00"))
                           for s in (min(stamps), max(stamps)))
            duration = int((last - first).total_seconds() * 1000)
        corrected = len(file_ops) > 1
        return {"models": sorted(models), "usage": dict(usage), "duration_ms": duration,
                "path": path.name,
                "file_ops": [op["tool"] for op in file_ops],
                "self_corrected": corrected,
                # raw initial output preserved (restricted) whenever the worker rewrote it
                "initial_write": (file_ops[0]["input"].get("content") if corrected else None)}
    return None


def wave(count: int) -> None:
    """Ingest every prepared, not yet ingested production batch; checkpoint; prepare more."""
    db = _ledger("production")
    pending = [r[0] for r in db.execute(
        "SELECT batch_id FROM g66_batches WHERE ingested_at IS NULL ORDER BY prepared_at")]
    db.close()
    import contextlib
    import io

    agg: Counter[str] = Counter()
    waiting = [b for b in pending if not (RUNS / b / "output.jsonl").exists()]
    if waiting:
        # interrupted by a usage limit before writing: keep reserved, re-dispatch same dirs
        print("REDISPATCH " + " ".join(waiting))
    pending = [b for b in pending if b not in waiting]
    for bid in pending:
        with contextlib.redirect_stdout(io.StringIO()):
            report = ingest(bid, {})
        agg.update({k.split(":", 1)[1] if k.startswith("production:") else k: v
                    for k, v in report["results"].items()})
        agg["missing_transcript"] += report["models"] is None
        if report["halt"]:
            raise SystemExit(f"HALT: {report['halt']}")
    print(f"INGESTED {len(pending)} batches {dict(agg)}")
    checkpoint()
    db = _ledger("production")
    plan = ledger.resume_plan(db)
    db.close()
    if not [p for p in plan.pending if p.attempts_remaining > 0]:
        print("TRANCHE_COMPLETE")
        return
    if count and not waiting:
        buffer = io.StringIO()
        with contextlib.redirect_stdout(buffer):
            prepare("production", 25, count)
        print("NEXT " + " ".join(b["batch_id"] for b in json.loads(buffer.getvalue()
                                                                    .split("\n", 1)[1])))


def _find_batch(batch_id: str) -> tuple[str, sqlite3.Connection, dict[str, Any]]:
    for mode in ("production", "bridge"):
        if not LEDGERS[mode].exists() or (mode == "production" and not PROTOCOL.exists()):
            continue
        db = _ledger(mode)
        row = db.execute("SELECT plan, ingested_at FROM g66_batches WHERE batch_id = ?",
                         (batch_id,)).fetchone()
        if row:
            if row[1] is not None:
                raise SystemExit(f"{batch_id} already ingested")
            return mode, db, json.loads(row[0])
    raise SystemExit(f"unknown batch {batch_id}")


def ingest(batch_id: str, usage: dict[str, Any]) -> dict[str, Any]:
    mode, db, plan = _find_batch(batch_id)
    canary_db = _ledger("canary") if any(v["ledger"] == "canary" for v in plan.values()) else None
    run = RUNS / batch_id
    transcript = _transcript(run)
    if transcript and any(not m.startswith("claude-haiku") for m in transcript["models"]
                          if m != "<synthetic>"):
        raise SystemExit(f"HALT: model identity mismatch in {batch_id}: {transcript['models']}")
    out = run / "output.jsonl"
    raw_lines = out.read_text(encoding="utf-8").splitlines() if out.exists() else []
    requests = {item: _patterns()[meta["pattern"]].request for item, meta in plan.items()}
    results, counters = bt.parse_lines(raw_lines, requests)
    summary: Counter[str] = Counter()
    for item_id, meta in plan.items():
        target = db if meta["ledger"] == mode else canary_db
        assert target is not None
        res = results[item_id]
        if res.ok and res.raw is not None:
            ledger.record_success(target, meta["attempt"], raw_response=res.raw.encode("utf-8"),
                                  input_tokens=None, output_tokens=None, cost_nano_usd=0)
            summary[f"{meta['ledger']}:valid"] += 1
        elif res.code == "missing_item" and not raw_lines:
            ledger.record_failure(target, meta["attempt"], kind="technical_failure",
                                  error_code="no_output_file")
            summary[f"{meta['ledger']}:technical"] += 1
        else:
            ledger.record_failure(
                target, meta["attempt"], kind="invalid_output", error_code=str(res.code)[:120],
                raw_response=res.raw.encode("utf-8") if res.raw else None,
            )
            summary[f"{meta['ledger']}:invalid:{res.code}"] += 1
    # Operational clarification (Tranche II, recorded in the progress notes): an unknown item
    # line that carries no subject judgement is a spurious empty line, not cross-pattern
    # contamination; it is counted and kept in output.jsonl. Duplicates and unknown lines that
    # carry subjects still halt dispatch.
    spurious = 0
    for line in raw_lines:
        try:
            obj = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(obj, dict) and obj.get("item_id") not in plan and not obj.get("subjects"):
            spurious += 1
    counters["spurious_empty_unknown_lines"] = spurious
    contamination = counters["unknown_item"] - spurious + counters["duplicate_item"]
    db.execute(
        "UPDATE g66_batches SET ingested_at = ?, usage = ?, transcript = ?, results = ? "
        "WHERE batch_id = ?",
        (time.time(), json.dumps(usage), json.dumps(transcript),
         json.dumps({**summary, **counters}), batch_id),
    )
    db.commit()
    halt = ledger.halt_reason(ledger.totals(db), HALT)
    if contamination:
        halt = f"batch contamination: {counters}"
    report = {"batch": batch_id, "results": dict(summary), "structure": counters,
              "models": transcript["models"] if transcript else None,
              "transcript_usage": transcript["usage"] if transcript else None, "halt": halt}
    print(json.dumps(report))
    return report


# ------------------------------------------------------------------------ bridge report


def _states(raw: dict[str, Any]) -> dict[str, tuple[str, str]]:
    return {s["subject_id"]: (s["state"], s["assessability"]) for s in raw["subjects"]}


def _y(state: str, assess: str) -> int | None:
    obs = Observation("s", State(state), assess in ("ASSESSABLE", "PARTIAL"))
    return project(obs, Policy.ABSTAIN, event_has_errors=True)


def _compare(a: dict[str, tuple[str, str]], b: dict[str, tuple[str, str]]) -> Counter[str]:
    c: Counter[str] = Counter()
    ea = {k for k, v in a.items() if v[0] == "ERROR_SUPPORTED"}
    eb = {k for k, v in b.items() if v[0] == "ERROR_SUPPORTED"}
    c["patterns"] += 1
    c["error_set_match"] += ea == eb
    for sid in b:
        c["rows"] += 1
        c["state_match"] += a[sid][0] == b[sid][0]
        ya, yb = _y(*a[sid]), _y(*b[sid])
        c["both_labelled"] += ya is not None and yb is not None
        c["abstain_agree"] += ya is not None and yb is not None and ya == yb
        c["projection_identical"] += ya == yb
        c["a_labelled"] += ya is not None
        c["b_labelled"] += yb is not None
    return c


def bridge_report() -> None:
    import g6_phase2_g63_adjudication as adj

    _, haiku, _ = adj._outputs()
    reference = _adjudicated()
    db = _ledger("bridge")
    batched = {
        key: json.loads(bytes(raw))
        for key, raw in db.execute(
            "SELECT cache_key, raw_response FROM g6_attempts WHERE status = 'success'"
        )
    }
    vs_haiku: Counter[str] = Counter()
    vs_ref: Counter[str] = Counter()
    haiku_vs_ref: Counter[str] = Counter()
    positions_ok = 0
    for pid, out in batched.items():
        meta = reference[pid]
        b = _states(out)
        h = _states(haiku[meta["payload_fp"]])
        r = {k: (v["state"], v["assessability"]) for k, v in meta["stage1"].items()}
        vs_haiku += _compare(b, h)
        vs_ref += _compare(b, r)
        haiku_vs_ref += _compare(h, r)
        positions_ok += all(
            set(s["direct_positions"]) <= set(range(len(_patterns()[pid].request.error_mask)))
            for s in out["subjects"]
        )
    # historical individual Haiku test-retest (G6.3 repeats of error patterns)
    hist = sqlite3.connect((R / "ledger_v3_1.sqlite3").resolve().as_uri() + "?mode=ro", uri=True)
    reps: dict[str, dict[int, Any]] = defaultdict(dict)
    for pfp, rep, raw in hist.execute(
        "SELECT payload_fp, repeat_index, raw_response FROM g6_attempts WHERE status='success'"
    ):
        reps[pfp][rep] = json.loads(bytes(raw).decode("utf-8"))
    retest: Counter[str] = Counter()
    manifest = _read(R / "sample_manifest.json")
    kinds = {e["payload_fp"]: e["kind"] for e in manifest["entries"]}
    for pfp, pair in reps.items():
        if 0 in pair and 1 in pair and kinds.get(pfp) == "error":
            retest += _compare(_states(pair[1]), _states(pair[0]))
    batches = db.execute("SELECT batch_id, size, usage, transcript, results FROM g66_batches "
                         "WHERE ingested_at IS NOT NULL").fetchall()

    def rates(c: Counter[str]) -> dict[str, Any]:
        return {**dict(c),
                "error_set_match_rate": _ratio(c["error_set_match"], c["patterns"]),
                "state_match_rate": _ratio(c["state_match"], c["rows"]),
                "abstain_agreement": _ratio(c["abstain_agree"], c["both_labelled"]),
                "projection_identical_rate": _ratio(c["projection_identical"], c["rows"])}

    totals = ledger.totals(db)
    report = {
        "schema": "c064-g66-tranche1-bridge-v1",
        "reference": "historical individual Haiku outputs (G6.3 V3.1) and AI adjudication "
        "stage 1 (Opus / GPT-6.2 Sol); no new adjudication",
        "ledger": totals,
        "batches": [{"batch": b, "size": s, "usage": json.loads(u or "null"),
                     "transcript": json.loads(t or "null"), "results": json.loads(r or "null")}
                    for b, s, u, t, r in batches],
        "positions_within_reference": positions_ok,
        "batched_vs_individual_haiku": rates(vs_haiku),
        "batched_vs_reference": rates(vs_ref),
        "individual_haiku_vs_reference_same_patterns": rates(haiku_vs_ref),
        "individual_haiku_test_retest_baseline": rates(retest),
    }
    _write(BRIDGE_REPORT, report)
    print(json.dumps({k: report[k] for k in ("ledger", "positions_within_reference",
                                             "batched_vs_individual_haiku",
                                             "batched_vs_reference",
                                             "individual_haiku_vs_reference_same_patterns",
                                             "individual_haiku_test_retest_baseline")}, indent=1))


def freeze(size: int) -> None:
    if PROTOCOL.exists():
        raise SystemExit("execution protocol already frozen")
    bridge = _read(BRIDGE_REPORT)
    protocol = {
        "name": "G6.6 Tranche I execution protocol (amendment of g6.6-production-protocol-v2)",
        "base_protocol_fingerprint": _read(
            ROOT / "data/manifests/c064_g66_production_protocol_v2_proposed.json")["fingerprint"],
        "authorization_fingerprint": _read(AUTH_PUBLIC)["fingerprint"],
        "selection_sha256": _read(PUBLIC_SELECTION)["restricted_selection_sha256"],
        "channel": "native Claude Code Agent tool, model=haiku, subscription; Sonnet 5.5 "
        "orchestrator; no paid API",
        "prompt_version": bt.PROMPT_VERSION,
        "batch_size": size,
        "batch_format": "instructions.md (shared task/constraints/schema/definitions) + "
        "input.jsonl (one compact minimized payload per pattern) -> output.jsonl",
        "validation": "per item: contract.parse_output + validate_output against the item's "
        "own AttributionInput; unknown/duplicate item ids = contamination (halt)",
        "retry": "one retry after invalid output or technical failure, then quarantine",
        "canary": f"one adjudicated audit pattern in every {CANARY_EVERY}th batch (separate "
        "ledger; never a production result)",
        "halts": ["schema/contract violation rate > 0.20 after >= 50 items",
                  "technical failure rate > 0.20 after >= 50 items",
                  "validity after retry < 0.95",
                  "batch contamination", "model identity not claude-haiku",
                  "canary ABSTAIN agreement with reference < 0.90 after >= 10 canaries",
                  "subscription limit (429 / usage limit): stop, resume after reset",
                  "tranche complete (5,373)"],
        "policy": {"fully_correct": "optimistic deterministic y=0 (no external call)",
                   "erroneous": "ABSTAIN primary, ABSTAIN_PARTIAL sensitivity",
                   "not_preserved_subjects_excluded_from_primary_outcomes": [
                       "verb_forms.copula_selection", "noun_phrase.gender_number_agreement",
                       "pronouns.formal_informal_address",
                       "prepositions.preposition_article_contraction",
                       "modality_mood.subjunctive"],
                   "s0": "descriptive only"},
        "bridge_evidence": {k: bridge[k] for k in ("ledger", "batched_vs_individual_haiku",
                                                   "batched_vs_reference")},
    }
    doc = {"status": "FROZEN", "fingerprint": _canonical_fp(protocol), "protocol": protocol,
           "frozen_at_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
    _write(PROTOCOL, doc)
    print(doc["fingerprint"])


# -------------------------------------------------------------------------- checkpoint


def _orchestrator_usage(since: float) -> dict[str, int]:
    usage: Counter[str] = Counter()
    for path in SESSION_ROOT.glob("*.jsonl"):
        if path.stat().st_mtime < since:
            continue
        seen: set[str] = set()
        for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
            try:
                obj = json.loads(line)
            except json.JSONDecodeError:
                continue
            msg = obj.get("message") or {}
            if obj.get("type") != "assistant" or str(msg.get("id")) in seen:
                continue
            stamp = obj.get("timestamp")
            parsed = time.strptime(stamp[:19], "%Y-%m-%dT%H:%M:%S") if stamp else None
            if parsed and time.mktime(parsed) - time.timezone < since:
                continue
            seen.add(str(msg.get("id")))
            u = msg.get("usage") or {}
            for k in ("input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens",
                      "output_tokens"):
                usage[k] += int(u.get(k) or 0)
            usage["messages"] += 1
    return dict(usage)


def checkpoint() -> None:
    db = _ledger("production")
    totals = ledger.totals(db)
    plan = ledger.resume_plan(db)
    rows = db.execute("SELECT batch_id, size, prepared_at, ingested_at, usage, transcript, results "
                      "FROM g66_batches ORDER BY prepared_at").fetchall()
    ingested = [r for r in rows if r[3] is not None]
    tok: Counter[str] = Counter()
    agent_tokens, durations = [], []
    for r in ingested:
        t = json.loads(r[5] or "null")
        u = json.loads(r[4] or "{}")
        if t:
            tok.update(t["usage"])
            tok["transcripts"] += 1
        if u.get("total_tokens"):
            agent_tokens.append(int(u["total_tokens"]))
        duration = u.get("duration_ms") or (t or {}).get("duration_ms")
        if duration:
            durations.append(int(duration))
    canary = _canary_summary()
    validated = len(plan.completed)
    start = rows[0][2] if rows else time.time()
    elapsed_h = ((ingested[-1][3] if ingested else time.time()) - start) / 3600
    previous = _read(PROGRESS) if PROGRESS.exists() else {}
    reached = previous.get("checkpoints", {})
    snapshot = {
        "validated": validated,
        "requested_items": totals["requests"],
        "invalid_outputs": totals["invalid_outputs"],
        "technical_failures": totals["technical_failures"],
        "retries": totals["retries"],
        "quarantined": len(plan.quarantined),
        "in_flight": totals["in_flight"],
        "subagents": len(ingested),
        "patterns_per_subagent": round(validated / len(ingested), 2) if ingested else None,
        "transcript_tokens": dict(tok),
        "transcript_tokens_per_validated_pattern": {
            k: round(v / validated, 1) for k, v in tok.items()} if validated else None,
        "agent_total_tokens_mean": statistics.mean(agent_tokens) if agent_tokens else None,
        "agent_duration_ms_mean": statistics.mean(durations) if durations else None,
        "elapsed_hours_first_prepare_to_last_ingest": round(elapsed_h, 3),
        "throughput_validated_per_hour": round(validated / elapsed_h, 1) if elapsed_h else None,
        "orchestrator_usage_since_first_batch": _orchestrator_usage(start),
        "canary": canary,
        "recorded_at_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
    }
    for mark in CHECKPOINTS:
        if validated >= mark and str(mark) not in reached:
            reached[str(mark)] = snapshot
    doc = {
        "schema": "c064-g66-tranche1-progress-v1",
        "protocol_fingerprint": _read(PROTOCOL)["fingerprint"],
        "tranche_patterns": TRANCHE_SIZE,
        "current": snapshot,
        "checkpoints": reached,
        "quota_events": previous.get("quota_events", []),
        "usage_observations": previous.get("usage_observations", []),
    }
    _write(PROGRESS, doc)
    print(json.dumps({k: snapshot[k] for k in ("validated", "invalid_outputs", "retries",
                                               "quarantined", "subagents",
                                               "patterns_per_subagent",
                                               "throughput_validated_per_hour", "canary")}))


def _canary_summary() -> dict[str, Any]:
    if not LEDGERS["canary"].exists():
        return {}
    db = _ledger("canary")
    reference = _adjudicated()
    c: Counter[str] = Counter()
    for key, raw in db.execute(
        "SELECT cache_key, raw_response FROM g6_attempts WHERE status = 'success'"
    ):
        out = json.loads(bytes(raw))
        r = {k: (v["state"], v["assessability"]) for k, v in reference[key]["stage1"].items()}
        c += _compare(_states(out), r)
    return {**dict(c),
            "abstain_agreement": _ratio(c["abstain_agree"], c["both_labelled"]),
            "error_set_match_rate": c["error_set_match"] / c["patterns"] if c["patterns"] else None}


def note(kind: str, text: str) -> None:
    doc = _read(PROGRESS) if PROGRESS.exists() else {"quota_events": [], "usage_observations": []}
    doc.setdefault(kind, []).append(
        {"at_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "note": text})
    _write(PROGRESS, doc)


def backfill() -> None:
    """Re-derive provenance metadata of ingested batches (no ledger outcome changes).

    Adds the self-correction record (file operations + raw initial write) from the subagent
    transcript and the spurious-empty-line count from output.jsonl for batches ingested
    before these fields existed.
    """
    db = _ledger("production")
    rows = db.execute("SELECT batch_id, plan, transcript, results FROM g66_batches "
                      "WHERE ingested_at IS NOT NULL").fetchall()
    updated: Counter[str] = Counter()
    for bid, plan_text, transcript_text, results_text in rows:
        plan = json.loads(plan_text)
        transcript = json.loads(transcript_text or "null") or {}
        results = json.loads(results_text or "{}")
        if not transcript.get("file_ops"):
            fresh = _transcript(RUNS / bid, scan_all=True)
            if fresh:
                transcript.update({k: fresh[k] for k in ("file_ops", "self_corrected",
                                                         "initial_write", "duration_ms")})
                updated["transcript"] += 1
            else:
                updated["transcript_missing"] += 1
        if "spurious_empty_unknown_lines" not in results:
            out = RUNS / bid / "output.jsonl"
            spurious = 0
            for line in (out.read_text(encoding="utf-8").splitlines() if out.exists() else []):
                try:
                    obj = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if isinstance(obj, dict) and obj.get("item_id") not in plan \
                        and not obj.get("subjects"):
                    spurious += 1
            results["spurious_empty_unknown_lines"] = spurious
            updated["results"] += 1
        db.execute("UPDATE g66_batches SET transcript = ?, results = ? WHERE batch_id = ?",
                   (json.dumps(transcript), json.dumps(results), bid))
    db.commit()
    print(json.dumps({"tranche": TRANCHE, "batches": len(rows), **updated}))


def authorize_continuation() -> None:
    doc = {
        "researcher_authorization": "Researcher decision 2026-11-27 (G6.6 Complete "
        "Full-Population Production Attribution): Tranche I accepted; all three remaining "
        "production tranches (16,119 previously unclassified erroneous patterns) authorized "
        "through the existing Anthropic subscription route, subject to the existing provider "
        "authorization conditions and actual subscription limits; no separate approval needed "
        "between these tranches. Methodology unchanged (Haiku 5.5, optimistic deterministic "
        "correct, ABSTAIN primary, ABSTAIN_PARTIAL sensitivity, S0 descriptive, five "
        "NOT_PRESERVED subjects excluded from primary outcomes).",
        "provider": "Anthropic Claude Haiku 5.5 via native Claude Code Agent tool "
        "(researcher's own subscription; Claude Code hosted by T3 Code)",
        "spending_cap_usd": "0.00 (subscription quota only; paid API inference NOT authorized; "
        "no credit purchase; no automatic fallback to API billing)",
        "downstream_use": "Outputs are experimental semantic records with provenance; "
        "projection into supervised outcomes for the academic, non-commercial predictor P is "
        "authorized by the researcher subject to Anthropic's applicable terms; promotion "
        "happens only at G6.7.",
        "population": "tranches2_4_v1",
        "conditions_recorded": _read(AUTH_PUBLIC)["conditions_recorded"],
        "recorded_at_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
    }
    _write(g66.EXECUTION, doc)
    _write(CONTINUATION_AUTH, {"fingerprint": _canonical_fp(doc), **doc})
    g66.dispatch_check()


def select_rest() -> None:
    """Partition the 16,119 remaining patterns into Tranches II-IV (exact cover, no overlap)."""
    routes = _read(g66.ROUTES)
    configure(1)
    done = set(_read(SELECTION)["patterns"])
    remaining = sorted(set(routes["semantic_classifications_remaining"]) - done)
    if len(remaining) != 3 * TRANCHE_SIZE:
        raise SystemExit(f"remaining inventory {len(remaining)} != {3 * TRANCHE_SIZE}")
    if set(remaining) & g66._pilot_cache():
        raise SystemExit("remaining inventory overlaps the pilot cache")
    db = sqlite3.connect(g66.INDEX.resolve().as_uri() + "?mode=ro", uri=True)
    events = Counter(
        fp for (fp,) in db.execute("SELECT pattern_fp FROM events WHERE pattern_fp IS NOT NULL")
    )
    feats = {pid: _features(pid, events[pid]) for pid in remaining}
    sizes = sorted(f["payload_bytes"] for f in feats.values())
    cuts = [sizes[len(sizes) * q // 4] for q in (1, 2, 3)]
    for f in feats.values():
        f["payload_quartile"] = sum(f["payload_bytes"] >= c for c in cuts)
    keys = ("n_errors", "n_candidates", "ref_length", "dependency_linked", "payload_quartile",
            "frequency", "has_not_preserved_prior", "has_partial_prior")
    ordered = sorted(remaining, key=lambda pid: (tuple(feats[pid][k] for k in keys),
                                                 _h(CONTINUATION_SEED, "order", pid)))
    offset = int(_h(CONTINUATION_SEED, "offset"), 16) % 3
    groups: dict[int, list[str]] = {n: [] for n in CONTINUATION_TRANCHES}
    for i, pid in enumerate(ordered):
        groups[CONTINUATION_TRANCHES[(i + offset) % 3]].append(pid)
    if sorted(p for g in groups.values() for p in g) != remaining:
        raise SystemExit("tranche partition is not an exact cover")
    if any(len(g) != TRANCHE_SIZE for g in groups.values()):
        raise SystemExit("unequal tranche sizes")

    def dist(pids: list[str], key: str) -> dict[str, float]:
        c = Counter(str(feats[p][key]) for p in pids)
        return {k: round(v / len(pids), 4) for k, v in sorted(c.items())}

    for n, members in groups.items():
        if set(members) & done:
            raise SystemExit("overlap with Tranche I")
        order = sorted(members, key=lambda pid: _h(CONTINUATION_SEED, f"dispatch{n}", pid))
        text = json.dumps({"seed": CONTINUATION_SEED, "tranche": n, "patterns": order},
                          sort_keys=True)
        path = g66.OUT / f"tranche{n}" / "selection.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        representation = {}
        for key in keys:
            pop, tr = dist(remaining, key), dist(members, key)
            representation[key] = round(
                0.5 * sum(abs(pop.get(k, 0) - tr.get(k, 0)) for k in set(pop) | set(tr)), 4)
        _write(ROOT / f"data/manifests/c064_g66_tranche{n}_selection.json", {
            "schema": "c064-g66-tranche-selection-v2",
            "tranche": n,
            "seed": CONTINUATION_SEED,
            "method": "the 16,119 patterns remaining after Tranche I are sorted by the "
            "Tranche I stratification key (sha256 tie-break) and dealt round-robin to "
            "Tranches II-IV with a seeded offset; exact cover, zero overlap; outcome-blind; "
            "dispatch order sha256(seed|dispatchN|id)",
            "remaining_inventory_before_partition": len(remaining),
            "tranche_patterns": len(members),
            "tranche_events": sum(events[p] for p in members),
            "total_variation_vs_remaining_by_dimension": representation,
            "restricted_selection_sha256": hashlib.sha256(text.encode("utf-8")).hexdigest(),
        })
        print(n, len(members), max(representation.values()),
              hashlib.sha256(text.encode("utf-8")).hexdigest()[:12])


def freeze_continuation(n: int) -> None:
    configure(n)
    if PROTOCOL.exists():
        raise SystemExit(f"tranche {n} protocol already frozen")
    base = _read(ROOT / "data/manifests/c064_g66_tranche1_execution_protocol.json")
    protocol = {
        "name": f"G6.6 Tranche {n} execution protocol (continuation of the frozen Tranche I "
        "protocol; no change to semantic inputs, model or output contract)",
        "base_protocol_fingerprint": base["fingerprint"],
        "authorization_fingerprint": _read(CONTINUATION_AUTH)["fingerprint"],
        "selection_sha256": _read(PUBLIC_SELECTION)["restricted_selection_sha256"],
        "channel": base["protocol"]["channel"],
        "worker_agent": LEAN_AGENT,
        "task_message": bt.TASK_MESSAGE,
        "prompt_version": bt.PROMPT_VERSION,
        "batch_size": base["protocol"]["batch_size"],
        "batch_format": base["protocol"]["batch_format"],
        "validation": base["protocol"]["validation"],
        "retry": base["protocol"]["retry"],
        "canary": base["protocol"]["canary"] + "; canary ledger shared across tranches",
        "halts": base["protocol"]["halts"],
        "policy": base["protocol"]["policy"],
        "bridge": "not repeated: worker semantic inputs, model identity and output contract "
        "unchanged since the Tranche I bridge",
    }
    doc = {"status": "FROZEN", "fingerprint": _canonical_fp(protocol), "protocol": protocol,
           "frozen_at_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
    _write(PROTOCOL, doc)
    print(n, doc["fingerprint"])


def status() -> None:
    out: dict[str, Any] = {}
    for mode in ("bridge", "production", "canary"):
        if LEDGERS[mode].exists() and (mode != "production" or PROTOCOL.exists()):
            db = _ledger(mode)
            plan = ledger.resume_plan(db)
            out[mode] = {"completed": len(plan.completed), "pending": len(plan.pending),
                         "quarantined": len(plan.quarantined), **ledger.totals(db)}
    print(json.dumps(out, indent=1))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tranche", type=int, default=1, choices=(1, 2, 3, 4))
    sub = parser.add_subparsers(dest="cmd", required=True)
    sub.add_parser("authorize")
    sub.add_parser("authorize-continuation")
    sub.add_parser("backfill")
    sub.add_parser("select")
    sub.add_parser("select-rest")
    fc = sub.add_parser("freeze-continuation")
    fc.add_argument("n", type=int, choices=CONTINUATION_TRANCHES)
    p = sub.add_parser("prepare")
    p.add_argument("mode", choices=("bridge", "production"))
    p.add_argument("--size", type=int, default=25)
    p.add_argument("--count", type=int, default=1)
    i = sub.add_parser("ingest")
    i.add_argument("batches", nargs="+")
    i.add_argument("--usage", default="{}", help="JSON list aligned with batches, or one object")
    i.add_argument("--usage-file", help="file with 'batch tokens tool_uses duration_ms' lines")
    sub.add_parser("bridge-report")
    f = sub.add_parser("freeze")
    f.add_argument("size", type=int)
    sub.add_parser("checkpoint")
    w = sub.add_parser("wave")
    w.add_argument("count", type=int)
    n = sub.add_parser("note")
    n.add_argument("kind", choices=("quota_events", "usage_observations"))
    n.add_argument("text")
    sub.add_parser("status")
    args = parser.parse_args()
    configure(args.tranche)
    if args.cmd == "authorize":
        authorize()
    elif args.cmd == "authorize-continuation":
        authorize_continuation()
    elif args.cmd == "backfill":
        backfill()
    elif args.cmd == "select-rest":
        select_rest()
    elif args.cmd == "freeze-continuation":
        freeze_continuation(args.n)
    elif args.cmd == "select":
        select()
    elif args.cmd == "prepare":
        prepare(args.mode, args.size, args.count)
    elif args.cmd == "ingest":
        if args.usage_file:
            table = {}
            for line in Path(args.usage_file).read_text(encoding="utf-8").splitlines():
                parts = line.split()
                if len(parts) == 4:
                    table[parts[0]] = {"total_tokens": int(parts[1]), "tool_uses": int(parts[2]),
                                       "duration_ms": int(parts[3])}
            batches = list(table) if args.batches == ["all"] else args.batches
            for b in batches:
                report = ingest(b, table.get(b, {}))
                if report["halt"]:
                    raise SystemExit(f"HALT: {report['halt']}")
        else:
            usage = json.loads(args.usage)
            usages = usage if isinstance(usage, list) else [usage] * len(args.batches)
            for b, u in zip(args.batches, usages, strict=True):
                ingest(b, u)
    elif args.cmd == "bridge-report":
        bridge_report()
    elif args.cmd == "freeze":
        freeze(args.size)
    elif args.cmd == "checkpoint":
        checkpoint()
    elif args.cmd == "wave":
        wave(args.count)
    elif args.cmd == "note":
        note(args.kind, args.text)
    else:
        status()


if __name__ == "__main__":
    main()
