# ADR-0023: C1 closure — P feature vector `[alpha, E*, V, T]`; R removed from the active architecture (amends ADR-0006 and spec §3/§11.2 feature list)

Status: **Accepted (C1 closure, researcher authorization, 2026-11-29)**.

## Context

The classical error-risk function P was specified with five per-subject features
`[alpha, E*, T, V, R]`, where R is the lesson variation `alpha_after_lesson - alpha_before_lesson`
(README, ADR-0006, spec §11.2 cold-start convention "R = 0 without a comparable pair"). C1 fixed
the temporal and observation contract for the Policy B training population (C1-A to C1-F). The
researcher approved the C1-C rule that R is `R_UNAVAILABLE` without a certified pedagogical
boundary, reserved R = 0 for legitimate cold start, and made R's permanence in P conditional on a
quantitative availability audit.

The C1-R audit (`data/reports/c1_r_availability_audit_20261129.md`) found that the SLAM source
recovers provider sessions but certifies no pedagogical lesson boundary, so **0 of 1,291,189**
Policy B training P30 positions can compute R under the approved rule (all
`R_UNAVAILABLE_NO_BOUNDARY`, no legitimate cold start). Keeping R would make its coefficient
non-identifiable and, if only R-available rows were used, would remove the entire training
population. Unapproved counterfactual ceilings (provider `lesson` sessions treated as certified)
were 96.1% / 46.1% and are not lesson definitions.

## Decision

1. The active, canonical feature vector of P is `X_P = [alpha, E*, V, T]`, code names
   `("alpha", "e_star", "v", "t")`, in this order. It is locked in `configs/default.toml`
   (`locked.p_features.vector`) and in `buildarticle.data.c1.contract.P_FEATURES`; both are
   tested to agree.
2. R is removed from the active architecture. The cold-start convention
   `r_before_comparable_pair` is removed from the configuration. No substitute, proxy or
   imputation of R is defined.
3. R remains documented as a possible future extension, admissible only through a new versioned
   decision backed by logs with certified pedagogical lesson boundaries and a new availability
   audit.
4. The approved C1 rules are frozen in `buildarticle.data.c1.contract` and the manifest
   `data/manifests/c1_contract_v1.json`: C1-A grain; C1-B exposure updates E* and (with confirmed
   association and valid or imputed duration) T, while alpha and V update only with observed
   primary outcomes; C1-C as above; C1-D negative durations imputed by the approved train mean,
   missing durations preserved; C1-E shared pre-batch state for exact-time ties, no transitions of
   unidentifiable order; C1-F raw alternation rate as primary V, `2p(1-p)` correction as
   sensitivity only. The alpha formula is unchanged.

## Consequences

- No active component requires R; future training code must call
  `require_p_features` (or compare with the locked config) and therefore expects four features.
- The historical C0.5 smoke implementation `buildarticle.data.micro_pilot_ml` (five values,
  session-proxy R) and the frozen G1 contract text that lists `alpha, E*, T, V, R` are preserved
  unchanged as historical records (cited by line/fingerprint in frozen audits); they are not active
  components of P.
- The whole-config hash changes; `split-v1` validation reports its designed `CONFIG_HASH` warning
  while split parameters are unchanged. No dataset, G6/G7 output or historical fingerprint changes.
- The hypothesis that a per-lesson alpha delta carries its own signal is not testable offline in
  this publication. The comparison of P with Jev and Qwen3 14B is unaffected.
