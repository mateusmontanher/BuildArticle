"Stage the authorized reserved G6.6 queue with the frozen V0 batch producer."

from __future__ import annotations

import pickle
import sys
from pathlib import Path
from typing import Any

import v0_attribution as driver
from p_experimental import read, restricted
from p_integrity import sha
from p_train import ROOT, dump


def main(run: Path, batch_ids: list[str]) -> None:
    folder = run / "reserved_attribution" / "g66"
    evidence = read(run / "g66_inventory.json")
    approval_path = run / "external_approval.json"
    approval = read(approval_path)
    if (
        evidence["external_approval_sha256"] != sha(approval_path)
        or approval["inventory_sha256"] != sha(run / "pt4_inventory.json")
        or sha(folder / "patterns.pkl") != evidence["patterns_sha256"]
        or approval["provider_model"] != "claude-haiku-5-5"
        or approval["api_ceiling_usd"] != 0
    ):
        raise PermissionError("Reserved G6.6 approval or inventory mismatch")
    driver.OUT = folder
    driver.G66_DIR = folder
    driver.PATTERNS = folder / "patterns.pkl"
    driver.SELECTION = folder / "selection.json"
    driver.RUNS = folder / "runs"
    driver.LEDGER = folder / "ledger_production.sqlite3"
    driver.CANARY = folder / "ledger_canary.sqlite3"
    driver.PROTOCOL = folder / "protocol.json"
    driver.SEED = "pt4-reserved-attribution-20261129"
    with driver.PATTERNS.open("rb") as handle:
        patterns = pickle.load(handle)
    if len(patterns) != evidence["patterns"]:
        raise ValueError("Reserved inventory does not match the staged patterns")
    order = sorted(patterns, key=lambda key: driver._h(driver.SEED, "dispatch", key))
    if batch_ids:
        prepared = read(run / "g66_preparation.json")
        manifest = {batch["batch_id"]: batch for batch in prepared["batches"]}
        frozen = read(driver.PROTOCOL)
        protocol = frozen["protocol"]
        if (
            driver._canonical_fp(protocol) != frozen["fingerprint"]
            or protocol["authorization_fingerprint"] != sha(approval_path)
            or protocol["selection_sha256"] != sha(driver.SELECTION)
            or protocol["pt3_sha256"] != sha(run / "pt3_freeze.json")
        ):
            raise ValueError("Reserved G6.6 protocol mismatch")
        hashes = {}
        for bid in batch_ids:
            directory = driver.RUNS / bid
            for name, digest in manifest[bid]["sha256"].items():
                if sha(directory / name) != digest:
                    raise ValueError(f"Prepared artifact changed: {bid}/{name}")
            hashes[bid] = sha(directory / "output.jsonl")
        results = []
        for bid in batch_ids:
            result = driver._ingest(bid)
            results.append(result)
            if result["halt"]:
                break
        status = driver.g66_status(write=False)
        canary = status["canary"]
        halt = next((r["halt"] for r in results if r["halt"]), None)
        if canary.get("patterns", 0) >= 10 and (canary["abstain_agreement"] or 0) < 0.90:
            halt = "Canary ABSTAIN agreement below 90%"
        report = {
            "outputs_sha256": hashes,
            "results": results,
            "status": status,
            "halt": halt,
            "model_reported_by_researcher": "claude-haiku-5-5",
            "api_spend_usd_reported": 0,
        }
        dump(run / f"g66_ingestion_{status['batches_ingested']:03d}.json", report)
        print(report)
        return
    dump(driver.SELECTION, {"seed": driver.SEED, "patterns": order})
    frozen = read(ROOT / "data/manifests/v0_g66_execution_protocol.json")
    if driver._canonical_fp(frozen["protocol"]) != frozen["fingerprint"]:
        raise ValueError("Frozen G6.6 protocol changed")
    protocol = frozen["protocol"] | {
        "population": f"PROJECT_TEST, {len(order)} missing patterns after A1",
        "namespace": "reserved_attribution/g66",
        "authorization_fingerprint": sha(approval_path),
        "selection_sha256": sha(driver.SELECTION),
        "pt3_sha256": sha(run / "pt3_freeze.json"),
    }
    dump(
        driver.PROTOCOL,
        {"status": "FROZEN", "protocol": protocol, "fingerprint": driver._canonical_fp(protocol)},
    )

    def authorize() -> None:
        if protocol["authorization_fingerprint"] != sha(approval_path):
            raise PermissionError("Reserved G6.6 authorization changed")

    batches = driver.g66_prepare(len(order), authorize=authorize)
    aggregate: list[dict[str, Any]] = []
    for batch in batches:
        path = driver.RUNS / batch["batch_id"]
        aggregate.append(
            {
                "batch_id": batch["batch_id"],
                "items": batch["items"],
                "canary": batch["canary"],
                "sha256": {
                    name: sha(path / name)
                    for name in ("input.jsonl", "instructions.md", "plan.json")
                },
            }
        )
    if sum(b["items"] - b["canary"] for b in aggregate) != len(order):
        raise ValueError("Prepared G6.6 queue does not cover the reserved inventory")
    dump(
        run / "g66_preparation.json",
        {"patterns": len(order), "batches": aggregate, "external_calls": 0},
    )
    print(len(order), len(aggregate), sum(b["canary"] for b in aggregate))


if __name__ == "__main__":
    main(restricted(Path(sys.argv[1])), sys.argv[2:])
