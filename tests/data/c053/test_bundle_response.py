"""Comparison arithmetic (synthetic V4), label conventions, bundle validator and CLI guard."""

import json
import zipfile
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from buildarticle.data.c053 import bundle as bd
from buildarticle.data.c053 import commands as cm
from buildarticle.data.c053 import export as xp
from buildarticle.data.c053 import response as rs
from buildarticle.data.identity.canonicalization import canonical_json, sha256
from tests.data.c052.builders import taxonomy

TAX = taxonomy()

# ------------------------------------------------------------------------------- conventions


def test_ui_and_p_label_conventions_are_converted_explicitly() -> None:
    assert rs.y_error_from_ui_correct(1) == 0 and rs.y_error_from_ui_correct(0) == 1
    assert rs.ui_correct_from_y_error(1) == 0 and rs.ui_correct_from_y_error(0) == 1
    for bad in (2, -1):
        with pytest.raises(ValueError):
            rs.y_error_from_ui_correct(bad)
    hit = rs.check_response("  Dois  Cartões ", ["dois cartões", "2 cartões"])
    assert hit["match_status"] == "accepted" and hit["ui_correct"] == 1 and hit["y_error"] == 0
    miss = rs.check_response("três cartões", ["dois cartões"])
    assert miss["match_status"] == "not_in_known_set" and miss["ui_correct"] == 0
    assert miss["y_error"] == 1 and "not an objectively incorrect" in str(miss["note"])


# ------------------------------------------------------------------------------- comparison


def decision(status: str, tags: tuple[str, ...] = (), noul: float = 0.5) -> dict[str, Any]:
    domains = sorted({t.split(".")[0] for t in tags})
    return {
        "status": status,
        "reason": None if status == "classified" else "domain_uncertain",
        "subdomain_tags": list(tags),
        "domain_tags": domains,
        "trace": {"domain_noul": {"tense_aspect": noul}, "sub_noul": {"x.y": noul}},
    }


def entry(i: int, v3: dict[str, Any], v4: dict[str, Any] | None, **row: Any) -> dict[str, Any]:
    r = {
        "canonical_item_hash": f"{i:064x}",
        "item_alias": f"slam-{i:03d}",
        "dataset": "SLAM",
        "track": "en_es",
        "language_direction": "es>en",
        "exercise_type": "reverse_tap",
        "prompt": f"p{i}",
        "reference_shown_to_jev": f"r{i}",
        "in_paired_sample": True,
        "sample_weight": 2.0,
        **xp.compare(v3, v4),
        **row,
    }
    return {"row": r, "v3": v3, "v4": v4, "dataset": "slam"}


def test_compare_categories_and_pending_semantics() -> None:
    c, a = (
        decision("classified", ("tense_aspect.past_simple",)),
        decision("ambiguous_requires_review"),
    )
    assert xp.compare(c, None)["domain_agreement"] == "pending"
    assert xp.compare(None, c)["classification_changed"] == "pending"
    same = xp.compare(c, c)
    assert same["classification_changed"] == "false" and same["domain_agreement"] == "exact"
    lost = xp.compare(c, a)
    assert lost["abstention_transition"] == "classified->abstained_ambiguous"
    assert lost["domain_agreement"] == "classification_to_abstention"
    gained = xp.compare(a, c)
    assert gained["subdomain_agreement"] == "abstention_to_classification"
    other = decision("classified", ("negation.simple_negation",))
    assert xp.compare(c, other)["domain_agreement"] == "disjoint"
    partial = decision("classified", ("tense_aspect.past_simple", "tense_aspect.present_simple"))
    assert xp.compare(c, partial)["subdomain_agreement"] == "partial"
    assert xp.compare(a, a)["domain_agreement"] == "both_without_tags"


def test_paired_metrics_pending_without_v4_and_real_with_v4() -> None:
    cls = decision("classified", ("tense_aspect.past_simple",), 0.9)
    amb = decision("ambiguous_requires_review", (), 0.66)
    detail = {
        "a": entry(1, amb, None),
        "b": entry(2, cls, None),
    }
    pending = xp.paired_metrics(detail, {}, executed=False)
    assert pending["status"] == "PENDING" and pending["paired_items_with_v4"] == 0
    assert pending["v3_reference_on_planned_items"] == {
        "classified": 1,
        "ambiguous": 1,
        "out_of_taxonomy": 0,
    }
    assert "coverage_v4_pct" not in pending  # nothing is simulated
    done = {
        "a": entry(1, amb, cls),
        "b": entry(2, cls, amb),
        "c": entry(3, amb, cls),
        "d": entry(4, cls, cls),
    }
    out = xp.paired_metrics(done, {}, executed=True)
    assert out["paired_items_with_v4"] == 4
    assert out["coverage_v3_pct"] == 50.0 and out["coverage_v4_pct"] == 75.0
    assert out["coverage_v3_weighted_to_population_pct"] == 50.0
    assert out["discordant_pairs"]["v4_gains_classification"] == 2
    assert out["discordant_pairs"]["v4_loses_classification"] == 1
    assert out["possible_regression_count"] == 1  # classified by V3 and not by V4
    assert out["status_transitions"]["classified->ambiguous_requires_review"] == 1
    # 0.66 lies within 0.05 of 0.70: two V3 ambiguous items and one V4 ambiguous item, 2 scores each
    assert out["scores_near_thresholds"]["v3_within_0.05_of_0.70"] == 4
    assert out["scores_near_thresholds"]["v4_within_0.05_of_0.70"] == 2
    assert "do not measure pedagogical accuracy" in out["interpretation_limit"]
    assert xp.sign_test_p(2, 1) == 1.0 and xp.sign_test_p(0, 0) is None


# ---------------------------------------------------------------------------------- validator


def analysis_record(alias: str, role: str, text: str, construction: str) -> dict[str, Any]:
    body: dict[str, Any] = {
        "text_role": role,
        "language": "es",
        "raw_text": text,
        "normalized_text": text,
        "text_construction": construction,
        "tokens": [{"start": 0, "end": len(text), "text": text}],
        "analysis_status": "partial_short_text",
        "pipeline": {"name": "es_core_news_sm", "version": "3.8.0"},
    }
    return {"item_alias": alias, **body, "analysis_sha256": sha256(canonical_json(body))}


def mini_files() -> dict[str, bytes]:
    cols = {
        "v3_status": "classified",
        "v3_domains": "[]",
        "v3_subdomains": "[]",
        "v3_all_tags": "[]",
        "spacy_analysis_status": "{}",
        "spacy_source_signals": "{}",
        "spacy_target_signals": "{}",
        "spacy_pipeline_versions": "{}",
        "v4_status": "pending_paid_execution",
        "v4_domains": "",
        "v4_subdomains": "",
        "v4_all_tags": "",
        "v4_scores": "",
        "classification_changed": "pending",
        "domain_agreement": "pending",
        "subdomain_agreement": "pending",
        "abstention_transition": "pending",
        "review_status": "pending_human_review",
        "exercise_type": "translation",
        "source_language": "en",
        "target_language": "pt",
    }
    master = [
        {
            "item_alias": "slam-001",
            "canonical_item_hash": "1" * 64,
            "dataset": "SLAM",
            "track": "en_es",
            "blind_review_id": "rv-001",
            **cols,
        },
        {
            "item_alias": "staple-001",
            "canonical_item_hash": "2" * 64,
            "dataset": "STAPLE",
            "track": "en_pt",
            "blind_review_id": "rv-002",
            **cols,
        },
    ]
    blind = [
        {
            "blind_review_id": f"rv-00{i}",
            "source_language": "en",
            "target_language": "pt",
            "learner_activity": "translate",
            "prompt": "hello",
            "target_reference": "olá",
            "accepted_translation_count": "",
            "human_domain_ids": "",
            "human_subdomain_ids": "",
            "human_out_of_taxonomy_yes_no": "",
            "human_uncertainty_or_abstention": "",
            "reviewer_comments": "",
        }
        for i in (1, 2)
    ]
    analysis = [
        analysis_record("slam-001", "source_prompt", "hola", "prompt_as_stored"),
        analysis_record(
            "slam-001",
            "target_reference",
            "hello",
            "ordered_reference_words_joined_by_single_space",
        ),
        analysis_record("staple-001", "source_prompt", "hello", "prompt_as_stored"),
        analysis_record("staple-001", "target_reference", "olá", "designated_accepted_translation"),
    ]
    v3 = {"questions": {"a": 1}, "state": {"prompt": "x"}}
    example = {
        "v3_state": v3["state"],
        "v4_state": {"prompt": "x", "linguistic_analysis": {}},
        "questions_identical_to_v3": True,
    }
    spacy_manifest = {
        "languages": {
            lang: {
                "available": True,
                "has_trained_dependency_parser": True,
                "components_loaded": ["parser"],
            }
            for lang in ("en", "es", "fr", "pt")
        }
    }
    metrics = {"execution_status": "PENDING", "paired_v3_v4": {"status": "PENDING"}}
    manifest: dict[str, Any] = {
        "counts": {"items": 2, "slam_events": 1},
        "thresholds": {
            "positive": 0.7,
            "negative": 0.3,
            "choice_candidate": 0.15,
            "max_candidates": 3,
        },
        "annotation_protocol_v4": "c0.5.3-jev-hier-spacy-state-v4",
        "model": "jev-1.14.0",
    }
    files: dict[str, bytes] = {
        "README_FIRST.md": b"# read first\n",
        "master_item_comparison.csv": bd.csv_bytes(master),
        "slam_events.csv": bd.csv_bytes(
            [{"student_alias": "c052-en_es-01", "item_alias": "slam-001"}]
        ),
        "staple_items.csv": bd.csv_bytes(
            [{"item_alias": "staple-001", "other_accepted_translations_analysed": "False"}]
        ),
        "blind_human_review.csv": bd.csv_bytes(blind),
        "taxonomy_hierarchy.json": bd.json_bytes({"taxonomy_version": TAX.taxonomy_version}),
        "spacy_model_manifest.json": bd.json_bytes(spacy_manifest),
        "spacy_analysis_items.jsonl": bd.jsonl_bytes(analysis),
        "state_payload_examples.jsonl": bd.jsonl_bytes([example]),
        "discovery_candidates.csv": b"pool,item_alias\n",
        "metrics.json": bd.json_bytes(metrics),
        "jev_request_response_sanitized.jsonl": b"",
        "budget_report.md": b"Status: NOT_AUTHORIZED\n",
        "report.md": b"# report\n",
    }
    manifest["files_sha256"] = bd.manifest_hashes({**files, "experiment_manifest.json": b""})
    files["experiment_manifest.json"] = bd.json_bytes(manifest)
    return files


def build(tmp_path: Path, files: dict[str, bytes], name: str = "b.zip") -> Path:
    target = tmp_path / name
    bd.assemble(files, target)
    return target


def rehash(files: dict[str, bytes]) -> dict[str, bytes]:
    manifest = json.loads(files["experiment_manifest.json"])
    manifest["files_sha256"] = bd.manifest_hashes({**files, "experiment_manifest.json": b""})
    return {**files, "experiment_manifest.json": bd.json_bytes(manifest)}


def test_minimal_pending_bundle_validates(tmp_path: Path) -> None:
    verdict = bd.validate(build(tmp_path, mini_files()), [], TAX)
    assert verdict["ok"], verdict["problems"]
    assert verdict["checks"]["files"] == 15 and verdict["checks"]["live_records"] == 0


@pytest.mark.parametrize(
    ("edit", "expected"),
    [
        ("blind_label", "non-empty human fields"),
        ("blind_taxonomy", "taxonomy ids"),
        ("blind_spacy", "model-output vocabulary"),
        ("v4_result_without_run", "contains V4 results"),
        ("live_record", "live Jev records"),
        ("secret", "secret value"),
        ("tampered", "hash mismatch"),
        ("analysis_hash", "analysis hash mismatch"),
        ("offsets", "offsets"),
        ("staple_all_translations", "accepted translation beyond"),
        ("threshold", "thresholds differ"),
        ("not_authorized_missing", "authorization status"),
        ("leaky_example", "outcome/identity"),
    ],
)
def test_validator_rejects_unsafe_or_dishonest_bundles(
    tmp_path: Path, edit: str, expected: str
) -> None:
    files = mini_files()
    rows = bd.read_csv_text(files["blind_human_review.csv"])
    master = bd.read_csv_text(files["master_item_comparison.csv"])
    secrets: list[str] = []
    if edit == "blind_label":
        rows[0]["human_domain_ids"] = "negation"
        files["blind_human_review.csv"] = bd.csv_bytes(rows)
    elif edit == "blind_taxonomy":
        rows[0]["prompt"] = TAX.subject_ids.copy().pop()
        files["blind_human_review.csv"] = bd.csv_bytes(rows)
    elif edit == "blind_spacy":
        rows[0]["reviewer_comments"] = ""
        rows[0]["prompt"] = "Tense=Past hello"
        files["blind_human_review.csv"] = bd.csv_bytes(rows)
    elif edit == "v4_result_without_run":
        master[0]["v4_status"] = "classified"
        master[0]["v4_all_tags"] = '["negation.simple_negation"]'
        files["master_item_comparison.csv"] = bd.csv_bytes(master)
    elif edit == "live_record":
        files["jev_request_response_sanitized.jsonl"] = bd.jsonl_bytes(
            [{"record_type": "live_request_response"}]
        )
    elif edit == "secret":
        files["report.md"] = b"key = hunter2hunter2\n"
        secrets = ["hunter2hunter2"]
    elif edit == "analysis_hash":
        recs = [json.loads(x) for x in files["spacy_analysis_items.jsonl"].decode().splitlines()]
        recs[0]["language"] = "fr"
        files["spacy_analysis_items.jsonl"] = bd.jsonl_bytes(recs)
    elif edit == "offsets":
        recs = [json.loads(x) for x in files["spacy_analysis_items.jsonl"].decode().splitlines()]
        recs[0]["tokens"][0]["end"] = 2
        body = {k: v for k, v in recs[0].items() if k not in {"analysis_sha256", "item_alias"}}
        recs[0]["analysis_sha256"] = sha256(canonical_json(body))
        files["spacy_analysis_items.jsonl"] = bd.jsonl_bytes(recs)
    elif edit == "staple_all_translations":
        files["staple_items.csv"] = bd.csv_bytes(
            [{"item_alias": "staple-001", "other_accepted_translations_analysed": "True"}]
        )
    elif edit == "threshold":
        manifest = json.loads(files["experiment_manifest.json"])
        manifest["thresholds"]["positive"] = 0.6
        files["experiment_manifest.json"] = bd.json_bytes(manifest)
    elif edit == "not_authorized_missing":
        files["budget_report.md"] = b"all good\n"
    elif edit == "leaky_example":
        example = json.loads(files["state_payload_examples.jsonl"])
        example["v4_state"]["student_id"] = "s1"
        files["state_payload_examples.jsonl"] = bd.jsonl_bytes([example])
    if edit not in {"tampered", "threshold"}:
        files = rehash(files)
    elif edit == "tampered":
        files["report.md"] = b"edited after hashing\n"
    else:
        files = rehash(files)
    verdict = bd.validate(build(tmp_path, files), secrets, TAX)
    assert not verdict["ok"] and any(expected in problem for problem in verdict["problems"]), (
        verdict
    )


def test_validator_requires_all_fifteen_files(tmp_path: Path) -> None:
    files = mini_files()
    files.pop("budget_report.md")
    verdict = bd.validate(build(tmp_path, files), [], TAX)
    assert not verdict["ok"] and "missing files" in verdict["problems"][0]
    with zipfile.ZipFile(build(tmp_path, mini_files(), "ok.zip")) as z:
        assert all(n.startswith(bd.ROOT + "/") for n in z.namelist())


# -------------------------------------------------------------------------------- CLI guard


def test_run_refuses_without_the_exact_plan_fingerprint(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(cm, "load_frozen", lambda data, create: SimpleNamespace(fingerprint="abc"))
    args = SimpleNamespace(data=Path("data"), approved_plan="not-abc", max_requests=None)
    with pytest.raises(ValueError, match="financial approval"):
        cm.run(args)  # type: ignore[arg-type]
    monkeypatch.delenv("JEV_API_KEY", raising=False)
    ok = SimpleNamespace(data=Path("data"), approved_plan="abc", max_requests=None)
    with pytest.raises(ValueError, match="JEV_API_KEY"):
        cm.run(ok)  # type: ignore[arg-type]
