"""Pilot sampling (determinism, stratification, seeds), blind packets and review parsing."""

from __future__ import annotations

import json
import random
from collections import Counter
from pathlib import Path
from typing import Any

import pytest

from buildarticle.data.taxonomy import pilot as P
from buildarticle.data.taxonomy.annotator import RuleBasedAnnotator, to_row
from buildarticle.data.taxonomy.models import AnnotationRow, ItemContent, Taxonomy
from tests.data.taxonomy.builders import Tok, item, load_real_taxonomy, sentence_key_tokens

World = tuple[list[ItemContent], dict[str, AnnotationRow]]
BOUNDS = (1, 4, 8)
QUOTAS = {"flagged": 4, "contested": 4, "dense": 6, "plain": 6}
B_QUOTAS = {"flagged": 2, "contested": 2, "dense": 2, "plain": 2}
FORMATS = ("listen", "reverse_tap", "reverse_translate")
PRON = "PronType=Prs"


def _dense(first: str) -> list[Tok]:
    return [
        (first, "DET", "Definite=Def|PronType=Art|fPOS=DET++DT", "det", 2),
        ("dogs", "NOUN", "Number=Plur|fPOS=NOUN++NNS", "nsubj", 4),
        ("are", "VERB", "Mood=Ind|Tense=Pres|VerbForm=Fin|fPOS=VERB++VBP", "cop", 4),
        ("big", "ADJ", "Degree=Pos|fPOS=ADJ++JJ", "ROOT", 0),
    ]


def _plain(first: str) -> list[Tok]:
    return [
        (first, "PRON", PRON, "nsubj", 2),
        ("eats", "VERB", "Mood=Ind|Tense=Pres|VerbForm=Fin|fPOS=VERB++VBZ", "ROOT", 0),
    ]


def _contested(first: str) -> list[Tok]:
    return [
        (first, "PRON", PRON, "nsubj", 2),
        ("come", "VERB", "Mood=Ind|Tense=Imp|VerbForm=Fin", "ROOT", 0),
    ]


def _pad(tokens: list[Tok], n: int) -> list[Tok]:
    return tokens + [(f"pad{i}", "X", "", "dep", 0) for i in range(n)]


def corpus(track: str, n: int = 90) -> list[ItemContent]:
    items: list[ItemContent] = []
    for i in range(n):
        kind = i % 6
        pad = (0, 3, 6)[i % 3]
        word = f"w{track}{i}"
        if kind == 0:
            tokens = _pad(sentence_key_tokens([word]), pad)
        elif kind == 1:
            tokens = _pad(_contested(word), pad)
        elif kind in (2, 3):
            tokens = _pad(_dense(word), pad)
        else:
            tokens = _pad(_plain(word), pad)
        items.append(item(track, tokens, key=f"{track}-{i:03d}", fmt=FORMATS[(i // 3) % 3]))
    return items


@pytest.fixture(scope="module")
def taxonomy() -> Taxonomy:
    return load_real_taxonomy()


@pytest.fixture(scope="module")
def world(taxonomy: Taxonomy) -> World:
    ann = RuleBasedAnnotator(taxonomy)
    items = [i for t in ("en_es", "es_en", "fr_en") for i in corpus(t)]
    rows = {i.item_key: to_row(ann.annotate(i), taxonomy) for i in items}
    return items, rows


def _sample(
    world: World,
    taxonomy: Taxonomy,
    seed: int = 20261119,
    items: list[ItemContent] | None = None,
) -> P.PilotSample:
    all_items, rows = world
    return P.build_pilot_sample(
        items if items is not None else all_items,
        rows,
        taxonomy=taxonomy,
        seed=seed,
        per_track=20,
        band_bounds=BOUNDS,
        pool_quotas=QUOTAS,
        reviewer_b_quotas=B_QUOTAS,
    )


def test_sampling_is_deterministic_and_input_order_independent(
    world: World, taxonomy: Taxonomy
) -> None:
    a = _sample(world, taxonomy)
    b = _sample(world, taxonomy)
    shuffled = list(world[0])
    random.Random(3).shuffle(shuffled)
    c = _sample(world, taxonomy, items=shuffled)
    assert P.sample_json(a) == P.sample_json(b) == P.sample_json(c)


def test_seed_changes_the_sample(world: World, taxonomy: Taxonomy) -> None:
    a = _sample(world, taxonomy, seed=20261119)
    b = _sample(world, taxonomy, seed=20261120)
    assert {i.item_key for i in a.items} != {i.item_key for i in b.items}
    assert len(a.items) == len(b.items)


def test_quotas_pools_and_redistribution(world: World, taxonomy: Taxonomy) -> None:
    sample = _sample(world, taxonomy)
    for track in ("en_es", "es_en", "fr_en"):
        items = [i for i in sample.items if i.track == track]
        assert len(items) == 20
        pools = Counter(i.pool for i in items)
        assert pools["flagged"] == 4 and pools["dense"] == 6
        # English has no conflict rule, so its contested pool is empty and plain absorbs it
        assert pools["contested"] == (0 if track == "en_es" else 4)
        assert pools["plain"] == (10 if track == "en_es" else 6)
        flagged = {i.item_key for i in items if i.pool == "flagged"}
        assert all(world[1][k].status != "tagged" for k in flagged)
    assert sample.sample_version == P.PILOT_SAMPLE_VERSION
    assert sample.seed == 20261119 and sample.salt == P.PILOT_SALT


def test_stratification_covers_formats_and_length_bands(world: World, taxonomy: Taxonomy) -> None:
    sample = _sample(world, taxonomy)
    for track in ("en_es", "es_en", "fr_en"):
        dense = [i for i in sample.items if i.track == track and i.pool == "dense"]
        assert {i.format for i in dense} == set(FORMATS), "round-robin over cells"
        assert len({i.length_band for i in dense}) >= 2


def test_weights_estimate_the_population(world: World, taxonomy: Taxonomy) -> None:
    sample = _sample(world, taxonomy)
    for track in ("en_es", "es_en", "fr_en"):
        pop = sample.population[track]
        assert sum(pop.values()) == 90
        for pool in P.POOL_ORDER:
            w = sum(i.weight for i in sample.items if i.track == track and i.pool == pool)
            if pop[pool] == 0:
                assert w == 0
                continue
            assert 0 < w <= pop[pool] + 1e-6
        # a pool taken in full has weight equal to its size
        taken = [i for i in sample.items if i.track == track and i.pool == "flagged"]
        if len(taken) == pop["flagged"]:
            assert sum(i.weight for i in taken) == pytest.approx(pop["flagged"])


def test_one_sentence_is_sampled_at_most_once(taxonomy: Taxonomy) -> None:
    ann = RuleBasedAnnotator(taxonomy)
    tokens = _plain("Same")
    items = [item("en_es", tokens, key=f"k{i}", fmt=FORMATS[i]) for i in range(3)] + [
        item("en_es", _plain("Other"), key="k9")
    ]
    rows = {i.item_key: to_row(ann.annotate(i), taxonomy) for i in items}
    sample = P.build_pilot_sample(
        items, rows, taxonomy=taxonomy, seed=1, per_track=10, band_bounds=BOUNDS,
        pool_quotas={"flagged": 0, "contested": 0, "dense": 0, "plain": 10},
    )  # fmt: skip
    assert sum(sample.population["en_es"].values()) == 2
    assert len(sample.items) == 2


def test_reviewer_b_subset(world: World, taxonomy: Taxonomy) -> None:
    sample = _sample(world, taxonomy)
    for track in ("en_es", "es_en", "fr_en"):
        b = [i for i in sample.items if i.track == track and i.reviewer_b]
        assert len(b) == 8
        expected = {"flagged", "dense", "plain"} | (set() if track == "en_es" else {"contested"})
        assert {i.pool for i in b} == expected


# ---------------------------------------------------------------------------- packets


def _packets(
    world: World, taxonomy: Taxonomy
) -> tuple[P.PilotSample, dict[str, Any], dict[str, Any]]:
    sample = _sample(world, taxonomy)
    by_key = {i.item_key: i for i in world[0]}
    return (
        sample,
        P.build_packet("A", sample, by_key, taxonomy),
        P.build_packet("B", sample, by_key, taxonomy),
    )


def test_packets_are_blind(world: World, taxonomy: Taxonomy) -> None:
    sample, a, b = _packets(world, taxonomy)
    P.assert_packet_blind(a)
    P.assert_packet_blind(b)
    text = P.packet_json(a) + P.packet_json(b)
    for forbidden in (
        "confidence", "offline_training_subject", "low_confidence", "annotator", "evidence",
        "weight", "pool", '"status"', "tagged", "unclassifiable", "response", "outcome",
        "n_users", "n_exercises", "y_exercise",
    ):  # fmt: skip
        assert forbidden not in text, forbidden
    assert set(a) == {
        "packet",
        "kind",
        "taxonomy_version",
        "instructions_file",
        "subjects",
        "items",
    }
    for packet_item in a["items"]:
        assert set(packet_item) == set(P.PACKET_ITEM_KEYS)
        assert all(set(t) == set(P.PACKET_TOKEN_KEYS) for t in packet_item["tokens"])
    assert "AI-assisted" in a["kind"] and "not human ground truth" in a["kind"]
    assert len(a["items"]) == len(sample.items) == 60
    assert len(b["items"]) == 24
    keys_a = [i["item_key"] for i in a["items"]]
    keys_b = [i["item_key"] for i in b["items"]]
    assert set(keys_b) <= set(keys_a)
    common = [k for k in keys_a if k in set(keys_b)]
    assert common != keys_b, "the two reviewers see different orders"


def test_blind_check_catches_leaks(world: World, taxonomy: Taxonomy) -> None:
    _, a, _ = _packets(world, taxonomy)
    leaky = json.loads(json.dumps(a))
    leaky["items"][0]["tags"] = ["det.article"]
    with pytest.raises(ValueError, match="forbidden"):
        P.assert_packet_blind(leaky)
    leaky2 = json.loads(json.dumps(a))
    leaky2["items"][0]["tokens"][0]["label"] = 1
    with pytest.raises(ValueError, match="unexpected keys"):
        P.assert_packet_blind(leaky2)
    leaky3 = json.loads(json.dumps(a))
    leaky3["status"] = "tagged"
    with pytest.raises(ValueError, match="forbidden"):
        P.assert_packet_blind(leaky3)


def test_instructions_are_ai_assisted_and_list_every_subject(taxonomy: Taxonomy) -> None:
    text = P.reviewer_instructions(taxonomy)
    for s in taxonomy.subjects:
        assert f"`{s.id}`" in text
    assert "AI-assisted independent reviewer" in text
    assert text.count("human ground truth") == 1
    assert "not** human ground truth" in text
    assert "item_key" in text and "unclassifiable" in text and "note" in text
    assert "classifier" in text and "Do not" in text


# ---------------------------------------------------------------------------- reviews


def _write(path: Path, rows: list[dict[str, object]]) -> Path:
    path.write_text("\n".join(json.dumps(r) for r in rows) + "\n", encoding="utf-8")
    return path


def test_review_file_validation(tmp_path: Path, taxonomy: Taxonomy) -> None:
    tracks_of = {"k1": "en_es", "k2": "es_en", "k3": "en_es"}
    good = [
        {"item_key": "k1", "tags": ["det.article"], "unclassifiable": False, "note": ""},
        {"item_key": "k3", "tags": [], "unclassifiable": True, "note": "parser error"},
    ]
    rows, problems = P.parse_review_file(_write(tmp_path / "r.jsonl", good), taxonomy, tracks_of)
    assert problems == [] and set(rows) == {"k1", "k3"}
    bad = [
        {"item_key": "k1", "tags": ["no.such"], "unclassifiable": False},
        {"item_key": "k2", "tags": ["verb.do_support"], "unclassifiable": False},  # en only
        {"item_key": "k9", "tags": ["det.article"], "unclassifiable": False},  # not in sample
        {"item_key": "k3", "tags": [], "unclassifiable": False},  # empty but not unclassifiable
        {"item_key": "k1", "tags": ["det.article", "det.article"], "unclassifiable": False},
    ]
    rows2, problems2 = P.parse_review_file(_write(tmp_path / "b.jsonl", bad), taxonomy, tracks_of)
    assert rows2 == {}
    joined = " | ".join(problems2)
    for needle in ("unknown subject", "not applicable", "not in the sample", "exactly when"):
        assert needle in joined
    (tmp_path / "junk.jsonl").write_text("not json\n", encoding="utf-8")
    _, junk = P.parse_review_file(tmp_path / "junk.jsonl", taxonomy, tracks_of)
    assert junk


def test_length_band_labels() -> None:
    assert [P.length_band(n, BOUNDS) for n in (1, 3, 4, 7, 8, 14)] == [
        "1-3", "1-3", "4-7", "4-7", "8+", "8+",
    ]  # fmt: skip
