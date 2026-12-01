"""T1.2 tests: bank hash check and the paired exogenous agenda (FSE)."""

from __future__ import annotations

import hashlib
import shutil
from pathlib import Path

import pytest

from buildarticle.fse import agenda as ag
from buildarticle.fse import contracts as c
from buildarticle.longitudinal.staple import BANK_FILE, FINGERPRINT_FILE, StapleExerciseBank


def _sha256_of(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


@pytest.fixture(scope="module")
def bank() -> StapleExerciseBank:
    return ag.load_bank_and_check_hash()


@pytest.fixture(scope="module")
def agendas(bank: StapleExerciseBank) -> dict[int, ag.Agenda]:
    return {replica: ag.build_agenda(replica, bank=bank) for replica in c.REPLICAS}


def test_bank_is_the_pinned_snapshot(bank: StapleExerciseBank) -> None:
    assert bank.items_sha256 == ag.BANK_ITEMS_SHA256
    assert bank.bank_fingerprint == ag.BANK_FINGERPRINT
    assert len(bank) == ag.BANK_N_ITEMS
    assert len(bank.eligible_subjects()) == c.SUBJECT_POOL_SIZE


def test_corrupted_copy_fails_the_hash_check(tmp_path: Path) -> None:
    """A byte-changed copy of the real bank must fail; the real bank is never modified."""
    real_bank_file = ag.DEFAULT_BANK_DIR / BANK_FILE
    real_before = _sha256_of(real_bank_file)
    copy_dir = tmp_path / "bank_copy"
    copy_dir.mkdir()
    copied_bank = copy_dir / BANK_FILE
    try:
        shutil.copyfile(real_bank_file, copied_bank)
        shutil.copyfile(ag.DEFAULT_BANK_DIR / FINGERPRINT_FILE, copy_dir / FINGERPRINT_FILE)
        ag.load_bank_and_check_hash(copy_dir)  # the untouched copy passes

        data = bytearray(copied_bank.read_bytes())
        position = data.index(b"a")
        data[position] = ord("b")
        copied_bank.write_bytes(bytes(data))
        with pytest.raises(ag.BankHashMismatch):
            ag.load_bank_and_check_hash(copy_dir)
    finally:
        copied_bank.unlink(missing_ok=True)
    assert _sha256_of(real_bank_file) == real_before == ag.BANK_ITEMS_SHA256


def test_tampered_metadata_fails_the_hash_check(tmp_path: Path) -> None:
    copy_dir = tmp_path / "bank_meta"
    copy_dir.mkdir()
    copied_bank = copy_dir / BANK_FILE
    try:
        shutil.copyfile(ag.DEFAULT_BANK_DIR / BANK_FILE, copied_bank)
        meta = (ag.DEFAULT_BANK_DIR / FINGERPRINT_FILE).read_text(encoding="utf-8")
        (copy_dir / FINGERPRINT_FILE).write_text(
            meta.replace(ag.BANK_ITEMS_SHA256, "0" * 64), encoding="utf-8"
        )
        with pytest.raises(ag.BankHashMismatch):
            ag.load_bank_and_check_hash(copy_dir)
    finally:
        copied_bank.unlink(missing_ok=True)


def test_no_exercise_or_subject_repeats_within_a_lesson(
    agendas: dict[int, ag.Agenda], bank: StapleExerciseBank
) -> None:
    for agenda in agendas.values():
        assert len(agenda.lessons) == c.N_LESSONS
        assert agenda.statistics(bank)["in_lesson_duplicates"] == 0
        for lesson in agenda.lessons:
            assert len(lesson.subjects) == c.SUBJECTS_PER_LESSON
            assert len(set(lesson.subjects)) == c.SUBJECTS_PER_LESSON
            assert len(lesson.draws) == c.OUTCOMES_PER_LESSON
            exercise_ids = [eid for _, eid in lesson.draws]
            assert len(set(exercise_ids)) == c.OUTCOMES_PER_LESSON
            for subject, eid in lesson.draws:
                assert subject in lesson.subjects
                assert subject in bank.item(eid).all_tags


def test_each_subject_receives_two_distinct_exercises_per_appearance(
    agendas: dict[int, ag.Agenda],
) -> None:
    for agenda in agendas.values():
        for lesson in agenda.lessons:
            for subject in lesson.subjects:
                drawn = [eid for s, eid in lesson.draws if s == subject]
                assert len(drawn) == c.EXERCISES_PER_SUBJECT
                assert len(set(drawn)) == c.EXERCISES_PER_SUBJECT


def test_draw_and_reuse_accounting_is_consistent(agendas: dict[int, ag.Agenda]) -> None:
    for agenda in agendas.values():
        stats = agenda.statistics()
        assert stats["draws"] == c.N_LESSONS * c.OUTCOMES_PER_LESSON
        assert stats["repeated_exercise_draws"] == stats["draws"] - stats["distinct_exercises"]
        assert stats["reused_exercise_draws"] == stats["repeated_exercise_draws"]
        assert stats["reuse_events"] == len(stats["reuse_event_list"])
        for event in agenda.reuse_events:
            assert len(event.reused_exercise_ids) == len(event.first_lessons)
            assert all(first < event.lesson for first in event.first_lessons)


def test_reuse_stays_within_the_design_alert(agendas: dict[int, ag.Agenda]) -> None:
    for agenda in agendas.values():
        assert agenda.statistics()["reuse_fraction"] <= ag.REUSE_ALERT_FRACTION


def test_same_replica_gives_the_same_agenda(
    bank: StapleExerciseBank, agendas: dict[int, ag.Agenda]
) -> None:
    again = ag.build_agenda(1, bank=bank)
    assert again.sha256() == agendas[1].sha256()
    assert again.lessons == agendas[1].lessons


def test_different_replicas_give_different_agendas(agendas: dict[int, ag.Agenda]) -> None:
    assert len({agenda.sha256() for agenda in agendas.values()}) == 3


def test_dry_run_statistics_are_reproduced(bank: StapleExerciseBank) -> None:
    result = ag.dry_run_reproduction(bank)
    assert result["distinct_exercises"] == 1594
    assert result["reuse_events"] == 3
    assert result["matches_expected"] is True


def test_replica_argument_is_validated() -> None:
    with pytest.raises(ValueError):
        ag.build_agenda(4)
