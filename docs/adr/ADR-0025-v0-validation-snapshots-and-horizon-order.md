# ADR-0025: V0 validation preparation, external attribution scope and green-window order

- **Status:** Accepted (researcher answers to the consolidated V0 decision matrix, 2026-11-29)
- **Date:** 2026-11-29
- **Context milestone:** V0, validation population preparation and prequential snapshots
- **Amends:** none. Applies ADR-0022 (Policy B), ADR-0023 (`c1-p-contract-v1`) and ADR-0024
  (C2 decisions) to PROJECT_VALIDATION without changing them.
- **Decision register:** `data/manifests/v0_decision_register_v1.json` (fingerprint recorded
  in `data/manifests/v0_validation_authorization_v1.json`).

## Context

P is trained only on PROJECT_TRAIN (C2). Its hyperparameter selection and scientific evaluation
need the 519 PROJECT_VALIDATION students prepared with the same frozen pipeline, plus an outcome
index for H = 1, H = 3, 5, 10 and H(P) in 5..10. Three points were open:

1. **Local processing.** No earlier authorization covered reserved validation records.
2. **Cache misses.** The frozen A1 and G6.6 caches covered 3,574 of 3,807 validation prompts and
   32,341 of 35,172 erroneous attempts. The rest needed the frozen external classifiers.
3. **Order inside exact-time batches.** Provider `days` has about 86 s resolution. C1-E forbids
   ids from creating precedence for features, but H > 1 needs "the next H outcomes".

## Decision

- **D0, local processing.** Authorized by the V0 mission directive. PROJECT_TEST stays
  forbidden. No training, no predictive metric, no promotion to training caches.
- **D1, external attribution (conditional).** 233 A1 source-only prompts and the G6.6
  patterns without frozen attribution (2,634 + 139 dependent on the new annotations). Both use
  the unchanged frozen protocols, Claude Code subscription subagents (`claude-haiku-5-5`),
  batch 25 and a USD 0 API ceiling. Outputs stay in the V0 restricted namespace. BLK-1 (use of
  Haiku labels for training) remains unresolved.
- **D2, green-window order.** The primary rule is `SESSION_INDEX_PARTIAL_ORDER_V1`:
  - exact `days` first;
  - inside one batch, the provider exercise index orders attempts of the same audited session;
  - unverified or cross-session ties stay unordered;
  - anchor-batch outcomes count only when their precedence after the anchor is established;
  - a boundary that cuts an unordered set is `ORDER_AMBIGUOUS`.

  `ANCHOR_INCLUSIVE_SUBSEQUENT_BATCHES_V1` (no order inside a batch) is kept as the
  sensitivity control. D2 applies only to the evaluation index for H > 1. Features, counters,
  pre-batch atomicity and H = 1 are unchanged.

## Consequences

- One versioned pipeline (`buildarticle.data.v0`) produces three isolated stores sharing one
  snapshot identity: observations, inputs and evaluation. The C2 engine is reused with one
  backward-compatible keyword (`emit_all`). `scripts/v0_engine_equivalence.py` proves that the
  1,291,189 frozen C2 rows are unchanged.
- An input snapshot exists for every placed P30 exposure, so prediction inputs never depend on
  outcome availability. H = 1 eligibility lives only in the evaluation store.
- All 57,870 validation sessions passed the index audit: unique indices, index never against
  `days`, index never against provider order. D2 therefore applied to every session. `days` is
  constant inside every session, so the clock check carries no information. Precedence rests on
  the provider definition of the id ("the next 2 digits denote the index of this exercise within
  the session", sharedtask.duolingo.com/2018) and on 100% agreement with the provider file order.
- The independent QA reproduces both rules with a different (interval) formulation.
- Two A1 prompts (4 attempts) were quarantined by the frozen retry limit and stay without
  candidates. No label is invented for them.
