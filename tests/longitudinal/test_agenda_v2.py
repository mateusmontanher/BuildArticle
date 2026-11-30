import pytest

from buildarticle.longitudinal.agenda_v2 import audit_agenda, subject_agenda


def test_candidate_is_exogenous_reproducible_and_auditable() -> None:
    subjects = [f"s{i}" for i in range(21)]
    agenda = subject_agenda(subjects, seed=42)
    assert agenda == subject_agenda(list(reversed(subjects)), seed=42)
    assert len(agenda) == 50
    assert all(len(set(day)) == 4 for day in agenda)
    audit = audit_agenda(agenda)
    coverage = audit["target_lesson_exposures"]
    assert isinstance(coverage, dict)
    assert sum(coverage.values()) == 200
    gaps = audit["gap_support"]
    assert isinstance(gaps, dict)
    assert sum(gaps.values()) == 200
    assert all(gaps[category] > 0 for category in ("first", "1", "2-3", "4-7", "8+"))


def test_invalid_agenda_rejected() -> None:
    with pytest.raises(ValueError):
        subject_agenda(["a", "a"], seed=1)
    with pytest.raises(ValueError):
        audit_agenda([["a", "a"]])
