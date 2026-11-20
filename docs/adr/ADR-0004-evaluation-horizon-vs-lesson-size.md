# ADR-0004: Evaluation horizon H against lesson size M

Status: Accepted (M0)

## Context

Two different quantities share the number five in the spec.

- `M` is the number of questions presented per lesson. The classical protocol uses M=5; the demo
  uses 5 review slots plus 3 introduction slots, eight in total, only in the demo platform
  (§4.1, §8, §14.2).
- `H` is the horizon of future eligible questions of one subject used to evaluate a frozen
  snapshot. H=1 is the primary check, the control is H0=5, and the experimental rule is
  `H(P)=5+round(5(2P-1)^2)` bounded to 5-10 (§6, §11.1).

The spec states it directly: "H nao e M" (§4.1). Changing the selection policy does not change the
meaning of H, and the roadmap repeats that an evaluation horizon differs from lesson size.
Notation also collides (`H0`, `H1`, "B"; see `docs/spec-conflicts.md` SC-05).

## Decision

- Config keeps them in separate tables with descriptive names. Lesson structure: `m_review`,
  `m_intro` (plus lessons per virtual day, sessions and lessons per session for the demo).
  Evaluation horizon: `primary`, `control`, `secondary`. The H(P) parameters (base, amplitude,
  minimum, maximum) are a separate hypothesis table, and the H_budget rule is another.
  `m_review` is `locked`; the horizons and the demo lesson shape are `engineering_defaults`; H(P)
  is `needs_empirical_validation` (ADR-0005).
- A Lesson is data: an ordered list of attempts with `Lesson.size == len(attempts)`. It has no
  horizon field (an attempt to pass one is rejected as an unknown field) and no hard-coded size.
- No identifier named `H`, `H0`, `M` or `B` in code or config.
- Demo slot counts are demo configuration and do not redefine offline training or evaluation
  (§14.7 precedence).
- A config validation rule rejects inconsistent horizon parameters (for example a minimum
  above the maximum). M0 does not implement any evaluation logic.

## Consequences

- Changing the lesson size in the demo cannot silently change the evaluation protocol.
- Tests cover the two groups independently. A test must not require the horizon to equal the
  lesson size numerically (QA MIN-5): that would couple the two concepts.
- Secondary horizon values follow §11.1 ({1,3,5,10}) because §6, §11.3 and the roadmap list
  subsets (SC-04). All remain provisional.

## Spec refs

§4.1 "H nao e M", §6 (protocols A and B), §8, §11.1, §11.3, §14.2, §14.7 precedence.
