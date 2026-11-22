"""Typed TypeSafe System One HTTP integration for the bounded C0.5 micropilot."""

import hashlib
import http.client
import json
import os
import re
import sqlite3
from collections.abc import Callable, Set
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from buildarticle.data.identity.canonicalization import canonical_json
from buildarticle.data.label_cache import Result, Versions, claim, enqueue, finish, lookup

MODEL = "jev-1.14.0"
TAXONOMY = "pedagogical-c0.5-provisional-v1"
PROTOCOL = "c0.5-jev-noul-v1"
VERSIONS = Versions(TAXONOMY, PROTOCOL)
PRICE_NANO_USD_PER_INPUT_TOKEN = 42
DEFAULT_CONTEXT_BOUND = 65_536
REQUEST_RESERVE = DEFAULT_CONTEXT_BOUND * PRICE_NANO_USD_PER_INPUT_TOKEN
TASK_BUDGET = 1_000_000_000
POSITIVE = 0.7
EVIDENCE = "evidence_sufficient"
STATE_KEYS = (
    "source_language",
    "target_language",
    "exercise_type",
    "prompt_normalized",
    "reference_kind",
    "reference_material_normalized",
    "task_context_normalized",
)
LEDGER = """
CREATE TABLE IF NOT EXISTS c05_scope (
    singleton INTEGER PRIMARY KEY CHECK (singleton=1),
    fingerprint TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS c05_scope_items (
    classification_key TEXT PRIMARY KEY
);
CREATE TABLE IF NOT EXISTS c05_usage (
    classification_key TEXT PRIMARY KEY REFERENCES label_cache,
    reserved_nano_usd INTEGER NOT NULL,
    status TEXT NOT NULL CHECK(status IN ('reserved','success','failed')),
    billed_nano_usd INTEGER,
    input_tokens INTEGER,
    output_tokens INTEGER,
    provider_request_id TEXT,
    response_sha256 TEXT,
    validated_answers TEXT,
    error_code TEXT,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
"""


class Subject(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)
    subject_id: str = Field(pattern=r"^[a-z][a-z0-9_]+$")
    name: str = Field(min_length=1)
    pedagogical_definition: str = Field(min_length=1)
    inclusion_rules: list[str] = Field(min_length=1)
    exclusion_rules: list[str] = Field(min_length=1)
    positive_examples: list[str] = Field(min_length=1)
    negative_examples: list[str] = Field(min_length=1)
    applicable_languages: list[Literal["en", "es", "fr", "pt"]] = Field(min_length=1)
    taxonomy_version: Literal["pedagogical-c0.5-provisional-v1"]


class Taxonomy(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)
    taxonomy_version: Literal["pedagogical-c0.5-provisional-v1"]
    validation_status: Literal["provisional"]
    subjects: list[Subject] = Field(min_length=1, max_length=20)

    @classmethod
    def read(cls, path: Path) -> "Taxonomy":
        catalog = cls.model_validate_json(path.read_bytes())
        ids = catalog.ids
        if len(ids) != len(catalog.subjects) or EVIDENCE in ids:
            raise ValueError("duplicate or reserved subject ID")
        return catalog

    @property
    def ids(self) -> set[str]:
        return {subject.subject_id for subject in self.subjects}


class Noul(BaseModel):
    model_config = ConfigDict(strict=True)
    type: Literal["noul"]
    noul: float = Field(ge=0, le=1, allow_inf_nan=False)


class Usage(BaseModel):
    model_config = ConfigDict(strict=True)
    input_tokens: int = Field(gt=0, le=DEFAULT_CONTEXT_BOUND)
    output_tokens: int = Field(ge=0)


class Response(BaseModel):
    model_config = ConfigDict(strict=True)
    model: Literal["jev-1.14.0"]
    answers: dict[str, Noul]
    usage: Usage


def question(instructions: str, yes: str, no: str) -> dict[str, Any]:
    return {"type": "noul", "instructions": instructions, "criteria": {"true": yes, "false": no}}


def request_body(payload: str, taxonomy: Taxonomy) -> bytes:
    item = json.loads(payload)
    state = {field: item[field] for field in STATE_KEYS}
    if state["exercise_type"] not in {"reverse_tap", "reverse_translate"}:
        raise ValueError("only eligible SLAM translation modalities belong to this pilot")
    if not state["prompt_normalized"] or not state["reference_material_normalized"]:
        raise ValueError("missing linguistic evidence")
    questions = {
        EVIDENCE: question(
            "Does the source prompt and target reference pair provide interpretable evidence of a"
            " teachable feature in the target language?",
            "The paired phrases are interpretable and a target-language feature is discernible.",
            "The paired phrases are incoherent, underspecified, or only generic vocabulary.",
        )
    }
    for subject in taxonomy.subjects:
        if state["target_language"] not in subject.applicable_languages:
            continue
        questions[subject.subject_id] = question(
            f"A tradução observada oferece evidência de que «{subject.name}» é um conceito "
            "pedagógico saliente no idioma-alvo desta tarefa? Considere o par observado.",
            " ".join(
                [
                    subject.pedagogical_definition,
                    *subject.inclusion_rules,
                    *subject.positive_examples,
                ]
            ),
            " ".join([*subject.exclusion_rules, *subject.negative_examples]),
        )
    return canonical_json({"model": MODEL, "state": state, "questions": questions}).encode("utf-8")


class ProviderFailure(Exception):
    def __init__(
        self, code: str, response_sha256: str | None = None, request_id: str | None = None
    ) -> None:
        super().__init__(code)
        self.code = code
        self.response_sha256 = response_sha256
        self.request_id = request_id


@dataclass(frozen=True)
class Reply:
    body: bytes
    request_id: str | None


def post(body: bytes) -> Reply:
    key = os.environ.get("JEV_API_KEY")
    if not key or re.search(r"\s", key):
        raise ValueError("JEV_API_KEY indisponível ou inválida no ambiente")
    client = http.client.HTTPSConnection("api.typesafe.ai", timeout=20)
    try:
        client.request(
            "POST",
            "/v1/systemone",
            body,
            {
                "Authorization": "Bearer " + key,
                "Content-Type": "application/json",
                "Accept": "application/json",
            },
        )
        response = client.getresponse()
        data = response.read(256 * 1024 + 1)
        provider_id = response.getheader("x-typesafe-request-id")
        if provider_id and (
            len(provider_id) > 128
            or not re.fullmatch(r"[A-Za-z0-9_.:-]+", provider_id)
            or key in provider_id
        ):
            provider_id = None
        digest = hashlib.sha256(data).hexdigest()
        if response.status != 200:
            raise ProviderFailure(f"http_{response.status}", digest, provider_id)
        if len(data) > 256 * 1024:
            raise ProviderFailure("oversize_response", digest, provider_id)
        return Reply(data, provider_id)
    except (OSError, http.client.HTTPException):
        raise ProviderFailure("uncertain_billing") from None
    finally:
        client.close()


def decode(reply: Reply, body: bytes) -> Response:
    try:
        parsed = Response.model_validate_json(reply.body)
    except ValidationError:
        raise ProviderFailure(
            "invalid_response", hashlib.sha256(reply.body).hexdigest(), reply.request_id
        ) from None
    if set(parsed.answers) != set(json.loads(body)["questions"]):
        raise ProviderFailure(
            "unexpected_answer_ids", hashlib.sha256(reply.body).hexdigest(), reply.request_id
        )
    return parsed


def tags_from(response: Response) -> tuple[str, ...]:
    if response.answers[EVIDENCE].noul < POSITIVE:
        return ()
    return tuple(
        sorted(
            key
            for key, value in response.answers.items()
            if key != EVIDENCE and value.noul >= POSITIVE
        )
    )


def operational_subject(tags: tuple[str, ...], scores: dict[str, float]) -> str | None:
    return min(tags, key=lambda tag: (-scores[tag], tag)) if tags else None


Scope = Literal["c05", "c051"]
C051_BUDGET = 250_000_000
Decision = tuple[Literal["classified", "abstained", "needs_review"], tuple[str, ...], str | None]


def ledger_sql(sql: str, scope: Scope) -> str:
    if scope not in ("c05", "c051"):
        raise ValueError("unknown ledger")
    return sql.replace("c05_", scope + "_")


def totals(db: sqlite3.Connection, scope: Scope = "c05") -> dict[str, Any]:
    return dict(
        db.execute(
            ledger_sql(
                """
       SELECT count(*) AS reserved_calls,
         count(*) FILTER (WHERE status <> 'reserved') AS attempted_calls,
         count(*) FILTER (WHERE status = 'success') AS successful_calls,
         count(*) FILTER (WHERE status = 'failed') AS failed_calls,
         count(*) FILTER (WHERE billed_nano_usd IS NULL) AS uncertain_calls,
         coalesce(sum(input_tokens),0) AS input_tokens,
         coalesce(sum(output_tokens),0) AS output_tokens,
         coalesce(sum(billed_nano_usd),0) AS metered_nano_usd,
         coalesce(sum(coalesce(billed_nano_usd,reserved_nano_usd)),0) AS accounted_nano_usd
       FROM c05_usage
    """,
                scope,
            )
        ).fetchone()
    )


def bind_scope(
    db: sqlite3.Connection, fingerprint: str, keys: Set[str], scope: Scope = "c05"
) -> None:
    db.executescript(ledger_sql(LEDGER, scope))
    with db:
        db.execute("BEGIN IMMEDIATE")
        db.execute(
            ledger_sql("INSERT OR IGNORE INTO c05_scope VALUES (1,?)", scope), (fingerprint,)
        )
        if (
            db.execute(
                ledger_sql("SELECT fingerprint FROM c05_scope WHERE singleton=1", scope)
            ).fetchone()[0]
            != fingerprint
        ):
            raise ValueError("database is bound to another C0.5 dry run")
        current = {
            row[0]
            for row in db.execute(
                ledger_sql("SELECT classification_key FROM c05_scope_items", scope)
            )
        }
        charged = {
            row[0]
            for row in db.execute(ledger_sql("SELECT classification_key FROM c05_usage", scope))
        }
        if (current and current != keys) or not charged <= keys:
            raise ValueError("classification keys differ from the frozen scope")
        db.executemany(
            ledger_sql("INSERT OR IGNORE INTO c05_scope_items VALUES (?)", scope),
            ((key,) for key in sorted(keys)),
        )


def reserve(
    db: sqlite3.Connection, key: str, budget: int = TASK_BUDGET, *, scope: Scope = "c05"
) -> bool:
    if not 0 <= budget <= (TASK_BUDGET if scope == "c05" else C051_BUDGET):
        raise ValueError("invalid task budget")
    with db:
        db.execute("BEGIN IMMEDIATE")
        if not db.execute(
            ledger_sql("SELECT 1 FROM c05_scope_items WHERE classification_key=?", scope), (key,)
        ).fetchone():
            raise ValueError("item is outside the frozen C0.5 scope")
        if db.execute(
            ledger_sql("SELECT 1 FROM c05_usage WHERE classification_key=?", scope), (key,)
        ).fetchone():
            return False
        if totals(db, scope)["accounted_nano_usd"] + REQUEST_RESERVE > budget:
            raise ValueError("task budget exhausted")
        db.execute(
            ledger_sql(
                "INSERT INTO c05_usage VALUES (?,?,'reserved',NULL,NULL,NULL,NULL,NULL,"
                "NULL,NULL,CURRENT_TIMESTAMP)",
                scope,
            ),
            (key, REQUEST_RESERVE),
        )
        return True


def classify(
    db: sqlite3.Connection,
    item_hash: str,
    payload: str,
    taxonomy: Taxonomy,
    send: Callable[[bytes], Reply] = post,
    *,
    scope: Scope = "c05",
    versions: Versions = VERSIONS,
    build: Callable[[str, Taxonomy], bytes] = request_body,
    decide: Callable[[dict[str, float]], Decision] | None = None,
) -> bool:
    """Persist one attempt. A failed or interrupted reservation is charged conservatively."""
    body = build(payload, taxonomy)
    prior = lookup(db, payload, item_hash, versions)
    if prior is not None and prior["status"] != "pending":
        return False
    key = enqueue(db, payload, item_hash, versions)
    worker = uuid4().hex
    if not reserve(
        db, key, TASK_BUDGET if scope == "c05" else C051_BUDGET, scope=scope
    ) or not claim(db, key, worker):
        return False
    try:
        reply = send(body)
        response = decode(reply, body)
    except ProviderFailure as error:
        with db:
            db.execute(
                ledger_sql(
                    """
                UPDATE c05_usage SET status='failed',error_code=?,response_sha256=?,
                provider_request_id=? WHERE classification_key=?
            """,
                    scope,
                ),
                (error.code, error.response_sha256, error.request_id, key),
            )
            finish(
                db,
                key,
                worker,
                Result(
                    "failed",
                    "jev",
                    f"{scope}_usage:{key}",
                    provider_model_id=MODEL,
                    prompt_schema_version=versions.protocol,
                    request_id=error.request_id,
                    error_code=error.code,
                ),
                taxonomy.ids,
            )
        raise
    scores = {name: value.noul for name, value in response.answers.items()}
    expense = response.usage.input_tokens * PRICE_NANO_USD_PER_INPUT_TOKEN
    status: Literal["classified", "abstained", "needs_review"] = "abstained"
    if decide is None:
        tags = tags_from(response)
        reason = None
        if tags:
            status = "classified"
        else:
            reason = (
                "insufficient_semantic_evidence"
                if scores[EVIDENCE] < POSITIVE
                else "no_clear_subject"
            )
    else:
        status, tags, reason = decide(scores)
    with db:
        db.execute(
            ledger_sql(
                """
            UPDATE c05_usage SET status='success',billed_nano_usd=?,input_tokens=?,
            output_tokens=?,provider_request_id=?,response_sha256=?,validated_answers=?
            WHERE classification_key=?
        """,
                scope,
            ),
            (
                expense,
                response.usage.input_tokens,
                response.usage.output_tokens,
                reply.request_id,
                hashlib.sha256(reply.body).hexdigest(),
                canonical_json(scores),
                key,
            ),
        )
        finish(
            db,
            key,
            worker,
            Result(
                status,
                "jev",
                f"{scope}_usage:{key}",
                tags,
                provider_model_id=response.model,
                prompt_schema_version=versions.protocol,
                request_id=reply.request_id,
                token_count=response.usage.input_tokens,
                estimated_cost=expense / 1e9,
                error_code=reason,
            ),
            taxonomy.ids,
        )
    return True
