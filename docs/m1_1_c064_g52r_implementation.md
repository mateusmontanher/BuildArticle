# C0.6.4 / G5.2-R — Partition Resolution & Preliminary Subject Eligibility (implementation)

Package: `src/buildarticle/data/c064/g52r/` (plus the guard `src/buildarticle/data/c064/outcome_guard.py`).
Tests: `tests/test_c064_g52r_{partition,residual_access,recompute,eligibility}.py`. Outputs (git-ignored):
`data/processed/m1_1_c064_g52r/{phase0,phase1,phase2,phase3,phase5,residual,qa}`; row-level material only under
each phase's `restricted/`. Tracked manifests: `data/manifests/c064_g52r_partition_protocol_v1.json`
(`APPROVED_POLICY_B`), `data/manifests/c064_g52r_preliminary_eligibility_policy_v1.json` (`PRELIMINARY_FROZEN`) and
the execution manifest `data/manifests/c064_g52r_partition_and_eligibility_manifest.json`. Decision record:
[ADR-0022](adr/ADR-0022-c064-student-disjoint-longitudinal-benchmark.md). pt-BR report:
`data/reports/m1_1_c064_G52R_RELATORIO_pt-BR.md`. Bundle (git-ignored):
`data/reports/m1_1_c064_G52R_PARTITION_AND_ELIGIBILITY_BUNDLE.zip`.

## Purpose

G5 (section 20.1) read the G1 contract clause 9.3 ("do not reclassify students of provider-reserved partitions as
training") at the event level and BLOCKED supervised training, because the 114,688 provider `dev`/`test` events of
project-train students are training events under ADR-0014. G5.1-R / G5.1-R.1 then changed the annotations of two
subject/corpus pairs, which made the G5 statistics stale. G5.2-R resolves the partition contradiction, implements
and verifies the approved partition protocol, recomputes the G5 evidence on the current annotations, reconciles the
stale register and produces a preliminary (non-definitive) subject eligibility policy. It is source-only: no
outcome, token label, answer, reference translation, held-out row or population-B unit is read, no model is
trained, and no external semantic processing is done.

## Modules and commands

All commands: `.venv\Scripts\python.exe -m buildarticle.data.c064.g52r.<module> [args]` from the repository root.

| Module | Phase / agent | Responsibility |
|---|---|---|
| `common` | all | paths, write ownership per phase, expected baseline values |
| `baseline` | 0 / A | read-only baseline and lineage audit of the post-G5.1-R.1 state (83 checks, `baseline_fingerprint`); audit hook fails the run if a forbidden file is opened |
| `partition_audit` | 1 / B | provider-partition vs project-split investigation: contingency, temporal ordering, retention and subject-coverage loss per policy (A1/A2/A3/B/C), decision package, ADR-0022 draft |
| `outcome_audit` | 1 / B | static audit of every prior outcome access (14 stages x 8 axes: decoded, stored, aggregated, used in training / features / eligibility / selection / split) and residual risks R1-R7 |
| `partition` | 2 / C | protocol v1 (Policy B): `build` (write-once manifest + restricted training-event table + migration diff), `verify` (invariants I1-I6, 14 checks), `rollback-check` |
| `residual_access` | residual / R | R2/R3 remediation: outcome-source inventory (20 sources, 56 files), guard registry, C0.6.3 bundle split-only investigation and sanitized replacement ZIP |
| `recompute` | 3 / D | G5.2-G5.5 recomputation by calling the G5 functions on the current annotations; control reproduction on the pre-G5.1-R snapshot; before/after attribution; reliability reconciliation |
| `stale` | 4 / D | disposition of every row of the 55-row G5.1-R.1 stale register |
| `eligibility` | 5 / E | `compute` / `package` / `all`: `g5.policy.run` under three reliability inputs, Gate 2 package, DRAFT policy; `freeze_manifest` only with a researcher approval record |
| `verify` | 6 / F | stdlib-only independent QA (126 checks) plus quality gates; imports only `outcome_guard` and `common` |
| `bundle` | 7 / G | `manifest` (execution manifest) and `bundle --final-commit <sha>` (deterministic sanitized ZIP with a restricted-data scan) |

Order of execution:

```
baseline -> partition_audit, outcome_audit -> [Researcher Gate 1] -> partition build -> partition verify
-> partition rollback-check -> residual_access -> recompute -> stale -> eligibility all -> [Researcher Gate 2]
-> eligibility freeze (approval record) -> stale (re-run) -> verify -> bundle manifest -> bundle bundle
```

## Phases and gates

* **Phase 0 (baseline).** 83/83 checks; `baseline_fingerprint` `52505f9d…1a09`; the production store
  (`c9af18ea…4303`, 145 revisions) and split-v1 are unchanged.
* **Phase 1 (investigation).** Diagnosis: a contradiction of interpretation, not of text or implementation (clause
  9.3 speaks of students; no SLAM `en_es` student is provider-reserved). Agent recommendation: C (B + provider strata
  + provider-train-only sensitivity run). Outcome-access audit: outcomes were *used* only in the C0.5 smoke fits
  (project-train x provider-train); no outcome of any student was used for split assignment, eligibility or
  selection.
* **Researcher Gate 1.** Policy **B** approved (not C): split-v1 is the only experimental partition, provider labels
  are provenance metadata, no mandatory provider-stratified reporting and no sensitivity run. The M1 outcome guard
  was approved. ADR-0022 records the decision and the G1 9.3 amendment.
* **Phase 2 (implementation).** Protocol `c064-partition-protocol-v1`, semantic fingerprint `82fa25f5…aa8e7d`;
  0 students and 0 events moved; 535,638 = 420,950 + 58,134 + 56,554; invariants 14/14; rollback = mark the
  manifest SUPERSEDED (additive layer, no data restore).
* **Interruption and resume.** The first run stopped in phase 3 on an account weekly usage limit (HTTP 429). Commit
  766a7c2 is the PARTIAL checkpoint. The interrupted Agent-D draft was quarantined
  (`recompute_PARTIAL_agentD.py.txt`, not importable), reviewed before execution (decision REPAIR, 16 findings,
  `phase3/sanitized/partial_draft_review.md`) and only the repaired module was run.
* **Residual outcome-access remediation (researcher-authorised, bounded).** 20 outcome-bearing sources registered;
  all 56 files on disk (41 without AppleDouble stubs; 32 real files previously unguarded) are now refused by
  `guard_c064_path`; runtime tripwire `outcome_guard.outcome_audit()`. The C0.6.3 presence bundle held row-level
  outcomes of 5 students: 2 train, 2 validation, 1 test (12/11/7 events); in the C0.6.4 `en_es` selection, 1
  validation student with 6 events. Original bundle sha256 unchanged; a sanitized replacement was written.
* **Phase 3 (recompute).** Control: 25/25 G5 tables byte-identical on the pre-G5.1-R snapshot. G5 vs G5.2-R:
  49,059 cells, 1,666 changed, 0 unexplained; every change comes from the 144 remediation revisions (partition
  contribution 0). Sensitivity: 144 cells, 408 monotonicity comparisons, 0 violations.
* **Phase 4 (stale).** 55 rows: 24 REGENERATED, 7 SUPERSEDED, 23 HISTORICAL_ONLY, 1 DEFERRED_WITH_JUSTIFICATION,
  0 STILL_STALE, 0 PENDING_PHASE5.
* **Phase 5 (eligibility).** Scenarios A/B/C are the unchanged G5 definitions; three reliability inputs for the two
  remediated pairs: (i) carry-over G5 flags, (ii) reassessed `MINOR_CONCERNS` (primary), (iii) mechanical
  retrospective. Remediation alone moved 0 subjects across any threshold; all membership changes come from the
  reliability input.
* **Researcher Gate 2.** Scenario `B_intermediate` (>= 100 students with >= 5 exposures on >= 3 active days; >= 25
  STAPLE exercises for the bank) with input (ii); `Habías` kept unlabelled (pluperfect exclusion prevails, 145
  revisions unchanged); `passive_voice` BANK_ONLY; `attributive_adjective` SLAM-only training candidate, excluded
  from the shared list; C0.6.3 exposure disclosed, validation student kept. Policy frozen as `PRELIMINARY_FROZEN`
  (fingerprint `d4c76ae1…8fce1`, draft `36b2f237…05fb8`).
* **Phase 6 (QA).** Independent verifier 126/126 PASS; mypy --strict 409 files, pytest 1599 passed, ruff and
  `uv lock --check` pass.

## Results

| Scenario B, input (ii) | Count | Subjects |
|---|---|---|
| Training candidates | 27 | 22 shared + 5 SLAM-only |
| CANDIDATE_SHARED | 22 | see `phase5/sanitized/eligibility_decision_package.md` |
| CANDIDATE_SLAM_ONLY | 5 | attributive_adjective, gender_number_agreement, preposition_article_contraction, formal_informal_address, copula_selection |
| BANK_ONLY | 9 | connectors, existential_constructions, passive_voice, conditional_hypothetical, modal_verbs, comparison_degree, future_reference, past_imperfective, present_perfect |
| INSUFFICIENT_SUPPORT | 2 | relative_clauses, subjunctive |
| SEMANTIC_REVIEW_REQUIRED | 0 | — |

Versus G5 under B (26 / 21 / 5 / 9 / 1 / 2): `pronouns.formal_informal_address` enters training (SLAM-only) and
`verb_forms.person_number_agreement` becomes shared, both because of the reliability input, not the support
statistics.

## Guarantees and limitations

* **Application-level guard, not filesystem enforcement.** `outcome_guard` and the G5 access layer protect only code
  paths that use them or run inside `outcome_audit()`. A shell, an editor, a subprocess, C extensions that skip
  CPython audit events, or a person or agent with workspace access can still read the registered files. Isolation of
  held-out outcomes would need filesystem measures (separate accounts, ACLs, encryption, moving the sources out of
  the workspace) that were not authorised.
* **Aggregates already seen.** Descriptive held-out outcome rates from M1 / Gate A (risk R1) cannot be withdrawn.
* **Same-model reliability.** The evidence for `formal_informal_address@SLAM` and `person_number_agreement@STAPLE` is
  AI-only. G5.1-R and G5.1-R.1 used the same reviewer model (Sonnet), and discovery used one heuristic per defect.
  `MINOR_CONCERNS` is a researcher-approved reassessment, not an independent estimate. The mechanical retrospective
  flag is not independent evidence.
* **No human or cross-family validation** of any annotation.
* **Habías.** One SLAM prompt stays unlabelled for `formal_informal_address` by the pluperfect exclusion. This is a
  definition clarification and does not change membership.
* **Held-out exposures are descriptive.** Provider-partition counts of held-out students come from G1 manifest
  aggregates; no held-out row-level file was opened.
* **C0.6.3 disclosure.** Row-level outcomes of 3 held-out students (18 events) were exported in the C0.6.3 review bundle (commit d8364ca). Whether
  anyone viewed the rows is unknown, and the rows were not used for any decision. The one `en_es` validation
  student (1/519 students, 6/147,804 events) stays in validation and the exposure is disclosed.
* **Policy B claims.** This is a custom SLAM-derived student-disjoint longitudinal benchmark. It is not comparable
  with the SLAM 2018 shared task. Prior decoding of outcomes is disclosed, not excluded.

## How to reproduce

The analysis commands need the local restricted inputs (G1 training events, production store, split-v1). None of
them calls a model or the network. Write-once artefacts refuse replacement with different content.

```
python -m buildarticle.data.c064.g52r.baseline
python -m buildarticle.data.c064.g52r.partition_audit
python -m buildarticle.data.c064.g52r.outcome_audit
python -m buildarticle.data.c064.g52r.partition verify          # build is write-once; rollback-check is read-only
python -m buildarticle.data.c064.g52r.partition rollback-check
python -m buildarticle.data.c064.g52r.residual_access
python -m buildarticle.data.c064.g52r.recompute
python -m buildarticle.data.c064.g52r.stale
python -m buildarticle.data.c064.g52r.eligibility all
python -m buildarticle.data.c064.g52r.verify                    # independent QA + quality gates
python -m buildarticle.data.c064.g52r.bundle manifest
python -m buildarticle.data.c064.g52r.bundle bundle --final-commit <sha>
```

The bundle step scans every member against the actual restricted values (store prompt keys, split-v1 student refs
and group keys, C0.6.3 slice student-ref prefixes, SLAM event ids, absolute paths, outcome-like CSV columns) and
refuses on any hit. It writes the ZIP deterministically and records path, size, sha256 and member count in the
execution manifest's `bundle` block, which is excluded from the semantic fingerprint.

## What is NOT established

* Definitive supervised eligibility of any subject, outcome support per subject, or authorisation to train any
  model. The frozen preliminary policy remains subject to G6/G7 evidence.
* That the Policy B protocol is leakage-free.
* Corpus-wide omission rates for the two remediated subjects.
* Comparability with the SLAM 2018 shared task.
* Any G6 step. G6 still needs its own researcher authorisation for outcome access and for any external semantic
  processing. Population B stays DEFERRED.
