"""Open-set discovery (no auto-approval) and STAPLE retrieval by subdomain."""

from typing import Any

import pytest

from buildarticle.data.c052 import discovery as disc
from buildarticle.data.c052.retrieval import QuestionIndex

from .builders import taxonomy


def item(
    alias: str, prompt: str, ref: str, dataset: str = "SLAM", parent: str | None = None
) -> dict[str, Any]:
    return {
        "item_alias": alias,
        "dataset": dataset,
        "source_language": "es",
        "target_language": "en",
        "exercise_type": "reverse_tap",
        "prompt": prompt,
        "reference_text": ref,
        "parent_domain": parent,
        "track": "en_es",
    }


def corpus() -> list[dict[str, Any]]:
    colours = [
        ("La falda es gris.", "The skirt is gray"),
        ("El sombrero es púrpura.", "The hat is purple"),
        ("El vestido es rojo.", "The dress is red"),
        ("La camisa es azul.", "The shirt is blue"),
        ("El bolso es verde.", "The bag is green"),
        ("El abrigo es negro.", "The coat is black"),
    ]
    numbers = [
        ("Tengo 3 hermanos.", "I have 3 brothers"),
        ("Son las 5 y 10.", "It is 5 10"),
        ("Compré 12 libros.", "I bought 12 books"),
        ("Vive en el piso 7.", "He lives on floor 7"),
        ("Cuesta 40 euros.", "It costs 40 euros"),
        ("Hay 9 gatos.", "There are 9 cats"),
    ]
    out = [item(f"a{i}", p_, r) for i, (p_, r) in enumerate(colours)]
    out += [item(f"b{i}", p_, r, "STAPLE") for i, (p_, r) in enumerate(numbers)]
    out.append(item("z0", "¿Qué?", "What"))
    return out


def test_too_few_candidates_documents_limitation_instead_of_inventing_clusters() -> None:
    result = disc.discover(corpus()[:5])
    assert result["status"] == "insufficient_candidates" and result["clusters"] == []
    assert "no class was proposed" in result["limitation"]
    assert disc.discover([])["candidates"] == 0


def test_discovery_is_deterministic_never_approves_and_reports_noise() -> None:
    items = corpus()
    first, second = disc.discover(items), disc.discover(items)
    assert first == second and first["status"] == "clustered"
    assert {c["review_status"] for c in first["clusters"]} <= {"candidate", "proposed"}
    assert "approved" not in {c["review_status"] for c in first["clusters"]}
    members = [m for c in first["clusters"] for m in c["members"]]
    assert len(members) == len(set(members))
    assert set(members) | set(first["noise"]) == {i["item_alias"] for i in items}
    assert not set(members) & set(first["noise"])  # nothing forced into a cluster twice
    assert "z0" in first["noise"] or any("z0" in c["members"] for c in first["clusters"])
    for c in first["clusters"]:
        assert c["size"] >= disc.MIN_CLUSTER and c["stability"] >= disc.STABLE
        assert c["candidate_definition"].startswith("UNREVIEWED")
        assert {"topical_cluster_risk", "lexical_cohesion", "attribute_cohesion"} <= set(c)
    gain = disc.estimated_coverage_gain(first, {i["item_alias"]: 2 for i in items}, 100, 200)
    assert "Hypothetical" in gain["note"] and gain["items_in_clusters"] == len(members)


def test_discovery_never_calls_a_model_or_network() -> None:
    import inspect

    source = inspect.getsource(disc)
    assert "http" not in source.replace("https://", "") or "post(" not in source
    assert "jev_adapter" not in source


def tags() -> dict[str, list[str]]:
    return {
        "staple:en_pt:a": ["tense_aspect.past_simple"],
        "staple:en_pt:b": ["tense_aspect.past_simple", "negation.sentential_negation"],
        "staple:en_pt:c": ["questions.wh_questions"],
        "staple:en_pt:d": [],  # unlabeled: not retrievable
    }


def test_subject_lookup_availability_and_missing_subdomain() -> None:
    index = QuestionIndex(taxonomy(), tags())
    found = index.lookup("tense_aspect.past_simple", 5)
    assert found.availability == "available" and found.exercise_ids == (
        "staple:en_pt:a",
        "staple:en_pt:b",
    )
    missing = index.lookup("modality_mood.subjunctive", 2)
    assert (
        missing.availability == "missing"
        and missing.exercise_ids == ()
        and not missing.fallback_used
    )
    assert "staple:en_pt:d" not in index.by_exercise
    with pytest.raises(KeyError):
        index.lookup("invented.class", 1)
    with pytest.raises(ValueError):
        QuestionIndex(taxonomy(), {"x": ["invented.class"]})


def test_parent_fallback_is_explicit_and_never_redefines_the_target() -> None:
    index = QuestionIndex(taxonomy(), tags())
    off = index.lookup("tense_aspect.future_reference", 2)
    assert off.availability == "missing"
    on = index.lookup("tense_aspect.future_reference", 2, allow_parent_fallback=True)
    assert on.availability == "fallback_available" and on.fallback_used
    assert on.requested == "tense_aspect.future_reference"  # the requested target is unchanged
    assert on.effective_scope == "tense_aspect" and on.fallback_level == "domain"
    none = index.lookup("modality_mood.subjunctive", 2, allow_parent_fallback=True)
    assert none.availability == "missing"


def test_lesson_never_repeats_an_exercise_even_with_multilabel_items() -> None:
    index = QuestionIndex(taxonomy(), tags())
    results, used = index.lesson(["tense_aspect.past_simple", "negation.sentential_negation"], 5)
    assert len(used) == len(set(used))
    assert (
        "staple:en_pt:b" in results[0].exercise_ids
        and "staple:en_pt:b" not in results[1].exercise_ids
    )
    assert results[1].availability == "missing"  # b already used: no silent duplicate


def test_coverage_reports_poorly_represented_subdomains() -> None:
    cov = QuestionIndex(taxonomy(), tags()).coverage()
    assert cov["labeled_questions"] == 3 and cov["multilabel_questions"] == 1
    assert "modality_mood.subjunctive" in cov["subdomains_without_questions"]  # type: ignore[operator]
    assert "tense_aspect.past_simple" in cov["subdomains_with_fewer_than_3"]  # type: ignore[operator]
