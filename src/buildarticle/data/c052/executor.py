"""Budget-guarded, idempotent execution of the C0.5.2 Jev protocols.

Every provider request is keyed by (protocol, stage, item hash, request SHA-256). A request that
already succeeded is replayed from the ledger and never sent again. Interrupted or failed requests
are never retried automatically. The spend guard reserves a pessimistic cost before each send.
"""

import hashlib
import json
import sqlite3
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, Literal
from uuid import uuid4

from buildarticle.data import c051_protocol as v2
from buildarticle.data import jev_adapter as jev
from buildarticle.data.c052 import protocol as p
from buildarticle.data.c052.taxonomy import Taxonomy
from buildarticle.data.identity.canonicalization import canonical_json, sha256
from buildarticle.data.label_cache import Result, Versions, claim, enqueue, finish, lookup

LEDGER = """
CREATE TABLE IF NOT EXISTS c052_scope (
    singleton INTEGER PRIMARY KEY CHECK (singleton=1),
    fingerprint TEXT NOT NULL,
    budget_nano_usd INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS c052_requests (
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
CREATE TABLE IF NOT EXISTS c052_results (
    classification_key TEXT PRIMARY KEY,
    item_hash TEXT NOT NULL,
    protocol TEXT NOT NULL,
    label_status TEXT NOT NULL,
    tags TEXT NOT NULL,
    reason TEXT,
    decision_json TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
"""
Protocol = Literal["v1", "v2", "v3", "flat"]
VERSIONS: dict[str, Versions] = {
    "v1": jev.VERSIONS,
    "v2": v2.V2,
    "v3": p.V3,
    "flat": p.FLAT,
}


LabelStatus = Literal["classified", "abstained", "needs_review"]
LABEL_STATUS: dict[str, LabelStatus] = {
    "classified": "classified",
    "out_of_taxonomy": "abstained",
    "ambiguous_requires_review": "needs_review",
}


class BudgetExhausted(Exception):
    pass


class RunStopped(Exception):
    """A failure, uncertain billing or reservation overrun: the run must stop, never retry."""


@dataclass(frozen=True)
class Item:
    item_hash: str
    payload: str
    dataset: Literal["slam", "staple"]


def setup(db: sqlite3.Connection, fingerprint: str, budget_nano_usd: int) -> None:
    db.executescript(LEDGER)
    with db:
        db.execute("BEGIN IMMEDIATE")
        db.execute(
            "INSERT OR IGNORE INTO c052_scope VALUES (1,?,?)", (fingerprint, budget_nano_usd)
        )
        row = db.execute("SELECT fingerprint,budget_nano_usd FROM c052_scope").fetchone()
        if tuple(row) != (fingerprint, budget_nano_usd):
            raise ValueError("database is bound to another C0.5.2 plan or budget")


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
               FROM c052_requests"""
        ).fetchone()
    )


Send = Callable[[bytes], jev.Reply]


class Runner:
    def __init__(
        self,
        db: sqlite3.Connection,
        send: Send,
        budget_nano_usd: int,
        limit: int | None = None,
    ) -> None:
        self.db = db
        self.send = send
        self.budget = budget_nano_usd
        self.limit = limit
        self.sent = 0
        self.replayed = 0

    def ask(
        self, *, item_hash: str, protocol: str, stage: str, request: bytes, classification_key: str
    ) -> p.Parsed:
        digest = sha256(request.decode("utf-8"))
        key = sha256(f"{protocol}|{stage}|{item_hash}|{digest}")
        row = self.db.execute("SELECT * FROM c052_requests WHERE request_key=?", (key,)).fetchone()
        if row is not None:
            if row["status"] == "success":
                self.replayed += 1
                return p.parse_response(row["response_json"].encode("utf-8"), request)
            raise RunStopped(f"request {key[:12]} is {row['status']}; reconcile before continuing")
        if self.limit is not None and self.sent >= self.limit:
            raise RunStopped("request limit reached")
        reserve = p.reserve_nano_usd(request)
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            if totals(self.db)["accounted_nano_usd"] + reserve > self.budget:
                raise BudgetExhausted("pessimistic reservation would exceed the task ceiling")
            self.db.execute(
                "INSERT INTO c052_requests(request_key,classification_key,item_hash,protocol,stage,"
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
        try:
            reply = self.send(request)
            parsed = p.parse_response(reply.body, request)
        except jev.ProviderFailure as error:
            self._fail(key, error.code, error.response_sha256, error.request_id)
            raise RunStopped(error.code) from error
        except ValueError as error:
            self._fail(key, str(error), hashlib.sha256(reply.body).hexdigest(), reply.request_id)
            raise RunStopped(str(error)) from error
        self.sent += 1
        billed = parsed.input_tokens * p.PRICE_NANO_USD_PER_INPUT_TOKEN
        with self.db:
            self.db.execute(
                "UPDATE c052_requests SET status='success',billed_nano_usd=?,input_tokens=?,"
                "output_tokens=?,provider_request_id=?,response_sha256=?,response_json=?,"
                "error_code=? WHERE request_key=?",
                (
                    billed,
                    parsed.input_tokens,
                    parsed.output_tokens,
                    reply.request_id,
                    hashlib.sha256(reply.body).hexdigest(),
                    reply.body.decode("utf-8"),
                    "reservation_exceeded"
                    if parsed.input_tokens > p.request_tokens_upper(request)
                    else None,
                    key,
                ),
            )
        if parsed.input_tokens > p.request_tokens_upper(request):
            raise RunStopped("reservation_exceeded")
        return parsed

    def _fail(self, key: str, code: str, response_sha: str | None, request_id: str | None) -> None:
        with self.db:
            self.db.execute(
                "UPDATE c052_requests SET status='failed',error_code=?,response_sha256=?,"
                "provider_request_id=? WHERE request_key=?",
                (code, response_sha, request_id, key),
            )


# ------------------------------------------------------------------------------------ results


def result_row(db: sqlite3.Connection, item_hash: str, protocol: str) -> dict[str, Any] | None:
    key = VERSIONS[protocol].key(item_hash)
    row = db.execute("SELECT * FROM c052_results WHERE classification_key=?", (key,)).fetchone()
    if row is None:
        return None
    result = dict(row)
    result["decision"] = json.loads(result.pop("decision_json"))
    result["tags"] = json.loads(result["tags"])
    return result


def persist(
    db: sqlite3.Connection,
    item: Item,
    protocol: str,
    label_status: Literal["classified", "abstained", "needs_review"],
    tags: tuple[str, ...],
    reason: str | None,
    decision: dict[str, Any],
    valid_tags: set[str],
    model: str,
    tokens: int,
) -> None:
    versions = VERSIONS[protocol]
    key = versions.key(item.item_hash)
    with db:
        db.execute(
            "INSERT OR IGNORE INTO c052_results(classification_key,item_hash,protocol,label_status,"
            "tags,reason,decision_json) VALUES (?,?,?,?,?,?,?)",
            (
                key,
                item.item_hash,
                protocol,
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
    if not claim(db, key, uuid4().hex):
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
            f"c052_requests:{key}",
            tags,
            provider_model_id=model,
            prompt_schema_version=versions.protocol,
            token_count=tokens,
            estimated_cost=tokens * p.PRICE_NANO_USD_PER_INPUT_TOKEN / 1e9,
            error_code=reason,
        ),
        valid_tags,
    )


def run_item(
    runner: Runner,
    item: Item,
    protocol: Protocol,
    tax: Taxonomy,
    old_tax: jev.Taxonomy | None = None,
) -> dict[str, Any]:
    """Execute (or replay) one protocol for one item and persist the decision."""
    existing = result_row(runner.db, item.item_hash, protocol)
    if existing is not None:
        return existing
    versions = VERSIONS[protocol]
    key = versions.key(item.item_hash)
    tokens = 0
    model = p.MODEL
    if protocol in ("v1", "v2"):
        if old_tax is None:
            raise ValueError("V1/V2 require the frozen flat taxonomy")
        body = (jev.request_body if protocol == "v1" else v2.request_body)(item.payload, old_tax)
        parsed = runner.ask(
            item_hash=item.item_hash,
            protocol=versions.protocol,
            stage="noul",
            request=body,
            classification_key=key,
        )
        tokens = parsed.input_tokens
        scores = {k: float(v) for k, v in parsed.answers.items()}
        if protocol == "v1":
            tags = jev.tags_from(_noul_response(scores))
            status: Literal["classified", "abstained", "needs_review"] = (
                "classified" if tags else "abstained"
            )
            reason = (
                None
                if tags
                else (
                    "insufficient_semantic_evidence"
                    if scores[jev.EVIDENCE] < jev.POSITIVE
                    else "no_clear_subject"
                )
            )
            subject = jev.operational_subject(tags, scores) if tags else None
        else:
            status, tags, reason = v2.decision(scores)
            subject = v2.operational(tags, scores) if status == "classified" else None
        decision = {
            "status": status,
            "reason": reason,
            "tags": list(tags),
            "scores": scores,
            "offline_training_subject": subject,
        }
        persist(
            runner.db,
            item,
            protocol,
            status,
            tuple(tags),
            reason,
            decision,
            old_tax.ids,
            model,
            tokens,
        )
        return result_row(runner.db, item.item_hash, protocol) or {}
    state = p.evidence_state(item.payload, item.dataset)
    language = p.target_language(state)
    if protocol == "flat":
        request = p.flat_request(state, tax, item.item_hash)
        parsed = runner.ask(
            item_hash=item.item_hash,
            protocol=versions.protocol,
            stage="flat",
            request=request,
            classification_key=key,
        )
        tokens = parsed.input_tokens
        decision_obj = p.flat(tax, language, parsed.answers)
    else:
        request = p.domain_request(state, tax, item.item_hash)
        parsed = runner.ask(
            item_hash=item.item_hash,
            protocol=versions.protocol,
            stage="domain",
            request=request,
            classification_key=key,
        )
        tokens = parsed.input_tokens
        early, affirmed = p.stage1(tax, language, parsed.answers)
        if early is None:
            second = p.subdomain_request(state, tax, item.item_hash, affirmed)
            parsed2 = runner.ask(
                item_hash=item.item_hash,
                protocol=versions.protocol,
                stage="subdomain",
                request=second,
                classification_key=key,
            )
            tokens += parsed2.input_tokens
            decision_obj = p.stage2(tax, language, parsed.answers, parsed2.answers, affirmed)
        else:
            decision_obj = early
    label_status = LABEL_STATUS[decision_obj.status]
    encoded = p.encode(decision_obj)
    encoded["operational"] = {
        "p1_conservative_leaf": p.operational_p1(decision_obj),
        "p2_domain_level": p.operational_p2(decision_obj),
    }
    persist(
        runner.db,
        item,
        protocol,
        label_status,
        decision_obj.subdomain_tags,
        decision_obj.reason
        if decision_obj.status != "out_of_taxonomy"
        else f"out_of_taxonomy:{decision_obj.reason}",
        encoded,
        tax.subject_ids,
        model,
        tokens,
    )
    return result_row(runner.db, item.item_hash, protocol) or {}


def _noul_response(scores: dict[str, float]) -> jev.Response:
    return jev.Response.model_construct(
        model="jev-1.14.0",
        answers={k: jev.Noul(type="noul", noul=v) for k, v in scores.items()},
        usage=jev.Usage(input_tokens=1, output_tokens=0),
    )
