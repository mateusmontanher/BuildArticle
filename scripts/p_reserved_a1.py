"Prepare restricted A1 input batches offline. This script has no inference client."

from __future__ import annotations

import csv
import gzip
import json
import sqlite3
import sys
from contextlib import closing
from pathlib import Path

from p_experimental import read, restricted
from p_integrity import sha
from p_train import ROOT, dump

from buildarticle.data.c064.g2 import protocol as p2
from buildarticle.data.c064.g31 import taxonomy_v21
from buildarticle.data.c064.scale import batching, offline, protocol, runner


def main(run: Path, ingest: bool = False) -> None:
    authorization = read(run / "external_approval.json")
    inventory = read(run / "pt4_inventory.json")
    if (
        authorization["provider_model"] != "claude-haiku-5-5"
        or authorization["api_ceiling_usd"] != 0
        or authorization["inventory_sha256"] != sha(run / "pt4_inventory.json")
        or sha(run / "pt3_freeze.json") != inventory["pt3_sha256"]
    ):
        raise PermissionError("The recorded authorization does not cover this inventory")
    path = run / "project_test_preparation" / "observations.sqlite3"
    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)) as database:
        keys = {k for (k,) in database.execute("SELECT prompt_key FROM pending_prompts")}
    assert len(keys) == inventory["pending"]["distinct_A1_prompts"]
    source = ROOT / "data/processed/m1_1_c064_g1/slam/slam_prompt_inventory.csv.gz"
    units = {}
    with gzip.open(source, "rt", encoding="utf-8", newline="") as handle:
        for row in csv.DictReader(handle):
            key = row["prompt_key"]
            if key not in keys:
                continue
            assert (row["language"], row["direction"]) == ("es", "es_to_en")
            assert int(row["event_count_test"]) > 0
            units[key] = {
                "prompt_key": key,
                "language": "es",
                "original_prompt": row["original_prompt"],
                "provider_partition": "test",
            }
    assert units.keys() == keys
    folder = run / "reserved_attribution" / "a1"
    folder.mkdir(parents=True, exist_ok=ingest)
    store = offline.open_store(protocol.load_frozen(), path=folder / "store.sqlite")
    ordered = batching.order_keys(sorted(units), batching.phase_seed("A1"))
    store.seed_units(
        "A1",
        "primary",
        [
            {"prompt_key": key, "language": "es", "ordinal": i}
            for i, key in enumerate(ordered, start=1)
        ],
    )
    supervisor = runner.Supervisor(
        "A1",
        store,
        taxonomy_v21.load_frozen(),
        units,
        run_root=folder / "runs",
        manifest_fingerprint=sha(run / "external_approval.json"),
        reserved=frozenset(),
        record={
            "records": {
                "A1": {
                    "corpus": "slam",
                    "authorize_A1_SLAM": True,
                    "noncommercial_academic_purpose": True,
                    "required_attribution_preserved": True,
                    "external_processing_conditions_verified": True,
                    "provenance": {
                        "source": "Researcher approval in current conversation",
                        "statement": "Frozen reserved A1, Haiku subscription, USD 0 API",
                        "recorded_at": authorization["recorded_at_utc"],
                    },
                }
            }
        },
        checkpoint_dir=folder / "checkpoints",
    )
    plan = batching.plan_batches("A1", sorted(units), dict.fromkeys(units, "es"))
    if ingest:
        results = []
        with closing(sqlite3.connect(folder / "store.sqlite")) as db:
            batches = db.execute("SELECT batch_id, status FROM batches ORDER BY seq").fetchall()
            for bid, status in batches:
                directory = folder / "runs" / bid
                if status != "INFLIGHT" or not (directory / "output.jsonl").is_file():
                    continue
                actual = read(directory / "plan.json")
                rows = db.execute(
                    "SELECT u.prompt_key,a.attempt_id FROM attempts a "
                    "JOIN units u USING(unit_id) WHERE a.batch_id=?",
                    (bid,),
                ).fetchall()
                expected = {
                    runner.opaque_id(bid, key): {"prompt_key": key, "attempt_id": aid}
                    for key, aid in rows
                }
                inputs = (directory / "input.jsonl").read_text(encoding="utf-8")
                instructions = directory / "instructions.md"
                if (
                    actual["item_map"] != expected
                    or actual["batch_id"] != bid
                    or actual["phase"] != "A1"
                    or actual["pass_kind"] != "primary"
                    or actual["language"] != "es"
                    or actual["input_sha256"] != sha(directory / "input.jsonl")
                    or actual["instructions_sha256"] != sha(instructions)
                    or instructions.read_text(encoding="utf-8")
                    != runner.instructions_text("es", supervisor.taxonomy)
                ):
                    raise ValueError(f"A1 batch integrity mismatch: {bid}")
                expected_items = {
                    oid: p2.worker_item(oid, "es", units[row["prompt_key"]]["original_prompt"])
                    for oid, row in expected.items()
                }
                items = [json.loads(line) for line in inputs.splitlines()]
                outputs = [
                    json.loads(line)
                    for line in (directory / "output.jsonl")
                    .read_text(encoding="utf-8-sig")
                    .splitlines()
                ]
                if (
                    len(items) != len(expected_items)
                    or {item["item_id"]: item for item in items} != expected_items
                    or [item["item_id"] for item in outputs] != [item["item_id"] for item in items]
                ):
                    raise ValueError(f"A1 snapshot identity mismatch: {bid}")
                results.append(
                    supervisor.ingest_lines(
                        bid,
                        [json.dumps(item, ensure_ascii=False) for item in outputs],
                        observable_model="claude-haiku-5-5",
                        usage={
                            "api_spend_usd": 0,
                            "provenance": "researcher relay from Claude Code",
                            "output_sha256": sha(directory / "output.jsonl"),
                        },
                    )
                )
            fresh, retry = supervisor.pending()
            prepared = []
            if not supervisor.store.halted("A1"):
                for batch in plan:
                    keys_to_retry = [key for key in batch["members"] if key in retry]
                    if keys_to_retry:
                        info = supervisor.prepare(keys_to_retry)
                        prepared.append({"batch_id": info["batch_id"], "size": info["size"]})
            report = {
                "batches": results,
                "attempt_results": [
                    list(row)
                    for row in db.execute(
                        "SELECT batch_id,outcome,strict_ok,COUNT(*) FROM attempts GROUP BY 1,2,3"
                    )
                ],
                "retry_batches": prepared,
                "fresh": len(fresh),
                "statuses": dict(db.execute("SELECT status,COUNT(*) FROM units GROUP BY status")),
            }
        dump(run / f"a1_ingestion_{len(batches)}.json", report)
        print(json.dumps(report))
        return
    prepared = []
    for batch in plan:
        result = supervisor.prepare(list(batch["members"]))
        prepared.append({"batch_id": result["batch_id"], "size": result["size"]})
    assert sum(b["size"] for b in prepared) == len(keys)
    dump(
        run / "a1_preparation.json",
        {
            "staged": len(keys),
            "batches": prepared,
            "external_calls": 0,
            "execution_gate": "Claude Haiku 5.5 subscription route unavailable in this session",
        },
    )


if __name__ == "__main__":
    main(restricted(Path(sys.argv[1])), ingest=sys.argv[2:] == ["--ingest"])
