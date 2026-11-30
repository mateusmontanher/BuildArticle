"""W4 - Jev (TypeSafe System One) as an independent predictor of the longitudinal pilot.

Design (all question wording, thresholds and provider facts live in this module):

* **State.** ``{"history": <serialize_history(snapshot)>, "subject_glossary": {...}}``. The
  history is embedded as a JSON object; because the request is serialised with
  ``contracts.canonical_json`` the exact bytes of ``serialize_history(snapshot)`` appear verbatim
  inside the request body (information parity with Qwen, asserted in the tests). Nothing else
  enters the request: no exercise texts, responses, P features or probabilities, Qwen outputs,
  simulator private state, schedules or future outcomes.
* **Questions.** One ``noul`` per eligible subject, phrased so that ``true`` means *the student
  makes an error* on the next exercise targeting that subject. Higher Noul = higher error belief =
  higher risk; ranking uses ``contracts.order_by_risk`` (ties by ascending subject id).
* **Batching.** System One evaluates every question of a request independently over the same state
  ("Every answer is independent. One question's answer is not hidden context for another",
  docs.typesafe.ai/go/primitives, read 2026-11-30); a single request with N questions is therefore
  the documented equivalent of N single-question requests and costs the state once. The
  ``PER_SUBJECT`` mode exists for an empirical equivalence check.
* **Score semantics.** Default ``ORDINAL`` (raw Noul kept in ``raw_scores``, never transformed).
  Noul is documented as "the probability that the answer is yes", but there is no evidence that it
  is calibrated for *forecasting* a future error from an event log, and the vendor documents that
  Jev "does not count reliably" and "is not a calculator" - exactly what frequency-based
  forecasting from a raw history requires. ``PROBABILITY`` is a coordinator/researcher decision.
* **Spend safety.** Every request is preceded by ``BudgetLedger.reserve`` with a worst-case cost
  from the request size and followed by ``settle``; failures with unknown billing keep the full
  reservation. A paid transport refuses to run without an explicit authorization reference.
  Provider failures never raise: they become explicit ``PredictionRecord`` statuses.
"""

from __future__ import annotations

import hashlib
import http.client
import json
import math
import os
import re
import time
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import asdict, dataclass, field, replace
from functools import lru_cache
from pathlib import Path
from typing import Any, Literal, Protocol
from uuid import uuid4

from buildarticle.longitudinal.contracts import (
    CONTRACT_VERSION,
    BudgetExceeded,
    BudgetLedger,
    HistoricalEvent,
    HistorySnapshot,
    OutcomeStatus,
    PredictionRecord,
    PredictionStatus,
    ScoreSemantics,
    UsageRecord,
    canonical_json,
    event_id,
    fingerprint,
    lesson_id,
    lesson_start_seconds,
    order_by_risk,
    serialize_history,
    serialize_history_calendar_v2,
    trajectory_id,
)

ADAPTER_VERSION = "lp-jev-adapter-v1"
QUESTION_VERSION = "lp-jev-next-error-noul-v2"
GLOSSARY_VERSION = "lp-subject-glossary-v1"

# ---------------------------------------------------------------------------------------------
# Provider facts (see the W4 report for evidence sources and verification status)
# ---------------------------------------------------------------------------------------------

ENDPOINT_HOST = "api.typesafe.ai"
ENDPOINT_PATH = "/v1/systemone"
PINNED_MODEL = "jev-1.14.0"
"""Versioned id; docs (2026-11-30): versioned ids are accepted even if GET /v1/models lists only
the aliases ``jev-latest``/``jev-preview`` (both currently -> jev-1.14.0)."""
PRICE_NANO_USD_PER_INPUT_TOKEN = 42
"""US$42 per billion input tokens; output tokens free (docs.typesafe.ai/go/models)."""
CONTEXT_TOKENS_PER_REQUEST = 65_536
"""Documented as "64k" per request (state + all questions)."""
CONTEXT_TOKENS_PER_QUESTION = 32_768
"""Documented as "32k" per question (state + one question)."""
EXPECTED_TOKENS_PER_BYTE = 0.25
"""Observed on earlier Jev requests (C0.5.2 notes; G6.6: 4,180 tok / 16.0 KB, 5,195 / 19.8 KB)."""
MAX_RESPONSE_BYTES = 256 * 1024

QUESTION_PREFIX = "error_next__"

# ---------------------------------------------------------------------------------------------
# Subject glossary (shared with W5/Qwen)
# ---------------------------------------------------------------------------------------------

_REPO_ROOT = Path(__file__).resolve().parents[4]
TAXONOMY_PATH = _REPO_ROOT / "data" / "taxonomy" / "c064-shared-es-en-v2.1" / "shared_taxonomy.json"
TAXONOMY_VERSION = "c064-shared-es-en-v2.1"
TAXONOMY_SHA256 = "0f33b8ecf8e385d322f4f469fcb976bbadc72d6e71467b211e93b5b61b195081"


@lru_cache(maxsize=4)
def _taxonomy_entries(path: str) -> Mapping[str, str]:
    raw = Path(path).read_bytes()
    digest = hashlib.sha256(raw.replace(b"\r\n", b"\n")).hexdigest()
    if digest != TAXONOMY_SHA256:
        raise ValueError(f"taxonomy sha256 {digest} differs from the frozen {TAXONOMY_SHA256}")
    data = json.loads(raw)
    entries: dict[str, str] = {}
    for domain in data["domains"]:
        for subject in domain["subjects"]:
            name = " ".join(str(subject["name"]).split())
            definition = " ".join(str(subject["shared_concept_definition"]).split())
            entries[str(subject["subject_id"])] = f"{name}: {definition}"
    return entries


def subject_glossary(
    subject_ids: Iterable[str], *, taxonomy_path: Path | None = None
) -> dict[str, str]:
    """Human-readable definition (``"<name>: <shared concept definition>"``) per subject id.

    Source: the frozen shared taxonomy ``c064-shared-es-en-v2.1`` (sha256 verified). The SAME
    glossary is used by Jev and Qwen. Raises ``KeyError`` for an id outside the taxonomy.
    """
    entries = _taxonomy_entries(str(taxonomy_path or TAXONOMY_PATH))
    out: dict[str, str] = {}
    for sid in sorted(set(subject_ids)):
        if sid not in entries:
            raise KeyError(f"subject id {sid!r} is not in taxonomy {TAXONOMY_VERSION}")
        out[sid] = entries[sid]
    return out


def history_glossary(
    snapshot: HistorySnapshot, *, taxonomy_path: Path | None = None
) -> dict[str, str]:
    """Glossary for a snapshot: every eligible subject (must exist) plus known co-tags."""
    entries = _taxonomy_entries(str(taxonomy_path or TAXONOMY_PATH))
    ids = set(snapshot.eligible_subject_ids)
    ids.update(t for e in snapshot.events for t in e.all_tags if t in entries)
    return subject_glossary(ids, taxonomy_path=taxonomy_path)


def _subject_name(definition: str) -> str:
    return definition.split(":", 1)[0]


# ---------------------------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------------------------

Batching = Literal["SINGLE_REQUEST", "PER_SUBJECT"]


@dataclass(frozen=True, slots=True)
class JevConfig:
    calendar_serialization_v2: bool = False
    calendar_legend_v2_1: bool = False
    """LP2 V2.1: add the field legend (outcome 1 = error) to the calendar-v2 Jev state."""
    request_model: str = PINNED_MODEL
    accepted_reply_models: tuple[str, ...] = (PINNED_MODEL,)
    score_semantics: ScoreSemantics = "ORDINAL"
    """Recommendation of the W4 inspection; PROBABILITY only by explicit decision."""
    batching: Batching = "SINGLE_REQUEST"
    max_retries: int = 0
    """Repository precedent: zero retries in every paid Jev run (C0.5-G6.6)."""
    reserve_tokens_per_byte: float = 1.0
    """Worst-case budget reservation (a token is never shorter than one byte)."""
    reserve_overhead_tokens: int = 300
    context_check_tokens_per_byte: float = 0.4
    """Pessimistic pre-flight estimate (1.33x the largest observed ratio, ADR-0016)."""
    context_tokens_per_request: int = CONTEXT_TOKENS_PER_REQUEST
    context_tokens_per_question: int = CONTEXT_TOKENS_PER_QUESTION
    price_nano_usd_per_input_token: int = PRICE_NANO_USD_PER_INPUT_TOKEN
    authorization_ref: str = ""
    """Researcher approval reference; required by paid transports (empty = not authorized)."""
    raw_dir: str | None = None
    """Directory for sha-addressed raw responses, e.g. ``runs/longitudinal-pilot-v1/raw/JEV``."""

    def __post_init__(self) -> None:
        if self.score_semantics not in ("PROBABILITY", "ORDINAL"):
            raise ValueError("Jev score semantics must be PROBABILITY or ORDINAL")
        if self.batching not in ("SINGLE_REQUEST", "PER_SUBJECT"):
            raise ValueError("unknown batching mode")
        if self.max_retries < 0 or self.reserve_tokens_per_byte < 1.0:
            raise ValueError("invalid retry or reservation settings (worst case >= 1 token/byte)")
        if not self.accepted_reply_models:
            raise ValueError("accepted_reply_models must not be empty")

    def fingerprint(self) -> str:
        body = asdict(self)
        if not self.calendar_serialization_v2:
            body.pop("calendar_serialization_v2")
        if not self.calendar_legend_v2_1:
            body.pop("calendar_legend_v2_1")
        body.pop("raw_dir")
        body.pop("authorization_ref")
        return fingerprint(
            {
                "adapter": ADAPTER_VERSION,
                "contract": CONTRACT_VERSION,
                "question_version": QUESTION_VERSION,
                "glossary_version": GLOSSARY_VERSION,
                "taxonomy_sha256": TAXONOMY_SHA256,
                "config": body,
            }
        )


# ---------------------------------------------------------------------------------------------
# Request construction (all wording here)
# ---------------------------------------------------------------------------------------------


def question_id(subject_id: str) -> str:
    return QUESTION_PREFIX + subject_id


def next_error_question(subject_id: str, name: str) -> dict[str, Any]:
    label = f"«{name}» (`{subject_id}`, defined in `subject_glossary`)"
    return {
        "type": "noul",
        "instructions": (
            "`history.lessons` lists every lesson this student has completed so far, oldest "
            "first, with its exercises; subjects are written as short codes whose subject ids "
            "are given in `history.subject_codes`, and `history.legend` explains the fields. "
            "The student's next lesson is on day "
            "`history.prediction_day`. Judging only from `history`, suppose that lesson contains "
            f"an exercise whose target subject is {label}. Will the student answer that exercise "
            "incorrectly?"
        ),
        "criteria": {
            "true": (
                f"The student gets the next exercise targeting {label} wrong; its outcome would "
                "be recorded as 1 (error)."
            ),
            "false": (
                f"The student gets the next exercise targeting {label} right; its outcome would "
                "be recorded as 0 (correct)."
            ),
        },
    }


CALENDAR_V2_LEGEND: dict[str, str] = {
    "lessons": "completed lessons, oldest first",
    "lesson_index": "1-based index of the lesson (one per completed lesson)",
    "elapsed_day": "calendar day of the lesson since the course started (day 1)",
    "timestamp_seconds": "seconds since the start of day 1",
    "target": "code of the exercise's target subject (see subject_codes)",
    "outcome": "1 = ERROR (answered incorrectly), 0 = CORRECT, null = not assessable",
    "duration_seconds": "simulated response duration",
    "secondary_tags": "other subjects tagged on the exercise (metadata only, no outcome)",
    "prediction_elapsed_day": "calendar day of the next lesson to be predicted",
}
"""LP2 V2.1 remediation: the V2 calendar serialization omitted the outcome encoding for Jev."""


def build_state(
    snapshot: HistorySnapshot,
    glossary: Mapping[str, str],
    *,
    calendar_v2: bool = False,
    calendar_legend: bool = False,
) -> dict[str, Any]:
    history = (
        serialize_history_calendar_v2(snapshot) if calendar_v2 else serialize_history(snapshot)
    )
    doc = json.loads(history)
    if calendar_v2 and calendar_legend:
        doc["legend"] = dict(CALENDAR_V2_LEGEND)
    return {"history": doc, "subject_glossary": dict(glossary)}


def build_requests(
    snapshot: HistorySnapshot, config: JevConfig, glossary: Mapping[str, str]
) -> list[tuple[tuple[str, ...], bytes]]:
    """``[(subject_ids, body)]``: one body (SINGLE_REQUEST) or one per subject (PER_SUBJECT)."""
    state = build_state(
        snapshot,
        glossary,
        calendar_v2=config.calendar_serialization_v2,
        calendar_legend=config.calendar_legend_v2_1,
    )
    subjects = tuple(snapshot.eligible_subject_ids)
    groups = [subjects] if config.batching == "SINGLE_REQUEST" else [(s,) for s in subjects]
    out: list[tuple[tuple[str, ...], bytes]] = []
    for group in groups:
        questions = {
            question_id(s): next_error_question(s, _subject_name(glossary[s])) for s in group
        }
        if config.calendar_serialization_v2:
            for question in questions.values():
                legend = (
                    "`history.legend` explains every field; an outcome of 1 is an ERROR and 0 "
                    "is a correct answer. "
                    if config.calendar_legend_v2_1
                    else ""
                )
                question["instructions"] = (
                    "History contains completed lessons with lesson_index, elapsed_day and "
                    "timestamp_seconds. Outcomes and practice apply only to each event's target; "
                    "secondary_tags are metadata. The next lesson occurs at "
                    "history.prediction_elapsed_day. "
                    + legend
                    + question["instructions"].split("Judging only from `history`, ", 1)[1]
                )
        body = canonical_json(
            {"model": config.request_model, "state": state, "questions": questions}
        )
        out.append((group, body.encode("utf-8")))
    return out


def reserve_tokens(n_bytes: int, config: JevConfig) -> int:
    return math.ceil(n_bytes * config.reserve_tokens_per_byte) + config.reserve_overhead_tokens


def reserve_usd(body: bytes, config: JevConfig) -> float:
    return reserve_tokens(len(body), config) * config.price_nano_usd_per_input_token / 1e9


def context_violation(body: bytes, config: JevConfig) -> str | None:
    """Pessimistic pre-flight check of the documented per-request and per-question limits."""
    request = json.loads(body)
    ratio = config.context_check_tokens_per_byte
    total = math.ceil(len(body) * ratio)
    if total > config.context_tokens_per_request:
        return f"estimated {total} tokens > per-request limit {config.context_tokens_per_request}"
    state_bytes = len(canonical_json(request["state"]).encode("utf-8"))
    for qid, spec in request["questions"].items():
        one = math.ceil((state_bytes + len(canonical_json(spec).encode("utf-8"))) * ratio)
        if one > config.context_tokens_per_question:
            return f"question {qid}: estimated {one} tokens > per-question limit"
    return None


# ---------------------------------------------------------------------------------------------
# Transports
# ---------------------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class TransportReply:
    status: int
    body: bytes
    request_id: str | None = None


class TransportError(Exception):
    """No HTTP response was obtained (network failure); billing is uncertain."""


class JevTransport(Protocol):
    paid: bool
    name: str

    def send(self, body: bytes) -> TransportReply: ...


MockFault = Literal[
    "none",
    "http_400",
    "http_500",
    "http_401",
    "http_402",
    "http_413",
    "http_429",
    "network",
    "invalid_json",
    "missing_answer",
    "extra_answer",
    "duplicate_answer",
    "nan",
    "out_of_range",
    "bool_value",
    "wrong_type",
    "wrong_model",
    "missing_usage",
]


@dataclass
class MockJevTransport:
    """Deterministic offline stand-in for System One (no network, no cost).

    Answers each ``error_next__<s>`` Noul with the Laplace-smoothed observed error rate of ``s``
    in ``state.history`` - a transparent, deterministic stand-in, NOT a model of Jev.
    ``faults`` is consumed one entry per call (then ``"none"``) to script failures.
    """

    reply_model: str = PINNED_MODEL
    faults: list[MockFault] = field(default_factory=list)
    tokens_per_byte: float = EXPECTED_TOKENS_PER_BYTE
    paid: bool = False
    name: str = "mock"
    calls: list[bytes] = field(default_factory=list)

    def send(self, body: bytes) -> TransportReply:
        self.calls.append(body)
        fault = self.faults.pop(0) if self.faults else "none"
        if fault == "network":
            raise TransportError("mock network failure")
        if fault.startswith("http_"):
            return TransportReply(int(fault[5:]), b'{"error":"mock"}', "mock-req")
        if fault == "invalid_json":
            return TransportReply(200, b"{not json", "mock-req")
        request = json.loads(body)
        history = request["state"]["history"]
        code_to_id = history["subject_codes"]
        if history.get("format") == "lp-history-calendar-v2":
            events = [
                (code_to_id[ev["target"]], "NA" if ev["outcome"] is None else ev["outcome"])
                for lesson in history["lessons"]
                for ev in lesson["events"]
            ]
        else:
            events = [
                (code_to_id[x[1]], x[2]) for lesson in history["lessons"] for x in lesson["x"]
            ]
        answers: dict[str, Any] = {}
        for qid in request["questions"]:
            sid = qid[len(QUESTION_PREFIX) :]
            ys = [int(o) for s, o in events if s == sid and o != "NA"]
            answers[qid] = {"type": "noul", "noul": round((sum(ys) + 1) / (len(ys) + 2), 6)}
        first = sorted(answers)[0] if answers else None
        if first is not None:
            if fault == "missing_answer":
                del answers[first]
            elif fault == "extra_answer":
                answers[QUESTION_PREFIX + "zz.unknown"] = {"type": "noul", "noul": 0.5}
            elif fault == "nan":
                answers[first] = {"type": "noul", "noul": "NaN"}
            elif fault == "out_of_range":
                answers[first] = {"type": "noul", "noul": 1.5}
            elif fault == "bool_value":
                answers[first] = {"type": "noul", "noul": True}
            elif fault == "wrong_type":
                answers[first] = {"type": "choice", "choice": "x", "probabilities": {"x": 1.0}}
        reply: dict[str, Any] = {
            "model": "jev-9.9.9" if fault == "wrong_model" else self.reply_model,
            "answers": answers,
            "usage": {
                "input_tokens": max(1, math.ceil(len(body) * self.tokens_per_byte)),
                "output_tokens": 2 * len(answers),
            },
        }
        if fault == "missing_usage":
            del reply["usage"]
        text = json.dumps(reply, sort_keys=True, separators=(",", ":"))
        if fault == "nan":
            text = text.replace('"NaN"', "NaN")
        if fault == "duplicate_answer" and first is not None:
            dup = json.dumps({"type": "noul", "noul": 0.123})
            text = text.replace('"answers":{', f'"answers":{{"{first}":{dup},', 1)
        return TransportReply(200, text.encode("utf-8"), "mock-req")


class HttpJevTransport:
    """Real HTTPS transport (paid). Never invoked in tests; requires ``JEV_API_KEY``."""

    paid = True
    name = "https"

    def __init__(self, *, timeout_s: float = 30.0) -> None:
        self.timeout_s = timeout_s

    def send(self, body: bytes) -> TransportReply:
        key = os.environ.get("JEV_API_KEY", "")
        if not key or re.search(r"\s", key):
            raise PermissionError("JEV_API_KEY missing or malformed in the environment")
        client = http.client.HTTPSConnection(ENDPOINT_HOST, timeout=self.timeout_s)
        try:
            client.request(
                "POST",
                ENDPOINT_PATH,
                body,
                {
                    "Authorization": "Bearer " + key,
                    "Content-Type": "application/json",
                    "Accept": "application/json",
                },
            )
            response = client.getresponse()
            data = response.read(MAX_RESPONSE_BYTES + 1)
            request_id = response.getheader("x-typesafe-request-id")
            if request_id and (
                len(request_id) > 128
                or not re.fullmatch(r"[A-Za-z0-9_.:-]+", request_id)
                or key in request_id
            ):
                request_id = None
            return TransportReply(response.status, data, request_id)
        except (OSError, http.client.HTTPException) as error:
            raise TransportError(type(error).__name__) from None
        finally:
            client.close()


# ---------------------------------------------------------------------------------------------
# Response validation
# ---------------------------------------------------------------------------------------------


class InvalidOutput(ValueError):
    pass


def _no_duplicates(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    keys = [k for k, _ in pairs]
    if len(keys) != len(set(keys)):
        raise InvalidOutput("duplicate_key")
    return dict(pairs)


def _reject_constant(name: str) -> float:
    raise InvalidOutput(f"non_finite_{name}")


@dataclass(frozen=True, slots=True)
class ParsedReply:
    model: str
    scores: dict[str, float]
    input_tokens: int
    output_tokens: int


def parse_usage(raw: bytes) -> tuple[int, int] | None:
    """Best-effort (input_tokens, output_tokens) of any reply, for accounting only."""
    try:
        usage = json.loads(raw)["usage"]
        i, o = usage["input_tokens"], usage["output_tokens"]
    except (ValueError, KeyError, TypeError):
        return None
    if type(i) is int and type(o) is int and i > 0 and o >= 0:
        return i, o
    return None


def parse_reply(raw: bytes, subjects: Sequence[str]) -> ParsedReply:
    """Strict validation: exact question coverage, Noul type, finite value in [0, 1]."""
    if len(raw) > MAX_RESPONSE_BYTES:
        raise InvalidOutput("oversize_response")
    try:
        data = json.loads(raw, object_pairs_hook=_no_duplicates, parse_constant=_reject_constant)
    except InvalidOutput:
        raise
    except ValueError:
        raise InvalidOutput("invalid_json") from None
    if not isinstance(data, dict):
        raise InvalidOutput("not_an_object")
    model, answers = data.get("model"), data.get("answers")
    if not isinstance(model, str) or not isinstance(answers, dict):
        raise InvalidOutput("missing_model_or_answers")
    usage = parse_usage(raw)
    if usage is None:
        raise InvalidOutput("invalid_usage")
    expected = {question_id(s): s for s in subjects}
    if set(answers) != set(expected):
        missing = sorted(set(expected) - set(answers))
        unknown = sorted(set(answers) - set(expected))
        raise InvalidOutput(f"coverage missing={missing[:3]} unknown={unknown[:3]}")
    scores: dict[str, float] = {}
    for qid, answer in answers.items():
        if not isinstance(answer, dict) or answer.get("type") != "noul":
            raise InvalidOutput(f"answer_type {qid}")
        value = answer.get("noul")
        if not isinstance(value, int | float) or isinstance(value, bool):
            raise InvalidOutput(f"noul_not_numeric {qid}")
        number = float(value)
        if not (math.isfinite(number) and 0.0 <= number <= 1.0):
            raise InvalidOutput(f"noul_out_of_range {qid}")
        scores[expected[qid]] = number
    return ParsedReply(model, scores, usage[0], usage[1])


# ---------------------------------------------------------------------------------------------
# Adapter
# ---------------------------------------------------------------------------------------------


@dataclass
class _Totals:
    requests: int = 0
    evaluations: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    observed_tokens: bool = True
    cost_nano: float = 0.0
    conservative: bool = False
    retries: int = 0
    wall_ms: float = 0.0
    raw_sha: list[str] = field(default_factory=list)
    models: list[str] = field(default_factory=list)


class _Stop(Exception):
    def __init__(self, status: PredictionStatus, detail: str) -> None:
        super().__init__(detail)
        self.status = status
        self.detail = detail


_RETRYABLE = frozenset({429, 500, 502, 503, 504})


class JevAdapter:
    """``PredictorAdapter`` for Jev. ``predict`` never raises for provider failures."""

    model_key: Literal["JEV"] = "JEV"

    def __init__(
        self,
        transport: JevTransport,
        ledger: BudgetLedger,
        config: JevConfig | None = None,
        *,
        clock: Callable[[], float] = time.perf_counter,
        taxonomy_path: Path | None = None,
    ) -> None:
        self.config = config or JevConfig()
        self.transport = transport
        self.ledger = ledger
        self.clock = clock
        self.taxonomy_path = taxonomy_path
        self.model_id = self.config.request_model
        self.model_version = self.config.request_model
        self.first_echo: str | None = None
        self.halted: str | None = None

    def config_fingerprint(self) -> str:
        return self.config.fingerprint()

    # -- helpers -------------------------------------------------------------------------------

    def _record(
        self,
        snapshot: HistorySnapshot,
        status: PredictionStatus,
        totals: _Totals,
        *,
        scores: Mapping[str, float] | None = None,
        detail: str | None = None,
    ) -> PredictionRecord:
        semantics = self.config.score_semantics
        ok = status == "OK" and scores is not None
        price = self.config.price_nano_usd_per_input_token
        basis = (
            f"estimated: provider-reported usage.input_tokens x US${price}/1e9 input tokens "
            "(output free; docs.typesafe.ai/go/models); the API reports no monetary charge"
        )
        if totals.conservative:
            basis += "; includes full reservations retained for failures with unknown billing"
        if not self.transport.paid:
            mock = f"MOCK transport ({self.transport.name}): synthetic tokens, no real charge; "
            basis = mock + basis
        usage = UsageRecord(
            component="JEV",
            category="COMPETITOR",
            requests=totals.requests,
            primitive_evaluations=totals.evaluations,
            input_tokens=totals.input_tokens if totals.requests else None,
            output_tokens=totals.output_tokens if totals.requests else None,
            cost_usd_observed=None,
            cost_usd_estimated=totals.cost_nano / 1e9 if totals.requests else 0.0,
            cost_basis=basis if totals.requests else "no request sent",
            retries=totals.retries,
            wall_ms=totals.wall_ms,
        )
        version = totals.models[-1] if totals.models else self.model_version
        return PredictionRecord(
            snapshot_id=snapshot.snapshot_id,
            trajectory_id=snapshot.trajectory_id,
            day=snapshot.as_of_day,
            model_key="JEV",
            model_id=self.model_id,
            model_version=version,
            eligible_subject_ids=tuple(snapshot.eligible_subject_ids),
            status=status,
            ordered_subject_ids=order_by_risk(scores) if ok and scores is not None else (),
            score_semantics=semantics,
            risk_by_subject=(
                dict(scores) if ok and scores is not None and semantics == "PROBABILITY" else None
            ),
            raw_scores=dict(scores) if scores is not None else None,
            usage=usage,
            latency_ms=totals.wall_ms,
            failure_detail=detail,
            raw_response_sha256=tuple(totals.raw_sha),
            adapter_config_fingerprint=self.config_fingerprint(),
        )

    def _preserve(self, kind: str, data: bytes) -> str:
        digest = hashlib.sha256(data).hexdigest()
        if self.config.raw_dir:
            folder = Path(self.config.raw_dir) / kind
            folder.mkdir(parents=True, exist_ok=True)
            target = folder / f"{digest}.json"
            if not target.exists():
                target.write_bytes(data)
        return digest

    def _ask(
        self,
        snapshot: HistorySnapshot,
        index: int,
        subjects: tuple[str, ...],
        body: bytes,
        totals: _Totals,
    ) -> dict[str, float]:
        self._preserve("requests", body)
        attempt = 0
        call = uuid4().hex[:12]  # re-running a snapshot never collides with an earlier ledger key
        while True:
            key = f"JEV/{snapshot.snapshot_id}/{index:02d}/c{call}/a{attempt}"
            usd = reserve_usd(body, self.config)
            try:
                self.ledger.reserve("JEV", usd, key=key)
            except BudgetExceeded as error:
                detail = f"reservation of US${usd:.9f} refused: {error}"
                raise _Stop("BUDGET_EXCEEDED", detail) from None
            start = self.clock()
            totals.requests += 1
            reply: TransportReply | None = None
            failure: str | None = None
            try:
                reply = self.transport.send(body)
            except TransportError as error:
                failure = f"network failure ({error}); billing uncertain"
            except PermissionError as error:
                self.ledger.release(key)
                totals.requests -= 1
                raise _Stop("NOT_AUTHORIZED", str(error)) from None
            except Exception as error:  # noqa: BLE001 - never leak a reservation or raise
                failure = f"unexpected transport error ({error!r}); billing uncertain"
            elapsed = (self.clock() - start) * 1000.0
            totals.wall_ms += elapsed
            usage = parse_usage(reply.body) if reply is not None else None
            if reply is not None:
                totals.raw_sha.append(self._preserve("responses", reply.body))
            if reply is not None and reply.status == 200:
                try:
                    parsed = parse_reply(reply.body, subjects)
                except InvalidOutput as error:
                    self._settle(key, usd, usage, elapsed, totals)
                    raise _Stop("INVALID_OUTPUT", f"invalid reply: {error}") from None
                self._settle(key, usd, usage, elapsed, totals)
                self._check_model(parsed.model)
                totals.models.append(parsed.model)
                totals.evaluations += len(parsed.scores)
                if parsed.input_tokens > reserve_tokens(len(body), self.config):
                    # Prediction stays valid; the run stops before the next request (ADR-0016).
                    self.halted = "observed input tokens exceeded the reservation"
                return parsed.scores
            self._settle(key, usd, usage, elapsed, totals)
            status = reply.status if reply is not None else None
            if failure is None:
                failure = f"HTTP {status}"
            if status in (401, 403):
                raise _Stop("NOT_AUTHORIZED", failure)
            if status == 402:
                raise _Stop("BUDGET_EXCEEDED", failure + " (provider credits)")
            if status == 413:
                raise _Stop("CONTEXT_EXCEEDED", failure)
            retryable = status is None or status in _RETRYABLE
            if not retryable or attempt >= self.config.max_retries:
                raise _Stop("FAILED", failure + f" after {attempt + 1} attempt(s)")
            attempt += 1
            totals.retries += 1

    def _settle(
        self,
        key: str,
        usd: float,
        usage: tuple[int, int] | None,
        elapsed_ms: float,
        totals: _Totals,
    ) -> None:
        price = self.config.price_nano_usd_per_input_token
        if usage is not None:
            nano = float(usage[0] * price)
            totals.input_tokens += usage[0]
            totals.output_tokens += usage[1]
            basis = "usage.input_tokens x price"
        else:
            nano = usd * 1e9
            totals.conservative = True
            basis = "billing unknown: full reservation retained"
        totals.cost_nano += nano
        self.ledger.settle(
            key,
            UsageRecord(
                component="JEV",
                category="COMPETITOR",
                requests=1,
                input_tokens=usage[0] if usage else None,
                output_tokens=usage[1] if usage else None,
                cost_usd_estimated=nano / 1e9,
                cost_basis=basis,
                wall_ms=elapsed_ms,
            ),
        )

    def _check_model(self, echoed: str) -> None:
        if echoed not in self.config.accepted_reply_models:
            self.halted = f"reply model {echoed!r} not accepted"
            raise _Stop("INVALID_OUTPUT", f"model_mismatch: {echoed!r}")
        if self.first_echo is None:
            self.first_echo = echoed
        elif echoed != self.first_echo:
            self.halted = f"reply model changed from {self.first_echo!r} to {echoed!r}"
            raise _Stop("INVALID_OUTPUT", f"model_mismatch: {echoed!r}")

    # -- public --------------------------------------------------------------------------------

    def predict(self, snapshot: HistorySnapshot) -> PredictionRecord:
        totals = _Totals()
        if self.halted:
            return self._record(snapshot, "NOT_AUTHORIZED", totals, detail="halted: " + self.halted)
        if self.transport.paid and not self.config.authorization_ref.strip():
            return self._record(
                snapshot,
                "NOT_AUTHORIZED",
                totals,
                detail="paid transport without an explicit authorization_ref",
            )
        if not snapshot.eligible_subject_ids:
            return self._record(snapshot, "OK", totals, scores={})
        try:
            glossary = history_glossary(snapshot, taxonomy_path=self.taxonomy_path)
        except KeyError as error:
            return self._record(snapshot, "FAILED", totals, detail=f"glossary: {error}")
        requests = build_requests(snapshot, self.config, glossary)
        for _, body in requests:
            violation = context_violation(body, self.config)
            if violation:
                return self._record(snapshot, "CONTEXT_EXCEEDED", totals, detail=violation)
        scores: dict[str, float] = {}
        try:
            for index, (subjects, body) in enumerate(requests):
                scores.update(self._ask(snapshot, index, subjects, body, totals))
        except _Stop as stop:
            return self._record(snapshot, stop.status, totals, detail=stop.detail)
        if set(scores) != set(snapshot.eligible_subject_ids):
            return self._record(snapshot, "INVALID_OUTPUT", totals, detail="coverage mismatch")
        return self._record(snapshot, "OK", totals, scores=scores)


# ---------------------------------------------------------------------------------------------
# Synthetic size / cost estimate (no provider call)
# ---------------------------------------------------------------------------------------------


def _h(*parts: object) -> int:
    return int(hashlib.sha256("|".join(map(str, parts)).encode()).hexdigest()[:12], 16)


def synthetic_snapshot(
    n_events: int,
    subject_ids: Sequence[str],
    *,
    events_per_day: int = 8,
    profile: str = "A",
    replica: int = 1,
) -> HistorySnapshot:
    """Synthetic public history (4 subjects x 2 exercises per lesson) for size measurements."""
    tid = trajectory_id(profile, replica)
    subjects = sorted(subject_ids)
    events: list[HistoricalEvent] = []
    for i in range(n_events):
        day, pos = i // events_per_day + 1, i % events_per_day
        lid = lesson_id(tid, day)
        target = subjects[_h(tid, day, pos // 2, "s") % len(subjects)]
        tags = {target}
        if _h(tid, i, "co") % 3 == 0:
            tags.add(subjects[_h(tid, i, "c") % len(subjects)])
        r = _h(tid, i, "y") % 100
        status: OutcomeStatus = (
            "NOT_ASSESSABLE" if r < 5 else ("INCORRECT" if r < 40 else "CORRECT")
        )
        y = {"CORRECT": 0, "INCORRECT": 1, "NOT_ASSESSABLE": None}[status]
        duration = 5.0 + (_h(tid, i, "t") % 5500) / 100.0
        events.append(
            HistoricalEvent(
                event_id=event_id(lid, pos),
                trajectory_id=tid,
                lesson_id=lid,
                day=day,
                position=pos,
                t_seconds=lesson_start_seconds(day) + pos * 65,
                target_subject=target,
                all_tags=tuple(sorted(tags)),
                exercise_id=hashlib.sha256(f"ex{i}".encode()).hexdigest(),
                y=y,
                outcome_status=status,
                duration_s=duration,
            )
        )
    as_of = (events[-1].day + 1) if events else 1
    return HistorySnapshot(
        trajectory_id=tid,
        as_of_day=as_of,
        prediction_t_seconds=lesson_start_seconds(as_of),
        eligible_subject_ids=tuple(subjects),
        events=tuple(events),
    )


def default_subject_ids(n: int = 21, *, taxonomy_path: Path | None = None) -> tuple[str, ...]:
    return tuple(sorted(_taxonomy_entries(str(taxonomy_path or TAXONOMY_PATH)))[:n])


def estimate_pilot_cost(
    *,
    n_subjects: int = 21,
    events_per_day: int = 8,
    n_days: int = 50,
    n_trajectories: int = 2,
    config: JevConfig | None = None,
    ratios: Sequence[float] = (0.25, 0.30, 0.40, 1.0),
) -> dict[str, Any]:
    """Measure request bytes for every prediction day (history grows day 1 -> n_days)."""
    subjects = default_subject_ids(n_subjects)
    out: dict[str, Any] = {"n_subjects": n_subjects, "n_days": n_days}
    base = config or JevConfig()
    for mode in ("SINGLE_REQUEST", "PER_SUBJECT"):
        cfg = replace(base, batching=mode)
        per_day: list[int] = []
        requests = 0
        for day in range(1, n_days + 1):
            snap = synthetic_snapshot(
                (day - 1) * events_per_day, subjects, events_per_day=events_per_day
            )
            bodies = build_requests(snap, cfg, history_glossary(snap))
            requests += len(bodies)
            per_day.append(sum(len(b) for _, b in bodies))
        total_bytes = sum(per_day) * n_trajectories
        out[mode] = {
            "requests": requests * n_trajectories,
            "bytes_day1": per_day[0],
            "bytes_last_day": per_day[-1],
            "total_bytes": total_bytes,
            "by_ratio": {
                str(r): {
                    "input_tokens": math.ceil(total_bytes * r),
                    "usd": math.ceil(total_bytes * r) * base.price_nano_usd_per_input_token / 1e9,
                }
                for r in ratios
            },
            "worst_case_reservation_usd_1_token_per_byte": (
                reserve_tokens(total_bytes, cfg)
                + cfg.reserve_overhead_tokens * (requests * n_trajectories - 1)
            )
            * base.price_nano_usd_per_input_token
            / 1e9,
        }
    snap400 = synthetic_snapshot(400, subjects, events_per_day=events_per_day)
    body400 = build_requests(snap400, base, history_glossary(snap400))[0][1]
    history400 = serialize_history(snap400).encode("utf-8")
    out["synthetic_400_events"] = {
        "history_bytes": len(history400),
        "request_bytes": len(body400),
        "glossary_and_questions_bytes": len(body400) - len(history400),
        "tokens_at_0.25": math.ceil(len(body400) * 0.25),
        "tokens_at_0.40": math.ceil(len(body400) * 0.40),
        "usd_at_0.25": math.ceil(len(body400) * 0.25) * base.price_nano_usd_per_input_token / 1e9,
    }
    return out
