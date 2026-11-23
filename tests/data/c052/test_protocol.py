"""Choice parsing, Noul verification, abstention states and decision table of V3."""

import json
from collections.abc import Callable
from typing import Any

import pytest

from buildarticle.data.c052 import protocol as p

from .builders import SLAM, STAPLE, reply, taxonomy

TAX = taxonomy()
H = SLAM.item_hash


def stage1_answers(noul: dict[str, float], choice: str, any_c: float = 0.9) -> dict[str, Any]:
    state = p.evidence_state(SLAM.payload, "slam")
    body = p.domain_request(state, TAX, H)
    values = {f"domain_applies__{k}": v for k, v in noul.items()}
    values["any_competency"] = any_c
    parsed = p.parse_response(reply(body, values, {"domain_choice": choice}).body, body)
    return parsed.answers


def run_stage2(a1: dict[str, Any], affirmed: list[str], noul: dict[str, float]) -> p.Decision:
    state = p.evidence_state(SLAM.payload, "slam")
    body = p.subdomain_request(state, TAX, H, affirmed)
    values = {f"sub_applies__{k}": v for k, v in noul.items()}
    picks = {
        f"sub_choice__{d}": max(
            (k for k in noul if k.startswith(d + ".")), key=lambda k: noul[k], default=f"{d}."
        ).split(".")[1]
        for d in affirmed
    }
    picks = {k: v for k, v in picks.items() if v}
    parsed = p.parse_response(reply(body, values, picks).body, body)
    return p.stage2(TAX, "en", a1, parsed.answers, affirmed)


def test_state_contract_has_no_context_field_and_no_student_data() -> None:
    state = p.evidence_state(SLAM.payload, "slam")
    body = json.loads(p.domain_request(state, TAX, H))
    assert set(body) == {"model", "state", "questions"}
    assert body["model"] == "jev-1.14.0"
    assert set(body["state"]) == {"task", "prompt", "target_reference"}
    assert "student" not in json.dumps(body).lower()


def test_dataset_adapters_share_one_schema_and_taxonomy() -> None:
    a = p.evidence_state(SLAM.payload, "slam")
    b = p.evidence_state(STAPLE.payload, "staple")
    assert set(a) == set(b) and set(a["task"]) == set(b["task"])
    assert a["target_reference"]["form"] == "ordered_words"
    assert b["target_reference"]["form"] == "accepted_translations"
    assert len(b["target_reference"]["examples"]) == 6
    qa = json.loads(p.domain_request(a, TAX, H))["questions"]
    qb = json.loads(p.domain_request(b, TAX, STAPLE.item_hash))["questions"]
    assert set(qa) == set(qb)  # same questions, same taxonomy snapshot, only evidence differs
    with pytest.raises(p.MissingEvidence):
        p.evidence_state(STAPLE.payload, "slam")


def test_option_order_is_deterministic_and_item_specific() -> None:
    state = p.evidence_state(SLAM.payload, "slam")
    one = list(
        json.loads(p.domain_request(state, TAX, H))["questions"]["domain_choice"]["criteria"]
    )
    two = list(
        json.loads(p.domain_request(state, TAX, H))["questions"]["domain_choice"]["criteria"]
    )
    other = list(
        json.loads(p.domain_request(state, TAX, "f" * 64))["questions"]["domain_choice"]["criteria"]
    )
    assert one == two and set(one) == set(other) and one != other


def test_stage2_only_asks_requested_domains_and_skips_degenerate_choice() -> None:
    state = p.evidence_state(SLAM.payload, "slam")
    q = json.loads(p.subdomain_request(state, TAX, H, ["tense_aspect", "negation"]))["questions"]
    assert "sub_choice__tense_aspect" in q and "sub_choice__negation" in q
    assert "sub_applies__questions.wh_questions" not in q
    es = p.evidence_state(
        SLAM.payload.replace('"target_language":"en"', '"target_language":"fr"'), "slam"
    )
    assert (
        "sub_choice__verb_forms"
        in json.loads(p.subdomain_request(es, TAX, H, ["verb_forms"]))["questions"]
    )
    assert p.request_tokens_upper(b"x" * 1000) == 700


def test_choice_parsing_rejects_invalid_distributions() -> None:
    state = p.evidence_state(SLAM.payload, "slam")
    body = p.domain_request(state, TAX, H)
    good = json.loads(reply(body).body)
    p.parse_response(json.dumps(good).encode(), body)
    mutations: list[Callable[[dict[str, Any]], object]] = [
        lambda g: g["answers"]["domain_choice"].update(choice="not_a_domain"),
        lambda g: g["answers"]["domain_choice"]["probabilities"].update(negation=2.0),
        lambda g: g["answers"]["domain_choice"]["probabilities"].pop("negation"),
        lambda g: g["answers"].pop("any_competency"),
        lambda g: g["answers"]["any_competency"].update(noul=1.5),
        lambda g: g["answers"].update(extra={"type": "noul", "noul": 0.5}),
        lambda g: g["answers"]["any_competency"].update(type="choice"),
        lambda g: g.update(model="jev-9"),
    ]
    for mutate in mutations:
        broken = json.loads(json.dumps(good))
        mutate(broken)
        with pytest.raises(ValueError):
            p.parse_response(json.dumps(broken).encode(), body)


def test_choice_proposes_noul_rejects_forced_choice() -> None:
    # Choice is forced onto tense_aspect, but Noul rejects every domain and any_competency is high.
    a1 = stage1_answers({}, "tense_aspect", any_c=0.95)
    decision, affirmed = p.stage1(TAX, "en", a1)
    assert affirmed == [] and decision is not None
    assert decision.status == "out_of_taxonomy" and decision.reason == "no_domain_applies"
    assert decision.out_of_taxonomy_level == "domain" and decision.subdomain_tags == ()


def test_abstention_states_are_distinct() -> None:
    uncertain, _ = p.stage1(TAX, "en", stage1_answers({"tense_aspect": 0.5}, "tense_aspect"))
    assert uncertain and uncertain.status == "ambiguous_requires_review"
    assert uncertain.reason == "domain_uncertain"
    disagree, _ = p.stage1(TAX, "en", stage1_answers({"negation": 0.9}, "tense_aspect"))
    assert disagree and disagree.reason == "choice_noul_disagreement"
    no_signal, _ = p.stage1(TAX, "en", stage1_answers({}, "tense_aspect", any_c=0.1))
    assert no_signal and no_signal.status == "ambiguous_requires_review"
    assert no_signal.reason == "no_competency_signal"  # a short or odd item is NOT 'insufficient'
    middle, _ = p.stage1(TAX, "en", stage1_answers({}, "tense_aspect", any_c=0.5))
    assert middle and middle.reason == "competency_signal_uncertain"
    statuses = {uncertain.status, no_signal.status}
    assert "insufficient_source_evidence" not in statuses  # that state comes from C0 only


def test_multilabel_is_preserved_across_domains_and_subdomains() -> None:
    a1 = stage1_answers({"tense_aspect": 0.95, "negation": 0.9}, "tense_aspect")
    # make the Choice also propose 'negation' by editing its probabilities
    a1["domain_choice"]["probabilities"] = {
        d: (0.55 if d == "tense_aspect" else 0.4 if d == "negation" else 0.0)
        for d in a1["domain_choice"]["probabilities"]
    }
    early, affirmed = p.stage1(TAX, "en", a1)
    assert early is None and affirmed == ["tense_aspect", "negation"]
    d = run_stage2(
        a1,
        affirmed,
        {"tense_aspect.past_simple": 0.9, "negation.sentential_negation": 0.95},
    )
    assert d.status == "classified"
    assert d.subdomain_tags == ("negation.sentential_negation", "tense_aspect.past_simple")
    assert d.domain_tags == ("negation", "tense_aspect")


def test_subdomain_outcomes_and_no_taxonomy_expansion() -> None:
    a1 = stage1_answers({"tense_aspect": 0.95}, "tense_aspect")
    none_apply = run_stage2(a1, ["tense_aspect"], {})
    assert none_apply.status == "out_of_taxonomy"
    assert (
        none_apply.out_of_taxonomy_level == "subdomain"
        and none_apply.parent_domain == "tense_aspect"
    )
    assert none_apply.subdomain_tags == ()  # a rejected taxonomy never creates a class
    unsure = run_stage2(a1, ["tense_aspect"], {"tense_aspect.past_simple": 0.5})
    assert unsure.status == "ambiguous_requires_review" and unsure.reason == "subdomain_uncertain"
    ok = run_stage2(a1, ["tense_aspect"], {"tense_aspect.future_reference": 0.9})
    assert set(ok.subdomain_tags) <= TAX.subject_ids
    with pytest.raises(ValueError):
        p.stage2(TAX, "en", a1, {}, ["negation"])  # stage 2 must follow the stage-1 outcome


def test_operational_policies_use_no_outcome_and_differ() -> None:
    a1 = stage1_answers({"tense_aspect": 0.95}, "tense_aspect")
    single = run_stage2(a1, ["tense_aspect"], {"tense_aspect.past_simple": 0.9})
    assert p.operational_p1(single) == "tense_aspect.past_simple"
    assert p.operational_p2(single) == "tense_aspect"
    two = run_stage2(
        a1, ["tense_aspect"], {"tense_aspect.past_simple": 0.9, "tense_aspect.present_perfect": 0.8}
    )
    assert p.operational_p1(two) is None  # conservative: ambiguous among leaves
    assert p.operational_p2(two) == "tense_aspect"  # domain-level policy stays defined
    rival = stage1_answers({"tense_aspect": 0.95, "negation": 0.5}, "tense_aspect")
    blocked = run_stage2(rival, ["tense_aspect"], {"tense_aspect.past_simple": 0.9})
    assert p.operational_p1(blocked) is None and p.operational_p2(blocked) is None


def test_flat_ablation_and_wording_are_separate_protocols() -> None:
    state = p.evidence_state(SLAM.payload, "slam")
    body = p.flat_request(state, TAX, H)
    qids = json.loads(body)["questions"]
    assert all(k.startswith("flat_applies__") or k == "any_competency" for k in qids)
    parsed = p.parse_response(
        reply(body, {"flat_applies__tense_aspect.past_simple": 0.9}).body, body
    )
    assert p.flat(TAX, "en", parsed.answers).subdomain_tags == ("tense_aspect.past_simple",)
    assert p.V3.key(H) != p.FLAT.key(H)
    assert p.V3.taxonomy == p.FLAT.taxonomy and p.V3.protocol != p.FLAT.protocol


def test_p3_tolerates_uncertain_rivals_but_not_affirmed_ones_and_rebuilds_from_json() -> None:
    uncertain = stage1_answers({"tense_aspect": 0.95, "negation": 0.5}, "tense_aspect")
    d = run_stage2(uncertain, ["tense_aspect"], {"tense_aspect.past_simple": 0.9})
    assert p.operational_p2(d) is None and p.operational_p3(d) == "tense_aspect"
    affirmed = stage1_answers({"tense_aspect": 0.95, "negation": 0.9}, "tense_aspect")
    blocked = run_stage2(affirmed, ["tense_aspect"], {"tense_aspect.past_simple": 0.9})
    assert p.operational_p3(blocked) is None
    rebuilt = p.decision_from_json(json.loads(json.dumps(p.encode(d))))
    assert rebuilt == d
    assert p.operational_p1(rebuilt) == p.operational_p1(d)
    assert p.operational_p3(rebuilt) == p.operational_p3(d)
