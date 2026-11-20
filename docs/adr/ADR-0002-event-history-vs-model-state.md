# ADR-0002: Event contract: factual history separate from model-specific state

Status: Accepted (M0)

## Context

All three architectures read the same event format, but they do not produce the same history
once they choose different questions (§14.4). The spec names two kinds of state that are not
interchangeable: the event history (observed facts) and model-specific state (personal weights of
the classical model, embedding caches, tokenizer and prompt caches, version metadata). It also
bans reusing one branch's personal weights in another and overwriting one model's score with
another's.

## Decision

The contracts model the factual record only.

- `StudentEvent` is a record for one `(student_id, branch_id)`. It carries `event_id`,
  `exercise_id`, `all_tags`, an attributed subject (see ADR-0003), a timezone-aware timestamp,
  `source_actor` (`human | synthetic | dataset`), the outcome in `response` (0 or 1; 1 error,
  0 correct) and an optional `duration_seconds`, plus the optional metadata fields listed in
  §14.4 (including `clock_kind`, `virtual | real`). `lesson_id` is required for runtime
  attempts and absent for offline SLAM-derived records. Response fields are `None` on a
  pre-response record, never filled with defaults, and a pre-response record cannot carry a
  duration. A pre-response record is not observed history and must not feed a model.
  Completing an attempt is a new append-only record, never a mutation: one stream may hold
  a pending record followed by its completion as exactly one pair for the same idempotency key
  `(branch_id, lesson_id, exercise_id)` and the same attributed subject; any other repeat of the
  key is a duplicate.
- `PredictionSnapshot` is made before the answer, immutable, tied to exactly one `model_run_id`,
  and carries `student_id`, `branch_id`, optional `lesson_id` and `exercise_id`, the subject
  and the eligible subjects, `issued_at`, `history_cutoff` (strictly earlier than `issued_at`),
  the number of prior observations (of the subject and of the whole student), the score in
  [0,1] and optional inference metadata (latency, token counts, output validity). It has no
  field for `y`, outcomes or future events, and unknown fields are rejected. Scores of different
  models are different snapshots; none is overwritten.
- `ModelRun` identifies a model run: `model_id`, family (classical, transformer, llm),
  `model_version`, `config_hash` with a `config_snapshot`, optional seed, creation time and
  environment metadata. It holds no student history and no weights.
- `Branch` records `branch_id`, `student_id`, `parent_branch_id`, `fork_point` (a `ForkPoint`
  with `day_index`, `lesson_id` and/or `last_event_id`, at least one) and creation time, plus
  an optional `active_model_id` and label. A root branch has no parent and no fork point; a fork
  point is required if and only if a parent is present. `branch_id` defaults to `"main"` on
  events.
- A `Lesson` (student, branch, `lesson_id`, `day_index`, `is_diagnostic`, optional `model_id`,
  ordered attempts) is a plan or record of slots; it holds no model state and no horizon.
- There is no shared "student state" type that can be swapped between models. Model-specific
  state belongs to future model packages and is referenced, not embedded.
- Chronology is a pure validation function over a sequence of events. It is not an event store.

All models are frozen (immutable). Model-specific inputs such as the classical feature vector
`z_i` (persisted with the pre-response record in §4 step 5) stay outside this contract for now;
see assumption A-11.

## Consequences

- A leak of outcomes through a snapshot needs a schema change, which the tests would catch.
- Replay and fork logic (M7) can rebuild model state from events without reading another model's
  state.
- Storing the classical `z_i` and other inputs needs a later decision (M2 or M3), recorded as an
  open assumption.
- Incomplete pre-response events and an append-only log pull in different directions; consumers
  must filter incomplete events (A-10) before building observed history.
- `ModelRun.config_snapshot` is a free-form JSON mapping. The no-history rule is protected by
  field names and review, not by its content (QA MIN-9).

## Spec refs

§4 step 5 (pre and post answer), §6 (prequential snapshot), §12.2 (event fields), §12.8.4
(context against weights), §13.4 step 5-6, §14.4 (central rule, two kinds of state, mandatory
fields, scores never overwritten), §14.5 mode C, §14.6.
