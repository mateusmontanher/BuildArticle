"""STAPLE ``en_pt`` exercise bank and deterministic retrieval for the longitudinal pilot (W1).

The bank is the restricted snapshot written by ``scripts/lp_staple_inventory.py`` under
``runs/longitudinal-pilot-v1/bank/``: one canonical JSON record per line (sorted by
``exercise_id``) plus ``bank_fingerprint.json``. Every record is one canonical STAPLE 2020
``en_pt`` translation exercise of the C0.6.4 A2 population with its frozen accepted-answer set and
its approved source-only subject annotations (``all_tags``). ``eligible_tags`` is the subset of
``all_tags`` inside the pilot's eligible subject list; only those subjects can be retrieval
targets. The approved ``all_tags`` are never edited.

Retrieval is deterministic and version-independent: candidates of the requested subject that are
not excluded are ranked by ``SHA-256(canonical_json([RETRIEVAL_VERSION, seed, trajectory_id,
lesson_id, subject, exercise_id]))`` and the ``n`` smallest are returned. The bank never
synthesizes, relabels or substitutes items: when fewer than ``n`` candidates remain it raises
``InsufficientCoverage``.
"""

from __future__ import annotations

import hashlib
import json
import math
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from buildarticle.longitudinal.contracts import (
    ExerciseItem,
    InsufficientCoverage,
    canonical_json,
    fingerprint,
    sha256_text,
)

BANK_SCHEMA = "lp-staple-bank-v1"
RETRIEVAL_VERSION = "lp-retrieval-v1"
BANK_FILE = "eligible_bank.jsonl"
FINGERPRINT_FILE = "bank_fingerprint.json"

_RECORD_KEYS = frozenset(
    {
        "exercise_id",
        "prompt",
        "reference_answer",
        "accepted_answers",
        "accepted_answer_weights",
        "all_tags",
        "eligible_tags",
        "source_language",
        "target_language",
        "provenance",
    }
)


class BankIntegrityError(ValueError):
    """The bank snapshot is malformed or does not match its fingerprint."""


@dataclass(frozen=True, slots=True)
class BankEntry:
    """One bank record: the contract item plus the weights and the eligible subset of tags."""

    item: ExerciseItem
    accepted_answer_weights: tuple[float, ...] | None
    eligible_tags: tuple[str, ...]


def item_record(entry: BankEntry) -> dict[str, Any]:
    """Canonical JSON-able record of one bank entry (the on-disk line format)."""
    item = entry.item
    return {
        "exercise_id": item.exercise_id,
        "prompt": item.prompt,
        "reference_answer": item.reference_answer,
        "accepted_answers": list(item.accepted_answers),
        "accepted_answer_weights": (
            None if entry.accepted_answer_weights is None else list(entry.accepted_answer_weights)
        ),
        "all_tags": list(item.all_tags),
        "eligible_tags": list(entry.eligible_tags),
        "source_language": item.source_language,
        "target_language": item.target_language,
        "provenance": dict(sorted(item.provenance.items())),
    }


def entry_from_record(record: Mapping[str, Any]) -> BankEntry:
    if set(record) != _RECORD_KEYS:
        raise BankIntegrityError(f"unexpected bank record keys: {sorted(record)}")
    weights = record["accepted_answer_weights"]
    item = ExerciseItem(
        exercise_id=str(record["exercise_id"]),
        prompt=str(record["prompt"]),
        reference_answer=str(record["reference_answer"]),
        accepted_answers=tuple(str(a) for a in record["accepted_answers"]),
        all_tags=tuple(str(t) for t in record["all_tags"]),
        source_language=str(record["source_language"]),
        target_language=str(record["target_language"]),
        provenance={str(k): str(v) for k, v in record["provenance"].items()},
    )
    return BankEntry(
        item=item,
        accepted_answer_weights=None if weights is None else tuple(float(w) for w in weights),
        eligible_tags=tuple(str(t) for t in record["eligible_tags"]),
    )


def bank_lines(entries: Iterable[BankEntry]) -> bytes:
    """The exact bytes of the bank file: canonical records sorted by ``exercise_id``."""
    ordered = sorted(entries, key=lambda e: e.item.exercise_id)
    return b"".join((canonical_json(item_record(e)) + "\n").encode("utf-8") for e in ordered)


def compute_bank_fingerprint(items_sha256: str, eligible_subject_ids: Sequence[str]) -> str:
    return fingerprint(
        {
            "bank_schema": BANK_SCHEMA,
            "eligible_subject_ids": list(eligible_subject_ids),
            "items_sha256": items_sha256,
        }
    )


def _check_sorted_unique(values: Sequence[str], what: str) -> None:
    if list(values) != sorted(set(values)):
        raise BankIntegrityError(f"{what} must be sorted and unique")


def _retrieval_rank(
    seed: int, trajectory_id: str, lesson_id: str, subject_id: str, exercise_id: str
) -> str:
    return sha256_text(
        canonical_json([RETRIEVAL_VERSION, seed, trajectory_id, lesson_id, subject_id, exercise_id])
    )


class StapleExerciseBank:
    """In-memory ``ExerciseBank`` (``contracts.ExerciseBank`` protocol)."""

    def __init__(self, entries: Iterable[BankEntry], eligible_subject_ids: Sequence[str]) -> None:
        subjects = tuple(eligible_subject_ids)
        _check_sorted_unique(subjects, "eligible subjects")
        if not subjects:
            raise BankIntegrityError("no eligible subject")
        eligible = frozenset(subjects)
        self._entries: dict[str, BankEntry] = {}
        by_subject: dict[str, list[str]] = {s: [] for s in subjects}
        for entry in entries:
            item = entry.item
            if item.exercise_id in self._entries:
                raise BankIntegrityError(f"duplicate exercise id {item.exercise_id}")
            _check_sorted_unique(item.all_tags, f"all_tags of {item.exercise_id}")
            expected = tuple(t for t in item.all_tags if t in eligible)
            if entry.eligible_tags != expected or not expected:
                raise BankIntegrityError(
                    f"eligible_tags of {item.exercise_id} must be the non-empty eligible "
                    "subset of all_tags"
                )
            if not item.prompt.strip() or not item.accepted_answers:
                raise BankIntegrityError(f"{item.exercise_id} lacks a prompt or accepted answers")
            if len(set(item.accepted_answers)) != len(item.accepted_answers):
                raise BankIntegrityError(f"{item.exercise_id} repeats an accepted answer")
            if item.reference_answer not in item.accepted_answers:
                raise BankIntegrityError(f"{item.exercise_id} reference is not accepted")
            weights = entry.accepted_answer_weights
            if weights is not None and (
                len(weights) != len(item.accepted_answers)
                or not all(math.isfinite(w) and w > 0 for w in weights)
            ):
                raise BankIntegrityError(f"{item.exercise_id} has invalid answer weights")
            self._entries[item.exercise_id] = entry
            for subject in expected:
                by_subject[subject].append(item.exercise_id)
        self._subjects = subjects
        self._by_subject = {s: tuple(sorted(ids)) for s, ids in by_subject.items()}
        self.items_sha256 = hashlib.sha256(bank_lines(self._entries.values())).hexdigest()
        self.bank_fingerprint = compute_bank_fingerprint(self.items_sha256, subjects)

    # -- ExerciseBank protocol ---------------------------------------------------------------

    def eligible_subjects(self) -> tuple[str, ...]:
        return self._subjects

    def item(self, exercise_id: str) -> ExerciseItem:
        return self._entries[exercise_id].item

    def retrieve(
        self,
        subject_id: str,
        *,
        trajectory_id: str,
        lesson_id: str,
        seed: int,
        n: int,
        exclude: Sequence[str] = (),
    ) -> tuple[str, ...]:
        if subject_id not in self._by_subject:
            raise KeyError(f"subject not eligible: {subject_id}")
        if n < 1:
            raise ValueError("n must be positive")
        skip = frozenset(exclude)
        pool = [e for e in self._by_subject[subject_id] if e not in skip]
        if len(pool) < n:
            raise InsufficientCoverage(
                f"{subject_id}: {len(pool)} eligible exercises left after exclusions, {n} needed"
            )
        pool.sort(key=lambda e: _retrieval_rank(seed, trajectory_id, lesson_id, subject_id, e))
        return tuple(pool[:n])

    # -- extras ------------------------------------------------------------------------------

    def entry(self, exercise_id: str) -> BankEntry:
        return self._entries[exercise_id]

    def eligible_tags(self, exercise_id: str) -> tuple[str, ...]:
        return self._entries[exercise_id].eligible_tags

    def exercise_ids(self, subject_id: str | None = None) -> tuple[str, ...]:
        if subject_id is None:
            return tuple(sorted(self._entries))
        return self._by_subject[subject_id]

    def subject_counts(self) -> dict[str, int]:
        return {s: len(ids) for s, ids in self._by_subject.items()}

    def __len__(self) -> int:
        return len(self._entries)


def write_bank(bank: StapleExerciseBank, directory: Path) -> dict[str, Any]:
    """Write the restricted bank snapshot and its fingerprint; returns the fingerprint document."""
    directory.mkdir(parents=True, exist_ok=True)
    payload = bank_lines(bank.entry(e) for e in bank.exercise_ids())
    (directory / BANK_FILE).write_bytes(payload)
    document = {
        "bank_schema": BANK_SCHEMA,
        "retrieval_version": RETRIEVAL_VERSION,
        "bank_fingerprint": bank.bank_fingerprint,
        "items_sha256": bank.items_sha256,
        "n_items": len(bank),
        "eligible_subject_ids": list(bank.eligible_subjects()),
        "fingerprint_rule": (
            "SHA-256 of canonical_json({bank_schema, eligible_subject_ids, items_sha256}); "
            "items_sha256 = SHA-256 of the bank file bytes"
        ),
    }
    (directory / FINGERPRINT_FILE).write_text(
        json.dumps(document, ensure_ascii=False, indent=2, sort_keys=True) + "\n", "utf-8"
    )
    return document


def load_bank(directory: Path, *, expected_fingerprint: str | None = None) -> StapleExerciseBank:
    """Load and verify the bank snapshot (canonical lines, file hash, fingerprint)."""
    meta = json.loads((directory / FINGERPRINT_FILE).read_text("utf-8"))
    if meta.get("bank_schema") != BANK_SCHEMA:
        raise BankIntegrityError("unexpected bank schema")
    raw = (directory / BANK_FILE).read_bytes()
    if hashlib.sha256(raw).hexdigest() != meta["items_sha256"]:
        raise BankIntegrityError("bank file hash mismatch")
    entries = []
    for line in raw.decode("utf-8").splitlines():
        record = json.loads(line)
        if canonical_json(record) != line:
            raise BankIntegrityError("non-canonical bank line")
        entries.append(entry_from_record(record))
    bank = StapleExerciseBank(entries, tuple(meta["eligible_subject_ids"]))
    if bank.items_sha256 != meta["items_sha256"]:
        raise BankIntegrityError("bank lines are not in canonical order")
    if bank.bank_fingerprint != meta["bank_fingerprint"]:
        raise BankIntegrityError("bank fingerprint mismatch")
    if expected_fingerprint is not None and bank.bank_fingerprint != expected_fingerprint:
        raise BankIntegrityError("bank fingerprint differs from the expected (frozen) value")
    return bank


# --------------------------------------------------------------------------------------------
# Synthetic fixtures (tests only; never STAPLE content)
# --------------------------------------------------------------------------------------------


def synthetic_entry(
    index: int, tags: Sequence[str], eligible_subject_ids: Sequence[str]
) -> BankEntry:
    """One synthetic, clearly fake bank entry (no STAPLE text)."""
    all_tags = tuple(sorted(set(tags)))
    eligible = frozenset(eligible_subject_ids)
    answers = (f"resposta sintetica {index}.", f"outra resposta {index}?")
    item = ExerciseItem(
        exercise_id=sha256_text(f"synthetic-exercise-{index}"),
        prompt=f"synthetic prompt {index}",
        reference_answer=answers[0],
        accepted_answers=answers,
        all_tags=all_tags,
        source_language="en",
        target_language="pt",
        provenance={"dataset": "SYNTHETIC", "index": str(index)},
    )
    return BankEntry(
        item=item,
        accepted_answer_weights=(0.75, 0.25),
        eligible_tags=tuple(t for t in all_tags if t in eligible),
    )


def build_fixture_bank(
    subject_counts: Mapping[str, int],
    *,
    multi_tag_pairs: int = 0,
    extra_tags: Sequence[str] = (),
) -> StapleExerciseBank:
    """Synthetic bank: ``subject_counts[s]`` single-tag items per subject, plus
    ``multi_tag_pairs`` items tagged with consecutive subject pairs, and ``extra_tags``
    (non-eligible tags) added to every multi-tag item."""
    subjects = tuple(sorted(subject_counts))
    entries: list[BankEntry] = []
    index = 0
    for subject in subjects:
        for _ in range(subject_counts[subject]):
            entries.append(synthetic_entry(index, (subject,), subjects))
            index += 1
    for k in range(multi_tag_pairs):
        pair = (subjects[k % len(subjects)], subjects[(k + 1) % len(subjects)], *extra_tags)
        entries.append(synthetic_entry(index, pair, subjects))
        index += 1
    return StapleExerciseBank(entries, subjects)
