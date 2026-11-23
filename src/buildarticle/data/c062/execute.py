"""Authorized, budget-guarded execution of the frozen C0.6.1 Plan B (Jev V3 census).

Financial scope (explicit researcher authorization, C0.6.2 prompt section 0):
* only the C0.6.1 census plan with the fingerprint below, USD 0.15 hard ceiling;
* the plan is re-derived from the frozen artefacts and must reproduce the fingerprint byte-for-byte;
* a dedicated ledger (``c062_*`` tables in its own SQLite file) so that the C0.5.2/C0.5.3
  ledgers and every earlier cache stay untouched; the earlier ``authorized=false`` planning
  record is preserved and a new execution-authorization record is written beside it;
* every request is keyed by (protocol, stage, item hash, request SHA-256): a request that already
  succeeded is replayed from the ledger and never re-sent; failures and uncertain billing stop the
  run and are never retried; the pessimistic cost of each next item is reserved before sending.
"""

import contextlib
import hashlib
import json
import sqlite3
import subprocess
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from buildarticle.data import jev_adapter as jev
from buildarticle.data.c052 import commands as c052cmd
from buildarticle.data.c052 import executor as ex52
from buildarticle.data.c052 import plan as c052plan
from buildarticle.data.c052 import protocol as p
from buildarticle.data.c052.taxonomy import Taxonomy
from buildarticle.data.c06 import queue as q
from buildarticle.data.c06.cli import IDENTITY, OUT, ROOT
from buildarticle.data.c061 import budget, jevcache, units
from buildarticle.data.c061 import evaluate as ev
from buildarticle.data.identity.canonicalization import canonical_json, sha256

OUT62 = OUT.parent / "m1_1_c062"
LEDGER_DB = OUT62 / "c062-ledger.sqlite3"
AUTHORIZED_FINGERPRINT = "2b06c1359744196b7545338f7280045cb3f989b8c6ba8dfb81eec6fa2b847307"
AUTHORIZED_LIMIT_NANO_USD = 150_000_000  # USD 0.15, never exceeded
AUTHORIZED_MAX_REQUESTS = 392
AUTHORIZED_NEW_ITEMS = 196
AUTHORIZED_CACHED_ITEMS = 4
EXPECTED_PRICE_NANO_USD = 42  # USD 42 per billion input tokens (docs.typesafe.ai/go/models.md)
PLAN_KIND = "census_of_200_production_keys"
RESERVATION_RULE = (
    "before each item: accounted spend (billed, else reserved) + the plan's worst-case reservation "
    "for that item must not exceed the ceiling; before each request: the same check with the "
    "request's pessimistic reservation min(65536, ceil(0.4*bytes)+300) input tokens * 42 nano-USD"
)

LEDGER = """
CREATE TABLE IF NOT EXISTS c062_scope (
    singleton INTEGER PRIMARY KEY CHECK (singleton=1),
    fingerprint TEXT NOT NULL,
    budget_nano_usd INTEGER NOT NULL,
    authorization_json TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS c062_requests (
    request_key TEXT PRIMARY KEY,
    plan_order INTEGER,
    content_key TEXT,
    classification_key TEXT NOT NULL,
    item_hash TEXT NOT NULL,
    protocol TEXT NOT NULL,
    stage TEXT NOT NULL,
    request_sha256 TEXT NOT NULL,
    request_bytes INTEGER NOT NULL,
    reserved_nano_usd INTEGER NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('reserved','success','failed')),
    billed_nano_usd INTEGER,
    input_tokens INTEGER,
    output_tokens INTEGER,
    provider_request_id TEXT,
    response_sha256 TEXT,
    response_json TEXT,
    error_code TEXT,
    sent_at_utc TEXT,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS c062_results (
    classification_key TEXT PRIMARY KEY,
    item_hash TEXT NOT NULL,
    content_key TEXT,
    protocol TEXT NOT NULL,
    label_status TEXT NOT NULL,
    tags TEXT NOT NULL,
    reason TEXT,
    decision_json TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
"""


class PreflightError(RuntimeError):
    """A material financial or experimental invariant changed: no paid call may be made."""


# ---------------------------------------------------------------------------- plan re-derivation


def git_state() -> dict[str, Any]:
    def run(*a: str) -> str:
        return subprocess.run(
            ["git", *a], cwd=ROOT, capture_output=True, text=True, check=False
        ).stdout.strip()

    return {
        "head": run("rev-parse", "HEAD"),
        "short": run("rev-parse", "--short", "HEAD"),
        "tracked_changes": run("status", "--porcelain", "--untracked-files=no"),
        "untracked": run("status", "--porcelain").count("??"),
    }


def load_frozen_inputs() -> dict[str, Any]:
    """Read-only reconstruction of every input of the C0.6.1 plan builder."""
    qdb = q.open_readonly(OUT / "c06-queue.sqlite3")
    v3, v3info = jevcache.load_v3(IDENTITY)
    prod = units.production_units(qdb)
    pil = units.pilot_units(qdb)
    dec = ev.routed(prod)
    return {"qdb": qdb, "v3": v3, "v3info": v3info, "prod": prod, "pilot": pil, "decisions": dec}


def rebuild_plan(inputs: dict[str, Any]) -> dict[str, Any]:
    return budget.build(
        IDENTITY,
        ROOT / "data",
        inputs["prod"],
        inputs["decisions"],
        inputs["v3"],
        census=True,
        hard_limit_nano_usd=AUTHORIZED_LIMIT_NANO_USD,
        observed=budget.observed_costs(IDENTITY),
    )


def stored_plan() -> dict[str, Any]:
    doc = json.loads((ROOT / "data/processed/m1_1_c061/budget_plan.json").read_text("utf-8"))
    return dict(doc["plans"][PLAN_KIND])


def _check(cond: bool, message: str, failures: list[str]) -> None:
    if not cond:
        failures.append(message)


def preflight(inputs: dict[str, Any] | None = None) -> tuple[dict[str, Any], dict[str, Any]]:
    """Verify every invariant of the authorization. Raises PreflightError on any failure."""
    inputs = inputs or load_frozen_inputs()
    failures: list[str] = []
    stored = stored_plan()
    plan = rebuild_plan(inputs)
    tax, _cross, _old = c052cmd.load_catalogues(ROOT / "data")
    prod = {u["content_key"]: u for u in inputs["prod"]}
    v3 = inputs["v3"]
    ident = sqlite3.connect(f"file:{IDENTITY.as_posix()}?mode=ro", uri=True)
    # --- fingerprint and plan identity
    _check(
        stored["plan_fingerprint"] == AUTHORIZED_FINGERPRINT, "stored fingerprint differs", failures
    )
    _check(
        plan["plan_fingerprint"] == AUTHORIZED_FINGERPRINT, "rebuilt fingerprint differs", failures
    )
    _check(plan["items"] == stored["items"], "rebuilt item list differs from stored plan", failures)
    _check(plan["model"] == jev.MODEL == "jev-1.14.0", "model changed", failures)
    _check(plan["protocol"] == p.PROTOCOL_V3, "protocol changed", failures)
    _check(plan["taxonomy_version"] == tax.taxonomy_version, "taxonomy version changed", failures)
    _check(plan["hard_usd_limit"] == 0.15, "plan ceiling is not USD 0.15", failures)
    _check(
        plan["maximum_requests"] == AUTHORIZED_MAX_REQUESTS, "maximum requests changed", failures
    )
    _check(plan["selected_items"] == AUTHORIZED_NEW_ITEMS, "new item count changed", failures)
    _check(plan["cache_skipped_items"] == AUTHORIZED_CACHED_ITEMS, "cache hits changed", failures)
    _check(plan["stopped_at_item"] is None, "plan itself stops on budget", failures)
    _check(
        plan["price_nano_usd_per_input_token"]
        == EXPECTED_PRICE_NANO_USD
        == p.PRICE_NANO_USD_PER_INPUT_TOKEN,
        "price per input token changed",
        failures,
    )
    _check(plan["pessimistic_usd_cost"] <= 0.15, "pessimistic cost exceeds ceiling", failures)
    # --- population
    keys = [i["content_key"] for i in plan["items"]]
    _check(
        len(prod) == 200 and len(set(prod)) == 200,
        "production population is not 200 keys",
        failures,
    )
    _check(len(set(keys)) == len(keys) == AUTHORIZED_NEW_ITEMS, "duplicate plan keys", failures)
    cached_keys = [k for k, u in prod.items() if any(h in v3 for h in u["hashes"])]
    _check(len(cached_keys) == AUTHORIZED_CACHED_ITEMS, "valid V3 cache hits != 4", failures)
    _check(
        set(keys) | set(cached_keys) == set(prod) and not set(keys) & set(cached_keys),
        "plan + cache does not partition the 200 keys",
        failures,
    )
    # --- exact requests, evidence payloads, leakage guard
    leak_terms = ("haiku", "pass1", "pass2", "classification_status", "all_tags", "evidence_text")
    n_requests = 0
    for item in plan["items"]:
        u = prod[item["content_key"]]
        h = item["canonical_item_hash"]
        _check(
            h == sorted(u["hashes"])[0], f"{h[:10]} is not the smallest hash of its key", failures
        )
        row = ident.execute(
            "SELECT payload FROM canonical_items WHERE item_hash=?", (h,)
        ).fetchone()
        _check(row is not None and sha256(row[0]) == h, f"payload hash mismatch {h[:10]}", failures)
        if row is None:
            continue
        state = p.evidence_state(row[0], u["dataset"])
        _check(
            set(state) == {"task", "prompt", "target_reference"}, "state has extra fields", failures
        )
        wire = p.domain_request(state, tax, h)
        body = json.loads(wire)
        _check(set(body) == {"model", "state", "questions"}, "request has extra fields", failures)
        text = wire.decode("utf-8").lower()
        _check(
            not any(t in text for t in leak_terms), f"possible Haiku leakage in {h[:10]}", failures
        )
        planned = {r["stage"]: r for r in item["requests"]}
        _check(
            sha256(wire.decode("utf-8")) == planned["domain"]["request_sha256"],
            f"domain request sha mismatch {h[:10]}",
            failures,
        )
        stage2 = c052plan.stage2_worst(tax, state, h)
        _check(
            sha256(stage2.decode("utf-8")) == planned["subdomain"]["request_sha256"],
            f"stage-2 worst-case sha mismatch {h[:10]}",
            failures,
        )
        n_requests += 2
    _check(n_requests == AUTHORIZED_MAX_REQUESTS, "request population != 392 worst-case", failures)
    # --- prior ledgers and the new one
    prior = {
        table: dict(
            zip(
                ("requests", "nano_usd"),
                ident.execute(
                    f"SELECT count(*), coalesce(sum(billed_nano_usd),0) FROM {table} "
                    "WHERE status='success'"
                ).fetchone(),
                strict=True,
            )
        )
        for table in ("c052_requests", "c053_requests")
    }
    new_ledger = {"requests_total": 0, "accounted_nano_usd": 0}
    if LEDGER_DB.exists():
        with sqlite3.connect(f"file:{LEDGER_DB.as_posix()}?mode=ro", uri=True) as ldb:
            ldb.row_factory = sqlite3.Row
            with contextlib.suppress(sqlite3.OperationalError):
                new_ledger = totals(ldb)
    _check(
        new_ledger["accounted_nano_usd"] <= AUTHORIZED_LIMIT_NANO_USD,
        "ledger already over ceiling",
        failures,
    )
    if failures:
        raise PreflightError("; ".join(failures))
    return {
        "status": "pass",
        "plan_fingerprint": plan["plan_fingerprint"],
        "rebuilt_equals_stored": plan["items"] == stored["items"],
        "items_new": len(plan["items"]),
        "items_cached": len(cached_keys),
        "cached_content_keys": sorted(cached_keys),
        "worst_case_requests": n_requests,
        "pessimistic_usd": plan["pessimistic_usd_cost"],
        "expected_usd": plan["expected_usd_cost"],
        "ceiling_usd": 0.15,
        "price_nano_usd_per_input_token": p.PRICE_NANO_USD_PER_INPUT_TOKEN,
        "prior_ledgers": prior,
        "c062_ledger_before": new_ledger,
        "v3_cache": inputs["v3info"],
        "leakage_check": "state restricted to {task,prompt,target_reference}; no Haiku/pass/tag "
        "term present in any of the 196 domain requests",
        "git": git_state(),
    }, plan


# ------------------------------------------------------------------------- ledger / runner


def connect_ledger(path: Path = LEDGER_DB) -> sqlite3.Connection:
    path.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(path, timeout=60, isolation_level=None)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA journal_mode=WAL")
    db.executescript(LEDGER)
    return db


def authorization_record(plan: dict[str, Any], pre: dict[str, Any]) -> dict[str, Any]:
    return {
        "record_version": "c062-execution-authorization-v1",
        "source": "researcher's explicit instruction in the C0.6.2 prompt, section 0 ('Explicit "
        "financial authorization'); the C0.6.1 planning artefact keeps authorized=false and is "
        "preserved unchanged",
        "approved_plan_fingerprint": AUTHORIZED_FINGERPRINT,
        "plan_kind": PLAN_KIND,
        "hard_ceiling_usd": AUTHORIZED_LIMIT_NANO_USD / 1e9,
        "maximum_new_requests": AUTHORIZED_MAX_REQUESTS,
        "new_items": AUTHORIZED_NEW_ITEMS,
        "valid_cache_hits": AUTHORIZED_CACHED_ITEMS,
        "model": jev.MODEL,
        "protocol": p.PROTOCOL_V3,
        "taxonomy_version": plan["taxonomy_version"],
        "price_nano_usd_per_input_token": p.PRICE_NANO_USD_PER_INPUT_TOKEN,
        "reservation_rule": RESERVATION_RULE,
        "not_transferred": "no earlier authorization and no remaining Jev balance is assumed",
        "other_paid_services": "none",
        "preflight_status": pre["status"],
        "git_head_at_authorization": pre["git"]["head"],
        "recorded_at_utc": datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
    }


def bind_scope(db: sqlite3.Connection, record: dict[str, Any]) -> None:
    db.execute("BEGIN IMMEDIATE")
    try:
        db.execute(
            "INSERT OR IGNORE INTO c062_scope VALUES (1,?,?,?)",
            (AUTHORIZED_FINGERPRINT, AUTHORIZED_LIMIT_NANO_USD, json.dumps(record, sort_keys=True)),
        )
        row = db.execute("SELECT fingerprint,budget_nano_usd FROM c062_scope").fetchone()
        if tuple(row) != (AUTHORIZED_FINGERPRINT, AUTHORIZED_LIMIT_NANO_USD):
            raise ValueError("ledger is bound to another plan or budget")
        db.execute("COMMIT")
    except BaseException:
        db.execute("ROLLBACK")
        raise


def totals(db: sqlite3.Connection) -> dict[str, Any]:
    return dict(
        db.execute(
            """SELECT count(*) AS requests_total,
                      count(*) FILTER (WHERE status='success') AS successful_requests,
                      count(*) FILTER (WHERE status='failed') AS failed_requests,
                      count(*) FILTER (WHERE status='reserved') AS uncertain_requests,
                      coalesce(sum(input_tokens),0) AS input_tokens,
                      coalesce(sum(output_tokens),0) AS output_tokens,
                      coalesce(sum(billed_nano_usd),0) AS metered_nano_usd,
                      coalesce(sum(coalesce(billed_nano_usd, reserved_nano_usd)),0)
                          AS accounted_nano_usd
               FROM c062_requests"""
        ).fetchone()
    )


Send = Callable[[bytes], jev.Reply]


class Runner:
    def __init__(
        self,
        db: sqlite3.Connection,
        send: Send,
        budget_nano_usd: int = AUTHORIZED_LIMIT_NANO_USD,
        limit: int | None = AUTHORIZED_MAX_REQUESTS,
    ) -> None:
        if budget_nano_usd > AUTHORIZED_LIMIT_NANO_USD:
            raise ValueError("budget above the authorized ceiling")
        self.db, self.send, self.budget, self.limit = db, send, budget_nano_usd, limit
        self.sent = 0
        self.replayed = 0
        self.context: tuple[int, str] = (0, "")

    def ask(
        self, *, item_hash: str, protocol: str, stage: str, request: bytes, classification_key: str
    ) -> p.Parsed:
        digest = sha256(request.decode("utf-8"))
        key = sha256(f"{protocol}|{stage}|{item_hash}|{digest}")
        row = self.db.execute("SELECT * FROM c062_requests WHERE request_key=?", (key,)).fetchone()
        if row is not None:
            if row["status"] == "success":
                self.replayed += 1
                return p.parse_response(row["response_json"].encode("utf-8"), request)
            raise ex52.RunStopped(f"request {key[:12]} is {row['status']}; reconcile first")
        if self.limit is not None and self.sent >= self.limit:
            raise ex52.RunStopped("request limit reached")
        reserve = p.reserve_nano_usd(request)
        self.db.execute("BEGIN IMMEDIATE")
        try:
            if totals(self.db)["accounted_nano_usd"] + reserve > self.budget:
                raise ex52.BudgetExhausted("pessimistic reservation would exceed the ceiling")
            self.db.execute(
                "INSERT INTO c062_requests(request_key,plan_order,content_key,classification_key,"
                "item_hash,protocol,stage,request_sha256,request_bytes,reserved_nano_usd,status)"
                " VALUES (?,?,?,?,?,?,?,?,?,?,'reserved')",
                (
                    key,
                    self.context[0],
                    self.context[1],
                    classification_key,
                    item_hash,
                    protocol,
                    stage,
                    digest,
                    len(request),
                    reserve,
                ),
            )
            self.db.execute("COMMIT")
        except BaseException:
            self.db.execute("ROLLBACK")
            raise
        reply: jev.Reply | None = None
        sent_at = datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
        try:
            reply = self.send(request)
            parsed = p.parse_response(reply.body, request)
        except jev.ProviderFailure as error:
            self._fail(key, error.code, error.response_sha256, error.request_id, sent_at)
            raise ex52.RunStopped(error.code) from error
        except ValueError as error:
            sha = hashlib.sha256(reply.body).hexdigest() if reply else None
            self._fail(key, str(error), sha, reply.request_id if reply else None, sent_at)
            raise ex52.RunStopped(str(error)) from error
        self.sent += 1
        over = parsed.input_tokens > p.request_tokens_upper(request)
        self.db.execute(
            "UPDATE c062_requests SET status='success',billed_nano_usd=?,input_tokens=?,"
            "output_tokens=?,provider_request_id=?,response_sha256=?,response_json=?,error_code=?,"
            "sent_at_utc=? WHERE request_key=?",
            (
                parsed.input_tokens * p.PRICE_NANO_USD_PER_INPUT_TOKEN,
                parsed.input_tokens,
                parsed.output_tokens,
                reply.request_id,
                hashlib.sha256(reply.body).hexdigest(),
                reply.body.decode("utf-8"),
                "reservation_exceeded" if over else None,
                sent_at,
                key,
            ),
        )
        if over:
            raise ex52.RunStopped("reservation_exceeded")
        return parsed

    def _fail(self, key: str, code: str, sha: str | None, rid: str | None, sent_at: str) -> None:
        self.db.execute(
            "UPDATE c062_requests SET status='failed',error_code=?,response_sha256=?,"
            "provider_request_id=?,sent_at_utc=? WHERE request_key=?",
            (code, sha, rid, sent_at, key),
        )


@dataclass(frozen=True)
class Item:
    order: int
    content_key: str
    item_hash: str
    payload: str
    dataset: str
    worst_case_nano_usd: int


def run_item(runner: Runner, item: Item, tax: Taxonomy) -> dict[str, Any]:
    """Execute (or replay) the frozen V3 protocol for one item; persist the decision."""
    key = p.V3.key(item.item_hash)
    existing = runner.db.execute(
        "SELECT * FROM c062_results WHERE classification_key=?", (key,)
    ).fetchone()
    if existing is not None:
        return dict(existing)
    runner.context = (item.order, item.content_key)
    state = p.evidence_state(item.payload, item.dataset)  # type: ignore[arg-type]
    language = p.target_language(state)
    first = runner.ask(
        item_hash=item.item_hash,
        protocol=p.PROTOCOL_V3,
        stage="domain",
        request=p.domain_request(state, tax, item.item_hash),
        classification_key=key,
    )
    early, affirmed = p.stage1(tax, language, first.answers)
    if early is None:
        second = runner.ask(
            item_hash=item.item_hash,
            protocol=p.PROTOCOL_V3,
            stage="subdomain",
            request=p.subdomain_request(state, tax, item.item_hash, affirmed),
            classification_key=key,
        )
        decision = p.stage2(tax, language, first.answers, second.answers, affirmed)
    else:
        decision = early
    encoded = p.encode(decision)
    encoded["operational"] = {
        "p1_conservative_leaf": p.operational_p1(decision),
        "p2_domain_level": p.operational_p2(decision),
    }
    reason = (
        decision.reason
        if decision.status != "out_of_taxonomy"
        else f"out_of_taxonomy:{decision.reason}"
    )
    runner.db.execute(
        "INSERT OR IGNORE INTO c062_results(classification_key,item_hash,content_key,protocol,"
        "label_status,tags,reason,decision_json) VALUES (?,?,?,?,?,?,?,?)",
        (
            key,
            item.item_hash,
            item.content_key,
            p.PROTOCOL_V3,
            ex52.LABEL_STATUS[decision.status],
            canonical_json(list(decision.subdomain_tags)),
            reason,
            canonical_json(encoded),
        ),
    )
    return {"classification_key": key, "label_status": ex52.LABEL_STATUS[decision.status]}


def run_census(
    plan: dict[str, Any],
    pre: dict[str, Any],
    *,
    send: Send = jev.post,
    ledger: Path = LEDGER_DB,
    pause: float = 0.2,
) -> dict[str, Any]:
    """Run the plan in its frozen order; stop (never retry) on any anomaly or budget exhaustion."""
    tax, _c, _o = c052cmd.load_catalogues(ROOT / "data")
    ident = sqlite3.connect(f"file:{IDENTITY.as_posix()}?mode=ro", uri=True)
    inputs_prod = {u["content_key"]: u for u in load_frozen_inputs()["prod"]}
    db = connect_ledger(ledger)
    record = authorization_record(plan, pre)
    bind_scope(db, record)
    before = totals(db)
    if before["failed_requests"] or before["uncertain_requests"]:
        raise PreflightError("reconcile failed or uncertain requests before continuing")
    runner = Runner(db, send)
    stopped: dict[str, Any] | None = None
    completed = 0
    try:
        for entry in plan["items"]:
            row = ident.execute(
                "SELECT payload FROM canonical_items WHERE item_hash=?",
                (entry["canonical_item_hash"],),
            ).fetchone()
            item = Item(
                entry["order"],
                entry["content_key"],
                entry["canonical_item_hash"],
                row[0],
                inputs_prod[entry["content_key"]]["dataset"],
                entry["worst_case_nano_usd"],
            )
            done = db.execute(
                "SELECT 1 FROM c062_results WHERE classification_key=?", (p.V3.key(item.item_hash),)
            ).fetchone()
            if done is None and (
                totals(db)["accounted_nano_usd"] + item.worst_case_nano_usd
                > AUTHORIZED_LIMIT_NANO_USD
            ):
                raise ex52.BudgetExhausted(f"item {item.order} reservation would exceed USD 0.15")
            run_item(runner, item, tax)
            completed += 1
            if runner.sent and pause:
                time.sleep(pause)
    except (ex52.RunStopped, ex52.BudgetExhausted) as error:
        stopped = {"reason": str(error), "after_completed_items": completed}
    usage = totals(db)
    summary = {
        "stopped": stopped,
        "completed_items": completed,
        "requests_sent_this_run": runner.sent,
        "requests_replayed": runner.replayed,
        "usage": usage,
        "billed_usd": usage["metered_nano_usd"] / 1e9,
        "authorization": record,
    }
    OUT62.mkdir(parents=True, exist_ok=True)
    (OUT62 / "run-summary.json").write_text(
        json.dumps(summary, indent=1, sort_keys=True) + "\n", encoding="utf-8"
    )
    return summary
