"""Versioned diagnostic expectations for the G3 re-run of the 12 G2 sentence pairs (24 prompts).

The G2 expectation files are never edited. v2 expectations differ from v1 only where taxonomy v2 renamed or
redefined a subject, and every difference is listed with its rationale. The suite was authored during taxonomy
development and is regression evidence, not independent gold.
"""

import json
from typing import Any

from buildarticle.data.c064.g3 import common as c

RENAMES = {"noun_phrase.adjective_placement": "noun_phrase.attributive_adjective"}
REMOVED_IDS = {"verb_forms.copula_auxiliary_selection"}
OUT = c.OUT / "diagnostics"


def _map_list(xs: list[str], changes: list[dict[str, str]], where: str) -> list[str]:
    out = []
    for x in xs:
        if x in RENAMES:
            changes.append(
                {
                    "where": where,
                    "from": x,
                    "to": RENAMES[x],
                    "reason": "ID renamed in v2; same measured concept",
                }
            )
            out.append(RENAMES[x])
        elif x in REMOVED_IDS:
            changes.append(
                {
                    "where": where,
                    "from": x,
                    "to": "",
                    "reason": "narrowed: auxiliary-only evidence no longer qualifies",
                }
            )
        else:
            out.append(x)
    return out


def build() -> dict[str, str]:
    exp = c.jl_read(c.G2_PILOT / "diagnostics/diagnostic_expected_labels.jsonl")
    pairs = c.jl_read(c.G2_PILOT / "diagnostics/diagnostic_pairs.jsonl")
    all_changes: list[dict[str, str]] = []
    exp2: list[dict[str, Any]] = []
    for e in exp:
        ch: list[dict[str, str]] = []
        e2 = dict(e)
        e2["expected_core"] = _map_list(
            e["expected_core"], ch, f"{e['diagnostic_id']}.expected_core"
        )
        e2["expected_absent"] = _map_list(
            e["expected_absent"], ch, f"{e['diagnostic_id']}.expected_absent"
        )
        e2["expectation_version"] = "diagnostic-expectations-g3-v2"
        e2["changes_from_g2_v1"] = ch
        all_changes += ch
        exp2.append(e2)
    pairs2: list[dict[str, Any]] = []
    for p in pairs:
        ch = []
        p2 = json.loads(json.dumps(p))
        p2["expected_shared_subjects"] = _map_list(
            p["expected_shared_subjects"], ch, f"{p['pair_id']}.expected_shared_subjects"
        )
        d = p2["expected_language_specific_differences"]
        for k, v in d.items():
            d[k] = _map_list(v, ch, f"{p['pair_id']}.{k}")
        p2["expectation_version"] = "diagnostic-expectations-g3-v2"
        p2["changes_from_g2_v1"] = ch
        all_changes += ch
        pairs2.append(p2)
    meta = {
        "expectation_version": "diagnostic-expectations-g3-v2",
        "supersedes": "diagnostic-expectations-g2-v1 (immutable)",
        "g2_expected_labels_sha256": c.sha256_lf_file(
            c.G2_PILOT / "diagnostics/diagnostic_expected_labels.jsonl"
        ),
        "g2_pairs_sha256": c.sha256_lf_file(c.G2_PILOT / "diagnostics/diagnostic_pairs.jsonl"),
        "g2_suite_sha256": c.sha256_lf_file(c.G2_PILOT / "diagnostics/diagnostic_suite.jsonl"),
        "changes": all_changes,
        "change_count": len(all_changes),
        "rationale": "only ID renames/removals required by taxonomy v2 (adjective_placement -> attributive_adjective); no expected concept was added, removed or reinterpreted; the suite was authored during taxonomy development and is not independent gold",
    }
    return {
        "diagnostic_expected_labels_v2.jsonl": c.jl_text(exp2),
        "diagnostic_pairs_v2.jsonl": c.jl_text(pairs2),
        "diagnostic_manifest.json": json.dumps(meta, indent=2, ensure_ascii=False, sort_keys=True)
        + "\n",
    }


def freeze() -> dict[str, str]:
    shas = {}
    for name, text in build().items():
        p = OUT / name
        if p.exists() and p.read_text(encoding="utf-8") != text:
            raise FileExistsError(f"{p} is frozen and differs")
        c.write_text(p, text)
        shas[name] = c.sha256_text(text)
    return shas
