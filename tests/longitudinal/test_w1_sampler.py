"""W1: exogenous subject sampler (synthetic fixtures only)."""

from __future__ import annotations

import inspect
from collections import Counter
from collections.abc import Sequence
from pathlib import Path

import pytest

import buildarticle.longitudinal.sampler as sampler_module
from buildarticle.longitudinal.contracts import (
    ExerciseItem,
    InsufficientCoverage,
    LessonPlan,
    SubjectSampler,
)
from buildarticle.longitudinal.sampler import (
    ExogenousSubjectSampler,
    SamplingConfig,
    content_fingerprint,
    exposure_statistics,
    load_sampling_config,
    schedule_document,
    schedule_key,
    subject_days,
)
from buildarticle.longitudinal.staple import StapleExerciseBank, build_fixture_bank

ROOT = Path(__file__).resolve().parents[2]
SUBJECTS = [f"s.{i:02d}" for i in range(21)]


def bank(per_subject: int = 40, multi: int = 30) -> StapleExerciseBank:
    return build_fixture_bank(dict.fromkeys(SUBJECTS, per_subject), multi_tag_pairs=multi)


def test_sampler_signature_admits_no_prediction_or_outcome() -> None:
    params = list(inspect.signature(ExogenousSubjectSampler.schedule).parameters)
    assert params == ["self", "trajectory_id", "seed"]
    assert list(inspect.signature(ExogenousSubjectSampler.build).parameters) == [
        "self",
        "trajectory_id",
        "seed",
    ]
    names = set(vars(sampler_module))
    for forbidden in ("PredictionRecord", "HistorySnapshot", "HistoricalEvent", "CorrectionResult"):
        assert forbidden not in names


def test_schedule_shape_and_determinism() -> None:
    s = ExogenousSubjectSampler(bank())
    view: SubjectSampler = s
    plans = view.schedule("lp1-A-r1", 20261130)
    assert plans == s.schedule("lp1-A-r1", 20261130)
    assert len(plans) == 50
    for day, plan in enumerate(plans, start=1):
        assert plan.day == day and plan.lesson_id == f"lp1-A-r1/d{day:02d}"
        assert len(plan.sampled_subjects) == 4 == len(set(plan.sampled_subjects))
        assert len(plan.slots) == 8
        assert [slot.position for slot in plan.slots] == list(range(8))
        ids = [slot.exercise_id for slot in plan.slots]
        assert len(set(ids)) == 8  # a multi-tag item is used at most once per lesson
        assert Counter(slot.target_subject for slot in plan.slots) == dict.fromkeys(
            plan.sampled_subjects, 2
        )
        for slot in plan.slots:
            assert slot.target_subject in slot.all_tags
    first = plans[0]
    assert [slot.target_subject for slot in first.slots[:4]] == list(first.sampled_subjects)


def test_no_exercise_reuse_within_trajectory_when_pool_allows() -> None:
    result = ExogenousSubjectSampler(bank()).build("lp1-A-r1", 3)
    ids = [slot.exercise_id for plan in result.plans for slot in plan.slots]
    assert len(ids) == len(set(ids)) == 400
    assert result.reuse_events == ()


def test_reuse_fallback_is_reported_and_insufficiency_raises() -> None:
    small = build_fixture_bank(dict.fromkeys(SUBJECTS[:5], 4))
    cfg = SamplingConfig(subjects_per_lesson=4, exercises_per_subject=2)
    result = ExogenousSubjectSampler(small, cfg).build("lp1-A-r1", 1)
    assert result.reuse_events  # 5 subjects x 4 items cannot feed 50 lessons without reuse
    for plan in result.plans:
        assert len({slot.exercise_id for slot in plan.slots}) == 8
    tiny = build_fixture_bank(dict.fromkeys(SUBJECTS[:4], 1))
    with pytest.raises(InsufficientCoverage):
        ExogenousSubjectSampler(tiny, cfg).schedule("lp1-A-r1", 1)
    too_few_subjects = build_fixture_bank(dict.fromkeys(SUBJECTS[:3], 10))
    with pytest.raises(InsufficientCoverage):
        ExogenousSubjectSampler(too_few_subjects, cfg).schedule("lp1-A-r1", 1)
    strict = SamplingConfig(avoid_exercise_reuse_within_trajectory=False)
    plans = ExogenousSubjectSampler(small, strict).schedule("lp1-A-r1", 1)
    assert len(plans) == 50


@pytest.mark.parametrize(("n_subjects", "per_day"), [(21, 4), (5, 4), (7, 3), (4, 4), (9, 2)])
def test_balanced_exposure_at_every_day(n_subjects: int, per_day: int) -> None:
    subjects = SUBJECTS[:n_subjects]
    for seed in range(5):
        days = subject_days(subjects, n_days=50, per_day=per_day, seed=seed, key="k")
        counts: Counter[str] = Counter()
        for chosen in days:
            assert len(set(chosen)) == per_day
            counts.update(chosen)
            values = [counts[s] for s in subjects]
            assert max(values) - min(values) <= 1


def test_paired_design_shares_content_across_profiles() -> None:
    s = ExogenousSubjectSampler(bank())
    a, d, a2 = (s.schedule(t, 11) for t in ("lp1-A-r1", "lp1-D-r1", "lp1-A-r2"))
    assert content_fingerprint(a) == content_fingerprint(d)
    assert content_fingerprint(a) != content_fingerprint(a2)
    assert a[0].trajectory_id == "lp1-A-r1" and d[0].trajectory_id == "lp1-D-r1"
    unpaired = ExogenousSubjectSampler(bank(), SamplingConfig(paired_schedule=False))
    assert content_fingerprint(unpaired.schedule("lp1-A-r1", 11)) != content_fingerprint(
        unpaired.schedule("lp1-D-r1", 11)
    )
    assert schedule_key("lp1-D-r3", paired=True) == "lp1-pair-r3"
    with pytest.raises(ValueError):
        schedule_key("lp1-A-x", paired=True)


class RecordingBank:
    """Proxy that records every retrieval request the sampler makes."""

    def __init__(self, inner: StapleExerciseBank) -> None:
        self.inner = inner
        self.bank_fingerprint = inner.bank_fingerprint
        self.calls: list[tuple[str, str, int, int, tuple[str, ...], tuple[str, ...]]] = []

    def eligible_subjects(self) -> tuple[str, ...]:
        return self.inner.eligible_subjects()

    def item(self, exercise_id: str) -> ExerciseItem:
        return self.inner.item(exercise_id)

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
        result = self.inner.retrieve(
            subject_id,
            trajectory_id=trajectory_id,
            lesson_id=lesson_id,
            seed=seed,
            n=n,
            exclude=exclude,
        )
        self.calls.append((trajectory_id, lesson_id, seed, n, tuple(exclude), result))
        return result


def test_schedule_is_invariant_to_prediction_like_state() -> None:
    reference = ExogenousSubjectSampler(bank()).schedule("lp1-A-r1", 5)
    # an engine would hold predictions/outcomes; none of them can reach the sampler
    predictions: dict[str, list[float]] = {"P": [0.9] * 21}
    fake_engine_state = {"predictions": predictions, "outcomes": [1, 0, 1]}
    recorder = RecordingBank(bank())
    again = ExogenousSubjectSampler(recorder).schedule("lp1-A-r1", 5)
    predictions["P"] = [0.1] * 21
    assert fake_engine_state["predictions"] is predictions
    assert again == reference
    # the only state passed to retrieval is the schedule built so far
    scheduled: set[str] = set()
    for key, lesson, seed, n, exclude, result in recorder.calls:
        assert key == "lp1-pair-r1" and lesson.startswith(key) and seed == 5 and n == 2
        assert set(exclude) <= scheduled
        scheduled.update(result)
    assert len(recorder.calls) == 200 and len(scheduled) == 400


def test_documents_statistics_and_config_file() -> None:
    cfg = load_sampling_config(ROOT / "configs/longitudinal/sampling_v1.json")
    assert cfg == SamplingConfig()
    b = bank()
    s = ExogenousSubjectSampler(b, cfg)
    result = s.build("lp1-A-r1", 20261130)
    doc = schedule_document(result, cfg, b.bank_fingerprint)
    assert doc == schedule_document(s.build("lp1-A-r1", 20261130), cfg, b.bank_fingerprint)
    assert len(doc["schedule_fingerprint"]) == 64
    stats = exposure_statistics(result.plans, b.eligible_subjects(), 50)
    assert stats["exercises_total"] == stats["distinct_exercises"] == 400
    assert stats["lessons_per_subject_max"] - stats["lessons_per_subject_min"] <= 1
    assert sum(v["lessons"] for v in stats["per_subject"].values()) == 200
    assert stats["gap_days_min"] >= 1


def test_blocked_slot_order() -> None:
    plans: tuple[LessonPlan, ...] = ExogenousSubjectSampler(
        bank(), SamplingConfig(slot_order="blocked")
    ).schedule("lp1-A-r1", 2)
    subjects = [slot.target_subject for slot in plans[0].slots]
    assert subjects == [s for s in plans[0].sampled_subjects for _ in range(2)]
