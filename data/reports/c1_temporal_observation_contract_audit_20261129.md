# C1 integrated temporal and observation contract audit

**29 November 2026 · Policy B · en_es · Read-only evidence review**

**Disposition:** C1 remains open. The historical tie discrepancy and recoverable attempt/session identity pass. G6.7 fails the approved duration-validity contract because it stores negative source values in its numeric duration field. Exposure-only updates, lesson boundaries and the final variability contract require researcher decisions. C2 has not begun.

## 1. Execution and access boundary

Windows, PowerShell, Python 3.12.10 from the repository environment, Git 2.56.0.windows.1, repository `C:/Users/leand/projects/BuildArticle`. Initial branch `main`, HEAD `1085c4e990ef7c0777450e3451a125c0ff5894c5`. Initial status had zero staged or unstaged tracked changes and 23 pre-existing untracked entries. These were `.codex/`, `SKILL.md` and 21 early review/closure bundle ZIPs or bundle-audit files under `data/reports/`. Final comparison checked HEAD and tracked diffs. This report was the only artifact created by the audit.

The frozen Policy B manifest and membership loader verified the semantic contract, split hash and restricted membership file, then reconciled the training event metadata. Before reading either database's token or observation contents, the audit verified both stores' complete event/student/provider/replay-rank projections against that same whitelist. All 535,638 events and 1,815 students matched. Provider provenance within this project-training population was 420,950 provider TRAIN, 58,134 DEV and 56,554 TEST attempts. Those labels refer to provider files. Policy B assigns an entire student history to one project split. No project validation/test observation was accessed. Split assignments were consulted as partition metadata. The raw provider files mix project partitions and were left closed; source-level empirical checks used the frozen G6 projection retaining original IDs and headers. SQLite connections used `mode=ro&immutable=1`, `query_only=ON` and memory-only SQL temporary storage. No replay, inference, model fit or network request was executed.

## 2. Sources and fingerprints

The file digests below are SHA-256. The G6 token projection's logical digest was recomputed over the complete approved row stream and matched the frozen record. The G6.7 database's physical digest was independently checked against the G7 source QA record. The G6.7 logical digest below is the recorded manifest value bound to that physical artifact.

| File under `data/manifests/` | SHA-256 |
|---|---|
| `split-v1.csv` | `6f86705cbd1c97854d1f5a402d9a0bbb83640f0186d4f41343f4bc87757491db` |
| `c064_g1_selection_manifest.json` | `8a6057825d4f3c2c0da9f445918ff22fca6de6cdf7607d856a785e4e866fff87` |
| `c064_g5_subject_eligibility_manifest.json` | `9189170e4dbab266de8314d8e9f4fd3a286a31ab821d65ae91889e53dd37bfde` |
| `c064_g52r_partition_protocol_v1.json` | `5ef81adb89638a534374d568fe6b7796fad3a3566464dd2fa4c4357ae95ca056` |
| `c064_g52r_partition_and_eligibility_manifest.json` | `c1260605e31c663842e2af869dae41d519fb8c2872c7854bb21d1cf3fa87b18b` |
| `c064_g6_phase1_closure_manifest.json` | `6a9834575aaf8f808efd8f68ba37350df41366be9648b263209709d3f17a26c1` |
| `c064_g67_manifest.json` | `7ba9d1209f06c9b8ffd36287fd3ae34849e4df2c11c3a8a55f62c8523dc21815` |
| `c064_g68_closure_manifest.json` | `1eadd66a73cb6821d9dda0a5fd1a9f590f8df43a4a8b6be82479c9dbd4a12b45` |
| `c064_g7_eligibility_policy_v1.json` | `f15ebe779dc01fa360ca6a8511a46d5cb3201a7e61e62d596d6d724508d7432e` |
| `c064_g7_researcher_approval_v1.json` | `949e2195a5e2606999d03b4a95b699bd3c14098dad73715f79771df2f2b5cb1a` |
| `c064_g7_mask_train_primary_v1.json` | `6f1bbec588312bddf9f874a127439c90911db2b1d36eb3c2abab909f5e0c66cb` |

| Restricted artifact | Fingerprint |
|---|---|
| Policy B training membership gzip, physical | `84f383e59b2d8b5ae7ecd472a18a00a31a4061d80e44af78eddcaac123280b90` |
| `train_tokens_v1.sqlite3`, logical | `6ed4f9b25f4ba3a4deb0f828fd908ee8f29d27624962d3d9e640bb9946b52938` |
| `g67/v1/observations.sqlite3`, physical | `ed4b562ebd75868ba2079da9239b8885cd78ae1b759afeb3a08e59f9770a45df` |
| Same G6.7 database, recorded logical | `114c2f98b2b43ae6a82b24028e740ccfb4c780fabbfa73e9cbdf6c781bea8cdc` |

Read [provider baseline](../../datasets/baseline.py), [source field documentation](../../docs/data-sources.md), [M1 time policy](../../docs/adr/ADR-0010-slam-time-representation-and-policy.md), [Policy B](../../docs/adr/ADR-0022-c064-student-disjoint-longitudinal-benchmark.md), [G1 schema](../../src/buildarticle/data/c064/g1/contract.py), [G1 stream](../../src/buildarticle/data/c064/g1/stream.py), [G5 analysis](../../src/buildarticle/data/c064/g5/longitudinal.py), [G5 frozen report](../processed/m1_1_c064_g5/sanitized/RELATORIO_G5_pt-BR.md), [G6 parser](../../src/buildarticle/data/c064/g6/reader.py), [G6 authorization](../../src/buildarticle/data/c064/g6/source.py), [G6 token store](../../src/buildarticle/data/c064/g6/store.py), [G6.7 materializer and DDL](../../src/buildarticle/data/c064/g6/g67.py), [G6.8 statistics](../../scripts/g6_g68_statistics.py), [G6.8 integrity code](../../scripts/g6_g68_integrity.py), [G6.8 closure](../../docs/g6_g68_closure_ptbr.md), [G7 closure](../../docs/g7_final_closure_ptbr.md) and [G7 source QA](c064_g7_independent_source_qa.json).

## 3. Field provenance

| Field | Provider and G1 | G6 token projection → G6.7 | G6.8 / G7 |
|---|---|---|---|
| Original token ID | 12-character ID per token. G1 checks token identity and outcome alignment; train metadata CSV omits token IDs. | Exact ID in payload `tokens[].token_id`. G6.7 stores token count, event key and pattern/reference provenance. Ordered IDs can be recovered from the event key plus token count in this verified population. | Reports and masks leave underlying event/token identities in place. |
| Student | Header `user` → reversible namespaced ID → truncated SHA-256 split reference. G1 CSV column `student_id` carries that reference. | Original `user` retained in header. `student_ref` matches Policy B and verified header mapping for every event. The hashed reference alone does not recover the source pseudonym. | Aggregate student support. |
| Attempt | First ten ID characters → reversible `slam.en_es.a.` key. | Same key in token store and G6.7 `events.event_id`, propagated to subject observations. All 535,638 prefixes map uniquely. | G7 counts distinct attempts independently of canonical items and patterns. |
| Canonical exercise | G1 `canonical_item_hash` from track, format and annotated reference graph. Prompt key is separate. | G6.7 `events.item` agrees with G1 for every event. The same item may recur for a student under multiple attempt keys. Reference graph and pattern are post-response attribution evidence. | Eligibility uses pattern and event counts plus separate bank compatibility. |
| Session ID / exercise index | Token ID characters 1–8 / 9–10. Parsed by M1; G1 keeps both encoded in the attempt ID. | Retained in original tokens and event ID. G6.7 populates `session_id` only from a header key absent from this corpus; no separate exercise-index column. | Zero populated session-ID cells measures schema availability. Both fields remain recoverable from the retained keys. |
| `session`, `format` | Header category and exercise modality → G1 `session_type` and `modality`. | Original header values retained → G6.7 `session_type` and `format`. | Format and session-type summaries do not establish unique lesson boundaries. |
| `days` | Learner-relative fractional days; G1 parses and verifies nonnegative temporal coordinate. | Raw text in header and G6.7 `days_original`, numeric value in `days`. | Full precision supported. No civil timestamp. |
| `original_event_order` | G1 one-based ordinal over all source blocks for the student, concatenating provider TRAIN→DEV→TEST. | G6 token table carries separate Policy B `replay_order`, the rank among retained attempts. G6.7 `source_order` comes from G1 and retains gaps. | Source/storage ordinals are reproducible. Causal precedence at equal time needs separate authorization and evidence. |
| `tied_with_previous` | G1 `days_tie_with_previous` is set before eligibility filtering, using the previous accepted time coordinate in the raw student stream. | G6.7 `days_tie` copies that G1 flag. | G6.8 sums the flags. G7 preserves the inventory. |
| `time` | Raw header; legacy M1 `duration_of` maps missing/negative to null. G1 event CSV has no duration. | Raw header → `response_time_original`. G6.7 parses numeric values, including negatives, into `response_seconds`. | G6.8 `response_times` counts non-null numeric cells. G7 does not reclassify validity. |
| Exposure and outcomes | Binary token error label, 1 error and 0 correct. G1 train-only `Y_error` is attempt-level any-token-error. | Original binary labels in G6. G6.7 A1 candidates join to attempt-level subject observations. Raw semantic assessments, policy projections, NP5 and nullable `primary_y` remain distinct. | G6.8 aggregates the underlying observations; G7 applies the separate P30 subject mask without overwriting labels. |

## 4. Exact tie reconciliation

Both historical metrics cover all 535,638 retained G1 exercise attempts for Policy B training students, across all three provider provenances. G1 eligibility requires first occurrence of native attempt ID, reverse-translate or reverse-tap, authentic nonempty prompt, verified direction, classifiable canonical identity, a valid split assignment, finite nonnegative nondecreasing `days`, and aligned binary outcomes for every token in project train. G5's official-TRAIN-only sensitivity was separate from its chronology headline.

| Definition | Numerator / denominator | Rate |
|---|---:|---:|
| G5 recomputed equal `days` versus preceding **retained attempt of the same student**, sorted by G1 order, with event ID as fallback | 332,068 / 535,638 | 61.994855% |
| Same G5 numerator over comparable consecutive retained attempt pairs | 332,068 / 533,823 | 62.205637% |
| G6.8 count of inherited G1 flags against the source-stream predecessor, summed across G6.7 events | 394,147 / 535,638 | 73.584585% |

The exact difference is **62,079** flags. Of these, 61,636 follow a retained attempt with different `days`, with a source-order gap in every case. The remaining 443 flags occur on the first retained attempt of a student, where no retained predecessor exists. All 332,068 recomputed ties also carry the inherited flag. Inherited flags by provider provenance were 305,854 TRAIN, 44,449 DEV and 43,844 TEST. The audit verified inherited flag lineage and gap evidence without reopening excluded source blocks. Neither metric counts token siblings as separate attempts.

## 5. Independent temporal reconstruction

All comparisons used exact equality of source decimal coordinates, with up to three decimal places. No rounding or day-flooring was applied. SQL equality on the stored numeric coordinate independently reproduced the attempt totals, and no student/time group had multiple raw text representations. There were zero missing `days`, zero duplicate or non-increasing source ordinals within a student, and zero decreases in `days`.

| Grain and predecessor definition | Unit count | Equal predecessor | Comparable denominator |
|---|---:|---:|---:|
| Token stream flattened in original projection row order and token index order, including cross-student adjacency | 1,699,654 | 1,495,991 | 1,699,653 |
| Tokens flattened independently within each student, ordered by attempt source order then token index | 1,699,654 | 1,496,084 | 1,697,839 |
| Distinct student exercise attempts, across the 1,815 student histories | 535,638 | 332,068 | 533,823 |

For both token reconstructions, 1,164,016 equal pairs are within the same attempt, calculated by summing token count minus one for each attempt. The remaining equal pairs cross attempt boundaries: 331,975 in projection order and 332,068 within students. The projection stream metric includes adjacent learners' incomparable relative clocks and is descriptive only. Each student contributes one first token and one first attempt with no predecessor. Of the 332,068 student attempt ties, 327,662 cross attempts inside the same source session and 4,406 cross source sessions.

Grouping by student and exact `days` yielded 203,570 groups, including 45,961 singleton attempts and 157,609 tied groups covering 489,677 attempts (91.42%) and 1,552,287 tokens. The largest tie contained 41 attempts and the maximum token count across tied groups was 144. Among tied groups, 1,835 span multiple sessions and cover 16,050 attempts. The maximum was 13 sessions at one coordinate.

| Attempts per student/time group | Groups |
|---|---:|
| 1 | 45,961 |
| 2 | 67,628 |
| 3 | 44,016 |
| 4 | 22,398 |
| 5 | 16,930 |
| 6 | 3,753 |
| 7 | 1,563 |
| 8 | 518 |
| 9 | 153 |
| 10 | 112 |
| 11 or more | 538 |

The conservative C1 rule is a shared pre-event state for every attempt at the same exact `days` for a learner, including all subject siblings. Neither token order, exercise index nor physical file order establishes when a response became observable relative to an equal-time attempt's issuance. The older time ADR calls source order causal for sequencing but leaves the strict-cutoff exception open. This audit verifies ordering consistency and cannot verify that availability assertion. Any finer ordering requires an explicitly approved causal contract.

## 6. Session recovery and C1-C

All 1,699,654 projected tokens had a 12-character ID with the expected common attempt prefix and contiguous two-digit positions starting at 01. The prefix encoded reversibly to exactly the stored G1/G6.7 event ID for every attempt. Unique event IDs combined with contiguous unique positions prove token uniqueness in this population. The first eight characters yield **207,976 sessions**, with zero student collisions, mixed session types, noncontiguous retained session runs, exercise-index reversals, provider-file crossings or multi-`days` sessions. Types by session were 163,164 lesson, 41,885 practice and 2,927 test. The visible sample contains 1–10 retained attempts per session; 63,333 sessions start at a retained index other than 01 and 38,272 have internal index gaps. These are partial-observation indicators. Recovery identifies the order of observed exercises and neither recovers skipped attempts nor certifies that the visible tail is a completed lesson.

G6.7's explicit `session_id` is null for every event. G6.8 accurately reported that column count, but its documentation's implication that sessions cannot be identified is contradicted by the recovered IDs. A source session with `session=lesson` is evidence of the activity type. Whether it constitutes an admissible scientific lesson and whether the complete before/after boundary is observable remain open. Keep `R_UNAVAILABLE` where the approved boundary cannot be established. Do not synthesize lessons from date, inactivity or type changes. If a proxy is approved, define completeness, eligible activity types, treatment of distinct sessions at identical coordinates, and transfer to the demo lesson contract first.

## 7. Approved attempt-duration contract

`response_times` is G6.8's count of G6.7 `response_seconds`. It comes from header `time` with the original text retained as `response_time_original`. The provider baseline parses `time` as an integer. The repository's source audit and ADR-0010 attribute **seconds** to the official description. The provider package and local value analysis cannot independently establish the unit, and the audit's offline boundary precluded direct consultation of that description. Seconds is the documented unit used by the project and is supported indirectly here.

| Provider provenance within Policy B train | Attempts | Missing | Negative stored numerically | Real zero | Positive |
|---|---:|---:|---:|---:|---:|
| TRAIN | 420,950 | 11,732 | 14 | 42 | 409,162 |
| DEV | 58,134 | 569 | 1 | 5 | 57,559 |
| TEST | 56,554 | 495 | 0 | 6 | 56,053 |
| **Total** | **535,638** | **12,796** | **15** | **53** | **522,774** |

Every G6.7 raw and numeric `time` mapping was checked against the approved token-source payloads. The 12,796 missing values are null, and the 15 negatives remain numeric. G6.8's 522,842 is the non-null count; **522,827** are valid under the existing nonnegative rule and **12,811** are unavailable. The documented 17 negatives concern the full provider `en_es` TRAIN file before Policy B and eligibility selection. Fourteen are present in the authorized subset. This audit does not attribute individual exclusion reasons to the three outside that subset. The legacy M1 parser's negative handling is correct by inspection, but G6.7 bypasses it and fails the approved validity contract.

The event-to-subject join carries the same event duration to every sibling. Among 379,488 multilabel attempts with 1,525,721 subject observations, 370,738 attempts have a valid duration and contribute 1,490,861 sibling rows with those same values. Another 8,736 multilabel attempts lack a duration and 14 have negatives. In 31,778 student–canonical item groups, at least two distinct valid durations prove the repeat-attempt distinction. Retain one duration per attempt, equal across its eligible subject observations. Each student-subject history uses only valid durations from prior closed attempts in which that subject had valid exposure and association. Preserve unavailable values and separate genuine observed zeros. Subject count never divides the duration or creates independent measurements. Keep attempt clustering explicit when treating duration as evidence. The event's duration is unavailable to its own pre-event query.

## 8. Exposure and outcome (C1-B)

Candidate exposure is represented by one `observations` row per attempt and candidate subject. Public eligibility decisions constrain use of that inventory through the G7 masks. Observability is separate: G6.7's primary mask uses `primary_y IS NOT NULL`; ABSTAIN supplies supported semantic outcomes in error events, and the deterministic route provides correct outcomes from fully-correct source events for unmasked candidates. NP5 excludes five subject categories from primary supervision and can coexist with a raw semantic state. `UNOBSERVED` is absence of usable subject outcome evidence. `AMBIGUOUS` records unresolved interpretation. Quarantine marks structurally unusable attribution and has no synthesized observation rows. No-candidate attempts are separate from quarantine.

| Frozen observation category | Primary outcome | Count |
|---|---|---:|
| Deterministic correct | 0 | 967,027 |
| `CORRECT_SUPPORTED` | 0 | 224,396 |
| `ERROR_SUPPORTED` | 1 | 111,405 |
| `AMBIGUOUS` outside NP5 | Unavailable | 9,453 |
| `UNOBSERVED` outside NP5 | Unavailable | 55,569 |
| NP5, including 85,432 with raw `UNOBSERVED` | Unavailable | 267,471 |
| **Total** | **1,302,828 observed / 332,493 unavailable** | **1,635,321** |

There were 12,904 quarantined attempts and 33,646 no-candidate attempts. Joining the independently verified G7 P30 mask gave 1,354,121 candidate observations, including 1,291,189 primary outcomes (1,180,945 correct, 110,244 error). Of the remaining 62,932 P30 candidate pairs without supervised outcomes, 62,120 have a valid duration, seven have negative durations and 805 lack a duration. That is the size of the potential exposure-only duration contribution before independent association checks.

**Recommendation for approval:** a verified eligible exposure can update recency after its temporal batch closes. An eligible exposure with verified subject association and valid duration can update the duration history even if the primary outcome is unavailable. An ambiguous outcome does not by itself invalidate independently established exposure. Conversely a candidate tag or unknown association is insufficient by itself to advance exposure state. For the primary analysis, apply P30 independently of the primary outcome mask, exclude structural quarantine and keep NP5 out of primary updates. Preserve raw semantic state, exposure validity and eligibility as separate fields. Only applicable observed primary outcomes update mastery, outcome transitions and any approved lesson delta. Never coerce abstention or null to correctness. The researcher must approve the valid exposure predicate and treatment of G7-ineligible or disputed associations for each analysis axis.

## 9. Mathematical contracts and C1-F

The repository identifies [the canonical P specification](https://app.notion.com/p/4135ccb50fb881bcbef7c3686567059e). No local copy was located and no external access was performed. The audit reviewed the local trace to §11.2, the configuration and the historical smoke implementation. These give direct evidence of existing repository conventions; full agreement with the canonical specification, especially the exact canonical definition of V, remains blocked. [Traceability](../../docs/traceability.md) · [Defaults](../../configs/default.toml) · [Smoke implementation](../../src/buildarticle/data/micro_pilot_ml.py) · [Smoke-test scope](../../docs/m1_1_c0_5_implementation.md)

- **α:** The existing implementation computes `(sum(y) + m × π_train) / (n + m)` with initial `m=5`, so `n=0` gives `π_train`. Here `y=1` means error. The documented global prior is fit on train only. The historical smoke implementation uses a restricted official-training cohort and an earlier outcome definition. It does not fit the final C1 prior. Freeze the denominator and target coding on the approved primary subject-event measure before fitting. A pooled P30 primary rule would use 110,244 errors among 1,291,189 observations as its training population reconciliation, with no parameter fit performed in this audit. A strictly time-local training backtest also needs an explicit prior-fitting cutoff or disjoint fitting design.
- **E\*:** Existing recency is `1 − 2^(−Δdays/7)`, with `Δdays` from the latest eligible prior exposure and the initial half-life seven days. Keep the configured first-exposure value 0 and an independent indicator/count for absence of prior exposure. Exposure depth and observed outcome depth diverge under the proposed C1-B contract.
- **V:** The exact local smoke definition is the fraction of consecutive observed binary outcomes that switch class, `switches/(n−1)` for a fully ordered history of `n≥2`; otherwise it is 0 with history support visible. One observation yields zero transitions. In C1, tied outcomes can leave the number of *identifiable* transitions smaller than `n−1`. Any transition involving an unresolved internal order needs a specified rule. `2p(1−p)` is the expected raw switch probability for two independent Bernoulli observations with common event probability `p`. It is a candidate benchmark for prevalence-driven switching. Subtraction, normalization, the estimator and population for `p`, treatment at `p=0` or `1`, finite-history bias and tie handling remain unresolved. Retain the documented cold/first-observation convention with support counts. Require explicit approval of the estimand and canonical verification before changing or implementing the formula.
- **T:** The smoke implementation averages prior valid subject-attempt durations and falls back to a median estimated on train. The approved contract first preserves unavailable attempt-level values and aggregates only valid prior exposed-and-associated attempts. A model fallback, if retained, needs a training-only fit and a separate missingness indicator; it does not alter the duration of a source attempt.
- **R:** `α_after_lesson − α_before_lesson` compares two mastery states at the boundaries of a reliably completed lesson. Repository defaults specify 0 before the comparable history exists and the smoke test explicitly uses provider session as a proxy. Keep insufficient comparable history distinct from structurally `R_UNAVAILABLE` and expose support. Any lesson delta must use only timely primary observations and become available after the relevant boundary closes.

## 10. Atomicity and leakage

Verified storage invariants include one attempt key, one source duration per attempt, uniqueness of the attempt/subject pair via the schema, zero foreign-key violations, and exact Policy B membership. These support the following required execution contract, which has not been exercised by a C1 state builder.

1. For a learner, take the immutable preceding state before each exact-time group. Score every attempt and sibling subject from that state, with the relevant subject slice and common cutoff.
2. Close the full group before applying exposure, valid duration or primary outcome updates. Accumulate commutative updates where possible. Treat unresolved ordering for V and R as unavailable until the researcher approves a rule. Do not allow iteration order, token position, or a sibling to provide prospective history.
3. Current source durations, response-selected reference, reference-derived item or pattern evidence, raw semantic judgment and primary outcome belong to the attribution/post-response side. For a pre-event predictor, eligibility and any query attributes need issue-time provenance. A target mask may be applied when selecting retrospectively scored observations, but cannot supply pre-event state.
4. Keep every fitted prior, imputation statistic and fitted representation within the authorized project training partition and any stricter fitting cutoff required by the evaluation protocol. No parameter was estimated and no snapshot executed during this audit.

## 11. Independent QA and reproducibility

- G1 train-only metadata and the frozen event whitelist matched both database event inventories on event/student/provider/replay rank. The token-store logical digest and pinned G6.7 physical digest matched prior records.
- A Python streaming check reconstructed token positions and attempt/session prefixes from original stored IDs, compared source headers against G6.7 metadata, and counted student ties and duration strata. An independent SQLite window count over G6.7 matched 332,068 retained ties, 394,147 flags, 533,823 comparable pairs, 1,699,654 tokens and 12,796 null durations.
- SQL contingency counts independently classified the mismatch flags and verified that all 61,636 non-first mismatches have source-order gaps. A SQL session-prefix grouping corroborated session count and contiguity. Group arithmetic cross-checks the temporal count: 535,638 retained attempts minus 203,570 student/time groups equals 332,068 retained ties. Per-student first-attempt accounting gives 535,638 minus 1,815 equals 533,823 comparable pairs.
- For reproduction, stream token-store events in row order only after membership verification. Check each original token ID against the reversible attempt ID plus one-based token index. Group `Decimal(header["days"])` by student, order by G1 source ordinal and compare neighboring retained attempts. In SQL use `LAG(days) OVER (PARTITION BY student_ref ORDER BY source_order)` to count equal preceding values, and independently sum `days_tie`. Flatten tokens or add the within-attempt count to the corresponding attempt-boundary count. Group the subject join by `raw_state,np5,primary_y`, and repeat with the verified P30 allowed-subject list. Scan raw duration text and numeric sign separately. All checks can run without materializing a new dataset.

## 12. Gate disposition and remaining decisions

C1-A, D and E below label temporal reconciliation, duration and atomicity respectively for this report. The task explicitly names B, C and F.

| Gate | Status | Evidence or remaining approval |
|---|---|---|
| C1-A · temporal definitions and identifier lineage | **PASS** | Both denominators and numerators reproduced; predecessor definitions and attempt/session identity verified. |
| C1-B · exposure versus primary outcome | **RESEARCHER_DECISION_REQUIRED** | Existing outcome states are intact. Approve the independent exposure predicate, use of unlabeled exposure and duration, and applicable eligibility masks. |
| C1-C · sessions and R boundary | **RESEARCHER_DECISION_REQUIRED** | Provider boundaries recoverable, with filtered sessions and ties across sessions. Approve admissible lesson semantics or preserve `R_UNAVAILABLE`. |
| C1-D · approved T contract | **FAIL** | G6.7 stores 15 negatives numerically. Source and join evidence support attempt-level propagation; direct provider unit documentation remains unavailable locally. |
| C1-E · runtime atomicity and leakage | **BLOCKED** | Partition and structural prerequisites pass. Snapshot/update atomicity requires implementation-level verification after the contract is approved; execution was out of scope. |
| C1-F · mathematical closure | **RESEARCHER_DECISION_REQUIRED** | Approve the prior-fitting population and cutoff, canonical V and any correction or tie policy, and the boundary/cold-start distinctions for R. Direct verification against the canonical P text is blocked by offline access. |

The authorized training projection supports a complete reconciliation of the historical metrics. This audit did not inspect mixed original records, independently establish the provider's measurement unit from primary documentation, or validate a future snapshot builder. The duration failure, canonical specification gap and outstanding methodological decisions keep C1 open. C2 remains gated on researcher review and approval.
