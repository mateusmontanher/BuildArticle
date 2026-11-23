"""C0.6.3 presence-based labeling: taxonomy preservation, validator, queue replay, sampling, metrics,
offline reproduction, Jev plan (no calls) and the blind-review sheet."""

import csv
import json
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

from buildarticle.data.c06 import protocol as c06p
from buildarticle.data.c06 import queue as q
from buildarticle.data.c063 import compute, diagnostics, jevplan, operational, runs, sampling
from buildarticle.data.c063 import metrics_core as mc
from buildarticle.data.c063 import protocol as pr
from buildarticle.data.c063 import taxonomy as tx

SUBJECTS = frozenset(
    {"determiners.articles", "tense_aspect.present_simple", "verb_forms.person_number_agreement"}
)
ITEM = {
    "item_id": "P001",
    "source_language": "es",
    "target_language": "en",
    "exercise_type": "reverse_tap",
    "learner_activity": "tiles",
    "prompt": "Mi madre duerme.",
    "target_reference": {"form": "ordered_words_joined", "text": "My mother sleeps"},
}
PKG = Path(tx.__file__).resolve().parent
OLD_TAXONOMY_LF_SHA = "cb2e4be71f8533bccbdc588f04180dcdbe0cb868852fd21543739ead0dd434bd"


def tag(
    subject: str = "tense_aspect.present_simple", text: str = "sleeps", **over: Any
) -> dict[str, Any]:
    base = {
        "subject_id": subject,
        "evidence_role": "target_reference",
        "evidence_text": text,
        "presence_justification": "Present-tense lexical verb.",
        "context_text": None,
    }
    return {**base, **over}


def rec(**over: Any) -> dict[str, Any]:
    base: dict[str, Any] = {
        "item_id": "P001",
        "classification_status": "classified",
        "all_tags": [tag()],
        "candidate_subject_ids": [],
        "uncertainties": [],
        "protocol_version": pr.PROTOCOL_VERSION,
        "taxonomy_version": tx.PRESENCE_VERSION,
        "notes": None,
    }
    return {**base, **over}


def validate(r: Any) -> c06p.Validated:
    return pr.validate_record(r, ITEM, SUBJECTS, tx.PRESENCE_VERSION)


# ------------------------------------------------------------------------------------- taxonomy


def test_taxonomy_keeps_the_38_ids_hierarchy_and_languages() -> None:
    from buildarticle.data.c052.taxonomy import Taxonomy

    old = Taxonomy.read(tx.OLD_PATH)
    new = tx.build()
    assert len(old.subdomains) == 38 and len(old.domains) == 11
    assert tx.subject_ids(new) == frozenset(old.subject_ids)
    assert [d["domain_id"] for d in new["domains"]] == [d.domain_id for d in old.domains]
    for d_old, d_new in zip(old.domains, new["domains"], strict=True):
        assert [s.subject_id for s in d_old.subdomains] == [
            s["subject_id"] for s in d_new["subdomains"]
        ]
        for s_old, s_new in zip(d_old.subdomains, d_new["subdomains"], strict=True):
            assert s_old.applicable_languages == s_new["applicable_languages"]
            assert (
                s_old.definition == s_new["old_definition"]
            )  # old text preserved verbatim in the ledger


def test_old_taxonomy_file_is_immutable() -> None:
    # LF-normalised so the pin holds on any checkout (the working copy on Windows may have CRLF)
    assert tx.normalized_sha256(tx.OLD_PATH) == OLD_TAXONOMY_LF_SHA


def test_frozen_presence_taxonomy_matches_regeneration() -> None:
    frozen = json.loads(tx.PRESENCE_PATH.read_text(encoding="utf-8"))
    fresh = tx.build()
    # derived_from_sha256 records the raw working-copy hash of the old file (CRLF on the freezing machine)
    frozen.pop("derived_from_sha256")
    fresh.pop("derived_from_sha256")
    assert frozen == fresh


def test_every_subject_has_a_complete_ledger_row_and_a_valid_status() -> None:
    required = {
        "old_definition",
        "presence_definition",
        "applicable_languages",
        "positive_evidence_rule",
        "negative_evidence_rule",
        "source_prompt_role",
        "target_reference_role",
        "positive_examples",
        "negative_examples",
        "change_rationale",
        "representability_status",
    }
    tax = tx.load()
    for d in tax["domains"]:
        for s in d["subdomains"]:
            assert required <= set(s)
            assert all(s[k] for k in required), s["subject_id"]
            assert s["representability_status"] in {
                "operational",
                "operational_with_caveat",
                "requires_definition_decision",
            }
            if s["representability_status"] == "requires_definition_decision":
                assert s["decision_note"]
    assert tx.status_counts(tax)["requires_definition_decision"] == 6


def test_presence_view_has_no_learning_hurdle_wording() -> None:
    view = tx.render_presence(tx.load()).lower()
    for phrase in (
        "learning hurdle",
        "independent hurdle",
        "learner must",
        "a learner who",
        "learning target",
        "teacher",
    ):
        assert phrase not in view, phrase


def test_old_worker_view_equals_frozen_c06_view() -> None:
    frozen = Path("data/processed/m1_1_c06/taxonomy-worker-view.md")
    if not frozen.exists():
        pytest.skip("processed data not present")
    assert tx.render_old().strip() == frozen.read_text(encoding="utf-8").strip()


def test_presence_instructions_are_short_and_drop_the_old_rules() -> None:
    text = pr.INSTRUCTIONS_PRESENCE.read_text(encoding="utf-8")
    assert (
        "Identify the taxonomy contents present in this exercise, considering its target reference. Return all applicable contents. If none apply, return `none`."
        in text
    )
    low = text.lower()
    for old in (
        "required-choice",
        "learning hurdle",
        "never more than 5",
        "strong",
        "moderate",
        "teacher",
    ):
        assert old not in low, old
    assert "no primary subject" in low  # the only mention of 'primary' is the prohibition itself
    assert (
        pr.INSTRUCTIONS_OLD.read_bytes()
        == Path("configs/c06/worker-instructions-v2.md").read_bytes()
    )


# --------------------------------------------------------------------------------------- validator


def test_valid_classified_and_none_records() -> None:
    assert validate(rec()).ok
    assert validate(rec(classification_status="none", all_tags=[])).ok
    assert validate(rec(classification_status="insufficient_source_evidence", all_tags=[])).ok
    assert validate(
        rec(
            classification_status="ambiguous_requires_review",
            all_tags=[],
            uncertainties=["homograph"],
            candidate_subject_ids=["tense_aspect.present_simple"],
        )
    ).ok


def test_evidence_must_come_from_the_target_reference_only() -> None:
    assert not validate(rec(all_tags=[tag(text="Mi madre")])).ok  # prompt-only substring
    assert not validate(rec(all_tags=[tag(evidence_role="source_prompt", text="duerme")])).ok
    assert not validate(rec(all_tags=[tag(evidence_role="both")])).ok
    assert not validate(rec(all_tags=[tag(text="invented")])).ok
    assert validate(rec(all_tags=[tag(text="MY  mother")])).ok  # case/space-insensitive verbatim


def test_context_text_is_optional_but_must_be_a_prompt_substring() -> None:
    assert validate(rec(all_tags=[tag(context_text="Mi madre duerme")])).ok
    assert not validate(rec(all_tags=[tag(context_text="not in prompt")])).ok


def test_status_coherence_and_unknown_fields() -> None:
    assert not validate(rec(classification_status="classified", all_tags=[])).ok
    assert not validate(rec(classification_status="none", all_tags=[tag()])).ok
    assert not validate(rec(classification_status="ambiguous_requires_review", all_tags=[])).ok
    assert not validate(
        rec(classification_status="out_of_taxonomy", all_tags=[])
    ).ok  # old status is gone
    assert not validate(rec(extra="x")).ok
    assert not validate(rec(all_tags=[tag(subject="nope.nope")])).ok
    assert not validate(rec(all_tags=[tag(), tag()])).ok
    assert not validate("not a dict").ok


def test_versions_must_match_and_there_is_no_max_tag_limit() -> None:
    assert not validate(rec(taxonomy_version=tx.OLD_VERSION)).ok
    assert not validate(rec(protocol_version=pr.OLD_PROTOCOL_VERSION)).ok
    many = frozenset(f"d{i}.s{i}" for i in range(38))
    big = rec(all_tags=[tag(subject=f"d{i}.s{i}", text="sleeps") for i in range(38)])
    assert pr.validate_record(big, ITEM, many, tx.PRESENCE_VERSION).ok  # 38 > the old maximum of 5


def test_arm_a_still_uses_the_frozen_v2_validator_with_max_five() -> None:
    v = pr.validator_for_arm("A", SUBJECTS)
    old_tag = {
        "subject_id": "tense_aspect.present_simple",
        "evidence_role": "target_reference",
        "evidence_text": "sleeps",
        "pedagogical_justification": "Learner must pick the verb form.",
        "evidence_strength": "strong",
    }
    ok = {
        "item_id": "P001",
        "classification_status": "classified",
        "all_tags": [old_tag],
        "candidate_subject_ids": [],
        "uncertainties": [],
        "out_of_taxonomy_candidate": None,
        "notes": None,
    }
    assert v(ok, ITEM).ok
    assert not v(rec(), ITEM).ok  # a presence-schema record is not a valid v2 record


# ------------------------------------------------------------------------------------------- queue


def test_ingest_with_custom_validator_and_replay_never_duplicates(tmp_path: Path) -> None:
    db = q.connect(tmp_path / "q.sqlite3")
    q.enqueue(
        db,
        "p1",
        [{"item_hash": "h1", "item_id": "P001", "dataset": "slam", "track": "es-en", "shard": "s"}],
    )
    token, hashes = q.claim_shard(db, "p1", "s")
    assert hashes == ["h1"]
    kwargs: dict[str, Any] = dict(
        pass_id="p1",
        shard="s",
        token=token,
        raw_text=json.dumps(rec()) + "\n",
        items={"h1": ITEM},
        subject_ids=SUBJECTS,
        provenance="haiku_primary",
        worker_model="m",
        usage={},
        taxonomy_version=tx.PRESENCE_VERSION,
        protocol_version=pr.PROTOCOL_VERSION,
        validator=pr.validator_for_arm("C", SUBJECTS),
    )
    first = q.ingest_shard_output(db, **kwargs)
    again = q.ingest_shard_output(db, **kwargs)
    assert first["valid"] == 1 and again["valid"] == 0 and again["invalid"] == 0
    assert db.execute("SELECT COUNT(*) FROM results").fetchone()[0] == 1
    # a second claim hands out nothing: no duplicate inference on resume
    assert q.claim_shard(db, "p1", "s")[1] == []


def test_invalid_record_becomes_retryable_then_permanent(tmp_path: Path) -> None:
    db = q.connect(tmp_path / "q.sqlite3")
    q.enqueue(
        db,
        "p1",
        [{"item_hash": "h1", "item_id": "P001", "dataset": "slam", "track": "t", "shard": "s"}],
    )
    validator = pr.validator_for_arm("C", SUBJECTS)
    bad = json.dumps(rec(all_tags=[tag(text="invented")])) + "\n"
    for expected in ("failed_retryable", "failed_permanent"):
        token, _ = q.claim_shard(db, "p1", "s")
        q.ingest_shard_output(
            db,
            pass_id="p1",
            shard="s",
            token=token,
            raw_text=bad,
            items={"h1": ITEM},
            subject_ids=SUBJECTS,
            provenance="haiku_primary",
            worker_model="m",
            usage={},
            taxonomy_version=tx.PRESENCE_VERSION,
            protocol_version=pr.PROTOCOL_VERSION,
            validator=validator,
        )
        assert db.execute("SELECT state FROM queue").fetchone()[0] == expected
    assert db.execute("SELECT COUNT(*) FROM results").fetchone()[0] == 0


def test_human_gold_provenance_is_still_refused(tmp_path: Path) -> None:
    db = q.connect(tmp_path / "q.sqlite3")
    with pytest.raises(ValueError):
        q.ingest_shard_output(
            db,
            pass_id="p",
            shard="s",
            token="t",
            raw_text="",
            items={},
            subject_ids=SUBJECTS,
            provenance="human_gold",
            worker_model="m",
            usage={},
            taxonomy_version="v",
        )


# ----------------------------------------------------------------------------------------- sampling


def _universe() -> list[dict[str, Any]]:
    out = []
    n = 0
    for direction in sampling.DIRECTIONS:
        for k in range(120):
            n += 1
            item = {
                "source_language": direction[0],
                "target_language": direction[1],
                "exercise_type": "reverse_tap" if k % 2 else "reverse_translate",
                "prompt": "what?" if k % 7 == 0 else f"p{k}",
                "target_reference": {"form": "f", "text": " ".join(["w"] * (1 + k % 9))},
            }
            out.append(
                {
                    "content_key": f"key{n:04d}",
                    "item_id": f"C{n:06d}",
                    "dataset": "staple" if direction == ("en", "pt") else "slam",
                    "track": "t",
                    "position": n,
                    "c06_shard": "0000",
                    "item": item,
                    "hashes": [f"hash{n:04d}"],
                }
            )
    return out


def test_new_sample_is_deterministic_stratified_and_excludes_history() -> None:
    uni = _universe()
    used = {"hash0001", "hash0002", "hash0200"}
    a, summ = sampling.select_new(uni, used, {"key0003"})
    b, _ = sampling.select_new(uni, used, {"key0003"})
    assert [u["content_key"] for u in a] == [u["content_key"] for u in b]
    assert len(a) == 80 and len({u["content_key"] for u in a}) == 80
    assert {sampling.dir_label(sampling.direction_of(u["item"])) for u in a} == {
        "en>es",
        "es>en",
        "en>fr",
        "en>pt",
    }
    for d in ("en>es", "es>en", "en>fr", "en>pt"):
        assert sum(sampling.dir_label(sampling.direction_of(u["item"])) == d for u in a) == 20
    assert not {u["content_key"] for u in a} & {"key0001", "key0002", "key0200", "key0003"}
    assert summ["eligible_keys"] == len(uni) - 4
    assert len({u["length_tertile"] for u in a}) == 3  # all three length tertiles present
    sampling.assign_shards(a, 40, "s2")
    assert {u["shard"] for u in a} == {"s2-00", "s2-01"}


def test_anchor_rule_picks_two_stable_two_unstable_one_not_classified_per_direction() -> None:
    uni = _universe()
    stab: dict[str, dict[str, Any]] = {}
    for u in uni:
        r = int(u["content_key"][3:]) % 3
        stab[u["content_key"]] = {
            "stability_class": (
                "stable_exact",
                "unstable_classified",
                "not_classified_in_both_passes",
            )[r]
        }
    anchors = sampling.select_anchors(uni, stab)
    assert len(anchors) == 20
    for d in ("en>es", "es>en", "en>fr", "en>pt"):
        classes = sorted(
            a["stability"]["stability_class"]
            for a in anchors
            if sampling.dir_label(sampling.direction_of(a["item"])) == d
        )
        assert classes == [
            "not_classified_in_both_passes",
            "stable_exact",
            "stable_exact",
            "unstable_classified",
            "unstable_classified",
        ]


# ------------------------------------------------------------------------------------------ metrics


def _r(item: str, status: str, subjects: list[str], **extra: Any) -> dict[str, Any]:
    return {
        "item_id": item,
        "classification_status": status,
        "all_tags": [
            {"subject_id": s, "evidence_role": "target_reference", "evidence_text": "x"}
            for s in subjects
        ],
        **extra,
    }


def test_jaccard_exact_agreement_and_exclusive_counts() -> None:
    assert mc.jaccard(frozenset(), frozenset()) == 1.0
    assert mc.jaccard(frozenset("ab"), frozenset("bc")) == pytest.approx(1 / 3)
    p1 = {"i1": _r("i1", "classified", ["a", "b"]), "i2": _r("i2", "none", [])}
    p2 = {"i1": _r("i1", "classified", ["b", "c"]), "i2": _r("i2", "none", [])}
    s = mc.arm_stats(["i1", "i2"], p1, p2)
    assert s["exact_tagset_agreement"] == 0.5 and s["shared_tag_assignments"] == 1
    assert (s["only_pass1"], s["only_pass2"]) == (1, 1)
    assert s["jaccard_mean"] == pytest.approx((1 / 3 + 1) / 2) and s["n_both_empty"] == 1


def test_mcnemar_bootstrap_and_paired_summary_are_deterministic() -> None:
    assert mc.mcnemar_exact(0, 0) == 1.0
    assert mc.mcnemar_exact(7, 27) == pytest.approx(0.000821, abs=1e-5)
    d = [1.0, 0.0, 1.0, 1.0, 0.0, 1.0]
    assert mc.bootstrap_ci(d) == mc.bootstrap_ci(d)
    rows = [
        {
            "item_id": "a",
            "A_exact": 0,
            "C_exact": 1,
            "A_jaccard": 0.5,
            "C_jaccard": 1.0,
            "A_n_tags_mean": 1.0,
            "C_n_tags_mean": 3.0,
        }
    ]
    out = mc.paired_summary(rows, "A", "C")
    assert out["exact_diff_y_minus_x"] == 1.0 and out["mean_tags_diff_y_minus_x"] == 2.0


def test_restricted_stats_projects_both_passes_on_the_same_subjects() -> None:
    p1 = {"i": _r("i", "classified", ["a", "b"])}
    p2 = {"i": _r("i", "classified", ["a", "c"])}
    assert mc.restricted_stats(["i"], p1, p2, frozenset({"a"}))["exact_tagset_agreement"] == 1.0
    assert (
        mc.restricted_stats(["i"], p1, p2, frozenset({"b", "c"}))["exact_tagset_agreement"] == 0.0
    )


def _write_bundle(root: Path) -> None:
    (root / "samples").mkdir(parents=True)
    (root / "outputs").mkdir()
    (root / "protocols").mkdir()
    (root / "protocols/taxonomy_presence.json").write_text(
        json.dumps(
            {
                "domains": [
                    {
                        "subdomains": [
                            {"subject_id": "a.x", "representability_status": "operational"},
                            {
                                "subject_id": "b.y",
                                "representability_status": "requires_definition_decision",
                            },
                        ]
                    }
                ]
            }
        ),
        encoding="utf-8",
    )
    for name, n, stage in (
        ("historical_20_manifest.csv", 4, "s1"),
        ("new_80_manifest.csv", 6, "s2"),
    ):
        with (root / "samples" / name).open("w", encoding="utf-8", newline="") as fh:
            w = csv.writer(fh)
            w.writerow(
                [
                    "item_id",
                    "content_key",
                    "direction",
                    "dataset",
                    "n_target_tokens",
                    "exercise_type",
                    "cue_class",
                    "prompt",
                    "target_reference",
                ]
            )
            for i in range(n):
                w.writerow(
                    [
                        f"{stage}i{i}",
                        f"k{stage}{i}",
                        "en>es" if i % 2 else "es>en",
                        "slam",
                        3 + i,
                        "reverse_tap",
                        "other",
                        "p",
                        "t",
                    ]
                )
    for (stage, arm), files in compute.OUTPUT_FILES.items():
        n_ids = 4 if stage == "s1" else 6
        ids = [f"{stage}i{i}" for i in range(n_ids)]
        for k, f in enumerate(files):
            lines = []
            for item_id in ids:
                subs = ["a.x"] if arm == "C" or k == 0 else ["a.x", "b.y"]
                lines.append(
                    json.dumps(
                        {
                            **_r(item_id, "classified", subs),
                            "pass": 1 if (len(files) == 1 or k == 0) else 2,
                        }
                    )
                )
            if len(files) == 1:  # stage-1 arm A cache holds both passes in one file
                lines += [
                    json.dumps({**_r(i, "classified", ["a.x", "b.y"]), "pass": 2}) for i in ids
                ]
            (root / "outputs" / f).write_text("\n".join(lines) + "\n", encoding="utf-8")


def test_compute_all_is_deterministic_and_reads_only_the_bundle(tmp_path: Path) -> None:
    _write_bundle(tmp_path / "b")
    m1 = compute.compute_all(tmp_path / "b", tmp_path / "o1")
    compute.compute_all(tmp_path / "b", tmp_path / "o2")
    for rel in (
        "analysis/metrics.json",
        "comparisons/stage2_paired_item_results.csv",
        "comparisons/per_subject_stability.csv",
    ):
        assert (tmp_path / "o1" / rel).read_bytes() == (tmp_path / "o2" / rel).read_bytes()
    assert m1["stage2"]["C"]["overall"]["exact_tagset_agreement"] == 1.0
    assert m1["stage2"]["A"]["overall"]["exact_tagset_agreement"] == 0.0
    assert m1["sensitivity"]["flagged_subjects"] == ["b.y"]
    assert (
        m1["sensitivity"]["s2"]["excluding_6_requires_definition_decision"]["A"][
            "exact_tagset_agreement"
        ]
        == 1.0
    )


def test_offline_reproduction_blocks_the_network() -> None:
    code = (
        f"import sys; sys.path.insert(0, r'{PKG}'); import reproduce_offline as r\n"
        "r._block_network(); import socket\n"
        "try:\n    socket.create_connection(('127.0.0.1', 9))\n"
        "except RuntimeError:\n    print('blocked')\n"
    )
    out = subprocess.run(
        [sys.executable, "-I", "-c", code], capture_output=True, text=True, check=True
    )
    assert out.stdout.strip() == "blocked"
    src = (
        (PKG / "reproduce_offline.py").read_text(encoding="utf-8")
        + (PKG / "compute.py").read_text(encoding="utf-8")
        + (PKG / "metrics_core.py").read_text(encoding="utf-8")
    )
    for lib in ("requests", "httpx", "urllib", "aiohttp", "http.client"):
        assert f"import {lib}" not in src and f"from {lib}" not in src


# ----------------------------------------------------------------------------- Jev plan, review, ops


def test_jev_plan_is_unauthorized_deterministic_and_never_calls_the_api() -> None:
    src = (PKG / "jevplan.py").read_text(encoding="utf-8")
    for lib in ("requests", "httpx", "urllib", "socket", "typesafe"):
        assert f"import {lib}" not in src
    tax = tx.load()
    wi = {
        "source_language": "en",
        "target_language": "fr",
        "prompt": "Hello",
        "target_reference": {"text": "Bonjour"},
    }
    body = jevplan.request_for(wi, tax)
    assert body == jevplan.request_for(wi, tax)
    req = json.loads(body)
    assert set(req) == {"model", "state", "questions"}
    assert "learner_activity" not in req["state"]["task"]
    assert "formal_informal_address" in json.dumps(req["questions"])  # fr has it
    en = json.loads(jevplan.request_for({**wi, "target_language": "en"}, tax))["questions"]
    assert "presence__pronouns.formal_informal_address" not in en and len(en) < len(
        req["questions"]
    )


def test_blind_review_sheet_has_blank_human_fields_and_no_predictions(tmp_path: Path) -> None:
    sample = {
        "new": [
            {
                "content_key": f"k{i}",
                "item_id": f"C{i}",
                "direction": d,
                "worker_input": {"prompt": f"p{i}", "target_reference": {"text": f"t{i}"}},
            }
            for i, d in enumerate(["en>es", "es>en", "en>fr", "en>pt"] * 12)
        ]
    }
    n = diagnostics.blind_review(sample, tmp_path, per_direction=10)
    assert n == 40
    rows = list(csv.DictReader((tmp_path / "blind_human_review.csv").open(encoding="utf-8")))
    assert len(rows) == 40
    assert all(
        not r["human_subjects_present"] and not r["human_none"] and not r["human_notes"]
        for r in rows
    )
    assert not any("tag" in k or "subject_id" in k or "arm" in k for k in rows[0])
    key = list(csv.DictReader((tmp_path / "blind_sample_key.csv").open(encoding="utf-8")))
    assert {k["review_id"] for k in key} == {r["review_id"] for r in rows}


def test_operational_aliases_hide_raw_ids_and_are_stable() -> None:
    a = operational.alias("S", "slam.es_en.u.--wRkBMl", 8)
    assert a == operational.alias("S", "slam.es_en.u.--wRkBMl", 8) and "wRkBMl" not in a
    assert operational.alias("E", "x") != operational.alias("S", "x")


def test_plan_is_frozen_before_inference_when_processed_data_exists() -> None:
    path = runs.OUT / "run-plan.json"
    if not path.exists():
        pytest.skip("processed data not present")
    plan = json.loads(path.read_text(encoding="utf-8"))
    assert plan["taxonomy_presence_sha256"] == tx.file_sha256(
        tx.PRESENCE_PATH
    )  # raw hash recorded at freeze
    assert plan["instructions_presence_sha256"] == runs.lf_sha256(pr.INSTRUCTIONS_PRESENCE)
    by_shard: dict[tuple[str, str], set[str]] = {}
    for r in plan["runs"]:
        d = runs.OUT / "runs" / r["run_id"]
        assert runs.lf_sha256(d / "input.jsonl") == r["input_sha256"]
        assert runs.lf_sha256(d / "instructions.md") == r["instructions_sha256"]
        assert runs.lf_sha256(d / "taxonomy.md") == r["taxonomy_view_sha256"]
        by_shard.setdefault((r["stage"], r["shard"]), set()).add(r["input_sha256"])
    # same shard => byte-identical worker input in every arm and pass
    assert all(len(v) == 1 for v in by_shard.values())
