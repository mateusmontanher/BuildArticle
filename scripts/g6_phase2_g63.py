"""G6.3 execution driver: freeze the pilot sample and run the Haiku arm through subagents.

Commands (run by the orchestrator only; outputs under the RESTRICTED directory stay untracked):

  freeze                 rebuild the error/correct pattern populations from the guarded
                         projection, verify their fingerprints against the protocol, draw the
                         sample with ``pilot.sample`` and the frozen seed, build the minimized
                         payloads and write the restricted sample manifest plus a public
                         aggregate summary (no pattern identifiers).
  prepare N [--split S]  reserve the next N Haiku attempts in the restricted ledger and
                         materialize one run directory per attempt (task.md); prints the
                         subagent instruction for each.
  ingest ID [ID ...]     validate each run directory's reply.json against the contract and
                         close the reservation (success / invalid_output / technical_failure);
                         model id and tokens are read from the harness subagent transcript.
  status                 ledger totals, halt check and per-split progress (aggregate).

No model is called here: inference is performed by the native Agent tool (model=haiku).
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import pickle
import sqlite3
from collections import Counter, defaultdict
from fractions import Fraction
from pathlib import Path
from typing import Any

from buildarticle.data.c064 import outcome_guard
from buildarticle.data.c064.g5 import common as g5c
from buildarticle.data.c064.g6 import adapters, inventory, ledger, pilot, population
from buildarticle.data.c064.g6 import assessability as asm
from buildarticle.data.c064.g6.contract import (
    ContractViolation,
    build_payload,
    inference_cache_key,
    load_definitions,
    payload_fingerprint,
)
from buildarticle.data.c064.g6.evidence import AttributionInput, extract
from buildarticle.data.c064.g6.store import STORE

ROOT = Path(__file__).resolve().parents[1]
PROTOCOL = ROOT / "data/manifests/c064_g6_phase2_protocol_v3_1_execution.json"
SAMPLE_PROTOCOL = "e754b3b41a36e8f2d9fef551dc1d59093dad2d073677b4e8fdb3651da7229f39"  # V3 froze it
TAXONOMY = ROOT / "data/taxonomy/c064-shared-es-en-v2.1/shared_taxonomy.json"
RESTRICTED = ROOT / "data/processed/m1_1_c064_g6/restricted/g63"
PUBLIC_SUMMARY = ROOT / "data/reports/c064_g6_phase2_sample_frozen.json"
LEDGER = RESTRICTED / "ledger_v3_1.sqlite3"  # V3 ledger (ledger.sqlite3) is closed
RUNS = RESTRICTED / "runs_v3_1"  # V3 run directories live in runs_v3
SUBAGENT_ROOT = Path.home() / ".claude/projects/C--Users-leand-projects-BuildArticle"
ROW_QUERY = "SELECT event_id, student_ref, payload FROM events ORDER BY rowid"
HAIKU = adapters.HAIKU_SPEC
JEV = adapters.JEV_SPEC
REPEATS_PER_KIND = 20
HALT = ledger.HaltCondition(
    max_schema_violation_rate=0.20, max_technical_failure_rate=0.20, min_sample=30
)
TASK_MESSAGE = (
    "Read {d}/task.md and follow it exactly. It is your only input. Write your complete answer "
    "(a single JSON object, nothing else) to {d}/reply.json in a single Write call. Do not open, "
    "search or modify any other file and do not run code. Reply with only: the output path and "
    "the exact model name/ID you are running as, if you know it."
)
OBSERVED_SCHEMA = """
CREATE TABLE IF NOT EXISTS g63_observed (
    attempt_id INTEGER PRIMARY KEY,
    transcript TEXT,
    model_ids TEXT,
    input_tokens INTEGER, cache_creation_tokens INTEGER, cache_read_tokens INTEGER,
    output_tokens INTEGER, assistant_messages INTEGER,
    self_declared TEXT,
    run_dir TEXT NOT NULL
);
"""


def _protocol() -> dict[str, Any]:
    doc: dict[str, Any] = json.loads(PROTOCOL.read_text(encoding="utf-8"))
    text = json.dumps(doc["protocol"], sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    if hashlib.sha256(text.encode("utf-8")).hexdigest() != doc["fingerprint"]:
        raise SystemExit("protocol file does not match its fingerprint")
    return doc


def _label_band(n: int) -> str:
    return "0" if n == 0 else "1" if n == 1 else "2+"


# ------------------------------------------------------------------------------- freeze


def _populations() -> tuple[tuple[pilot.Candidate, ...], dict[str, Any], str, str]:
    metadata, annotations, eligible = inventory.load_inputs()
    defs = load_definitions(json.loads(TAXONOMY.read_text(encoding="utf-8")))
    acc: dict[str, population._Accumulator] = {}
    correct: dict[str, str] = {}
    patterns: dict[str, Any] = {}
    with outcome_guard.outcome_audit(), outcome_guard._g6_store_connection(STORE) as cx:
        for event_id, student, raw in cx.execute(ROW_QUERY):
            row = json.loads(raw)
            annotation = annotations[metadata[event_id][0]]
            mask = tuple(int(t["outcome"]) for t in row["tokens"])
            try:
                pattern = inventory._pattern(row, annotation)
            except (ValueError, TypeError, KeyError):
                continue
            fp = pattern.fingerprint()
            patterns.setdefault(fp, pattern)
            if not any(mask):
                band = _label_band(len(annotation.subjects))
                correct[fp] = f"{pattern.exercise_format}|labels={band}"
                continue
            a = acc.get(fp)
            if a is None:
                interaction = population.dependency_interaction(
                    extract(pattern.request.tokens, mask), mask
                )
                a = population._Accumulator(
                    pattern.exercise_format,
                    annotation.subjects,
                    sum(mask),
                    interaction,
                    bool(eligible.intersection(annotation.subjects)),
                )
                acc[fp] = a
            a.multiplicity += 1
            a.students.add(student)
    profiles = [
        population.PatternProfile(
            fp,
            a.exercise_format,
            a.subjects,
            a.incorrect_tokens,
            a.dependency_interaction,
            a.has_preliminary_candidate,
            a.multiplicity,
            len(a.students),
        )
        for fp, a in acc.items()
    ]
    rare, high = population.proposed_thresholds(profiles)
    error_pop = population.candidates(profiles, rare_subjects=rare, high_multiplicity=high)
    error_fp = population.population_fingerprint(error_pop)
    correct_fp = hashlib.sha256(
        json.dumps(sorted([fp, s] for fp, s in correct.items()), separators=(",", ":")).encode()
    ).hexdigest()
    cands = tuple(
        pilot.Candidate(c.pattern_id, "error|" + c.probability_stratum, c.diagnostic_strata)
        for c in error_pop
    )
    cands += tuple(pilot.Candidate(fp, "correct|" + s, ()) for fp, s in sorted(correct.items()))
    return cands, {"patterns": patterns, "defs": defs}, error_fp, correct_fp


def _payload(pattern: Any, defs: Any) -> dict[str, Any]:
    request = pattern.request
    payload: dict[str, Any] = build_payload(
        request,
        exercise_format=pattern.exercise_format,
        definitions=defs,
        correspondence_priors={
            s: asm.correspondence_prior_label(s) for s in request.candidate_subjects
        },
        detector_positions={
            s: asm.detect(s, request.tokens) or () for s in request.candidate_subjects
        },
        taxonomy_version=g5c.TAXONOMY_VERSION,
        taxonomy_sha256=g5c.TAXONOMY_SHA256,
    )
    return payload


def _repeat_rank(seed: str, kind: str, pid: str) -> str:
    return hashlib.sha256(f"{seed}|repeat|{kind}|{pid}".encode()).hexdigest()


def freeze() -> None:
    doc = _protocol()
    proto = doc["protocol"]
    sampling = proto["sampling"]
    pops = proto["populations"]
    cands, ctx, error_fp, correct_fp = _populations()
    if error_fp != pops["error_patterns"]["fingerprint"]:
        raise SystemExit(f"error population fingerprint mismatch: {error_fp}")
    if correct_fp != pops["correct_patterns"]["fingerprint"]:
        raise SystemExit(f"correct population fingerprint mismatch: {correct_fp}")
    seed = sampling["seed"]
    split_of = {
        c.pattern_id: (
            "audit" if pilot._rank(seed, "split", c.pattern_id) < (1 << 256) // 2 else "development"
        )
        for c in cands
    }
    by_cell: Counter[tuple[str, str]] = Counter(
        (split_of[c.pattern_id], c.probability_stratum) for c in cands
    )
    by_tag: Counter[tuple[str, str]] = Counter(
        (split_of[c.pattern_id], t) for c in cands for t in set(c.diagnostic_strata)
    )
    sizes: dict[tuple[str, str], int] = {}
    capped: list[dict[str, Any]] = []
    for key, n in sampling["probability_sizes"].items():
        split, stratum = key.split("|", 1)
        available = by_cell[(split, stratum)]
        sizes[(split, stratum)] = min(n, available)
        if available < n:
            capped.append({"cell": key, "requested": n, "available": available})
    tags = sorted({t for c in cands for t in c.diagnostic_strata})
    limits: dict[tuple[str, str], int] = {}
    for split, limit in (
        ("audit", sampling["directed"]["audit_per_tag"]),
        ("development", sampling["directed"]["development_per_tag"]),
    ):
        for tag in tags:
            limits[(split, tag)] = min(limit, by_tag[(split, tag)])
            if by_tag[(split, tag)] < limit:
                capped.append(
                    {
                        "cell": f"{split}|directed|{tag}",
                        "requested": limit,
                        "available": by_tag[(split, tag)],
                    }
                )
    drawn = pilot.sample(
        cands,
        seed=seed,
        audit_fraction=Fraction(1, 2),
        probability_sizes=sizes,
        directed_limits=limits,
    )
    entries: dict[str, dict[str, Any]] = {}
    for s in drawn:
        e = entries.setdefault(
            s.pattern_id,
            {
                "pattern_id": s.pattern_id,
                "split": s.split,
                "kind": "error"
                if s.stratum.startswith("error|") or s.selection == "directed"
                else "correct",
                "selections": [],
            },
        )
        if s.selection == "probability":
            e["kind"] = s.stratum.split("|", 1)[0]
        e["selections"].append(
            {
                "selection": s.selection,
                "stratum": s.stratum,
                "n": s.inclusion_numerator,
                "N": s.inclusion_denominator,
            }
        )
    for kind in ("error", "correct"):
        pool = sorted(
            (
                pid
                for pid, e in entries.items()
                if e["split"] == "audit"
                and e["kind"] == kind
                and any(x["selection"] == "probability" for x in e["selections"])
            ),
            key=lambda pid: _repeat_rank(seed, kind, pid),
        )
        for pid in pool[:REPEATS_PER_KIND]:
            entries[pid]["repeat"] = True
    payload_dir = RESTRICTED / "payloads"
    payload_dir.mkdir(parents=True, exist_ok=True)
    requests: dict[str, AttributionInput] = {}
    for pid, e in sorted(entries.items()):
        pattern = ctx["patterns"][pid]
        payload = _payload(pattern, ctx["defs"])
        pfp = payload_fingerprint(payload)
        e["payload_fp"] = pfp
        e["repeat"] = bool(e.get("repeat"))
        (payload_dir / f"{pfp}.json").write_text(
            json.dumps(payload, ensure_ascii=False, sort_keys=True, indent=1) + "\n",
            encoding="utf-8",
        )
        requests[pfp] = pattern.request
    with (RESTRICTED / "requests.pkl").open("wb") as fh:
        pickle.dump(requests, fh)
    ordered = sorted(entries.values(), key=lambda e: e["pattern_id"])
    sample_fp = hashlib.sha256(
        json.dumps(ordered, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()
    manifest = {
        "schema": "c064-g6-phase2-frozen-sample-v1",
        "status": "FROZEN",
        "protocol_fingerprint": doc["fingerprint"],
        "seed": seed,
        "sample_fingerprint": sample_fp,
        "entries": ordered,
    }
    (RESTRICTED / "sample_manifest.json").write_text(
        json.dumps(manifest, indent=1, sort_keys=True) + "\n", encoding="utf-8"
    )
    counts: Counter[str] = Counter()
    cells: dict[str, Counter[str]] = defaultdict(Counter)
    for e in ordered:
        counts[f"unique_{e['split']}_{e['kind']}"] += 1
        counts["unique_total"] += 1
        counts["repeats"] += int(e["repeat"])
        for x in e["selections"]:
            cells[f"{e['split']}|{x['selection']}"][x["stratum"]] += 1
    counts["overlap_probability_and_directed"] = sum(
        1 for e in ordered if len({x["selection"] for x in e["selections"]}) > 1
    )
    counts["nominal_inferences_per_model"] = counts["unique_total"] + counts["repeats"]
    summary = {
        "schema": "c064-g6-phase2-sample-frozen-summary-v1",
        "status": "FROZEN (aggregate only; pattern identifiers are restricted)",
        "protocol_fingerprint": doc["fingerprint"],
        "seed": seed,
        "sample_fingerprint": sample_fp,
        "population_fingerprints_verified": {"error": error_fp, "correct": correct_fp},
        "counts": dict(sorted(counts.items())),
        "cells": {k: dict(sorted(v.items())) for k, v in sorted(cells.items())},
        "small_stratum_caps_applied": capped,
        "inclusion_probabilities": "n/N per (split, probability stratum) kept in the restricted "
        "manifest; directed selections carry none",
    }
    PUBLIC_SUMMARY.write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(summary["counts"]))


# ------------------------------------------------------------------------------- ledger


def _sample() -> dict[str, Any]:
    data: dict[str, Any] = json.loads(
        (RESTRICTED / "sample_manifest.json").read_text(encoding="utf-8")
    )
    return data


def _schedule(manifest: dict[str, Any], spec: adapters.ClassifierSpec) -> list[dict[str, Any]]:
    """Deterministic run order: development, then audit primaries, then audit repeats."""
    seed = manifest["seed"]
    rows = []
    for e in manifest["entries"]:
        for rep in (0, 1) if e["repeat"] else (0,):
            key = inference_cache_key(
                e["payload_fp"],
                provider=spec.provider,
                model=spec.model,
                prompt_version=spec.prompt_version,
                repeat_index=rep,
            )
            phase = 0 if e["split"] == "development" else 1 + rep
            rows.append(
                {
                    "cache_key": key,
                    "payload_fp": e["payload_fp"],
                    "repeat_index": rep,
                    "split": e["split"],
                    "kind": e["kind"],
                    "phase": phase,
                    "order": hashlib.sha256(f"{seed}|order|{key}".encode()).hexdigest(),
                }
            )
    return sorted(rows, key=lambda r: (r["phase"], r["order"]))


def _open() -> tuple[sqlite3.Connection, dict[str, Any], list[dict[str, Any]]]:
    doc = _protocol()
    manifest = _sample()
    if manifest["protocol_fingerprint"] != SAMPLE_PROTOCOL:
        raise SystemExit("sample manifest was not frozen under protocol V3")
    haiku = _schedule(manifest, HAIKU)
    jev = _schedule(manifest, JEV)
    db = ledger.open_ledger(LEDGER)
    db.executescript(OBSERVED_SCHEMA)
    ledger.bind_protocol(db, doc["fingerprint"], {r["cache_key"] for r in haiku + jev})
    return db, manifest, haiku


def prepare(n: int, split: str | None) -> None:
    db, _, schedule = _open()
    reason = ledger.halt_reason(ledger.totals(db), HALT)
    if reason:
        raise SystemExit(f"HALT: {reason}")
    plan = ledger.resume_plan(db)
    for key in plan.awaiting_quarantine:
        ledger.quarantine(db, key)
    open_keys = {
        p.cache_key
        for p in plan.pending
        if p.attempts_remaining > 0 and not p.in_flight_attempt_ids
    }
    chosen = [
        r
        for r in schedule
        if r["cache_key"] in open_keys and (split is None or r["split"] == split)
    ][:n]
    out = []
    for r in chosen:
        attempt = ledger.reserve_attempt(
            db,
            cache_key=r["cache_key"],
            payload_fp=r["payload_fp"],
            provider=HAIKU.provider,
            model=HAIKU.model,
            prompt_version=HAIKU.prompt_version,
            repeat_index=r["repeat_index"],
            billing="subscription",
            reserve_nano_usd=0,
            budget_nano_usd=0,
        )
        payload = json.loads(
            (RESTRICTED / "payloads" / f"{r['payload_fp']}.json").read_text(encoding="utf-8")
        )
        d = RUNS / f"a{attempt:05d}"
        d.mkdir(parents=True, exist_ok=True)
        (d / "task.md").write_text(adapters.render_haiku_task(payload), encoding="utf-8")
        db.execute(
            "INSERT OR REPLACE INTO g63_observed (attempt_id, run_dir) VALUES (?, ?)",
            (attempt, str(d)),
        )
        out.append(attempt)
    print(
        json.dumps(
            {
                "attempts": out,
                "message_template": TASK_MESSAGE.format(d=RUNS.as_posix() + "/a<NNNNN>"),
            }
        )
    )


def _transcript(run_dir: str) -> dict[str, Any] | None:
    needle = Path(run_dir).as_posix()
    for path in sorted(
        SUBAGENT_ROOT.glob("*/subagents/*.jsonl"), key=lambda p: p.stat().st_mtime, reverse=True
    )[:400]:
        text = path.read_text(encoding="utf-8", errors="replace")
        first = text.split("\n", 3)[:3]
        if not any(needle in line for line in first):
            continue
        models: set[str] = set()
        usage: Counter[str] = Counter()
        msgs = 0
        last_text = ""
        seen_ids: set[str] = set()
        for line in text.splitlines():
            try:
                obj = json.loads(line)
            except json.JSONDecodeError:
                continue
            msg = obj.get("message") or {}
            if obj.get("type") != "assistant" or msg.get("role") != "assistant":
                continue
            mid = str(msg.get("id"))
            if mid in seen_ids:
                continue
            seen_ids.add(mid)
            msgs += 1
            if msg.get("model"):
                models.add(msg["model"])
            u = msg.get("usage") or {}
            for k in (
                "input_tokens",
                "cache_creation_input_tokens",
                "cache_read_input_tokens",
                "output_tokens",
            ):
                usage[k] += int(u.get(k) or 0)
            for block in msg.get("content") or []:
                if isinstance(block, dict) and block.get("type") == "text":
                    last_text = block.get("text", "")
        return {
            "path": str(path),
            "models": sorted(models),
            "usage": usage,
            "messages": msgs,
            "self_declared": last_text[-300:],
        }
    return None


def ingest(ids: list[int]) -> None:
    db, _, _ = _open()
    with (RESTRICTED / "requests.pkl").open("rb") as fh:
        requests: dict[str, AttributionInput] = pickle.load(fh)
    results: Counter[str] = Counter()
    mismatched: list[int] = []
    for attempt in ids:
        row = db.execute(
            "SELECT a.payload_fp, a.status, o.run_dir FROM g6_attempts a JOIN "
            "g63_observed o USING (attempt_id) WHERE attempt_id = ?",
            (attempt,),
        ).fetchone()
        if row is None or row[1] != "reserved":
            results["skipped_not_reserved"] += 1
            continue
        pfp, _, run_dir = row
        t = _transcript(run_dir)
        tokens: dict[str, int | None] = {"input_tokens": None, "output_tokens": None}
        if t:
            u = t["usage"]
            tokens = {
                "input_tokens": u["input_tokens"]
                + u["cache_creation_input_tokens"]
                + u["cache_read_input_tokens"],
                "output_tokens": u["output_tokens"],
            }
            db.execute(
                """UPDATE g63_observed SET transcript = ?, model_ids = ?, input_tokens = ?,
                          cache_creation_tokens = ?, cache_read_tokens = ?, output_tokens = ?,
                          assistant_messages = ?, self_declared = ? WHERE attempt_id = ?""",
                (
                    t["path"],
                    ",".join(t["models"]),
                    u["input_tokens"],
                    u["cache_creation_input_tokens"],
                    u["cache_read_input_tokens"],
                    u["output_tokens"],
                    t["messages"],
                    t["self_declared"],
                    attempt,
                ),
            )
            # "<synthetic>" marks a harness-generated error turn (e.g. HTTP 429 after the
            # worker already wrote its reply); it is not a model identity.
            if any(not m.startswith("claude-haiku") for m in t["models"] if m != "<synthetic>"):
                mismatched.append(attempt)
        reply = Path(run_dir) / "reply.json"
        if not reply.exists():
            ledger.record_failure(
                db,
                attempt,
                kind="technical_failure",
                error_code="no_reply_file",
                cost_nano_usd=0,
                input_tokens=tokens["input_tokens"],
                output_tokens=tokens["output_tokens"],
            )
            results["technical_failure"] += 1
            continue
        raw = reply.read_bytes()
        try:
            adapters.accept_haiku_reply(raw.decode("utf-8"), requests[pfp])
        except (ContractViolation, UnicodeDecodeError) as error:
            code = getattr(error, "code", None) or type(error).__name__
            ledger.record_failure(
                db,
                attempt,
                kind="invalid_output",
                error_code=str(code)[:120],
                raw_response=raw,
                cost_nano_usd=0,
                input_tokens=tokens["input_tokens"],
                output_tokens=tokens["output_tokens"],
            )
            results["invalid_output:" + str(code)[:60]] += 1
            continue
        ledger.record_success(
            db,
            attempt,
            raw_response=raw,
            cost_nano_usd=0,
            input_tokens=tokens["input_tokens"],
            output_tokens=tokens["output_tokens"],
        )
        results["success"] += 1
    totals = ledger.totals(db)
    print(
        json.dumps(
            {
                "ingested": dict(results),
                "identity_mismatch_attempts": mismatched,
                "halt": ledger.halt_reason(totals, HALT),
                "totals": totals,
            }
        )
    )
    if mismatched:
        raise SystemExit("HALT: model identity mismatch")


def status() -> None:
    db, _, schedule = _open()
    plan = ledger.resume_plan(db)
    done = set(plan.completed)
    by: Counter[str] = Counter()
    for r in schedule:
        tag = f"{r['split']}|rep{r['repeat_index']}"
        by[tag + "|total"] += 1
        by[tag + "|done"] += int(r["cache_key"] in done)
    obs = db.execute("""SELECT count(*), sum(input_tokens), sum(cache_creation_tokens),
                        sum(cache_read_tokens), sum(output_tokens), group_concat(DISTINCT model_ids)
                        FROM g63_observed WHERE transcript IS NOT NULL""").fetchone()
    print(
        json.dumps(
            {
                "totals": ledger.totals(db),
                "halt": ledger.halt_reason(ledger.totals(db), HALT),
                "progress": dict(sorted(by.items())),
                "quarantined": len(plan.quarantined),
                "observed": {
                    "attempts_with_transcript": obs[0],
                    "input_uncached": obs[1],
                    "cache_creation": obs[2],
                    "cache_read": obs[3],
                    "output": obs[4],
                    "models": obs[5],
                },
            },
            indent=1,
        )
    )


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    sub = parser.add_subparsers(dest="cmd", required=True)
    sub.add_parser("freeze")
    p = sub.add_parser("prepare")
    p.add_argument("n", type=int)
    p.add_argument("--split", choices=("development", "audit"))
    i = sub.add_parser("ingest")
    i.add_argument("ids", type=int, nargs="+")
    sub.add_parser("status")
    args = parser.parse_args(argv)
    os.chdir(ROOT)
    if args.cmd == "freeze":
        freeze()
    elif args.cmd == "prepare":
        prepare(args.n, args.split)
    elif args.cmd == "ingest":
        ingest(args.ids)
    else:
        status()


if __name__ == "__main__":
    main()
