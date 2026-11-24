"""Offline preparation: freeze protocol, reconcile inventories, plan batches, freeze the A2 monitoring design,
create the unfilled authorisation record, seed the production ledger and write the pre-execution production manifest.

Nothing here transmits corpus text. Plans and the ledger hold prompt keys (text hashes) only.
"""

import json
from pathlib import Path
from typing import Any

from buildarticle.data.c064.g1.identity import canonical_json
from buildarticle.data.c064.g3 import classifier as clf3
from buildarticle.data.c064.scale import authorisation as auth
from buildarticle.data.c064.scale import batching, inventory, monitoring, verify
from buildarticle.data.c064.scale import common as c
from buildarticle.data.c064.scale import protocol as proto
from buildarticle.data.c064.scale import store as st

STORE_PATH = c.OUT / "production" / "production_store.sqlite"
PLANS = c.OUT / "plans"
RUNS = c.OUT / "runs"
MANIFEST_VERSION = "c064-scale-production-manifest-v1"


def fp(obj: Any) -> str:
    return c.sha256_text(canonical_json(obj))


def make_identity(protocol_doc: dict[str, Any]) -> st.Identity:
    return st.Identity(
        taxonomy_sha256=c.V21_SHA256,
        protocol_fingerprint=protocol_doc["production_protocol_fingerprint"],
        output_schema_sha256=proto.output_schema_sha256(),
        model_identifier=clf3.REQUESTED_MODEL["model_identifier_for_cache"],
    )


def open_store(
    protocol_doc: dict[str, Any] | None = None, path: Path = STORE_PATH
) -> st.ProductionStore:
    doc = protocol_doc or proto.load_frozen()
    budgets = {k: doc["execution_budgets"][k] for k in ("A1", "A2")}
    return st.ProductionStore(path, make_identity(doc), budgets)


def plans_for(units_a1: list[dict[str, str]], units_a2: list[dict[str, str]]) -> dict[str, Any]:
    """Batch plans (prompt keys only) and the frozen A2 monitored sample."""
    sample = monitoring.select_sample(units_a2)
    lang = {u["prompt_key"]: u["language"] for u in [*units_a1, *units_a2]}
    a1 = batching.plan_batches("A1", [u["prompt_key"] for u in units_a1], lang)
    a2 = batching.plan_batches("A2", [u["prompt_key"] for u in units_a2], lang, first_batch=sample)
    mon = batching.plan_batches(
        "A2", sample, lang, pass_kind="monitor", seed=monitoring.SAMPLE_SEED + "|pass2"
    )
    return {"A1": a1, "A2": a2, "A2_monitor": mon, "A2_monitor_sample": sample}


def prepare_offline() -> dict[str, Any]:
    base = verify.baseline()
    if not base["all_ok"]:
        raise RuntimeError(f"baseline verification failed: {base['checks']}")
    rec = inventory.reconcile()
    units_a1 = inventory.phase_units("A1")
    units_a2 = inventory.phase_units("A2")
    proto_res = proto.freeze(len(units_a1), len(units_a2))
    doc = proto.load_frozen()
    plans = plans_for(units_a1, units_a2)
    reserved = inventory.reserved_prompt_keys()
    a1_keys = {u["prompt_key"] for u in units_a1}
    if reserved & a1_keys:
        raise RuntimeError("reserved prompts leaked into the A1 inventory")
    plan_files = {
        "A1_batch_plan.json": plans["A1"],
        "A2_batch_plan.json": plans["A2"],
        "A2_monitor_pass2_plan.json": plans["A2_monitor"],
        "A2_monitor_sample.json": {
            "seed": monitoring.SAMPLE_SEED,
            "n": monitoring.SAMPLE_SIZE,
            "selection": "provider training partition; ascending SHA-256 of '<seed>|<prompt_key>'",
            "prompt_keys": plans["A2_monitor_sample"],
            "criteria": monitoring.CRITERIA,
            "criteria_fingerprint": monitoring.criteria_fingerprint(),
            "frozen_before_inference": True,
        },
    }
    for name, obj in plan_files.items():
        p = PLANS / name
        text = json.dumps(obj, indent=1, sort_keys=True) + "\n"
        if p.exists() and p.read_text(encoding="utf-8") != text:
            raise FileExistsError(f"{p} is frozen and differs")
        c.write_text(p, text)
    auth.ensure_template()
    store = open_store(doc)
    seeded = {
        "A1": store.seed_units(
            "A1",
            "primary",
            [
                {"prompt_key": u["prompt_key"], "language": u["language"], "ordinal": i}
                for i, u in enumerate(_ordered(plans["A1"], units_a1))
            ],
        ),
        "A2": store.seed_units(
            "A2",
            "primary",
            [
                {"prompt_key": u["prompt_key"], "language": u["language"], "ordinal": i}
                for i, u in enumerate(_ordered(plans["A2"], units_a2))
            ],
        ),
        "A2_monitor": store.seed_units(
            "A2",
            "monitor",
            [
                {"prompt_key": k, "language": "en", "ordinal": i}
                for i, k in enumerate(plans["A2_monitor_sample"])
            ],
        ),
    }
    manifest = production_manifest(doc, rec, plans, units_a1, units_a2, reserved)
    mp = c.OUT / "production" / "production_manifest_preexecution.json"
    text = json.dumps(manifest, indent=2, sort_keys=True) + "\n"
    if (
        mp.exists()
        and json.loads(mp.read_text(encoding="utf-8"))["production_manifest_fingerprint"]
        != manifest["production_manifest_fingerprint"]
    ):
        raise FileExistsError("pre-execution manifest is frozen and differs")
    c.write_text(mp, text)
    c.log_event(
        "p5_manifests_frozen",
        manifest_fingerprint=manifest["production_manifest_fingerprint"],
        corpus_text_transmitted=0,
    )
    return {
        "baseline": base["checks"],
        "protocol": proto_res,
        "reconciliation": rec,
        "seeded_units": seeded,
        "manifest_fingerprint": manifest["production_manifest_fingerprint"],
        "authorisation": auth.status(),
    }


def _ordered(plan: list[dict[str, Any]], units: list[dict[str, str]]) -> list[dict[str, str]]:
    by = {u["prompt_key"]: u for u in units}
    return [by[k] for b in plan for k in b["members"]]


def production_manifest(
    doc: dict[str, Any],
    rec: dict[str, Any],
    plans: dict[str, Any],
    units_a1: list[dict[str, str]],
    units_a2: list[dict[str, str]],
    reserved: frozenset[str],
) -> dict[str, Any]:
    """Semantic (deterministic) manifest; volatile execution state lives outside ``semantic``."""
    semantic = {
        "manifest_version": MANIFEST_VERSION,
        "base_git_commit": c.G31_COMMIT,
        "g1_semantic_fingerprint": c.G1_FINGERPRINT,
        "taxonomy_version": c.V21_VERSION,
        "taxonomy_sha256": c.V21_SHA256,
        "validated_baseline_protocol": {
            "stage": "G3.1-FC",
            "classification_protocol_sha256": c.G31_PROTOCOL_SHA256,
            "validation_manifest_sha256": c.G31_VALIDATION_MANIFEST_FP,
        },
        "production_protocol_fingerprint": doc["production_protocol_fingerprint"],
        "semantic_contract_sha256": doc["semantic_contract_sha256"],
        "output_schema_fingerprint": proto.output_schema_sha256(),
        "model_configuration": {
            "requested_model": clf3.REQUESTED_MODEL["requested_model"],
            "requested_alias": clf3.REQUESTED_MODEL["requested_alias"],
            "execution_mechanism": clf3.REQUESTED_MODEL["execution_mechanism"],
            "model_identifier_for_cache": clf3.REQUESTED_MODEL["model_identifier_for_cache"],
            "verification_limitation": "the harness exposes no verified model version; only the alias request and the worker's self-declaration are recorded",
        },
        "phase_A1_inventory": {
            "dataset": "SLAM",
            "release": "20190204",
            "track": "en_es",
            "direction": "es_to_en",
            "unique_training_present_prompts": len(units_a1),
            "prompt_key_set_sha256": fp(sorted(u["prompt_key"] for u in units_a1)),
            "reconciliation": rec["actual"]["A1"],
        },
        "phase_A2_inventory": {
            "dataset": "STAPLE",
            "release": "2020",
            "subset": "en_pt",
            "direction": "en_to_pt",
            "unique_prompts": len(units_a2),
            "prompt_key_set_sha256": fp(sorted(u["prompt_key"] for u in units_a2)),
            "reconciliation": rec["actual"]["A2"],
        },
        "phase_B_status": {
            "status": "DEFERRED",
            "reserved_only_prompts": len(reserved),
            "classified": 0,
            "reserved_prompt_key_set_sha256": fp(sorted(reserved)),
        },
        "sampling_and_monitoring_policy": {
            "seed": monitoring.SAMPLE_SEED,
            "sample_keys_sha256": fp(plans["A2_monitor_sample"]),
            "criteria_fingerprint": monitoring.criteria_fingerprint(),
        },
        "batching_policy": doc["batching_production"],
        "retry_policy": doc["retry_policy_production"],
        "execution_budget": doc["execution_budgets"],
        "batch_plan_fingerprints": {
            "A1": fp([b["batch_id"] for b in plans["A1"]]),
            "A2": fp([b["batch_id"] for b in plans["A2"]]),
            "A2_monitor": fp([b["batch_id"] for b in plans["A2_monitor"]]),
        },
        "expected_primary_batches": {"A1": len(plans["A1"]), "A2": len(plans["A2"])},
    }
    return {
        "production_manifest_fingerprint": fp(semantic),
        "semantic": semantic,
        "execution_state": {
            "stage": "pre-execution",
            "note": "volatile operational state (authorisation, counts, QA) is recorded outside the semantic fingerprint",
            "authorisation": auth.status(),
        },
    }
