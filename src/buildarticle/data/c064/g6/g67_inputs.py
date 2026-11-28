"""Frozen, read-only sources for G6.7. Never open the provider corpus or reserved keys."""

import hashlib
import json
import pickle
import sqlite3
import zipfile
from collections import Counter
from contextlib import closing
from pathlib import Path
from typing import Any

from buildarticle.data.c064.g5 import common
from buildarticle.data.c064.g6.assessability import PRIORS, Prior
from buildarticle.data.c064.g6.contract import ClassifierOutput, parse_output, validate_output
from buildarticle.data.c064.g6.optimistic import POLICY_VERSION, Route, route_event
from buildarticle.data.c064.g6.patterns import Pattern
from buildarticle.data.c064.g6.store import STORE
from buildarticle.data.c064.g52r import partition

ROOT = common.ROOT
MANIFESTS = ROOT / "data/manifests"
REPORTS = ROOT / "data/reports"
G66 = STORE.parent / "g66"
G63 = STORE.parent / "g63"
INDEX = G66 / "event_index.sqlite3"
TERMINAL = G66 / "closure/terminal_status.json"
BUNDLE = REPORTS / "m1_1_c064_G66_CLOSURE_BUNDLE.zip"
RECONCILIATION = REPORTS / "c064_g66_closure_reconciliation.json"
CLOSURE_FP = "59be616566ef487ac1e66469d26c41f9bb5fe7f9b986929444de5f5de2d4bbb6"
BUNDLE_SHA = "6372e6cd9b7c9f6d229c2ba755a34004d1194cabd412ed67a51b5f160ada6d02"
TRANCHES = range(1, 5)
TAXONOMY = ROOT / f"data/taxonomy/{common.TAXONOMY_VERSION}/shared_taxonomy.json"
EVENT_COUNTS = {
    "ERROR_SEMANTIC": 128219,
    "FULLY_CORRECT_DETERMINISTIC": 360869,
    "NO_CANDIDATES": 33646,
    "INHERITED_STRUCTURAL_QUARANTINE": 12904,
}
STATUS_COUNTS = {
    "PILOT_REUSED": 256,
    "DETERMINISTIC_CORRECT": 7333,
    "NO_CANDIDATE_CORRECT": 101,
    "NO_CANDIDATE_ERROR": 331,
    **{f"VALIDATED_T{n}": 5373 for n in TRANCHES},
}


def canonical(value: object) -> str:
    return json.dumps(
        value, sort_keys=True, ensure_ascii=False, separators=(",", ":"), allow_nan=False
    )


def digest(value: object) -> str:
    return hashlib.sha256(canonical(value).encode()).hexdigest()


def read(path: Path) -> Any:
    return json.loads(path.read_bytes())


def sha(path: Path) -> str:
    with path.open("rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()


def ro(path: Path) -> sqlite3.Connection:
    # Frozen SQLite files are verified by content and must not have live sidecars.
    for suffix in ("-wal", "-journal"):
        sidecar = Path(str(path) + suffix)
        if sidecar.exists() and sidecar.stat().st_size:
            raise ValueError(f"live SQLite sidecar for {path.name}")
    return sqlite3.connect(path.resolve().as_uri() + "?mode=ro&immutable=1", uri=True)


def require(condition: bool, message: str) -> None:
    if not condition:
        raise ValueError(message)


def verified_inputs() -> dict[str, str]:
    closure = read(MANIFESTS / "c064_g66_closure_manifest.json")
    require(closure.pop("fingerprint") == CLOSURE_FP == digest(closure), "closure manifest drift")
    paths = {
        "routes_optimistic_v1": G66 / "routes_optimistic_v1.json",
        "patterns_store": G66 / "patterns.pkl",
        "event_index": INDEX,
        "pilot_ledger_v3_1": G63 / "ledger_v3_1.sqlite3",
        "canary_ledger": G66 / "tranche1/ledger_canary.sqlite3",
        "terminal_status": TERMINAL,
        "reconciliation_report": RECONCILIATION,
    }
    for n in TRANCHES:
        key = f"tranche{n}"
        paths[f"{key}_selection"] = G66 / key / "selection.json"
        paths[f"{key}_ledger_production"] = G66 / key / "ledger_production.sqlite3"
        paths[f"{key}_public_selection"] = MANIFESTS / f"c064_g66_{key}_selection.json"
        paths[f"{key}_protocol"] = MANIFESTS / f"c064_g66_{key}_execution_protocol.json"
    fingerprints = {key: sha(path) for key, path in paths.items()}
    require(fingerprints == closure["fingerprints_sha256"], "G6.6 closure artifact drift")
    fingerprints["closure_bundle"] = sha(BUNDLE)
    with zipfile.ZipFile(BUNDLE) as archive:
        require(
            fingerprints["closure_bundle"] == BUNDLE_SHA and archive.testzip() is None,
            "closure bundle drift",
        )
    baseline = read(MANIFESTS / "c064_g6_phase1_closure_manifest.json")["inputs"]
    fingerprints["annotations"] = sha(common.STORE)
    require(
        fingerprints["annotations"] == baseline["g52r_store_physical_sha256"],
        "annotation store drift",
    )
    fingerprints["taxonomy"] = sha(TAXONOMY)
    require(fingerprints["taxonomy"] == common.TAXONOMY_SHA256, "frozen taxonomy drift")
    fingerprints["training_metadata"] = sha(common.G1_OUT / common.SLAM_TRAIN_EVENTS)
    g1 = read(MANIFESTS / "c064_g1_selection_manifest.json")
    require(
        fingerprints["training_metadata"]
        == g1["operational"]["artifact_file_sha256"]["slam_events_train"],
        "G1 training metadata fingerprint mismatch",
    )
    fingerprints["partition_manifest"] = sha(partition.MANIFEST)
    fingerprints["training_membership"] = sha(partition.RESTRICTED_TABLE)
    fingerprints["pilot_mapping"] = sha(G63 / "sample_manifest.json")
    for name, tranche in (("execution", 2), ("tranche1", 1), ("tranches2_4", 2)):
        path = MANIFESTS / f"c064_g66_{name}_authorization.json"
        authorization = read(path)
        declared = authorization.pop("fingerprint", None)
        protocol = read(MANIFESTS / f"c064_g66_tranche{tranche}_execution_protocol.json")[
            "protocol"
        ]
        expected = protocol["authorization_fingerprint"]
        require(
            (declared is None or declared == expected) and digest(authorization) == expected,
            "frozen provider authorization drift",
        )
        fingerprints[f"g66_authorization_{name}"] = sha(path)
    return fingerprints


def load_patterns() -> tuple[dict[str, Pattern], dict[str, str], frozenset[str]]:
    # The caller verifies the byte hash against the pinned closure before deserializing.
    with (G66 / "patterns.pkl").open("rb") as handle:
        patterns: dict[str, Pattern] = pickle.load(handle)
    statuses: dict[str, str] = read(TERMINAL)["statuses"]
    route_doc = read(G66 / "routes_optimistic_v1.json")
    routes = route_doc["routes"]
    require(route_doc["policy_version"] == POLICY_VERSION, "optimistic policy drift")
    require(statuses.keys() == patterns.keys() == routes.keys(), "pattern inventory mismatch")
    require(Counter(statuses.values()) == STATUS_COUNTS, "terminal status inventory mismatch")
    protocol = read(MANIFESTS / "c064_g66_tranche1_execution_protocol.json")["protocol"]
    np5 = frozenset(protocol["policy"]["not_preserved_subjects_excluded_from_primary_outcomes"])
    require(
        np5 == {sid for sid, (prior, _) in PRIORS.items() if prior is Prior.NOT_PRESERVED},
        "NP5 policy mismatch",
    )
    for pid, pattern in patterns.items():
        req = pattern.request
        route = route_event(req.error_mask, req.candidate_subjects)
        status = statuses[pid]
        require(
            pattern.fingerprint() == pid
            and route == routes[pid]
            and pattern.taxonomy_version == common.TAXONOMY_VERSION
            and (pattern.source_language, pattern.reference_language) == ("es", "en"),
            "invalid frozen pattern",
        )
        require(
            set(req.candidate_subjects) <= PRIORS.keys()
            and len(req.candidate_subjects) == len(set(req.candidate_subjects)),
            "invalid candidate inventory",
        )
        if route == Route.NO_CANDIDATES:
            expected = "NO_CANDIDATE_ERROR" if any(req.error_mask) else "NO_CANDIDATE_CORRECT"
            require(status == expected, "no-candidate terminal mismatch")
        elif route == Route.FULLY_CORRECT_DETERMINISTIC:
            require(status == "DETERMINISTIC_CORRECT", "optimistic terminal mismatch")
        else:
            require(
                route == Route.ERROR_SEMANTIC and status.startswith(("PILOT_", "VALIDATED_")),
                "semantic terminal mismatch",
            )
    return patterns, statuses, np5


def checked_output(pattern: Pattern, raw: str | bytes) -> ClassifierOutput:
    output = parse_output(raw)
    validate_output(pattern.request, output)
    return output


def load_attributions(
    patterns: dict[str, Pattern],
    statuses: dict[str, str],
) -> dict[str, tuple[ClassifierOutput, str, str]]:
    outputs: dict[str, tuple[ClassifierOutput, str, str]] = {}
    pilot = read(G63 / "sample_manifest.json")
    entries = pilot["entries"]
    frozen = read(REPORTS / "c064_g6_phase2_sample_frozen.json")
    require(
        pilot["protocol_fingerprint"] == frozen["protocol_fingerprint"]
        and digest(entries) == pilot["sample_fingerprint"] == frozen["sample_fingerprint"],
        "frozen pilot mapping mismatch",
    )
    mapping = {row["payload_fp"]: row["pattern_id"] for row in entries}
    require(len(mapping) == len(entries), "duplicate pilot payload mapping")
    with closing(ro(G63 / "ledger_v3_1.sqlite3")) as db:
        for payload, raw, model, prompt in db.execute(
            "SELECT payload_fp, raw_response, model, prompt_version FROM g6_attempts "
            "WHERE status='success' AND repeat_index=0"
        ):
            pid = mapping[payload]
            if statuses.get(pid) == "PILOT_REUSED":
                require(pid not in outputs and model == "haiku", "invalid pilot provenance")
                outputs[pid] = (checked_output(patterns[pid], raw), model, prompt)
    for n in TRANCHES:
        directory = G66 / f"tranche{n}"
        selected = read(directory / "selection.json")["patterns"]
        expected = {pid for pid, status in statuses.items() if status == f"VALIDATED_T{n}"}
        require(
            set(selected) == expected and len(selected) == len(expected),
            "tranche selection differs from terminal inventory",
        )
        seen: set[str] = set()
        with closing(ro(directory / "ledger_production.sqlite3")) as db:
            for pid, raw, model, prompt in db.execute(
                "SELECT cache_key, raw_response, model, prompt_version FROM g6_attempts "
                "WHERE status='success'"
            ):
                require(
                    pid in expected
                    and pid not in outputs
                    and model == "haiku"
                    and prompt == "g6.6-haiku-batch-prompt-v1",
                    "invalid tranche provenance",
                )
                body = json.loads(raw)
                body.pop("item_id", None)
                outputs[pid] = (
                    checked_output(patterns[pid], canonical(body)),
                    "claude-haiku-5-5",
                    prompt,
                )
                seen.add(pid)
        require(seen == expected, "tranche outputs missing")
    require(
        outputs.keys()
        == {pid for pid, status in statuses.items() if status.startswith(("PILOT_", "VALIDATED_"))},
        "missing attribution outputs",
    )
    return outputs
