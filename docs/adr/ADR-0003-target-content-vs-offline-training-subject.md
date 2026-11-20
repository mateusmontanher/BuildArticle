# ADR-0003: `target_content` against `offline_training_subject` against `all_tags`

Status: Accepted (M0)

## Context

Questions are multi-tag. The spec closes three related decisions (researcher decisions, not
open questions):

- A question has a set of permanent tags and no permanent primary content (§2).
- In the runtime, exactly one subject is attributed to each attempt; only that subject's history
  receives the result. Example: tags {A, B, C}, P selects B, so `target_content=B` and A and C
  are untouched (§4 step 4, §8).
- SLAM had no P policy, so the project must not reconstruct a `target_content` that P would have
  chosen (§2, §8, §10 item 3). When the offline supervised pipeline needs a single subject per
  exercise, it uses an `offline_training_subject`: highest-confidence tag, stable taxonomy
  tie-break, chosen independently of Y and the future, with a low-confidence flag for audit
  (§11.2). This is a preparation label, not a primary tag and not a cause.

The spec's mandatory log list (§14.4) names `target_content` for events in general. That list
describes the playground and cannot be applied literally to SLAM-derived records (see
`docs/spec-conflicts.md` SC-07).

## Decision

- `all_tags`: on the Question and copied on events. At least one tag, no duplicates, order
  preserved. Never reduced to a primary tag.
- `target_content`: single subject for one runtime attempt; must be a member of `all_tags`.
- `offline_training_subject`: single subject from the offline annotation rule; must be a member
  of `all_tags`; carries a low-confidence marker. It is a separate field.
- An event is one of two kinds, derived from which field is set (the `attribution_kind`
  property: `runtime_target` or `offline_training`): a runtime attempt (carries `target_content`)
  or an offline SLAM-derived record (carries `offline_training_subject`). One field is never
  overloaded for both, and an event with both or neither is invalid.
- Offline records carry `source_actor = dataset`, a `provenance` and an observed `response`, and
  the `offline_low_confidence` flag (set if and only if the event is offline). They carry no
  runtime selection metadata (`model_id`, `model_version`, `selection_policy_version`,
  `prediction_snapshot_id`, `score_when_selected`), and no `slot_type` or `day_index`;
  `lesson_id` is optional on them. Runtime attempts require `lesson_id`. No value is invented to
  satisfy a "mandatory" list.
- The contract records the attributed subject. It does not record who selected it (P, Q, a
  curriculum plan or a fixed diagnostic).

## Consequences

- Downstream code can tell a runtime observation from a derived offline record, so offline
  training data cannot be passed off as a historical P decision.
- Tests need failing cases for: target not in tags, empty or duplicate tags, both attributions
  present, neither present.
- The taxonomy order used for the tie-break lives in M1 (A-17); M0 stores only a taxonomy
  version string.
- `offline_training_subject` can be duplicated into several supervised examples only by an
  explicit later decision; the spec says one supervised example per exercise (§11.2).

## Spec refs

§2 (question contract, closed decision), §4 step 4, §8 closed decisions, §10 item 3, §11.1
(window by subject), §11.2 (`offline_training_subject`), §12.2, §12.8.1 (pre-training row), §14.4.
