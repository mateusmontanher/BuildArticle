"""Fail-closed access for V0: authorization, pinned inputs, the validation population only.

Order of operations (:func:`open_inputs`):

1. the V0 authorization manifest must authorize LOCAL processing of PROJECT_VALIDATION records
   and outcomes (external inference and training use are separate gates);
2. every pinned input is verified by physical SHA-256 before it is parsed;
3. the C1 contract, the P30 policy and the frozen C2 parameters are re-verified;
4. the validation population is resolved at student level from ``split-v1.csv`` and at event
   level from the G1 validation event index (no outcome column) BEFORE any provider block is
   decoded; the PROJECT_TEST index is never opened;
5. provider blocks are selected by event id and student before any label is interpreted
   (:func:`buildarticle.data.c064.g6.reader.project_blocks`): bytes of training and test
   students are physically streamed but never decoded.

Application-level protection only (same regime as G1/G6/C2): no filesystem permission changes.
"""

from __future__ import annotations

import csv
import gzip
import hashlib
import json
import sqlite3
from collections import Counter
from collections.abc import Iterator
from contextlib import ExitStack
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Final

from buildarticle.data.c064 import outcome_guard
from buildarticle.data.c064.g6.reader import Event, project_blocks
from buildarticle.data.c064.g6.source import _blocks
from buildarticle.data.c2 import access as c2_access
from buildarticle.data.v0 import contract as v0

ROOT = Path(__file__).resolve().parents[4]


class AccessError(PermissionError):
    """A V0 input or authorization failed verification; nothing downstream may run."""


def sha256_file(path: Path) -> str:
    with path.open("rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()


def canonical(value: object) -> str:
    return json.dumps(
        value, sort_keys=True, ensure_ascii=False, separators=(",", ":"), allow_nan=False
    )


# --------------------------------------------------------------------------- authorization


@dataclass(frozen=True, slots=True)
class Authorization:
    local_processing: bool
    external_inference: bool
    training_use: bool
    test_access: bool
    fingerprint: str
    document: dict[str, Any]


def authorization_fingerprint(doc: dict[str, Any]) -> str:
    body = {k: v for k, v in doc.items() if k != "fingerprint"}
    return hashlib.sha256(canonical(body).encode("utf-8")).hexdigest()


def load_authorization(root: Path = ROOT) -> Authorization:
    path = root / v0.AUTHORIZATION
    if not path.is_file():
        raise AccessError("V0 validation processing is not authorized (manifest missing)")
    doc = json.loads(path.read_text(encoding="utf-8"))
    fingerprint = authorization_fingerprint(doc)
    scope = doc.get("scope", {})
    if (
        doc.get("schema") != "v0-validation-authorization-v1"
        or doc.get("fingerprint") != fingerprint
        or doc.get("population") != v0.PROJECT_VALIDATION
        or scope.get("project_test_access") != "FORBIDDEN"
    ):
        raise AccessError("invalid V0 authorization manifest")
    local = scope.get("local_validation_processing") == "AUTHORIZED"
    if not local:
        raise AccessError("local PROJECT_VALIDATION processing is not authorized")
    return Authorization(
        local_processing=local,
        external_inference=scope.get("external_inference")
        in ("AUTHORIZED", "AUTHORIZED_CONDITIONAL"),
        training_use=scope.get("training_use_of_validation") == "AUTHORIZED",
        test_access=False,
        fingerprint=fingerprint,
        document=doc,
    )


# --------------------------------------------------------------------------- pinned inputs


def verify_pinned(root: Path = ROOT) -> dict[str, str]:
    observed: dict[str, str] = {}
    for rel, expected in v0.PINNED_INPUTS.items():
        path = root / rel
        if not path.is_file():
            raise AccessError(f"missing pinned input {rel}")
        digest = sha256_file(path)
        if digest != expected:
            raise AccessError(f"fingerprint mismatch for {rel}")
        observed[rel] = digest
    return observed


@dataclass(frozen=True, slots=True)
class FrozenParameters:
    """PROJECT_TRAIN-derived preprocessing parameters, recovered from C2 (never refitted)."""

    pi_train: float
    pi_train_errors: int
    pi_train_outcomes: int
    t_fill: float
    v_fill: float
    negative_duration_fill: float
    m: float
    h: float

    def document(self) -> dict[str, Any]:
        return {
            "pi_train": self.pi_train,
            "pi_train_errors": self.pi_train_errors,
            "pi_train_outcomes": self.pi_train_outcomes,
            "t_fill_train_median": self.t_fill,
            "v_fill_train_mean": self.v_fill,
            "negative_duration_fill_train_mean": self.negative_duration_fill,
            "negative_duration_fill_fraction": (
                f"{v0.DURATION_SUM_SECONDS}/{v0.DURATION_VALID_DENOMINATOR}"
            ),
            "prior_strength_m": self.m,
            "half_life_days": self.h,
            "prior_variant_validation": "GLOBAL_TRAIN_PRIOR (no validation LOSO prior)",
            "source": "data/manifests/c2_dataset_manifest_v1.json + C2 store preprocessing",
        }


def load_frozen_parameters(root: Path = ROOT, *, verify_store: bool = True) -> FrozenParameters:
    manifest = json.loads((root / "data/manifests/c2_dataset_manifest_v1.json").read_text("utf-8"))
    pre = manifest["preprocessing"]
    if (
        manifest["status"] != "C2_COMPLETE"
        or tuple(manifest["model_features"]) != v0.MODEL_FEATURES
        or manifest["store"]["logical_sha256"] != v0.C2_LOGICAL["logical_sha256"]
        or (pre["pi_train_errors"], pre["pi_train_outcomes"])
        != (v0.PI_TRAIN_ERRORS, v0.PI_TRAIN_OUTCOMES)
        or pre["pi_train"] != v0.PI_TRAIN
        or pre["t_imputation"]["fill_value"] != v0.T_FILL
        or pre["t_imputation"]["statistic"] != "median"
        or pre["v_imputation"]["fill_value"] != v0.V_FILL
        or pre["v_imputation"]["statistic"] != "mean"
        or (pre["prior_strength_m"], pre["half_life_days"]) != (v0.DEFAULT_M, v0.DEFAULT_H)
    ):
        raise AccessError("C2 manifest parameters differ from the frozen V0 contract")
    if c2_access.imputed_duration_seconds() != v0.NEGATIVE_DURATION_FILL:
        raise AccessError("C1.1 negative-duration constant drift")
    if verify_store:
        db = c2_access.connect_ro(root / v0.C2_STORE)
        try:
            meta = dict(db.execute("SELECT key, value FROM metadata"))
            stored = {
                k: json.loads(v) for k, v in db.execute("SELECT key, value FROM preprocessing")
            }
        finally:
            db.close()
        if (
            meta.get("status") != "COMPLETE"
            or any(meta.get(k) != v for k, v in v0.C2_LOGICAL.items())
            or stored["pi_train"] != v0.PI_TRAIN
            or stored["t_imputation"]["fill_value"] != v0.T_FILL
            or stored["v_imputation"]["fill_value"] != v0.V_FILL
        ):
            raise AccessError("frozen C2 store preprocessing differs from the V0 contract")
    return FrozenParameters(
        v0.PI_TRAIN,
        v0.PI_TRAIN_ERRORS,
        v0.PI_TRAIN_OUTCOMES,
        v0.T_FILL,
        v0.V_FILL,
        v0.NEGATIVE_DURATION_FILL,
        v0.DEFAULT_M,
        v0.DEFAULT_H,
    )


# --------------------------------------------------------------------------- population


@dataclass(frozen=True, slots=True)
class EventMeta:
    event_id: str
    student_id: str
    item: str
    prompt_key: str
    provider: str
    session_type: str
    days: float
    order: int
    tie: bool
    replay_order: int


@dataclass(frozen=True, slots=True)
class Population:
    students: frozenset[str]
    events: dict[str, EventMeta]
    split_counts: dict[str, int]


G1_COLUMNS = (
    "event_id",
    "student_id",
    "canonical_item_hash",
    "prompt_key",
    "track",
    "original_split",
    "frozen_split",
    "session_type",
    "days",
    "original_event_order",
    "days_tie_with_previous",
)


def load_split(root: Path = ROOT) -> dict[str, str]:
    split: dict[str, str] = {}
    with (root / "data/manifests/split-v1.csv").open(encoding="utf-8", newline="") as handle:
        for row in csv.DictReader(handle):
            if row["track"] == v0.TRACK:
                if row["student_ref"] in split:
                    raise AccessError("duplicate split student")
                split[row["student_ref"]] = row["split"]
    return split


def load_population(root: Path = ROOT) -> Population:
    """Resolve PROJECT_VALIDATION students and attempts without reading any outcome."""
    population = _load_index(root, v0.SPLIT_NAME, root / v0.G1_VALIDATION_EVENTS)
    provider = Counter(e.provider for e in population.events.values())
    if (
        len(population.events) != v0.EXPECTED["events"]
        or provider["train"] != v0.EXPECTED["provider_train"]
        or provider["dev"] != v0.EXPECTED["provider_dev"]
        or provider["test"] != v0.EXPECTED["provider_test"]
    ):
        raise AccessError("validation attempts differ from the frozen G1 aggregates")
    return population


def _load_index(root: Path, partition: str, path: Path) -> Population:
    """Shared index parser. Reserved callers must enforce their own access gate first."""
    split = load_split(root)
    counts = Counter(split.values())
    students = frozenset(s for s, p in split.items() if p == partition)
    if (
        counts["train"] != v0.EXPECTED["train_students"]
        or counts["validation"] != v0.EXPECTED["students"]
        or counts["test"] != v0.EXPECTED["test_students"]
    ):
        raise AccessError("split-v1 population differs from the frozen Policy B counts")
    rows: list[dict[str, str]] = []
    with gzip.open(path, "rt", encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        header = tuple(reader.fieldnames or ())
        if any(c not in header for c in G1_COLUMNS):
            raise AccessError("unexpected G1 validation index schema")
        if any(outcome_guard.is_outcome_column(c) for c in header):
            raise AccessError("G1 validation index unexpectedly carries an outcome column")
        for row in reader:
            if (
                row["frozen_split"] != partition
                or row["track"] != v0.TRACK
                or row["student_id"] not in students
            ):
                raise AccessError("an attempt is outside the indexed partition")
            rows.append({k: row[k] for k in G1_COLUMNS})
    rows.sort(key=lambda r: (r["student_id"], int(r["original_event_order"])))
    events: dict[str, EventMeta] = {}
    rank: Counter[str] = Counter()
    for row in rows:
        if row["event_id"] in events:
            raise AccessError("duplicate validation attempt")
        rank[row["student_id"]] += 1
        events[row["event_id"]] = EventMeta(
            row["event_id"],
            row["student_id"],
            row["canonical_item_hash"],
            row["prompt_key"],
            row["original_split"],
            row["session_type"],
            float(row["days"]),
            int(row["original_event_order"]),
            row["days_tie_with_previous"] == "1",
            rank[row["student_id"]],
        )
    if {e.student_id for e in events.values()} != students:
        raise AccessError("indexed attempts do not cover the frozen partition")
    return Population(students, events, dict(sorted(counts.items())))


def iter_validation_events(population: Population, root: Path = ROOT) -> Iterator[Event]:
    """Decode exactly the PROJECT_VALIDATION attempts from the provider files.

    Blocks of other students are skipped before any label field is interpreted. The caller must
    exhaust the iterator: reconciliation against the population happens at the end.
    """
    authorized = {e.event_id: e.student_id for e in population.events.values()}
    seen: set[str] = set()
    for part, (data_rel, key_rel) in v0.PROVIDER_FILES.items():
        allowed = {e.event_id for e in population.events.values() if e.provider == part}
        with ExitStack() as stack:
            with outcome_guard.outcome_audit():
                source = stack.enter_context(outcome_guard._g6_source_open(root / data_rel))
                keys = (
                    stack.enter_context(outcome_guard._g6_source_open(root / key_rel))
                    if key_rel
                    else None
                )
            lines = (line.rstrip(b"\r\n") for line in keys if line.strip()) if keys else None
            for event in project_blocks(
                _blocks(source), authorized, key_lines=lines, allowed_events=allowed
            ):
                if event.event_id in seen:
                    raise AccessError("duplicate attempt across provider partitions")
                seen.add(event.event_id)
                yield event
    if seen != authorized.keys():
        raise AccessError("provider stream does not reconcile with the validation population")


# --------------------------------------------------------------------------- frozen caches


@dataclass(frozen=True, slots=True)
class A1Annotation:
    subjects: tuple[str, ...]
    revision: str
    source: str = "A1_TRAINING_CACHE"


V0_ATTRIBUTION: Final = v0.OUTPUT_ROOT + "/attribution"
V0_A1_STORE: Final = V0_ATTRIBUTION + "/a1/store.sqlite"
V0_G66_LEDGER: Final = V0_ATTRIBUTION + "/g66/ledger_production.sqlite3"
V0_G66_PATTERNS: Final = V0_ATTRIBUTION + "/g66/patterns.pkl"
A1_VALIDATED = (
    "SELECT u.prompt_key, k.record FROM units u JOIN cache k ON k.cache_key = u.cache_key "
    "WHERE u.phase = 'A1' AND u.pass_kind = 'primary' AND u.status = 'VALIDATED'"
)


def _a1_records(db: sqlite3.Connection, source: str) -> dict[str, A1Annotation]:
    out: dict[str, A1Annotation] = {}
    for key, record in db.execute(A1_VALIDATED):
        if key in out:
            raise AccessError("duplicate A1 annotation key")
        subjects = tuple(sorted(s["subject_id"] for s in json.loads(record)["subjects"]))
        out[key] = A1Annotation(
            subjects, hashlib.sha256(record.encode("utf-8")).hexdigest(), source
        )
    return out


def load_a1_annotations(
    root: Path = ROOT, *, include_validation: bool = False
) -> dict[str, A1Annotation]:
    """Validated A1 source-only annotations (effective cache record) keyed by prompt.

    ``include_validation`` adds the V0-namespace annotations of validation-only prompts
    (decision D1), produced by the same frozen A1 protocol; they never enter the training cache.
    """
    db = c2_access.connect_ro(root / v0.A1_STORE)
    try:
        out = _a1_records(db, "A1_TRAINING_CACHE")
    finally:
        db.close()
    path = root / V0_A1_STORE
    if include_validation and path.is_file():
        extra_db = sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)
        try:
            extra = _a1_records(extra_db, "V0_A1_VALIDATION")
        finally:
            extra_db.close()
        if extra.keys() & out.keys():
            raise AccessError("V0 A1 annotation overlaps the training A1 cache")
        out.update(extra)
    return out


def load_v0_a1_quarantined(root: Path = ROOT) -> frozenset[str]:
    """Validation-only prompts whose V0 A1 annotation exhausted the frozen retry limit."""
    path = root / V0_A1_STORE
    if not path.is_file():
        return frozenset()
    db = sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)
    try:
        return frozenset(
            k
            for (k,) in db.execute(
                "SELECT prompt_key FROM units WHERE phase = 'A1' AND pass_kind = 'primary' "
                "AND status = 'QUARANTINED'"
            )
        )
    finally:
        db.close()


@dataclass(frozen=True, slots=True)
class V0Attributions:
    outputs: dict[str, tuple[Any, str, str]]
    """pattern_fp -> (validated ClassifierOutput, model, prompt version)."""
    quarantined: frozenset[str]
    patterns_sha256: str | None
    ledger_sha256: str | None


def load_v0_attributions(
    root: Path = ROOT, *, directory: Path | None = None, reported_model: str = "haiku"
) -> V0Attributions:
    """Validated V0 G6.6 outputs (frozen protocol), validated again against each pattern."""
    import pickle

    from buildarticle.data.c064.g6 import ledger
    from buildarticle.data.c064.g6.contract import parse_output, validate_output

    path = root / V0_G66_LEDGER if directory is None else directory / "ledger_production.sqlite3"
    patterns_path = root / V0_G66_PATTERNS if directory is None else directory / "patterns.pkl"
    if not path.is_file():
        return V0Attributions({}, frozenset(), None, None)
    with patterns_path.open("rb") as handle:
        patterns = pickle.load(handle)
    db = sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)
    try:
        models: set[str] = set()
        for (text,) in db.execute(
            "SELECT transcript FROM g66_batches WHERE ingested_at IS NOT NULL"
        ):
            models.update(m for m in (json.loads(text) or {}).get("models", []) if text)
        models.discard("<synthetic>")
        if any(not m.startswith("claude-haiku") for m in models):
            raise AccessError("V0 attribution model identity is not claude-haiku")
        model = models.pop() if len(models) == 1 else reported_model
        outputs: dict[str, tuple[Any, str, str]] = {}
        for pid, raw, prompt in db.execute(
            "SELECT cache_key, raw_response, prompt_version FROM g6_attempts "
            "WHERE status = 'success'"
        ):
            if pid in outputs:
                raise AccessError("duplicate V0 attribution")
            body = json.loads(bytes(raw))
            body.pop("item_id", None)
            output = parse_output(canonical(body))
            validate_output(patterns[pid].request, output)
            outputs[pid] = (output, model, prompt)
        quarantined = frozenset(ledger.resume_plan(db).quarantined)
    finally:
        db.close()
    return V0Attributions(outputs, quarantined, sha256_file(patterns_path), sha256_file(path))


@dataclass(frozen=True, slots=True)
class CachedPattern:
    terminal_status: str
    route: str
    model: str | None
    prompt_version: str | None
    subjects: tuple[tuple[Any, ...], ...]
    """``pattern_subjects`` rows without ``pattern_fp`` (G6.7 column order)."""


def open_g67(root: Path = ROOT) -> sqlite3.Connection:
    return c2_access.open_g67(root, recompute_logical=False)


def load_pattern_cache(db: sqlite3.Connection) -> dict[str, CachedPattern]:
    """Frozen G6.6 pattern-level attributions (no student identifier is read)."""
    subjects: dict[str, list[tuple[Any, ...]]] = {}
    for row in db.execute("SELECT * FROM pattern_subjects ORDER BY pattern_fp, subject_id"):
        subjects.setdefault(row[0], []).append(tuple(row[1:]))
    out: dict[str, CachedPattern] = {}
    for pid, status, route, model, prompt in db.execute(
        "SELECT pattern_fp, terminal_status, route, model, prompt_version FROM patterns"
    ):
        out[pid] = CachedPattern(status, route, model, prompt, tuple(subjects.get(pid, ())))
    return out


def load_np5(root: Path = ROOT) -> frozenset[str]:
    protocol = json.loads(
        (root / "data/manifests/c064_g66_tranche1_execution_protocol.json").read_text("utf-8")
    )["protocol"]
    return frozenset(protocol["policy"]["not_preserved_subjects_excluded_from_primary_outcomes"])


@dataclass(frozen=True, slots=True)
class VerifiedInputs:
    authorization: Authorization
    pinned: dict[str, str]
    parameters: FrozenParameters
    p30: tuple[str, ...]
    np5: frozenset[str]
    population: Population


def open_inputs(root: Path = ROOT, *, verify_store: bool = True) -> VerifiedInputs:
    authorization = load_authorization(root)
    pinned = verify_pinned(root)
    c2_access.verify_contracts(root)
    p30 = c2_access.load_p30(root)
    evaluation = json.loads(
        (root / "data/manifests/c064_g7_mask_evaluation_candidate_v1.json").read_text("utf-8")
    )
    if sorted(evaluation["conditional_subject_ids"]) != list(p30):
        raise AccessError("evaluation-candidate axis differs from the P30 training mask")
    parameters = load_frozen_parameters(root, verify_store=verify_store)
    np5 = load_np5(root)
    if np5 & set(p30):
        raise AccessError("NP5 subject inside P30")
    population = load_population(root)
    return VerifiedInputs(authorization, pinned, parameters, p30, np5, population)
