"""Freeze the classification protocol, output schema and cache contract (``configs/c064/g2``)."""

import hashlib
import json
from pathlib import Path
from typing import Any

from buildarticle.data.c064.g1.identity import canonical_json
from buildarticle.data.c064.g2 import cache as ch
from buildarticle.data.c064.g2 import protocol as pr
from buildarticle.data.c064.g2 import runs as rn
from buildarticle.data.c064.g2 import taxonomy as tx

CONFIG = rn.CONFIG
REQUESTED_MODEL = {
    "requested_model": "Claude Haiku 5.5 (intended)",
    "requested_alias": "haiku",
    "execution_mechanism": "native Claude Code Agent tool, model=haiku, researcher's subscription (no API key, no paid API)",
    "model_identifier_for_cache": "haiku-alias-native-agent",
    "observable_model_policy": "the worker's self-reported model id is recorded per run in the ledger; the harness does not expose a verified version, so the claim is limited to 'model alias haiku requested'",
}


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def protocol_document(taxonomy_manifest: dict[str, Any]) -> dict[str, Any]:
    prompt = CONFIG / "source_only_prompt.txt"
    doc: dict[str, Any] = {
        "protocol_version": pr.PROTOCOL_VERSION,
        "classification_objective": "Identify all taxonomy contents present in the exercise prompt. If none apply, return none.",
        "classification_target": "original exercise prompt only (never a translation, reference, student answer, intention or inferred cause)",
        "prompt_file": "configs/c064/g2/source_only_prompt.txt",
        "prompt_sha256": sha256_file(prompt),
        "worker_task_template_sha256": hashlib.sha256(rn.TASK_TEMPLATE.encode("utf-8")).hexdigest(),
        "taxonomy": {
            "version": taxonomy_manifest["taxonomy_version"],
            "sha256": taxonomy_manifest["taxonomy_sha256"],
            "language_view_sha256": taxonomy_manifest["taxonomy_view_sha256"],
        },
        "input_contract": {
            "allowed_fields": sorted(pr.INPUT_KEYS),
            "conceptual_input": {"prompt_language": "es|en", "original_prompt": "text"},
            "forbidden_fields": sorted(pr.FORBIDDEN_INPUT_KEYS),
            "item_id_note": "opaque, run-local, derived from a hash; carries no dataset, key, split or order information",
        },
        "output": {
            "schema_version": pr.OUTPUT_SCHEMA_VERSION,
            "model_statuses": list(pr.MODEL_STATUSES),
            "orchestrator_failure_statuses": list(pr.FAILURE_STATUSES),
            "offset_convention": "code points of the NFC prompt; start inclusive; end exclusive; derived by the orchestrator from verbatim evidence text",
            "none_semantics": "a valid 'none' requires a valid output with empty subjects; missing or invalid outputs are never counted as none",
        },
        "validation": [
            "schema correctness and unsupported-field rejection",
            "valid subject IDs",
            "applicability of the subject to the prompt language",
            "no duplicated subject IDs",
            "evidence text is a verbatim slice of the original prompt (NFC, case-sensitive)",
            "none handling",
            "association with the opaque item id of the input",
            "consistency with the frozen taxonomy version and hash",
        ],
        "structural_validity_is_not_linguistic_correctness": True,
        "batching": {
            "unit": f"language- and kind-homogeneous batch of at most {rn.BATCH_SIZE} prompts",
            "ordering": "ascending SHA-256 of '<seed>|pass<k>|<unit_id>' so that the two passes differ in order and batch membership",
            "within_batch_independence": "outputs inside one invocation are NOT statistically independent invocations",
        },
        "retry_policy": {
            "allowed_for": [
                "malformed JSON",
                "missing item output",
                "invalid schema",
                "invalid evidence",
                "interrupted execution",
            ],
            "forbidden_for": "valid predictions whose labels merely look wrong",
            "maximum_retry_outputs": rn.RETRY_BUDGET,
            "maximum_total_outputs": rn.TOTAL_BUDGET,
            "planned_outputs": rn.PLANNED_OUTPUTS,
            "initial_invalid_responses_preserved": True,
        },
        "model": REQUESTED_MODEL,
        "cache": {
            "pilot_passes_bypass_cache": True,
            "production_promotion": "refused until G3 approval",
        },
        "prohibited": [
            "Jev",
            "ensembles",
            "hierarchical routing",
            "embedding or spaCy classifiers",
            "semantic voting",
            "secondary correction",
            "confidence routing",
            "automatic subject discovery",
        ],
    }
    doc["classification_protocol_sha256"] = hashlib.sha256(
        canonical_json(
            {k: v for k, v in doc.items() if k != "classification_protocol_sha256"}
        ).encode("utf-8")
    ).hexdigest()
    return doc


def cache_contract_document(
    protocol_sha: str, schema_sha: str, taxonomy_sha: str
) -> dict[str, Any]:
    example = ch.cache_identity(
        "<prompt_key>",
        taxonomy_sha,
        protocol_sha,
        schema_sha,
        REQUESTED_MODEL["model_identifier_for_cache"],
    )
    return {
        "schema_version": pr.CACHE_SCHEMA_VERSION,
        "identity_fields": list(ch.IDENTITY_FIELDS),
        "key": "classification_cache_key = SHA-256(canonical JSON of the six identity fields); sorted keys, compact separators, UTF-8",
        "distinct_identities": {
            "event_id": "one student attempt (never part of the key)",
            "canonical_item_hash": "one canonical exercise (never part of the key)",
            "prompt_key": "language + normalised prompt text (prompt-identity-v1)",
            "classification_cache_key": "prompt_key + taxonomy + protocol + output schema + model",
        },
        "reuse_rule": "several canonical exercises that share a prompt_key reuse one validated classification; exercises, references and events are never merged",
        "isolation_rules": [
            "C0.6.3 reference-based caches are never read, overwritten or reused",
            "target-reference annotations are never treated as source-only annotations",
            "pilot repetitions bypass cache reads and writes; each pass has its own run identities",
            "promotion of experimental predictions to the production cache is refused before G3 approval",
            "a changed taxonomy, protocol, schema or model produces a different key",
        ],
        "production_cache_state_after_g2": "empty (no entry written)",
        "example_identity": example,
        "example_key": ch.cache_key(example),
    }


def freeze(taxonomy_dir: Path = tx.TAXONOMY_DIR) -> dict[str, Any]:
    manifest = json.loads((taxonomy_dir / "taxonomy_manifest.json").read_text(encoding="utf-8"))
    schema_path = CONFIG / "output_schema.json"
    texts: dict[str, str] = {"output_schema.json": pr.schema_text()}
    for name, text in texts.items():
        p = CONFIG / name
        if p.exists() and p.read_bytes().replace(b"\r\n", b"\n") != text.encode("utf-8"):
            raise FileExistsError(f"{p} is frozen and differs")
        p.write_text(text, encoding="utf-8", newline="\n")
    schema_sha = sha256_file(schema_path)
    proto = protocol_document(manifest)
    cc = cache_contract_document(
        proto["classification_protocol_sha256"], schema_sha, manifest["taxonomy_sha256"]
    )
    for name, doc in (("classification_protocol.json", proto), ("cache_contract.json", cc)):
        p = CONFIG / name
        text = json.dumps(doc, indent=2, ensure_ascii=False, sort_keys=True) + "\n"
        if p.exists() and p.read_text(encoding="utf-8") != text:
            raise FileExistsError(f"{p} is frozen and differs")
        p.write_text(text, encoding="utf-8", newline="\n")
    return {
        "classification_protocol_sha256": proto["classification_protocol_sha256"],
        "output_schema_sha256": schema_sha,
        "prompt_sha256": proto["prompt_sha256"],
    }
