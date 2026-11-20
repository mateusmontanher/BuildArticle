# ADR-0007: Representation of the day-1 diagnostic slot

Status: Accepted (M0)

## Context

§14.2 says each item has `slot_type = review | introduction`. On day 1 the five review positions
are a fixed curricular diagnostic, the other three are introduction items, and the exception must
be registered. §4 step 2, §8 and §12.8.3 say lesson 1 is a universal diagnostic with no
individual P ranking. The spec does not say how the diagnostic is recorded
(`docs/spec-conflicts.md` SC-08).

## Decision

`slot_type` stays the spec's two-value set, `review | introduction` (`SlotType`). The diagnostic
is a boolean `Lesson.is_diagnostic` on the lesson (default false). Slots of a diagnostic lesson
are still review or introduction slots. The flag is not tied to `day_index == 1`: which day is
diagnostic is curriculum data, not a schema constant.

Rationale: it stays faithful to the spec literal; consumers that only care about review against
introduction keep working; the diagnostic exception is explicit and filterable; a third literal
would force every consumer to handle a value the spec does not list.

Also:

- the diagnostic is a curriculum decision, not a model decision, so its attempts need no
  prediction snapshot or selection score (`LessonAttempt.prediction_snapshot_id` is optional);
- each attempt still carries exactly one `target_content` from `all_tags`;
- no diagnostic count is hard-coded; lesson size is `len(attempts)`.

## Consequences

- Day-1 lessons can be identified without a special-case literal.
- A `StudentEvent` has `slot_type` but no diagnostic flag; consumers that need to know whether an
  event came from a diagnostic lesson join through `lesson_id`.
- Whether a diagnostic lesson triggers the single SGD step is not decided here (A-21, M3).

## Spec refs

§4 step 2, §8 (first diagnostic lesson not a pending concept), §12.8.3 step 3, §14.2 (slot types
and day 1 exception), §14.6 (plan_lesson after the diagnostic day).
