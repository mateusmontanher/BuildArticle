"""Independent recomputation of the pre-execution quantities (stdlib only; shares NO code with the scale package).

    python independent_recompute.py <repo_root> <out.csv>

Needs the restricted local G1 artefacts. It opens only the prompt inventories, the training-events file (ids; it has no
outcome columns) and the STAPLE bank (counts only); it never opens the outcomes file. It re-derives the inventory
counts, the budget arithmetic, the batch counts, the A2 monitoring sample and the key-set fingerprints from scratch and
compares them with what the production manifest, protocol and plans report.
"""

import csv
import gzip
import hashlib
import json
import sys
from pathlib import Path


def sha(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def canon(obj: object) -> str:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def ceil20(n: int) -> int:
    """Exact integer ceiling of 5 percent."""
    return -(-n // 20)


def show(value: object) -> object:
    return (
        value
        if not isinstance(value, list)
        else f"list[{len(value)}] sha256={sha(canon(value))[:16]}"
    )


def rows(path: Path) -> list[dict[str, str]]:
    with gzip.open(path, "rt", encoding="utf-8", newline="") as fh:
        return list(csv.DictReader(fh))


def main(root: Path, out: Path) -> int:
    g1 = root / "data/processed/m1_1_c064_g1"
    sc = root / "data/processed/m1_1_c064_scale"
    manifest = json.loads(
        (sc / "production/production_manifest_preexecution.json").read_text(encoding="utf-8")
    )
    sem = manifest["semantic"]
    proto = json.loads(
        (root / "configs/c064/scale/production_protocol.json").read_text(encoding="utf-8")
    )

    slam = rows(g1 / "slam/slam_prompt_inventory.csv.gz")
    keys_in_train: set[str] = set()
    items: set[str] = set()
    students: set[str] = set()
    events = 0
    with gzip.open(
        g1 / "slam/events/slam_events_train.csv.gz", "rt", encoding="utf-8", newline=""
    ) as fh:
        for r in csv.DictReader(fh):
            events += 1
            keys_in_train.add(r["prompt_key"])
            items.add(r["canonical_item_hash"])
            students.add(r["student_id"])
    all_slam = {r["prompt_key"] for r in slam}
    reserved = all_slam - keys_in_train
    staple = rows(g1 / "staple/staple_prompt_inventory.csv.gz")
    bank_items: set[str] = set()
    bank_prompts: set[str] = set()
    translations = 0
    with gzip.open(g1 / "staple/staple_en_pt_exercise_bank.jsonl.gz", "rt", encoding="utf-8") as fh:
        for line in fh:
            d = json.loads(line)
            bank_items.add(d["canonical_exercise_id"])
            bank_prompts.add(d["prompt_key"])
            translations += len(d["accepted_translations"])
    staple_keys = sorted(r["prompt_key"] for r in staple)
    train_keys = [r["prompt_key"] for r in staple if "partitions=train" in r["source_provenance"]]

    def batches(n: int, size: int = 25) -> int:
        return -(-n // size)

    seed = "c064-scale-a2-monitor-v1"
    sample = sorted(train_keys, key=lambda k: sha(f"{seed}|{k}"))[:25]
    plan_a2 = json.loads((sc / "plans/A2_batch_plan.json").read_text(encoding="utf-8"))
    plan_a1 = json.loads((sc / "plans/A1_batch_plan.json").read_text(encoding="utf-8"))
    mon = json.loads((sc / "plans/A2_monitor_sample.json").read_text(encoding="utf-8"))
    a1_seed = "c064-scale-v1|A1|primary"
    a1_order = sorted(keys_in_train, key=lambda k: sha(f"{a1_seed}|{k}"))
    a1_first = a1_order[:25]
    b = proto["execution_budgets"]
    checks: list[tuple[str, object, object]] = [
        (
            "A1 unique training-present prompts",
            sem["phase_A1_inventory"]["unique_training_present_prompts"],
            len(keys_in_train),
        ),
        (
            "A1 prompt inventory eligible (event_count_train>0)",
            sem["phase_A1_inventory"]["reconciliation"]["unique_prompts"],
            sum(int(r["event_count_train"]) > 0 for r in slam),
        ),
        (
            "A1 canonical exercises in training",
            sem["phase_A1_inventory"]["reconciliation"]["canonical_exercises"],
            len(items),
        ),
        (
            "A1 historical training events",
            sem["phase_A1_inventory"]["reconciliation"]["events"],
            events,
        ),
        (
            "A1 training students",
            sem["phase_A1_inventory"]["reconciliation"]["students"],
            len(students),
        ),
        (
            "Phase B reserved-only prompts (never classified)",
            sem["phase_B_status"]["reserved_only_prompts"],
            len(reserved),
        ),
        (
            "A1 key-set sha256",
            sem["phase_A1_inventory"]["prompt_key_set_sha256"],
            sha(canon(sorted(keys_in_train))),
        ),
        (
            "A1 reserved keys absent from every A1 batch",
            True,
            not (reserved & {k for bt in plan_a1 for k in bt["members"]}),
        ),
        ("A1 planned primary batches", len(plan_a1), batches(len(keys_in_train))),
        ("A1 first (canary) batch members", plan_a1[0]["members"], a1_first),
        ("A2 unique prompts", sem["phase_A2_inventory"]["unique_prompts"], len(staple_keys)),
        (
            "A2 canonical exercises",
            sem["phase_A2_inventory"]["reconciliation"]["canonical_exercises"],
            len(bank_items),
        ),
        (
            "A2 accepted translations (sum over bank)",
            sem["phase_A2_inventory"]["reconciliation"]["accepted_translations"],
            translations,
        ),
        ("A2 bank prompts equal inventory prompts", True, bank_prompts == set(staple_keys)),
        (
            "A2 key-set sha256",
            sem["phase_A2_inventory"]["prompt_key_set_sha256"],
            sha(canon(staple_keys)),
        ),
        ("A2 provider-train partition prompts", 4000, len(train_keys)),
        ("A2 planned primary batches", len(plan_a2), batches(len(staple_keys))),
        ("A2 monitoring sample (25 train prompts)", mon["prompt_keys"], sample),
        ("A2 first batch equals the monitoring sample", plan_a2[0]["members"], sample),
        ("A1 primary budget", b["A1"]["primary_outputs"], len(keys_in_train)),
        (
            "A1 retry ceiling (5% ceil)",
            b["A1"]["maximum_technical_retry_outputs"],
            ceil20(len(keys_in_train)),
        ),
        (
            "A1 maximum requested outputs",
            b["A1"]["maximum_requested_outputs"],
            len(keys_in_train) + ceil20(len(keys_in_train)),
        ),
        (
            "A2 retry ceiling (5% ceil)",
            b["A2"]["maximum_technical_retry_outputs"],
            ceil20(len(staple_keys)),
        ),
        (
            "A2 maximum requested outputs",
            b["A2"]["maximum_requested_outputs"],
            len(staple_keys) + 25 + ceil20(len(staple_keys)),
        ),
        (
            "Combined absolute maximum requested outputs",
            b["combined"]["absolute_maximum_requested_outputs"],
            len(keys_in_train)
            + ceil20(len(keys_in_train))
            + len(staple_keys)
            + 25
            + ceil20(len(staple_keys)),
        ),
    ]
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("w", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh, lineterminator="\n")
        w.writerow(["metric", "reported", "independently_recomputed", "match"])
        for name, rep, ind in checks:
            w.writerow([name, show(rep), show(ind), rep == ind])
    bad = [n for n, rep, ind in checks if rep != ind]
    print(f"{len(checks) - len(bad)}/{len(checks)} independently recomputed quantities match")
    for n in bad:
        print(" MISMATCH:", n)
    return 0 if not bad else 1


if __name__ == "__main__":
    raise SystemExit(main(Path(sys.argv[1]), Path(sys.argv[2])))
