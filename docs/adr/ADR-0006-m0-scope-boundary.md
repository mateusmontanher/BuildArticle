# ADR-0006: M0 scope boundary

Status: Accepted (M0)

## Context

The roadmap tells M0 to establish the environment, contracts, config, tests and governance, and
not to "program any architecture before establishing data and metric tests". M0 does not depend
on GPU or UI. The spec's later sections describe much more (§3-§7, §12.8, §13, §14). The roadmap
also says documented does not mean implemented.

## Decision

M0 delivers only:

- the repository and environment, with a recorded snapshot;
- conceptual package folders (docstring-only where later milestones own the code);
- typed contracts (`StudentEvent`, `Lesson`, `Question`, `PredictionSnapshot`, `ModelRun`,
  `Branch`) and a pure chronology validator, with tests on synthetic fixtures;
- the central config, with tests;
- docs: README, development, structure, environment, schemas, data manifest template,
  traceability, assumptions, spec conflicts, ADRs and the changelog.

M0 deliberately does not implement:

- any SLAM or STAPLE download or parsing, taxonomy, classifier or Jev workflow (M1);
- snapshot construction, metrics, bootstrap, H protocols, baselines, adapter interfaces (M2);
- features alpha, E*, T, V, R; logistic regression; SGD; Q; K-Means; HistGradientBoosting (M3);
  (amended by ADR-0023: the active P vector is `[alpha, E*, V, T]`; R removed from the active
  architecture and kept as a historical, conditional future extension);
- any Transformer or neural code (M4); any Qwen download, runtime or prompt code (M5);
- benchmark and reports (M6); event store, replay, branch manager, curriculum planner, UI,
  simulator (M7); article (M8);
- services, databases, queues or cloud;
- the superseded P plus Transformer fusion and adapter (§12.4-12.7), and S and N metrics.

The packages `data`, `evaluation`, `curriculum`, `platform` and `models/*` stay docstring-only.

## Consequences

- No claim of predictive quality, calibration or learning effect is possible from M0 artifacts.
- The roadmap row for M0 moves forward only with evidence (tests, commands, files).
- Later milestones start from stable contracts and config rather than from ad hoc structures.

## Spec refs

Roadmap M0 (deliverables, Definition of Done, "Fonte completa": §1, §8-11, §14.4, §14.6),
roadmap "Backlog protegido". §7, §12.8, §13, §14.7 (later work), §12.4-12.7 (historical).
