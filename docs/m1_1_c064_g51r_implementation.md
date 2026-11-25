# C0.6.4 / G5.1-R — Source-Only Semantic Label Remediation (implementation)

Package: `src/buildarticle/data/c064/g51r/`. Tests: `tests/test_c064_g51r.py`. Restricted outputs (row level: prompt
keys, marker tokens, reviewer evidence; git-ignored): `data/processed/m1_1_c064_g51r/{restricted,review_runs,baseline}`.
Store copies (the `ProductionStore` class only opens SQLite files under the scale tree): `data/processed/m1_1_c064_scale/g51r/dryrun/`.
Sanitized outputs: `data/processed/m1_1_c064_g51r/sanitized`. Bundle: `data/reports/m1_1_c064_G51R_SEMANTIC_REMEDIATION_BUNDLE.zip`.
Sanitized manifest: `data/manifests/c064_g51r_semantic_remediation_manifest.json`. pt-BR report:
`sanitized/RELATORIO_G51R_pt-BR.md`.

Scope: the two systematic defects found by G5: D1, where STAPLE `verb_forms.person_number_agreement` was omitted
with English auxiliaries, and D2, where SLAM `pronouns.formal_informal_address` was omitted with tú-forms. This is a
targeted remediation, not a reclassification. The taxonomy (v2.1, 38 subjects), subject IDs and definitions are
unchanged.

| Module | Responsibility |
|---|---|
| `common` | paths, frozen reference values (G5 store/bundle hashes), defects, decision states, review budget |
| `baseline` | Phase 0: G5 inventory reuse, reported-vs-observed table, annotation fingerprints, protected digests, one-time SQLite snapshot |
| `discovery` | Phase 1: D1/D2 retrieval rules (G5 regexes, byte-identical), G5-adjudicated arm, counterexample triage, controls, frozen candidate manifest, spaCy scope-extension diagnostics (separate) |
| `review` | Phase 2: authorisation gate, budget ledger, blinded one-subject batch builder, output validator (no model call) |
| `adjudicate` | Phase 2: pre-registered disposition rules R1-R7, calibration gate, approvals |
| `remediation` | Phase 3/4: correction manifest, pre-apply validation, dry-run on a SQLite backup copy, idempotent apply via `scale.recovery.G4.revise`, diff, rollback reconstruction, promotion gate |
| `stats` | before/after statistics at prompt, item, event and student level (permitted metadata only) |
| `staleness` | Phase 5: register of downstream artefacts made stale (no historical file is edited); recomputed G5 agreement (descriptive) |
| `verify` | independent QA (Agent E): stdlib only, imports no `buildarticle` module, written from the data contracts |
| `report`, `bundle`, `reproduce_offline` | pt-BR report, sanitized bundle, offline reproduction |
| `run` | driver: `baseline`, `discover`, `record-authorisations`, `prepare-review`, `ingest-review`, `prepare-retry`, `adjudicate`, `dry-run`, `promote`, `stats`, `post-audit`, `quality-gates` |

Order: `baseline` -> `discover` (freezes the candidate manifest) -> researcher authorisation -> `prepare-review` ->
blinded workers (native Agent, model=sonnet) write `output.jsonl` -> `ingest-review` -> `adjudicate` -> `dry-run` ->
`verify` (independent) -> `promote` (gated: recorded authorisation + QA PASS bound to the manifest and dry-run diff
fingerprints) -> `stats` -> `post-audit` -> `quality-gates` -> commit -> `bundle <commit>`.

Correction mechanism: the existing G4 versioned revision is reused. Each corrected prompt gets one `record_revisions`
row that keeps the previous record and its fingerprint. The corrected output must pass the frozen G3 validator, so
evidence has to be verbatim. The cache then serves the new record, and every consumer reads annotations through the
cache, so SLAM items and events inherit the correction through `prompt_key`. Re-applying is a no-op. The pre-G5.1-R
state can be restored in two ways: from `record_revisions.previous_record`, or from the snapshot
`data/processed/m1_1_c064_g51r/baseline/production_store_pre_g51r.sqlite`.

Boundaries: G5.1-R never opens an outcome, answer, reference translation, validation/test history or phase-B unit. It
builds no predictive feature, target or model, and leaves student splits and the G1 partition conflict untouched.
Uncertain cases (AMBIGUOUS, INSUFFICIENT_EVIDENCE) are never applied. The review is AI-assisted (Sonnet) and has not
been validated by a human. Promotion does not approve G5.2-R, G6, an eligibility policy or training.

Downstream: when promoted, the G5 coverage/longitudinal/co-occurrence/policy outputs, the scale/G4 analysis tables and
the G5 bundle/manifest are registered STALE in `sanitized/downstream_stale_register.csv`. G5 eligibility conclusions
must not be reused without G5.2-R recomputation.
