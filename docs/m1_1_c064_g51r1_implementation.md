# C0.6.4 / G5.1-R.1 — Residual Semantic Validation & Remediation Closure (implementation)

Package: `src/buildarticle/data/c064/g51r1/`. Tests: `tests/test_c064_g51r1.py`. Restricted outputs (prompt keys,
prompt text, reviewer evidence; git-ignored): `data/processed/m1_1_c064_g51r1/{restricted,review_runs,baseline}`.
Store copies: `data/processed/m1_1_c064_scale/g51r1/dryrun/`. Sanitized outputs: `data/processed/m1_1_c064_g51r1/sanitized`
(pt-BR report `RELATORIO_G51R1_pt-BR.md`). Execution manifest: `data/manifests/c064_g51r1_residual_validation_manifest.json`.

Scope: a bounded complement to G5.1-R, which is not rebuilt. It reviews the residual candidates that G5.1-R listed as
scope-extension diagnostics, re-reviews a seeded sample of G5.1-R's promoted corrections, and runs constructed
difficult controls. All of it is source-only. The frozen taxonomy v2.1, student partitions, population B, G5.2-R and G6
are untouched.

| Module | Responsibility |
|---|---|
| `common` | paths, frozen G5.1-R reference values (post-state fingerprints, full historical SQLite hashes), protocol constants |
| `discovery` | Agent A: row-level reproduction of G5.1-R `scope_extension` (same spaCy models and settings) on the pre-G5.1-R snapshot and on current production |
| `sample` | Group B: 15 + 15 corrections from the promoted G5.1-R manifest, `random.Random(20261125)`, STAPLE then SLAM |
| `controls` | Group C: 20 locally constructed controls with expected readings and scoring registered before review |
| `review` | Agent B: authorisation gate, ceiling, blinded mixed batches (two per language), validator (adds ABSTAIN and `uncertainty`) |
| `adjudicate` | Agent C: pre-registered rules A1-A6, B1-B3, gates G1/G2 (rules fingerprint frozen in the case manifest) |
| `remediation` | Agent C: reuses `g51r.remediation` (manifest rows, validation, copy, corrected record, diff), revisions prefixed `G5.1-R.1` |
| `verify` | Agent D: stdlib-only independent QA written from the data contracts (`--mode dry-run|post-promotion`) |
| `closure` | SQLite fingerprint reconciliation, before/after statistics, stale register, semantic-status recommendations |
| `run` | driver: `discover`, `record-authorisations`, `prepare-review`, `ingest-review`, `prepare-retry`, `adjudicate`, `dry-run`, `promote`, `fingerprints`, `post-audit`, `quality-gates`, `manifest` |

Order: `discover` (freezes the candidate manifest, Group B sample, Group C controls and the rules fingerprint into one
case manifest) -> researcher authorisation -> `record-authorisations` -> `prepare-review` -> blinded workers (native
Agent tool) -> `ingest-review` -> `adjudicate` -> `dry-run` -> `verify --mode dry-run` -> `promote` (gated on the
recorded authorisation, QA PASS bound to the manifest and diff fingerprints, and calibration PASS) -> `fingerprints` ->
`post-audit` -> `verify --mode post-promotion` -> `quality-gates` -> `manifest`.

Rules: uncertainty is never turned into a label (AMBIGUOUS, ABSTAIN and high-uncertainty SUPPORTED are never applied). A
second reviewer's disagreement never reverses a G5.1-R correction; a reversal needs separate researcher authorisation.
A failed calibration gate or systematic Group B disagreement (at least 3 of 15) blocks promotion for that corpus. Group
B agreement estimates agreement inside the corrected population only. Groups A and C never estimate corpus accuracy.

SQLite: whole-file hashes depend on page layout, header counters, checkpoint timing and copy method, so they are not
verification references. The references are the logical fingerprints (per-phase record and subject-set fingerprints,
plus a fingerprint of the content of every table) and the final whole-file hash taken after a verified stable
`wal_checkpoint(TRUNCATE)`. The historical G5.1-R hashes are kept, and their difference is reconciled in
`sanitized/sqlite_fingerprints.json`.
