# C0.6.4 / G3.1-FC - Conceptual decisions for `c064-shared-es-en-v2.1`

Status: AI_ASSISTED_ONLY (executor Claude Sonnet 5.5; independent review A2c by a separate Sonnet agent, definitions only). Nothing here is human expert validation.
Rules followed: v1 and v2 are immutable; the 38 subject IDs, domains, applicability, equivalence statuses and recommendation flags are unchanged; no category was added, removed or merged; every modification is in `taxonomy_errata_matrix.csv` with its change type and whether it can change model inference; no change was made after any v2.1 classifier output existed.

## Decisions preserved from G3

- gender_number_agreement explicit agreement rules; Spanish-only copula_selection; ir a / be going to excluded from infinitive complements; raw multilabel annotation of universal categories; attributive_adjective outside the shared recommendation vocabulary; the narrow opaque-formula exception (inventory of ten strings, whole-prompt scope).

## Decisions taken in v2.1

- N1 (boundary_rule_correction): suppression = exact membership in a closed ten-string inventory; all other formulas analysable.
- N2 (documentation_correction): the v2 statement 'widens nothing' is replaced by the true description of the v1->v2 widening (+4 strings) and scope narrowing.
- N3 (boundary_rule_correction + evidence_rule_correction): token-level co-reference criterion for reflexive_constructions vs object_pronouns, coexistence allowed.
- N4 (documentation_correction): present_simple baselines named (identity vs v1/v2, broadening vs C0.6.3).
- D1-D3 (limited_semantic_alignment): definitions name the form (future constructions, progressive construction, where the past marking sits).
- D4 (definition_clarification + boundary_rule_correction): English -thing/-one extension stated as language-specific; Spanish algo/alguien + adjective excluded explicitly; no equivalence forced.

## Known limitations carried over (not in scope)

A2b minor items N5-N14 (e.g. EN 'Please' not in the frozen inventory while ES 'Por favor' is; global tense rule vs English do-support wording) are not corrected here; they are documented as known minor limitations.

## What G3.1-FC does not decide

Conceptual equivalence, distributional equivalence and predictive equivalence remain separate; nothing here establishes predictive transfer between SLAM and STAPLE.
