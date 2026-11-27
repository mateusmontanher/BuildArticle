"""G6.6 production infrastructure: census, preliminary tranche, guarded dispatch, dataset build.

    census          index every project-train event (restricted) and write the sanitized
                    production feasibility report
    tranche N       select a reproducible, outcome-blind preliminary tranche of training
                    students whose unique patterns fit a budget of N classifications
    dispatch-check  refuse unless a researcher-authorized G6.6 execution manifest exists
    prepare/ingest  guarded Haiku dispatch on a separate production ledger

G6.7 materialization is deliberately absent: it follows Gate B and G6.6 (canonical order).

Only training students exist in the restricted projection; validation/test students need an
authorized evaluation phase before their outcomes (and therefore their error patterns) can be
decoded (ADR-0022 decision 8). No model is called here.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import pickle
import sqlite3
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

import buildarticle.data.c064.g6.inventory as inventory
from buildarticle.data.c064 import outcome_guard
from buildarticle.data.c064.g6.source import load_membership
from buildarticle.data.c064.g6.store import STORE, VerifiedRows

ROOT = Path(__file__).resolve().parents[1]
G63 = ROOT / "data/processed/m1_1_c064_g6/restricted/g63"
OUT = ROOT / "data/processed/m1_1_c064_g6/restricted/g66"
INDEX = OUT / "event_index.sqlite3"
PATTERNS = OUT / "patterns.pkl"
FEASIBILITY = ROOT / "data/reports/c064_g66_production_feasibility.json"
TRANCHE_PUBLIC = ROOT / "data/manifests/c064_g66_preliminary_tranche_v1.json"
EXECUTION = ROOT / "data/manifests/c064_g66_execution_authorization.json"
SEED = "g6.6-preliminary-tranche-20261119"
LESSON_RULE = "student x provider days value (one SLAM session timestamp)"
# Measured in G6.3 (Phase II): Haiku via Claude Code subagents on the Pro plan exhausted one
# 5-hour window after ~236 requests (docs/g6_phase2_gate_b_package.md, section 9).
HAIKU_REQUESTS_PER_WINDOW = 236


def _payload_fp(pattern: Any) -> str:
    return str(pattern.fingerprint())


def census() -> None:
    metadata, annotations, _ = inventory.load_inputs()
    membership = load_membership()
    OUT.mkdir(parents=True, exist_ok=True)
    patterns: dict[str, Any] = {}
    rows: list[tuple[Any, ...]] = []
    with outcome_guard.outcome_audit(), outcome_guard._g6_store_connection(STORE) as cx:
        verified = VerifiedRows(cx)
        for event_id, student, _, order, raw in verified:
            payload = json.loads(raw)
            header = payload["header"]
            mask = [int(t["outcome"]) for t in payload["tokens"]]
            try:
                pattern = inventory._pattern(payload, annotations[metadata[event_id][0]])
                key = _payload_fp(pattern)
                patterns.setdefault(key, pattern)
                fp: str | None = key
            except (ValueError, TypeError, KeyError):
                fp = None
            seconds = header.get("time")
            rows.append(
                (
                    event_id,
                    student,
                    int(order),
                    float(header["days"]),
                    header.get("format") or "unknown",
                    float(seconds) if seconds not in (None, "", "null") else None,
                    len(mask),
                    "error" if any(mask) else "correct",
                    fp,
                )
            )
        verified.check()
    if len(rows) != len(membership.students):
        raise ValueError("event index does not reconcile with the approved membership")
    INDEX.unlink(missing_ok=True)
    with sqlite3.connect(INDEX) as db:
        db.execute(
            "CREATE TABLE events (event_id TEXT PRIMARY KEY, student_ref TEXT, replay_order INT,"
            " days REAL, format TEXT, seconds REAL, n_tokens INT, kind TEXT, pattern_fp TEXT)"
        )
        db.executemany("INSERT INTO events VALUES (?,?,?,?,?,?,?,?,?)", rows)
    with PATTERNS.open("wb") as handle:
        pickle.dump(patterns, handle)
    kinds: dict[str, set[str]] = defaultdict(set)
    events: Counter[str] = Counter()
    for row in rows:
        events[row[7] if row[8] else "quarantined"] += 1
        if row[8]:
            kinds[row[7]].add(row[8])
    cached = _pilot_cache()
    needed = {k: len(v) for k, v in kinds.items()}
    total = sum(needed.values())
    remaining = total - len(cached & set(patterns))
    report = {
        "schema": "c064-g66-production-feasibility-v1",
        "scope": "project-train students only (1,815); validation/test need an authorized "
        "evaluation phase before their error patterns can be built",
        "events": dict(events),
        "unique_patterns_required": needed,
        "exact_pattern_cache_reuse_events_per_call": round(
            (events["error"] + events["correct"]) / total, 3
        ),
        "already_classified_by_haiku_pilot": len(cached & set(patterns)),
        "remaining_classifications": remaining,
        "haiku_subscription": {
            "requests_per_5h_window_measured": HAIKU_REQUESTS_PER_WINDOW,
            "windows_required": round(remaining / HAIKU_REQUESTS_PER_WINDOW, 1),
            "continuous_wall_clock_hours_lower_bound": round(
                remaining / HAIKU_REQUESTS_PER_WINDOW * 5, 1
            ),
            "note": "One Pro 5h window measured in G6.3, with Sonnet orchestration; weekly "
            "caps were not observable and would lengthen this lower bound.",
        },
        "monetary": "US$0 on the subscription route; any API or Jev route needs an approved "
        "budget (see data/reports/c064_g6_phase2_audit_preparation.json for planning costs).",
        "authorization_open": [
            "downstream use of Haiku/Jev outputs as training labels (provider terms)",
            "Jev licence question BLK-1",
            "evaluation phase for validation/test outcome decoding",
        ],
    }
    FEASIBILITY.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2))


def _pilot_cache() -> set[str]:
    """Pattern ids already classified by Haiku in G6.3 (V3.1 primary successes)."""
    manifest = json.loads((G63 / "sample_manifest.json").read_text(encoding="utf-8"))
    by_payload = {e["payload_fp"]: e["pattern_id"] for e in manifest["entries"]}
    with sqlite3.connect(
        (G63 / "ledger_v3_1.sqlite3").resolve().as_uri() + "?mode=ro", uri=True
    ) as db:
        return {
            by_payload[pfp]
            for (pfp,) in db.execute(
                "SELECT payload_fp FROM g6_attempts WHERE status='success' AND repeat_index=0"
            )
        }


def _rank(student: str) -> str:
    return hashlib.sha256(f"{SEED}|{student}".encode()).hexdigest()


def tranche(budget: int) -> None:
    with sqlite3.connect(INDEX.resolve().as_uri() + "?mode=ro", uri=True) as db:
        rows = db.execute("SELECT student_ref, kind, pattern_fp FROM events").fetchall()
    with PATTERNS.open("rb") as handle:
        patterns = pickle.load(handle)
    by_student: dict[str, set[str]] = defaultdict(set)
    quarantined: Counter[str] = Counter()
    for student, _, fp in rows:
        if fp is None:
            quarantined[student] += 1
        else:
            by_student[student].add(fp)
    cached = _pilot_cache()

    def take(limit: int) -> tuple[list[str], set[str]]:
        # Strict prefix of the hash order: a simple random sample of training students.
        # Skipping large students would bias the tranche toward short histories.
        picked: list[str] = []
        union: set[str] = set()
        for student in sorted(by_student, key=_rank):
            if len((union | by_student[student]) - cached) > limit:
                break
            picked.append(student)
            union |= by_student[student]
        return picked, union

    chosen, needed = take(budget)
    sweep = {}
    for limit in (500, 1000, 2000, 4000, 8000, 16000):
        picked, union = take(limit)
        sweep[str(limit)] = {"students": len(picked), "patterns_to_classify": len(union - cached)}

    def exposure(students: set[str]) -> Counter[str]:
        counts: Counter[str] = Counter()
        for student, _, fp in rows:
            if student in students and fp is not None:
                counts.update(patterns[fp].request.candidate_subjects)
        return counts

    full, part = exposure(set(by_student)), exposure(set(chosen))
    total_f, total_p = sum(full.values()), sum(part.values()) or 1
    tvd = 0.5 * sum(abs(full[s] / total_f - part[s] / total_p) for s in full)
    restricted = {"seed": SEED, "budget": budget, "students": chosen, "patterns": sorted(needed)}
    (OUT / "tranche_v1.json").write_text(json.dumps(restricted), encoding="utf-8")
    public = {
        "schema": "c064-g66-preliminary-tranche-v1",
        "status": "PROPOSED_PRELIMINARY_POPULATION_NOT_AUTHORIZED_FOR_INFERENCE",
        "selection": "training students ranked by sha256(seed|student); strict prefix "
        "while unique uncached patterns fit the budget; metadata only, outcome-blind; split-v1 "
        "unchanged; frozen full population unchanged",
        "seed": SEED,
        "classification_budget": budget,
        "students": len(chosen),
        "training_students_available": len(by_student),
        "events": sum(1 for s, _, _ in rows if s in set(chosen)),
        "unique_patterns": len(needed),
        "patterns_already_classified": len(needed & cached),
        "patterns_to_classify": len(needed - cached),
        "students_with_quarantined_events": sum(1 for s in chosen if quarantined[s]),
        "budget_sweep": sweep,
        "subject_exposure_total_variation_vs_population": round(tvd, 4),
        "restricted_list_sha256": hashlib.sha256(
            json.dumps(restricted, sort_keys=True).encode()
        ).hexdigest(),
        "limitations": "Training students only. Validation/test tranches require an "
        "authorized evaluation phase. Preliminary results must never be reported as "
        "full-population results.",
    }
    TRANCHE_PUBLIC.write_text(json.dumps(public, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(public, indent=2))


def dispatch_check() -> None:
    if not EXECUTION.is_file():
        raise SystemExit(
            "REFUSED: no researcher-authorized G6.6 execution manifest "
            f"({EXECUTION.name}); production inference stays blocked"
        )
    doc = json.loads(EXECUTION.read_text(encoding="utf-8"))
    required = ("researcher_authorization", "provider", "spending_cap_usd", "downstream_use")
    if any(not doc.get(k) for k in required):
        raise SystemExit("REFUSED: execution manifest lacks " + ", ".join(required))
    print(json.dumps({"dispatch": "AUTHORIZED", **{k: doc[k] for k in required}}))


ROUTES = OUT / "routes_optimistic_v1.json"
ROUTES_REPORT = ROOT / "data/reports/c064_g66_optimistic_correct.json"
POPULATIONS = ("preliminary_tranche_v1", "full_training_hybrid_v1")


def dispatch_scope(authorization: dict[str, Any]) -> list[str]:
    """Pattern ids the authorized run may classify.

    ``full_training_hybrid_v1`` (G6.6 micropilot): every training pattern routed to semantic
    error attribution by the optimistic-correct policy and not already classified in the pilot;
    fully correct patterns never reach a classifier. The restricted route table must match the
    sha recorded in the public dry-run report. Default: the preliminary tranche.
    """
    population = authorization.get("population", "preliminary_tranche_v1")
    if population not in POPULATIONS:
        raise SystemExit(f"REFUSED: unknown population {population!r}")
    if population == "full_training_hybrid_v1":
        text = ROUTES.read_text(encoding="utf-8")
        report = json.loads(ROUTES_REPORT.read_text(encoding="utf-8"))
        expected = report["a4_population_dry_run"]["restricted_route_table_sha256"]
        if hashlib.sha256(text.encode()).hexdigest() != expected:
            raise SystemExit("REFUSED: route table does not match the dry-run report")
        return sorted(json.loads(text)["semantic_classifications_remaining"])
    chosen = json.loads((OUT / "tranche_v1.json").read_text(encoding="utf-8"))
    return sorted(set(chosen["patterns"]) - _pilot_cache())


def _production_ledger() -> tuple[sqlite3.Connection, dict[str, Any], list[str]]:
    from buildarticle.data.c064.g6 import ledger

    dispatch_check()
    authorization = json.loads(EXECUTION.read_text(encoding="utf-8"))
    fingerprint = hashlib.sha256(json.dumps(authorization, sort_keys=True).encode()).hexdigest()
    todo = dispatch_scope(authorization)
    db = ledger.open_ledger(OUT / "ledger_haiku.sqlite3")
    db.execute("CREATE TABLE IF NOT EXISTS g66_runs (attempt_id INTEGER PRIMARY KEY, run_dir TEXT)")
    ledger.bind_protocol(db, fingerprint, set(todo))
    return db, authorization, todo


def prepare(n: int) -> None:
    """Reserve up to n attempts and write minimized worker tasks (G6.3 V3.1 contract)."""
    import g6_phase2_g63 as g63

    from buildarticle.data.c064.g6 import adapters, ledger
    from buildarticle.data.c064.g6.contract import load_definitions, payload_fingerprint

    db, _, todo = _production_ledger()
    plan = ledger.resume_plan(db)
    open_keys = {
        p.cache_key
        for p in plan.pending
        if p.attempts_remaining > 0 and not p.in_flight_attempt_ids
    }
    with PATTERNS.open("rb") as handle:
        patterns = pickle.load(handle)
    defs = load_definitions(json.loads(g63.TAXONOMY.read_text(encoding="utf-8")))
    reserved = []
    for pid in [p for p in todo if p in open_keys][:n]:
        payload = g63._payload(patterns[pid], defs)
        attempt = ledger.reserve_attempt(
            db,
            cache_key=pid,
            payload_fp=payload_fingerprint(payload),
            provider=adapters.HAIKU_SPEC.provider,
            model=adapters.HAIKU_SPEC.model,
            prompt_version=adapters.HAIKU_SPEC.prompt_version,
            repeat_index=0,
            billing="subscription",
            reserve_nano_usd=0,
            budget_nano_usd=0,
        )
        run = OUT / "runs" / f"a{attempt:05d}"
        run.mkdir(parents=True, exist_ok=True)
        (run / "task.md").write_text(adapters.render_haiku_task(payload), encoding="utf-8")
        db.execute("INSERT OR REPLACE INTO g66_runs VALUES (?, ?)", (attempt, str(run)))
        reserved.append(attempt)
    template = g63.TASK_MESSAGE.format(d=(OUT / "runs").as_posix() + "/a<NNNNN>")
    print(json.dumps({"attempts": reserved, "message_template": template}))


def ingest(ids: list[int]) -> None:
    """Validate worker replies with the G6.3 contract; invalid replies never become results."""
    import g6_phase2_g63 as g63

    from buildarticle.data.c064.g6 import adapters, ledger
    from buildarticle.data.c064.g6.contract import ContractViolation

    db, _, _ = _production_ledger()
    with PATTERNS.open("rb") as handle:
        patterns = pickle.load(handle)
    results: Counter[str] = Counter()
    for attempt in ids:
        row = db.execute(
            "SELECT a.cache_key, a.status, r.run_dir FROM g6_attempts a JOIN g66_runs r "
            "USING (attempt_id) WHERE attempt_id = ?",
            (attempt,),
        ).fetchone()
        if row is None or row[1] != "reserved":
            results["skipped_not_reserved"] += 1
            continue
        pid, _, run = row
        transcript = g63._transcript(run)
        if transcript and any(
            not m.startswith("claude-haiku") for m in transcript["models"] if m != "<synthetic>"
        ):
            raise SystemExit(f"HALT: model identity mismatch in attempt {attempt}")
        reply = Path(run) / "reply.json"
        if not reply.exists():
            ledger.record_failure(
                db, attempt, kind="technical_failure", error_code="no_reply_file", cost_nano_usd=0
            )
            results["technical_failure"] += 1
            continue
        raw = reply.read_bytes()
        try:
            adapters.accept_haiku_reply(raw.decode("utf-8"), patterns[pid].request)
        except (ContractViolation, UnicodeDecodeError) as error:
            code = str(getattr(error, "code", None) or type(error).__name__)[:120]
            ledger.record_failure(
                db,
                attempt,
                kind="invalid_output",
                error_code=code,
                raw_response=raw,
                cost_nano_usd=0,
            )
            results["invalid_output"] += 1
            continue
        ledger.record_success(
            db, attempt, raw_response=raw, input_tokens=None, output_tokens=None, cost_nano_usd=0
        )
        results["success"] += 1
    print(json.dumps({"ingested": dict(results), "totals": ledger.totals(db)}))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="cmd", required=True)
    sub.add_parser("census")
    t = sub.add_parser("tranche")
    t.add_argument("budget", type=int)
    sub.add_parser("dispatch-check")
    p = sub.add_parser("prepare")
    p.add_argument("n", type=int)
    i = sub.add_parser("ingest")
    i.add_argument("ids", type=int, nargs="+")
    args = parser.parse_args()
    if args.cmd == "census":
        census()
    elif args.cmd == "tranche":
        tranche(args.budget)
    elif args.cmd == "dispatch-check":
        dispatch_check()
    elif args.cmd == "prepare":
        prepare(args.n)
    elif args.cmd == "ingest":
        ingest(args.ids)


if __name__ == "__main__":
    main()
