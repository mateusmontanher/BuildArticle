"""Measure real G6.3 payload sizes locally (nothing is transmitted).

Builds the minimized semantic payload, the Haiku worker task and the Jev request body for
every exact usable pattern of the authorized training projection, verifies minimization on
all of them, and writes only aggregate size quantiles to
data/reports/c064_g6_phase2_payload_sizes.json. Replaces the ASSUMED_PRE_PILOT sizes.
"""

from __future__ import annotations

import json
from collections import Counter
from pathlib import Path
from typing import Any

from buildarticle.data.c064 import outcome_guard
from buildarticle.data.c064.g5 import common as g5c
from buildarticle.data.c064.g6 import adapters, inventory
from buildarticle.data.c064.g6 import assessability as asm
from buildarticle.data.c064.g6.contract import SubjectDefinition, build_payload, load_definitions
from buildarticle.data.c064.g6.store import STORE

ROOT = Path(__file__).resolve().parents[1]
TAXONOMY = ROOT / "data/taxonomy/c064-shared-es-en-v2.1/shared_taxonomy.json"
OUTPUT = ROOT / "data/reports/c064_g6_phase2_payload_sizes.json"
QS = (0.0, 0.5, 0.9, 0.99, 1.0)
ROW_QUERY = "SELECT event_id, payload FROM events ORDER BY rowid"


def definitions() -> dict[str, SubjectDefinition]:
    return load_definitions(json.loads(TAXONOMY.read_text(encoding="utf-8")))


def quantiles(values: list[int]) -> dict[str, Any]:
    ordered = sorted(values)
    if not ordered:
        return {}
    result: dict[str, Any] = {str(q): ordered[int((len(ordered) - 1) * q)] for q in QS}
    result["mean"] = round(sum(ordered) / len(ordered), 1)
    return result


def main() -> None:
    metadata, annotations, _ = inventory.load_inputs()
    defs = definitions()
    sizes: dict[str, dict[str, list[int]]] = {
        k: {"payload": [], "haiku_task": [], "jev_body": [], "subjects": []}
        for k in ("error", "correct")
    }
    seen: set[str] = set()
    failures: Counter[str] = Counter()
    with outcome_guard.outcome_audit(), outcome_guard._g6_store_connection(STORE) as cx:
        for event_id, raw in cx.execute(ROW_QUERY):
            payload_row = json.loads(raw)
            annotation = annotations[metadata[event_id][0]]
            try:
                pattern = inventory._pattern(payload_row, annotation)
            except (ValueError, TypeError, KeyError):
                continue
            fp = pattern.fingerprint()
            if fp in seen:
                continue
            seen.add(fp)
            request = pattern.request
            try:
                payload = build_payload(
                    request,
                    exercise_format=pattern.exercise_format,
                    definitions=defs,
                    correspondence_priors={
                        s: asm.correspondence_prior_label(s) for s in request.candidate_subjects
                    },
                    detector_positions={
                        s: asm.detect(s, request.tokens) or () for s in request.candidate_subjects
                    },
                    taxonomy_version=g5c.TAXONOMY_VERSION,
                    taxonomy_sha256=g5c.TAXONOMY_SHA256,
                )
                haiku = adapters.render_haiku_task(payload)
                jev = adapters.jev_request(payload, salt="size-measurement-only")
            except (ValueError, adapters.AdapterFailure) as error:
                failures[type(error).__name__ + ":" + str(error).split(":")[0]] += 1
                continue
            kind = "error" if any(request.error_mask) else "correct"
            cell = sizes[kind]
            cell["payload"].append(len(json.dumps(payload, ensure_ascii=False).encode("utf-8")))
            cell["haiku_task"].append(len(haiku.encode("utf-8")))
            cell["jev_body"].append(len(jev))
            cell["subjects"].append(len(request.candidate_subjects))
    report = {
        "schema": "c064-g6-phase2-payload-sizes-v1",
        "status": "MEASURED_LOCALLY_NOT_TRANSMITTED",
        "unit": "bytes (UTF-8) per exact pattern",
        "patterns": {k: len(v["payload"]) for k, v in sizes.items()},
        "build_or_minimization_failures": dict(failures),
        "sizes": {k: {m: quantiles(vals) for m, vals in v.items()} for k, v in sizes.items()},
        "prompt_versions": {
            "haiku": adapters.HAIKU_PROMPT_VERSION,
            "jev": adapters.JEV_PROMPT_VERSION,
        },
    }
    OUTPUT.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    failures_out = report["build_or_minimization_failures"]
    print(json.dumps({"patterns": report["patterns"], "failures": failures_out}))


if __name__ == "__main__":
    main()
