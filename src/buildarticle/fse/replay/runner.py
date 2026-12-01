"""FSE-2 replay driver: commit, evaluate, status and export over sealed FSE-1 trajectories.

This module orchestrates the frozen replay library (``workflow.commit_primary`` and
``workflow.evaluate_primary``); it never computes predictions or scores itself and never repairs
a stored artefact. It is a new, unfrozen file: nothing listed in a freeze manifest is modified.

Layout under ``--out``::

    predictions/<TID>/L<NNN>.json        immutable seven-model commits (commit_primary)
    predictions/commit_index.jsonl       append-only: one row per unit per commit run
    cache/                               content-keyed paid-call store (ResponseStore)
    evaluations/<TID>/L<NNN>.json        write-once evaluation documents
    evaluations/evaluation_index.jsonl   append-only evaluation index
    tables/                              flat CSV + JSONL analysis tables (rewritten atomically)

Concurrency: units run on a bounded thread pool. The budget ledger opens one SQLite connection per
transaction under ``BEGIN IMMEDIATE`` and the cache uses exclusive file creation, so threads are
safe; ``commit_primary`` requires the transport to share the *same* ledger object, which rules out
separate processes sharing one ledger instance. Each unit gets its own transport instance so that
per-request observations (latency, HTTP status) are attributable. Lesson-1 units of different
trajectories have byte-identical requests (empty history), so they are serialized behind one lock;
the second and later ones are served from the cache.

Fail-closed rules: a seal digest must match both the handoff checkpoint and the seal bytes; a
budget refusal stops new units; evaluation runs only when every anchor of a trajectory has a
committed prediction whose digest was retained in the commit index; evaluations are write-once.
"""

from __future__ import annotations

import argparse
import contextlib
import csv
import datetime as dt
import hashlib
import io
import json
import os
import re
import sys
import tempfile
import threading
import time
from collections.abc import Callable, Iterator, Mapping, Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from decimal import ROUND_CEILING, Decimal, InvalidOperation
from pathlib import Path
from typing import Any, Final

from buildarticle.fse.adapters.cache import (
    AttemptBlocked,
    ReplyRejected,
    ResponseStore,
    StoreIntegrityError,
    Transport,
    TransportFailure,
    TransportReply,
)
from buildarticle.fse.adapters.requests import (
    JEV_QUESTION_PREFIX,
    fse_jev_route,
    load_deepseek_route,
)
from buildarticle.fse.context.window import parse_policy
from buildarticle.fse.contracts import canonical_json
from buildarticle.fse.engine.errors import FseIntegrityError
from buildarticle.fse.engine.layout import TrajectoryLayout
from buildarticle.fse.ledger.authorization import (
    AuthorizationError,
    AuthorizationRecord,
    load_authorization,
    require_route,
)
from buildarticle.fse.ledger.ledger import (
    BudgetRefused,
    FseBudgetLedger,
    LedgerConfigurationError,
    load_budget_policy,
)
from buildarticle.fse.replay.local import read_commit
from buildarticle.fse.replay.sealed import FREEZE_FORMAT, ReplayAnchorError
from buildarticle.fse.replay.transport import ENDPOINTS, LedgerBoundHttpsTransport
from buildarticle.fse.replay.workflow import (
    REPO_ROOT,
    REQUIRED_ARTIFACTS,
    REQUIRED_PAID_ARTIFACTS,
    commit_primary,
    evaluate_primary,
)
from buildarticle.longitudinal.history import atomic_write_text

EVALUATION_FORMAT: Final = "fse-replay-evaluation-v1"
SEALED_STATUSES: Final = frozenset({"SEALED", "COMPLETE", "SEALED_COMPLETE"})
PAID_MODELS: Final = (("JEV_V2_1", "typesafe_jev"), ("DEEPSEEK_PROB", "openrouter_deepseek"))
MODELS: Final = ("P_FULL", "B0", "B1", "B2", "B3", "JEV_V2_1", "DEEPSEEK_PROB")
# Score semantics as produced by the frozen code. PROBABILITY means P(error): y=1 is INCORRECT.
# B0 is the constant 0.0 null baseline (a deliberate full tie), not a probability forecast.
# JEV_V2_1 is the ordinal "noul" score from Jev and must never be read as a probability.
SCORE_SEMANTICS: Final[Mapping[str, str]] = {
    "P_FULL": "PROBABILITY",
    "B0": "NULL_CONSTANT_TIE",
    "B1": "PROBABILITY",
    "B2": "PROBABILITY",
    "B3": "PROBABILITY",
    "JEV_V2_1": "ORDINAL",
    "DEEPSEEK_PROB": "PROBABILITY",
}
PREDICTION_COLUMNS: Final = (
    "trajectory",
    "cell",
    "profile",
    "calendar",
    "replicate",
    "lesson_index",
    "elapsed_day",
    "model",
    "subject_id",
    "score",
    "rank_within_anchor",
    "probability_or_null",
    "is_probability_valid",
    "score_semantics",
)
PAID_CALL_COLUMNS: Final = (
    "trajectory",
    "lesson",
    "model",
    "route",
    "request_key",
    "input_tokens",
    "output_tokens",
    "reasoning_tokens",
    "cached_input_tokens",
    "cost_usd_reported",
    "from_cache",
    "latency_seconds",
    "http_status",
    "reply_sha256",
)
_HEX64: Final = re.compile(r"[0-9a-f]{64}")
_SECRET_ENV: Final = tuple(endpoint[3] for endpoint in ENDPOINTS.values())
# Errors after which another attempt cannot succeed or must not be made automatically.
_FATAL: Final = (BudgetRefused, AuthorizationError, LedgerConfigurationError)
_NON_RETRYABLE: Final = (
    ReplayAnchorError,
    FseIntegrityError,
    ReplyRejected,
    TransportFailure,
    StoreIntegrityError,
)

TransportFactory = Callable[[FseBudgetLedger, "ReplayUnit"], Transport]


class DriverError(RuntimeError):
    """A preflight or integrity condition of the driver failed; nothing further is attempted."""


# --------------------------------------------------------------------------------------- helpers


def _progress(message: str) -> None:
    """Progress goes to stderr so stdout carries only the JSON result document."""
    print(message, file=sys.stderr, flush=True)


def _now() -> str:
    return dt.datetime.now(dt.UTC).isoformat(timespec="milliseconds")


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _safe_message(exc: BaseException) -> str:
    """Exception text without any configured credential value, truncated."""
    message = f"{type(exc).__name__}: {exc}"[:600]
    for name in _SECRET_ENV:
        value = os.environ.get(name, "")
        if len(value) >= 4:
            message = message.replace(value, "<redacted>")
    return message


def read_jsonl(path: Path) -> list[dict[str, Any]]:
    """Rows of an append-only index. A torn final line is ignored; any other defect raises."""
    if not path.exists():
        return []
    lines = path.read_bytes().decode("utf-8").split("\n")
    lines.pop()  # "" after the final newline, or an unterminated crash remnant: never retained
    rows: list[dict[str, Any]] = []
    for number, line in enumerate(lines, start=1):
        if not line.strip():
            continue
        try:
            row = json.loads(line)
        except ValueError as exc:
            raise DriverError(f"{path.name}: line {number} is not JSON") from exc
        if not isinstance(row, dict):
            raise DriverError(f"{path.name}: line {number} is not an object")
        rows.append(row)
    return rows


class JsonlAppender:
    """Thread-safe durable appends of one JSON object per line."""

    def __init__(self, path: Path) -> None:
        self.path = path
        self._lock = threading.Lock()

    def append(self, row: Mapping[str, Any]) -> None:
        line = (json.dumps(dict(row), sort_keys=True, ensure_ascii=False) + "\n").encode("utf-8")
        with self._lock:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with self.path.open("ab") as handle:
                handle.write(line)
                handle.flush()
                os.fsync(handle.fileno())


def write_once(path: Path, data: bytes) -> bool:
    """Atomically create ``path`` with ``data``; an existing file must be byte-identical.

    Returns True when the file was created by this call.
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        if path.read_bytes() != data:
            raise DriverError(f"{path.name} already exists with different content")
        return False
    fd, temp_name = tempfile.mkstemp(dir=path.parent, prefix=".tmp-", suffix=".part")
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        try:
            os.link(temp_name, path)  # atomic create-if-absent; never replaces
        except FileExistsError:
            if path.read_bytes() != data:
                raise DriverError(f"{path.name} already exists with different content") from None
            return False
    finally:
        with contextlib.suppress(OSError):
            os.unlink(temp_name)
    return True


@contextlib.contextmanager
def exclusive_driver_lock(out_dir: Path) -> Iterator[None]:
    """One writing driver process per output directory (released automatically at exit)."""
    out_dir.mkdir(parents=True, exist_ok=True)
    handle = (out_dir / ".fse_replay_driver.lock").open("a+b")
    locked = False
    try:
        try:
            if os.name == "nt":
                import msvcrt

                handle.seek(0)
                msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl

                fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            locked = True
        except OSError as exc:
            raise DriverError("another replay driver process is writing this --out") from exc
        yield
    finally:
        if locked and os.name == "nt":
            import msvcrt

            with contextlib.suppress(OSError):
                handle.seek(0)
                msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
        handle.close()


# ------------------------------------------------------------------------------ manifest + plan


def load_freeze(path: Path, expected_sha256: str) -> dict[str, Any]:
    """Load the replay freeze (or addendum) after verifying its independently retained digest."""
    if not isinstance(expected_sha256, str) or not _HEX64.fullmatch(expected_sha256):
        raise DriverError("--freeze-sha256 must be 64 lowercase hexadecimal characters")
    try:
        raw = Path(path).read_bytes()
    except OSError as exc:
        raise DriverError("freeze manifest is unreadable") from exc
    if _sha256_bytes(raw) != expected_sha256:
        raise DriverError("freeze manifest differs from --freeze-sha256")
    doc = json.loads(raw)
    if (
        not isinstance(doc, dict)
        or doc.get("format") != FREEZE_FORMAT
        or doc.get("status") != "FROZEN"
    ):
        raise DriverError("freeze manifest is not a FROZEN fse-replay-freeze-anchor-v1 document")
    contract = doc.get("replay_contract")
    if not isinstance(contract, dict):
        raise DriverError("freeze manifest has no replay_contract")
    try:
        parse_policy(contract["primary_window"])
    except (KeyError, TypeError, ValueError) as exc:
        raise DriverError("replay_contract.primary_window is invalid") from exc
    anchors = contract.get("anchor_lessons")
    if not isinstance(anchors, dict) or not anchors:
        raise DriverError("replay_contract.anchor_lessons is missing")
    for tid, lessons in anchors.items():
        if (
            not isinstance(lessons, list)
            or not lessons
            or any(type(k) is not int or k < 1 for k in lessons)
            or len(set(lessons)) != len(lessons)
        ):
            raise DriverError(f"anchor lessons of {tid} are not unique positive integers")
    return doc


def artifact_mismatches(manifest: Mapping[str, Any]) -> list[str]:
    """Frozen files (generation and replay lists) whose current bytes differ from the freeze."""
    contract = manifest["replay_contract"]
    replay = contract.get("artifact_sha256")
    if not isinstance(replay, dict):
        return ["replay_contract.artifact_sha256 (missing)"]
    missing = [
        f"{name} (not bound)"
        for name in (*REQUIRED_ARTIFACTS, *REQUIRED_PAID_ARTIFACTS)
        if name not in replay
    ]
    generation = manifest.get("generation_artifact_sha256") or {}
    bad: list[str] = list(missing)
    for name, expected in sorted({**generation, **replay}.items()):
        try:
            actual = _sha256_bytes((REPO_ROOT / name).read_bytes())
        except OSError:
            bad.append(f"{name} (unreadable)")
            continue
        if actual != expected:
            bad.append(name)
    return bad


def validate_paid_contract(
    contract: Mapping[str, Any],
    authorization: AuthorizationRecord,
    ledger_config_text: str,
) -> dict[str, Decimal]:
    """Mirror of the paid preconditions of ``commit_primary``, checked once before any unit.

    ``commit_primary`` re-checks all of this per unit; this preflight only lets the driver refuse
    before scheduling work. Returns the per-call reservation of each paid route.
    """
    paid = contract.get("paid")
    if not isinstance(paid, dict):
        raise DriverError("replay_contract.paid is missing")
    if paid.get("authorization_fingerprint") != authorization.fingerprint:
        raise DriverError("freeze does not bind this authorization record")
    reservations = paid.get("reservation_usd")
    if not isinstance(reservations, dict) or set(reservations) != {r for _, r in PAID_MODELS}:
        raise DriverError("freeze needs a reservation_usd dict for both paid routes")
    bounds = paid.get("billing_upper_bounds")
    if not isinstance(bounds, dict) or set(bounds) != set(reservations):
        raise DriverError("freeze lacks verified per-route billing_upper_bounds")
    out: dict[str, Decimal] = {}
    for route, minimum_input, minimum_output, minimum_rates in (
        ("typesafe_jev", 64000, 0, (Decimal("0.042"), Decimal("0"))),
        ("openrouter_deepseek", 1048576, 4096, (Decimal("0.20"), Decimal("0.60"))),
    ):
        try:
            require_route(route, authorization)
        except AuthorizationError as exc:
            raise DriverError(f"{route}: {exc}") from exc
        rule = bounds[route]
        if not isinstance(rule, dict) or rule.get("verified") is not True:
            raise DriverError(f"{route}: billing bound has not been verified")
        if not isinstance(rule.get("evidence"), str) or not rule["evidence"].strip():
            raise DriverError(f"{route}: billing bound has no evidence")
        input_max, output_max = rule.get("input_tokens_max"), rule.get("output_tokens_max")
        if (
            type(input_max) is not int
            or input_max < minimum_input
            or type(output_max) is not int
            or output_max < minimum_output
        ):
            raise DriverError(f"{route}: billing token maxima are not conservative")
        try:
            rates = [
                Decimal(str(rule[key]))
                for key in ("input_usd_per_million", "output_usd_per_million", "fees_upper_usd")
            ]
            reserve = Decimal(str(reservations[route]))
        except (KeyError, InvalidOperation, ValueError, TypeError) as exc:
            raise DriverError(f"{route}: invalid billing bound or reservation") from exc
        if any(not v.is_finite() or v < 0 for v in rates) or not reserve.is_finite():
            raise DriverError(f"{route}: invalid billing amount")
        if rates[0] <= 0 or rates[0] < minimum_rates[0] or rates[1] < minimum_rates[1]:
            raise DriverError(f"{route}: frozen rates below conservative published references")
        upper = (Decimal(input_max) * rates[0] + Decimal(output_max) * rates[1]) / Decimal(
            1_000_000
        ) + rates[2]
        if reserve < upper:
            raise DriverError(f"{route}: per-call reservation below verified upper bound")
        out[route] = reserve
    config_sha = _sha256_bytes(ledger_config_text.encode("utf-8"))
    if paid.get("ledger_config_sha256") != config_sha:
        raise DriverError("budget ledger configuration does not match the freeze")
    if json.loads(ledger_config_text).get("authorization_fingerprint") != (
        authorization.fingerprint
    ):
        raise DriverError("budget ledger was created for another authorization record")
    return out


def resolve_seals(
    handoff_path: Path,
    run_dir: Path,
    manifest: Mapping[str, Any],
    requested: Sequence[str] | None,
) -> tuple[dict[str, str], tuple[str, ...]]:
    """Seal digests of sealed trajectories, cross-checked against the seal.json bytes.

    The checkpoint's ``seal_file_sha256`` is the independently retained anchor; it must equal the
    SHA-256 of the raw seal bytes. Returns (seals, skipped-unsealed trajectory ids).
    """
    try:
        handoff = json.loads(Path(handoff_path).read_bytes())
    except (OSError, ValueError) as exc:
        raise DriverError("handoff checkpoint is unreadable") from exc
    entries = handoff.get("trajectories") if isinstance(handoff, dict) else None
    if not isinstance(entries, dict):
        raise DriverError("handoff checkpoint has no trajectories")
    anchors = manifest["replay_contract"]["anchor_lessons"]
    bindings = manifest.get("trajectory_specs") or {}
    if requested:
        for tid in requested:
            if tid not in anchors:
                raise DriverError(f"{tid} has no anchors in the freeze")
            status = (entries.get(tid) or {}).get("status")
            if status not in SEALED_STATUSES:
                raise DriverError(f"{tid} is not sealed in the handoff (status {status!r})")
        chosen = list(dict.fromkeys(requested))
        skipped: tuple[str, ...] = ()
    else:
        chosen = sorted(
            t for t in anchors if (entries.get(t) or {}).get("status") in SEALED_STATUSES
        )
        skipped = tuple(sorted(set(anchors) - set(chosen)))
    seals: dict[str, str] = {}
    for tid in chosen:
        entry = entries[tid]
        retained = entry.get("seal_file_sha256")
        if not isinstance(retained, str) or not _HEX64.fullmatch(retained):
            raise DriverError(f"{tid}: handoff has no retained seal_file_sha256")
        if entry.get("spec_sha256") is not None and entry.get("spec_sha256") != bindings.get(tid):
            raise DriverError(f"{tid}: handoff spec digest differs from the freeze binding")
        seal_path = TrajectoryLayout(run_dir, tid).seal_path
        try:
            actual = _sha256_bytes(seal_path.read_bytes())
        except OSError as exc:
            raise DriverError(f"{tid}: seal.json is unreadable") from exc
        if actual != retained:
            raise DriverError(f"{tid}: seal.json bytes differ from the retained seal digest")
        seals[tid] = retained
    return seals, skipped


@dataclass(frozen=True, slots=True)
class ReplayUnit:
    trajectory_id: str
    lesson_index: int
    seal_sha256: str


@dataclass(frozen=True)
class ReplayPlan:
    freeze_manifest: Path
    freeze_sha256: str
    manifest: Mapping[str, Any]
    run_dir: Path
    out_dir: Path
    trajectories: tuple[str, ...]
    seals: Mapping[str, str] = field(default_factory=dict)
    skipped_unsealed: tuple[str, ...] = ()

    @property
    def contract(self) -> Mapping[str, Any]:
        return self.manifest["replay_contract"]

    def anchors(self, tid: str) -> tuple[int, ...]:
        return tuple(sorted(self.contract["anchor_lessons"][tid]))

    def units(self) -> list[ReplayUnit]:
        return [
            ReplayUnit(tid, k, self.seals[tid])
            for tid in self.trajectories
            for k in self.anchors(tid)
        ]

    def layout(self, tid: str) -> TrajectoryLayout:
        return TrajectoryLayout(self.run_dir, tid)

    def prediction_path(self, tid: str, lesson: int) -> Path:
        return self.out_dir / "predictions" / tid / f"L{lesson:03d}.json"

    def evaluation_path(self, tid: str, lesson: int) -> Path:
        return self.out_dir / "evaluations" / tid / f"L{lesson:03d}.json"

    @property
    def cache_dir(self) -> Path:
        return self.out_dir / "cache"

    @property
    def commit_index(self) -> Path:
        return self.out_dir / "predictions" / "commit_index.jsonl"

    @property
    def evaluation_index(self) -> Path:
        return self.out_dir / "evaluations" / "evaluation_index.jsonl"


def build_plan(
    *,
    freeze_manifest: Path,
    freeze_sha256: str,
    run_dir: Path,
    out_dir: Path,
    handoff: Path | None,
    trajectories: Sequence[str] | None,
    require_seals: bool,
) -> ReplayPlan:
    manifest = load_freeze(freeze_manifest, freeze_sha256)
    anchors = manifest["replay_contract"]["anchor_lessons"]
    if require_seals:
        if handoff is None:
            raise DriverError("--handoff is required")
        seals, skipped = resolve_seals(handoff, run_dir, manifest, trajectories)
        chosen = tuple(seals)
    else:
        for tid in trajectories or ():
            if tid not in anchors:
                raise DriverError(f"{tid} has no anchors in the freeze")
        seals, skipped = {}, ()
        chosen = tuple(trajectories) if trajectories else tuple(sorted(anchors))
    return ReplayPlan(
        freeze_manifest=Path(freeze_manifest),
        freeze_sha256=freeze_sha256,
        manifest=manifest,
        run_dir=Path(run_dir),
        out_dir=Path(out_dir),
        trajectories=chosen,
        seals=seals,
        skipped_unsealed=skipped,
    )


def open_ledger(path: Path, authorization: AuthorizationRecord, run_id: str) -> FseBudgetLedger:
    return FseBudgetLedger(
        Path(path), policy=load_budget_policy(), authorization=authorization, run_id=run_id
    )


def probe_ledger_config(authorization: AuthorizationRecord) -> str:
    """The configuration a new ledger would freeze, computed in a throwaway directory."""
    with tempfile.TemporaryDirectory() as scratch:
        return open_ledger(Path(scratch) / "probe.sqlite3", authorization, "probe")._config_text


# ------------------------------------------------------------------------------------ transports


class RecordingTransport:
    """Wraps a non-HTTPS transport and records which routes were actually posted."""

    def __init__(self, inner: Transport) -> None:
        self.inner = inner
        self.posted_urls: list[str] = []

    def post(self, url: str, body: bytes, headers: Mapping[str, str]) -> TransportReply:
        self.posted_urls.append(url)
        return self.inner.post(url, body, headers)


class SyntheticReplyTransport:
    """TEST ONLY: deterministic, well-formed provider replies; refused for non-test manifests."""

    def __init__(self, subjects: Sequence[str]) -> None:
        self.subjects = tuple(subjects)
        self.jev_model = fse_jev_route().model
        deepseek = load_deepseek_route(REPO_ROOT / "configs/fse/providers_v1.json")
        self.deepseek_model = deepseek.expected_reply_model
        self.deepseek_provider = deepseek.expected_reply_provider

    def _value(self, body: bytes, sid: str) -> float:
        return int(_sha256_bytes(body + sid.encode("utf-8"))[:6], 16) / 0xFFFFFF

    def post(self, url: str, body: bytes, headers: Mapping[str, str]) -> TransportReply:
        if url == ENDPOINTS["typesafe_jev"][0]:
            doc: dict[str, Any] = {
                "model": self.jev_model,
                "answers": {
                    JEV_QUESTION_PREFIX + sid: {"type": "noul", "noul": self._value(body, sid)}
                    for sid in self.subjects
                },
                "usage": {"input_tokens": 1000, "output_tokens": 0},
            }
        elif url == ENDPOINTS["openrouter_deepseek"][0]:
            content = {
                "predictions": [
                    {"subject_id": sid, "error_probability": self._value(body, sid)}
                    for sid in self.subjects
                ]
            }
            doc = {
                "id": "synthetic",
                "model": self.deepseek_model,
                "provider": self.deepseek_provider,
                "choices": [
                    {
                        "finish_reason": "stop",
                        "message": {"role": "assistant", "content": json.dumps(content)},
                    }
                ],
                "usage": {"prompt_tokens": 1000, "completion_tokens": 50, "cost": 0.0001},
            }
        else:
            raise ValueError("synthetic transport: unknown endpoint")
        return TransportReply(status=200, body=json.dumps(doc).encode("utf-8"))


def synthetic_transport_factory(plan: ReplayPlan) -> TransportFactory:
    if plan.manifest.get("test_only") is not True:
        raise DriverError("--transport mock is restricted to test_only manifests")

    def factory(ledger: FseBudgetLedger, unit: ReplayUnit) -> Transport:
        spec = json.loads(plan.layout(unit.trajectory_id).spec_path.read_bytes())
        return SyntheticReplyTransport(tuple(spec["eligible_subjects"]))

    return factory


# ---------------------------------------------------------------------------------------- commit


@dataclass
class CommitSummary:
    units: int = 0
    committed_new: int = 0
    reused: int = 0
    failed: int = 0
    not_started: int = 0
    stopped: bool = False
    stop_reason: str | None = None
    failures: list[dict[str, Any]] = field(default_factory=list)

    def as_dict(self) -> dict[str, Any]:
        return {
            "units": self.units,
            "committed_new": self.committed_new,
            "reused": self.reused,
            "failed": self.failed,
            "not_started": self.not_started,
            "stopped_on_refusal": self.stopped,
            "stop_reason": self.stop_reason,
            "failures": self.failures,
        }


def _route_details(
    body: Mapping[str, Any], transport: Transport, reused: bool
) -> dict[str, dict[str, Any]]:
    details: dict[str, dict[str, Any]] = {}
    paid = body.get("paid_requests") or {}
    for model, route in PAID_MODELS:
        entry = paid.get(model) or {}
        key = entry.get("request_key")
        observation = entry.get("transport_observation")
        if reused:
            from_cache = None  # no paid call was made by this run; the commit already existed
        elif isinstance(transport, LedgerBoundHttpsTransport):
            from_cache = key not in transport.observations
        elif isinstance(transport, RecordingTransport):
            from_cache = ENDPOINTS[route][0] not in transport.posted_urls
        else:
            from_cache = None
        details[model] = {
            "route": route,
            "request_key": key,
            "usage": entry.get("usage"),
            "from_cache": from_cache,
            "latency_seconds": (observation or {}).get("wall_seconds"),
            "http_status": (observation or {}).get("http_status"),
            "latency_measurement": (observation or {}).get("measurement"),
        }
    return details


@dataclass
class _CommitContext:
    plan: ReplayPlan
    authorization: AuthorizationRecord
    ledger: FseBudgetLedger
    transport_factory: TransportFactory
    transport_label: str
    max_retries: int
    backoff_s: float
    sleep: Callable[[float], None]
    index: JsonlAppender
    stop: threading.Event
    lesson_one_lock: threading.Lock
    log: Callable[[str], None]


def _is_retryable(exc: BaseException) -> bool:
    if isinstance(exc, AttemptBlocked):
        # Only an attempt still OPEN (in flight in another worker) may resolve by itself.
        return "is OPEN;" in str(exc)
    return not isinstance(exc, _NON_RETRYABLE)


_RECONCILE_EVIDENCE = (
    "D-36: provider-reported usage.cost_usd={exact} returned by OpenRouter for this request "
    "(stored in the ledger usage of the settle event); frozen paid_ledger.settle rejects costs "
    "with more than 9 decimal places and booked UNKNOWN_COST at the full reservation. Settled at "
    "the reported charge rounded UP to 1e-9 USD ({rounded}). Provider-reported, not an invoice."
)


def reconcile_reported_cost(ledger: FseBudgetLedger, request_key: str) -> str | None:
    """Settle an UNKNOWN_COST row whose stored usage carries a provider-reported cost (D-36).

    Returns the settled amount, or None when the row is absent, not UNKNOWN_COST, or carries no
    reported cost (e.g. Jev, which reports none). Idempotent and safe under concurrent callers.
    """
    row = ledger.lookup(request_key)
    if row is None or row.get("status") != "UNKNOWN_COST":
        return None
    usage_raw = row.get("usage_json")
    usage = json.loads(usage_raw) if isinstance(usage_raw, str) and usage_raw else None
    cost = usage.get("cost_usd") if isinstance(usage, dict) else None
    if cost is None:
        return None
    exact = Decimal(str(cost))
    if not exact.is_finite() or exact < 0:
        return None
    rounded = format(exact.quantize(Decimal("0.000000001"), rounding=ROUND_CEILING), "f")
    try:
        ledger.reconcile_unknown_observed(
            request_key,
            observed_usd=rounded,
            evidence=_RECONCILE_EVIDENCE.format(exact=format(exact, "f"), rounded=rounded),
        )
    except ValueError:
        again = ledger.lookup(request_key)
        if again is not None and again.get("status") != "UNKNOWN_COST":
            return None  # another worker reconciled it first
        raise
    return rounded


def _reconcile_commit_body(ctx_ledger: FseBudgetLedger, body: Mapping[str, Any]) -> None:
    paid = body.get("paid_requests")
    if not isinstance(paid, Mapping):
        return
    for entry in paid.values():
        key = entry.get("request_key") if isinstance(entry, Mapping) else None
        if isinstance(key, str):
            reconcile_reported_cost(ctx_ledger, key)


def reconcile_existing_commits(plan: ReplayPlan, ledger: FseBudgetLedger) -> int:
    """Startup/finish pass over every committed prediction file of the plan (D-36)."""
    count = 0
    root = plan.out_dir / "predictions"
    for path in sorted(root.glob("*/L*.json")) if root.exists() else []:
        try:
            body = read_commit(path)
        except Exception:  # integrity problems surface elsewhere; never hide them here
            continue
        before = ledger.committed_usd()
        _reconcile_commit_body(ledger, body)
        if ledger.committed_usd() != before:
            count += 1
    return count


def _commit_unit(ctx: _CommitContext, unit: ReplayUnit) -> dict[str, Any]:
    plan = ctx.plan
    if ctx.stop.is_set():
        return {"status": "NOT_STARTED"}
    destination = plan.prediction_path(unit.trajectory_id, unit.lesson_index)
    started_utc, t0 = _now(), time.perf_counter()
    errors: list[str] = []
    row: dict[str, Any] = {
        "event": "commit",
        "trajectory_id": unit.trajectory_id,
        "lesson_index": unit.lesson_index,
        "freeze_sha256": plan.freeze_sha256,
        "trajectory_seal_sha256": unit.seal_sha256,
        "destination": str(destination),
        "transport": ctx.transport_label,
        "started_utc": started_utc,
    }
    attempts = 0
    while True:
        attempts += 1
        reused = destination.exists()
        try:
            transport = ctx.transport_factory(ctx.ledger, unit)
            if not isinstance(transport, LedgerBoundHttpsTransport):
                transport = RecordingTransport(transport)
            lock = ctx.lesson_one_lock if unit.lesson_index == 1 else contextlib.nullcontext()
            with lock:
                digest = commit_primary(
                    plan.layout(unit.trajectory_id),
                    lesson_index=unit.lesson_index,
                    freeze_manifest=plan.freeze_manifest,
                    freeze_sha256=plan.freeze_sha256,
                    seal_sha256=unit.seal_sha256,
                    destination=destination,
                    cache_path=plan.cache_dir,
                    authorization=ctx.authorization,
                    ledger=ctx.ledger,
                    transport=transport,
                )
            raw = destination.read_bytes()
            envelope = json.loads(raw)
            body = read_commit(destination)
            if envelope.get("sha256") != digest or body.get("phase") != "PRIMARY_COMPLETE":
                raise DriverError("returned digest differs from the committed file")
            row.update(
                status="COMMITTED",
                commit_sha256=digest,
                destination_file_sha256=_sha256_bytes(raw),
                commit_reused=reused,
                routes=_route_details(body, transport, reused),
                error=None,
            )
            _reconcile_commit_body(ctx.ledger, body)
            break
        except _FATAL as exc:
            ctx.stop.set()
            errors.append(_safe_message(exc))
            row.update(status="FAILED", fatal=True, error=_safe_message(exc))
            break
        except Exception as exc:  # every unit error is recorded, never hidden
            errors.append(_safe_message(exc))
            if _is_retryable(exc) and attempts <= ctx.max_retries and not ctx.stop.is_set():
                ctx.sleep(ctx.backoff_s * (2 ** (attempts - 1)))
                continue
            row.update(status="FAILED", fatal=False, error=_safe_message(exc))
            break
    row.update(
        attempts=attempts,
        attempt_errors=errors,
        ended_utc=_now(),
        wall_seconds=round(time.perf_counter() - t0, 6),
    )
    ctx.index.append(row)
    ctx.log(
        f"{unit.trajectory_id} L{unit.lesson_index:03d} {row['status']}"
        + (" (reused)" if row.get("commit_reused") else "")
        + (f" {row['error']}" if row.get("error") else "")
    )
    return row


def commit_units(
    plan: ReplayPlan,
    *,
    authorization: AuthorizationRecord,
    ledger: FseBudgetLedger,
    transport_factory: TransportFactory,
    transport_label: str = "custom",
    workers: int = 4,
    max_retries: int = 2,
    backoff_s: float = 5.0,
    sleep: Callable[[float], None] = time.sleep,
    log: Callable[[str], None] = _progress,
) -> CommitSummary:
    """Commit every unit of the plan. Existing valid commits are reused without paid calls."""
    if workers < 1 or max_retries < 0:
        raise DriverError("--workers must be >= 1 and --max-retries >= 0")
    ctx = _CommitContext(
        plan=plan,
        authorization=authorization,
        ledger=ledger,
        transport_factory=transport_factory,
        transport_label=transport_label,
        max_retries=max_retries,
        backoff_s=backoff_s,
        sleep=sleep,
        index=JsonlAppender(plan.commit_index),
        stop=threading.Event(),
        lesson_one_lock=threading.Lock(),
        log=log,
    )
    units = plan.units()
    summary = CommitSummary(units=len(units))
    reconciled = reconcile_existing_commits(plan, ledger)
    if reconciled:
        log(f"D-36: reconciled {reconciled} existing commit(s) with provider-reported cost")
    with ThreadPoolExecutor(max_workers=workers) as pool:
        rows = list(pool.map(lambda u: _commit_unit(ctx, u), units))
    for unit, row in zip(units, rows, strict=True):
        if row["status"] == "NOT_STARTED":
            summary.not_started += 1
        elif row["status"] == "COMMITTED":
            if row["commit_reused"]:
                summary.reused += 1
            else:
                summary.committed_new += 1
        else:
            summary.failed += 1
            summary.failures.append(
                {
                    "trajectory_id": unit.trajectory_id,
                    "lesson_index": unit.lesson_index,
                    "error": row.get("error"),
                    "fatal": row.get("fatal", False),
                }
            )
            if row.get("fatal") and summary.stop_reason is None:
                summary.stop_reason = row.get("error")
    summary.stopped = ctx.stop.is_set()
    return summary


def dry_run_report(
    plan: ReplayPlan,
    *,
    reservations: Mapping[str, Decimal],
    ledger: FseBudgetLedger | None,
    workers: int,
) -> dict[str, Any]:
    """Planned units and a conservative budget projection. Makes no provider call."""
    units = plan.units()
    pending = [
        u for u in units if not plan.prediction_path(u.trajectory_id, u.lesson_index).exists()
    ]
    per_unit = sum(reservations.values(), Decimal(0))
    policy = load_budget_policy()
    jev_component = policy.route_components["typesafe_jev"]
    projection: dict[str, Any] = {
        "pending_units": len(pending),
        "reservation_per_unit_usd": {r: str(v) for r, v in reservations.items()},
        "conservative_reservation_total_usd": str(per_unit * len(pending)),
        "jev_unknown_cost_hold_usd": str(reservations["typesafe_jev"] * len(pending)),
        "deepseek_peak_open_reservations_usd": str(
            reservations["openrouter_deepseek"] * min(workers, len(pending))
        ),
    }
    if ledger is not None:
        remaining = {component: ledger.remaining_usd(component) for component in policy.components}
        projection["ledger_remaining_usd"] = remaining
        projection["ledger_committed_usd"] = ledger.committed_usd()
        projection["ledger_chain_ok"] = ledger.verify_chain().ok
        projection["open_reservations"] = len(ledger.open_reservations())
        projection["jev_budget_feasible"] = Decimal(
            projection["jev_unknown_cost_hold_usd"]
        ) <= Decimal(remaining[jev_component])
    return {
        "mode": "dry-run",
        "freeze_sha256": plan.freeze_sha256,
        "trajectories": {
            tid: {"anchors": len(plan.anchors(tid)), "seal_file_sha256": plan.seals.get(tid)}
            for tid in plan.trajectories
        },
        "skipped_unsealed": list(plan.skipped_unsealed),
        "planned_units": len(units),
        "budget_projection": projection,
    }


# -------------------------------------------------------------------------------------- evaluate


def retained_digest(rows: Sequence[Mapping[str, Any]], tid: str, lesson: int) -> str:
    """The commit digest retained in the index; conflicting retained digests fail closed."""
    digests = {
        str(r.get("commit_sha256"))
        for r in rows
        if r.get("trajectory_id") == tid
        and r.get("lesson_index") == lesson
        and r.get("status") == "COMMITTED"
    }
    if not digests:
        raise DriverError(f"{tid} L{lesson:03d}: no retained commit digest in commit_index")
    if len(digests) != 1:
        raise DriverError(f"{tid} L{lesson:03d}: conflicting retained commit digests")
    return digests.pop()


def _trajectory_ready(
    plan: ReplayPlan, tid: str, rows: Sequence[Mapping[str, Any]]
) -> tuple[dict[int, str], list[str]]:
    digests: dict[int, str] = {}
    problems: list[str] = []
    for lesson in plan.anchors(tid):
        path = plan.prediction_path(tid, lesson)
        if not path.exists():
            problems.append(f"L{lesson:03d}: no committed prediction")
            continue
        try:
            body = read_commit(path)
            envelope = json.loads(path.read_bytes())
            digest = retained_digest(rows, tid, lesson)
        except (ValueError, DriverError) as exc:
            problems.append(f"L{lesson:03d}: {exc}")
            continue
        if body.get("phase") != "PRIMARY_COMPLETE":
            problems.append(f"L{lesson:03d}: commit is not PRIMARY_COMPLETE")
        elif envelope.get("sha256") != digest:
            problems.append(f"L{lesson:03d}: file digest differs from the retained digest")
        else:
            digests[lesson] = digest
    return digests, problems


def evaluate_trajectories(
    plan: ReplayPlan, *, log: Callable[[str], None] = _progress
) -> dict[str, Any]:
    """Evaluate only trajectories whose every anchor has a retained, verified commit."""
    rows = read_jsonl(plan.commit_index)
    existing = read_jsonl(plan.evaluation_index)
    indexed = {
        (r.get("trajectory_id"), r.get("lesson_index"), r.get("evaluation_sha256"))
        for r in existing
    }
    appender = JsonlAppender(plan.evaluation_index)
    report: dict[str, Any] = {"evaluated": {}, "refused": {}}
    for tid in plan.trajectories:
        digests, problems = _trajectory_ready(plan, tid, rows)
        if problems:
            report["refused"][tid] = problems
            log(f"{tid} REFUSED: {len(problems)} anchor(s) not committed/verified")
            continue
        created = 0
        for lesson in plan.anchors(tid):
            result = evaluate_primary(
                plan.layout(tid),
                lesson_index=lesson,
                freeze_manifest=plan.freeze_manifest,
                freeze_sha256=plan.freeze_sha256,
                seal_sha256=plan.seals[tid],
                prediction_path=plan.prediction_path(tid, lesson),
                prediction_sha256=digests[lesson],
            )
            body_text = json.dumps(result, sort_keys=True, separators=(",", ":"), allow_nan=False)
            digest = _sha256_bytes(body_text.encode("utf-8"))
            document = {"format": EVALUATION_FORMAT, "body": result, "sha256": digest}
            data = (canonical_json(document) + "\n").encode("utf-8")
            path = plan.evaluation_path(tid, lesson)
            if write_once(path, data):
                created += 1
            if (tid, lesson, digest) not in indexed:
                appender.append(
                    {
                        "trajectory_id": tid,
                        "lesson_index": lesson,
                        "prediction_sha256": digests[lesson],
                        "evaluation_sha256": digest,
                        "file_sha256": _sha256_bytes(data),
                        "path": str(path),
                        "at_utc": _now(),
                        "concordance": {
                            model: {"value": m.get("value"), "pairs": m.get("pairs")}
                            for model, m in result["concordance"].items()
                        },
                    }
                )
                indexed.add((tid, lesson, digest))
        report["evaluated"][tid] = {"anchors": len(digests), "created": created}
        log(f"{tid} EVALUATED {len(digests)} anchors ({created} new)")
    return report


# ---------------------------------------------------------------------------------------- status


def _valid_commit(path: Path) -> dict[str, Any] | None:
    if not path.exists():
        return None
    try:
        body = read_commit(path)
    except ValueError:
        return None
    return body if body.get("phase") == "PRIMARY_COMPLETE" else None


def status_report(plan: ReplayPlan, *, ledger: FseBudgetLedger | None) -> dict[str, Any]:
    rows = read_jsonl(plan.commit_index)
    latest: dict[tuple[str, int], Mapping[str, Any]] = {}
    for row in rows:
        latest[(str(row.get("trajectory_id")), int(row.get("lesson_index", 0)))] = row
    trajectories: dict[str, Any] = {}
    keys: dict[str, set[str]] = {route: set() for _, route in PAID_MODELS}
    for tid in plan.trajectories:
        counts = {"expected": 0, "committed": 0, "evaluated": 0, "failed": 0}
        for lesson in plan.anchors(tid):
            counts["expected"] += 1
            body = _valid_commit(plan.prediction_path(tid, lesson))
            if body is not None:
                counts["committed"] += 1
                for model, route in PAID_MODELS:
                    key = ((body.get("paid_requests") or {}).get(model) or {}).get("request_key")
                    if isinstance(key, str):
                        keys[route].add(key)
            elif (latest.get((tid, lesson)) or {}).get("status") == "FAILED":
                counts["failed"] += 1
            if plan.evaluation_path(tid, lesson).exists():
                counts["evaluated"] += 1
        trajectories[tid] = counts
    report: dict[str, Any] = {"trajectories": trajectories}
    if ledger is not None:
        policy = load_budget_policy()
        routes: dict[str, Any] = {}
        for _, route in PAID_MODELS:
            tally: dict[str, Any] = {}
            for key in sorted(keys[route]):
                entry = ledger.lookup(key)
                status = "MISSING" if entry is None else str(entry["status"])
                bucket = tally.setdefault(
                    status, {"calls": 0, "reserved_usd": Decimal(0), "settled_usd": Decimal(0)}
                )
                bucket["calls"] += 1
                if entry is not None:
                    bucket["reserved_usd"] += Decimal(str(entry["reserved_usd"]))
                    if entry.get("settled_usd") is not None:
                        bucket["settled_usd"] += Decimal(str(entry["settled_usd"]))
            component = policy.route_components[route]
            routes[route] = {
                "component": component,
                "committed_usd": ledger.committed_usd(component),
                "remaining_usd": ledger.remaining_usd(component),
                "replay_calls_by_status": {
                    status: {
                        "calls": b["calls"],
                        "reserved_usd": str(b["reserved_usd"]),
                        "settled_usd": str(b["settled_usd"]),
                    }
                    for status, b in sorted(tally.items())
                },
                "unknown_cost_at_risk_usd": str(
                    tally.get("UNKNOWN_COST", {}).get("reserved_usd", Decimal(0))
                ),
            }
        report["ledger"] = {
            "path": str(ledger.path),
            "chain_ok": ledger.verify_chain().ok,
            "committed_usd_total": ledger.committed_usd(),
            "open_reservations": ledger.open_reservations(),
            "routes": routes,
        }
    return report


# ---------------------------------------------------------------------------------------- export


def _competition_ranks(scores: Mapping[str, float]) -> dict[str, int]:
    """Rank 1 = highest score (risk); ties share the best rank; no identifier tie-break."""
    values = list(scores.values())
    return {sid: 1 + sum(1 for v in values if v > s) for sid, s in scores.items()}


def _model_scores(predictions: Mapping[str, Any], model: str) -> Mapping[str, float]:
    if model == "P_FULL":
        return predictions["P_FULL"]["risk_by_subject"]
    return predictions[model]


def _int_or_none(value: object) -> int | None:
    return value if type(value) is int and value >= 0 else None


def _reply_token_details(store: ResponseStore, key: str) -> dict[str, Any]:
    """Reasoning/cached tokens and HTTP status from the stored raw reply (lenient, read-only)."""
    out: dict[str, Any] = {
        "reasoning_tokens": None,
        "cached_input_tokens": None,
        "http_status": None,
        "reply_sha256": None,
    }
    try:
        record = store.load_record(key)
        if record is None:
            return out
        out["http_status"] = record.get("http_status")
        out["reply_sha256"] = record.get("reply_sha256")
        doc = json.loads(store.read_reply(str(record["reply_sha256"])))
    except (OSError, ValueError, KeyError, TypeError, StoreIntegrityError):
        return out
    usage = doc.get("usage") if isinstance(doc, dict) else None
    if isinstance(usage, dict):
        completion = usage.get("completion_tokens_details")
        prompt = usage.get("prompt_tokens_details")
        out["reasoning_tokens"] = _int_or_none(usage.get("reasoning_tokens")) or (
            _int_or_none(completion.get("reasoning_tokens"))
            if isinstance(completion, dict)
            else None
        )
        out["cached_input_tokens"] = _int_or_none(usage.get("cache_read_input_tokens")) or (
            _int_or_none(prompt.get("cached_tokens")) if isinstance(prompt, dict) else None
        )
    return out


def _write_table(directory: Path, name: str, columns: Sequence[str], rows: list[dict]) -> None:
    buffer = io.StringIO()
    writer = csv.DictWriter(buffer, fieldnames=list(columns), lineterminator="\n")
    writer.writeheader()
    for row in rows:
        writer.writerow({c: "" if row.get(c) is None else row.get(c) for c in columns})
    atomic_write_text(directory / f"{name}.csv", buffer.getvalue())
    atomic_write_text(
        directory / f"{name}.jsonl",
        "".join(json.dumps(row, sort_keys=True, ensure_ascii=False) + "\n" for row in rows),
    )


def export_tables(plan: ReplayPlan) -> dict[str, Any]:
    """Flat analysis tables from committed predictions only (read-only on trajectories)."""
    rows_index = read_jsonl(plan.commit_index)
    first_commit: dict[tuple[str, int], Mapping[str, Any]] = {}
    for row in rows_index:
        if row.get("status") == "COMMITTED" and not row.get("commit_reused"):
            first_commit.setdefault((row["trajectory_id"], row["lesson_index"]), row)
    store = ResponseStore(plan.cache_dir)
    prediction_rows: list[dict[str, Any]] = []
    paid_rows: list[dict[str, Any]] = []
    exported = 0
    for tid in plan.trajectories:
        spec = json.loads(plan.layout(tid).spec_path.read_bytes())
        for lesson in plan.anchors(tid):
            body = _valid_commit(plan.prediction_path(tid, lesson))
            if body is None:
                continue
            if body.get("trajectory_id") != tid or body.get("prediction_lesson_index") != lesson:
                raise DriverError(f"{tid} L{lesson:03d}: commit identity mismatch")
            exported += 1
            predictions = body["predictions"]
            base = {
                "trajectory": tid,
                "cell": spec.get("cell"),
                "profile": spec.get("profile_key"),
                "calendar": spec.get("calendar"),
                "replicate": spec.get("replica"),
                "lesson_index": lesson,
                "elapsed_day": spec["elapsed_days"][lesson - 1],
            }
            for model in MODELS:
                scores = _model_scores(predictions, model)
                ranks = _competition_ranks(scores)
                semantics = SCORE_SEMANTICS[model]
                valid = semantics == "PROBABILITY"
                for sid in sorted(scores):
                    score = float(scores[sid])
                    prediction_rows.append(
                        {
                            **base,
                            "model": model,
                            "subject_id": sid,
                            "score": score,
                            "rank_within_anchor": ranks[sid],
                            "probability_or_null": score if valid else None,
                            "is_probability_valid": valid,
                            "score_semantics": semantics,
                        }
                    )
            created = first_commit.get((tid, lesson)) or {}
            for model, route in PAID_MODELS:
                entry = (body.get("paid_requests") or {}).get(model) or {}
                key = entry.get("request_key")
                usage = entry.get("usage") or {}
                observation = entry.get("transport_observation") or {}
                details = _reply_token_details(store, key) if isinstance(key, str) else {}
                route_row = (created.get("routes") or {}).get(model) or {}
                paid_rows.append(
                    {
                        "trajectory": tid,
                        "lesson": lesson,
                        "model": model,
                        "route": route,
                        "request_key": key,
                        "input_tokens": usage.get("input_tokens"),
                        "output_tokens": usage.get("output_tokens"),
                        "reasoning_tokens": details.get("reasoning_tokens"),
                        "cached_input_tokens": details.get("cached_input_tokens"),
                        "cost_usd_reported": usage.get("cost_usd"),
                        "from_cache": route_row.get("from_cache"),
                        "latency_seconds": observation.get("wall_seconds"),
                        "http_status": observation.get("http_status") or details.get("http_status"),
                        "reply_sha256": details.get("reply_sha256"),
                    }
                )
    tables = plan.out_dir / "tables"
    _write_table(tables, "predictions_long", PREDICTION_COLUMNS, prediction_rows)
    _write_table(tables, "paid_calls", PAID_CALL_COLUMNS, paid_rows)
    return {
        "tables_dir": str(tables),
        "anchors_exported": exported,
        "prediction_rows": len(prediction_rows),
        "paid_call_rows": len(paid_rows),
    }


# ------------------------------------------------------------------------------------------- CLI

DEFAULT_HANDOFF = Path(r"D:\BuildArticle_FSE\handoff\fse-100d-r2-v1\HANDOFF_FSE1.json")
DEFAULT_OUT = Path(r"D:\BuildArticle_FSE\handoff\fse-100d-r2-v1\fse2")


def _parser() -> argparse.ArgumentParser:
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--freeze-manifest", type=Path, required=True)
    common.add_argument("--freeze-sha256", required=True)
    common.add_argument("--handoff", type=Path, default=DEFAULT_HANDOFF)
    common.add_argument("--run-dir", type=Path, default=None, help="default: handoff run_directory")
    common.add_argument("--out", type=Path, default=DEFAULT_OUT)
    common.add_argument("--trajectories", nargs="+", default=None)
    common.add_argument("--authorization", type=Path, default=None)
    common.add_argument("--ledger", type=Path, default=None)
    common.add_argument("--run-id", default=None, help="ledger run id; default: manifest run_id")
    parser = argparse.ArgumentParser(description="FSE-2 replay driver (commit before evaluate)")
    sub = parser.add_subparsers(dest="command", required=True)
    commit = sub.add_parser("commit", parents=[common])
    commit.add_argument("--workers", type=int, default=4)
    commit.add_argument("--max-retries", type=int, default=2)
    commit.add_argument("--dry-run", action="store_true")
    commit.add_argument("--transport", choices=("https", "mock"), default="https")
    commit.add_argument("--timeout-s", type=float, default=120.0)
    sub.add_parser("evaluate", parents=[common])
    sub.add_parser("status", parents=[common])
    sub.add_parser("export", parents=[common])
    return parser


def _run_dir(args: argparse.Namespace) -> Path:
    if args.run_dir is not None:
        return args.run_dir
    try:
        handoff = json.loads(Path(args.handoff).read_bytes())
        return Path(handoff["run_directory"])
    except (OSError, ValueError, KeyError, TypeError) as exc:
        raise DriverError("--run-dir not given and handoff has no run_directory") from exc


def _authorization(args: argparse.Namespace, *, required: bool) -> AuthorizationRecord | None:
    if args.authorization is None:
        if required:
            raise DriverError("--authorization must be passed explicitly")
        return None
    record = load_authorization(args.authorization)
    if record is None:
        raise DriverError("authorization file does not exist")
    return record


def _emit(document: Mapping[str, Any]) -> None:
    print(json.dumps(document, indent=2, sort_keys=True, default=str), flush=True)


def _commit_command(args: argparse.Namespace, plan: ReplayPlan) -> int:
    authorization = _authorization(args, required=True)
    assert authorization is not None
    if args.ledger is None:
        raise DriverError("--ledger is required")
    run_id = args.run_id or plan.manifest.get("run_id")
    if not isinstance(run_id, str) or not run_id:
        raise DriverError("--run-id is required (manifest has no run_id)")
    mismatches = artifact_mismatches(plan.manifest)
    if mismatches:
        raise DriverError(f"frozen artefacts differ from the freeze: {mismatches}")
    if not plan.trajectories:
        raise DriverError("no sealed trajectories to replay")
    ledger_exists = Path(args.ledger).exists()
    if args.dry_run:
        ledger = open_ledger(args.ledger, authorization, run_id) if ledger_exists else None
        config_text = ledger._config_text if ledger else probe_ledger_config(authorization)
        reservations = validate_paid_contract(plan.contract, authorization, config_text)
        if args.transport == "mock":
            synthetic_transport_factory(plan)
        report = dry_run_report(
            plan, reservations=reservations, ledger=ledger, workers=args.workers
        )
        report["ledger_exists"] = ledger_exists
        report["transport"] = args.transport
        _emit(report)
        feasible = report["budget_projection"].get("jev_budget_feasible", True)
        return 0 if feasible else 3
    ledger = open_ledger(args.ledger, authorization, run_id)
    validate_paid_contract(plan.contract, authorization, ledger._config_text)
    if args.transport == "mock":
        factory = synthetic_transport_factory(plan)
    else:
        from buildarticle.longitudinal.wiring import load_env_file

        load_env_file(REPO_ROOT / ".env")
        missing = [name for name in _SECRET_ENV if not os.environ.get(name)]
        if missing:
            raise DriverError(f"missing provider credentials: {missing}")
        timeout = args.timeout_s

        def factory(led: FseBudgetLedger, unit: ReplayUnit) -> Transport:
            return LedgerBoundHttpsTransport(led, timeout_s=timeout)

    with exclusive_driver_lock(plan.out_dir):
        summary = commit_units(
            plan,
            authorization=authorization,
            ledger=ledger,
            transport_factory=factory,
            transport_label=args.transport,
            workers=args.workers,
            max_retries=args.max_retries,
        )
    _emit(summary.as_dict())
    if summary.stopped:
        return 3
    return 1 if summary.failed or summary.not_started else 0


def main(argv: Sequence[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    try:
        run_dir = _run_dir(args)
        needs_seals = args.command in ("commit", "evaluate")
        plan = build_plan(
            freeze_manifest=args.freeze_manifest,
            freeze_sha256=args.freeze_sha256,
            run_dir=run_dir,
            out_dir=args.out,
            handoff=args.handoff,
            trajectories=args.trajectories,
            require_seals=needs_seals,
        )
        if args.command == "commit":
            return _commit_command(args, plan)
        if args.command == "evaluate":
            if not plan.trajectories:
                raise DriverError("no sealed trajectories to evaluate")
            with exclusive_driver_lock(plan.out_dir):
                report = evaluate_trajectories(plan)
            _emit(report)
            return 1 if report["refused"] else 0
        if args.command == "status":
            ledger = None
            authorization = _authorization(args, required=False)
            if args.ledger is not None and authorization is not None:
                if not Path(args.ledger).exists():
                    raise DriverError("--ledger does not exist")
                run_id = args.run_id or plan.manifest.get("run_id") or "status"
                ledger = open_ledger(args.ledger, authorization, str(run_id))
            _emit(status_report(plan, ledger=ledger))
            return 0
        with exclusive_driver_lock(plan.out_dir):
            _emit(export_tables(plan))
        return 0
    except (DriverError, AuthorizationError, LedgerConfigurationError) as exc:
        _emit({"error": _safe_message(exc)})
        return 2
