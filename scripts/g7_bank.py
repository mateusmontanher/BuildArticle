"""Reconcile the frozen source-only bank and produce provisional G7 bank axes."""

import csv
import gzip
import json
import sqlite3
from collections import Counter
from collections.abc import Iterator
from contextlib import closing
from typing import Any

from buildarticle.data.c064.g5.common import STORE
from buildarticle.data.c064.g6 import g67_inputs as frozen
from buildarticle.data.c064.g52r.baseline import fp
from buildarticle.data.c064.g52r.eligibility import semantic_fingerprint

ROOT = frozen.ROOT
REPORTS = ROOT / "data/reports"
MANIFESTS = ROOT / "data/manifests"
INDEX = ROOT / "data/processed/m1_1_c064_scale/final/restricted"
BASELINE = REPORTS / "c064_g7_canonical_baseline.json"
ADJECTIVE = "noun_phrase.attributive_adjective"
REVIEW_SLOTS = 5
INTRO_SLOTS = 3


def require(condition: bool, detail: str) -> None:
    if not condition:
        raise ValueError(detail)


def index_rows(phase: str, name: str) -> Iterator[dict[str, Any]]:
    with gzip.open(INDEX / f"{phase}_{name}_index.jsonl.gz", "rt", encoding="utf-8") as handle:
        for line in handle:
            yield json.loads(line)


def reconcile_index(
    db: sqlite3.Connection,
    phase: str,
    language: str,
    pinned: dict[str, Any],
    taxonomy_hash: str,
) -> tuple[dict[str, tuple[str, list[str]]], dict[str, str], int]:
    """Preserve canonical identities and overlay only frozen, validated annotations."""
    indexed: dict[str, tuple[str, list[str]]] = {}
    for row in index_rows(phase, "prompt_annotation"):
        key = row["prompt_key"]
        require(key not in indexed, f"{phase} repeated prompt key")
        require(
            row["prompt_language"] == language and row["taxonomy_sha256"] == taxonomy_hash,
            f"{phase} prompt language or taxonomy mismatch",
        )
        indexed[key] = row["classification_status"], sorted(row["all_tags"])
    current: dict[str, tuple[str, list[str]]] = {}
    record_hashes = []
    for key, raw, digest in db.execute(
        """
        SELECT u.prompt_key, k.record, k.output_fingerprint
        FROM units u JOIN cache k USING(cache_key)
        WHERE u.phase=? AND u.pass_kind='primary' AND u.status='VALIDATED'
        ORDER BY u.prompt_key
        """,
        (phase,),
    ):
        record = json.loads(raw)
        require(key not in current and fp(record) == digest, f"{phase} record mismatch")
        tags = sorted(subject["subject_id"] for subject in record["subjects"])
        require(len(tags) == len(set(tags)), f"{phase} duplicate subject in record")
        current[key] = record["status"], tags
        record_hashes.append([key, digest])
    require(current.keys() == indexed.keys(), f"{phase} canonical prompt coverage changed")
    require(
        len(current) == pinned["prompts"]
        and fp(sorted(record_hashes)) == pinned["record_fingerprint"]
        and fp([[key, *current[key]] for key in sorted(current)])
        == pinned["subject_set_fingerprint"],
        f"{phase} current records disagree with full G5.2-R fingerprints",
    )
    items: dict[str, str] = {}
    for row in index_rows(phase, "item_subject"):
        key, prompt = row["canonical_item_hash"], row["prompt_key"]
        require(key not in items and prompt in indexed, f"{phase} inconsistent item identity")
        require(
            (row["annotation_status"], sorted(row["all_tags"])) == indexed[prompt],
            f"{phase} archived prompt and item labels disagree",
        )
        items[key] = prompt
    require(set(items.values()) == current.keys(), f"{phase} item-to-prompt coverage mismatch")
    revisions = sum(indexed[key] != current[key] for key in current)
    return current, items, revisions


def joint_slots(keys_by_subject: dict[str, set[str]], unique_slots: int) -> int:
    """Test disjoint key assignment across the selected subjects without retaining a lesson."""
    owners: dict[str, tuple[str, int]] = {}
    ordered = {subject: sorted(keys) for subject, keys in keys_by_subject.items()}

    def assign(slot: tuple[str, int], seen: set[str]) -> bool:
        for key in ordered[slot[0]]:
            if key in seen:
                continue
            seen.add(key)
            if key not in owners or assign(owners[key], seen):
                owners[key] = slot
                return True
        return False

    for subject in sorted(ordered, key=lambda sid: (len(ordered[sid]), sid)):
        for slot_no in range(unique_slots):
            assign((subject, slot_no), set())
    return len(owners)


def bank_rows(
    subjects: dict[str, Any],
    current: dict[str, tuple[str, list[str]]],
    items: dict[str, str],
    shared: set[str],
    key_minimum: int,
) -> tuple[list[dict[str, Any]], dict[str, set[str]]]:
    keys: dict[str, set[str]] = {sid: set() for sid in subjects}
    single: Counter[str] = Counter()
    item_count: Counter[str] = Counter()
    for key, (_, tags) in current.items():
        for sid in tags:
            require(
                sid in keys and "en" in subjects[sid]["taxonomy"]["applicable_languages"],
                "A2 subject outside the applicable frozen vocabulary",
            )
            keys[sid].add(key)
        if len(tags) == 1:
            single[tags[0]] += 1
    for prompt in items.values():
        item_count.update(current[prompt][1])
    results = []
    for sid, row in sorted(subjects.items()):
        count = len(keys[sid])
        require(count == row["staple_validated_prompt_keys"], "A2 count diverges from G6.8")
        applicable = "en" in row["taxonomy"]["applicable_languages"]
        cross = row["crosswalk"]["cross_language_recommendation_candidate"]
        approved = sid != ADJECTIVE and (
            cross in {"yes", "yes_with_limitations"}
            or (cross == "conditional_on_corpus_support" and sid in shared)
        )
        flag = row["reliability"]["STAPLE"]
        bank = applicable and count >= key_minimum and flag != "SEMANTIC_REVIEW_REQUIRED"
        support = min(row["metrics"].values()) >= 30
        primary = support and row["preliminary"]["training"] == "CANDIDATE" and not row["np5"]
        exploratory = support and not primary and not row["np5"]
        evaluation = primary and row["preliminary"]["evaluation"] == "CANDIDATE"
        capacity = count >= REVIEW_SLOTS + INTRO_SLOTS
        usable = bank and approved and capacity
        if not applicable:
            bank_reason = "NOT_APPLICABLE"
        elif flag == "SEMANTIC_REVIEW_REQUIRED":
            bank_reason = "SEMANTIC_REVIEW_REQUIRED"
        elif count < key_minimum:
            bank_reason = "INSUFFICIENT_VALIDATED_KEYS"
        else:
            bank_reason = "VALIDATED_SOURCE_ONLY_KEY_SUPPORT"
        if sid == ADJECTIVE:
            demo_reason = "EXCLUDED_FROM_SHARED_VOCABULARY"
        elif not primary:
            demo_reason = "TRAIN_PRIMARY_REQUIRED"
        elif not approved:
            demo_reason = "APPROVED_CROSSWALK_REQUIRED"
        elif not usable:
            demo_reason = "USABLE_BANK_REQUIRED"
        else:
            demo_reason = "PROPOSED_SOURCE_ONLY_CAPACITY"
        results.append(
            {
                "subject_id": sid,
                "g52r_category": row["preliminary"]["category"],
                "language_applicable_en": int(applicable),
                "crosswalk_status": cross,
                "crosswalk_equivalence": row["crosswalk"]["equivalence_status"],
                "crosswalk_approved": int(approved),
                "staple_reliability": flag,
                "a2_questions_exist": int(count > 0),
                "a2_validated_prompt_keys": count,
                "a2_canonical_items": item_count[sid],
                "a2_single_label_keys": single[sid],
                "a2_multilabel_keys": count - single[sid],
                "a2_review_intro_distinct_key_capacity": int(capacity),
                "a2_review_intro_single_label_capacity": int(
                    single[sid] >= REVIEW_SLOTS + INTRO_SLOTS
                ),
                "TRAIN_PRIMARY": int(primary),
                "TRAIN_EXPLORATORY": int(exploratory),
                "BANK_AVAILABLE": int(bank),
                "DEMO_ELIGIBLE": int(primary and usable),
                "EVALUATION_CANDIDATE": int(evaluation),
                "demo_if_e30_amendment": int((primary or exploratory) and usable),
                "bank_reason": bank_reason,
                "demo_reason": demo_reason,
                "crosswalk_limitations": row["crosswalk"]["documented_limitations"],
            }
        )
    return results, keys


def main() -> None:
    baseline = frozen.read(BASELINE)
    closure = frozen.read(MANIFESTS / "c064_g68_closure_manifest.json")
    policy = frozen.read(MANIFESTS / "c064_g52r_preliminary_eligibility_policy_v1.json")
    require(
        baseline["g68_manifest"]
        == closure["manifest_fingerprint"]
        == frozen.digest({k: v for k, v in closure.items() if k != "manifest_fingerprint"}),
        "G6.8 manifest mismatch",
    )
    require(
        baseline["g52r_policy"]
        == policy["semantic_fingerprint"]["value"]
        == semantic_fingerprint(policy),
        "G5.2-R policy mismatch",
    )
    tax_manifest = frozen.read(frozen.TAXONOMY.with_name("taxonomy_manifest.json"))
    crosswalk = frozen.TAXONOMY.with_name("shared_subject_equivalence.csv")
    file_hashes = [obj for obj in tax_manifest.values() if isinstance(obj, dict)]
    (crosswalk_hash,) = [obj[crosswalk.name] for obj in file_hashes if crosswalk.name in obj]
    require(
        frozen.sha(crosswalk) == crosswalk_hash == baseline["crosswalk_sha256"],
        "frozen crosswalk mismatch",
    )
    taxonomy_hash = policy["dependencies"]["taxonomy"]["sha256"]
    require(
        frozen.sha(frozen.TAXONOMY)
        == taxonomy_hash
        == closure["protected_input_fingerprints"]["taxonomy"],
        "frozen taxonomy mismatch",
    )
    require(
        frozen.sha(STORE)
        == closure["protected_input_fingerprints"]["annotations"]
        == policy["dependencies"]["store_physical_sha256"],
        "frozen source-only store mismatch",
    )
    fingerprints = policy["dependencies"]["annotation_fingerprints"]
    with closing(frozen.ro(STORE)) as db:
        a1, a1_items, a1_revised = reconcile_index(
            db, "A1", "es", fingerprints["A1"], taxonomy_hash
        )
        a2, a2_items, a2_revised = reconcile_index(
            db, "A2", "en", fingerprints["A2"], taxonomy_hash
        )
    require(len(a2_items) == len(a2), "A2 item-to-prompt mapping is no longer one-to-one")
    thresholds = policy["thresholds"]
    require(
        [
            thresholds[key]
            for key in (
                "min_students",
                "min_exposures_per_student",
                "min_active_days",
                "min_staple_exercises",
            )
        ]
        == [100, 5, 3, 25],
        "unexpected frozen scenario B thresholds",
    )
    rows, keys = bank_rows(
        baseline["subjects"],
        a2,
        a2_items,
        set(policy["lists"]["shared_candidates"]),
        thresholds["min_staple_exercises"],
    )
    require(len(rows) == 38, "unexpected taxonomy cardinality")
    with (REPORTS / "c064_g7_bank_compatibility.csv").open(
        "w", encoding="utf-8", newline=""
    ) as out:
        writer = csv.DictWriter(out, fieldnames=list(rows[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    print("A1 prompt/item/revised_label_sets:", len(a1), len(a1_items), a1_revised)
    print("A2 prompt/item/revised_label_sets:", len(a2), len(a2_items), a2_revised)
    for name in (
        "TRAIN_PRIMARY",
        "TRAIN_EXPLORATORY",
        "BANK_AVAILABLE",
        "DEMO_ELIGIBLE",
        "EVALUATION_CANDIDATE",
        "demo_if_e30_amendment",
    ):
        print(name, sum(row[name] for row in rows))
    for name in ("DEMO_ELIGIBLE", "demo_if_e30_amendment"):
        group = {row["subject_id"]: keys[row["subject_id"]] for row in rows if row[name]}
        slots = REVIEW_SLOTS + INTRO_SLOTS
        print(name, "joint assignable/required:", joint_slots(group, slots), slots * len(group))
        print(name, "unique key coverage:", len(set().union(*group.values())), "/", len(a2))
    print(
        "bank subjects below 8 singleton keys:",
        [
            row["subject_id"]
            for row in rows
            if row["BANK_AVAILABLE"] and not row["a2_review_intro_single_label_capacity"]
        ],
    )
    print("A2 distinct keys present:", len(set().union(*keys.values())))
    print(
        "Archived physical SHA-256:",
        {
            f"{phase}_{name}": frozen.sha(INDEX / f"{phase}_{name}_index.jsonl.gz")
            for phase in ("A1", "A2")
            for name in ("prompt_annotation", "item_subject")
        },
    )


if __name__ == "__main__":
    main()
