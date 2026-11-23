"""Hierarchy integrity, stable IDs and the explicit V1/V2 -> V3 crosswalk."""

import json
import re

import pytest
from pydantic import ValidationError

from buildarticle.data.c052.taxonomy import Crosswalk, Taxonomy

from .builders import CROSSWALK_PATH, TAXONOMY_PATH, crosswalk, old_taxonomy, taxonomy


def test_hierarchy_integrity_and_stable_ids() -> None:
    tax = taxonomy()
    assert tax.taxonomy_version == "pedagogical-hierarchical-c0.5.2-v1"
    assert len(tax.domains) == 11 and len(tax.subdomains) == 38
    ids = [d.domain_id for d in tax.domains] + [s.subject_id for s in tax.subdomains]
    assert len(ids) == len(set(ids))
    for domain in tax.domains:
        assert domain.parent_id is None
        assert re.fullmatch(r"[a-z][a-z0-9_]*", domain.domain_id)
        for sub in domain.subdomains:
            assert sub.parent_id == domain.domain_id
            assert sub.subject_id.startswith(domain.domain_id + ".")
            assert sub.taxonomy_version == tax.taxonomy_version
            assert set(sub.applicable_languages) <= set(domain.applicable_languages)
            assert sub.inclusion_rules and sub.exclusion_rules
            assert sub.positive_examples and sub.negative_examples


def test_language_scope_is_not_assumed_equal_across_languages() -> None:
    tax = taxonomy()
    by_id = {s.subject_id: s for s in tax.subdomains}
    assert "en" not in by_id["modality_mood.subjunctive"].applicable_languages
    assert "en" not in by_id["noun_phrase.gender_number_agreement"].applicable_languages
    assert "fr" not in by_id["tense_aspect.present_perfect"].applicable_languages
    assert tax.subdomains_for("tense_aspect", "fr") != tax.subdomains_for("tense_aspect", "en")


def test_taxonomy_is_frozen_and_rejects_bad_structure() -> None:
    tax = taxonomy()
    with pytest.raises(ValidationError):
        tax.taxonomy_version = "x"  # type: ignore[misc,assignment]
    raw = json.loads(TAXONOMY_PATH.read_text(encoding="utf-8"))
    raw["domains"][0]["subdomains"][0]["parent_id"] = "negation"
    with pytest.raises(ValidationError):
        Taxonomy.model_validate(raw)
    raw = json.loads(TAXONOMY_PATH.read_text(encoding="utf-8"))
    raw["domains"][1]["subdomains"][0]["subject_id"] = raw["domains"][0]["subdomains"][0][
        "subject_id"
    ]
    with pytest.raises(ValidationError):
        Taxonomy.model_validate(raw)


def test_crosswalk_covers_every_old_subject_once() -> None:
    tax, cross, old = taxonomy(), crosswalk(), old_taxonomy()
    cross.validate_against(tax, old.ids)
    assert {e.old_subject_id for e in cross.entries} == old.ids
    assert {e.mapping_type for e in cross.entries} <= {
        "exact",
        "broader",
        "narrower",
        "many_to_many",
        "no_mapping",
    }
    assert cross.old_to_domain(["determination", "negation"]) == {"determiners", "negation"}


def test_non_comparable_categories_are_reported_not_forced() -> None:
    tax, cross = taxonomy(), crosswalk()
    extra = cross.new_categories_without_old_counterpart
    assert "modality_mood" in extra["domains"]
    assert "modality_mood" not in cross.comparable_domains()
    projected, lost = cross.old_to_subdomain(["verb_person_agreement", "tense_aspect"])
    assert projected == {"verb_forms.person_number_agreement"}
    assert lost == {"tense_aspect"}  # broader old subject: no defensible subdomain projection
    mapped = {s for e in cross.entries for s in e.new_subdomain_ids}
    assert mapped | set(extra["subdomains"]) == tax.subject_ids
    assert not mapped & set(extra["subdomains"])


def test_crosswalk_validation_failures() -> None:
    tax, old = taxonomy(), old_taxonomy()
    raw = json.loads(CROSSWALK_PATH.read_text(encoding="utf-8"))
    missing = json.loads(json.dumps(raw))
    missing["entries"].pop()
    with pytest.raises(ValueError, match="every old subject"):
        Crosswalk.model_validate(missing).validate_against(tax, old.ids)
    wrong = json.loads(json.dumps(raw))
    wrong["entries"][1]["new_subdomain_ids"] = ["negation.sentential_negation"]
    with pytest.raises(ValueError, match="not under"):
        Crosswalk.model_validate(wrong).validate_against(tax, old.ids)
    inexact = json.loads(json.dumps(raw))
    inexact["entries"][0]["comparison_level"] = "subdomain"
    with pytest.raises(ValueError, match="exact"):
        Crosswalk.model_validate(inexact).validate_against(tax, old.ids)
    orphan = json.loads(json.dumps(raw))
    orphan["new_categories_without_old_counterpart"]["subdomains"].pop()
    with pytest.raises(ValueError, match="neither mapped"):
        Crosswalk.model_validate(orphan).validate_against(tax, old.ids)
