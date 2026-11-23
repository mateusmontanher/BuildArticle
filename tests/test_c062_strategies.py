"""C0.6.2 aggregators and Jev three-state recovery: edge cases on synthetic stored predictions."""

from typing import Any

import pytest

from buildarticle.data.c052 import commands as c052cmd
from buildarticle.data.c06.cli import ROOT
from buildarticle.data.c062 import states as st
from buildarticle.data.c062 import strategies as S

A, B, C = (
    "tense_aspect.present_simple",
    "verb_forms.person_number_agreement",
    "determiners.articles",
)
COP = "verb_forms.copula_auxiliary_selection"
REL = {
    S.relation_key(A, B): {"relation": "partial_overlap"},
    S.relation_key(A, COP): {"relation": "conditionally_conflicting"},
}


def src(
    name: str,
    status: str = "classified",
    tags: tuple[str, ...] = (),
    states: dict[str, str] | None = None,
) -> S.Source:
    return S.Source(name, status, frozenset(tags), states or {})


def obs(h1: S.Source, h2: S.Source, jev: S.Source, routing: dict[str, Any] | None = None) -> S.Obs:
    return S.Obs("ck", h1, h2, jev, routing)


def jev(
    tags: tuple[str, ...], negatives: tuple[str, ...] = (), status: str = "classified"
) -> S.Source:
    return src(
        "JEV",
        status,
        tags,
        {**{t: "explicit_negative" for t in negatives}, **{t: "positive" for t in tags}},
    )


def test_both_models_abstain() -> None:
    o = obs(src("H1", "out_of_taxonomy"), src("H2", "ambiguous_requires_review"), S.missing("JEV"))
    assert S.s1_intersection(o)["review_status"] == "abstained_both_passes"
    assert S.s2_union(o)["review_status"] == "abstained_both_passes"
    r = S.s4_balanced(o)
    assert r["final_tags"] == [] and r["review_status"] == "no_candidate_tags"
    assert S.s3_frequency(o)["review_status"] == "no_candidate_tags"
    assert S.s5a(o)["review_status"] == "fallback_abstained"


def test_one_model_abstains() -> None:
    o = obs(src("H1", tags=(A,)), src("H2", "out_of_taxonomy"), jev((A,)))
    assert S.s1_intersection(o)["review_status"] == "unresolved_single_pass"
    assert S.s1_intersection(o)["disputed_tags"] == [A]  # nothing erased from the audit trail
    r = S.s4_balanced(o)
    assert r["final_tags"] == [A]  # Jev + one Haiku pass
    assert r["evidence_provenance"][A]["tier"] == "T2_cross_model_partial"


def test_jev_did_not_assess_subject_is_not_a_negative_vote() -> None:
    o = obs(
        src("H1", tags=(A,)), src("H2", tags=(A,)), src("JEV", "ambiguous_requires_review", (), {})
    )
    r = S.s4_balanced(o)
    assert r["final_tags"] == [] and r["provisional_tags"] == [A] and r["disputed_tags"] == []
    assert r["evidence_provenance"][A]["jev_state"] == S.J_UNK
    s3 = S.s3_frequency(o)
    assert s3["final_tags"] == [A]  # 2 of 3 requires two positives; Jev silence is not a veto
    assert s3["aggregation_trace"]["ranking"][0]["positive_count"] == 2


def test_all_models_disagree() -> None:
    o = obs(src("H1", tags=(A,)), src("H2", tags=(B,)), jev((C,)))
    assert S.s1_intersection(o)["review_status"] == "unresolved_no_common_tags"
    assert S.s3_frequency(o)["final_tags"] == []
    r = S.s4_balanced(o)
    assert (
        r["final_tags"] == []
        and set(r["unresolved_tags"]) == {A, B}
        and r["provisional_tags"] == [C]
    )
    assert S.s2_union(o)["final_tags"] == sorted([A, B])


def test_haiku_passes_agree_but_jev_rejects() -> None:
    o = obs(src("H1", tags=(A,)), src("H2", tags=(A,)), jev((C,), negatives=(A,)))
    r = S.s4_balanced(o)
    assert r["disputed_tags"] == [A] and r["final_tags"] == []
    assert S.s1_intersection(o)["final_tags"] == [A]  # the strict Haiku view still accepts it
    assert S.s5a(o)["final_tags"] == [C]  # Jev-first prefers Jev where it classified


def test_jev_agrees_with_only_one_haiku_pass() -> None:
    o = obs(src("H1", tags=(A,)), src("H2", tags=(B,)), jev((A,)))
    r = S.s4_balanced(o)
    assert r["final_tags"] == [A]
    assert r["evidence_provenance"][A]["tier"] == "T2_cross_model_partial"
    assert r["unresolved_tags"] == [B]


def test_multiple_valid_tags_overlap_and_compat_flags() -> None:
    o = obs(src("H1", tags=(A,)), src("H2", tags=(A,)), jev((B,)))
    r = S.s7_compat(o, REL)
    assert r["final_tags"] == S.s4_balanced(o)["final_tags"]  # tags never modified
    rev = r["aggregation_trace"]["compatibility_review"]
    assert rev["tags_modified"] is False
    assert rev["disagreements_explainable_by_overlap"] == [
        {"haiku_only": A, "jev_only": B, "relation": "partial_overlap"}
    ]
    assert r["review_status"].endswith("+compat_flagged")


def test_conditionally_conflicting_pair_is_flagged_not_removed() -> None:
    o = obs(src("H1", tags=(A,)), src("H2", tags=(COP,)), S.missing("JEV"))
    r = S.s7_compat(o, REL)
    assert [
        x["pair"] for x in r["aggregation_trace"]["compatibility_review"]["suspicious_pairs"]
    ] == [sorted((A, COP))]
    assert set(S.s2_union(o)["final_tags"]) == {A, COP}


def test_no_common_tags_keeps_pass_exclusive_tags() -> None:
    o = obs(src("H1", tags=(A,)), src("H2", tags=(B,)), S.missing("JEV"))
    r = S.s1_intersection(o)
    assert r["final_tags"] == [] and r["disputed_tags"] == sorted([A, B])
    assert r["review_status"] == "unresolved_no_common_tags"


def test_partial_failed_inference_and_missing_jev_metadata() -> None:
    o = obs(src("H1", tags=(A,)), src("H2", tags=(A,)), S.missing("JEV"))
    assert (
        S.s5a(o)["final_tags"] == [A] and S.s5a(o)["review_status"] == "fallback_haiku_intersection"
    )
    assert S.s5b(o)["final_tags"] == [A]
    r = S.s4_balanced(o)
    assert r["provisional_tags"] == [A] and r["aggregation_trace"]["statuses"]["JEV"] == "missing"


def test_fallback_variants_when_jev_abstains() -> None:
    o = obs(src("H1", tags=(A, B)), src("H2", tags=(A,)), src("JEV", "out_of_taxonomy"))
    assert S.s5a(o)["final_tags"] == [A]
    assert S.s5b(o)["final_tags"] == sorted([A, B])
    c = S.s5c(o)
    assert c["final_tags"] == [A] and c["disputed_tags"] == [B]


def test_selective_routing_regimes() -> None:
    routed = obs(
        src("H1", tags=(A,)), src("H2", tags=(A,)), jev((A,)), {"selected_for_review": True}
    )
    assert S.s6_selective(routed)["final_tags"] == [A]
    unrouted = obs(
        src("H1", tags=(A,)), src("H2", tags=(A,)), jev((C,)), {"selected_for_review": False}
    )
    r = S.s6_selective(unrouted)
    assert r["final_tags"] == [A] and r["aggregation_trace"]["jev_not_requested"] is True


def test_aggregators_are_deterministic_and_perturbations_do_not_mutate() -> None:
    o = obs(src("H1", tags=(A, B)), src("H2", tags=(A,)), jev((A,), negatives=(B,)))
    first = S.run_all(o, REL)
    assert first == S.run_all(o, REL)
    for fn in S.PERTURBATIONS.values():
        fn(o)
    assert first == S.run_all(o, REL)
    assert S.PERTURBATIONS["drop_jev"](o).jev.status == S.MISSING
    swap = S.PERTURBATIONS["haiku_pass1_only"](o)
    assert swap.h1.tags == swap.h2.tags == o.h1.tags


@pytest.fixture(scope="module")
def tax() -> Any:
    return c052cmd.load_catalogues(ROOT / "data")[0]


def test_jev_three_state_recovery(tax: Any) -> None:
    decision = {
        "status": "classified",
        "subdomain_tags": [A],
        "affirmed_domains": ["tense_aspect"],
        "trace": {
            "domain_noul": {
                "tense_aspect": 0.9,
                "determiners": 0.1,
                "verb_forms": 0.5,
                "pronouns": 0.85,
            },
            "sub_noul": {
                "tense_aspect.present_simple": 0.9,
                "tense_aspect.present_progressive": 0.1,
                "tense_aspect.past_simple": 0.5,
                "tense_aspect.past_imperfective": 0.8,
            },
        },
    }
    s = st.jev_subject_states(decision, tax, "es")
    assert s[A]["state"] == st.POS
    assert s["tense_aspect.present_progressive"] == {
        "state": st.NEG,
        "level": "subdomain",
        "detail": "sub_noul_le_0.30",
        "noul": 0.1,
    }
    assert (
        s["tense_aspect.past_simple"]["state"] == st.UNK
    )  # 0.30-0.70 band: abstained, not negative
    assert s["tense_aspect.past_imperfective"]["detail"] == "noul_positive_but_not_choice_candidate"
    assert s[C]["state"] == st.NEG and s[C]["level"] == "domain"  # parent domain Noul <= 0.30
    assert (
        s[B]["state"] == st.UNK and s[B]["detail"] == "parent_domain_uncertain_subdomain_not_asked"
    )
    assert (
        s["pronouns.subject_pronouns"]["detail"] == "domain_noul_positive_but_not_choice_candidate"
    )


def test_missing_jev_result_is_unassessed_and_language_applicability(tax: Any) -> None:
    s = st.jev_subject_states(None, tax, "en")
    assert all(v["state"] == st.UNK and v["detail"] == "no_jev_result" for v in s.values())
    assert (
        "noun_phrase.gender_number_agreement" not in s
    )  # English lacks gender concord: not applicable
    assert "noun_phrase.gender_number_agreement" in st.jev_subject_states(None, tax, "es")
