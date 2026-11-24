"""Production classification protocol (``c064-source-only-haiku-v2-production-1``).

The G3.1-FC protocol fingerprint (742fa575...) hashes the whole protocol document, including the experimental retry
and output budgets (``retry_policy``), the cache-state prose and the G3.1 status block. Production uses different
workload and retry budgets, so it cannot carry the identical fingerprint. This module therefore:

* extracts the *semantic classification contract* of the G3.1 protocol (everything that can change a label) and
  hashes it separately (``semantic_contract_sha256``);
* verifies that every semantic component is unchanged (prompt, output schema, taxonomy, validator and
  canonicalization source, batching rule, worker task template, model alias, input contract);
* freezes a new, versioned production protocol whose own fingerprint (``production_protocol_fingerprint``) is the one
  used in every production cache identity; the G3.1 fingerprint is preserved as provenance and never modified.
"""

import hashlib
import json
from typing import Any

from buildarticle.data.c064.g1.identity import canonical_json
from buildarticle.data.c064.g2 import cache as ch
from buildarticle.data.c064.g2 import protocol as p2
from buildarticle.data.c064.g3 import classifier as clf3
from buildarticle.data.c064.scale import common as c

PRODUCTION_PROTOCOL_VERSION = "c064-source-only-haiku-v2-production-1"
RETRY_FRACTION = "5% of the primary outputs of a phase (ceil)"
MAX_ATTEMPTS_PER_UNIT = 2  # initial attempt + one technical retry
BATCH_SIZE = 25
MONITOR_OUTPUTS_A2 = 25

# Fields of the G3.1 protocol document that are execution/accounting state, not classification semantics.
NON_SEMANTIC_KEYS = (
    "classification_protocol_sha256",
    "supersedes",
    "cache",
    "g31_component_status",
)
NON_SEMANTIC_RETRY_KEYS = (
    "maximum_retry_outputs",
    "planned_outputs_maximum",
    "absolute_maximum_outputs",
)
# Code that defines validation semantics: its bytes participate in the semantic contract.
VALIDATOR_SOURCES = (
    "src/buildarticle/data/c064/g2/protocol.py",
    "src/buildarticle/data/c064/g3/protocol.py",
)


def _sha(doc: dict[str, Any]) -> str:
    return hashlib.sha256(canonical_json(doc).encode("utf-8")).hexdigest()


def load_g31_protocol() -> dict[str, Any]:
    doc: dict[str, Any] = json.loads(
        (c.G31_CONFIG / "classification_protocol.json").read_text(encoding="utf-8")
    )
    return doc


def semantic_contract(g31: dict[str, Any]) -> dict[str, Any]:
    """The part of the G3.1 protocol that can change a label (budgets, cache prose and status removed)."""
    sem = {k: v for k, v in g31.items() if k not in NON_SEMANTIC_KEYS}
    sem["retry_policy"] = {
        k: v for k, v in g31["retry_policy"].items() if k not in NON_SEMANTIC_RETRY_KEYS
    }
    sem["validator_source_sha256"] = {p: c.sha256_lf_file(c.ROOT / p) for p in VALIDATOR_SOURCES}
    return sem


def retry_budget(primary_outputs: int) -> int:
    """Technical-retry output ceiling of a phase: ceil(5% of the primary outputs)."""
    return -(-primary_outputs // 20)  # exact integer ceil of 5%


def phase_budget(phase: str, primary_outputs: int) -> dict[str, int]:
    monitoring = MONITOR_OUTPUTS_A2 if phase == "A2" else 0
    retry = retry_budget(primary_outputs)
    return {
        "primary_outputs": primary_outputs,
        "monitoring_outputs": monitoring,
        "maximum_technical_retry_outputs": retry,
        "maximum_requested_outputs": primary_outputs + monitoring + retry,
    }


def execution_budgets(a1_prompts: int, a2_prompts: int) -> dict[str, Any]:
    a1 = phase_budget("A1", a1_prompts)
    a2 = phase_budget("A2", a2_prompts)
    return {
        "A1": a1,
        "A2": a2,
        "combined": {
            "primary_classifications": a1["primary_outputs"] + a2["primary_outputs"],
            "monitoring_classifications": a2["monitoring_outputs"],
            "maximum_technical_retries": a1["maximum_technical_retry_outputs"]
            + a2["maximum_technical_retry_outputs"],
            "absolute_maximum_requested_outputs": a1["maximum_requested_outputs"]
            + a2["maximum_requested_outputs"],
        },
        "retry_budget_transfer_between_phases": "forbidden without explicit researcher authorisation",
        "additional_paid_inference_expenditure_usd": 0.0,
        "counting_rule": "requested outputs (including failed, truncated or interrupted requests) are counted, not only validated responses",
    }


def production_document(a1_prompts: int = 5098, a2_prompts: int = 5000) -> dict[str, Any]:
    g31 = load_g31_protocol()
    sem = semantic_contract(g31)
    sem_sha = _sha(sem)
    doc: dict[str, Any] = {
        "production_protocol_version": PRODUCTION_PROTOCOL_VERSION,
        "semantic_contract": sem,
        "semantic_contract_sha256": sem_sha,
        "derived_from": {
            "protocol_version": g31["protocol_version"],
            "classification_protocol_sha256": g31["classification_protocol_sha256"],
            "stage": "C0.6.4 G3.1-FC (immutable; fingerprint preserved, never modified)",
        },
        "relationship_to_g31_protocol": {
            "semantic_contract_identical": True,
            "same_fingerprint": False,
            "why_fingerprint_differs": "the G3.1 fingerprint hashes retry_policy budgets (4 retries / 44 outputs), the cache-state prose and the G3.1 status block; production uses phase-scale budgets and an opened production cache",
            "unchanged_components": [
                "classification objective and target",
                "source_only_prompt.txt (byte-identical)",
                "output schema (byte-identical)",
                "taxonomy c064-shared-es-en-v2.1 (sha256 unchanged)",
                "validator and duplicate-subject canonicalization (sources hashed in the semantic contract)",
                "language-homogeneous batching, at most 25 prompts",
                "worker task template",
                "model alias haiku via the native Agent tool",
                "input contract: item_id, prompt_language, original_prompt only",
            ],
            "changed_components": [
                "execution budgets (phase-scale outputs and 5% technical-retry ceiling)",
                "retry policy: initial attempt plus ONE technical retry per item and pass; quarantine afterwards",
                "production cache opened (no historical annotation is promoted)",
                "protocol fingerprint (new, used in every production cache identity)",
            ],
        },
        "retry_policy_production": {
            "allowed_for": g31["retry_policy"]["allowed_for"],
            "maximum_attempts_per_item_and_pass": MAX_ATTEMPTS_PER_UNIT,
            "retry_granularity": "only the items that failed; a complete batch is never repeated because individual items failed",
            "forbidden_for": "valid predictions that are unexpected, or retries to obtain preferred subject frequencies",
            "quarantine_after": "two failed attempts; both failures are preserved",
        },
        "batching_production": {
            "unit": f"language-homogeneous batch of at most {BATCH_SIZE} unique prompts",
            "ordering": "ascending SHA-256 of '<seed>|<prompt_key>'; batch ids are SHA-256 of the ordered member keys",
            "a1_expected_primary_batches": -(-a1_prompts // BATCH_SIZE),
            "a2_expected_primary_batches": -(-a2_prompts // BATCH_SIZE),
        },
        "execution_budgets": execution_budgets(a1_prompts, a2_prompts),
        "halt_conditions": {
            "rolling_first_attempt_validity_floor": 0.90,
            "rolling_window_primary_batches": 10,
            "validity_basis": "strict first-attempt validity with explicit item-level denominators (canonical validity reported alongside)",
        },
        "cache_production": {
            "state": "opened for production annotations only",
            "historical_promotion": "forbidden (C0.6.3, G2, G3, G3.1-FC annotations are never reused or promoted)",
            "monitoring_pass_bypasses_cache": True,
        },
        "prohibited": g31["prohibited"],
    }
    doc["production_protocol_fingerprint"] = _sha(doc)
    return doc


def cache_contract(doc: dict[str, Any], schema_sha: str, taxonomy_sha: str) -> dict[str, Any]:
    ident = ch.cache_identity(
        "<prompt_key>",
        taxonomy_sha,
        doc["production_protocol_fingerprint"],
        schema_sha,
        clf3.REQUESTED_MODEL["model_identifier_for_cache"],
    )
    return {
        "schema_version": p2.CACHE_SCHEMA_VERSION,
        "identity_fields": list(ch.IDENTITY_FIELDS),
        "classification_protocol_sha256_field_holds": "production_protocol_fingerprint (not the G3.1 fingerprint)",
        "key": "classification_cache_key = SHA-256(canonical JSON of the six identity fields)",
        "example_identity": ident,
        "example_key": ch.cache_key(ident),
        "isolation_rules": [
            "no C0.6.3, G2, G3 or G3.1-FC annotation is read, promoted or reused",
            "a changed taxonomy, protocol, schema or model produces a different key",
            "the monitoring pass never reads or writes the production cache",
        ],
        "event_id_canonical_item_hash_content_key_prompt_key_are_distinct_identities": True,
    }


def verify_unchanged_components(doc: dict[str, Any]) -> dict[str, bool]:
    """Recompute each semantic component from the frozen G3.1 files and compare with the production document."""
    g31 = load_g31_protocol()
    sem = semantic_contract(g31)
    return {
        "semantic_contract_equal": doc["semantic_contract"] == sem,
        "semantic_contract_sha256_recomputed": doc["semantic_contract_sha256"] == _sha(sem),
        "prompt_file_sha256": c.sha256_lf_file(c.G31_CONFIG / "source_only_prompt.txt")
        == g31["prompt_sha256"],
        "output_schema_equals_g3": c.sha256_lf_file(c.G31_CONFIG / "output_schema.json")
        == c.sha256_lf_file(c.ROOT / "configs/c064/g3/output_schema.json"),
        "taxonomy_sha256": g31["taxonomy"]["sha256"] == c.V21_SHA256,
        "g31_fingerprint_preserved": doc["derived_from"]["classification_protocol_sha256"]
        == c.G31_PROTOCOL_SHA256,
        "model_identifier": g31["model"]["model_identifier_for_cache"]
        == clf3.REQUESTED_MODEL["model_identifier_for_cache"],
        "fingerprint_differs_from_g31": doc["production_protocol_fingerprint"]
        != c.G31_PROTOCOL_SHA256,
    }


def output_schema_sha256() -> str:
    return c.sha256_lf_file(c.G31_CONFIG / "output_schema.json")


def freeze(a1_prompts: int = 5098, a2_prompts: int = 5000) -> dict[str, Any]:
    """Write the production protocol and cache contract once; refuse to overwrite a differing frozen file."""
    doc = production_document(a1_prompts, a2_prompts)
    checks = verify_unchanged_components(doc)
    if not all(checks.values()):
        raise ValueError(f"semantic contract drifted from the validated classifier: {checks}")
    cc = cache_contract(doc, output_schema_sha256(), c.V21_SHA256)
    for name, d in (("production_protocol.json", doc), ("production_cache_contract.json", cc)):
        p = c.CONFIG / name
        text = json.dumps(d, indent=2, ensure_ascii=False, sort_keys=True) + "\n"
        if p.exists() and p.read_text(encoding="utf-8") != text:
            raise FileExistsError(f"{p} is frozen and differs")
        c.write_text(p, text)
    res = {
        "production_protocol_fingerprint": doc["production_protocol_fingerprint"],
        "semantic_contract_sha256": doc["semantic_contract_sha256"],
        "g31_protocol_fingerprint": c.G31_PROTOCOL_SHA256,
        "output_schema_sha256": output_schema_sha256(),
        "checks": checks,
    }
    c.log_event("p3_production_protocol_frozen", **res)
    return res


def load_frozen() -> dict[str, Any]:
    doc: dict[str, Any] = json.loads(
        (c.CONFIG / "production_protocol.json").read_text(encoding="utf-8")
    )
    return doc
