"PT4 restricted cache inventory using the existing V0 contracts and authorization."

from __future__ import annotations

import gzip
import hashlib
import math
import pickle
import sqlite3
import sys
from collections import Counter
from contextlib import closing
from dataclasses import asdict
from pathlib import Path

from p_experimental import FULL_SHA, PROTOCOL, read, restricted, verify_full
from p_integrity import sha
from p_online_validation import UNIT
from p_train import ROOT, dump
from v0_freeze_manifest import a1_logical

from buildarticle.data.c064 import outcome_guard
from buildarticle.data.c2 import access as c2
from buildarticle.data.v0 import access, contract, materialize, observations


def g66_batch_count(patterns: int) -> int:
    batches = math.ceil(patterns / 25)
    while batches * 25 - batches // 10 < patterns:
        batches += 1
    return batches


def prepare(run: Path, *, after_a1: bool = False, final: bool = False) -> None:
    manifest = run / "pt3_freeze.json"
    digest = sha(manifest)
    freeze = read(manifest)
    authorization = read(run / "approval.json")
    if (
        (run / "pt3_freeze.sha256").read_text(encoding="ascii").strip() != digest
        or freeze.get("version") != "pt3-freeze-v1"
        or freeze.get("full_sha256") != FULL_SHA
        or freeze.get("protocol_sha256") != sha(PROTOCOL)
        or freeze.get("unit") != UNIT
        or freeze.get("project_test_access_at_freeze") is not False
        or freeze.get("post_freeze_local_test_authorized") is not True
        or freeze.get("approval_sha256") != sha(run / "approval.json")
        or freeze.get("approval") != authorization
        or authorization.get("local_reserved_processing") != "AUTHORIZED"
    ):
        raise PermissionError("Reserved access requires a fingerprinted authorized PT3 freeze")
    verify_full()
    for arm, checkpoint in freeze["checkpoints"].items():
        if arm != "FULL" and sha(run / checkpoint["path"]) != checkpoint["sha256"]:
            raise ValueError(f"Frozen checkpoint changed: {arm}")
    for name, expected in freeze["evidence"].items():
        if sha(run / name) != expected:
            raise ValueError(f"Frozen evidence changed: {name}")
    pinned = access.verify_pinned()
    c2.verify_contracts()
    parameters = access.load_frozen_parameters(verify_store=False)
    baseline = read(ROOT / "data/manifests/v0_validation_manifest_v1.json")
    attribution = baseline["attribution"]
    a1_cache = ROOT / access.V0_A1_STORE
    if a1_logical(a1_cache) != attribution["a1_v0_store"]:
        raise ValueError("Frozen V0 A1 cache disagrees with closure")
    v0_outputs = access.load_v0_attributions()
    if (
        v0_outputs.patterns_sha256 != attribution["g66_v0_patterns_sha256"]
        or v0_outputs.ledger_sha256 != attribution["g66_v0_ledger_sha256"]
    ):
        raise ValueError("Frozen V0 G6.6 cache disagrees with closure")
    annotations = access.load_a1_annotations(include_validation=True)
    a1_quarantined = access.load_v0_a1_quarantined()
    external = read(run / "external_approval.json") if after_a1 or final else None
    if external:
        if (
            external["inventory_sha256"] != sha(run / "pt4_inventory.json")
            or external["provider_model"] != "claude-haiku-5-5"
            or external["api_ceiling_usd"] != 0
        ):
            raise PermissionError("G6.6 requires its recorded approval")
        store = run / "reserved_attribution" / "a1" / "store.sqlite"
        with closing(sqlite3.connect(store.resolve().as_uri() + "?mode=ro", uri=True)) as db:
            reserved = access._a1_records(db, "RESERVED_A1")
            quarantined = {
                key
                for (key,) in db.execute("SELECT prompt_key FROM units WHERE status='QUARANTINED'")
            }
        expected = read(run / "pt4_inventory.json")["pending"]["distinct_A1_prompts"]
        if len(reserved) + len(quarantined) != expected or reserved.keys() & annotations.keys():
            raise ValueError("Reserved A1 is incomplete or overlaps previously frozen annotations")
        annotations.update(reserved)
        a1_quarantined |= quarantined
    with closing(access.open_g67()) as g67:
        cache = access.load_pattern_cache(g67)
    test_index = ROOT / contract.G1_TEST_EVENTS
    g1 = read(ROOT / "data/manifests/c064_g1_selection_manifest.json")
    sealed = g1["artifact_semantic_fingerprints"]["slam_events_test"]
    with gzip.open(test_index, "rb") as stream:
        index_semantic_sha = hashlib.sha256(stream.read()).hexdigest()
    if index_semantic_sha != sealed["semantic_sha256"]:
        raise ValueError("Reserved G1 index differs from its frozen semantic fingerprint")
    population = access._load_index(ROOT, "test", test_index)
    if len(population.events) != sealed["rows"]:
        raise ValueError("Reserved G1 index attempt count differs from its frozen fingerprint")
    auth = access.Authorization(True, False, False, True, digest, authorization)
    p30 = c2.load_p30()
    inp = access.VerifiedInputs(auth, pinned, parameters, p30, access.load_np5(), population)
    outputs = dict(v0_outputs.outputs)
    quarantined_patterns = v0_outputs.quarantined
    if final:
        closure = read(run / "g66_external_closure.json")
        folder = run / "reserved_attribution" / "g66"
        status = closure["status"]
        protocol = read(folder / "protocol.json")
        inventory = read(run / "g66_inventory.json")
        if (
            closure["halt"]
            or status["pending"]
            or status["totals"]["in_flight"]
            or status["batches_ingested"] != status["batches_prepared"]
            or status["protocol_fingerprint"] != protocol["fingerprint"]
            or sha(folder / "patterns.pkl") != inventory["patterns_sha256"]
            or status["selection_patterns"] != inventory["patterns"]
        ):
            raise ValueError("Reserved G6.6 has not closed")
        reserved_g66 = access.load_v0_attributions(
            directory=folder, reported_model="claude-haiku-5-5"
        )
        if (
            len(reserved_g66.outputs) != status["validated"]
            or len(reserved_g66.quarantined) != status["quarantined"]
            or reserved_g66.outputs.keys() & outputs.keys()
            or len(reserved_g66.outputs) + len(reserved_g66.quarantined) != inventory["patterns"]
        ):
            raise ValueError("Reserved G6.6 ledger differs from closure")
        outputs.update(reserved_g66.outputs)
        quarantined_patterns |= reserved_g66.quarantined
    with outcome_guard.outcome_audit():
        obs = observations.build_observations(
            access.iter_validation_events(population),
            population.events,
            annotations,
            cache,
            frozenset(p30),
            inp.np5,
            parameters.negative_duration_fill,
            attributions=outputs,
            quarantined=quarantined_patterns,
            a1_quarantined=a1_quarantined,
            keep_patterns=after_a1,
        )
    if after_a1:
        patterns = obs.pattern_objects
        ceiling = read(run / "pt4_inventory.json")["pending"]["G66_patterns_upper_bound_before_A1"]
        if len(patterns) > ceiling or obs.pending_prompts:
            raise ValueError("Inventory exceeds the approved G6.6 scope or A1 is unresolved")
        folder = run / "reserved_attribution" / "g66"
        folder.mkdir(parents=True, exist_ok=True)
        with (folder / "patterns.pkl").open("xb") as handle:
            pickle.dump(patterns, handle)
        dump(
            run / "g66_inventory.json",
            {
                "patterns": len(patterns),
                "attempts": obs.counts["pending_semantic_events"],
                "new_a1_validated": len(reserved),
                "new_a1_quarantined": len(quarantined),
                "patterns_sha256": sha(folder / "patterns.pkl"),
                "external_approval_sha256": sha(run / "external_approval.json"),
            },
        )
        return
    target = run / ("project_test_final" if final else "project_test_preparation")
    sources = {"test_index_sha256": sha(test_index), "pt3_sha256": digest}
    result = materialize.publish(
        target,
        lambda staging: materialize.build(
            staging, inp, obs, annotations, sources, partition="PROJECT_TEST"
        ),
    )
    source_n = obs.counts["pending_source_prompts"]
    pattern_n = obs.counts["pending_semantic_patterns"]
    pattern_ceiling = pattern_n + obs.counts["pending_source_events"]
    cohorts = Counter(m.provider for m in population.events.values())
    dump(
        run / ("pt4_final_inventory.json" if final else "pt4_inventory.json"),
        {
            "project_partition": "PROJECT_TEST",
            "students": len(population.students),
            "attempts_by_provider_split": dict(cohorts),
            "pt3_sha256": digest,
            "model_preprocessing": {"m": 10, "h": 1, "training_only": parameters.document()},
            "store": asdict(result),
            "authorized_local": True,
            "external_calls": 0,
            "external_inference_authorized": False,
            "pending": {
                "distinct_A1_prompts": source_n,
                "A1_batches_at_25": math.ceil(source_n / 25),
                "distinct_G66_patterns_initial": pattern_n,
                "G66_initial_batches_at_25": g66_batch_count(pattern_n),
                "G66_patterns_upper_bound_before_A1": pattern_ceiling,
                "G66_batches_upper_bound_before_A1": g66_batch_count(pattern_ceiling),
                "G66_canary_schedule": "one reserved slot every tenth batch; retries additional",
                "A1": "frozen A1 source-only Spanish prompts and frozen taxonomy; no outcomes",
                "G66": "frozen G6.6 minimized pattern with token labels and candidate subjects",
                "provider": "Claude Code native subscription agent claude-haiku-5-5",
                "cost": "Prior native subscription protocol used USD 0 incremental API cost; "
                "availability, permissions and cost for these batches require confirmation.",
                "qualification": "Additional G6.6 patterns are unknown until A1 completion.",
            },
            "final_experiments_allowed": result.status == "COMPLETE",
        },
    )
    print(result.status, len(population.students), len(population.events), source_n, pattern_n)


if __name__ == "__main__":
    prepare(
        restricted(Path(sys.argv[1])),
        after_a1=sys.argv[2:] == ["--after-a1"],
        final=sys.argv[2:] == ["--final"],
    )
