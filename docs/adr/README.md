# Architecture decision records

Short MADR-style records (Context, Decision, Consequences, Spec refs). They record engineering
decisions for the repository. They do not replace or amend the research spec, which stays
canonical (Notion page `4135ccb5-0fb8-81bc-bef7-c3686567059e`). Where an ADR and the spec
disagree, the spec wins and the ADR must be corrected.

Provenance: unless stated otherwise, these decisions are AI-assisted engineering choices made
during M0, not research findings. See `docs/assumptions.md`.

| ADR | Title | Status |
| --- | --- | --- |
| [ADR-0001](ADR-0001-python-tooling-and-dependencies.md) | Python tooling and dependency management | Accepted (M0) |
| [ADR-0002](ADR-0002-event-history-vs-model-state.md) | Event contract: factual history separate from model-specific state | Accepted (M0) |
| [ADR-0003](ADR-0003-target-content-vs-offline-training-subject.md) | `target_content` against `offline_training_subject` against `all_tags` | Accepted (M0) |
| [ADR-0004](ADR-0004-evaluation-horizon-vs-lesson-size.md) | Evaluation horizon H against lesson size M | Accepted (M0) |
| [ADR-0005](ADR-0005-central-config-status-taxonomy.md) | Central config with a status taxonomy | Accepted (M0) |
| [ADR-0006](ADR-0006-m0-scope-boundary.md) | M0 scope boundary | Accepted (M0) |
| [ADR-0007](ADR-0007-diagnostic-day-slot-representation.md) | Representation of the day-1 diagnostic slot | Accepted (M0) |

Statuses in use: Proposed, Accepted (M0), Superseded. Keep the Decision and Consequences sections
aligned with `docs/schemas.md` and `configs/default.toml`.
