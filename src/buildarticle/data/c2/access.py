"""Fail-closed access to the frozen C2 inputs (project-train only, read-only, hash-pinned).

Order of operations enforced by :func:`open_inputs`:

1. every pinned input is verified by physical SHA-256 before it is parsed;
2. the P30 policy fingerprint and the C1 contract fingerprint are recomputed;
3. the G6.7 store is opened ``mode=ro&immutable=1`` with ``query_only`` and its recorded
   logical fingerprint is checked (optionally recomputed in full);
4. the store's event identity projection (event, student, provider provenance, replay rank)
   is reconciled one-to-one with the frozen Policy B training whitelist **before** any
   outcome column is read.

The G6.7 store contains only PROJECT_TRAIN events by construction (G6.7/G6.8/G7); the
whitelist reconciliation proves it again. No validation/test record, provider raw file or
mixed-partition file is opened by C2.
"""

from __future__ import annotations

import csv
import hashlib
import json
import sqlite3
from dataclasses import dataclass
from decimal import Decimal
from fractions import Fraction
from pathlib import Path

from buildarticle.data.c1.contract import P_FEATURES, contract_fingerprint
from buildarticle.data.c2 import contract as c2

ROOT = Path(__file__).resolve().parents[4]
PROJECT_TRAIN = "PROJECT_TRAIN"


class AccessError(PermissionError):
    """A C2 input failed verification; nothing downstream may run."""


def sha256_file(path: Path) -> str:
    with path.open("rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()


def _canonical_indented(value: object) -> bytes:
    return (json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode()


def verify_pinned(root: Path = ROOT) -> dict[str, str]:
    """Physical SHA-256 of every pinned input; raises on the first mismatch."""
    observed: dict[str, str] = {}
    for rel, expected in c2.PINNED_INPUTS.items():
        path = root / rel
        if not path.is_file():
            raise AccessError(f"missing pinned input {rel}")
        digest = sha256_file(path)
        if digest != expected:
            raise AccessError(f"fingerprint mismatch for {rel}")
        observed[rel] = digest
    return observed


def verify_contracts(root: Path = ROOT) -> None:
    manifest = json.loads((root / "data/manifests/c1_contract_v1.json").read_text("utf-8"))
    if (
        manifest["status"] != "C1_COMPLETE"
        or manifest["contract_fingerprint"] != c2.C1_CONTRACT_FINGERPRINT
        or contract_fingerprint() != c2.C1_CONTRACT_FINGERPRINT
        or tuple(manifest["p_features"]) != P_FEATURES
        or manifest["contract_version"] != c2.FEATURE_CONTRACT_VERSION
    ):
        raise AccessError("C1 contract is not the frozen C1_COMPLETE contract")
    policy = json.loads(
        (root / "data/manifests/c064_g7_eligibility_policy_v1.json").read_text("utf-8")
    )
    body = {k: v for k, v in policy.items() if k != "policy_fingerprint"}
    recomputed = hashlib.sha256(_canonical_indented(body)).hexdigest()
    if not recomputed == policy["policy_fingerprint"] == c2.P30_POLICY_FINGERPRINT:
        raise AccessError("P30 policy fingerprint mismatch")
    if policy["primary_policy_status"] != "FROZEN":
        raise AccessError("P30 policy is not frozen")


def load_p30(root: Path = ROOT) -> tuple[str, ...]:
    mask = json.loads(
        (root / "data/manifests/c064_g7_mask_train_primary_v1.json").read_text("utf-8")
    )
    subjects = tuple(sorted(mask["included_subject_ids"]))
    if (
        mask["axis"] != "TRAIN_PRIMARY"
        or mask["conditional_subject_ids"]
        or len(subjects) != c2.BASELINE["p30_subjects"]
        or any(mask["subjects"][s]["status"] != "ELIGIBLE" for s in subjects)
    ):
        raise AccessError("invalid P30 TRAIN_PRIMARY mask")
    return subjects


def imputed_duration_seconds() -> float:
    """C1.1 approved train mean for negative durations, correctly rounded to a double."""
    return float(Fraction(c2.DURATION_SUM_SECONDS, c2.DURATION_VALID_DENOMINATOR))


@dataclass(frozen=True, slots=True)
class Overlay:
    values: dict[str, float]
    mean_text: str


def load_overlay(root: Path = ROOT) -> Overlay:
    folder = root / "data/processed/m1_1_c1_1/restricted"
    manifest = json.loads((folder / "manifest.json").read_text("utf-8"))
    mean = imputed_duration_seconds()
    if (
        manifest["scope"] != "Policy B project train only"
        or manifest["negative_count"] != c2.BASELINE["durations_negative"]
        or manifest["valid_nonnegative_denominator"] != c2.DURATION_VALID_DENOMINATOR
        or manifest["duration_sum_seconds"] != c2.DURATION_SUM_SECONDS
        or manifest["missing_preserved_count"] != c2.BASELINE["durations_missing"]
        or manifest["split_sha256"] != c2.SPLIT_SHA256
        or float(Decimal(manifest["mean_train_duration_seconds"])) != mean
    ):
        raise AccessError("C1.1 overlay manifest does not match the approved contract")
    values: dict[str, float] = {}
    with (folder / "negative_duration_overlay.csv").open(encoding="utf-8", newline="") as h:
        for row in csv.DictReader(h):
            if row["duration_imputed"] not in ("1", "true", "True"):
                raise AccessError("overlay row is not an imputation")
            if float(Decimal(row["imputed_response_seconds"])) != mean:
                raise AccessError("overlay value differs from the approved mean")
            if float(row["g67_response_seconds"]) >= 0 or row["event_id"] in values:
                raise AccessError("overlay row is not a unique negative source duration")
            values[row["event_id"]] = mean
    if len(values) != c2.BASELINE["durations_negative"]:
        raise AccessError("overlay cardinality mismatch")
    return Overlay(values, manifest["mean_train_duration_seconds"])


def connect_ro(path: Path) -> sqlite3.Connection:
    db = sqlite3.connect(path.resolve().as_uri() + "?mode=ro&immutable=1", uri=True)
    db.execute("PRAGMA query_only=ON")
    db.execute("PRAGMA temp_store=MEMORY")
    return db


def open_g67(root: Path = ROOT, *, recompute_logical: bool = False) -> sqlite3.Connection:
    """Open the verified G6.7 training store read-only (call after :func:`verify_pinned`)."""
    db = connect_ro(root / c2.G67_DB)
    meta = dict(db.execute("SELECT key, value FROM metadata"))
    if (
        meta.get("status") != "COMPLETE"
        or meta.get("logical_sha256") != c2.G67_LOGICAL_SHA256
        or meta.get("access") != c2.ACCESS_REGIME
    ):
        db.close()
        raise AccessError("G6.7 store metadata mismatch")
    if recompute_logical:
        from buildarticle.data.c064.g6.g67 import logical_fingerprint

        if logical_fingerprint(db) != c2.G67_LOGICAL_SHA256:
            db.close()
            raise AccessError("G6.7 logical fingerprint mismatch")
    return db


def reconcile_whitelist(db: sqlite3.Connection) -> dict[str, str]:
    """Prove that every G6.7 event is a PROJECT_TRAIN attempt; returns event -> student."""
    from buildarticle.data.c064.g6.source import load_membership

    membership = load_membership()
    identity = {
        event: (student, provider, order)
        for event, student, provider, order in db.execute(
            "SELECT event_id, student_ref, provider_split, replay_order FROM events"
        )
    }
    if identity.keys() != membership.students.keys():
        raise AccessError("G6.7 events differ from the Policy B training whitelist")
    for event, (student, provider, order) in identity.items():
        if (student, provider, order) != (
            membership.students[event],
            membership.provider[event],
            membership.replay_order[event],
        ):
            raise AccessError("G6.7 event identity differs from the training whitelist")
    if (
        len(identity) != c2.BASELINE["attempts"]
        or len(set(membership.students.values())) != c2.BASELINE["students"]
    ):
        raise AccessError("training population cardinality mismatch")
    return dict(membership.students)


@dataclass(frozen=True, slots=True)
class VerifiedInputs:
    db: sqlite3.Connection
    p30: tuple[str, ...]
    overlay: Overlay
    students_by_event: dict[str, str]
    pinned: dict[str, str]


def open_inputs(root: Path = ROOT, *, recompute_logical: bool = True) -> VerifiedInputs:
    pinned = verify_pinned(root)
    verify_contracts(root)
    p30 = load_p30(root)
    overlay = load_overlay(root)
    db = open_g67(root, recompute_logical=recompute_logical)
    try:
        students = reconcile_whitelist(db)
    except Exception:
        db.close()
        raise
    return VerifiedInputs(db, p30, overlay, students, pinned)
