"""L0 preflight: inventory of the STAPLE ``en_pt`` exercise bank for the longitudinal pilot (W1).

    .venv\\Scripts\\python.exe scripts/lp_staple_inventory.py [--schedule-seed 20261130]

Read-only on every existing store (the SQLite annotation store is opened ``mode=ro&immutable=1``).
Writes only under ``runs/longitudinal-pilot-v1/bank/`` (git-ignored, restricted):

* ``inventory.json``          aggregates, counts, exclusions and fingerprints (no exercise text);
* ``eligible_bank.jsonl``      restricted bank, one canonical record per line (prompt, accepted
                               answers + weights, reference, approved ``all_tags``,
                               ``eligible_tags``);
* ``bank_fingerprint.json``    bank fingerprint document;
* ``schedule_preview_v1.json`` (with ``--schedule-seed``) schedules of the preview trajectories.

Inputs (all verified against frozen fingerprints before use): the G7 eligibility policy (P30,
FROZEN) and its masks, the researcher approval, the G1 STAPLE ``en_pt`` exercise bank (canonical
identities, accepted answers, weights, designated reference), the A2 source-only annotations of
the production store (5,000 VALIDATED records, pinned record/subject-set fingerprints), the A2
item-to-prompt index and the frozen shared taxonomy v2.1. Nothing is classified here.
"""

from __future__ import annotations

import argparse
import csv
import gzip
import hashlib
import json
import sqlite3
import statistics
from collections import Counter
from contextlib import closing
from pathlib import Path
from typing import Any

from buildarticle.data.c2.access import load_p30, verify_contracts
from buildarticle.longitudinal.contracts import (
    ExerciseItem,
    canonical_json,
    fingerprint,
)
from buildarticle.longitudinal.correction import (
    CORRECTION_VERSION,
    AcceptedAnswerCorrector,
    normalize_answer,
)
from buildarticle.longitudinal.sampler import (
    ExogenousSubjectSampler,
    exposure_statistics,
    load_sampling_config,
    schedule_document,
)
from buildarticle.longitudinal.staple import (
    BANK_SCHEMA,
    BankEntry,
    StapleExerciseBank,
    load_bank,
    write_bank,
)

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "runs/longitudinal-pilot-v1/bank"
MANIFESTS = ROOT / "data/manifests"
POLICY = MANIFESTS / "c064_g7_eligibility_policy_v1.json"
APPROVAL = MANIFESTS / "c064_g7_researcher_approval_v1.json"
G1_MANIFEST = MANIFESTS / "c064_g1_selection_manifest.json"
G1_BANK = ROOT / "data/processed/m1_1_c064_g1/staple/staple_en_pt_exercise_bank.jsonl.gz"
SCALE = ROOT / "data/processed/m1_1_c064_scale"
STORE = SCALE / "production/production_store.sqlite"
ITEM_INDEX = SCALE / "final/restricted/A2_item_subject_index.jsonl.gz"
PROMPT_INDEX = SCALE / "final/restricted/A2_prompt_annotation_index.jsonl.gz"
TAXONOMY = ROOT / "data/taxonomy/c064-shared-es-en-v2.1/shared_taxonomy.json"
COMPATIBILITY = ROOT / "data/reports/c064_g7_bank_compatibility.csv"
SAMPLING = ROOT / "configs/longitudinal/sampling_v1.json"
ADJECTIVE = "noun_phrase.attributive_adjective"
INVENTORY_SCHEMA = "lp-staple-inventory-v1"
MASK_AXES = (
    "TRAIN_PRIMARY",
    "BANK_AVAILABLE",
    "DEMO_ELIGIBLE",
    "EVALUATION_CANDIDATE",
    "TRAIN_EXPLORATORY",
)


def require(condition: bool, detail: str) -> None:
    if not condition:
        raise SystemExit(f"PRECONDITION FAILED: {detail}")


def sha_file(path: Path) -> str:
    with path.open("rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()


def read_json(path: Path) -> Any:
    return json.loads(path.read_text("utf-8"))


def read_jsonl_gz(path: Path) -> list[dict[str, Any]]:
    with gzip.open(path, "rt", encoding="utf-8") as handle:
        return [json.loads(line) for line in handle]


def quantiles(values: list[float]) -> dict[str, float]:
    ordered = sorted(values)

    def q(p: float) -> float:
        return ordered[min(len(ordered) - 1, int(p * (len(ordered) - 1) + 0.5))]

    return {
        "min": ordered[0],
        "p25": q(0.25),
        "median": statistics.median(ordered),
        "mean": round(statistics.fmean(ordered), 4),
        "p75": q(0.75),
        "p95": q(0.95),
        "max": ordered[-1],
    }


# -------------------------------------------------------------------------- verified inputs


def verified_policy() -> tuple[dict[str, Any], dict[str, dict[str, Any]], tuple[str, ...]]:
    verify_contracts(ROOT)  # C1 contract + P30 policy fingerprint + FROZEN status
    policy = read_json(POLICY)
    require(policy["primary_policy_status"] == "FROZEN", "P30 policy not frozen")
    require(sha_file(APPROVAL) == policy["researcher_approval_sha256"], "researcher approval hash")
    masks: dict[str, dict[str, Any]] = {}
    for axis in MASK_AXES:
        entry = policy["masks"][axis]
        path = ROOT / entry["path"]
        require(sha_file(path) == entry["sha256"], f"{axis} mask hash")
        mask = read_json(path)
        require(mask["axis"] == axis and len(mask["subjects"]) == 38, f"{axis} mask shape")
        masks[axis] = mask
    report_hash = policy["inputs"]["aggregate_reports_sha256"][
        "data/reports/c064_g7_bank_compatibility.csv"
    ]
    require(sha_file(COMPATIBILITY) == report_hash, "G7 bank compatibility report hash")
    p30 = load_p30(ROOT)
    require(list(p30) == sorted(policy["policy"]["train_primary"]), "P30 list mismatch")
    return policy, masks, p30


def verified_g1_bank() -> dict[str, dict[str, Any]]:
    manifest = read_json(G1_MANIFEST)
    pinned = manifest["artifact_semantic_fingerprints"]["staple_exercise_bank"]
    with gzip.open(G1_BANK, "rb") as handle:
        payload = handle.read()
    require(hashlib.sha256(payload).hexdigest() == pinned["semantic_sha256"], "G1 bank hash")
    records = [json.loads(line) for line in payload.decode("utf-8").splitlines()]
    require(len(records) == pinned["rows"] == 5000, "G1 bank row count")
    by_prompt = {r["prompt_key"]: r for r in records}
    require(len(by_prompt) == len(records), "G1 prompt keys not unique")
    require(
        len({r["canonical_exercise_id"] for r in records}) == len(records),
        "G1 canonical exercise ids not unique",
    )
    return by_prompt


def store_annotations(
    pinned: dict[str, Any], taxonomy_sha: str
) -> tuple[dict[str, tuple[str, list[str], str]], dict[str, Any]]:
    """Current A2 source-only annotations (VALIDATED primary records), fingerprint-verified."""
    uri = STORE.resolve().as_uri() + "?mode=ro&immutable=1"
    current: dict[str, tuple[str, list[str], str]] = {}
    hashes: list[list[str]] = []
    with closing(sqlite3.connect(uri, uri=True)) as db:
        statuses = dict(
            db.execute(
                "SELECT status, COUNT(*) FROM units WHERE phase='A2' AND pass_kind='primary' "
                "GROUP BY status"
            ).fetchall()
        )
        for key, raw, digest, cache_key in db.execute(
            "SELECT u.prompt_key, k.record, k.output_fingerprint, u.cache_key "
            "FROM units u JOIN cache k USING(cache_key) "
            "WHERE u.phase='A2' AND u.pass_kind='primary' AND u.status='VALIDATED' "
            "ORDER BY u.prompt_key"
        ):
            record = json.loads(raw)
            require(key not in current and fingerprint(record) == digest, "A2 record digest")
            require(record["taxonomy_sha256"] == taxonomy_sha, "A2 taxonomy mismatch")
            tags = sorted(s["subject_id"] for s in record["subjects"])
            require(len(tags) == len(set(tags)), "duplicate subject in an A2 record")
            current[key] = (record["status"], tags, cache_key)
            hashes.append([key, digest])
        revisions = db.execute(
            "SELECT COUNT(*), COUNT(DISTINCT prompt_key) FROM record_revisions WHERE phase='A2'"
        ).fetchone()
        alerts = db.execute("SELECT COUNT(*) FROM semantic_alerts WHERE phase='A2'").fetchone()
        recoveries = db.execute("SELECT COUNT(*) FROM g4_recovery WHERE phase='A2'").fetchone()
    require(len(current) == pinned["prompts"] == 5000, "A2 prompt count")
    require(fingerprint(sorted(hashes)) == pinned["record_fingerprint"], "A2 record fingerprint")
    require(
        fingerprint([[k, current[k][0], current[k][1]] for k in sorted(current)])
        == pinned["subject_set_fingerprint"],
        "A2 subject-set fingerprint",
    )
    facts = {
        "unit_status_counts": statuses,
        "validated_records": len(current),
        "record_fingerprint": pinned["record_fingerprint"],
        "subject_set_fingerprint": pinned["subject_set_fingerprint"],
        "record_revisions_rows": revisions[0],
        "record_revisions_prompts": revisions[1],
        "semantic_alerts": alerts[0],
        "g4_recoveries": recoveries[0],
    }
    return current, facts


# -------------------------------------------------------------------------- inventory


def build(
    args: argparse.Namespace,
) -> tuple[StapleExerciseBank, dict[str, Any]]:
    policy, masks, p30 = verified_policy()
    taxonomy = read_json(TAXONOMY)
    taxonomy_sha = sha_file(TAXONOMY)
    subjects_meta = {
        s["subject_id"]: s for domain in taxonomy["domains"] for s in domain["subjects"]
    }
    require(len(subjects_meta) == 38, "taxonomy cardinality")
    g1 = verified_g1_bank()
    a2_pins = policy["inputs"]["source_only_annotation_fingerprints"]["A2"]
    current, store_facts = store_annotations(a2_pins, taxonomy_sha)
    require(set(current) == set(g1), "A2 prompts differ from the G1 STAPLE bank")

    item_index = read_jsonl_gz(ITEM_INDEX)
    require(len(item_index) == 5000, "A2 item index size")
    for row in item_index:
        rec = g1.get(row["prompt_key"])
        require(
            rec is not None and rec["canonical_exercise_id"] == row["canonical_item_hash"],
            "A2 item index disagrees with G1 identities",
        )
    archived = {r["prompt_key"]: sorted(r["all_tags"]) for r in read_jsonl_gz(PROMPT_INDEX)}
    revised_label_sets = sum(archived[k] != current[k][1] for k in current)

    bank_available = set(masks["BANK_AVAILABLE"]["included_subject_ids"])
    demo_conditional = set(masks["DEMO_ELIGIBLE"]["conditional_subject_ids"])
    demo_included = set(masks["DEMO_ELIGIBLE"]["included_subject_ids"])
    eligible = tuple(sorted(set(p30) & bank_available & (demo_conditional | demo_included)))
    require(eligible == tuple(s for s in p30 if s != ADJECTIVE), "unexpected eligible set")
    eligible_set = frozenset(eligible)

    # ---- items and the experimental content contract
    entries: list[BankEntry] = []
    exclusions: Counter[str] = Counter()
    for key in sorted(current):
        status, tags, cache_key = current[key]
        rec = g1[key]
        eligible_tags = tuple(t for t in tags if t in eligible_set)
        answers = rec["accepted_translations"]
        if status != "classified" or not tags:
            exclusions["NO_APPLICABLE_SUBJECT (status none)"] += 1
            continue
        if not eligible_tags:
            exclusions["ONLY_NON_ELIGIBLE_SUBJECTS"] += 1
            continue
        require(rec["direction"] == "en_to_pt" and answers, "content contract violation")
        texts = tuple(a["text"] for a in answers)
        weights = tuple(float(a["weight"]) for a in answers)
        top = max(weights)
        reference = texts[weights.index(top)]
        require(reference == rec["designated_reference"], "reference rule mismatch")
        prov = rec["source_provenance"]
        item = ExerciseItem(
            exercise_id=key,
            prompt=rec["original_prompt"],
            reference_answer=reference,
            accepted_answers=texts,
            all_tags=tuple(tags),
            source_language=rec["prompt_language"],
            target_language=rec["response_language"],
            provenance={
                "dataset": str(prov["dataset"]),
                "release": str(prov["release"]),
                "pair": str(prov["pair"]),
                "canonical_exercise_id": str(rec["canonical_exercise_id"]),
                "native_prompt_id": str(prov["native_prompt_id"]),
                "provider_partition": str(prov["provider_partition"]),
                "source_file": str(prov["source_file"]),
                "source_line": str(prov["source_line"]),
                "source_sha256": str(prov["source_sha256"]),
                "exercise_id_rule": "prompt-identity-v1 SHA-256 (G1 prompt_key)",
                "reference_rule": str(rec["designated_reference_rule"]),
                "annotation_phase": "C0.6.4 A2 source-only (current VALIDATED record)",
                "annotation_cache_key": cache_key,
                "taxonomy_sha256": taxonomy_sha,
                "licence": "STAPLE 2020; restricted, not for distribution",
            },
        )
        entries.append(
            BankEntry(item=item, accepted_answer_weights=weights, eligible_tags=eligible_tags)
        )
    bank = StapleExerciseBank(entries, eligible)

    # ---- per-subject table (all 38 subjects)
    validated_keys: Counter[str] = Counter(t for _, tags, _ in current.values() for t in tags)
    single: Counter[str] = Counter(tags[0] for _, tags, _ in current.values() if len(tags) == 1)
    eligible_single: Counter[str] = Counter(
        e.eligible_tags[0] for e in entries if len(e.eligible_tags) == 1
    )
    compat = {
        row["subject_id"]: row for row in csv.DictReader(COMPATIBILITY.open(encoding="utf-8"))
    }
    counts = bank.subject_counts()
    subjects_table: dict[str, Any] = {}
    excluded: dict[str, str] = {}
    for sid in sorted(subjects_meta):
        reasons = []
        if sid not in p30:
            reasons.append(f"NOT_IN_P30: {masks['TRAIN_PRIMARY']['subjects'][sid]['reason']}")
        if sid not in bank_available:
            reasons.append(
                f"NOT_BANK_AVAILABLE: {masks['BANK_AVAILABLE']['subjects'][sid]['reason']}"
            )
        if sid not in demo_conditional | demo_included:
            reasons.append(f"DEMO_INELIGIBLE: {masks['DEMO_ELIGIBLE']['subjects'][sid]['reason']}")
        if sid not in eligible_set:
            excluded[sid] = "; ".join(reasons)
        subjects_table[sid] = {
            "eligible": sid in eligible_set,
            "p30": sid in p30,
            "bank_available": sid in bank_available,
            "demo_status": masks["DEMO_ELIGIBLE"]["subjects"][sid]["status"],
            "demo_reason": masks["DEMO_ELIGIBLE"]["subjects"][sid]["reason"],
            "applicable_languages": subjects_meta[sid]["applicable_languages"],
            "a2_validated_keys": validated_keys[sid],
            "a2_single_label_keys": single[sid],
            "eligible_bank_items": counts.get(sid, 0),
            "eligible_bank_items_with_single_eligible_tag": eligible_single[sid],
            "crosswalk_status": compat[sid]["crosswalk_status"],
            "staple_reliability": compat[sid]["staple_reliability"],
        }
        require(
            int(compat[sid]["a2_validated_prompt_keys"]) == validated_keys[sid],
            f"G7 count diverges for {sid}",
        )

    # ---- accepted answers and correction self-check
    corrector = AcceptedAnswerCorrector()
    n_answers = [float(len(e.item.accepted_answers)) for e in entries]
    ref_weight = [max(e.accepted_answer_weights or (0.0,)) for e in entries]
    ties = sum(
        1
        for e in entries
        if (e.accepted_answer_weights or ()).count(max(e.accepted_answer_weights or (0.0,))) > 1
    )
    collapsing = sum(
        len(e.item.accepted_answers) - len({normalize_answer(a) for a in e.item.accepted_answers})
        for e in entries
    )
    self_check: Counter[str] = Counter()
    prompt_accepted = 0
    for e in entries:
        ref = e.item.reference_answer
        for variant in (ref, ref.upper(), ref.rstrip(".!?"), f"  {ref}  "):
            self_check[corrector.correct(e.item, variant).outcome_status] += 1
        if normalize_answer(e.item.prompt) in {
            normalize_answer(a) for a in e.item.accepted_answers
        }:
            prompt_accepted += 1
    require(set(self_check) == {"CORRECT"}, f"correction self-check failed: {self_check}")
    norm_prompts = Counter(normalize_answer(e.item.prompt) for e in entries)

    multi = Counter(len(e.eligible_tags) for e in entries)
    inventory: dict[str, Any] = {
        "schema": INVENTORY_SCHEMA,
        "bank_schema": BANK_SCHEMA,
        "population": "C0.6.4 A2: canonical STAPLE 2020 en_pt translation exercises",
        "language_direction": {"prompt": "en", "response": "pt", "direction": "en_to_pt"},
        "exercise_format": "translation (free text); correctness via the frozen accepted set",
        "exercise_identity": "exercise_id = G1 prompt_key (prompt-identity-v1 SHA-256); "
        "one-to-one with canonical_exercise_id staple:en_pt:<native md5>",
        "inputs": {
            "p30_policy_fingerprint": policy["policy_fingerprint"],
            "mask_sha256": {a: policy["masks"][a]["sha256"] for a in MASK_AXES},
            "researcher_approval_sha256": policy["researcher_approval_sha256"],
            "g1_bank_semantic_sha256": read_json(G1_MANIFEST)["artifact_semantic_fingerprints"][
                "staple_exercise_bank"
            ]["semantic_sha256"],
            "taxonomy_sha256": taxonomy_sha,
            "a2_annotations": store_facts,
            "a2_archived_index_label_sets_revised_since_scale": revised_label_sets,
            "a2_item_index_sha256": sha_file(ITEM_INDEX),
        },
        "population_counts": {
            "canonical_items": len(g1),
            "validated_classifications": len(current),
            "missing_classifications": 5000 - len(current),
            "quarantined": store_facts["unit_status_counts"].get("QUARANTINED", 0),
            "classification_status": dict(Counter(s for s, _, _ in current.values())),
            "duplicate_exercise_ids": 0,
            "duplicate_prompt_keys": 0,
            "eligible_prompts_colliding_after_answer_normalization": sum(
                c - 1 for c in norm_prompts.values() if c > 1
            ),
        },
        "eligibility": {
            "rule": "P30 (TRAIN_PRIMARY, FROZEN) ∩ BANK_AVAILABLE ∩ DEMO_ELIGIBLE "
            "(conditional) — i.e. P30 minus the shared-vocabulary exclusion",
            "demo_mask_status": "CONDITIONAL: PENDING_BANK_CRITERION_AND_PEDAGOGICAL_REVIEW",
            "minimum_25_a2_keys": policy["researcher_approval"]["minimum_25_a2_keys"],
            "eligible_subject_ids": list(eligible),
            "n_eligible_subjects": len(eligible),
            "excluded_subjects": excluded,
            "content_contract": [
                "STAPLE 2020 en_pt translation, prompt en, response pt",
                "current VALIDATED A2 source-only record with status classified",
                ">= 1 approved subject inside the eligible list",
                ">= 1 accepted answer; reference = highest weight (ties: first in file)",
                "no synthetic item, no relabelling; approved all_tags kept verbatim",
            ],
            "item_exclusions": dict(exclusions),
            "eligible_items": len(bank),
            "eligible_tag_multiplicity": {str(k): v for k, v in sorted(multi.items())},
        },
        "subjects": subjects_table,
        "accepted_answers": {
            "per_item": quantiles(n_answers),
            "total": int(sum(n_answers)),
            "reference_weight": {k: round(v, 6) for k, v in quantiles(ref_weight).items()},
            "items_with_top_weight_tie": ties,
            "answers_collapsing_under_correction_normalization": collapsing,
            "items_whose_english_prompt_is_accepted": prompt_accepted,
            "correction_version": CORRECTION_VERSION,
            "correction_self_check": dict(self_check),
        },
        "bank": {"bank_fingerprint": bank.bank_fingerprint, "items_sha256": bank.items_sha256},
    }
    if args.schedule_seed is not None:
        inventory["schedule_preview"] = write_schedule_preview(
            bank, args.schedule_seed, args.trajectories.split(",")
        )
    inventory["inventory_fingerprint"] = fingerprint(inventory)
    return bank, inventory


def write_schedule_preview(
    bank: StapleExerciseBank, seed: int, trajectories: list[str]
) -> dict[str, Any]:
    config = load_sampling_config(SAMPLING)
    sampler = ExogenousSubjectSampler(bank, config)
    documents = {}
    summary: dict[str, Any] = {
        "seed": seed,
        "sampling_config_fingerprint": config.fingerprint(),
    }
    for tid in trajectories:
        result = sampler.build(tid, seed)
        doc = schedule_document(result, config, bank.bank_fingerprint)
        documents[tid] = doc
        stats = exposure_statistics(result.plans, bank.eligible_subjects(), config.n_days)
        summary[tid] = {
            "schedule_fingerprint": doc["schedule_fingerprint"],
            "content_fingerprint": doc["content_fingerprint"],
            "reuse_events": len(result.reuse_events),
            "exposure": stats,
        }
    path = OUT / "schedule_preview_v1.json"
    path.write_text(canonical_json(documents) + "\n", "utf-8")
    summary["file_sha256"] = sha_file(path)
    return summary


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--schedule-seed", type=int, default=None)
    parser.add_argument("--trajectories", default="lp1-A-r1,lp1-D-r1")
    args = parser.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    bank, inventory = build(args)
    document = write_bank(bank, OUT)
    reloaded = load_bank(OUT, expected_fingerprint=document["bank_fingerprint"])
    require(reloaded.bank_fingerprint == bank.bank_fingerprint, "bank reload mismatch")
    (OUT / "inventory.json").write_text(
        json.dumps(inventory, ensure_ascii=False, indent=2, sort_keys=True) + "\n", "utf-8"
    )
    print("eligible subjects:", inventory["eligibility"]["n_eligible_subjects"])
    print("eligible items:", inventory["eligibility"]["eligible_items"])
    print("item exclusions:", inventory["eligibility"]["item_exclusions"])
    print("bank fingerprint:", bank.bank_fingerprint)
    print("inventory fingerprint:", inventory["inventory_fingerprint"])
    preview = inventory.get("schedule_preview")
    if preview:
        for tid, value in preview.items():
            if isinstance(value, dict) and "schedule_fingerprint" in value:
                print(tid, value["schedule_fingerprint"], value["content_fingerprint"])
    print("sha256(inventory.json):", sha_file(OUT / "inventory.json"))


if __name__ == "__main__":
    main()
