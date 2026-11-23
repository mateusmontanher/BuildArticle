"""Stage B diagnostics on synthetic paired results: arithmetic, honesty and sample selection."""

import json
import sqlite3
from typing import Any

from buildarticle.data.c053 import diagnostics as dg
from buildarticle.data.c053 import report as rp


def dec(status: str, tags: tuple[str, ...] = (), **trace: Any) -> dict[str, Any]:
    return {
        "status": status,
        "reason": None if status == "classified" else "subdomain_uncertain",
        "subdomain_tags": list(tags),
        "domain_tags": sorted({t.split(".")[0] for t in tags}),
        "trace": trace or {"domain_noul": {"a": 0.5}, "sub_noul": {"a.b": 0.6}},
    }


def role(status: str = "complete") -> dict[str, Any]:
    signals = {
        "pos_pattern": "PRON VERB",
        "dep_pattern": "nsubj ROOT",
        "verbs": [{"lemma": "pay", "verb_form": "Fin", "tense": "Pres"}],
        "negation": {"observed": False},
        "interrogative": {"observed": False},
        "subject_verb_agreement": "none_observed",
        "noun_phrases": "none_observed",
    }
    return {"language": "es", "analysis_status": status, "signals": signals, "tokens": []}


def item(
    i: int,
    v3: dict[str, Any],
    v4: dict[str, Any] | None,
    *,
    dataset: str = "SLAM",
    track: str = "en_es",
    direction: str = "es>en",
    sampled: bool = True,
    blind: str | None = None,
    flags: list[str] | None = None,
) -> dict[str, Any]:
    row = {
        "item_alias": f"{dataset.lower()}-{i:03d}",
        "canonical_item_hash": f"{i:064x}",
        "dataset": dataset,
        "track": track,
        "language_direction": direction,
        "exercise_type": "reverse_tap",
        "prompt": f"p{i}",
        "reference_shown_to_jev": f"r{i}",
        "in_paired_sample": sampled,
        "blind_review_id": blind,
        "spacy_quality_flags": json.dumps(flags or []),
    }
    return {
        "row": row,
        "v3": v3,
        "v4": v4,
        "dataset": dataset.lower(),
        "roles": {"source_prompt": role(), "target_reference": role()},
    }


C, A, O_O_T = "classified", "ambiguous_requires_review", "out_of_taxonomy"
PAST = ("tense_aspect.past_simple",)
PRES = ("tense_aspect.present_simple",)


def population() -> dict[str, Any]:
    items = [
        item(1, dec(C, PAST), dec(C, PAST)),
        item(2, dec(C, PAST), dec(A)),
        item(3, dec(A), dec(C, PRES)),
        item(4, dec(O_O_T), dec(C, ("pronouns.subject_pronouns",))),
        item(5, dec(O_O_T), dec(O_O_T)),
        item(6, dec(C, PAST), dec(C, PRES)),
        item(
            7, dec(C, PAST), dec(C, PAST + PRES), dataset="STAPLE", track="en_pt", direction="en>pt"
        ),
        item(8, dec(C, PAST), None, sampled=True),  # planned, no V4 result
        item(9, dec(C, PAST), None, sampled=False),  # outside the authorized sample
    ]
    return {f"k{i}": d for i, d in enumerate(items)}


def test_transition_matrix_counts_every_planned_item_once_with_an_incomplete_column() -> None:
    out = dg.transition_matrix(population())
    m = out["matrix"]
    assert out["total_items"] == 8  # the unsampled item is not part of the matrix
    assert m["classified"] == {
        "classified": 3,
        "ambiguous": 1,
        "out_of_taxonomy": 0,
        "incomplete": 1,
    }
    assert m["ambiguous"]["classified"] == 1 and m["out_of_taxonomy"]["classified"] == 1
    assert m["out_of_taxonomy"]["out_of_taxonomy"] == 1
    assert sum(sum(row.values()) for row in m.values()) == 8


def test_tag_set_changes_separate_status_moves_from_tag_changes() -> None:
    out = dg.tag_set_changes(population())
    assert out["items_classified_in_both"] == 3  # items 1, 6 and 7; item 2 became ambiguous
    assert out["subdomain_tag_set_relation"] == {
        "exact": 1,
        "disjoint": 1,
        "superset_added_only": 1,
    }
    assert out["tags_added_by_v4_total_occurrences"] == 4  # items 3, 4, 6 and 7
    assert out["multilabel_items_v4"] == 1


def test_language_tables_use_the_real_direction_not_just_the_track() -> None:
    tables = dg.language_tables(population())
    assert set(tables["by_direction_source_to_target"]) == {"es>en", "en>pt"}
    assert tables["by_track"]["en_es"]["completed"] == 6
    assert tables["by_track"]["en_pt"]["v3_classified"] == 1
    assert tables["by_track"]["en_es"]["planned"] == 7  # includes the planned-but-incomplete item


def test_regressions_cover_abstention_and_tag_changes_only_for_v3_classified() -> None:
    kinds = {r["item_alias"]: r["kind"] for r in dg.classified_regressions(population())}
    assert kinds["slam-002"] == "v4_ambiguous"
    assert kinds["slam-006"] == "tags_replaced"
    assert kinds["staple-007"] == "tags_added"
    assert "slam-001" not in kinds and "slam-003" not in kinds  # unchanged / not V3 classified


def test_open_set_overlay_distinguishes_unrun_from_incomplete() -> None:
    detail = population()
    discovery = {
        "primary_pool_out_of_taxonomy": {
            "status": "clustered",
            "clusters": [
                {
                    "candidate_id": "s1",
                    "members": ["slam-004", "slam-005"],
                    "size": 2,
                    "review_status": "candidate",
                    "apparent_topic_only": False,
                }
            ],
            "lexical_baseline_same_items": {"clusters": []},
            "noise": [],
        },
        "exploratory_pool_v3_not_classified": {"status": "insufficient_candidates"},
    }
    out = dg.open_set_overlay(detail, discovery)
    assert out["v4_status_of_v3_oot"] == {"classified": 1, "out_of_taxonomy": 1}
    assert out["still_out_of_taxonomy"] == ["slam-005"]
    cluster = out["clusters_with_v4_outcome"]["primary_pool_out_of_taxonomy"]["clusters"][0]
    assert cluster["v4_status"] == {"classified": 1, "out_of_taxonomy": 1}
    assert dg.v4_label(detail["k8"]) == "not_in_paired_sample"
    assert dg.v4_label(detail["k7"]) == "incomplete"


def test_sample_selection_is_deterministic_prefers_non_blind_and_reports_gaps() -> None:
    detail = population()
    detail["k3"]["row"]["blind_review_id"] = (
        "rv-001"  # an ambiguous->classified item in the blind set
    )
    detail["k9"] = item(10, dec(A), dec(C, PRES))  # a second ambiguous->classified candidate
    first, report = dg.select_samples(detail)
    second, _ = dg.select_samples(dict(reversed(list(detail.items()))))
    assert [e["detail"]["row"]["item_alias"] for e in first] == [
        e["detail"]["row"]["item_alias"] for e in second
    ]
    picked = [
        e["detail"]["row"]["item_alias"]
        for e in first
        if e["category"] == "ambiguous_to_classified"
    ]
    assert picked[0] == "slam-010"  # the non-blind candidate comes first
    assert report["ambiguous_to_classified"]["available_unique"] == 2
    assert report["oot_to_classified"]["selected"] == 1  # only one such item exists: no fabrication
    assert report["cross_language"]["observed"] is False
    assert len({e["detail"]["row"]["canonical_item_hash"] for e in first}) == len(
        first
    )  # unique items
    text = dg.render_sample(1, first[0])
    assert "Prompt (" in text and "V3:" in text and "V4:" in text and "Evidência spaCy" in text


def test_key_scores_never_invent_missing_values() -> None:
    assert dg.key_scores(None) == {}
    scores = dg.key_scores(
        dec(C, PAST, domain_noul={"a": 0.9, "b": 0.1}, sub_noul={"a.b": 0.75}, any=0.99)
    )
    assert scores == {
        "domain_noul>=0.30": {"a": 0.9},
        "subdomain_noul>=0.30": {"a.b": 0.75},
        "any_competency": 0.99,
    }


def test_ledger_report_reconciles_billing_and_flags_duplicates() -> None:
    db = sqlite3.connect(":memory:")
    db.row_factory = sqlite3.Row
    db.execute(
        "CREATE TABLE c053_requests (request_key, item_hash, protocol, stage, status, input_tokens,"
        " output_tokens, billed_nano_usd, reserved_nano_usd, response_json, error_code)"
    )
    for item_hash, stage in (("a", "domain"), ("a", "subdomain"), ("b", "domain")):
        db.execute(
            "INSERT INTO c053_requests VALUES (?,?,?,?,?,?,?,?,?,?,?)",
            (
                item_hash + stage,
                item_hash,
                "p",
                stage,
                "success",
                1000,
                10,
                42_000,
                60_000,
                json.dumps({"usage": {"input_tokens": 1000, "output_tokens": 10}}),
                None,
            ),
        )
    out = dg.ledger_report(db, 150_000_000, 2, 4)
    assert out["successful_requests"] == 3 and out["input_tokens"] == 3000
    assert out["billed_usd"] == 3 * 42_000 / 1e9 and out["billed_equals_tokens_x_price"]
    assert out["tokens_reconcile_with_responses"] and out["duplicate_item_stage_requests"] == 0
    assert out["uncertain_charges"] == 0 and out["failed_requests"] == 0
    assert out["remaining_budget_usd"] == (150_000_000 - 126_000) / 1e9
    db.execute(
        "INSERT INTO c053_requests VALUES "
        "('z','a','p','domain','failed',NULL,NULL,NULL,60000,NULL,'x')"
    )
    again = dg.ledger_report(db, 150_000_000, 2, 4)
    assert again["duplicate_item_stage_requests"] == 1 and again["failed_requests"] == 1


def test_budget_report_states_the_authorization_honestly() -> None:
    plan = {
        "cost_curve": {"0.10": {"blocks": 1, "pessimistic_usd": 0.1}},
        "protocol": "v4",
        "sample_items": 2,
        "blocks_selected": 2,
        "max_requests": 4,
        "price_nano_usd_per_input_token": 42,
        "pessimistic_total_nano_usd": 1,
        "proposed_ceiling_nano_usd": 150_000_000,
        "expected_nano_usd": 1,
        "expected_input_tokens": 1,
        "v3_actual_nano_usd_same_items": 1,
        "median_state_extra_bytes": 1,
        "v4_cache_hits_excluded": 0,
        "reservation_rule": "r",
        "rule": "r",
        "expected_basis": "b",
    }
    manifest = {"model": "jev-1.14.0", "plan_fingerprint": "f" * 64}
    pending = rp.budget_report(plan, manifest)
    assert "NOT_AUTHORIZED" in pending and "0 chamadas" in pending
    done = rp.budget_report(plan, manifest, {"billed_usd": 0.07, "successful_requests": 3})
    assert "AUTHORIZED (Stage B)" in done and "bilhão" in done and "US$ 0,15" in done
