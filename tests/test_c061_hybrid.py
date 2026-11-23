"""C0.6.1 hybrid labeling: equivalence, pass 2, routing, Jev cache, consolidation, no spend."""

import inspect
import json
import re
import sqlite3
from pathlib import Path
from typing import Any

import pytest

from buildarticle.data.c052 import executor as ex
from buildarticle.data.c06 import queue as q
from buildarticle.data.c061 import (
    consolidate,
    equivalence,
    evaluate,
    jevcache,
    passes,
    routing,
    stability,
)
from buildarticle.data.identity.canonicalization import canonical_json, sha256

ITEM = {
    "item_id": "C000001",
    "source_language": "es",
    "target_language": "en",
    "exercise_type": "reverse_tap",
    "learner_activity": "tiles",
    "prompt": "Yo tengo un traje.",
    "target_reference": {"form": "ordered_words_joined", "text": "I have a suit"},
}
SRC = Path(__file__).resolve().parents[1] / "src/buildarticle/data/c061"


def tag(
    sid: str = "determiners.articles", text: str = "a suit", strength: str = "moderate"
) -> dict[str, Any]:
    return {
        "subject_id": sid,
        "evidence_role": "target_reference",
        "evidence_text": text,
        "pedagogical_justification": "Learner must supply the article.",
        "evidence_strength": strength,
    }


def rec(status: str = "classified", tags: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    return {
        "item_id": "C000001",
        "classification_status": status,
        "all_tags": [tag()] if tags is None and status == "classified" else (tags or []),
        "candidate_subject_ids": [],
        "uncertainties": [],
        "out_of_taxonomy_candidate": None,
        "notes": None,
    }


# ------------------------------------------------------------------------------------- G0


def _member(h: str, etype: str, **over: Any) -> dict[str, Any]:
    base = {
        "hash": h,
        "exercise_type": etype,
        "source_language": "es",
        "target_language": "en",
        "prompt_normalized": "Yo tengo un traje.",
        "reference_kind": "ordered_reference_tokens",
        "task_context_normalized": None,
        "reference_material_normalized": ["I", "have", "a", "suit"],
    }
    return {**base, **over}


def test_modality_only_group_is_valid() -> None:
    status, _ = equivalence._group_status(
        [_member("a", "reverse_tap"), _member("b", "reverse_translate")]
    )
    assert status == "equivalent_modality_only"


def test_singleton_is_never_a_merge() -> None:
    assert equivalence._group_status([_member("a", "reverse_tap")])[0] == "singleton_no_merge"


@pytest.mark.parametrize(
    "over",
    [
        {"prompt_normalized": "Otro"},
        {
            "reference_material_normalized": ["I", "have", "a suit"]
        },  # same joined text, other boundaries
        {"task_context_normalized": "ctx"},
        {"target_language": "fr"},
    ],
)
def test_unsafe_merges_are_flagged_not_accepted(over: dict[str, Any]) -> None:
    status, why = equivalence._group_status(
        [_member("a", "reverse_tap"), _member("b", "reverse_translate", **over)]
    )
    assert status == "invalid_merge" and why


def test_unexpected_modality_combination_is_unresolved() -> None:
    assert (
        equivalence._group_status([_member("a", "reverse_tap"), _member("b", "reverse_tap")])[0]
        == "unresolved"
    )


# ------------------------------------------------------------------------------------- G1


def _queue_with_pass1(tmp_path: Path, n: int = 120) -> Any:
    db = q.connect(tmp_path / "q.sqlite3")
    db.execute(
        "CREATE TABLE content_keys (key_sha TEXT PRIMARY KEY, item_id TEXT, dataset TEXT, "
        "track TEXT, "
        "position INTEGER, shard TEXT, input_json TEXT, hashes_json TEXT)"
    )
    for i in range(n):
        key = f"k{i:04d}"
        item = {**ITEM, "item_id": f"C{i + 1:06d}"}
        db.execute(
            "INSERT INTO content_keys VALUES (?,?,?,?,?,?,?,?)",
            (
                key,
                item["item_id"],
                "slam",
                "en_es",
                i,
                "0000",
                json.dumps(item),
                json.dumps([f"h{i}"]),
            ),
        )
        db.execute(
            "INSERT INTO results VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
            (
                passes.PASS1,
                key,
                "haiku_primary",
                "c0.6-haiku-direct-v2",
                "tax",
                "s",
                "classified",
                '["determiners.articles"]',
                json.dumps(rec()),
                "raw",
                "haiku",
                "now",
            ),
        )
    db.commit()
    return db


def test_second_pass_is_same_items_same_inputs_no_labels(tmp_path: Path) -> None:
    db = _queue_with_pass1(tmp_path)
    before = db.execute("SELECT COUNT(*) FROM results WHERE pass_id=?", (passes.PASS1,)).fetchone()[
        0
    ]
    rep = passes.prepare_second_pass(db, tmp_path / "in")
    assert rep["n_items"] == 120 and rep["newly_enqueued"] == 120
    seen = []
    for f in sorted((tmp_path / "in").glob("*.jsonl")):
        for line in f.read_text(encoding="utf-8").splitlines():
            obj = json.loads(line)
            assert set(obj) == passes.WORKER_FIELDS  # evidence only: no tags, no pass-1 output
            assert "all_tags" not in line and "classification_status" not in line
            seen.append(obj["item_id"])
    assert sorted(seen) == [f"C{i + 1:06d}" for i in range(120)]
    # pass 1 untouched, pass 2 has its own rows
    assert (
        db.execute("SELECT COUNT(*) FROM results WHERE pass_id=?", (passes.PASS1,)).fetchone()[0]
        == before
    )
    assert (
        db.execute("SELECT COUNT(*) FROM queue WHERE pass_id=?", (passes.PASS2,)).fetchone()[0]
        == 120
    )


def test_second_pass_prepare_is_idempotent_and_reshards(tmp_path: Path) -> None:
    db = _queue_with_pass1(tmp_path)
    first = passes.prepare_second_pass(db, tmp_path / "in")
    second = passes.prepare_second_pass(db, tmp_path / "in")
    assert second["newly_enqueued"] == 0 and second["input_sha256"] == first["input_sha256"]
    order = [
        r[0]
        for r in db.execute(
            "SELECT item_hash FROM queue WHERE pass_id=? ORDER BY shard,item_hash", (passes.PASS2,)
        )
    ]
    assert order != sorted(order)[: len(order)] or len(order) < 2  # salted order, not pass-1 order


def test_leaky_worker_input_is_refused(tmp_path: Path) -> None:
    db = _queue_with_pass1(tmp_path, n=3)
    db.execute(
        "UPDATE content_keys SET input_json=? WHERE key_sha='k0001'",
        (json.dumps({**ITEM, "pass1_tags": ["x"]}),),
    )
    db.commit()
    with pytest.raises(ValueError, match="unexpected worker-input fields"):
        passes.prepare_second_pass(db, tmp_path / "in")


def test_worker_input_has_no_outcome_or_student_fields() -> None:
    assert not {"outcome", "student", "user", "days", "correct", "label"} & passes.WORKER_FIELDS


def test_no_duplicate_claim_and_recovery_after_stop(tmp_path: Path) -> None:
    db = _queue_with_pass1(tmp_path, n=60)
    passes.prepare_second_pass(db, tmp_path / "in")
    token, claimed = q.claim_shard(db, passes.PASS2, "0000")
    assert claimed
    _, again = q.claim_shard(db, passes.PASS2, "0000")
    assert again == []  # nobody can double-claim
    assert q.release_claims(db, passes.PASS2, token) == len(claimed)  # quota stop -> retryable
    token2, again2 = q.claim_shard(db, passes.PASS2, "0000")
    assert len(again2) == len(claimed) and token2 != token


def test_pass2_ingest_never_overwrites_pass1(tmp_path: Path) -> None:
    db = _queue_with_pass1(tmp_path, n=60)
    passes.prepare_second_pass(db, tmp_path / "in")
    token, hashes = q.claim_shard(db, passes.PASS2, "0000")
    items = passes.shard_items(db, passes.PASS2, "0000")
    assert set(items) == set(hashes)
    lines = "\n".join(
        json.dumps(
            {**rec(tags=[tag("tense_aspect.present_simple", "have")]), "item_id": it["item_id"]}
        )
        for it in items.values()
    )
    rep = q.ingest_shard_output(
        db,
        pass_id=passes.PASS2,
        shard="0000",
        token=token,
        raw_text=lines,
        items=items,
        subject_ids=frozenset({"tense_aspect.present_simple", "determiners.articles"}),
        provenance="haiku_independent_review",
        worker_model="haiku",
        usage={},
        taxonomy_version="tax",
        protocol_version="c0.6-haiku-direct-v2",
    )
    assert rep["valid"] == len(items)
    k = next(iter(items))
    p1 = json.loads(
        db.execute(
            "SELECT subject_ids FROM results WHERE pass_id=? AND item_hash=?", (passes.PASS1, k)
        ).fetchone()[0]
    )
    p2 = json.loads(
        db.execute(
            "SELECT subject_ids FROM results WHERE pass_id=? AND item_hash=?", (passes.PASS2, k)
        ).fetchone()[0]
    )
    assert p1 == ["determiners.articles"] and p2 == ["tense_aspect.present_simple"]


def test_stability_metrics_basic() -> None:
    assert stability.jaccard({"a", "b"}, {"b", "c"}) == pytest.approx(1 / 3)
    assert stability.jaccard(set(), set()) == 1.0


# ------------------------------------------------------------------------------------- G2


def test_routing_flags_each_signal() -> None:
    ok = rec()
    assert routing.flags_for(ITEM, ok, ok) == []
    assert "status_not_classified" in routing.flags_for(
        ITEM, rec("out_of_taxonomy"), ok
    ) and "passes_status_differ" in routing.flags_for(ITEM, rec("out_of_taxonomy"), ok)
    other = rec(tags=[tag("tense_aspect.present_simple", "have")])
    assert "passes_no_shared_tag" in routing.flags_for(ITEM, ok, other)
    both = rec(tags=[tag(), tag("tense_aspect.present_simple", "have")])
    assert "passes_tag_sets_differ" in routing.flags_for(ITEM, ok, both)
    bad_span = rec(tags=[tag(text="a mansion")])
    assert "evidence_span_invalid" in routing.flags_for(ITEM, bad_span, bad_span)
    many = rec(
        tags=[
            tag(s, "have")
            for s in (
                "tense_aspect.present_simple",
                "determiners.articles",
                "verb_forms.person_number_agreement",
                "pronouns.subject_pronouns",
            )
        ]
    )
    assert "many_tags" in routing.flags_for(ITEM, many, many)
    short = {**ITEM, "target_reference": {"form": "x", "text": "Hola"}, "prompt": "Hi"}
    assert "short_reference" in routing.flags_for(
        short, rec(tags=[tag(text="Hola")]), rec(tags=[tag(text="Hola")])
    )
    corrupt = {**ITEM, "prompt": "Yo tengo \ufffd traje."}
    assert "corrupted_text_signature" in routing.flags_for(corrupt, ok, ok)
    prone = rec(tags=[tag("noun_phrase.gender_number_agreement", "suit")])
    assert "problem_prone_subject" in routing.flags_for(ITEM, prone, prone)


def test_routing_never_uses_outcomes_or_jev() -> None:
    code = "".join(
        inspect.getsource(f) for f in (routing.flags_for, routing.route, routing.select_controls)
    )
    assert not re.search(r"outcome|jev|y_exercise|student|future", code.lower())
    assert list(inspect.signature(routing.flags_for).parameters) == ["item", "rec1", "rec2"]


def _units(n: int) -> list[dict[str, Any]]:
    return [
        {
            "unit_id": f"k{i}",
            "content_key": f"k{i}",
            "dataset": "slam" if i % 2 else "staple",
            "track": "en_es" if i % 2 else "en_pt",
            "item": {**ITEM, "item_id": f"C{i:06d}"},
            "rec1": rec(),
            "rec2": rec(),
            "hashes": [f"h{i}"],
            "population": "production",
        }
        for i in range(n)
    ]


def test_control_selection_is_deterministic_stratified_and_records_probability() -> None:
    a = routing.route(_units(40))
    b = routing.route(_units(40))
    assert a == b
    controls = [d for d in a if d["selection_reason"].startswith("random_control")]
    assert controls and all(d["inclusion_probability"] == pytest.approx(0.25) for d in controls)
    assert {d["control"]["stratum"] for d in controls} == {"slam|en_es", "staple|en_pt"}
    assert not any(d["flags"] for d in controls)  # controls come only from low-risk items
    assert len(controls) == 10  # ceil(0.25 * 20) per stratum


def test_config_hash_is_stable_and_policy_must_be_frozen(tmp_path: Path) -> None:
    assert sha256(canonical_json(routing.CONFIG)) == routing.CONFIG_SHA256
    with pytest.raises(RuntimeError, match="not frozen"):
        evaluate.compare_with_jev(_units(2), [], {}, tmp_path)
    (tmp_path / evaluate.POLICY_FILE).write_text(
        json.dumps({"config_sha256": "other"}), encoding="utf-8"
    )
    with pytest.raises(RuntimeError, match="not frozen"):
        evaluate.compare_with_jev(_units(2), [], {}, tmp_path)


def test_unpaired_units_are_not_invented(tmp_path: Path) -> None:
    (tmp_path / evaluate.POLICY_FILE).write_text(
        json.dumps({"config_sha256": routing.CONFIG_SHA256}), encoding="utf-8"
    )
    units = _units(4)
    dec = evaluate.routed(units)
    assert evaluate.compare_with_jev(units, dec, {}, tmp_path) == []  # no Jev row -> no pair
    v3 = {
        "h1": {"classification_key": "x", "status": "classified", "tags": ["determiners.articles"]}
    }
    rows = evaluate.compare_with_jev(units, dec, v3, tmp_path)
    assert len(rows) == 1 and rows[0]["cmp_pass1"]["exact_tags"]


# ------------------------------------------------------------------------------------- G3 cache


def _identity_stub(path: Path, rows: list[tuple[str, str, str, str, str]]) -> None:
    db = sqlite3.connect(path)
    db.execute(
        "CREATE TABLE c052_results (classification_key TEXT, item_hash TEXT, protocol TEXT, "
        "label_status TEXT, tags TEXT)"
    )
    db.execute("CREATE TABLE c053_results (classification_key TEXT)")
    db.executemany("INSERT INTO c052_results VALUES (?,?,?,?,?)", rows)
    db.commit()
    db.close()


def test_cache_requires_exact_v3_key_and_protocol(tmp_path: Path) -> None:
    good_key = ex.VERSIONS["v3"].key("hashA")
    _identity_stub(
        tmp_path / "id.sqlite3",
        [
            (good_key, "hashA", "v3", "classified", '["determiners.articles"]'),
            (
                "stale-key",
                "hashB",
                "v3",
                "classified",
                '["determiners.articles"]',
            ),  # fingerprint mismatch
            (
                ex.VERSIONS["flat"].key("hashC"),
                "hashC",
                "flat",
                "classified",
                "[]",
            ),  # not V3
        ],
    )
    out, info = jevcache.load_v3(tmp_path / "id.sqlite3")
    assert set(out) == {"hashA"} and info["rejected_fingerprint_mismatch"] == 1
    assert out["hashA"]["status"] == "classified"


# --------------------------------------------------------------------------- consolidation


def _cons(
    r1: dict[str, Any],
    r2: dict[str, Any],
    jev: list[dict[str, Any]],
    verdicts: dict[str, Any] | None = None,
) -> dict[str, Any]:
    unit = {
        "population": "production",
        "unit_id": "u1",
        "content_key": "u1",
        "hashes": ["h"],
        "dataset": "slam",
        "track": "en_es",
        "item": ITEM,
        "rec1": r1,
        "rec2": r2,
    }
    return consolidate.consolidate_unit(unit, jev, verdicts or {})


def _states(c: dict[str, Any]) -> dict[str, str]:
    return {t["subject_id"]: t["review_status"] for t in c["tags"]}


def test_abc_versus_abd_keeps_both_observations() -> None:
    a, b, c = (
        "determiners.articles",
        "tense_aspect.present_simple",
        "verb_forms.person_number_agreement",
    )
    d = "pronouns.subject_pronouns"
    r = rec(tags=[tag(a), tag(b, "have"), tag(c, "have")])
    jev = [{"status": "classified", "tags": [a, b, d]}]
    states = _states(_cons(r, r, jev))
    assert states[a] == states[b] == "cross_model_corroborated"
    assert states[c] == "disputed" and states[d] == "disputed"  # no union, no intersection
    out = _cons(r, r, jev)
    assert out["human_gold"] is False and out["classification_status_pass1"] == "classified"
    jonly = next(t for t in out["tags"] if t["subject_id"] == d)
    assert (
        jonly["jev_presence"]
        and not jonly["first_pass_presence"]
        and jonly["review_reason"].startswith("Jev V3 only")
    )


def test_without_jev_states_are_interpass_only() -> None:
    a, b = "determiners.articles", "tense_aspect.present_simple"
    states = _states(_cons(rec(tags=[tag(a), tag(b, "have")]), rec(tags=[tag(a)]), []))
    assert states == {a: "interpass_stable", b: "disputed"}


def test_jev_non_classified_does_not_count_as_absence() -> None:
    a = "determiners.articles"
    states = _states(_cons(rec(), rec(), [{"status": "ambiguous_requires_review", "tags": []}]))
    assert states == {a: "interpass_stable"}


def test_sonnet_verdicts_update_state_but_keep_observations(tmp_path: Path) -> None:
    a, b = "determiners.articles", "tense_aspect.present_simple"
    r1, r2 = rec(tags=[tag(a), tag(b, "have")]), rec(tags=[tag(a)])
    v = {f"u1|{b}": {"verdict": "unresolved", "rationale": "x"}}
    c = _cons(r1, r2, [], v)
    assert _states(c)[b] == "unresolved"
    t = next(x for x in c["tags"] if x["subject_id"] == b)
    assert (
        t["first_pass_presence"]
        and not t["second_pass_presence"]
        and t["sonnet_verdict"] == "unresolved"
    )
    bad = tmp_path / "v.json"
    bad.write_text(
        json.dumps(
            {"verdicts": [{"unit_id": "u", "subject_id": "s", "verdict": "maybe", "rationale": ""}]}
        ),
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="invalid verdict"):
        consolidate.load_verdicts(bad)
    assert consolidate.load_verdicts(tmp_path / "missing.json") == {}


def test_consolidation_is_deterministic() -> None:
    r = rec()
    one = json.dumps(_cons(r, r, []), sort_keys=True)
    assert one == json.dumps(_cons(r, r, []), sort_keys=True)


# ------------------------------------------------------------------------------------- no spend


def test_package_contains_no_paid_call_path() -> None:
    for f in SRC.glob("*.py"):
        text = f.read_text(encoding="utf-8")
        assert not re.search(
            r"^\s*(import|from)\s+(httpx|requests|urllib|aiohttp)\b", text, re.M
        ), f.name
        assert "JEV_API_KEY" not in text and "load_dotenv" not in text, f.name
        assert "runner.ask" not in text and "Runner(" not in text and "run_item(" not in text, (
            f.name
        )


def test_identity_ledger_is_opened_read_only() -> None:
    for name in ("equivalence.py", "jevcache.py", "budget.py"):
        text = (SRC / name).read_text(encoding="utf-8")
        for line in text.splitlines():
            if "sqlite3.connect(" in line:
                assert "mode=ro" in line, (name, line)


def test_budget_plans_are_unauthorized_by_construction() -> None:
    text = (SRC / "budget.py").read_text(encoding="utf-8")
    assert '"authorized": False' in text and '"stop_on_budget": True' in text
    assert "NOT AUTHORIZED" in text
