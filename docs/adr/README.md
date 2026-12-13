# Architecture decision records

> **Note (repository cleanup, December 2026).** The code, reports and implementation notes of the
> abandoned approaches (C0.5–C0.6.3 labeling, taxonomy v1 annotator and Gate B, micro-pilot) were
> removed from the main branch. Links to them from older entries resolve on the
> [`fse-v1`](https://github.com/mateusmontanher/BuildArticle/tree/fse-v1) branch, which keeps the
> full history.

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
| [ADR-0008](ADR-0008-canonical-source-selection-and-duplicate-policy.md) | Canonical source selection and duplicate policy | Accepted (M1) |
| [ADR-0009](ADR-0009-source-immutability-and-manifest-provenance.md) | Source immutability and manifest provenance | Accepted (M1) |
| [ADR-0010](ADR-0010-slam-time-representation-and-policy.md) | SLAM time representation and policy | Accepted (M1) |
| [ADR-0011](ADR-0011-slam-student-identity-ordering-and-ids.md) | SLAM student identity, ordering and ids | Accepted (M1) |
| [ADR-0012](ADR-0012-taxonomy-v1-derivation-and-subject-selection.md) | Taxonomy v1 derivation and subject selection | Accepted (M1) |
| [ADR-0013](ADR-0013-annotator-adapters-gate-b-and-provisional-status.md) | Annotator adapters, Gate B and provisional status | Accepted (M1), annotations provisional |
| [ADR-0014](ADR-0014-student-split-algorithm-and-freeze-policy.md) | Student split algorithm and freeze policy | Accepted (M1) |
| [ADR-0015](ADR-0015-c0-observed-task-identity.md) | C0 identity from observed task evidence | Accepted (M1.1 C0) |
| [ADR-0016](ADR-0016-c052-hierarchical-taxonomy-and-system-one-contract.md) | C0.5.2 hierarchical taxonomy and System One contract | Accepted (M1.1 C0.5.2), taxonomy provisional |
| [ADR-0017](ADR-0017-c053-spacy-evidence-in-the-jev-state.md) | C0.5.3 spaCy evidence in the Jev state (V4) | Accepted (M1.1 C0.5.3), paid inference not authorized |
| [ADR-0018](ADR-0018-c06-direct-llm-labeling.md) | C0.6 direct LLM labeling (Haiku under Sonnet), independent of Jev | Provisional candidate (M1.1 C0.6), no human gold |
| [ADR-0019](ADR-0019-c061-hybrid-labeling.md) | C0.6.1 hybrid labeling: Haiku + Jev V3 verifier + Sonnet adjudication | Provisional candidate (M1.1 C0.6.1), no human gold, paid Jev pending |
| [ADR-0020](ADR-0020-c062-jev-census-and-ensemble-benchmark.md) | C0.6.2 authorized Jev V3 census and offline Haiku + Jev ensemble benchmark | Provisional candidate (M1.1 C0.6.2), inconclusive, no human gold |
| [ADR-0022](ADR-0022-c064-student-disjoint-longitudinal-benchmark.md) | C0.6.4 student-disjoint longitudinal benchmark; provider partitions as provenance metadata (amends G1 section 9.3, clarifies ADR-0014) | Accepted (G5.2-R, researcher Gate 1, 2026-11-26) |
| [ADR-0023](ADR-0023-c1-p-feature-vector-without-r.md) | C1 closure: P feature vector `[alpha, E*, V, T]`; R removed from the active architecture (amends ADR-0006 feature list) | Accepted (C1 closure, 2026-11-29) |
| [ADR-0024](ADR-0024-c2-residual-feature-decisions.md) | C2 residual feature decisions: cold-start rows included, LOSO prior for training rows, train median T / mean V fills, exposure predicate | Accepted (C2, 2026-11-29) |
| [ADR-0025](ADR-0025-v0-validation-snapshots-and-horizon-order.md) | V0 validation preparation: local processing, conditional external attribution of cache misses, session-index partial order for H > 1 windows | Accepted (V0, 2026-11-29) |

Statuses in use: Proposed, Accepted (M0), Superseded. Keep the Decision and Consequences sections
aligned with `docs/schemas.md` and `configs/default.toml`.
