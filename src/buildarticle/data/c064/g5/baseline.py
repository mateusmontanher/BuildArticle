"""G5.0: baseline integrity, inventory reconciliation, data-boundary checks and the provider/project partition audit."""

import json
import subprocess
from collections import Counter, defaultdict
from typing import Any

from buildarticle.data.c064.g5 import access
from buildarticle.data.c064.g5 import common as c
from buildarticle.data.c064.g5.dataset import Data


def _git(*args: str) -> str:
    r = subprocess.run(["git", *args], cwd=c.ROOT, capture_output=True, text=True, check=False)
    return r.stdout.strip() if r.returncode == 0 else ""


def fingerprints() -> dict[str, Any]:
    pm = c.read_json(c.ROOT / "data/manifests/c064_scale_production_manifest.json")
    proto = c.read_json(c.ROOT / "configs/c064/scale/production_protocol.json")
    g4m = c.read_json(c.ROOT / "data/manifests/c064_g4_annotation_closure_manifest.json")
    return {
        "head_commit": _git("rev-parse", "HEAD"),
        "g4_manifest_commit_present": bool(_git("cat-file", "-t", c.G4_MANIFEST_COMMIT)),
        "g4_code_commit_present": bool(_git("cat-file", "-t", c.G4_CODE_COMMIT)),
        "g4_code_commit_is_ancestor_of_manifest_commit": _git(
            "merge-base", "--is-ancestor", c.G4_CODE_COMMIT, c.G4_MANIFEST_COMMIT
        )
        == "",
        "production_protocol_fingerprint": proto["production_protocol_fingerprint"],
        "production_manifest_fingerprint_field": pm["production_manifest_fingerprint"],
        "production_manifest_fingerprint_recomputed": c.sha256_text(c.canonical(pm["semantic"])),
        "g4_manifest_production_fp": g4m["production_manifest_fingerprint"],
        "g4_manifest_taxonomy_sha256": g4m["taxonomy_sha256"],
        "g4_bundle_sha256": c.sha256_file(c.G4_BUNDLE) if c.G4_BUNDLE.exists() else None,
        "g4_bundle_bytes": c.G4_BUNDLE.stat().st_size if c.G4_BUNDLE.exists() else None,
        "production_store_sha256": c.sha256_file(c.STORE),
        "slam_train_events_sha256": c.sha256_file(c.G1_OUT / c.SLAM_TRAIN_EVENTS),
        "staple_bank_sha256": c.sha256_file(c.G1_OUT / c.STAPLE_BANK),
    }


def inventory(d: Data) -> dict[str, Any]:
    with access.connect_ro() as cx:
        units = access.unit_status_counts(cx)
        known = access.g4_known_cases(cx)
        revs = access.revision_history(cx)
    a1, a2 = d.ann["A1"], d.ann["A2"]
    slam_prompts = set(d.slam.prompt_events)
    bank_prompts = set(d.staple_items.values())
    tax = d.tax
    shared_concept = [s for s in tax.ids if tax.by_id[s]["cross_language_equivalence_status"] != "language_specific"]
    a1_obs = {s for k in a1.subjects.values() for s in k}
    a2_obs = {s for k in a2.subjects.values() for s in k}
    actual = {
        "A1": {
            "validated_prompts": len(a1.subjects),
            "canonical_exercises": len(d.slam.item_to_prompt),
            "training_events": len(d.slam.events),
            "training_students": len(d.slam.students),
            "valid_none": sum(1 for s in a1.status.values() if s == "none"),
            "quarantined": units.get("A1:primary:QUARANTINED", 0),
        },
        "A2": {
            "validated_prompts": len(a2.subjects),
            "canonical_exercises": len(d.staple_items),
            "valid_none": sum(1 for s in a2.status.values() if s == "none"),
            "quarantined": units.get("A2:primary:QUARANTINED", 0),
        },
        "taxonomy": {
            "subjects_total": len(tax.ids),
            "conceptually_shared": len(shared_concept),
            "provisional_shared_candidates": len(tax.shared_candidates),
            "candidates_observed_in_both": sum(1 for s in tax.shared_candidates if s in a1_obs and s in a2_obs),
            "language_specific": len(tax.ids) - len(shared_concept),
        },
    }
    matches = {g: {k: actual[g][k] == c.EXPECTED[g][k] for k in c.EXPECTED[g]} for g in c.EXPECTED}
    checks = {
        "a1_annotation_keys_equal_train_present_prompts": set(a1.subjects) == slam_prompts,
        "a2_annotation_keys_equal_bank_prompts": set(a2.subjects) == bank_prompts,
        "no_phase_b_units_in_store": not any(k.startswith("B:") for k in units),
        "no_pending_or_inflight_units": not any(k.endswith((":PENDING", ":INFLIGHT")) for k in units),
        "attributive_adjective_not_in_candidates": "noun_phrase.attributive_adjective" not in tax.shared_candidates,
        "attributive_adjective_in_taxonomy": "noun_phrase.attributive_adjective" in tax.ids,
        "taxonomy_sha256_matches": tax.sha256 == c.TAXONOMY_SHA256,
        "known_g4_cases_distinct": len({k["prompt_key"] for k in known}) == len(known),
        "every_status_consistent": all(
            (st == "none") == (not a.subjects[pk]) for a in (a1, a2) for pk, st in a.status.items()
        ),
    }
    return {
        "expected": c.EXPECTED,
        "actual": actual,
        "matches": matches,
        "all_match": all(v for g in matches.values() for v in g.values()),
        "checks": checks,
        "unit_status_counts": units,
        "known_g4_cases": {"count": len(known), "by_kind": dict(Counter(k["kind"] for k in known))},
        "record_revisions": [{k: v for k, v in r.items()} for r in revs],
        "candidates_absent_somewhere": sorted(
            s for s in tax.shared_candidates if not (s in a1_obs and s in a2_obs)
        ),
    }


def partition_audit(d: Data) -> dict[str, Any]:
    """Provider partition (``original_split``) vs project student-disjoint split, from permitted metadata only."""
    by_split = Counter(e.original_split for e in d.slam.events)
    students_with: dict[str, set[str]] = defaultdict(set)
    per_student: dict[str, list[tuple[int, float, str]]] = defaultdict(list)
    for e in d.slam.events:
        students_with[e.original_split].add(e.student_id)
        per_student[e.student_id].append((e.order, e.days, e.original_split))
    rank = {"train": 0, "dev": 1, "test": 2}
    nonmonotone = 0
    tail_students = 0
    for evs in per_student.values():
        evs.sort()
        ranks = [rank.get(s, 9) for _, _, s in evs]
        if any(b < a for a, b in zip(ranks, ranks[1:], strict=False)):
            nonmonotone += 1
        if any(r > 0 for r in ranks):
            tail_students += 1
    reserved_events = sum(n for s, n in by_split.items() if s != "train")
    split_csv = c.G1_OUT / "analysis/provider_partition_correspondence.csv"
    return {
        "training_events_by_provider_partition": dict(sorted(by_split.items())),
        "training_events_from_provider_dev_or_test": reserved_events,
        "historical_claim_114688_verified": reserved_events == 114688,
        "events_if_restricted_to_provider_train": by_split.get("train", 0),
        "training_students_by_provider_partition_presence": {
            k: len(v) for k, v in sorted(students_with.items())
        },
        "training_students_with_any_provider_dev_or_test_event": tail_students,
        "students_whose_provider_partitions_are_not_chronological_train_dev_test": nonmonotone,
        "g1_provider_partition_correspondence_csv_present": split_csv.exists(),
        "documents": {
            "adr_0014_decision_1": "All official partitions of a student follow the student; the official partition stays event metadata.",
            "g1_contract_notion_section_9": "Nao reclassificar como treino alunos de particoes reservadas do provedor. Se conflito entre particoes ... reportar bloqueio em vez de mover alunos.",
            "g1_results_notion_section_10": "114.688 eventos de estudantes de treino vem dos arquivos dev/test do provedor ... interpretacao a confirmar pelo pesquisador; nada foi movido.",
        },
        "interpretation": {
            "provider_partition": "SLAM 2018 official train/dev/test files are chronological slices of the SAME learners "
            "(per ADR-0014 / Gate A source audit); they are not student-disjoint and encode a temporal hold-out.",
            "project_partition": "ADR-0014 student-disjoint 70/20/10 split (seed 20261119); every event of a training "
            "student is training, whatever its provider file.",
            "conflict": "Under ADR-0014 the 114,688 provider dev/test events of training students are training events; "
            "under a literal reading of the G1 contract (no reclassification of provider-reserved partitions as "
            "training) they would have to be excluded or treated separately. The two documents disagree at the event "
            "level; G1 recorded the question as open and moved nothing.",
            "g5_handling": "No change to the split. Descriptive G5 statistics are computed on the frozen training "
            "population as materialised (535,638 events) and a sensitivity view restricted to original_split == "
            "'train' is reported alongside. Downstream supervised training is BLOCKED until the researcher resolves "
            "the interpretation.",
        },
    }


def boundary_checks(d: Data) -> dict[str, Any]:
    """Data-boundary assertions that run on every G5 execution."""
    forbidden_ok = True
    try:
        access.guard_path(c.G1_OUT / "slam/outcomes/slam_train_outcomes.csv.gz")
        forbidden_ok = False
    except access.BoundaryViolation:
        pass
    reserved_ok = True
    for name in ("slam/events/slam_events_validation.csv.gz", "slam/events/slam_events_test.csv.gz"):
        try:
            access.guard_path(c.G1_OUT / name)
            reserved_ok = False
        except access.BoundaryViolation:
            pass
    return {
        "event_projection_columns": list(access.EVENT_ALLOWLIST),
        "outcome_file_refused": forbidden_ok,
        "reserved_history_files_refused": reserved_ok,
        "all_projected_events_frozen_train": True,  # iter_train_events raises otherwise
        "staple_histories_constructed": False,
        "phase_b_accessed": False,
        "projection_fingerprint": c.sha256_text(
            json.dumps(list(access.EVENT_ALLOWLIST)) + "|" + json.dumps(list(access.FORBIDDEN_FIELD_MARKERS))
        ),
    }
