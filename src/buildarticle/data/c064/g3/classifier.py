"""Freeze the G3 classification protocol v2, output schema and cache contract (``configs/c064/g3``)."""

import hashlib
import json
from pathlib import Path
from typing import Any

from buildarticle.data.c064.g1.identity import canonical_json
from buildarticle.data.c064.g2 import cache as ch
from buildarticle.data.c064.g3 import common as c
from buildarticle.data.c064.g3 import protocol as pr

BATCH_SIZE = 25
PLANNED_TARGETED_MAX = 48
PLANNED_FRESH = 120
PLANNED_DIAGNOSTIC = 48
RETRY_BUDGET = 12
TOTAL_BUDGET = 228
REQUESTED_MODEL = {
    "requested_model": "Claude Haiku 5.5 (intended)",
    "requested_alias": "haiku",
    "execution_mechanism": "native Claude Code Agent tool, model=haiku, researcher's subscription (no API key, no paid API)",
    "model_identifier_for_cache": "haiku-alias-native-agent",
    "observable_model_policy": "the worker's self-reported model id is recorded per run in the ledger; the harness does not expose a verified version, so the claim is limited to 'model alias haiku requested' plus the worker's self-declaration",
}
TASK_TEMPLATE = (
    "Read {d}/instructions.md and follow it exactly. Your only input is {d}/input.jsonl. Write your complete "
    "answer, one JSON object per input line, to {d}/output.jsonl in a single Write call. Do not open, search or "
    "modify any other file and do not run code. Reply with only: the output path, the number of lines written "
    "and the exact model name/ID you are running as, if you know it."
)


def protocol_document(taxonomy_manifest: dict[str, Any]) -> dict[str, Any]:
    prompt = c.CONFIG / "source_only_prompt.txt"
    doc: dict[str, Any] = {
        "protocol_version": pr.PROTOCOL_VERSION,
        "supersedes": "c064-source-only-haiku-v1 (G2, immutable)",
        "classification_objective": "Identify all taxonomy contents present in the exercise prompt. If none apply, return none.",
        "classification_target": "original exercise prompt only (never a translation, reference, student answer, intention or inferred cause)",
        "prompt_file": "configs/c064/g3/source_only_prompt.txt",
        "prompt_sha256": c.sha256_lf_file(prompt),
        "worker_task_template_sha256": hashlib.sha256(TASK_TEMPLATE.encode("utf-8")).hexdigest(),
        "taxonomy": {
            "version": taxonomy_manifest["taxonomy_version"],
            "sha256": taxonomy_manifest["taxonomy_sha256"],
            "language_view_sha256": taxonomy_manifest["taxonomy_view_sha256"],
        },
        "input_contract": {
            "allowed_fields": sorted(pr.INPUT_KEYS),
            "conceptual_input": {"prompt_language": "es|en", "original_prompt": "text"},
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
            "evidence text is a verbatim slice of the original prompt (NFC, case-sensitive)",
            "none handling",
            "association with the opaque item id of the input",
            "consistency with the frozen taxonomy version and hash",
        ],
        "duplicate_subject_canonicalization": {
            "rule": pr.CANONICALIZATION_RULE,
            "scope": "only entries that share a subject_id; no label is added, removed or changed and no evidence is discarded except an exact repeated evidence text",
            "reporting": "validity is reported strict (as returned, G2 rule) and canonical (after the rule); the readiness criteria are evaluated on strict validity",
            "motivation": "all four G2 invalid_schema outputs were duplicated subject_id entries with disjoint evidence",
        },
        "structural_validity_is_not_linguistic_correctness": True,
        "batching": {
            "unit": f"language- and kind-homogeneous batch of at most {BATCH_SIZE} prompts",
            "ordering": "ascending SHA-256 of '<seed>|pass<k>|<unit_id>' so that the two passes differ in order and batch membership",
            "within_batch_independence": "outputs inside one invocation are NOT statistically independent invocations",
        },
        "retry_policy": {
            "allowed_for": [
                "invalid_schema",
                "invalid_evidence",
                "missing_output",
                "execution_failure",
            ],
            "not_retried": "outputs that become valid after canonicalization; valid predictions that disagree with expected labels",
            "forbidden_for": "valid predictions whose labels merely look wrong",
            "maximum_retry_outputs": RETRY_BUDGET,
            "planned_outputs_maximum": PLANNED_TARGETED_MAX + PLANNED_FRESH + PLANNED_DIAGNOSTIC,
            "absolute_maximum_outputs": TOTAL_BUDGET,
            "initial_invalid_responses_preserved": True,
        },
        "model": REQUESTED_MODEL,
        "cache": {
            "validation_passes_bypass_cache": True,
            "production_cache_state": "empty; no G3 prediction is promoted",
            "production_promotion": "refused until the researcher authorises scale execution",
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
            "primary-subject selection",
            "maximum tag count",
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
        "isolation_rules": [
            "G2 pilot predictions are never read as G3 predictions: a changed taxonomy, protocol, schema or model produces a different key",
            "validation passes bypass cache reads and writes; each pass has its own run identities",
            "promotion of experimental predictions to the production cache is refused",
            "C0.6.3 reference-based caches are never read, overwritten or reused",
        ],
        "production_cache_state_after_g3": "empty (no entry written)",
        "example_identity": example,
        "example_key": ch.cache_key(example),
    }


def freeze(taxonomy_dir: Path) -> dict[str, Any]:
    manifest = json.loads((taxonomy_dir / "taxonomy_manifest.json").read_text(encoding="utf-8"))
    schema_path = c.CONFIG / "output_schema.json"
    text = pr.schema_text()
    if schema_path.exists() and schema_path.read_bytes().replace(b"\r\n", b"\n") != text.encode():
        raise FileExistsError(f"{schema_path} is frozen and differs")
    c.write_text(schema_path, text)
    schema_sha = c.sha256_lf_file(schema_path)
    proto = protocol_document(manifest)
    cc = cache_contract_document(
        proto["classification_protocol_sha256"], schema_sha, manifest["taxonomy_sha256"]
    )
    for name, doc in (("classification_protocol.json", proto), ("cache_contract.json", cc)):
        p = c.CONFIG / name
        t = json.dumps(doc, indent=2, ensure_ascii=False, sort_keys=True) + "\n"
        if p.exists() and p.read_text(encoding="utf-8") != t:
            raise FileExistsError(f"{p} is frozen and differs")
        c.write_text(p, t)
    return {
        "classification_protocol_sha256": proto["classification_protocol_sha256"],
        "output_schema_sha256": schema_sha,
        "prompt_sha256": proto["prompt_sha256"],
        "taxonomy_sha256": manifest["taxonomy_sha256"],
    }
