"""Freeze the G3.1-FC classification protocol, output schema and cache contract (``configs/c064/g31``).

Only the taxonomy binding and the budgets change relative to G3: the prompt file, the output schema, the validator, the
canonicalization rule, the batching rule, the model alias and the worker task template are byte- or rule-identical.
The taxonomy hash participates in the classification-cache identity, so no v2 annotation can be reused as a v2.1 one.
"""

import hashlib
import json
from typing import Any

from buildarticle.data.c064.g1.identity import canonical_json
from buildarticle.data.c064.g3 import classifier as clf3
from buildarticle.data.c064.g31 import common as c

PLANNED_OUTPUTS = 40
RETRY_BUDGET = 4
TOTAL_BUDGET = 44
BATCH_SIZE = clf3.BATCH_SIZE
TASK_TEMPLATE = clf3.TASK_TEMPLATE
REQUESTED_MODEL = clf3.REQUESTED_MODEL


def _copy_identical(name: str) -> str:
    src = c.G3_CONFIG / name
    dst = c.CONFIG / name
    data = src.read_bytes().replace(b"\r\n", b"\n")
    if dst.exists() and dst.read_bytes().replace(b"\r\n", b"\n") != data:
        raise FileExistsError(f"{dst} is frozen and differs")
    c.CONFIG.mkdir(parents=True, exist_ok=True)
    dst.write_bytes(data)
    return hashlib.sha256(data).hexdigest()


def protocol_document(manifest: dict[str, Any]) -> dict[str, Any]:
    doc = clf3.protocol_document(manifest)
    doc.pop("classification_protocol_sha256", None)
    doc["supersedes"] = (
        "c064-source-only-haiku-v2 as frozen in G3 (a984a1a9..., immutable); same protocol version, new taxonomy binding"
    )
    doc["prompt_file"] = "configs/c064/g31/source_only_prompt.txt"
    doc["retry_policy"] = {
        **doc["retry_policy"],
        "maximum_retry_outputs": RETRY_BUDGET,
        "planned_outputs_maximum": PLANNED_OUTPUTS,
        "absolute_maximum_outputs": TOTAL_BUDGET,
    }
    doc["cache"] = {
        "validation_passes_bypass_cache": True,
        "production_cache_state": "empty; no G3 or G3.1 prediction is promoted",
        "production_promotion": "refused until the researcher authorises scale execution",
        "v2_annotations_reuse": "forbidden: the v2.1 taxonomy hash changes the cache key",
    }
    doc["g31_component_status"] = {
        "taxonomy": "CHANGED (c064-shared-es-en-v2 -> c064-shared-es-en-v2.1)",
        "source_only_prompt": "UNCHANGED (byte-identical to G3)",
        "output_schema": "UNCHANGED (byte-identical to G3)",
        "validator_and_canonicalization": "UNCHANGED (g3.protocol reused)",
        "batching": "UNCHANGED (language-homogeneous, <=25, ordering by hash)",
        "worker_task_template": "UNCHANGED",
        "model_alias_and_mechanism": "UNCHANGED (native Agent tool, model=haiku, self-declared identity recorded)",
        "budgets": f"CHANGED ({PLANNED_OUTPUTS} planned outputs, {RETRY_BUDGET} retry outputs, ceiling {TOTAL_BUDGET})",
        "input_contract": "UNCHANGED (opaque item id, prompt language, original prompt; taxonomy view is the instruction)",
    }
    doc["classification_protocol_sha256"] = hashlib.sha256(
        canonical_json(
            {k: v for k, v in doc.items() if k != "classification_protocol_sha256"}
        ).encode("utf-8")
    ).hexdigest()
    return doc


def freeze() -> dict[str, Any]:
    manifest = json.loads((c.V21_DIR / "taxonomy_manifest.json").read_text(encoding="utf-8"))
    prompt_sha = _copy_identical("source_only_prompt.txt")
    schema_sha = _copy_identical("output_schema.json")
    g3p = json.loads((c.G3_CONFIG / "classification_protocol.json").read_text(encoding="utf-8"))
    if prompt_sha != g3p["prompt_sha256"]:
        raise ValueError("prompt differs from the G3 prompt hash")
    proto = protocol_document(manifest)
    cc = clf3.cache_contract_document(
        proto["classification_protocol_sha256"], schema_sha, manifest["taxonomy_sha256"]
    )
    for name, doc in (("classification_protocol.json", proto), ("cache_contract.json", cc)):
        p = c.CONFIG / name
        t = json.dumps(doc, indent=2, ensure_ascii=False, sort_keys=True) + "\n"
        if p.exists() and p.read_text(encoding="utf-8") != t:
            raise FileExistsError(f"{p} is frozen and differs")
        c.write_text(p, t)
    res = {
        "classification_protocol_sha256": proto["classification_protocol_sha256"],
        "output_schema_sha256": schema_sha,
        "prompt_sha256": prompt_sha,
        "taxonomy_sha256": manifest["taxonomy_sha256"],
        "g3_protocol_sha256": c.G3_PROTOCOL_SHA256,
        "prompt_unchanged_vs_g3": prompt_sha == g3p["prompt_sha256"],
        "schema_unchanged_vs_g3": schema_sha
        == c.sha256_lf_file(c.G3_CONFIG / "output_schema.json"),
    }
    c.log_event("p7_protocol_frozen", **res)
    return res
