# Domain contracts (`buildarticle.schemas`)

Typed, frozen pydantic v2 models (`extra="forbid"`) plus a few pure validation
functions. They define *what a record is*; they do not store, replay or model
anything. Section references (`§`) point to the project specification.

Public API: everything in `buildarticle.schemas.__all__`. Source layout:

| Module | Contents |
| --- | --- |
| `ids.py` | identifier types, `DEFAULT_BRANCH_ID`, `VersionTag`, `LanguageCode` |
| `common.py` | `ContractModel` base, `AwareTimestamp`, `ErrorLabel`, `Probability`, enums |
| `event.py` | `StudentEvent`, `EventProvenance`, `HistoryKey`, `IdempotencyKey` |
| `history.py` | `validate_event_chronology`, `group_by_history`, `sort_events`, `event_sort_key` |
| `question.py` | `Question`, `QuestionProvenance`, `TagConfidence`, `ExerciseType`, `DataSource`, `ValidationStatus` |
| `lesson.py` | `Lesson`, `LessonAttempt` |
| `snapshot.py` | `PredictionSnapshot`, `InferenceMetadata`, `assert_no_future_information` |
| `model_run.py` | `ModelRun`, `EnvironmentInfo`, `compute_config_hash` |
| `branch.py` | `Branch`, `ForkPoint` |
| `errors.py` | `HistoryIntegrityError` and subclasses |

## Cross-cutting rules

| Rule | Decision | Spec |
| --- | --- | --- |
| Identifiers | `[A-Za-z0-9][A-Za-z0-9._:\-]*`, 1 to 128 chars, no whitespace. Padded input (`" s1"`, `"s1\n"`) is rejected, never trimmed. | §14.4, brief 11 |
| Identifier kinds | `StudentId`, `BranchId`, `LessonId`, `ExerciseId`, `SnapshotId`, `ModelRunId`, `ModelId`, `EventId`, `Subject` are distinct static types (mypy rejects mixing them). At runtime they are plain `str` with one shared charset, so the distinction is *not* enforced at runtime. | brief 11 |
| Default branch | `DEFAULT_BRANCH_ID = "main"`, defined once in `ids.py`. | §14.4 |
| Timestamps | Timezone-aware only. Naive datetimes and bare numbers (epoch) are rejected. The given offset is kept (no silent UTC conversion) and values are compared as instants. | §6, §14.2 |
| Error label | `ErrorLabel` is the integer `0` (correct) or `1` (error). `True`/`False`, `1.0`, `"1"`, `2`, `-1` are rejected: a boolean does not say which polarity it means. | §2, §11.2 |
| Probabilities | Finite floats in [0, 1]; `bool`, strings, NaN and infinities rejected. | §6 |
| Immutability | Models are frozen; unknown fields are errors. `ModelRun.config_snapshot` is deep-frozen (read-only mappings and tuples) so `config_hash` cannot go stale; it serialises back to plain dicts and lists. `ModelRun.environment.libraries` is a plain dict (not covered by the hash); models with dict fields are not hashable. | §6, §14.4 |
| Serialisation | `model.model_dump(mode="json")` gives plain JSON (enums as strings, datetimes as ISO-8601 with offset); `Model.model_validate(data)` or `model_validate_json(text)` restores an equal object. Covered by the round-trip tests. | |

## Concept distinctions

### `all_tags` vs `target_content` vs `offline_training_subject`

| Field | Where | Meaning | Constraint |
| --- | --- | --- | --- |
| `all_tags` | `Question`, `LessonAttempt`, `StudentEvent` | Permanent pedagogical tags of the exercise. Multi-tag allowed. | at least 1, unique, order preserved (§2, §4 step 4) |
| `target_content` | `LessonAttempt`, runtime `StudentEvent` | The single subject the policy attributed to one runtime attempt. Only its history receives the outcome. | exactly one per attempt, member of `all_tags` (§4 step 4) |
| `offline_training_subject` | offline `StudentEvent` | Data-preparation annotation for SLAM-derived records: highest-confidence tag, stable taxonomy tie-break, chosen independently of the outcome. **Not** a decision of P. | member of `all_tags`; `offline_low_confidence` flag required (§2, §11.2, §12.2) |

An event is exactly one of the two kinds (`attribution_kind` property:
`runtime_target` or `offline_training`); setting both or neither is an error. The
two fields are never overloaded.

### Event vs snapshot

| | `StudentEvent` | `PredictionSnapshot` |
| --- | --- | --- |
| Is | a fact of the trajectory (what happened) | a prediction made *before* the response |
| Outcome | `response` (0/1) or `None` while incomplete | no outcome field of any kind |
| Mutability | append-only record | immutable, tied to one `model_run_id` |
| Keyed by | `(student_id, branch_id)` | same, plus `model_run_id` |

### Horizon vs lesson size

The evaluation horizon `H` (primary 1, control 5, `H(P)` in [5, 10]; §4.1, §6) is a
property of the evaluation protocol and lives in configuration. The lesson size `M`
(5 review + 3 introduction in the demo; §8, §14.2) is *derived from data*:
`Lesson.size == len(attempts)`. `Lesson` has no horizon field (any attempt to pass one
is rejected), and no module hard-codes 5 or 8.

## Field names against the spec

| Spec / roadmap term | Field |
| --- | --- |
| `response_y`, roadmap "outcome", `y` | `StudentEvent.response` (`ErrorLabel`, 1 = error, 0 = correct) |
| `response_time` | `StudentEvent.duration_seconds` |
| `target_content` | `StudentEvent.target_content`, `LessonAttempt.target_content` (runtime) |
| SLAM single subject (`offline_training_subject`) | `StudentEvent.offline_training_subject` |
| `all_tags` | `Question.all_tags`, `LessonAttempt.all_tags`, `StudentEvent.all_tags` |
| `model_id`, `model_version` of the selecting policy | `StudentEvent.model_id`, `StudentEvent.model_version` |
| `optional_rng_seed` | `StudentEvent.rng_seed` |
| virtual or real time (§14.2) | `StudentEvent.clock_kind` |
| history cutoff, n of the subject, n total (§6) | `PredictionSnapshot.history_cutoff`, `n_prior_observations`, `n_prior_total_student` |

## Models

### `StudentEvent` (§4 steps 4-5, §11.2, §12.2, §14.4, §14.6)

Fields: `student_id`, `branch_id` (default `main`), `event_id`, `lesson_id` (required for
runtime events, optional for offline records), `exercise_id`, `all_tags`, one of `target_content` /
`offline_training_subject` (+ `offline_low_confidence`), `timestamp`, `response`
(`ErrorLabel | None`), `duration_seconds` (`>= 0`, optional), `source_actor`
(`human | synthetic | dataset`), `provenance` (`dataset`, `record_ref`),
`taxonomy_version`, `clock_kind` (`virtual | real | relative_synthetic_anchor`, §14.2, ADR-0010),
`relative_days`, `sequence_index` (ADR-0011), and the optional log
metadata `day_index`, `session_index`, `slot_type`, `model_id`, `model_version`,
`curriculum_version`, `selection_policy_version`, `prediction_snapshot_id`,
`score_when_selected`, `rng_seed`.

Invariants:

* exactly one attribution, member of `all_tags` (§4 step 4);
* `offline_low_confidence` is set iff the event is offline;
* runtime events (`target_content`) require `lesson_id` (§14.4 lists it as mandatory);
* `source_actor == dataset` iff the event is offline; offline events require
  `provenance` and an observed `response`, and cannot carry runtime-only fields:
  `model_id`, `model_version`, `selection_policy_version`, `prediction_snapshot_id`,
  `score_when_selected`, `slot_type`, `day_index` (historical SLAM records were not chosen
  by P and have no demo lesson structure; §2, §11.2). `lesson_id`, `session_index` and
  `curriculum_version` stay optional on offline records;
* `relative_days` is set iff `clock_kind == "relative_synthetic_anchor"`: a dataset that gives only
  relative time (SLAM `days`) keeps the raw value in `relative_days` and a timestamp of
  *configured synthetic anchor + relative_days*, which is never an observed date (ADR-0010);
* `sequence_index` (>= 0, optional) is the position in the source order of the history and breaks
  ties in `timestamp` by SOURCE ORDER; it is unique inside one history (ADR-0011);
* `response is None` (pre-response) cannot carry `duration_seconds` (§4 step 5);
* `model_version` requires `model_id`.

Helpers: `is_observed`, `history_key = (student_id, branch_id)`,
`idempotency_key = (branch_id, lesson_id, exercise_id)` (§14.6; only meaningful inside
one history, since `main` exists for every student), `attributed_subject`.

**Incomplete events (decision).** Pre-response records are allowed in `StudentEvent`
(§4 step 5 persists before the answer). Consumers building the *observed* history must
filter on `is_observed` (or pass `require_observed=True` to the validators).
Completing an attempt is a **new** append-only record, never a mutation of the old one
(§14.4: immutable log). `validate_event_chronology` therefore accepts, per idempotency
key, exactly one pending record followed by one observed record (same stream, same
attributed subject, distinct `event_id`); observed-then-pending, two observed, two pending
and any third record are `DuplicateEventError`.

**Offline timestamps (resolved in M1, ADR-0010).** SLAM gives only RELATIVE time (`days` since the
learner's start; verified on the real files). The contract keeps requiring timezone-aware
timestamps, so offline SLAM records carry `clock_kind = "relative_synthetic_anchor"`, the raw
`relative_days`, and `timestamp = engineering_defaults.sources.slam_synthetic_time_anchor +
relative_days` (the anchor is the Unix epoch on purpose, so it cannot be mistaken for an observed
date). The anchor is configuration and lives in the M1 pipeline, not in the schema; the schema
only enforces that `relative_days` accompanies that clock kind.

### History validation (§11.2, §14.4, §14.6)

Pure functions; nothing is persisted.

* Canonical order of one history: `(timestamp, sequence_index, session_index, exercise_id, event_id)`;
  a missing `sequence_index` or `session_index` sorts first; `event_id` makes the order total.
  `sequence_index` (source order, ADR-0011) comes before the ids so that ties in `timestamp`
  (70.8 percent of SLAM exercises repeat the previous `days`) are resolved by source order and not
  by random ids. Histories without `sequence_index` order exactly as before M1.
* `validate_event_chronology(events, require_observed=False)`: one stream only, no
  repeated `event_id`, no repeated `sequence_index` (when present), no repeated idempotency key
  apart from the pending-then-observed pair above (checked when `lesson_id` is set), and the
  sequence must already be in canonical order. Raises `MixedHistoryError`,
  `DuplicateEventError`, `ChronologyError`, `IncompleteEventError` (all
  `HistoryIntegrityError`).
* `group_by_history(events)`: splits interleaved events into one validated stream per
  `(student_id, branch_id)`; two students or two branches never mix. `sort_events` puts a
  collection in canonical order.

### `Question` (§2, §14.3)

`exercise_id`, `source` (`slam | staple | synthetic | other`), `source_language`,
`target_language`, `exercise_type` (`word_bank_reorder | translation | other`),
`prompt`, `accepted_answers` (>= 1, unique), `tokens` (word-bank pieces; required for
`word_bank_reorder`), `distractors` (need `tokens`), `all_tags`, `tag_confidences`
(tuple of `{subject, confidence}`; subjects must be in `all_tags` and unique; a tuple
rather than a mapping keeps the model immutable), `difficulty_estimate` (`>= 0`; the
spec fixes no scale so no upper bound), `taxonomy_version`, `curriculum_unlock`,
`provenance` (`source_record_ref`, `classifier_name`, `classifier_version`),
`validation_status` (`unreviewed | auto_checked | human_reviewed | rejected`).
Correctness is binary through `accepted_answers`; interface tokens are not the SLAM
token-label tokenisation (§14.3). A question has no `target_content`: that is decided
per attempt.

### `Lesson` and `LessonAttempt` (§4, §8, §14.2, §14.5)

`Lesson`: `student_id`, `branch_id`, `lesson_id`, `day_index >= 1`, optional
`session_index >= 1`, `started_at`, optional `completed_at >= started_at`,
`is_diagnostic`, optional `model_id` (§14.5: record the active model per lesson),
`attempts`. At least one attempt; `exercise_id` unique within a lesson (§2, §4 step 3).

`LessonAttempt`: `exercise_id`, `slot_type` (`review | introduction`), `all_tags`,
`target_content` (in `all_tags`), optional `prediction_snapshot_id`.

**Diagnostic day (decision, ADR-0007, Accepted (M0)).** The fixed diagnostic day is the
lesson-level flag `Lesson.is_diagnostic` (default false); slots stay `review | introduction`,
matching §14.2 (five review positions act as a fixed diagnostic block). The flag is not tied to
`day_index == 1`: which day is diagnostic is curriculum data. `StudentEvent` has no diagnostic
flag; consumers join through `lesson_id` (which is why runtime events require it).

### `PredictionSnapshot` (§6, §14.4, §14.6)

`snapshot_id`, `model_run_id`, `student_id`, `branch_id`, optional `lesson_id` /
`exercise_id`, `subject`, `eligible_subjects`, `issued_at`, `history_cutoff`,
`n_prior_observations` (n of the subject, §6), `n_prior_total_student` (n total),
`score` in [0, 1], `inference` (`latency_ms`, `input_tokens`, `output_tokens`,
`valid_output`).

Invariants:

* **No outcome can be carried**: no outcome-like field exists and unknown fields are
  rejected (`response`, `y`, `outcome`, `future_events`, `observed_*`, ...);
* `subject` is in `eligible_subjects`;
* `history_cutoff` is **strictly earlier** than `issued_at` (spec §10 item 4);
* `history_cutoff is None` iff `n_prior_total_student == 0` (the cutoff is the last
  observed event of the whole student history, so it can exist when the subject itself
  has `n_prior_observations == 0`);
* `n_prior_total_student >= n_prior_observations`;
* one snapshot is tied to exactly one `model_run_id`; scores of different models are
  different snapshots and are never overwritten.

`assert_no_future_information(snapshot, history)` checks the events actually given to a
model: same `(student_id, branch_id)`, observed, valid chronology, timestamp `<=`
`history_cutoff` and strictly before `issued_at`, and not the snapshot's own target
attempt (same `lesson_id` and `exercise_id`). Raises `FutureInformationError`.

**Open item for M3.** The model-specific feature vector `z_i` (§4 step 5) deliberately
has no field here: it is model-specific, and a free-form payload would defeat the
no-outcome guarantee. M3 must decide where it is persisted (e.g. a per-model record that
references `snapshot_id`). For the classical P, C1 froze its content as the four features
`[alpha, E*, V, T]` (ADR-0023, `buildarticle.data.c1.contract`); R is not part of it.
C2 materializes the offline training values of that vector in the restricted SQLite store
described in `docs/c2_feature_engineering_ptbr.md` (`feature_rows` factual layer,
`model_x`/`model_y` projection; ADR-0024). That store is a training dataset, not a
`PredictionSnapshot`.

### `ModelRun` (§14.4)

`model_run_id`, `model_id` (e.g. `classical_p_q`), `family`
(`classical | transformer | llm`), `model_version`, `created_at`, `config_hash`
(lowercase SHA-256 hex), `config_snapshot` (JSON object, deep-frozen), optional `seed`,
`environment` (`python_version`, `platform`, `libraries`), optional `notes`.

`config_hash` must equal the SHA-256 of the canonical JSON of `config_snapshot` (sorted
keys, compact separators, UTF-8, no NaN/Infinity); `compute_config_hash` is the single
implementation and rejects non-finite numbers. After validation the snapshot cannot be
mutated, so the stored hash stays valid; `model_dump()` returns plain dicts and lists and
the JSON round trip restores an equal run.

**State separation.** A `ModelRun` contains no student history and no model state. The
factual event history and model-specific state (personal weights of P, embedding caches,
prompt/runtime caches) are different things that cannot be swapped between models
(§14.4); no shared "student state" type exists.

### `Branch` (§14.4, §14.5 mode C)

`branch_id`, `student_id`, `parent_branch_id`, `fork_point`, `created_at`,
optional `active_model_id`, optional `label`. `ForkPoint` holds `day_index`, `lesson_id`
and/or `last_event_id` (at least one). Rules: a root branch (no parent) has no fork
point; a forked branch requires one; a branch cannot be its own parent; `is_root`.
Forking copies events only, never model state.

## Intentionally not included

* No event store, persistence, replay engine or transaction handling (§14.7 lists these
  as later work).
* No model state, weights, caches or feature vectors.
* No scoring, selection (Q), curriculum logic or metrics.
* No evaluation horizon on `Lesson`, and no lesson size constants.
* No cross-record referential checks (for example that a `prediction_snapshot_id`
  exists); those belong to the layer that stores records.

## Tests

`tests/schemas/` (synthetic factories in `tests/fixtures/factories.py`, fixed timestamps)
cover each invariant above with at least one accepting and one rejecting case, JSON round
trip, immutability, naive-datetime rejection for every model that has a timestamp,
student/branch isolation, chronology and the snapshot guard.
