from buildarticle.longitudinal.agenda_v2 import audit_agenda, paired_exercise_agenda, subject_agenda
from buildarticle.longitudinal.sampler import content_fingerprint
from buildarticle.longitudinal.simulator.profiles import DEFAULT_PROFILES_PATH, load_profiles
from buildarticle.longitudinal.simulator.retention_v2 import controlled_curves
from buildarticle.longitudinal.simulator.synthetic import SyntheticBank


def test_agenda_is_seeded_balanced_and_auditable() -> None:
    subjects = [f"s{i:02d}" for i in range(16)]
    agenda = subject_agenda(subjects, seed=11)
    assert agenda == subject_agenda(list(reversed(subjects)), seed=11)
    assert agenda != subject_agenda(subjects, seed=12)
    assert len(agenda) == 50 and all(len(set(day)) == 4 for day in agenda)
    audit = audit_agenda(agenda)
    counts = audit["target_lesson_exposures"]
    assert isinstance(counts, dict)
    assert max(counts.values()) - min(counts.values()) <= 3
    support = audit["gap_support"]
    assert isinstance(support, dict)
    assert sum(support.values()) == 200
    assert support["first"] == 16


def test_agenda_21_subjects_has_support_in_all_gap_bins_across_seeds() -> None:
    subjects = [f"s{i:02d}" for i in range(21)]
    for seed in range(1, 11):
        audit = audit_agenda(subject_agenda(subjects, seed=seed))
        support = audit["gap_support"]
        counts = audit["target_lesson_exposures"]
        assert isinstance(support, dict) and isinstance(counts, dict)
        assert all(support[key] > 0 for key in ("1", "2-3", "4-7", "8+"))
        assert max(counts.values()) - min(counts.values()) <= 3


def test_paired_exercises_are_identical_and_unique_within_lesson() -> None:
    bank = SyntheticBank(n_subjects=21, items_per_subject=20)
    pair = paired_exercise_agenda(bank, seed=3)
    assert pair == paired_exercise_agenda(bank, seed=3)
    assert len(pair.plans_a) == len(pair.plans_d) == 50
    assert content_fingerprint(pair.plans_a) == content_fingerprint(pair.plans_d)
    for lesson in pair.plans_a:
        assert len(lesson.slots) == len({s.exercise_id for s in lesson.slots}) == 8
        assert all(
            sum(s.target_subject == target for s in lesson.slots) == 2
            for target in lesson.sampled_subjects
        )


def test_controlled_retention_curves_are_reproducible_and_nonincreasing() -> None:
    profiles = load_profiles(DEFAULT_PROFILES_PATH)
    rows = controlled_curves(profiles, seeds=[1, 2, 3], gaps=[1, 8], practice_depths=[0, 3])
    assert rows == controlled_curves(profiles, seeds=[1, 2, 3], gaps=[1, 8], practice_depths=[0, 3])
    assert len(rows) == 24
    for i in range(0, len(rows), 2):
        assert float(rows[i]["recall"]) >= float(rows[i + 1]["recall"])
        assert 0 <= float(rows[i]["risk_proxy"]) <= 1
