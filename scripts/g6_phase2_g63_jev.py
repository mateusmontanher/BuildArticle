"""G6.3 Jev arm driver under protocol V3.2 (alias 'jev-latest' with echo check).

    run N [--split development|audit]   send up to N pending attempts, sequentially
    status                              ledger totals, spend, echo, progress

Every attempt is reserved in a restricted ledger bound to V3.2 BEFORE the request is sent; the
reserve is the worst case (1 token per request byte x US$42/billion). Billed cost is
usage.input_tokens x 42 nano-USD (output is free). The first reply's model echo is recorded;
any later reply echoing a different string, or a model outside the accepted list, halts the run.
Restricted outputs stay under data/processed/.../restricted/g63 (untracked).
"""

from __future__ import annotations

import argparse
import contextlib
import hashlib
import json
import os
import pickle
import sqlite3
from pathlib import Path
from typing import Any

from buildarticle.data import jev_adapter
from buildarticle.data.c064.g6 import adapters, ledger
from buildarticle.data.c064.g6.contract import inference_cache_key
from buildarticle.data.c064.g6.evidence import AttributionInput

ROOT = Path(__file__).resolve().parents[1]
PROTOCOL = ROOT / "data/manifests/c064_g6_phase2_protocol_v3_2_execution.json"
RESTRICTED = ROOT / "data/processed/m1_1_c064_g6/restricted/g63"
LEDGER = RESTRICTED / "ledger_v3_2_jev.sqlite3"
SAMPLE_PROTOCOL = "e754b3b41a36e8f2d9fef551dc1d59093dad2d073677b4e8fdb3651da7229f39"
NANO_PER_INPUT_TOKEN = 42
HALT = ledger.HaltCondition(
    max_schema_violation_rate=0.20, max_technical_failure_rate=0.20, min_sample=30
)
EXTRA = """
CREATE TABLE IF NOT EXISTS g63_jev_meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS g63_jev_echo (
    attempt_id INTEGER PRIMARY KEY, echo TEXT, provider_request_id TEXT,
    request_sha256 TEXT NOT NULL
);
"""


def _load_env() -> None:
    if os.environ.get("JEV_API_KEY"):
        return
    for line in (ROOT / ".env").read_text(encoding="utf-8").splitlines():
        if line.startswith("JEV_API_KEY="):
            os.environ["JEV_API_KEY"] = line.split("=", 1)[1].strip().strip('"')


def _protocol() -> dict[str, Any]:
    doc: dict[str, Any] = json.loads(PROTOCOL.read_text(encoding="utf-8"))
    text = json.dumps(doc["protocol"], sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    if hashlib.sha256(text.encode("utf-8")).hexdigest() != doc["fingerprint"]:
        raise SystemExit("protocol file does not match its fingerprint")
    return doc


def _schedule(manifest: dict[str, Any], spec: adapters.ClassifierSpec) -> list[dict[str, Any]]:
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
                    "phase": phase,
                    "order": hashlib.sha256(f"{seed}|order|{key}".encode()).hexdigest(),
                }
            )
    return sorted(rows, key=lambda r: (r["phase"], r["order"]))


def _open() -> tuple[
    sqlite3.Connection, dict[str, Any], list[dict[str, Any]], adapters.ClassifierSpec
]:
    doc = _protocol()
    manifest = json.loads((RESTRICTED / "sample_manifest.json").read_text(encoding="utf-8"))
    if manifest["protocol_fingerprint"] != SAMPLE_PROTOCOL:
        raise SystemExit("sample manifest was not frozen under protocol V3")
    spec = adapters.jev_spec(doc["protocol"]["classifiers"]["jev"]["request_model"])
    schedule = _schedule(manifest, spec)
    db = ledger.open_ledger(LEDGER)
    db.executescript(EXTRA)
    ledger.bind_protocol(db, doc["fingerprint"], {r["cache_key"] for r in schedule})
    return db, doc, schedule, spec


def run(n: int, split: str | None) -> None:
    _load_env()
    db, doc, schedule, spec = _open()
    jev = doc["protocol"]["classifiers"]["jev"]
    accepted = frozenset(jev["accepted_reply_models"])
    salt = jev["option_order_salt"]
    budget = int(
        doc["protocol"]["budget_and_halts"]["authorized_caps_usd"]["jev_typesafe_credits"]
        * 1_000_000_000
    )
    with (RESTRICTED / "requests.pkl").open("rb") as fh:
        requests: dict[str, AttributionInput] = pickle.load(fh)
    plan = ledger.resume_plan(db)
    if plan.pending and any(p.in_flight_attempt_ids for p in plan.pending):
        raise SystemExit("in-flight Jev attempts exist: resolve before sending more")
    for key in plan.awaiting_quarantine:
        ledger.quarantine(db, key)
    open_keys = {p.cache_key for p in plan.pending if p.attempts_remaining > 0}
    todo = [
        r
        for r in schedule
        if r["cache_key"] in open_keys and (split is None or r["split"] == split)
    ][:n]
    first = db.execute("SELECT value FROM g63_jev_meta WHERE key = 'first_echo'").fetchone()
    counts: dict[str, int] = {}
    for r in todo:
        reason = ledger.halt_reason(ledger.totals(db), HALT)
        if reason:
            print(json.dumps({"HALT": reason}))
            break
        payload = json.loads(
            (RESTRICTED / "payloads" / f"{r['payload_fp']}.json").read_text(encoding="utf-8")
        )
        body = adapters.jev_request(payload, salt=salt, model=spec.model)
        attempt = ledger.reserve_attempt(
            db,
            cache_key=r["cache_key"],
            payload_fp=r["payload_fp"],
            provider=spec.provider,
            model=spec.model,
            prompt_version=spec.prompt_version,
            repeat_index=r["repeat_index"],
            billing="metered",
            reserve_nano_usd=len(body) * NANO_PER_INPUT_TOKEN,
            budget_nano_usd=budget,
        )
        db.execute(
            "INSERT INTO g63_jev_echo (attempt_id, request_sha256) VALUES (?, ?)",
            (attempt, hashlib.sha256(body).hexdigest()),
        )
        try:
            reply = jev_adapter.post(body)
        except jev_adapter.ProviderFailure as failure:
            ledger.record_failure(
                db,
                attempt,
                kind="technical_failure",
                error_code=failure.code,
                response_sha256=failure.response_sha256,
            )
            counts["technical:" + failure.code] = counts.get("technical:" + failure.code, 0) + 1
            continue
        try:
            in_tok, out_tok = adapters.jev_usage(reply.body)
            cost: int | None = in_tok * NANO_PER_INPUT_TOKEN
        except adapters.AdapterFailure:
            in_tok, out_tok, cost = 0, 0, None
        echo = None
        with contextlib.suppress(ValueError, AttributeError):
            echo = str(json.loads(reply.body).get("model"))
        db.execute(
            "UPDATE g63_jev_echo SET echo = ?, provider_request_id = ? WHERE attempt_id = ?",
            (echo, reply.request_id, attempt),
        )
        if echo in accepted and first is None:
            db.execute("INSERT INTO g63_jev_meta (key, value) VALUES ('first_echo', ?)", (echo,))
            first = (echo,)
        try:
            if first is not None and echo != first[0]:
                raise adapters.AdapterFailure("model_mismatch", f"{echo} != first {first[0]}")
            adapters.decode_jev(
                reply.body,
                body,
                request=requests[r["payload_fp"]],
                ambiguity_floor=float(jev["ambiguity_floor"]),
                accepted_reply_models=accepted,
            )
        except adapters.AdapterFailure as failure:
            ledger.record_failure(
                db,
                attempt,
                kind="invalid_output",
                error_code=failure.code,
                raw_response=reply.body,
                input_tokens=in_tok or None,
                output_tokens=out_tok,
                cost_nano_usd=cost,
            )
            counts["invalid:" + failure.code] = counts.get("invalid:" + failure.code, 0) + 1
            if failure.code == "model_mismatch":
                print(json.dumps({"HALT": f"model identity: {failure}"}))
                break
            continue
        ledger.record_success(
            db,
            attempt,
            raw_response=reply.body,
            input_tokens=in_tok,
            output_tokens=out_tok,
            cost_nano_usd=cost or 0,
        )
        counts["success"] = counts.get("success", 0) + 1
    totals = ledger.totals(db)
    print(
        json.dumps(
            {
                "sent": len(todo),
                "results": counts,
                "first_echo": first[0] if first else None,
                "spend_usd": totals["accounted_nano_usd"] / 1e9,
                "totals": totals,
            }
        )
    )


def status() -> None:
    db, _, schedule, _ = _open()
    plan = ledger.resume_plan(db)
    done = set(plan.completed)
    progress: dict[str, int] = {}
    for r in schedule:
        tag = f"{r['split']}|rep{r['repeat_index']}"
        progress[tag + "|total"] = progress.get(tag + "|total", 0) + 1
        progress[tag + "|done"] = progress.get(tag + "|done", 0) + int(r["cache_key"] in done)
    echoes = dict(
        db.execute(
            "SELECT coalesce(echo, 'none'), count(*) FROM g63_jev_echo GROUP BY echo"
        ).fetchall()
    )
    totals = ledger.totals(db)
    print(
        json.dumps(
            {
                "totals": totals,
                "spend_usd": totals["accounted_nano_usd"] / 1e9,
                "echoes": echoes,
                "quarantined": len(plan.quarantined),
                "progress": dict(sorted(progress.items())),
            },
            indent=1,
        )
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run")
    r.add_argument("n", type=int)
    r.add_argument("--split", choices=("development", "audit"))
    sub.add_parser("status")
    args = parser.parse_args()
    os.chdir(ROOT)
    if args.cmd == "run":
        run(args.n, args.split)
    else:
        status()


if __name__ == "__main__":
    main()
