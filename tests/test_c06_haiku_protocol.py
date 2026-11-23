"""C0.6 direct-LLM labeling: validator, resume-safe queue, provenance guard, content-key export."""

import json
from pathlib import Path
from typing import Any

import pytest

from buildarticle.data.c06 import corpus
from buildarticle.data.c06 import protocol as p
from buildarticle.data.c06 import queue as q

SUBJECTS = frozenset(
    {"determiners.articles", "tense_aspect.present_simple", "verb_forms.person_number_agreement"}
)
ITEM = {
    "item_id": "P001",
    "source_language": "es",
    "target_language": "en",
    "exercise_type": "reverse_tap",
    "learner_activity": "tiles",
    "prompt": "Yo tengo un traje.",
    "target_reference": {"form": "ordered_words_joined", "text": "I have a suit"},
}


def tag(
    subject: str = "determiners.articles",
    text: str = "a suit",
    role: str = "target_reference",
    strength: str = "moderate",
) -> dict[str, Any]:
    return {
        "subject_id": subject,
        "evidence_role": role,
        "evidence_text": text,
        "pedagogical_justification": "Learner must supply the indefinite article a.",
        "evidence_strength": strength,
    }


def rec(**over: Any) -> dict[str, Any]:
    base: dict[str, Any] = {
        "item_id": "P001",
        "classification_status": "classified",
        "all_tags": [tag()],
        "candidate_subject_ids": [],
        "uncertainties": [],
        "out_of_taxonomy_candidate": None,
        "notes": None,
    }
    return {**base, **over}


def test_valid_record_passes() -> None:
    assert p.validate_record(rec(), ITEM, SUBJECTS).ok


@pytest.mark.parametrize(
    ("raw", "needle"),
    [
        (rec(all_tags=[tag("articles")]), "unknown subject_id"),  # missing domain prefix
        (rec(all_tags=[tag(text="a mansion")]), "not found"),  # invented evidence
        (rec(all_tags=[tag(role="source_prompt", text="a suit")]), "not found in source_prompt"),
        (rec(all_tags=[]), "classified requires"),
        (rec(classification_status="out_of_taxonomy"), "must have empty all_tags"),
        (
            rec(classification_status="ambiguous_requires_review", all_tags=[]),
            "requires uncertainties",
        ),
        (
            rec(classification_status="out_of_taxonomy", all_tags=[]),
            "requires out_of_taxonomy_candidate",
        ),
        (rec(classification_status="bogus"), "invalid classification_status"),
        (rec(item_id="P999"), "item_id mismatch"),
        (rec(all_tags=[tag(), tag()]), "duplicate subject_id"),
        (rec(confidence=0.93), "unknown fields"),  # numeric confidence is never accepted
        (rec(all_tags=[tag(strength="certain")]), "invalid evidence_strength"),
    ],
)
def test_invalid_records_are_rejected(raw: dict[str, Any], needle: str) -> None:
    verdict = p.validate_record(raw, ITEM, SUBJECTS)
    assert not verdict.ok
    assert any(needle in e for e in verdict.errors), verdict.errors


def test_evidence_matching_is_case_and_space_insensitive_but_verbatim() -> None:
    assert p.evidence_present("I  HAVE", ITEM, "target_reference")
    assert not p.evidence_present("I owns", ITEM, "target_reference")
    assert p.evidence_present("Yo tengo", ITEM, "both")


def test_v2_rejects_weak_tags_and_more_than_five_tags() -> None:
    weak = rec(all_tags=[tag(strength="weak")])
    assert p.validate_record(weak, ITEM, SUBJECTS, p.PROTOCOL_VERSION).ok
    assert not p.validate_record(weak, ITEM, SUBJECTS, p.PROTOCOL_V2).ok
    many = {f"d{i}.s{i}" for i in range(6)}
    tags = [tag(s, text="I") for s in sorted(many)]
    verdict = p.validate_record(rec(all_tags=tags), ITEM, frozenset(many), p.PROTOCOL_V2)
    assert any("more than 5" in e for e in verdict.errors)


def test_human_gold_is_never_writable() -> None:
    assert "human_gold" in p.PROVENANCES
    assert "human_gold" not in p.WRITABLE_PROVENANCES


def _queue(tmp_path: Path) -> Any:
    db = q.connect(tmp_path / "q.sqlite3")
    q.enqueue(
        db,
        "t",
        [
            {
                "item_hash": "h1",
                "item_id": "P001",
                "dataset": "slam",
                "track": "en_es",
                "shard": "00",
            },
            {
                "item_hash": "h2",
                "item_id": "P002",
                "dataset": "slam",
                "track": "en_es",
                "shard": "00",
            },
        ],
    )
    return db


def _items() -> dict[str, dict[str, Any]]:
    return {"h1": ITEM, "h2": {**ITEM, "item_id": "P002"}}


def _ingest(db: Any, token: str, raw: str, provenance: str = "haiku_primary") -> dict[str, Any]:
    return q.ingest_shard_output(
        db,
        pass_id="t",
        shard="00",
        token=token,
        raw_text=raw,
        items=_items(),
        subject_ids=SUBJECTS,
        provenance=provenance,
        worker_model="claude-haiku-5-5",
        usage={"subagent_tokens": 10},
        taxonomy_version="tv",
    )


def test_queue_claim_ingest_retry_and_no_overwrite(tmp_path: Path) -> None:
    db = _queue(tmp_path)
    assert q.counts(db, "t")["pending"] == 2
    token, claimed = q.claim_shard(db, "t", "00")
    assert sorted(claimed) == ["h1", "h2"]
    assert q.claim_shard(db, "t", "00")[1] == []  # a second worker cannot claim the same items
    raw = (
        json.dumps(rec()) + "\n" + json.dumps(rec(item_id="P002", all_tags=[tag("bad.id")])) + "\n"
    )
    report = _ingest(db, token, raw)
    assert (report["valid"], report["invalid"], report["missing"]) == (1, 1, 0)
    c = q.counts(db, "t")
    assert c["completed"] == 1 and c["failed_retryable"] == 1
    # retry: only the failed item is claimable; the completed result is never touched
    token2, claimed2 = q.claim_shard(db, "t", "00")
    assert claimed2 == ["h2"]
    assert _ingest(db, token2, json.dumps(rec(item_id="P002")) + "\n")["valid"] == 1
    assert _ingest(db, token2, json.dumps(rec()) + "\n")["valid"] == 0  # stale token: not ours
    assert q.counts(db, "t")["completed"] == 2
    assert db.execute("SELECT COUNT(*) FROM results").fetchone()[0] == 2


def test_missing_items_become_retryable_then_permanent(tmp_path: Path) -> None:
    db = _queue(tmp_path)
    for _ in range(q.MAX_ATTEMPTS):
        token, _ = q.claim_shard(db, "t", "00")
        _ingest(db, token, "")
    assert q.counts(db, "t")["failed_permanent"] == 2


def test_release_claims_and_checkpoint(tmp_path: Path) -> None:
    db = _queue(tmp_path)
    token, _ = q.claim_shard(db, "t", "00")
    assert q.release_claims(db, "t", token) == 2
    assert q.counts(db, "t")["failed_retryable"] == 2
    cp = q.write_checkpoint(
        db, "t", tmp_path / "cp.json", model_configuration={"w": "haiku"}, taxonomy_version="tv"
    )
    for field in (
        "last_completed_batch",
        "pending_item_count",
        "completed_item_count",
        "ambiguous_item_count",
        "failed_item_count",
        "taxonomy_version",
        "annotation_protocol_version",
        "model_configuration",
        "usage_totals",
    ):
        assert field in cp
    assert json.loads((tmp_path / "cp.json").read_text(encoding="utf-8"))["pending_item_count"] == 2


def test_forbidden_provenance_refused(tmp_path: Path) -> None:
    db = _queue(tmp_path)
    token, _ = q.claim_shard(db, "t", "00")
    with pytest.raises(ValueError, match="may not be written"):
        _ingest(db, token, "", provenance="human_gold")


def test_export_propagates_to_hashes_with_tiers(tmp_path: Path) -> None:
    db = q.connect(tmp_path / "q.sqlite3")
    db.executescript(corpus.FULL_TABLES)
    with db:
        db.execute(
            "INSERT INTO content_keys VALUES ('k1','C000001','slam','en_es',0,'0000','{}', ?)",
            (json.dumps(["h1", "h2"]),),
        )
    for pass_id, tags in (
        ("a", ["determiners.articles", "tense_aspect.present_simple"]),
        ("b", ["determiners.articles"]),
    ):
        q.enqueue(
            db,
            pass_id,
            [
                {
                    "item_hash": "k1",
                    "item_id": "C000001",
                    "dataset": "slam",
                    "track": "en_es",
                    "shard": "0000",
                }
            ],
        )
        with db:
            db.execute(
                "INSERT INTO results VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                (
                    pass_id,
                    "k1",
                    "haiku_primary",
                    p.PROTOCOL_V2,
                    "tv",
                    p.SCHEMA_VERSION,
                    "classified",
                    json.dumps(tags),
                    "{}",
                    "x",
                    "m",
                    "now",
                ),
            )
    db.close()
    out = tmp_path / "labels.jsonl"
    summary = corpus.export_hash_labels(tmp_path / "q.sqlite3", ["a", "b"], out)
    rows = [json.loads(line) for line in out.read_text(encoding="utf-8").splitlines()]
    assert summary["hash_label_rows"] == 2 == len(rows)
    assert rows[0]["label_tier"] == "stable_multi_pass"
    assert rows[0]["stable_subject_ids"] == ["determiners.articles"]
    assert rows[0]["disputed_subject_ids"] == ["tense_aspect.present_simple"]
