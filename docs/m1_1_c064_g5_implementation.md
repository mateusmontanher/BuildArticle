# C0.6.4 / G5 — Subject Reliability, Coverage & Eligibility Analysis (implementation)

Package: `src/buildarticle/data/c064/g5/`. Tests: `tests/test_c064_g5.py`. Restricted outputs (row level, may contain
corpus text or identifiers, git-ignored): `data/processed/m1_1_c064_g5/{restricted,review_runs}`. Sanitized outputs:
`data/processed/m1_1_c064_g5/sanitized`. Bundle: `data/reports/m1_1_c064_G5_SUBJECT_ELIGIBILITY_REVIEW_BUNDLE.zip`.
Sanitized manifest: `data/manifests/c064_g5_subject_eligibility_manifest.json`.

| Module | Responsibility |
|---|---|
| `common` | paths, frozen reference values, analysis configuration (`CONFIG`, fingerprinted), I/O helpers |
| `access` | read-only data access: allowlist projection of training events, `mode=ro` SQLite, path guards that refuse outcome / validation / test files |
| `dataset` | in-memory assembly (taxonomy, training events, STAPLE item map, effective annotations) |
| `baseline` | G5.0 fingerprints, inventory reconciliation, data-boundary checks, provider/project partition audit |
| `sampling` | frozen sampling plan (A probabilistic, B targeted with documented heuristics, C known G4 cases) |
| `review` | authorisation gate, review budget ledger, blinded batch builder, output validator (no model call) |
| `metrics` | agreement metrics (exact, Jaccard, micro/macro positive agreement, Wilson, prompt bootstrap) |
| `semantic` | production-vs-reviewer comparison, divergence typing, adjudication join, reliability flags, pattern exposure |
| `coverage` | G5.2 subject coverage and distributions (explicit denominators) |
| `longitudinal` | G5.3 exposure matrix, temporal support, concentration (N_eff), horizon exposure opportunities |
| `cooccurrence` | G5.4 pairwise co-occurrence, redundancy flags, incidence spectrum, attribution risk; G5.5 cross-corpus |
| `policy` | G5.6 support grid, sensitivity grid (144 combinations), three PROPOSED scenarios, decision matrix |
| `figures` | deterministic SVG figures from sanitized tables |
| `verify` | independent verification (stdlib + read-only SQLite; imports no other G5 module) |
| `notes`, `report`, `bundle`, `reproduce_offline` | execution notes, pt-BR report, bundle build/verification, offline reproduction |
| `run` | driver: `freeze`, `prepare-review`, `ingest-review`, `analyze` |

Order: `run freeze` -> (authorisation recorded) -> `run prepare-review` -> blinded workers (native Agent, model=sonnet)
write `output.jsonl` -> `run ingest-review` -> executor adjudication (`restricted/adjudication.json`) -> `run analyze` ->
`verify` -> QA -> commit -> `bundle <commit>`.

Boundaries: no outcome, answer, reference translation, validation/test history or phase-B annotation is opened; no
predictive feature, target or model; production annotations are never modified (proposed corrections are a separate,
unapplied artefact); the subject policy is PROPOSED_NOT_FROZEN.
