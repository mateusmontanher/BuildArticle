"""Render the frozen G1 contracts as human-readable documents (generated from ``contract.py``)."""

from __future__ import annotations

import json

from buildarticle.data.c064.g1 import contract as k


def _bullets(items: tuple[str, ...] | list[str]) -> str:
    return "\n".join(f"- {i}" for i in items)


def dataset_selection() -> str:
    return f"""# G1 dataset selection contract ({k.CONTRACT_VERSION})

## Historical supervised dataset
- dataset: {k.SLAM_DATASET}, release {k.SLAM_RELEASE}, track `{k.SLAM_TRACK}`
- prompt language `{k.SLAM_PROMPT_LANGUAGE}`, response language `{k.SLAM_RESPONSE_LANGUAGE}`,
  direction `{k.SLAM_DIRECTION}` (G0 id `{k.SLAM_DIRECTION_G0_ID}`): the ONLY historical direction
- included modalities: {", ".join(k.INCLUDED_MODALITIES)}; excluded: {", ".join(k.EXCLUDED_MODALITIES)}
- session types kept: {", ".join(k.INCLUDED_SESSION_TYPES)} (stored apart from the modality)
- no minimum history: {json.dumps(k.MINIMUM_HISTORY_POLICY)}

## Exercise bank
- dataset: {k.STAPLE_DATASET}, subset `{k.STAPLE_PAIR}`, direction `{k.STAPLE_DIRECTION}`,
  role demonstration_exercise_bank; it is NOT a source of student histories or outcomes

## Event eligibility (sequential gates)
{_bullets(k.EVENT_ELIGIBILITY_RULES)}

## Prompt provenance
{json.dumps(k.PROMPT_PROVENANCE_POLICY, indent=2, ensure_ascii=False)}

## Identities
{json.dumps(k.EVENT_IDENTITY_CONTRACT, indent=2, ensure_ascii=False)}

## Prompt identity
{json.dumps(k.PROMPT_IDENTITY_CONTRACT, indent=2, ensure_ascii=False)}

### Normalization rules ({k.PROMPT_NORMALIZER})
{_bullets(k.NORMALIZATION_RULES)}

## Outcome contract
{json.dumps(k.OUTCOME_CONTRACT, indent=2, ensure_ascii=False)}

## Licensing
{json.dumps(k.LICENSING_STATUS, indent=2, ensure_ascii=False)}

## Known limitations
{_bullets(k.KNOWN_LIMITATIONS)}
"""


def shared_taxonomy() -> str:
    return f"""# Shared taxonomy contract (frozen in G1; executed in G2)

{json.dumps(k.SHARED_TAXONOMY_CONTRACT, indent=2, ensure_ascii=False)}

G1 prepares two unlabeled prompt inventories (`slam_prompt_inventory`, `staple_prompt_inventory`)
that share the column prefix `{", ".join(k.INVENTORY_COMMON)}`. No tag, subject, classifier
output or frequency estimate exists; subject equivalence between Spanish and English prompts is
NOT empirically verified.
"""


def heldout_policy() -> str:
    return f"""# Held-out outcome policy

{json.dumps(k.HELDOUT_OUTCOME_POLICY, indent=2, ensure_ascii=False)}

Training outcomes (frozen-train students only) live in `slam_train_outcomes` (`event_id`,
`Y_error`). Validation and test event indexes carry no outcome column; their outcome validity is
unverified by design. Instrumented evidence: the manifest field
`operational.label_decodes_by_split` lists only `train`.

Provider partition vs frozen split: the frozen split-v1 is student-level (ADR-0014). Events of a
frozen-train student that come from the provider dev/test files are training events (their label
is read from the `.key` file only after the student's split was resolved from metadata). The
provider partition stays as the event field `original_split`.
"""


def model_scope() -> str:
    return f"""# Model scope

{json.dumps(k.MODEL_SCOPE, indent=2, ensure_ascii=False)}
"""


def all_documents() -> dict[str, str]:
    return {
        "contracts/dataset_selection.md": dataset_selection(),
        "contracts/shared_taxonomy_contract.md": shared_taxonomy(),
        "contracts/heldout_outcome_policy.md": heldout_policy(),
        "contracts/model_scope.md": model_scope(),
    }
