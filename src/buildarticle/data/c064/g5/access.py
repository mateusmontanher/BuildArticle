"""Read-only data access for G5 with an explicit allowlist projection.

* SLAM: only the frozen *training-student* events file is opened, and only the allowlisted columns are kept. The
  outcome file, the validation/test event files, reference translations and student answers are never opened.
* Annotations: the effective (latest) record of every VALIDATED primary unit, read from the production SQLite store
  through a ``mode=ro`` URI. G4 revisions are already applied in the cache (``record_revisions`` keeps the history),
  so the effective record is the cache record; the history tables are read only to report it.
* STAPLE: the bank's ``canonical_exercise_id -> prompt_key`` map (no accepted translations are read as exercises).
* Prompt text is read only for the semantic-review sample and the documented targeted heuristics (restricted).
"""

import csv
import gzip
import json
import sqlite3
from collections.abc import Iterator
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from buildarticle.data.c064 import outcome_guard
from buildarticle.data.c064.g5 import common as c

EVENT_ALLOWLIST = (
    "event_id",
    "student_id",
    "canonical_item_hash",
    "prompt_key",
    "original_split",
    "frozen_split",
    "session_type",
    "days",
    "original_event_order",
    "days_tie_with_previous",
)
# Substrings that identify outcome / answer / reference / label fields. Any such column in an opened file is refused.
FORBIDDEN_FIELD_MARKERS = ("label", "outcome", "correct", "answer", "reference", "error", "token_", "translation")
FORBIDDEN_FILES = ("outcomes", "slam_events_validation", "slam_events_test")


class BoundaryViolation(PermissionError):
    """An access would cross a G5 data boundary (outcomes, reserved histories, phase B)."""


def guard_path(path: Path) -> Path:
    s = str(path).replace("\\", "/").lower()
    if any(m in s for m in FORBIDDEN_FILES):
        raise BoundaryViolation(f"G5 may not open {path.name}")
    # G5.2-R (researcher Gate 1): also refuse the M1 row-level outcome trees for every stage that
    # uses this access layer (G5, G5.1-R, G5.1-R.1, G5.2-R). Additive: allowed paths are unchanged.
    try:
        outcome_guard.guard_c064_path(path)
    except outcome_guard.OutcomeAccessViolation as exc:
        raise BoundaryViolation(str(exc)) from exc
    return path


def check_header(header: list[str], allowlist: tuple[str, ...] = EVENT_ALLOWLIST) -> list[str]:
    """Return the allowlisted columns; refuse if any required column is missing or an allowlisted one is forbidden."""
    missing = [k for k in allowlist if k not in header]
    if missing:
        raise ValueError(f"allowlisted columns missing: {missing}")
    bad = [k for k in allowlist if any(m in k.lower() for m in FORBIDDEN_FIELD_MARKERS)]
    if bad:
        raise BoundaryViolation(f"allowlist contains forbidden fields: {bad}")
    return list(allowlist)


@dataclass(frozen=True, slots=True)
class Event:
    event_id: str
    student_id: str
    item: str
    prompt_key: str
    original_split: str
    session_type: str
    days: float
    order: int
    tie: bool


def iter_train_events(g1: Path = c.G1_OUT) -> Iterator[Event]:
    """Allowlist projection of the frozen training-student events (no outcome column exists or is read)."""
    path = guard_path(g1 / c.SLAM_TRAIN_EVENTS)
    with gzip.open(path, "rt", encoding="utf-8", newline="") as fh:
        rd = csv.reader(fh)
        header = next(rd)
        check_header(header)
        ix = {k: header.index(k) for k in EVENT_ALLOWLIST}
        for row in rd:
            if row[ix["frozen_split"]] != "train":
                raise BoundaryViolation("a non-training event appeared in the training events file")
            yield Event(
                event_id=row[ix["event_id"]],
                student_id=row[ix["student_id"]],
                item=row[ix["canonical_item_hash"]],
                prompt_key=row[ix["prompt_key"]],
                original_split=row[ix["original_split"]],
                session_type=row[ix["session_type"]],
                days=float(row[ix["days"]]),
                order=int(row[ix["original_event_order"]]),
                tie=row[ix["days_tie_with_previous"]] == "1",
            )


def staple_item_prompt(g1: Path = c.G1_OUT) -> dict[str, str]:
    out: dict[str, str] = {}
    with gzip.open(guard_path(g1 / c.STAPLE_BANK), "rt", encoding="utf-8") as fh:
        for line in fh:
            d = json.loads(line)
            out[d["canonical_exercise_id"]] = d["prompt_key"]
    return out


def prompt_texts(phase: str, keys: set[str] | None = None, g1: Path = c.G1_OUT) -> dict[str, str]:
    """RESTRICTED: original prompt text (and nothing else) for the given keys of one corpus."""
    name = "slam/slam_prompt_inventory.csv.gz" if phase == "A1" else "staple/staple_prompt_inventory.csv.gz"
    out: dict[str, str] = {}
    with gzip.open(guard_path(g1 / name), "rt", encoding="utf-8", newline="") as fh:
        for r in csv.DictReader(fh):
            if keys is None or r["prompt_key"] in keys:
                out[r["prompt_key"]] = r["original_prompt"]
    return out


# ------------------------------------------------------------------------------------------- annotation store
def connect_ro(path: Path = c.STORE) -> sqlite3.Connection:
    if not path.exists():
        raise FileNotFoundError(path)
    uri = "file:" + str(path).replace("\\", "/") + "?mode=ro"
    return sqlite3.connect(uri, uri=True)


@dataclass
class Annotations:
    """Effective annotation per prompt: status, subject set and (restricted) evidence."""

    phase: str
    status: dict[str, str] = field(default_factory=dict)
    subjects: dict[str, frozenset[str]] = field(default_factory=dict)
    evidence: dict[str, dict[str, list[dict[str, Any]]]] = field(default_factory=dict)


def effective_annotations(phase: str, cx: sqlite3.Connection | None = None) -> Annotations:
    own = cx is None
    cx = cx or connect_ro()
    try:
        ann = Annotations(phase)
        rows = cx.execute(
            "SELECT u.prompt_key, k.record FROM units u JOIN cache k ON k.cache_key = u.cache_key "
            "WHERE u.phase = ? AND u.pass_kind = 'primary' AND u.status = 'VALIDATED'",
            (phase,),
        ).fetchall()
        for pk, rec_text in rows:
            rec = json.loads(rec_text)
            ann.status[pk] = rec["status"]
            ann.subjects[pk] = frozenset(s["subject_id"] for s in rec["subjects"])
            ann.evidence[pk] = {s["subject_id"]: list(s.get("evidence", [])) for s in rec["subjects"]}
        return ann
    finally:
        if own:
            cx.close()


def unit_status_counts(cx: sqlite3.Connection) -> dict[str, int]:
    return {
        f"{ph}:{pk}:{st}": n
        for ph, pk, st, n in cx.execute(
            "SELECT phase, pass_kind, status, count(*) FROM units GROUP BY 1, 2, 3 ORDER BY 1, 2, 3"
        )
    }


def g4_known_cases(cx: sqlite3.Connection) -> list[dict[str, str]]:
    """The 18 G4-affected prompts: 16 recovered quarantines and the 2 semantic alerts (keys + phase + kind)."""
    out = [
        {"prompt_key": pk, "phase": ph, "kind": f"g4_recovery:{m}"}
        for pk, ph, m in cx.execute("SELECT prompt_key, phase, recovery_method FROM g4_recovery ORDER BY prompt_key")
    ]
    out += [
        {"prompt_key": pk, "phase": ph, "kind": f"semantic_alert:{v}"}
        for pk, ph, v in cx.execute("SELECT prompt_key, phase, verdict FROM semantic_alerts ORDER BY alert_id")
    ]
    return out


def revision_history(cx: sqlite3.Connection) -> list[dict[str, Any]]:
    return [
        {"phase": ph, "revision_no": no, "original_subjects": json.loads(o), "corrected_subjects": json.loads(n)}
        for ph, no, o, n in cx.execute(
            "SELECT phase, revision_no, original_subjects, corrected_subjects FROM record_revisions ORDER BY prompt_key"
        )
    ]
