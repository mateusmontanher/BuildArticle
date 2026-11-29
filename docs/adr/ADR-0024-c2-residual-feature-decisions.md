# ADR-0024: C2 residual feature decisions (first observation, prior, numeric projection, exposure)

- **Status:** Accepted (researcher single approval matrix, C2, 2026-11-29)
- **Date:** 2026-11-29
- **Context milestone:** M1.1 C2, feature engineering and student-subject dataset materialization
- **Amends:** none. Implements `c1-p-contract-v1` (ADR-0023) without changing it.

## Context

The frozen C1 contract fixes the four P features, their formulas, the C1-B update table, C1-E
atomic batches and the C1-F transition rule. The C2 specification lists four points that C1 did
not settle operationally:

- **A.** whether the first causally positionable supervised observation of a history is a
  training row (C1 §25.10 left it explicit);
- **B.** which prior feeds alpha on training rows. C1 and `alpha_prior = "global_train_prior"`
  approve the global pi_train; the C2 specification proposes leave-one-student-out;
- **C.** how unavailable T (no prior duration) and V_UNAVAILABLE (n >= 2, no identifiable
  transition) become finite numbers in the model projection. The spec only says "imputation
  fitted on train";
- **D.** temporal adjacency and causal batches. These are already settled by C1-E/C1-F and are
  only verified here.

The exposure predicate of C1-B ("confirmed P30 exposure") was also made operational.

The factual layer was materialized first under approved rules only, and the impact of each
option was measured on it (aggregates in the C2 closure report).

## Decision

Register: [`data/manifests/c2_residual_decisions_v1.json`](../../data/manifests/c2_residual_decisions_v1.json).

| # | Decision | Measured impact (factual layer) |
|---|---|---|
| A | **Include** every causally positionable supervised observation, cold start included, with the C1 conventions (alpha = prior, V = 0 for n < 2, E* = 0 without prior exposure, T unavailable without prior duration). | 43,524 rows with `n_outcomes = 0` (34,249 first rows + 9,275 tied in the same first batch), 11.0% errors |
| B | Training rows use the **leave-one-student-out** prior pi_-u = (E - E_u) / (N - N_u) over PROJECT_TRAIN P30 primary outcomes (E = 110,244, N = 1,291,189). The **global** pi_train = 110,244/1,291,189 = 0.0853818 is frozen for validation, test and deployment. | pi_-u in [0.085024, 0.085608]; max abs alpha difference 0.00036 |
| C | Model projection only. Unavailable **T gets the PROJECT_TRAIN median** of available T feature values. **V_UNAVAILABLE gets the PROJECT_TRAIN mean** of V over rows with n >= 2 and at least one valid transition (cold-start zeros excluded). V = 0 for n < 2 is never imputed. No row is dropped for unavailable T or V. Parameters are frozen for later stages; internal cross-validation must refit them on its own fitting partition. | T unavailable 57,181 rows (4.4%), V unavailable 56,640 rows (4.4%) |
| D | Temporal adjacency and batches are **settled by C1-E/C1-F** and not reopened. | 203,570 student x day batches |
| E | Confirmed exposure = frozen G6.7 observation row (validated A1 source-only link of a non-quarantined attempt, `exposure = 1`) with subject in P30 and a temporal position. Exposure-only rows update E* and T (T only with an eligible duration), never alpha, V or transitions, and create no supervised row. Exposure is evidence of interaction, not of correctness, mastery or learning. | 62,932 exposure-only rows (53,896 UNOBSERVED, 9,036 AMBIGUOUS) |

The factual layer keeps every alternative reconstructible: `alpha` (global prior) and
`alpha_loso`, NULL + reason for unavailable T/V, `cold_start_outcome`, and all counters. Changing
a decision therefore re-projects `model_*` without recomputing histories.

## Consequences

- X keeps exactly `[alpha, e_star, v, t]` in the C1 order. Flags, counters, identifiers and y
  stay out of X.
- The training-only fitted quantities (pi or pi_-u, T/V fills) are frozen in the store's
  `preprocessing` table. Evaluation and deployment must reuse the frozen global values and must
  not refit on held-out data.
- Fills are constants, so the logistic regression cannot tell a filled value from an observed
  one. This is an accepted limitation of a four-feature contract that forbids indicator
  columns. The factual layer keeps the flags for sensitivity analyses.
- No new feature, clustering, architecture or substitute for R is introduced.
