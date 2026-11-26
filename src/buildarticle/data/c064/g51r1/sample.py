"""Group B — reproducible stratified random sample of the 136 promoted G5.1-R corrections (15 STAPLE + 15 SLAM).

Procedure (frozen before review): read the G5.1-R correction manifest (fingerprint must equal the promoted one), split
by corpus, sort each stratum by ``correction_id``, then draw with ONE ``random.Random(20261125)`` instance:
``rng.sample(STAPLE, 15)`` first, then ``rng.sample(SLAM, 15)``. The sample estimates agreement within the corrected
population only.
"""

import random
from typing import Any

from buildarticle.data.c064.g51r1 import common as c

ORDER = ("STAPLE", "SLAM")


def load_g51r_corrections() -> dict[str, Any]:
    man = dict(c.read_json(c.G51R_RESTRICTED / "correction_manifest.json"))
    if man["manifest_fingerprint"] != c.G51R_CORRECTION_MANIFEST_FP:
        raise ValueError("G5.1-R correction manifest fingerprint differs from the promoted manifest")
    return man


def draw(corrections: list[dict[str, Any]], seed: int = c.SEED, n: int = c.GROUP_B_PER_CORPUS) -> list[dict[str, Any]]:
    rng = random.Random(seed)
    out = []
    for corpus in ORDER:
        stratum = sorted((x for x in corrections if x["corpus"] == corpus), key=lambda x: x["correction_id"])
        for x in rng.sample(stratum, n):
            out.append(x)
    return out


def manifest(man: dict[str, Any]) -> dict[str, Any]:
    chosen = draw(man["corrections"])
    rows = [
        {"sample_id": "b51r1-" + c.h("c064-g51r1-sample", x["correction_id"])[:16], "correction_id": x["correction_id"],
         "correction_fingerprint": x["correction_fingerprint"], "defect": x["defect"], "corpus": x["corpus"],
         "phase": x["phase"], "prompt_key": x["prompt_key"], "subject_id": x["subject_id"],
         "operation": x["operation"], "previous_rule": x["justification"]["rule"],
         "previous_decision": x["justification"]["decision"]}
        for x in chosen
    ]  # fmt: skip
    body = {
        "schema": "c064-g51r1-group-b-sample-v1",
        "seed": c.SEED,
        "procedure": "per corpus sorted by correction_id; one random.Random(seed): sample(STAPLE,15) then sample(SLAM,15)",
        "source_correction_manifest_fingerprint": man["manifest_fingerprint"],
        "population": {k: sum(1 for x in man["corrections"] if x["corpus"] == k) for k in ORDER},
        "rows": rows,
    }
    return {**body, "sample_fingerprint": c.fp(body)}
