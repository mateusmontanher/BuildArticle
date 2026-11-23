"""Deterministic sampling, STAPLE partition safety, chronology and the budget-fit rule."""

import json
import sqlite3
from pathlib import Path

from buildarticle.data.c052 import plan as pl
from buildarticle.data.c052 import sampling as sm
from buildarticle.data.identity.canonicalization import Evidence, canonicalize_item
from buildarticle.data.identity.mapping import insert_item

from .builders import old_taxonomy, open_db, taxonomy

PROMPTS = [
    "do you have a car?",
    "i will leave now.",
    "she can swim.",
    "if it rains, we stay.",
    "they were running.",
    "thanks so much.",
    "he does not know.",
    "my sister is older than me.",
    "we bought 3 apples.",
    "the dog that barks is big.",
    "i have a red book.",
    "see you later.",
]


def staple_db(path: Path) -> sqlite3.Connection:
    db = open_db(path)
    with db:
        for i, prompt in enumerate(PROMPTS):
            for partition in ("train", "dev", "test"):
                text = prompt if partition == "train" else f"{prompt} {partition}{i}"
                item = canonicalize_item(
                    Evidence(
                        "en",
                        "pt",
                        "translation",
                        text,
                        tuple(f"traducao {j} de {text}" for j in range(30 if i % 2 else 5)),
                        "accepted_translations",
                    )
                )
                insert_item(db, item)
                db.execute(
                    "INSERT INTO source_item_map(dataset,track,partition,source_file,source_digest,"
                    "line_number,source_id,item_hash,evidence_hash,mapping_status,evidence_used) "
                    "VALUES ('staple','en_pt',?,?,?,?,?,?,?,'classifiable','gold')",
                    (
                        partition,
                        f"{partition}.txt",
                        "d" * 64,
                        i,
                        f"id{partition}{i}",
                        item.item_hash,
                        item.item_hash,
                    ),
                )
    return db


def test_staple_selection_is_deterministic_and_train_only(tmp_path: Path) -> None:
    db = staple_db(tmp_path / "s.sqlite3")
    a = sm.select_staple(db, Path("data"), 8)
    b = sm.select_staple(db, Path("data"), 8)
    assert [x["canonical_item_hash"] for x in a] == [x["canonical_item_hash"] for x in b]
    assert {x["partition"] for x in a} == {"train"} and len(a) == len(
        {x["canonical_item_hash"] for x in a}
    )
    assert all("dev" not in x["source_file"] and "test" not in x["source_file"] for x in a)
    assert all(x["blind_gold_provenance"] and x["source_digest"] for x in a)


def test_stratification_cues_are_not_labels() -> None:
    assert sm.staple_group("thanks!", 100).startswith("short_expression|")
    assert sm.staple_group("do you have a car?", 5).startswith("question|few")
    assert sm.staple_group("i could not go because it was late, but i will try.", 300).endswith(
        "many_translations"
    )
    assert sm.staple_group("i could not go because it was late, but i will try.", 300).startswith(
        "multi_cue_possibly_ambiguous"
    )
    assert sm.staple_group("the cat sleeps on the sofa", 50).startswith("plain_declarative|mid")


def test_interleave_is_balanced_and_reproducible() -> None:
    groups = {"a": ["a1", "a2", "a3"], "b": ["b1", "b2"], "c": ["c1"]}
    order = sm.interleave(groups, "x")
    assert order == sm.interleave(groups, "x") and sorted(order) == sorted(sum(groups.values(), []))
    assert {order[0][0], order[1][0], order[2][0]} == {"a", "b", "c"}


def test_chronological_integrity_check() -> None:
    ok = [
        {"student_alias": "s", "day_relative": 1, "sequence_index": 1},
        {"student_alias": "s", "day_relative": 1, "sequence_index": 2},
        {"student_alias": "s", "day_relative": 2.5, "sequence_index": 1},
    ]
    assert sm.chronology_ok(ok)
    assert not sm.chronology_ok([ok[2], ok[0]])


def test_frozen_cohort_if_present_is_chronological_and_disjoint_from_earlier_cohorts() -> None:
    local = Path("data/processed/m1_1_c052/cohort.json")
    earlier = [
        Path("data/processed/m1_1_c0_5/frozen-sample.json"),
        Path("data/processed/m1_1_c051/cohort.json"),
    ]
    if not local.exists() or not all(p.exists() for p in earlier):
        return  # artefacts are git-ignored; verified by the offline audit when present
    cohort = json.loads(local.read_text(encoding="utf-8"))
    assert sm.chronology_ok(cohort["events"])
    aliases = {e["student_alias"] for e in cohort["events"]}
    assert len(aliases) == 10 and all(a.startswith("c052-") for a in aliases)
    for path in earlier:
        other = json.loads(path.read_text(encoding="utf-8"))
        assert not aliases & {e["student_alias"] for e in other["events"]}


def test_plan_fill_rule_stops_at_the_ceiling_and_reports_loss(tmp_path: Path) -> None:
    db = open_db(tmp_path / "p.sqlite3")
    tax, old = taxonomy(), old_taxonomy()
    staple, cohort_items, tracks = [], {}, {}
    for i in range(4):
        s = canonicalize_item(
            Evidence(
                "en",
                "pt",
                "translation",
                f"staple prompt {i}.",
                ("a", "b"),
                "accepted_translations",
            )
        )
        c = canonicalize_item(
            Evidence(
                "es",
                "en",
                "reverse_tap",
                f"frase número {i}",
                ("sentence", f"number{i}"),
                "ordered_reference_tokens",
            )
        )
        with db:
            insert_item(db, s)
            insert_item(db, c)
        staple.append({"canonical_item_hash": s.item_hash, "payload": s.payload})
        cohort_items[c.item_hash] = c.payload
        tracks[c.item_hash] = "en_es"
    big = pl.build_plan(
        db, tax, old, staple=staple, anchors={}, cohort_items=cohort_items, cohort_tracks=tracks
    )
    assert big["tiers"]["staple"]["selected"] == 4 and big["tiers"]["new_cohort"]["selected"] == 4
    assert big["stopped_at"] is None
    one = big["blocks"][0]["core_reserve_nano_usd"]
    small = pl.build_plan(
        db,
        tax,
        old,
        staple=staple,
        anchors={},
        cohort_items=cohort_items,
        cohort_tracks=tracks,
        ceiling_nano_usd=int(one * 5.5),
    )
    assert small["pessimistic_total_nano_usd"] <= int(one * 5.5)
    assert (
        small["tiers"]["staple"]["selected"] == 4 and small["tiers"]["new_cohort"]["selected"] == 1
    )
    assert small["stopped_at"]["tier"] == "new_cohort"
    again = pl.build_plan(
        db,
        tax,
        old,
        staple=staple,
        anchors={},
        cohort_items=cohort_items,
        cohort_tracks=tracks,
        ceiling_nano_usd=int(one * 5.5),
    )
    assert pl.fingerprint(small, {"a": "1"}) == pl.fingerprint(again, {"a": "1"})
    assert pl.fingerprint(small, {"a": "1"}) != pl.fingerprint(small, {"a": "2"})
    assert small["baseline_completion_not_requested_nano_usd"] > 0
