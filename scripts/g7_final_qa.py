"""Independently reconcile the final G7 policy and masks with the frozen sources."""

import csv
import hashlib
import json
from pathlib import Path
from typing import Any

from buildarticle.data.c064.g6 import g67_inputs as frozen
from buildarticle.data.c064.g52r.eligibility import semantic_fingerprint

MANIFESTS = Path("data/manifests")
REPORTS = Path("data/reports")
ADJECTIVE = "noun_phrase.attributive_adjective"
METRICS = {
    "correct_patterns",
    "error_patterns",
    "correct_events",
    "error_events",
    "students_error",
    "students_with_primary_on_two_or_more_days",
}


def canonical(value: object) -> bytes:
    return (json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode()


def digest(value: object) -> str:
    return hashlib.sha256(canonical(value)).hexdigest()


def csv_subjects(path: Path) -> dict[str, dict[str, str]]:
    with path.open(encoding="utf-8", newline="") as stream:
        rows = list(csv.DictReader(stream))
    by_id = {r["subject_id"]: r for r in rows}
    assert len(rows) == len(by_id) == 38, path
    return by_id


def verified_hashes(paths: dict[str, str]) -> None:
    for name, expected in paths.items():
        assert frozen.sha(Path(name)) == expected, name


def verify() -> dict[str, Any]:
    final_path = MANIFESTS / "c064_g7_eligibility_policy_v1.json"
    proposal_path = MANIFESTS / "c064_g7_eligibility_policy_proposed_v1.json"
    approval_path = MANIFESTS / "c064_g7_researcher_approval_v1.json"
    final = frozen.read(final_path)
    proposal = frozen.read(proposal_path)
    approval = frozen.read(approval_path)
    g52 = frozen.read(MANIFESTS / "c064_g52r_preliminary_eligibility_policy_v1.json")
    g67 = frozen.read(MANIFESTS / "c064_g67_manifest.json")
    g68 = frozen.read(MANIFESTS / "c064_g68_closure_manifest.json")
    source = frozen.read(REPORTS / "c064_g7_independent_source_qa.json")
    g68_subjects = frozen.read(REPORTS / "c064_g68_g7_decision.json")["subjects"]
    population = frozen.read(REPORTS / "c064_g68_population.json")
    crosswalk_path = frozen.TAXONOMY.with_name("shared_subject_equivalence.csv")
    crosswalk = csv_subjects(crosswalk_path)
    inputs = final["inputs"]

    assert (
        digest({k: v for k, v in final.items() if k != "policy_fingerprint"})
        == (final["policy_fingerprint"])
    )
    assert (
        digest({k: v for k, v in proposal.items() if k != "proposal_fingerprint"})
        == proposal["proposal_fingerprint"]
        == approval["approved_proposal_fingerprint"]
        == inputs["proposal_fingerprint"]
    )
    assert frozen.sha(proposal_path) == inputs["proposal_sha256"]
    assert frozen.sha(approval_path) == final["researcher_approval_sha256"]
    assert approval == final["researcher_approval"]
    assert approval["decision"] == "A_P30" and approval["concentration"] == "DESCRIPTIVE_ONLY"
    assert final["primary_policy_status"] == "FROZEN"
    assert approval["minimum_25_a2_keys"] == "PENDING_EXPLICIT_APPROVAL"
    assert final["independent_axes"]["minimum_25_a2_keys"] == "PROPOSED_PENDING_EXPLICIT_APPROVAL"
    assert final["provider_training_authorization"] == "UNRESOLVED"

    assert semantic_fingerprint(g52) == inputs["g52r_policy_fingerprint"]
    assert (
        g52["dependencies"]["annotation_fingerprints"]
        == (inputs["source_only_annotation_fingerprints"])
    )
    assert (
        frozen.digest({k: v for k, v in g68.items() if k != "manifest_fingerprint"})
        == g68["manifest_fingerprint"]
        == inputs["g68_manifest_fingerprint"]
    )
    assert (
        frozen.sha(MANIFESTS / "c064_g67_manifest.json")
        == (g68["g67_public_input_fingerprints"]["c064_g67_manifest.json"])
    )
    assert frozen.sha(frozen.TAXONOMY) == g68["protected_input_fingerprints"]["taxonomy"]
    assert frozen.sha(crosswalk_path) == inputs["crosswalk_sha256"]
    assert (
        frozen.sha(crosswalk_path)
        == frozen.read(frozen.TAXONOMY.with_name("taxonomy_manifest.json"))["files_sha256"][
            crosswalk_path.name
        ]
    )
    partition_path = MANIFESTS / "c064_g52r_partition_protocol_v1.json"
    partition = frozen.read(partition_path)
    assert frozen.sha(partition_path) == g68["protected_input_fingerprints"]["partition_manifest"]
    assert (
        frozen.sha(MANIFESTS / "split-v1.csv")
        == partition["contract"]["partition_of_record"]["csv_sha256"]
        == source["split_sha256"]
    )
    assert frozen.sha(Path(g67["restricted_dataset"])) == source["database_physical_sha256"]
    assert (
        g67["logical_sha256"]
        == source["database_logical_sha256"]
        == inputs["g67_database_logical_sha256"]
        == g68["restricted_dataset_logical_sha256"]
    )
    verified_hashes(g68["audit_artifacts_sha256"])
    verified_hashes(inputs["aggregate_reports_sha256"])
    assert inputs["aggregate_reports_sha256"] == proposal["aggregate_reports_sha256"]
    assert (
        frozen.sha(REPORTS / "c064_g7_canonical_baseline.json")
        == (inputs["canonical_matrix_sha256"])
    )
    assert (
        source["np5_primary_observations"]
        == source["duplicate_subject_event_pairs"]
        == source["foreign_key_violations"]
        == 0
    )

    matrix_spec = final["matrix"]
    matrix = csv_subjects(Path(matrix_spec["path"]))
    assert frozen.sha(Path(matrix_spec["path"])) == matrix_spec["sha256"]
    concentration = csv_subjects(REPORTS / "c064_g7_concentration_diagnostics.csv")
    ids = set(matrix)
    assert ids == source["subjects"].keys() == g52["dispositions"].keys() == crosswalk.keys()
    assert ids == g68_subjects.keys() == concentration.keys()
    assert set(source["support_order"]) == METRICS and len(source["support_order"]) == 6
    policy = final["policy"]
    assert policy["id"] == "P30" and policy["thresholds_inclusive"] == dict.fromkeys(METRICS, 30)
    assert policy["existing_primary_observability_mask_required"] and policy["np5_primary_excluded"]
    assert policy["concentration"]["use"] == "DESCRIPTIVE_ONLY"

    support = {
        sid: dict(zip(source["support_order"], v, strict=True))
        for sid, v in source["subjects"].items()
    }
    preliminary = g52["dispositions"]
    quantitative = {sid for sid, m in support.items() if all(n >= 30 for n in m.values())}
    g52_candidates = {sid for sid in ids if preliminary[sid]["training"] == "CANDIDATE"}
    primary = quantitative & g52_candidates
    exploratory = quantitative - primary
    assert len(g52_candidates) == 27
    assert len(primary) == 22 and len(exploratory) == 4
    assert {preliminary[sid]["category"] for sid in exploratory} == {"BANK_ONLY"}
    assert set(policy["train_primary"]) == primary
    assert set(policy["e30_exploratory"]) == exploratory
    assert set(policy["excluded_from_train_primary"]) == ids - primary
    np5 = {sid for sid in ids if g68_subjects[sid]["np5"]}
    assert {sid for sid in ids if int(matrix[sid]["np5"])} == np5
    assert len(np5 & g52_candidates) == 4
    assert g52_candidates - primary - np5 == {"pronouns.reflexive_constructions"}
    assert all(
        not support[sid]["correct_events"] and not support[sid]["error_events"] for sid in np5
    )

    a2 = {sid: g68_subjects[sid]["staple_validated_prompt_keys"] for sid in ids}
    bank = {sid for sid, n in a2.items() if n > 0}
    shared = set(g52["lists"]["shared_candidates"])
    accepted = {
        sid
        for sid in ids
        if crosswalk[sid]["cross_language_recommendation_candidate"]
        in {"yes", "yes_with_limitations"}
        or (
            crosswalk[sid]["cross_language_recommendation_candidate"]
            == "conditional_on_corpus_support"
            and sid in shared
        )
    } - {ADJECTIVE}
    demo = primary & bank & accepted
    evaluation = {sid for sid in primary if preliminary[sid]["evaluation"] == "CANDIDATE"}
    assert len(bank) == 33 and sum(n >= 25 for n in a2.values()) == 32
    assert len(primary & shared) == 21 and len(demo) == 21 and len(evaluation) == 22
    assert primary - shared == {ADJECTIVE} and ADJECTIVE not in demo and a2[ADJECTIVE] == 618

    summaries = {
        "TRAIN_PRIMARY": (primary, set(), "ELIGIBLE", "INELIGIBLE"),
        "TRAIN_EXPLORATORY": (exploratory, set(), "EXPLORATORY_CANDIDATE", "NOT_CANDIDATE"),
        "BANK_AVAILABLE": (bank, set(), "AVAILABLE", "UNAVAILABLE"),
        "DEMO_ELIGIBLE": (set(), demo, "ELIGIBLE", "INELIGIBLE"),
        "EVALUATION_CANDIDATE": (evaluation, evaluation, "CONDITIONAL_CANDIDATE", "NOT_CANDIDATE"),
    }
    assert final["masks"].keys() == summaries.keys()
    final_hashes = {
        final_path.as_posix(): frozen.sha(final_path),
        matrix_spec["path"]: matrix_spec["sha256"],
    }
    for axis, (included, conditional, selected_status, absent_status) in summaries.items():
        spec = final["masks"][axis]
        path = Path(spec["path"])
        final_hashes[path.as_posix()] = frozen.sha(path)
        assert final_hashes[path.as_posix()] == spec["sha256"]
        mask = frozen.read(path)
        assert mask["axis"] == axis and mask["selected_status"] == selected_status
        assert mask["subjects"].keys() == ids
        assert mask["included_subject_ids"] == sorted(included)
        assert mask["conditional_subject_ids"] == sorted(conditional)
        assert (spec["included"], spec["conditional"]) == (len(included), len(conditional))
        for sid, r in mask["subjects"].items():
            status, reason = matrix[sid][axis], matrix[sid][f"{axis}_reason"]
            assert r == {"status": status, "reason": reason} and reason
            assert (status == selected_status) == (sid in included)
            assert status.startswith("CONDITIONAL") == (sid in conditional)
            if sid not in included and sid not in conditional:
                assert status == absent_status
            if axis == "TRAIN_PRIMARY" and sid not in primary:
                assert reason == policy["excluded_from_train_primary"][sid]
                if sid in np5:
                    assert reason == "NP5"
            if axis == "BANK_AVAILABLE" and sid not in bank:
                assert reason == "NOT_APPLICABLE"

    for sid, row in matrix.items():
        assert all(int(row[k]) == v for k, v in support[sid].items())
        assert support[sid] == g68_subjects[sid]["metrics"]
        assert int(row["a2_validated_prompt_keys"]) == a2[sid]
        assert row["preliminary_category"] == preliminary[sid]["category"]
        assert row["error_concentration_flag"] == concentration[sid]["error_concentration_flag"]
    flagged = {sid for sid in ids if concentration[sid]["error_concentration_flag"] == "1"}
    assert len(flagged) == 8 and len(flagged & primary) == 3 and not (flagged & exploratory)
    assert policy["concentration"]["subjects"] == sorted(flagged & primary)
    correct = sum(support[sid]["correct_events"] for sid in primary)
    error = sum(support[sid]["error_events"] for sid in primary)
    counts = population["counts"]
    assert (correct, error, counts["primary"] - correct - error) == (1180945, 110244, 11639)
    impact = final["impact"]
    assert (impact["correct"], impact["error"], impact["retained_primary"]) == (
        correct,
        error,
        correct + error,
    )
    assert impact["baseline_primary"] == counts["primary"] == 1302828
    assert impact["preserved_outside_mask"] == 11639
    assert impact["students_in_inventory"] == counts["students"] == 1815
    assert impact["events_in_inventory"] == counts["events"] == 535638
    assert counts["raw"] == source["raw_observations"] == counts["primary"] + counts["missing"]
    assert counts["missing"] == sum(population["missing_primary_by_exclusive_reason"].values())
    assert population["events_by_terminal_status"]["INHERITED_STRUCTURAL_QUARANTINE"] == 12904

    return {
        "schema": "c064-g7-final-independent-qa-v1",
        "result": "PASS",
        "scope": "Post-generation comparison of aggregate evidence and final artifacts",
        "reserved_outcomes_accessed": False,
        "g6_database_access": "Physical byte digest only; SQL evidence from independent source QA",
        "g6_database_physical_sha256": source["database_physical_sha256"],
        "g6_database_logical_sha256": source["database_logical_sha256"],
        "split_sha256": source["split_sha256"],
        "policy_fingerprint": final["policy_fingerprint"],
        "verified_final_artifact_sha256": final_hashes,
        "subjects_reconciled": len(ids),
        "inventory": counts,
        "missing_primary_by_exclusive_reason": population["missing_primary_by_exclusive_reason"],
        "quarantined_events_preserved": 12904,
        "duplicate_subject_event_pairs": 0,
        "np5_primary_observations": 0,
        "p30": {
            "correct": correct,
            "error": error,
            "retained": correct + error,
            "outside_mask": 11639,
        },
        "axes": {
            axis: {"included": len(included), "conditional": len(conditional)}
            for axis, (included, conditional, _, _) in summaries.items()
        },
        "minimum_25_a2_keys": "PENDING_EXPLICIT_APPROVAL",
    }


if __name__ == "__main__":
    result = verify()
    (REPORTS / "c064_g7_final_qa.json").write_bytes(canonical(result))
    print(result["result"], result["policy_fingerprint"])
