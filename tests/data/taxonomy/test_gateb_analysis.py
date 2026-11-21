"""The descriptive Gate B error analysis on synthetic reviews."""

from __future__ import annotations

from buildarticle.data.taxonomy.gateb_analysis import render_analysis
from buildarticle.data.taxonomy.models import AnnotationRow, ItemContent, TagScore
from buildarticle.data.taxonomy.pilot import PilotItem, PilotSample, ReviewRow
from tests.data.taxonomy.builders import item, sentence_key_tokens

TRACKS = ("en_es", "es_en", "fr_en")


def _world() -> tuple[
    PilotSample, dict[str, AnnotationRow], dict[str, ItemContent], dict[str, dict[str, ReviewRow]]
]:
    sample_items, ann, items = [], {}, {}
    rev_a: dict[str, ReviewRow] = {}
    rev_b: dict[str, ReviewRow] = {}
    for t in TRACKS:
        for i in range(4):
            key = f"{t}-{i}"
            content = item(t, sentence_key_tokens(["w", f"x{i}"]), key=key)
            items[key] = content
            tags = ("det.article", "noun.plural") if i != 3 else ()
            ann[key] = AnnotationRow(
                item_key=key,
                track=t,
                taxonomy_version="v1.0.0",
                annotator_id="rule-based-ud",
                status="tagged" if tags else "unclassifiable",
                tags=tuple(TagScore(subject=s, confidence=0.9) for s in tags),
                offline_training_subject=tags[0] if tags else None,
                low_confidence=not tags,
                evidence=(),
            )
            ref = ("det.article",) if i == 0 else tags if i != 3 else ("adj.use",)
            rev_a[key] = ReviewRow(item_key=key, tags=ref, unclassifiable=not ref, note="n")
            if i < 2:
                rev_b[key] = ReviewRow(
                    item_key=key, tags=ref + (("prep.use",) if i == 1 else ()), unclassifiable=False
                )
            sample_items.append(
                PilotItem(
                    item_key=key,
                    track=t,
                    pool="plain",
                    format="listen",
                    length_band="1-3",
                    weight=1.0,
                    reviewer_b=i < 2,
                )  # fmt: skip
            )
    sample = PilotSample(
        sample_version=1, taxonomy_version="v1.0.0", annotator_id="rule-based-ud", seed=1,
        salt="s", pool_quotas={}, reviewer_b_quotas={}, dense_min_tags={},
        length_band_bounds=(1, 4, 8), population={}, unit="sentence", items=tuple(sample_items),
    )  # fmt: skip
    return sample, ann, items, {"A": rev_a, "B": rev_b}


def test_analysis_counts_and_wording() -> None:
    sample, ann, items, reviews = _world()
    text = render_analysis(sample, ann, items, reviews, (1, 4, 8))
    assert "Descriptive only" in text and "not** human ground truth" in text
    assert "blindness could not be machine-audited" in text
    # per track: i=0 over-tagged, i=1 and i=2 exact, i=3 classifier unclassifiable but tagged by A
    assert "Exact match against A: 6 of 12" in text
    assert "3 items (the classifier is unclassifiable on 3 pilot items" in text
    assert "6 items reviewed by both; 3 have non-identical tag sets" in text
    assert "NOT MET" in text and "## 6. What a legitimate v1.1 re-audit would need" in text
    assert text.endswith("\n")


def test_analysis_is_deterministic() -> None:
    world = _world()
    assert render_analysis(*world, (1, 4, 8)) == render_analysis(*world, (1, 4, 8))
