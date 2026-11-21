# ADR-0011: SLAM student identity, longitudinal ordering and id encoding

Status: Accepted (M1), additive schema change pre-approved by the lead

## Context

Verified on the real files (Gate A, `docs/data-sources.md` sections 3.2 to 3.4):

* The official partitions train, dev and test are **chronological slices of the same
  learners** (for `en_es` every dev and test user is in train; for each shared user train ends
  before dev starts: 2,526 of 2,592 users strictly, 66 equal on the boundary day, 0 overlapping).
  The project split is by student (spec 11.2), so each learner's trajectory must be rebuilt from
  the three files with the partition kept as metadata.
* Inside a file each user is one contiguous block, ordered by `days`; `days` is per session, so
  70.8 percent of `en_es` train exercises repeat the previous `days` of the same user. Session
  ids are random-looking and carry no chronology; the file order is the only reliable tie-break.
* Ids use `A-Za-z0-9+/`; about 23 percent of user ids and 22 percent of session ids do not match
  the project id pattern (A-02), which must not be relaxed.
* `es_en` has no train file: its histories start mid-course.
* Two pseudonyms appear in both `es_en` and `fr_en` (hash comparison); nothing says whether they
  are the same person.

## Decision

1. **Final order of a student** = official partition order train, dev, test, then **file order
   inside the partition**. `sequence_index` (0-based) is that position over the whole
   concatenation. A partition boundary tie (equal `days`) therefore resolves to the earlier
   partition. `session_index` (1-based) counts the runs of equal native session id inside that
   order (ids never reappear non-contiguously in the real files; a reappearing id would open a
   new run).
2. **Schema (additive).** `StudentEvent.sequence_index: int | None` (`>= 0`); the canonical key
   becomes `(timestamp, sequence_index, session_index, exercise_id, event_id)`; a missing
   `sequence_index` or `session_index` sorts first (`-1` and `0`), so histories without it order
   exactly as before. `validate_event_chronology` additionally rejects a repeated
   `sequence_index` in one history (`DuplicateEventError`): it is a unique position, so a repeat
   is corruption. Justification: without it a tie in `timestamp` falls through to `exercise_id`
   and `event_id`, which for SLAM are opaque random strings (spec 11.2 asks for time, session,
   exercise, stable id, which is satisfied: the stable source position comes first among the ids).
3. **Chronology validation, not repair.** `days` must be non-decreasing over the concatenation.
   A violation is flagged (`days_decrease`), counted per student and partition and left in
   place; `slam-validate` fails on it and assembly quarantines that student's events (reason
   `chronology_violation`). Real data: 0 violations in all eight files and across partition
   boundaries.
4. **Identity.**
   * `student_id = slam.<track>.u.<enc(raw user id)>` (one per learner **per track**; a pseudonym
     present in two tracks gets two student ids).
   * `user_key = sha256(raw user id)` alone, equal across tracks, so the split (Agent V) can keep
     one pseudonym in one set. Raw user ids appear in no tracked file and in no report.
   * `attempt_id = slam.<track>.a.<enc(10-character native exercise id)>` becomes
     `StudentEvent.event_id`; a repeated native id within a track (never observed) gets the
     suffix `.dup<n>` in file order and the flag `duplicate_exercise_id`.
   * `item_id = slam.<track>.i.<item_key>` becomes `StudentEvent.exercise_id`: the **content** the
     learner practised, so that M2 and Agent T's annotations join on it; the attempt identity is
     `event_id`. Both identifiers are in the exercise record.
   * `item_key = sha256` of the canonical JSON `{v, track, format, tokens[word, pos, morph,
     dep_label, dep_head]}`. The prompt text is not part of it (listen exercises have none;
     several prompts can translate one sentence: the most frequent prompt is the item's
     `prompt_text`, the number of variants is `n_prompt_variants`), the format is, and **no
     outcome ever is** (the item table has no label field, so annotation cannot see outcomes).
5. **Id encoding** (`slam/ids.py`): `A-Za-z0-9` kept, `+` to `-`, `/` to `_`, any other character
   to `.<hex code point>.`; the namespace prefix `slam.<track>.<kind>.` makes every id start with a
   letter (native ids may start with `+`) and keeps kinds and tracks apart. The map is injective
   by construction (the escape is self-delimiting, `-` and `_` only come from `+` and `/`), so
   **collisions are impossible**; the run still counts them (0). It is reversible: a project id is
   exactly as identifying as the native pseudonym, hence derived tables stay in git-ignored
   folders.
6. **Incomplete tracks.** `history_complete` is derived from the canonical map (the train partition
   is present) and per student (the student has a train exercise). It is false for every `es_en`
   student, `track_history_complete = false` on every `es_en` exercise row, and
   `history_complete = false` in the assembly manifest and every report.
7. **Duplicates.** Nothing is deleted. Same-student same-sentence repeats at a different `days`
   are legitimate. A record whose signature (student, `days`, format, client, session type,
   `time`, word sequence; the Gate A definition) equals an earlier one is flagged
   `identical_signature_repeat`, kept, and counted (en_es train 58, fr_en train 1,832).
8. **Events and provisional annotations (added after the real assembly).** `all_tags` keeps the
   annotator's order (confidence, then taxonomy rank, spec 11.2) instead of being re-sorted by
   subject name; `offline_training_subject` is taken from the annotation and re-verified on every
   event against the rule and the frozen rank. The status of the annotation table is carried
   without a schema change: `assembly-manifest.json` has `annotation_status`
   (`provisional_gate_b_not_met` while Gate B is NOT MET), the table SHA-256, the Gate B report
   reference and the annotator manifest, and every event's `provenance.record_ref` ends with
   `|taxonomy:<version>|annotator:<id>|annotation_status:<status>`. Exercises of unclassifiable
   items go to the `unannotated` stream, never to `Question` or offline events; real counts and the
   bias of that routing (one-token exercises) are in `docs/slam-processing.md` section 9.
9. **Streaming layout.** One pass per partition file; each exercise is appended to a spill file
   and the byte range of every student is remembered, so the final exercise table is written
   sorted by student, then `sequence_index`, without keeping the records in memory.

## Consequences

* `sequence_index` and the order key are in `schemas/history.py`, `docs/schemas.md` and
  `tests/schemas/test_relative_clock.py`; A-13 must be updated by the lead to the new key.
* The boundary-tie users (`en_es`: 66 between train and dev, 60 between dev and test) are ordered
  by partition, not by anything inferred; this is a stated convention, not an observation.
* A student split into non-contiguous blocks inside one file would still be reassembled (ranges are
  tracked per student); the real files have none (counted: 0).
* `exercise_id` repeats inside a history (the same sentence practised again), which the validator
  allows because offline events have no `lesson_id` (the idempotency key is checked only when a
  lesson is set).

Spec refs: sections 11.2 (split, ordering), 12.2, 14.4. Assumptions: A-02, A-06, A-13. ADR-0008
(canonical sources), ADR-0009 (immutability).
