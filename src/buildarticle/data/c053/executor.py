"""Budget-guarded, idempotent executor for V4 plus the local spaCy analysis cache.

The paid path is disabled by default (``paid_calls_enabled=False``): a ``Runner`` that was not
explicitly enabled raises before it can reserve budget or call the provider. Enabling requires the
CLI to present the exact frozen-plan fingerprint (see ``commands.run``). Ledger tables are
separate from C0.5.2 (``c053_*``); the C0.5.2 ledger and every V1/V2/V3 cache entry stay untouched.

Every request is keyed by (protocol, stage, item hash, request SHA-256), so replaying an executed
plan performs no API call. Failures and uncertain billing stop the run; nothing is retried.
"""

import hashlib
import json
import sqlite3
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, Literal

from buildarticle.data import jev_adapter as jev
from buildarticle.data.c052 import protocol as p
from buildarticle.data.c052.executor import LABEL_STATUS, BudgetExhausted, RunStopped
from buildarticle.data.c052.taxonomy import Taxonomy
from buildarticle.data.c053 import state as st
from buildarticle.data.identity.canonicalization import canonical_json, sha256
from buildarticle.data.label_cache import Result, claim, enqueue, finish, lookup

LEDGER = """
CREATE TABLE IF NOT EXISTS c053_spacy_analysis (
    analysis_key TEXT PRIMARY KEY,
    item_hash TEXT NOT NULL,
    text_role TEXT NOT NULL,
    language TEXT NOT NULL,
    analysis_status TEXT NOT NULL,
    pipeline_fingerprint TEXT,
    analysis_sha256 TEXT NOT NULL,
    analysis_json TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS c053_scope (
    singleton INTEGER PRIMARY KEY CHECK (singleton=1),
    fingerprint TEXT NOT NULL,
    budget_nano_usd INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS c053_requests (
    request_key TEXT PRIMARY KEY,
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
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS c053_results (
    classification_key TEXT PRIMARY KEY,
    item_hash TEXT NOT NULL,
    protocol TEXT NOT NULL,
    analysis_fingerprint TEXT NOT NULL,
    label_status TEXT NOT NULL,
    tags TEXT NOT NULL,
    reason TEXT,
    decision_json TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
"""


__all__ = [
    "BudgetExhausted",
    "Item",
    "PaidCallsDisabled",
    "RunStopped",
    "Runner",
    "bind_scope",
    "load_analysis",
    "result_row",
    "run_item",
    "setup",
    "store_analysis",
    "totals",
]


class PaidCallsDisabled(RuntimeError):
    """No financial authorization was presented for this run."""


def setup(db: sqlite3.Connection) -> None:
    db.executescript(LEDGER)


def bind_scope(db: sqlite3.Connection, fingerprint: str, budget_nano_usd: int) -> None:
    with db:
        db.execute("BEGIN IMMEDIATE")
        db.execute(
            "INSERT OR IGNORE INTO c053_scope VALUES (1,?,?)", (fingerprint, budget_nano_usd)
        )
        row = db.execute("SELECT fingerprint,budget_nano_usd FROM c053_scope").fetchone()
        if tuple(row) != (fingerprint, budget_nano_usd):
            raise ValueError("database is bound to another C0.5.3 plan or budget")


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
               FROM c053_requests"""
        ).fetchone()
    )


# ------------------------------------------------------------------------------ analysis cache


def store_analysis(db: sqlite3.Connection, analysis: dict[str, Any]) -> bool:
    """Insert once; an existing key is never overwritten. Returns True when newly stored."""
    if "analysis_key" not in analysis:
        return False  # failed analyses (model unavailable) have no stable key; never cached
    with db:
        cur = db.execute(
            "INSERT OR IGNORE INTO c053_spacy_analysis(analysis_key,item_hash,text_role,language,"
            "analysis_status,pipeline_fingerprint,analysis_sha256,analysis_json) "
            "VALUES (?,?,?,?,?,?,?,?)",
            (
                analysis["analysis_key"],
                analysis["item_hash"],
                analysis["text_role"],
                analysis["language"],
                analysis["analysis_status"],
                analysis["pipeline"]["fingerprint"],
                analysis["analysis_sha256"],
                canonical_json(analysis),
            ),
        )
    return cur.rowcount == 1


def load_analysis(db: sqlite3.Connection, key: str) -> dict[str, Any] | None:
    row = db.execute(
        "SELECT analysis_json FROM c053_spacy_analysis WHERE analysis_key=?", (key,)
    ).fetchone()
    return json.loads(row[0]) if row else None


# ---------------------------------------------------------------------------------------- runner

Send = Callable[[bytes], jev.Reply]


class Runner:
    def __init__(
        self,
        db: sqlite3.Connection,
        send: Send,
        budget_nano_usd: int,
        *,
        paid_calls_enabled: bool = False,
        limit: int | None = None,
    ) -> None:
        self.db = db
        self.send = send
        self.budget = budget_nano_usd
        self.enabled = paid_calls_enabled
        self.limit = limit
        self.sent = 0
        self.replayed = 0

    def ask(
        self, *, item_hash: str, protocol: str, stage: str, request: bytes, classification_key: str
    ) -> p.Parsed:
        digest = sha256(request.decode("utf-8"))
        key = sha256(f"{protocol}|{stage}|{item_hash}|{digest}")
        row = self.db.execute("SELECT * FROM c053_requests WHERE request_key=?", (key,)).fetchone()
        if row is not None:
            if row["status"] == "success":
                self.replayed += 1
                return p.parse_response(row["response_json"].encode("utf-8"), request)
            raise RunStopped(f"request {key[:12]} is {row['status']}; reconcile before continuing")
        if not self.enabled:
            raise PaidCallsDisabled("paid_calls_enabled is false: no authorization for C0.5.3")
        if self.limit is not None and self.sent >= self.limit:
            raise RunStopped("request limit reached")
        reserve = p.reserve_nano_usd(request)
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            if totals(self.db)["accounted_nano_usd"] + reserve > self.budget:
                raise BudgetExhausted("pessimistic reservation would exceed the task ceiling")
            self.db.execute(
                "INSERT INTO c053_requests(request_key,classification_key,item_hash,protocol,stage,"
                "request_sha256,request_bytes,reserved_nano_usd,status) VALUES (?,?,?,?,?,?,?,?,"
                "'reserved')",
                (
                    key,
                    classification_key,
                    item_hash,
                    protocol,
                    stage,
                    digest,
                    len(request),
                    reserve,
                ),
            )
        reply: jev.Reply | None = None
        try:
            reply = self.send(request)
            parsed = p.parse_response(reply.body, request)
        except jev.ProviderFailure as error:
            self._fail(key, error.code, error.response_sha256, error.request_id)
            raise RunStopped(error.code) from error
        except ValueError as error:
            sha = hashlib.sha256(reply.body).hexdigest() if reply else None
            self._fail(key, str(error), sha, reply.request_id if reply else None)
            raise RunStopped(str(error)) from error
        self.sent += 1
        over = parsed.input_tokens > p.request_tokens_upper(request)
        with self.db:
            self.db.execute(
                "UPDATE c053_requests SET status='success',billed_nano_usd=?,input_tokens=?,"
                "output_tokens=?,provider_request_id=?,response_sha256=?,response_json=?,"
                "error_code=? WHERE request_key=?",
                (
                    parsed.input_tokens * p.PRICE_NANO_USD_PER_INPUT_TOKEN,
                    parsed.input_tokens,
                    parsed.output_tokens,
                    reply.request_id,
                    hashlib.sha256(reply.body).hexdigest(),
                    reply.body.decode("utf-8"),
                    "reservation_exceeded" if over else None,
                    key,
                ),
            )
        if over:
            raise RunStopped("reservation_exceeded")
        return parsed

    def _fail(self, key: str, code: str, response_sha: str | None, request_id: str | None) -> None:
        with self.db:
            self.db.execute(
                "UPDATE c053_requests SET status='failed',error_code=?,response_sha256=?,"
                "provider_request_id=? WHERE request_key=?",
                (code, response_sha, request_id, key),
            )


# ------------------------------------------------------------------------------------- results


@dataclass(frozen=True)
class Item:
    item_hash: str
    payload: str  # canonical identity payload (its SHA-256 is the item hash)
    state: dict[str, Any]  # V4 state: V3 evidence + linguistic_analysis


def result_row(db: sqlite3.Connection, item_hash: str, fingerprint: str) -> dict[str, Any] | None:
    key = st.versions(fingerprint).key(item_hash)
    row = db.execute("SELECT * FROM c053_results WHERE classification_key=?", (key,)).fetchone()
    if row is None:
        return None
    result = dict(row)
    result["decision"] = json.loads(result.pop("decision_json"))
    result["tags"] = json.loads(result["tags"])
    return result


def _persist(
    db: sqlite3.Connection,
    item: Item,
    fingerprint: str,
    label_status: Literal["classified", "abstained", "needs_review"],
    tags: tuple[str, ...],
    reason: str | None,
    decision: dict[str, Any],
    valid_tags: set[str],
    tokens: int,
) -> None:
    versions = st.versions(fingerprint)
    key = versions.key(item.item_hash)
    with db:
        db.execute(
            "INSERT OR IGNORE INTO c053_results(classification_key,item_hash,protocol,"
            "analysis_fingerprint,label_status,tags,reason,decision_json) VALUES (?,?,?,?,?,?,?,?)",
            (
                key,
                item.item_hash,
                st.PROTOCOL_V4,
                fingerprint,
                label_status,
                canonical_json(list(tags)),
                reason,
                canonical_json(decision),
            ),
        )
    cached = lookup(db, item.payload, item.item_hash, versions)
    if cached is not None and cached["status"] not in {"pending", "running"}:
        return
    enqueue(db, item.payload, item.item_hash, versions)
    if not claim(db, key, sha256(f"worker|{key}")):
        return
    worker = db.execute(
        "SELECT json_extract(details,'$.worker') FROM label_audit_events "
        "WHERE classification_key=? AND status='running'",
        (key,),
    ).fetchone()[0]
    finish(
        db,
        key,
        worker,
        Result(
            label_status,
            "jev",
            f"c053_requests:{key}",
            tags,
            provider_model_id=p.MODEL,
            prompt_schema_version=versions.protocol,
            token_count=tokens,
            estimated_cost=tokens * p.PRICE_NANO_USD_PER_INPUT_TOKEN / 1e9,
            error_code=reason,
        ),
        valid_tags,
    )


def run_item(runner: Runner, item: Item, tax: Taxonomy, fingerprint: str) -> dict[str, Any]:
    """Execute (or replay) the V4 hierarchical protocol for one item and persist the decision."""
    existing = result_row(runner.db, item.item_hash, fingerprint)
    if existing is not None:
        return existing
    key = st.versions(fingerprint).key(item.item_hash)
    language = p.target_language(item.state)
    request = st.domain_request(item.state, tax, item.item_hash)
    first = runner.ask(
        item_hash=item.item_hash,
        protocol=st.PROTOCOL_V4,
        stage="domain",
        request=request,
        classification_key=key,
    )
    tokens = first.input_tokens
    early, affirmed = p.stage1(tax, language, first.answers)
    if early is None:
        second = runner.ask(
            item_hash=item.item_hash,
            protocol=st.PROTOCOL_V4,
            stage="subdomain",
            request=st.subdomain_request(item.state, tax, item.item_hash, affirmed),
            classification_key=key,
        )
        tokens += second.input_tokens
        decision = p.stage2(tax, language, first.answers, second.answers, affirmed)
    else:
        decision = early
    encoded = p.encode(decision)
    encoded["operational"] = {
        "p1_conservative_leaf": p.operational_p1(decision),
        "p2_domain_level": p.operational_p2(decision),
        "p3_domain_dominance": p.operational_p3(decision),
    }
    _persist(
        runner.db,
        item,
        fingerprint,
        LABEL_STATUS[decision.status],
        decision.subdomain_tags,
        decision.reason
        if decision.status != "out_of_taxonomy"
        else f"out_of_taxonomy:{decision.reason}",
        encoded,
        tax.subject_ids,
        tokens,
    )
    return result_row(runner.db, item.item_hash, fingerprint) or {}
