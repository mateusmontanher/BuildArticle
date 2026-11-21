"""Design protocol: support thresholds, scope narrowing, redundancy, rank, determinism."""

from __future__ import annotations

import dataclasses

from buildarticle.data.taxonomy import design as D
from buildarticle.data.taxonomy.catalog import CANDIDATES
from buildarticle.data.taxonomy.models import Taxonomy
from buildarticle.data.taxonomy.rules import RULES
from tests.data.taxonomy.builders import Tok, item, load_real_taxonomy

TRACKS = ("en_es", "es_en", "fr_en")


def _stats(n: int = 1000) -> D.DesignStats:
    stats = D.DesignStats()
    for t in TRACKS:
        stats.n_items[t] = n
        stats.confident[t] = {cid: set() for cid in RULES}
        stats.anysupport[t] = {cid: set() for cid in RULES}
        stats.conflicts[t] = {}
        stats.lengths[t] = []
    return stats


def test_support_thresholds_scope_narrowing_and_rank() -> None:
    stats = _stats()
    stats.confident["en_es"]["verb.modal"] = set(range(150))
    stats.confident["es_en"]["verb.modal"] = set(range(500, 515))  # below the track minimum
    stats.confident["fr_en"]["verb.modal"] = set(range(200, 260))
    stats.confident["en_es"]["noun.plural"] = set(range(300))  # most frequent: last rank
    stats.confident["es_en"]["verb.copula"] = set(range(50, 90))  # pooled 40 < 100: excluded
    stats.confident["fr_en"]["det.article"] = set(range(400, 420))  # 20 items but pooled < 100
    selection = D.select_subjects(stats)
    included = {s.id: s for s in selection.included}
    assert set(included) == {"verb.modal", "noun.plural"}
    modal = included["verb.modal"]
    assert modal.languages == ("en", "fr"), "es has 15 < 20 items and leaves the scope"
    assert set(modal.design_item_counts) == {"en_es", "fr_en"}
    assert modal.rank == 1 and included["noun.plural"].rank == 2  # rarest first
    reasons = {e.id: e.reason for e in selection.excluded}
    assert "pooled support 40" in reasons["verb.copula"]
    assert "pooled support 20" in reasons["det.article"]
    assert "no applicable track" in reasons["adv.modifier"]
    taxonomy = D.build_taxonomy(selection)
    assert isinstance(taxonomy, Taxonomy) and taxonomy.rank_of() == {
        "verb.modal": 1,
        "noun.plural": 2,
    }


def test_ties_in_support_are_broken_by_id() -> None:
    stats = _stats()
    stats.confident["en_es"]["verb.modal"] = set(range(0, 120))
    stats.confident["en_es"]["adj.use"] = set(range(200, 320))
    selection = D.select_subjects(stats)
    assert [s.id for s in selection.included] == ["adj.use", "verb.modal"]


def test_redundant_candidates_are_dropped_and_recorded() -> None:
    stats = _stats()
    same = set(range(150))
    stats.confident["en_es"]["noun.plural"] = same
    stats.confident["en_es"]["det.article"] = set(same) | {999}  # Jaccard 150/151 >= 0.9
    selection = D.select_subjects(stats)
    assert len(selection.included) == 1
    assert len(selection.redundancy_notes) == 1
    dropped = [e for e in selection.excluded if e.reason.startswith("redundant with")]
    assert len(dropped) == 1
    assert {dropped[0].id, selection.included[0].id} == {"noun.plural", "det.article"}
    assert dropped[0].reason.endswith(f"{selection.included[0].id} (Jaccard >= {D.MAX_JACCARD})")


def test_uninterpretable_candidate_is_excluded() -> None:
    stats = _stats()
    stats.confident["en_es"]["verb.modal"] = set(range(150))
    candidates = [
        dataclasses.replace(c, interpretable=False, exclusion_note="parser label")
        if c.id == "verb.modal"
        else c
        for c in CANDIDATES
    ]
    selection = D.select_subjects(stats, candidates)
    assert not selection.included
    assert any("not interpretable" in e.reason for e in selection.excluded)


def test_selection_is_deterministic_and_json_is_stable() -> None:
    stats = _stats()
    stats.confident["en_es"]["verb.modal"] = set(range(150))
    stats.confident["es_en"]["noun.plural"] = set(range(120))
    a = D.taxonomy_json(D.build_taxonomy(D.select_subjects(stats)))
    b = D.taxonomy_json(D.build_taxonomy(D.select_subjects(stats)))
    assert a == b and a.endswith("\n")


def test_design_stats_count_distinct_sentences_once() -> None:
    she: list[Tok] = [
        ("She", "PRON", "PronType=Prs", "nsubj", 2),
        ("eats", "VERB", "Mood=Ind|Tense=Pres|VerbForm=Fin|fPOS=VERB++VBZ", "ROOT", 0),
    ]
    items = [
        item("en_es", she, key="a", fmt="listen"),
        item("en_es", she, key="b", fmt="reverse_tap"),
        item("en_es", [("Hello", "INTJ", "fPOS=INTJ++UH", "ROOT", 0)], key="c"),
    ]
    stats = D.compute_design_stats({"en_es": iter(items)})
    assert stats.n_items["en_es"] == 2
    assert stats.confident["en_es"]["verb.present_simple"] == {0}
    assert stats.confident["en_es"]["discourse.interjection"] == {1}
    report = D.design_report(stats, D.select_subjects(stats), "synthetic")
    assert "No outcome" not in report and "Candidates" in report


def test_frozen_taxonomy_file_is_consistent_with_the_rules_and_the_protocol() -> None:
    taxonomy = load_real_taxonomy()
    ids = [s.id for s in taxonomy.subjects]
    assert set(ids) <= set(RULES)
    assert len(ids) == len(set(ids))
    assert sorted(s.rank for s in taxonomy.subjects) == list(range(1, len(ids) + 1))
    proto = taxonomy.support_protocol
    assert proto["min_pooled_items"] == D.MIN_POOLED_ITEMS
    assert proto["min_track_items"] == D.MIN_TRACK_ITEMS
    by_pooled = sorted(taxonomy.subjects, key=lambda s: s.rank)
    pooled = [sum(s.design_item_counts.values()) for s in by_pooled]
    assert pooled == sorted(pooled), "rank must be ascending pooled support"
    for s in taxonomy.subjects:
        assert sum(s.design_item_counts.values()) >= D.MIN_POOLED_ITEMS
        assert all(n >= D.MIN_TRACK_ITEMS for n in s.design_item_counts.values())
    assert {e.id for e in taxonomy.excluded_candidates}.isdisjoint(ids)
    assert taxonomy.cannot_claim, "limits must be recorded in the file"
    # ids are usable as M0 Subject ids
    from pydantic import TypeAdapter

    from buildarticle.schemas.ids import Subject

    adapter = TypeAdapter(Subject)
    for sid in ids:
        assert adapter.validate_python(sid) == sid
