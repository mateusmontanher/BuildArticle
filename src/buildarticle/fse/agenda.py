"""Exogenous paired agenda of the FSE (T1.2).

One agenda per replica, shared by profiles A, D and E and by both calendars of that replica.
Each of the 200 lessons draws 4 distinct subject tags out of the 21 eligible subjects and 2
distinct exercises per subject. The agenda depends only on the bank, the derived seed and the
replica; it never depends on predictions, outcomes or simulator state.

Sampling semantics (mirrored, not imported with its defaults):

* subject schedule: ``buildarticle.longitudinal.agenda_v2.subject_agenda`` called explicitly with
  ``lessons=200`` and ``per_lesson=4``. Its 50-lesson default is not used. This function is
  frozen and read-only; calling it reproduces the semantics used by the LP2 pair agenda;
* exercises: ``StapleExerciseBank.retrieve`` (frozen, read-only) with exclusion of exercises
  already used earlier in the trajectory. When a subject has fewer than 2 unused candidates, the
  retrieval falls back to the exercises of earlier lessons and each such exercise is recorded as
  a reuse event. In-lesson duplicates are never permitted.

The bank is loaded through ``buildarticle.longitudinal.staple.load_bank`` and the SHA-256 of the
bank file is additionally pinned to the value recorded in ``bank_fingerprint.json``.

Command line (offline report, no model call):

    python -m buildarticle.fse.agenda --report runs/fse-v1/diagnostics/t1_agenda_report.json
"""

from __future__ import annotations

import argparse
import hashlib
import json
from collections import Counter
from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Final

from buildarticle.fse import contracts as c
from buildarticle.longitudinal.agenda_v2 import subject_agenda
from buildarticle.longitudinal.contracts import ExerciseSlot, InsufficientCoverage
from buildarticle.longitudinal.staple import (
    BANK_FILE,
    FINGERPRINT_FILE,
    StapleExerciseBank,
    load_bank,
)

REPO_ROOT: Final = Path(__file__).resolve().parents[3]
DEFAULT_BANK_DIR: Final = REPO_ROOT / "runs" / "longitudinal-pilot-v1" / "bank"

# Pinned identities of the frozen STAPLE bank (runs/longitudinal-pilot-v1/bank).
BANK_ITEMS_SHA256: Final = "91e14f1ec5a421bfd9281054e3f59500afa855697dabe02c2d82c07696bf2484"
BANK_FINGERPRINT: Final = "28ab38f7739b356bc13f33b81f065ce5edc172c0f04f1a8e99b76819ab2626c4"
BANK_N_ITEMS: Final = 4981

AGENDA_FORMAT: Final = "fse-agenda-v1"
REUSE_ALERT_FRACTION: Final = 0.01  # design rule: report (never silently change) above 1 %

# Dry-run reproduction (reported in the T1.2 statistics): the LP2 pair key with seed 20261201.
DRY_RUN_SEED: Final = 20261201
DRY_RUN_KEY: Final = "lp2-pair-r1"
DRY_RUN_EXPECTED: Final = {"distinct_exercises": 1594, "reuse_events": 3}


class AgendaError(ValueError):
    """The agenda or the bank does not satisfy a T1.2 invariant."""


class BankHashMismatch(AgendaError):
    """The bank snapshot differs from the pinned SHA-256 or fingerprint."""


# --------------------------------------------------------------------------------------------
# Bank loading with the hash check
# --------------------------------------------------------------------------------------------


def load_bank_and_check_hash(bank_dir: Path | str | None = None) -> StapleExerciseBank:
    """Load the frozen STAPLE bank after checking its file hash and fingerprint.

    The bank file SHA-256 must equal the pinned ``BANK_ITEMS_SHA256`` and the metadata file must
    record the same value. ``load_bank`` then re-checks the canonical lines and the fingerprint.
    """
    directory = Path(bank_dir) if bank_dir is not None else DEFAULT_BANK_DIR
    raw = (directory / BANK_FILE).read_bytes()
    digest = hashlib.sha256(raw).hexdigest()
    if digest != BANK_ITEMS_SHA256:
        raise BankHashMismatch(f"bank file SHA-256 {digest} differs from the pinned value")
    meta = json.loads((directory / FINGERPRINT_FILE).read_text("utf-8"))
    if meta.get("items_sha256") != BANK_ITEMS_SHA256:
        raise BankHashMismatch("bank_fingerprint.json items_sha256 differs from the pinned value")
    if meta.get("bank_fingerprint") != BANK_FINGERPRINT:
        raise BankHashMismatch("bank_fingerprint.json fingerprint differs from the pinned value")
    bank = load_bank(directory, expected_fingerprint=BANK_FINGERPRINT)
    if len(bank) != BANK_N_ITEMS:
        raise AgendaError(f"bank has {len(bank)} items, expected {BANK_N_ITEMS}")
    if len(bank.eligible_subjects()) != c.SUBJECT_POOL_SIZE:
        raise AgendaError("bank must expose exactly 21 eligible subjects")
    return bank


# --------------------------------------------------------------------------------------------
# Agenda structures
# --------------------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class LessonDraw:
    lesson: int
    """Lesson index k (1-based)."""
    subjects: tuple[str, ...]
    """Four distinct subject tags in schedule order."""
    draws: tuple[tuple[str, str], ...]
    """Eight ``(subject, exercise_id)`` pairs in slot order (round-major, then subject)."""
    draw_tags: tuple[tuple[str, ...], ...]
    """Approved ``all_tags`` of each drawn exercise, in the same order as ``draws``."""

    @property
    def lesson_index(self) -> int:
        """Alias used by the T2 engine bridge (``lesson_index``)."""
        return self.lesson

    @property
    def sampled_subjects(self) -> tuple[str, ...]:
        """Alias used by the T2 engine bridge (``sampled_subjects``)."""
        return self.subjects

    @property
    def slots(self) -> tuple[ExerciseSlot, ...]:
        """Slots with ``position``, ``target_subject``, ``exercise_id`` and ``all_tags``."""
        pairs = zip(self.draws, self.draw_tags, strict=True)
        return tuple(
            ExerciseSlot(position=position, target_subject=subject, exercise_id=eid, all_tags=tags)
            for position, ((subject, eid), tags) in enumerate(pairs)
        )


@dataclass(frozen=True, slots=True)
class ReuseEvent:
    """One subject-level draw (lesson x subject) that returned exercises already used earlier."""

    lesson: int
    subject: str
    reused_exercise_ids: tuple[str, ...]
    first_lessons: tuple[int, ...]
    """Lesson of first use of each reused exercise, in the same order."""


@dataclass(frozen=True, slots=True)
class Agenda:
    replica: int | None
    master_seed: int | None
    seed: int
    retrieval_key: str
    lessons: tuple[LessonDraw, ...]
    reuse_events: tuple[ReuseEvent, ...]

    def __iter__(self) -> Iterator[LessonDraw]:
        return iter(self.lessons)

    def __len__(self) -> int:
        return len(self.lessons)

    def exercise_ids(self) -> list[str]:
        return [eid for lesson in self.lessons for _, eid in lesson.draws]

    def document(self) -> list[dict[str, Any]]:
        return [
            {
                "lesson": lesson.lesson,
                "subjects": list(lesson.subjects),
                "draws": [[s, e] for s, e in lesson.draws],
            }
            for lesson in self.lessons
        ]

    def sha256(self) -> str:
        return c.sha256_of_json(self.document())

    def statistics(self, bank: StapleExerciseBank | None = None) -> dict[str, Any]:
        draws = self.exercise_ids()
        distinct = len(set(draws))
        exposures: Counter[str] = Counter()
        draw_counts: Counter[str] = Counter()
        in_lesson_duplicates = 0
        for lesson in self.lessons:
            exposures.update(lesson.subjects)
            draw_counts.update(s for s, _ in lesson.draws)
            if len(set(lesson.subjects)) != len(lesson.subjects):
                in_lesson_duplicates += 1
            if len({eid for _, eid in lesson.draws}) != len(lesson.draws):
                in_lesson_duplicates += 1
        reused_draws = sum(len(e.reused_exercise_ids) for e in self.reuse_events)
        reuse_fraction = reused_draws / len(draws) if draws else 0.0
        stats: dict[str, Any] = {
            "format": AGENDA_FORMAT,
            "replica": self.replica,
            "master_seed": self.master_seed,
            "seed": self.seed,
            "retrieval_key": self.retrieval_key,
            "lessons": len(self.lessons),
            "draws": len(draws),
            "distinct_exercises": distinct,
            "repeated_exercise_draws": len(draws) - distinct,
            "reused_exercise_draws": reused_draws,
            "reuse_events": len(self.reuse_events),
            "reuse_fraction": reuse_fraction,
            "reuse_above_design_alert": reuse_fraction > REUSE_ALERT_FRACTION,
            "in_lesson_duplicates": in_lesson_duplicates,
            "subject_lesson_exposures": dict(sorted(exposures.items())),
            "subject_exercise_draws": dict(sorted(draw_counts.items())),
            "reuse_event_list": [
                {
                    "lesson": e.lesson,
                    "subject": e.subject,
                    "reused_exercise_ids": list(e.reused_exercise_ids),
                    "first_lessons": list(e.first_lessons),
                }
                for e in self.reuse_events
            ],
            "agenda_sha256": self.sha256(),
        }
        if bank is not None:
            pool = {s: len(bank.exercise_ids(s)) for s in bank.eligible_subjects()}
            margin = {s: pool[s] - draw_counts.get(s, 0) for s in pool}
            stats["subject_pool_size"] = dict(sorted(pool.items()))
            stats["min_pool_margin"] = min(margin.values())
            stats["min_pool_margin_subject"] = min(margin, key=lambda s: (margin[s], s))
        return stats


# --------------------------------------------------------------------------------------------
# Construction
# --------------------------------------------------------------------------------------------


def _build_core(
    bank: StapleExerciseBank,
    *,
    seed: int,
    key: str,
    replica: int | None,
    master_seed: int | None,
) -> Agenda:
    subjects = bank.eligible_subjects()
    schedule = subject_agenda(
        subjects,
        seed=seed,
        lessons=c.N_LESSONS,
        per_lesson=c.SUBJECTS_PER_LESSON,
    )
    if len(schedule) != c.N_LESSONS:
        raise AgendaError("subject schedule has the wrong number of lessons")
    used: set[str] = set()
    first_use: dict[str, int] = {}
    lessons: list[LessonDraw] = []
    reuse: list[ReuseEvent] = []
    for lesson_index, targets in enumerate(schedule, start=1):
        today: set[str] = set()
        picks: dict[str, tuple[str, ...]] = {}
        for subject in targets:
            kwargs: dict[str, Any] = {
                "trajectory_id": key,
                "lesson_id": f"{key}/d{lesson_index:02d}",
                "seed": seed,
                "n": c.EXERCISES_PER_SUBJECT,
            }
            try:
                ids = bank.retrieve(subject, exclude=sorted(used | today), **kwargs)
            except InsufficientCoverage:
                # Fallback: the subject's unused pool is exhausted; earlier exercises may return.
                ids = bank.retrieve(subject, exclude=sorted(today), **kwargs)
            if len(ids) != c.EXERCISES_PER_SUBJECT or len(set(ids)) != len(ids):
                raise AgendaError(f"lesson {lesson_index}: retrieval returned repeated ids")
            if today.intersection(ids):
                raise AgendaError(f"lesson {lesson_index}: exercise repeated within the lesson")
            for eid in ids:
                if subject not in bank.item(eid).all_tags:
                    raise AgendaError(f"lesson {lesson_index}: {eid} lacks subject {subject}")
            reused_here = tuple(eid for eid in ids if eid in used)
            if reused_here:
                reuse.append(
                    ReuseEvent(
                        lesson=lesson_index,
                        subject=subject,
                        reused_exercise_ids=reused_here,
                        first_lessons=tuple(first_use[eid] for eid in reused_here),
                    )
                )
            picks[subject] = ids
            today.update(ids)
        draws = tuple(
            (subject, picks[subject][round_index])
            for round_index in range(c.EXERCISES_PER_SUBJECT)
            for subject in targets
        )
        draw_tags = tuple(bank.item(eid).all_tags for _, eid in draws)
        lessons.append(LessonDraw(lesson_index, tuple(targets), draws, draw_tags))
        for eid in today:
            first_use.setdefault(eid, lesson_index)
        used.update(today)
    return Agenda(
        replica=replica,
        master_seed=master_seed,
        seed=seed,
        retrieval_key=key,
        lessons=tuple(lessons),
        reuse_events=tuple(reuse),
    )


def build_agenda(
    replica: int,
    *,
    master_seed: int = c.MASTER_SEED,
    bank: StapleExerciseBank | None = None,
) -> Agenda:
    """Agenda of one replica (seed purpose ``agenda``); the same for A, D and E."""
    if replica not in c.REPLICAS:
        raise ValueError(f"replica must be one of {c.REPLICAS}, got {replica!r}")
    seed = c.derive_seed("agenda", replica=replica, master_seed=master_seed)
    loaded = bank if bank is not None else load_bank_and_check_hash()
    return _build_core(
        loaded,
        seed=seed,
        key=f"fse-agenda-r{replica}",
        replica=replica,
        master_seed=master_seed,
    )


def dry_run_reproduction(bank: StapleExerciseBank | None = None) -> dict[str, Any]:
    """Reproduce the coordinator's dry run (seed 20261201, key ``lp2-pair-r1``, 200 lessons)."""
    loaded = bank if bank is not None else load_bank_and_check_hash()
    agenda = _build_core(
        loaded,
        seed=DRY_RUN_SEED,
        key=DRY_RUN_KEY,
        replica=None,
        master_seed=None,
    )
    distinct = len(set(agenda.exercise_ids()))
    reuse_events = len(agenda.reuse_events)
    return {
        "seed": DRY_RUN_SEED,
        "retrieval_key": DRY_RUN_KEY,
        "distinct_exercises": distinct,
        "reuse_events": reuse_events,
        "reused_exercise_draws": sum(len(e.reused_exercise_ids) for e in agenda.reuse_events),
        "expected": DRY_RUN_EXPECTED,
        "matches_expected": distinct == DRY_RUN_EXPECTED["distinct_exercises"]
        and reuse_events == DRY_RUN_EXPECTED["reuse_events"],
        "reuse_subjects": sorted({e.subject for e in agenda.reuse_events}),
    }


def build_report(bank: StapleExerciseBank | None = None) -> dict[str, Any]:
    loaded = bank if bank is not None else load_bank_and_check_hash()
    per_replica = {str(r): build_agenda(r, bank=loaded).statistics(loaded) for r in c.REPLICAS}
    return {
        "format": "fse-t1-agenda-report-v1",
        "bank_items_sha256": BANK_ITEMS_SHA256,
        "bank_fingerprint": BANK_FINGERPRINT,
        "bank_items": len(loaded),
        "eligible_subjects": list(loaded.eligible_subjects()),
        "master_seed": c.MASTER_SEED,
        "per_replica": per_replica,
        "dry_run_reproduction": dry_run_reproduction(loaded),
        "reuse_alert_fraction": REUSE_ALERT_FRACTION,
    }


def _summaries(report: dict[str, Any]) -> Sequence[str]:
    lines = []
    for replica, stats in report["per_replica"].items():
        lines.append(
            f"replica {replica}: distinct {stats['distinct_exercises']} / draws "
            f"{stats['draws']}, reuse events {stats['reuse_events']}, reused draws "
            f"{stats['reused_exercise_draws']} ({stats['reuse_fraction']:.4f}), in-lesson "
            f"duplicates {stats['in_lesson_duplicates']}, min pool margin "
            f"{stats['min_pool_margin']}"
        )
    return lines


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="FSE T1.2 agenda report (offline).")
    parser.add_argument("--report", type=Path, required=True, help="output JSON path")
    args = parser.parse_args(argv)
    report = build_report()
    args.report.parent.mkdir(parents=True, exist_ok=True)
    args.report.write_text(
        json.dumps(report, indent=2, sort_keys=True, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    for line in _summaries(report):
        print(line)
    print("dry run reproduction:", report["dry_run_reproduction"]["matches_expected"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
