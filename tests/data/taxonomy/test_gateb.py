"""Gate B evaluation on synthetic reviews: verdict logic, completeness, report wording."""

from __future__ import annotations

import pytest

from buildarticle.data.taxonomy import gateb as G
from buildarticle.data.taxonomy.models import AnnotationRow, TagScore, Taxonomy
from buildarticle.data.taxonomy.pilot import PilotItem, PilotSample, ReviewRow
from tests.data.taxonomy.builders import load_real_taxonomy

TRACKS = ("en_es", "es_en", "fr_en")
GATES = G.Gates(micro_f1_min=0.9, exact_match_min=0.8, pilot_per_track=6, review_fraction=0.2)
SUBJECTS = ("det.article", "noun.plural")


@pytest.fixture(scope="module")
def taxonomy() -> Taxonomy:
    return load_real_taxonomy()


def _sample(n: int = 6) -> PilotSample:
    items = []
    for t in TRACKS:
        for i in range(n):
            items.append(
                PilotItem(
                    item_key=f"{t}-{i}",
                    track=t,
                    pool="plain",
                    format="listen",
                    length_band="1-3",
                    weight=2.0,
                    reviewer_b=i < 3,
                )  # fmt: skip
            )
    return PilotSample(
        sample_version=1, taxonomy_version="v1.0.0", annotator_id="rule-based-ud", seed=1, salt="s",
        pool_quotas={}, reviewer_b_quotas={}, dense_min_tags={}, length_band_bounds=(1, 4, 8),
        population={t: {"plain": 12} for t in TRACKS}, unit="sentence", items=tuple(items),
    )  # fmt: skip


def _annotations(
    sample: PilotSample, subjects: tuple[str, ...] = SUBJECTS
) -> dict[str, AnnotationRow]:
    out = {}
    for p in sample.items:
        out[p.item_key] = AnnotationRow(
            item_key=p.item_key,
            track=p.track,
            taxonomy_version="v1.0.0",
            annotator_id="rule-based-ud",
            status="tagged",
            tags=tuple(TagScore(subject=s, confidence=0.9) for s in subjects),
            offline_training_subject=subjects[0],
            low_confidence=False,
            evidence=(),
        )
    return out


def _review(keys: list[str], tags: tuple[str, ...]) -> dict[str, ReviewRow]:
    return {k: ReviewRow(item_key=k, tags=tags, unclassifiable=not tags, note="") for k in keys}


def _run(
    taxonomy: Taxonomy,
    sample: PilotSample,
    annotations: dict[str, AnnotationRow],
    reviews: dict[str, dict[str, ReviewRow]],
    problems: dict[str, list[str]] | None = None,
) -> G.GateBResult:
    return G.evaluate_gate_b(
        taxonomy, sample, annotations, reviews, problems or {}, GATES, seed=5, resamples=60
    )


def test_perfect_agreement_meets_the_gates_but_flags_non_estimable_subjects(
    taxonomy: Taxonomy,
) -> None:
    sample = _sample()
    keys = [p.item_key for p in sample.items]
    b_keys = [p.item_key for p in sample.items if p.reviewer_b]
    result = _run(
        taxonomy, sample, _annotations(sample),
        {"A": _review(keys, SUBJECTS), "B": _review(b_keys, SUBJECTS)},
    )  # fmt: skip
    assert result.verdict == "met"
    assert result.comparisons[0].micro_f1.point == 1.0
    assert result.comparisons[0].exact.point == 1.0
    assert result.weighted is not None and result.weighted.micro_f1.point == 1.0
    assert any("non-estimable" in r for r in result.reasons), "rare subjects are not validated"
    stats = {s.subject: s for s in result.subject_stats}
    assert stats["det.article"].support == 18 and stats["det.article"].estimable
    assert stats["verb.modal"].support == 0 and not stats["verb.modal"].estimable
    report = G.render_report(result, taxonomy, _sample())
    assert "AI-assisted independent review" in report
    assert "not human ground truth" in report
    assert "**Verdict: MET**" in report
    assert "proposed" in report


def test_classifier_errors_make_the_verdict_not_met(taxonomy: Taxonomy) -> None:
    sample = _sample()
    keys = [p.item_key for p in sample.items]
    b_keys = [p.item_key for p in sample.items if p.reviewer_b]
    # reviewers say only det.article: the classifier over-tags noun.plural everywhere
    result = _run(
        taxonomy, sample, _annotations(sample),
        {"A": _review(keys, ("det.article",)), "B": _review(b_keys, ("det.article",))},
    )  # fmt: skip
    assert result.verdict == "not met"
    assert result.comparisons[0].micro_f1.point == pytest.approx(2 / 3)
    assert result.comparisons[0].exact.point == 0.0
    assert any("gate not reached" in r for r in result.reasons)
    assert "NOT MET" in G.render_report(result, taxonomy, sample)


def test_missing_reviewer_or_items_is_incomplete(taxonomy: Taxonomy) -> None:
    sample = _sample()
    keys = [p.item_key for p in sample.items]
    ann = _annotations(sample)
    only_a = _run(taxonomy, sample, ann, {"A": _review(keys, SUBJECTS)})
    assert only_a.verdict == "incomplete" and any(
        "reviewer B file is missing" in r for r in only_a.reasons
    )
    none = _run(taxonomy, sample, ann, {})
    assert none.verdict == "incomplete" and none.comparisons == []
    partial = _run(
        taxonomy, sample, ann,
        {"A": _review(keys[:-3], SUBJECTS), "B": _review(keys[:2], SUBJECTS)},
    )  # fmt: skip
    assert partial.verdict == "incomplete"
    assert any("did not review" in r for r in partial.reasons)
    report = G.render_report(none, taxonomy, sample)
    assert "INCOMPLETE" in report and "No metrics were computed" in report


def test_invalid_review_rows_make_it_incomplete(taxonomy: Taxonomy) -> None:
    sample = _sample()
    keys = [p.item_key for p in sample.items]
    b_keys = [p.item_key for p in sample.items if p.reviewer_b]
    result = _run(
        taxonomy, sample, _annotations(sample),
        {"A": _review(keys, SUBJECTS), "B": _review(b_keys, SUBJECTS)},
        {"A": ["line 3: unknown subject ids ['x']"]},
    )  # fmt: skip
    assert result.verdict == "incomplete"
    assert any("reviewer A: line 3" in r for r in result.reasons)


def test_sample_smaller_than_the_gate_is_incomplete(taxonomy: Taxonomy) -> None:
    sample = _sample(n=4)
    keys = [p.item_key for p in sample.items]
    result = _run(
        taxonomy, sample, _annotations(sample),
        {"A": _review(keys, SUBJECTS), "B": _review(keys[:4], SUBJECTS)},
    )  # fmt: skip
    assert result.verdict == "incomplete"
    assert any("fewer than the required 6" in r for r in result.reasons)


def test_unclassifiable_confusion_and_reviewer_disagreement(taxonomy: Taxonomy) -> None:
    sample = _sample()
    keys = [p.item_key for p in sample.items]
    b_keys = [p.item_key for p in sample.items if p.reviewer_b]
    ann = _annotations(sample)
    a_rev = _review(keys, SUBJECTS)
    a_rev[keys[0]] = ReviewRow(item_key=keys[0], tags=(), unclassifiable=True, note="parser")
    b_rev = _review(b_keys, ("det.article",))
    result = _run(taxonomy, sample, ann, {"A": a_rev, "B": b_rev})
    assert result.reviewer_unclassifiable["A"] == (1, 18)
    assert any(
        "classifier=tagged, reviewer A=unclass" in k for k in result.unclassifiable_confusion
    )
    assert any("inter-reviewer micro-F1" in r for r in result.reasons)
    assert result.kappa["noun.plural"] is None or result.kappa["noun.plural"] <= 1.0
