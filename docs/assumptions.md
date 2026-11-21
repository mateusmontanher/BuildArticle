# Assumptions and unresolved details (M0)

This file lists what M0 had to assume because the spec is silent, ambiguous, or explicitly
provisional. It exists so that no engineering choice is later mistaken for a research finding.
Each item has a status: **Resolved** items were checked against the code in
`src/buildarticle/schemas`, `src/buildarticle/config` and `configs/default.toml`, and
`docs/schemas.md` is the detailed reference. **Open** items are not decided in M0.

## Provenance labels

| Label | Meaning |
| --- | --- |
| R | Decision stated by the researcher in the spec (for example the closed decisions in §4 and §8, §12.1, the choice of Qwen3-4B in §13) |
| AI | Proposal recorded in the spec as AI-assisted: §12 (ChatGPT-assisted, 2026-11-19), the Transformer defaults (§12.8 callout and §12.8.4 last bullet), the LLM inference contracts and defaults (§13 provenance) |
| SP | Provisional default written in the spec without a stated author (most of §11); treated as a hypothesis, not a result (§11 callout) |
| E | Engineering decision taken during M0 by the implementers (AI-assisted engineering). Not a research claim. The spec does not require it |

"Researcher-reported" (hardware, a local Qwen3-4B run) is a statement of use, not a measurement
(§13 callout).

No value in this repository has been validated empirically. No result, gain, originality or
pedagogical effect is claimed (§1, §11 callout).

## A. Contract and schema assumptions

| ID | Topic | Assumption or decision | Provenance | Status |
| --- | --- | --- | --- | --- |
| A-01 | Day-1 diagnostic | `slot_type` stays the spec's `review \| introduction`. The diagnostic is a `Lesson.is_diagnostic` flag (a field of the lesson, not of the attempt). It is not tied to `day_index == 1`: which day is diagnostic is curriculum data. See ADR-0007 and SC-08 | E (spec gap) | Resolved |
| A-02 | ID format | Pattern `^[A-Za-z0-9][A-Za-z0-9._:\-]*$`, 1 to 128 characters. Padded input is rejected, not trimmed. `VersionTag` also allows `+`; `LanguageCode` has its own pattern. ID kinds (`StudentId`, `BranchId`, `LessonId`, `ExerciseId`, `SnapshotId`, `ModelRunId`, `ModelId`, `EventId`, `Subject`) are distinct only to the type checker; at runtime they are the same string type | E | Resolved. SLAM and STAPLE native IDs may not fit the pattern: M1 must map them, not relax the rule silently |
| A-03 | Label (`y`) coercion | Only the exact integers 0 and 1. `True`/`False`, `1.0`, `"1"`, 2 and -1 are rejected | E | Resolved |
| A-04 | Field-name mapping | The spec and roadmap use several names for one concept. In code: spec `y_i` / `response_y` / roadmap "outcome" is `StudentEvent.response`; spec `response_time` is `duration_seconds`; spec `all_tags`, `target_content`, `offline_training_subject`, `branch_id`, `slot_type` keep their names; spec `source_actor (human/synthetic)` is `source_actor` with the extra value `dataset`; spec `timestamp` is `timestamp`; spec `optional_rng_seed` is `rng_seed`; spec `model_id`/`model_version` keep their names | E | Resolved here. `docs/schemas.md` is Agent D's file and does not yet carry this mapping |
| A-05 | Branch fork point | `ForkPoint` has `day_index`, `lesson_id`, `last_event_id`; at least one is required. A root branch (no parent) has no fork point; a branch with a parent requires one; a branch cannot be its own parent. `Branch` also has `active_model_id` and `label`. A fork copies observed events only, never model state (§14.5 mode C) | E from §14.4, §14.5 | Resolved |
| A-06 | Offline against runtime events | An event is either a runtime attempt (`target_content`) or an offline SLAM-derived record (`offline_training_subject`); exactly one, always a member of `all_tags` (ADR-0003). Offline records: `source_actor` is `dataset`, `provenance` is required, `offline_low_confidence` is set, `response` is required, and they cannot carry runtime selection metadata (model id and version, selection policy version, snapshot id, selection score). They also cannot carry `slot_type` or `day_index`. `lesson_id` is optional on offline records and required on runtime events (§14.4 lists it as mandatory). `session_index` and `curriculum_version` are not blocked on offline records | R (closed decisions §2, §8), E for the representation | Resolved (QA MIN-8 closed in code) |
| A-07 | SLAM timestamps | Verified on the real files in M1: SLAM `days` is RELATIVE (days since the learner started, 0-29.85, 3 decimals, constant within a session id); no absolute date exists. Offline events carry `relative_days`, `clock_kind = relative_synthetic_anchor` and a timestamp = synthetic anchor (config `engineering_defaults.sources.slam_synthetic_time_anchor`, the Unix epoch, deliberately not a plausible collection date) + days. See ADR-0010. Generated dates are never observed dates | E (data-verified), policy AI-assisted | Resolved (M1) |
| A-08 | Virtual against real clock | §14.2 asks to record whether time is virtual or observed in real life. Implemented as the optional `StudentEvent.clock_kind` (`virtual`, `real` or `None`); `None` means unrecorded. Lessons, snapshots and branches have no clock-kind field | E from §14.2 | Resolved |
| A-09 | Timezone handling | Timestamps must be timezone-aware; naive datetimes and bare numbers (epoch) are rejected. The given offset is kept; there is no silent conversion to UTC. Values are compared as instants | E | Resolved |
| A-10 | Incomplete events | A pre-response record (`response is None`) cannot carry a duration and is not observed history. Completing an attempt is a new append-only record, never a mutation (§14.4). Consumers building observed history filter on `is_observed` or pass `require_observed=True` to the validators. In one stream, a pending record may be followed by exactly one observed record for the same idempotency key and the same attributed subject; any other repeat of the key is a duplicate (QA MIN-7 closed in code) | E from §4 step 5, §14.4, §14.6 | Resolved |
| A-11 | Where the model input vector lives | §4 step 5 persists `z_i` with the pre-response record, but `z_i` is classical-specific and §12.8.1 says it is not required for the Transformer. `PredictionSnapshot` has no field for it (a free-form field would defeat the no-outcome guarantee). M3 decides where it is persisted, for example a per-model record that references `snapshot_id` | E | Open (M3) |
| A-12 | Snapshot cutoff against `issued_at` | `history_cutoff` is strictly earlier than `issued_at` (§10 item 4, "estritamente anterior"). It is `None` if and only if the student has no prior observations (`n_prior_total_student == 0`). `assert_no_future_information` also requires input events at or before the cutoff and not the snapshot's own attempt. SC-09 | E | Resolved |
| A-13 | Chronology order | Canonical order is `(timestamp, sequence_index, session_index, exercise_id, event_id)` (§11.2 key extended in M1, ADR-0011). A missing `sequence_index` or `session_index` sorts first. `sequence_index` is the SOURCE order inside a student (about 70% of SLAM exercises share `days` with the previous one, so source order is the only reliable tie-break). `event_id` makes the order total | E, spec gives the key list only | Resolved (M1) |
| A-14 | Duplicate detection | `validate_event_chronology` rejects a repeated `event_id` and a repeated `(branch_id, lesson_id, exercise_id)` key (§14.6) when `lesson_id` is set, except the single pending-then-observed pair of A-10. Idempotent closing and storage are M7 | E | Resolved for the pure validator |
| A-15 | `source_actor` | `human`, `synthetic` (§14.4) and `dataset` for SLAM-derived records. `dataset` if and only if the event is offline | E | Resolved |
| A-16 | `target_content` selector | The contract records the attributed subject, not who chose it (SC-11). `model_id`, `selection_policy_version` and `slot_type` are optional metadata | E | Resolved |
| A-17 | Taxonomy tie-break | `offline_training_subject` needs a stable taxonomy order. No taxonomy exists in M0; `taxonomy_version` is a version string | E | Open (M1, §11.2) |

## B. Config and numeric assumptions

Config status groups (ADR-0005): `locked` is limited to seed, student split, label coding,
`m_review` and `online_update`. The evaluation horizons, metrics, cold-start conventions and the
demo lesson structure (`m_intro`, sessions, lessons per session, lessons per virtual day) are
`engineering_defaults`. The `Y_exercise` rule and the token-length bands are
`needs_empirical_validation`. "Locked" means a closed design decision, never a validated value.

| ID | Topic | Assumption | Provenance | Status |
| --- | --- | --- | --- | --- |
| A-18 | Rounding in H(P) | The spec gives no tie rule. For rational P, `5(2P-1)^2` never lands exactly on a half, so only floating-point noise matters. The config records `rounding = "round_as_in_spec"`; the concrete rule is an M2 item | E | Open (M2) |
| A-19 | Status labels | Group placement is an M0 engineering decision (ADR-0005), made so that §11's provisional wording is not hidden under `locked` | E | Resolved |
| A-20 | Seed and split | 20261119 and 70/20/10 by student, stratified by language track, come from §11.2 and §6 (the spec says "proposta" in §6 and "split inicial" in §11.2). They sit in `locked` as a design choice for reproducibility, not as tuned results | SP | Resolved |
| A-21 | SGD after the diagnostic lesson | The spec does not say whether the single SGD step runs after lesson 1 | E | Open (M3) |
| A-22 | Demo shape | 1 lesson per virtual day, 10 sessions x 5 lessons, 5 + 3 slots are "defaults to validate" (§14.7), not derived from the number of subjects (§14.2). They are `engineering_defaults` in the config (except `m_review`, which is locked) and must not be hard-coded in the schemas; `Lesson.size` is derived from data | SP | Resolved |
| A-23 | Classical provisional values | beta=0.5, m=5, h=7 days, C, eta, lambda and their grids (§4.1, §11.2, §11.3) live in `tunable_hyperparameters` | SP; beta, eta and lambda are engineering defaults per §4.1 and §11.3 | Resolved (not validated on SLAM) |
| A-24 | Transformer provisional values | L=64, d_model=64, 2 layers, 4 heads, ff=128, dropout 0.1, AdamW, BCE, in `tunable_hyperparameters`. These are AI-assisted engineering hypotheses to tune, not researched findings | AI (§12.8 callout, §12.8.4) | Resolved (not validated) |
| A-25 | LLM provisional values | Qwen3-4B was chosen by the researcher (R). GGUF Q4_K_M, llama.cpp, context 8192 with 4096 fallback, thinking off, temperature 0, history 32 or 64 events and JSON output are proposals, in `needs_empirical_validation.llm` with status `proposed_not_measured` | R for the model; AI/SP for the rest | Resolved (not measured) |
| A-26 | LLM checkpoint | `checkpoint` and `runtime_version` are the placeholder string `unpinned-placeholder`. M5 must record the exact installed checkpoint, file hash, runtime version and quantisation (§13.2) | E | Open (M5) |
| A-27 | Hardware reference | GTX 1660 Super 6 GB, i5-10400F, 16 GB RAM is the researcher's statement (§13.2); the config string says "researcher-reported, not verified". It was not measured by the project. M0 records the real environment separately (`docs/environment-snapshot.md`) | R (reported) | Resolved |
| A-28 | Audit gates | Micro-F1 >= 0.90, exact match >= 0.80, pilot of 100 exercises per track and 20% review are "proposed gates, not measured" (§11.2), in `needs_empirical_validation.tag_audit` | SP | Resolved (not measured) |
| A-29 | Model identifiers | `classical_p_q`, `transformer_kt`, `llm_qwen3_4b` as families with version `0.0.0-unversioned` | E | Resolved |
| A-30 | Config hash | `ModelRun.config_hash` is the lowercase SHA-256 of the canonical JSON of `config_snapshot` (sorted keys, compact separators, UTF-8, no NaN or infinity); `compute_config_hash` is the single implementation. The config object exposes `config_hash()` | E | Resolved |
| A-31 | Project licence | The spec does not state a licence for this repository. Data licences for SLAM and STAPLE are unchecked (M1) | E | Open |
| A-32 | Classifier names in config | The names of the tag classifiers, including the fallback "Jev", are free strings with a non-blank rule. They are not hard-coded in code, and nothing about Jev is inferred (SC-12). `fallback_classifier` is a `str` in `config/schema.py` with a non-blank check, and the value "Jev" lives only in the TOML (QA MIN-6 closed for that field; `primary_pipeline` is still typed as the literal `local_orchestration`) | E | Resolved |

## C. Notes on the code check

Checked on 2026-11-20 against the files named above:

- Confirmed in code (`event.py`, `history.py`, `lesson.py`, `branch.py`, `common.py`, `ids.py`,
  `snapshot.py`, `config/schema.py`): A-01 to A-06, A-08 to A-10, A-12 to A-16, A-29, A-30, A-32.
- Config placement was confirmed against `configs/default.toml`: `locked` holds seed, split,
  labels, `lesson_structure` (`m_review`) and `online_update`; `engineering_defaults` holds the
  demo lesson structure, evaluation horizon, evaluation metrics and cold-start conventions;
  `needs_empirical_validation` holds `exercise_target`, `llm`, `h_of_p`, `horizon_budget` and
  `tag_audit`.
- The field-name mapping of A-04 is not yet in `docs/schemas.md` (Agent D's file).

## D. What M0 does not decide

- Anything in section 2 of `docs/spec-conflicts.md` (open items).
- The taxonomy, subject count and curriculum manifest (§14.2 warns not to assume ten subjects).
- Any evaluation numbers, calibration or H(P) benefit (§11.1 decision criterion).
- Any claim of pedagogical effect (§10 item 5).
