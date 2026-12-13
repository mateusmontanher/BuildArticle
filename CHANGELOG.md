# Changelog

> **Note (repository cleanup, December 2026).** The code, reports and implementation notes of the
> abandoned approaches (C0.5–C0.6.3 labeling, taxonomy v1 annotator and Gate B, micro-pilot) were
> removed from the main branch. Links to them from older entries resolve on the
> [`fse-v1`](https://github.com/mateusmontanher/BuildArticle/tree/fse-v1) branch, which keeps the
> full history.

All notable changes to this project are documented here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/); versions are not released yet.

## [Unreleased]

### Added (M1.1 C2 - feature engineering and student-subject datasets; see docs/c2_closure_ptbr.md, ADR-0024)

- `buildarticle.data.c2`: fail-closed input access (`access`), pure feature formulas (`features`), atomic causal
  batch state engine (`engine`), train-only priors and fills (`preprocessing`), decision gating (`decisions`),
  materializer (`materialize`) and local retrieval/export interface (`store`).
- Restricted store `data/processed/m1_1_c2/restricted/v1/c2_features.sqlite3` (git-ignored): event ledger,
  student x subject exposure/supervised histories, factual feature datasets D(u,c), per-pair manifests and the
  model-ready global matrix `[alpha, e_star, v, t]` with `y` stored separately.
- Residual decisions (single researcher matrix): cold-start rows included, leave-one-student-out prior for training
  rows, train median T / train mean V fills, exposure predicate. Register `data/manifests/c2_residual_decisions_v1.json`.
- Independent QA `scripts/c2_independent_qa.py` (SQL window re-derivation of every row from G6.7),
  `scripts/c2_reproducibility.py`, `scripts/c2_freeze_manifest.py`, `scripts/c2_bundle.py`; tests
  `tests/test_c2_engine.py`, `tests/test_c2_pipeline.py`. No model trained; training authorization remains separate.

### Changed (M1.1 C1 closure - P feature vector without R; see docs/c1_final_closure_ptbr.md, ADR-0023)

- Active P feature vector frozen as `[alpha, E*, V, T]` (`locked.p_features.vector`, `buildarticle.data.c1.contract`);
  R removed from the active architecture after the C1-R audit (0 / 1,291,189 training positions computable).
- Removed the cold-start convention `r_before_comparable_pair` from config and schema; the schema rejects it.
- Added `scripts/c1_freeze_contract.py` (manifest `data/manifests/c1_contract_v1.json`), `scripts/c1_verify_closure.py`
  (independent closure QA) and `tests/test_c1_contract.py`. Historical C0.5 smoke code and G1 text unchanged.
- Whole-config hash changed; `split-v1` validation reports its designed `CONFIG_HASH` warning, split parameters unchanged.

### Added (M1.1 Gate C0.6.4 / G4 - final annotation closure and quarantine recovery; see docs/m1_1_c064_scale_implementation.md)

- `scale/recovery.py`: append-only G4 layer on the production store (`g4_recovery`, `g4_attempts`, `record_revisions`,
  `semantic_alerts`), deterministic `discontinuous-evidence-split-v1` repair, targeted Haiku re-inference with a separate
  36-output ceiling, versioned semantic revisions; `g4_verify.py` (independent stdlib verification, 51 checks),
  `g4_closure.py` (deltas, bundle, report), `g4_reproduce_offline.py`; `tests/test_c064_g4.py`.
- Result: all 16 quarantines recovered (13 deterministic, 3 Haiku; 4 Haiku outputs, US$ 0.00); A1 5,098/5,098 and A2
  5,000/5,000 COMPLETE (structural); 2 semantic alerts adjudicated (1 confirmed error corrected by revision, 1 valid with an
  evidence note); phase B DEFERRED; AI_ASSISTED_ONLY.

### Added (M1.1 Gate C0.6.4 / Scale - production annotation EXECUTED; see docs/m1_1_c064_scale_implementation.md)

- Production source-only annotation run with Haiku only under recorded researcher confirmations: A1 SLAM 5,096/5,098 prompts
  validated (2 quarantined), A2 STAPLE 4,986/5,000 (14 quarantined), A2 monitored batch PASS, phase B DEFERRED; 10,255 of
  10,628 requested outputs, US$ 0.00 incremental.
- `scale/analysis.py`: restricted prompt/item annotation indexes and sanitized descriptive statistics (per-subject prompt,
  exercise, event and student frequencies by language, label density, co-occurrence, 32 shared-candidate coverage).
- CLI `prepare --count/--retry-only`, `ingest-ready`, `halt`, `resume --clear-capacity-halt`; independent recomputation
  extended to the annotation statistics (read-only SQLite); review bundle rebuilt for the executed state with stronger
  restricted-content checks in the offline reproduction; 2 new tests (35 total).

### Added (M1.1 Gate C0.6.4 / Scale - production annotation infrastructure; production NOT executed; see docs/m1_1_c064_scale_implementation.md)

- `buildarticle.data.c064.scale`: production protocol `c064-source-only-haiku-v2-production-1` (semantic contract of the G3.1
  protocol verified unchanged; new fingerprint because the G3.1 fingerprint hashes retry budgets), per-corpus authorisation gate
  (A1/A2 independent, phase B always refused), transactional SQLite ledger + `source-label-cache-v1` production cache,
  supervisor with checkpoint/resume/halt, A2 monitoring design, materialisation/statistics functions, CLI, independent
  recomputation and review-bundle tooling; `tests/test_c064_scale.py` (33 mocked tests). No corpus text was transmitted
  (no researcher confirmation recorded): A1 and A2 are NOT_AUTHORIZED, phase B DEFERRED, incremental cost US$ 0.00.

### Added (M1.1 Gate C0.6.4 / G3 - final adjudication, taxonomy refinement, targeted/independent validation and readiness; see docs/m1_1_c064_g3_implementation.md)

- Adjudication ledger of the 40 G2 provisional reference prompts and the 18 disputed-label records (AI-assisted; blinded A1
  re-annotation + supervisor adjudication), `gender_number_agreement` review and an immutable refined taxonomy
  `c064-shared-es-en-v2` (v1 untouched) with migration matrix, change types and shared-subject equivalence record
  (`data/taxonomy/c064-shared-es-en-v2/`).
- Classification protocol v2 (`configs/c064/g3/`): stronger duplicate-subject instruction plus deterministic canonicalization
  (strict and canonical validity both reported), predeclared acceptance criteria frozen before inference.
- Package `buildarticle.data.c064.g3`: fresh independent sample (30 SLAM es + 30 STAPLE en), targeted regression set, bilingual
  diagnostic re-run, blinded fresh reference, metrics with prompt-level bootstrap intervals, readiness verdicts, full-corpus
  execution plan with idempotent checkpoint/resume (mocks only), offline-reproducible review bundle without restricted text.
- 216 Haiku outputs (budget 228), no retries, US$0; no full-corpus run, no training, no cache promotion, no push.
- `pyproject.toml`: per-file E501 ignores for the `c064/g3` modules and tests.
### Added (M1.1 Gate C0.6.4 / G2 - shared es/en taxonomy, source-only classification and controlled pilot; see docs/m1_1_c064_g2_implementation.md)

- Shared taxonomy `c064-shared-es-en-v1` (38 historical IDs preserved; 13 shared_equivalent, 20 shared_with_defined_limitations,
  5 Spanish-only language_specific) with migration and cross-language equivalence matrices, an AI-assisted semantic review
  resolved before freezing, and a tracked manifest (`data/taxonomy/c064-shared-es-en-v1/`).
- Source-only classifier infrastructure `buildarticle.data.c064.g2`: input contract (language + original prompt only), strict
  output schema and deterministic validator with derived evidence offsets, `source-label-cache-v1` cache contract (pilot
  bypass, promotion refused), opaque run orchestration with retry budget, frozen protocol under `configs/c064/g2/`.
- Controlled pilot (50 SLAM es + 50 STAPLE en prompts x 2 Haiku passes, 24-prompt bilingual diagnostic suite, blinded
  AI-assisted provisional reference), descriptive metrics, independent recomputation and a review bundle. No full-corpus
  inference, no paid API, no training, no cache promotion.
### Added (M1.1 Gate C0.6.4 / G1 - definitive dataset selection and materialization; see docs/m1_1_c064_g1_implementation.md)

- New package `buildarticle.data.c064.g1` materializing the approved scope: SLAM 20190204 `en_es` (es->en,
  `reverse_translate`/`reverse_tap`, lesson/practice/test, no minimum history) with the frozen `split-v1`, a training-only
  `Y_error` artifact, per-split event indexes, canonical exercise catalog, `prompt-identity-v1` prompt inventory and
  item->prompt map, plus the STAPLE `en_pt` exercise bank (no students or outcomes). Manifest `g1-selection-v1` with a
  semantic fingerprint; held-out (validation/test) labels are never decoded (instrumented, tested).
- No classification, labeling, training or network use; G2/G3 not started. 21 new tests; review bundle
  `data/reports/m1_1_c064_G1_SELECTION_REVIEW_BUNDLE.zip`.
- `pyproject.toml`: per-file E501 ignore for the `c064/g1` modules.

### Added (M1.1 Gate C0.6.4 / G0 - single-direction dataset audit; see docs/m1_1_c064_implementation.md)

- New package `buildarticle.data.c064` (read-only audit; no network, no model calls, USD 0): raw SLAM census by ordered
  direction (es>en, en>es, en>fr; listening has no text prompt), sequential eligibility funnel, prompt provenance
  (`observed_original` for 1,184,199 events, 471,472 listening events missing), longitudinal histories, STAPLE inventory
  (English -> hu/ja/ko/pt/vi only) and SLAM x STAPLE compatibility (no exact match), alternative-bank feasibility.
- Exact reconciliation with the historical C0 identity map (events, 27,558 canonical hashes, 0 per-event hash mismatches).
- Independent recomputation by agent A5 (59 groups / 67,617 cells agree, `PASS_WITH_NOTES`); 39 new tests; review bundle
  `data/reports/m1_1_c064_G0_DIRECTION_AUDIT_BUNDLE.zip`. G1 awaits the researcher; G2/G3 not started.
- `pyproject.toml`: per-file E501 ignore for `c064` modules and tests.

### Added (M1.1 Gate C0.6.3 - presence-based linguistic labeling; see docs/m1_1_c063_implementation.md)

- New package `buildarticle.data.c063` and taxonomy `linguistic-presence-c063-v1` (same 38 subject IDs, definitions
  rewritten as observable presence; 6 definitions flagged `requires_definition_decision`). New worker protocol
  `c0.6.3-haiku-presence-v1`; frozen `c0.6-haiku-direct-v2` and `pedagogical-hierarchical-c0.5.2-v1` untouched.
- Controlled comparison: 20 historical anchors (A cached / B prompt-only / C prompt+taxonomy) and 80 new content keys
  (A vs C), two Haiku passes each, 400 new item-level classifications, 0 Jev calls, USD 0. Exploratory result: exact
  tag-set agreement 53.8% -> 78.8%, Jaccard 0.744 -> 0.950, tags per item x2.3; no human gold. 27 new tests; ADR-0021.
- `c06.queue.ingest_shard_output` gained an optional `validator` argument (default behaviour unchanged).

### Added (M1.1 Gate C0.6.2 - authorized Jev V3 census + offline ensemble benchmark; see docs/m1_1_c062_implementation.md)

- New package `buildarticle.data.c062`: budget-guarded executor for the exact C0.6.1 Plan B (fingerprint
  `2b06c135…`, ceiling USD 0.15, dedicated `c062_*` ledger), paired master dataset with a three-state Jev
  recovery per subject, deterministic offline aggregators S0-S7, stability/complementarity/routing/cost
  analysis and a self-contained review bundle with a stdlib-only offline replay.
- Real spend USD 0.050538 (384 requests, 0 retries). Haiku passes, V3 cache, taxonomy, routing policy and
  earlier ledgers untouched. AI adjudications are `AI_ADJUDICATED_NOT_HUMAN_GOLD`; result inconclusive. 21 new
  tests; see `data/reports/m1_1_c062_report.md` and ADR-0020.

### Added (M1.1 Gate C0.6.1 - hybrid Haiku + Jev V3 + Sonnet labeling; see docs/m1_1_c061_implementation.md)

- New package `buildarticle.data.c061` extending C0.6: exhaustive content-key equivalence audit (G0: 22,484
  groups, 10,074 modality-only merges, 0 invalid), independent second Haiku v2 pass on the 200 production keys
  (G1), frozen deterministic risk routing with stratified random control (G2), cache-only Jev V3 pairing and tag-level
  consolidation with provenance states (G3), AI adjudication of 28 cases, and unauthorized financial plans.
- No paid Jev request and no new spending; only cached V3 rows with a verified classification key are reused.
  Labels remain provisional (no human gold). 28 new tests; see `data/reports/m1_1_c061_report.md` and ADR-0019.

### Added (M1.1 Gate C0.6 - direct Haiku labeling under Sonnet supervision; see docs/m1_1_c06_implementation.md)

- New package `buildarticle.data.c06` (protocol/validator, resume-safe queue, pilot, full-corpus content-key
  scope, analysis, review bundle) and frozen worker instructions `configs/c06/worker-instructions-v{1,2}.md`.
  Jev V1-V4, caches, ledgers and the taxonomy are untouched. No paid API call; no financial authorization used.
- Pilot (201 items) + independent review + v2 + v2 retest + first production batch (200 content keys =
  287 hashes) with Haiku 5.5 workers (self-reported model id; T3 `delegate_task` unavailable). Labels are
  provisional, no human gold; see `data/reports/m1_1_c06_report.md`. 1045 tests pass.

### Added (M1.1 Gate C0.5.3 Stage B - authorized paid V4 execution; see docs/m1_1_c053_stage_b_findings.md)

- Executed the frozen, explicitly authorized plan (ceiling US$ 0.15): 201 items, 381 requests, 0
  failures, US$ 0.0734. V3 x V4 comparison, diagnostics (`c053.diagnostics`), financial ledger,
  stage-B audit (`scripts/audit_c053.py`) and an extended review bundle. Verdict: inconclusive.
- Erratum: earlier documents wrote the Jev price as "US$ 42/Mtok"; the official price is US$ 42 per
  billion input tokens (US$ 0.042/Mtok). Code (42 nano-USD/token) and costs were always correct. The
  published C0.5.2 usage report is left untouched as evidence.

### Added (M1.1 Gate C0.5.3 - spaCy evidence in the Jev state, V4; see ADR-0017)

- Dependencies: `spacy>=3.8,<3.9` and the pinned `en_core_web_sm`, `es_core_news_sm`,
  `fr_core_news_sm`, `pt_core_news_sm` 3.8.0 models (`pyproject.toml`, `uv.lock`).
- `buildarticle.data.c053`: multilingual morphosyntactic analysis (trained pipelines only, honest
  missingness, source/target roles, versioned cache), V4 state = V3 state + `linguistic_analysis`
  with a controlled-request proof, structural open-set discovery, frozen stratified paired sample,
  dry-run financial plan, a separate `c053_*` ledger with paid calls disabled by default, STAPLE
  label conventions, review bundle and independent validator.
- CLI `c053-prepare`, `c053-run --approved-plan`, `c053-bundle`; `scripts/audit_c053.py`; tests under
  `tests/data/c053/`.
- Status: PARTIAL. Offline work is complete; paid V4 inference is not authorized and was not run.
  C0, C0.5, C0.5.1 and C0.5.2 artefacts, caches, ledgers and labels are unchanged.

### Added (M1.1 Gate C0.5.2 - hierarchical Jev classification; see ADR-0016)

- Frozen taxonomy `pedagogical-hierarchical-c0.5.2-v1` (11 domains, 38 subdomains, shared by SLAM
  and STAPLE) and an explicit V1/V2 -> V3 crosswalk with non-comparable categories reported, not
  forced (`data/taxonomy/`).
- `buildarticle.data.c052`: System One contract adapter (no `context` field; taxonomy in question
  criteria), V3 Choice + Noul protocol with open-set states, V2-style flat ablation on the V3
  taxonomy, deterministic cohort/STAPLE/anchor sampling, budget-guarded idempotent executor with a
  separate ledger, local discovery clustering (candidate/proposed only), STAPLE subdomain retrieval
  index, and the single review bundle with an independent validator.
- CLI `c052-prepare`, `c052-run --approved-plan`, `c052-bundle`; tests under `tests/data/c052/`.
- C0, C0.5 and C0.5.1 artefacts, caches and labels are unchanged.
### Added (M1 - data engineering, taxonomy and supervision; PARTIAL)

- Gate A: read-only forensic inventory of `datasets/` with SHA-256 per file, duplicate
  classification and a canonical ingestion map (`data/manifests/`, `data/reports/source-audit.md`,
  `docs/data-sources.md`, ADR-0008/0009). The `es_en` train file is missing and is reported as
  such.
- SLAM 2018 ingestion (`buildarticle.data.slam`): streaming parser, `Y_exercise = max(token
  labels)`, bias audit by length band, relative `days` plus a clearly marked synthetic time
  anchor, chronological student histories, assembly into offline `StudentEvent`s, integrity
  validation (ADR-0010/0011, `docs/slam-processing.md`). Additive schema change: `clock_kind`,
  `relative_days`, `sequence_index`.
- Taxonomy v1 (33 subjects derived from UD features), rule-based annotator, Gate B pilot
  (300 items) with AI-assisted blind reviews. **Gate B verdict: NOT MET**; annotations are
  provisional (`annotation_status = provisional_gate_b_not_met`). ADR-0012/0013.
- Student-disjoint 70/20/10 split v1 (seed 20261119, stratified by track, salted-hash manifests),
  frozen; ADR-0014, `docs/splits.md`.
- STAPLE en_pt question bank prepared separately from SLAM (no join).
- CLI `uv run python -m buildarticle.data <subcommand>`; tests under `tests/data/` and
  `tests/schemas/test_relative_clock.py`; independent QA in `docs/qa-report-m1.md`.
- `configs/default.toml`: new `engineering_defaults.sources` group and data directories;
  `.gitignore` covers `/datasets/`, `data/interim/`, `data/processed/`.

### Not included in M1 (by design)

No model training, Transformer, Qwen inference, prequential harness, simulator, curriculum or UI.
Open: strict-cutoff versus `days` ties (SC-14), a fresh Gate B audit (v1.1), and the missing
`es_en` train file.

### Added (M0 - foundation)

- Project skeleton: `src/buildarticle` package (src layout) with docstring-only module
  placeholders for `data`, `evaluation`, `curriculum`, `platform` and `models/{classical,transformer,llm}`.
- Reproducible environment: `pyproject.toml`, `.python-version`, tracked `uv.lock`; pytest, ruff and strict mypy.
- Central configuration: `configs/default.toml` plus the frozen, validated
  `buildarticle.config` package (`load_config`, `ProjectConfig.config_hash`), grouped by status
  (`locked`, `engineering_defaults`, `tunable_hyperparameters`, `needs_empirical_validation`);
  `tests/test_config.py`. `locked` holds only decisions the spec closes (seed, split, label
  coding, `m_review`, one SGD step per lesson); defaults such as the evaluation horizon, metric
  settings, cold-start conventions and the demo lesson shape are `engineering_defaults`; the
  `Y_exercise` target and its length bands are `needs_empirical_validation`. `load_config()`
  reports an explicit error when the default file is not found outside a source checkout.
- Event/data contracts in `buildarticle.schemas` with tests (see `docs/schemas.md`).
- Documentation: README, `docs/development.md`, `docs/structure.md`, `docs/environment.md`,
  `docs/traceability.md`, `docs/assumptions.md`, `docs/spec-conflicts.md` and ADRs under `docs/adr/`.
- `scripts/record_environment.py` and the generated `docs/environment-snapshot.md`.
- Data policy: `data/README.md`, `data/manifest.md` (template; no data stored), `.gitignore`, `.gitattributes`.

### Not included in M0 (by design)

No SLAM/STAPLE download or processing, no model training (logistic regression, Q, SGD,
Transformer, Qwen), no evaluation metrics or pipeline, no UI, simulator, event store or
curriculum logic.
