# Traceability: spec and roadmap to M0 artifacts

This file links the canonical research specification and the implementation roadmap to the
repository artifacts produced in milestone M0. It does not restate the spec. The spec stays
canonical: where a paraphrase here disagrees with the Notion text, the Notion text wins and this
file is wrong.

## Sources

| Source | Notion page ID | URL | Last edited (UTC) | Retrieved |
| --- | --- | --- | --- | --- |
| Canonical spec, "Build Article: Do We Really Need LLMs for Personalized Learning?" | `4135ccb5-0fb8-81bc-bef7-c3686567059e` | https://app.notion.com/p/4135ccb50fb881bcbef7c3686567059e | 2026-11-20T21:50:18Z | 2026-11-20 |
| Roadmap, "Implementation Milestones V1: Build Article" | `41e5ccb5-0fb8-817e-9eb1-e3ce631d4a0b` | https://app.notion.com/p/41e5ccb50fb8817e9eb1e3ce631d4a0b | 2026-11-20T21:50:08Z | 2026-11-20 |

The spec text is in Portuguese. Section references below use the spec numbering (`§N`, `§N.M`).
The roadmap M0 section names the source sections 1, 8-11, 14.4 and 14.6.

Precedence when passages disagree is recorded in `docs/spec-conflicts.md`. The spec was not
modified by this project.

Status column legend: `Verified` rows cite the artifact and the tests that exercise it. Verification
means the artifact exists and its automated checks pass (see `docs/qa-report.md`); it never means that a
scientific value was validated empirically. Evidence date: 2026-11-20.

## 1. M0 deliverables and definition of done

| ID | M0 requirement (roadmap) | Spec basis | Planned repo artifact | Status |
| --- | --- | --- | --- | --- |
| D1 | Inspect the real repo and environment (branch, Python, dependencies, lockfile, OS, hardware/runtime, licences, versions); do not promise code that does not exist | Roadmap M0; hardware reference is researcher-reported (§13.2) | `docs/environment.md`, generated `docs/environment-snapshot.md`, `scripts/record_environment.py` | Verified: `record_environment.py --check` exit 0; snapshot lists Python, OS, CPU/RAM/GPU as detected, lock hash, licences |
| D2 | Conceptual modules: data, schemas, evaluation, models/{classical,transformer,llm}, curriculum, platform, tests, reports (folders are suggestions) | Roadmap M0; §14.6 simplified architecture (layers, not code) | `src/buildarticle/*` packages, `tests/`, `reports/`, `docs/structure.md` | Verified: 10 packages under `src/buildarticle/`, placeholders are 1-line docstrings (QA 2b) |
| D3 | One contract for StudentEvent / Lesson / Question / PredictionSnapshot / ModelRun / Branch with student_id, subject, tags, target_content, timestamp, outcome, duration, dataset/provenance, versions, stable ids | §2 (bank and attempt contract), §4 step 4-5, §6 (snapshot), §11.2, §12.2 (event fields), §14.3 (content contract), §14.4 (mandatory log metadata) | `src/buildarticle/schemas/*`, `docs/schemas.md` | Verified: `schemas/{event,lesson,question,snapshot,model_run,branch,history,ids,common}.py`; 280 schema tests; QA invariant map |
| D4 | Central reproducible config (seed, split, models, thresholds, virtual time, M_review, M_intro, checkpoint/quantisation), defaults separated from validated hyperparameters | §11 (provisional protocol), §6, §8, §13.2, §14.2 | `src/buildarticle/config/*`, `configs/default.toml` | Verified: `config/{schema,loader}.py`, `configs/default.toml`; 107 config tests; hash stable across Python 3.11-3.13 (QA 1k) |
| D5a | Basic tests | Roadmap M0; §10 item 4 (temporal checks), §14.7 test list (later) | `tests/schemas/*`, `tests/test_config.py` | Verified: 387 tests pass (`uv run pytest -q`) |
| D5b | Lint and type checks | Roadmap M0 (no spec basis; engineering) | `pyproject.toml` tool sections, `docs/development.md`; ADR-0001 | Verified: `ruff check`, `ruff format --check`, `mypy` strict clean (38 files) |
| D5c | Technical README | Roadmap M0 | `README.md` | Verified: README commands run (uv route and pip route, QA 1h) |
| D5d | Data manifest | §2 (sources, limits), §14.3 (manifest of item origin) | `data/manifest.md` | Verified (template): `data/manifest.md` states no data stored; licences marked 'verify in M1' |
| D5e | ADR and changelog | Roadmap M0 ("register ADR/decision") | `docs/adr/*`, `CHANGELOG.md` | Verified: ADR-0001..0007, `CHANGELOG.md` |
| D6 | Keep old alternatives as history, not as pending tasks | §12.1, §12.4-12.7 marked historical; §7 "Escopo comparativo atualizado"; §6 S/N record | `docs/spec-conflicts.md`; no code for fusion, adapter, S or N | Verified: fusion/S/N documented as historical in `docs/spec-conflicts.md` (SC-01, SC-13); no code for them |
| DoD1 | Reproducible test environment | Roadmap M0 | `uv.lock`, `.python-version`, `docs/development.md` | Verified: `uv sync --frozen` from clean copy, `uv lock --check`, Python 3.11/3.12/3.13 (QA 1a-1h) |
| DoD2 | Event contract with schema and tests | Roadmap M0 | `src/buildarticle/schemas/*`, `tests/schemas/*` | Verified: contracts + 280 schema tests; 20+ mutations caught (QA sec. 4, Agent D re-checks) |
| DoD3 | Explicit link between code, config and docs | Roadmap M0 | this file, `docs/schemas.md`, `docs/structure.md` | Verified: this table with file-level evidence below; `docs/schemas.md`, `docs/structure.md` |
| DoD4 | No dependency on GPU or UI | Roadmap M0 | no GPU or UI imports in `src/` | Verified: only dependency is pydantic; no torch/GPU/UI imports (QA 2a, 2c) |

## 2. Domain invariants in the contracts

| ID | Invariant | Spec section(s) and short paraphrase | Planned repo artifact | Status |
| --- | --- | --- | --- | --- |
| I1 | `all_tags`: permanent subject tags of a question; at least one, no duplicates, order preserved | §2 (a question has a set of tags, no permanent primary content); §4 step 4 (tags A, B, C stay on the question) | `src/buildarticle/schemas/*`, `tests/schemas/*` | Verified: `schemas/common.py` `UniqueSubjects`; `tests/schemas/test_event.py`, `test_question_lesson.py` |
| I2 | `target_content`: exactly one subject per runtime attempt, member of `all_tags`; only that subject's history receives the result | §4 step 4 (closed decision); §8 closed decisions; §11.1 eligibility | `src/buildarticle/schemas/*`, `tests/schemas/*` | Verified: `schemas/event.py` attribution validator, `schemas/lesson.py`; `test_event.py`, `test_question_lesson.py` |
| I3 | `offline_training_subject`: offline annotation (highest-confidence tag, stable taxonomy tie-break, independent of Y and the future), low-confidence flag; distinct from `target_content`; never a reconstructed P decision | §2 (closed: do not rebuild P's historical choice); §11.2 (rule and "not a primary tag, not a cause"); §12.2; §12.8.1 row "Pre-treinamento" | `src/buildarticle/schemas/*`, ADR-0003, `tests/schemas/*` | Verified: `schemas/event.py` (`offline_training_subject`, `attribution_kind`, offline restrictions); `test_event.py` |
| I4 | Observed events differ from predictions; y in {0,1} (1 error, 0 correct); response time optional; incomplete (pre-response) events carry no response fields | §2 target ("1=erro, 0=acerto"); §4 step 5 (before and after the answer); §14.4 (immutable log of observed events) | `src/buildarticle/schemas/*`, ADR-0002, `tests/schemas/*` | Verified: `ErrorLabel` exact 0/1 (bool/float rejected); pending event carries no response fields; `test_ids_and_scalars.py`, `test_event.py` |
| I5 | PredictionSnapshot is immutable, made before the answer, tied to one model run, and cannot carry y, outcomes or future events | §6 (prequential cycle, immutable snapshot with student, subject, question, parameter version, timestamp, prior n); §14.4 (predictions never overwritten by another model); §14.6 (prediction contract) | `src/buildarticle/schemas/*`, `tests/schemas/*` | Verified: `schemas/snapshot.py` (extra=forbid, strict cutoff, no outcome fields, `assert_no_future_information`); `test_snapshot.py` |
| I6 | Histories keyed by (student_id, branch_id); Branch records parent, fork point, student, creation time; fork copies only observed events up to the chosen day | §14.4; §14.5 mode C ("Fork from this day"); §14.6 (idempotency by branch) | `src/buildarticle/schemas/*`, `tests/schemas/*` | Verified: `StudentEvent.history_key`, `history.group_by_history`, `branch.py`; `test_history.py`, `test_model_run_branch.py` |
| I7 | Model-specific state kept out of the factual history; no shared student-state type across models; ModelRun carries no student history | §14.4 "Dois tipos de estado NAO intercambiaveis"; §12.8.4 (context vs weights); §13.4 step 6 | `src/buildarticle/schemas/*`, ADR-0002 | Verified: `schemas/model_run.py` (no history field, frozen config snapshot); `test_model_run_branch.py` |
| I8 | Evaluation horizon H is not lesson size M; distinct named config fields, Lesson has no horizon | §4.1 "H nao e M"; §6; §8; §11.1; §14.7 precedence note | `src/buildarticle/config/*`, `configs/default.toml`, ADR-0004, `tests/test_config.py` | Verified: separate groups `locked.lesson_structure.m_review` / `engineering_defaults.evaluation_horizon`; `Lesson` has no horizon; `tests/test_config.py`, `test_question_lesson.py` |
| I9 | Lesson: student, branch, lesson id, day index, ordered attempts; exercise_id unique within a lesson; slot_type per attempt; lesson size is data | §4 step 3 and §4.1 (dedup per lesson); §14.2 (slot_type, day 1 exception); §14.6 | `src/buildarticle/schemas/*`, ADR-0007 | Verified: `schemas/lesson.py` (unique exercise_id, size = len(attempts), `is_diagnostic`); `test_question_lesson.py` |
| I10 | Question: stable id, tags, content representation, type, source, languages, difficulty (optional), taxonomy version, provenance, binary correctness by accepted alternatives | §2 (bank contract); §4 "Correcao V1"; §14.3 (content contract) | `src/buildarticle/schemas/*` | Verified: `schemas/question.py`; `test_question_lesson.py` |
| I11 | Timezone-aware timestamps; stable, validated, immutable IDs; ID kinds not interchangeable | Spec silent on format (engineering); §14.4 requires `timestamp`; §14.2 virtual vs real time | `src/buildarticle/schemas/*`, `docs/assumptions.md` | Verified: aware-only timestamps, ID regex, frozen models, distinct ID kinds (mypy); `test_ids_and_scalars.py`, `test_id_kinds_static.py` |
| I12 | Chronology validator for one (student, branch): non-decreasing with deterministic tie-break (time, session, exercise, stable id); pure function, not an event store | §11.2 (ordering rule); §2 pipeline step 2; §10 item 4 | `src/buildarticle/schemas/*`, `tests/schemas/*` | Verified: `schemas/history.py` `validate_event_chronology`; `test_history.py` |
| I13 | Event log metadata fields (student, branch, lesson, day, session, model id and version, curriculum and policy versions, exercise, tags, target, slot type, snapshot id, score when selected, response, time, actor, timestamp, optional seed) | §14.4 "Metadados obrigatorios nos logs"; §12.2 | `src/buildarticle/schemas/*`, `docs/schemas.md` | Verified: `StudentEvent` fields; spec-name mapping table in `docs/schemas.md`; `test_event.py` |

## 3. Config groups

All numeric values below are provisional unless the spec marks them closed. §11 opens with a
callout stating its values are hypotheses and engineering defaults, not results measured on SLAM.
Final status labels (locked, engineering default, tunable, needs validation) are decided in
ADR-0005 and `configs/default.toml`.

| ID | Config group | Spec section(s) and short paraphrase | Planned repo artifact | Status |
| --- | --- | --- | --- | --- |
| C1 | Config schema version and deterministic hash | Roadmap M0 (reproducible config); no spec basis | `src/buildarticle/config/*`, `tests/test_config.py` | Verified: `schema_version`, `config_hash()` deterministic; `tests/test_config.py` |
| C2 | Seed | §11.2 (seed 20261119) | `configs/default.toml` | Verified: `configs/default.toml` + `tests/test_config.py`; QA compared every value with spec (QA check 4) |
| C3 | Student split | §6 (70/20/10, disjoint students); §11.2 (stratified by language track en_es, es_en, fr_en) | `configs/default.toml`, `tests/test_config.py` (fractions sum to 1) | Verified: `configs/default.toml` + `tests/test_config.py`; QA compared every value with spec (QA check 4) |
| C4 | Target and labels | §2 and §11.2 (granularity subject; y=1 error; Y_exercise = max of token labels; length bands 1-3, 4-7, 8+ tokens) | `configs/default.toml` | Verified: `configs/default.toml` + `tests/test_config.py`; QA compared every value with spec (QA check 4) |
| C5 | Lesson and virtual time | §4 (M review 5); §8 and §14.2 (1 lesson per virtual day, 10 sessions x 5 lessons, 5 review + 3 introduction, demo only) | `configs/default.toml` | Verified: `configs/default.toml` + `tests/test_config.py`; QA compared every value with spec (QA check 4) |
| C6 | Evaluation horizon | §6 and §11.1 (primary H=1; control H0=5; secondary set; H(P) = 5 + round(5(2P-1)^2), min 5, max 10; H_budget rule) | `configs/default.toml` | Verified: `configs/default.toml` + `tests/test_config.py`; QA compared every value with spec (QA check 4) |
| C7 | Metrics and uncertainty | §11.3 (clip 1e-6; bootstrap 2000 by student; 95% CI; n bands 0, 1-4, 5-9, 10-19, 20-49, 50+; total bands 0-9, 10-49, 50+; 10 calibration quantiles; min 30 distinct students) | `configs/default.toml` | Verified: `configs/default.toml` + `tests/test_config.py`; QA compared every value with spec (QA check 4) |
| C8 | Classical P and Q provisional values | §3, §4.1 (beta 0.5, grid 0.25, 0.5, 1.0); §4.2 (one SGD step per lesson, L2 centred at w_base, intercept unregularised); §11.2 (m=5, h=7 days, grids); §11.3 (C grid, eta 0.01, lambda 0.1, grids) | `configs/default.toml` | Verified: `configs/default.toml` + `tests/test_config.py`; QA compared every value with spec (QA check 4) |
| C9 | Cold-start conventions | §11.2 (alpha prior from train only; E*=0 on first exposure; V=0 without pairs; T imputation fitted on train). The historical "R=0 without pairs" convention was removed with R by ADR-0023 | `configs/default.toml` (only the numeric parts) | Verified: `configs/default.toml` + `tests/test_config.py`; QA compared every value with spec (QA check 4); `r_before_comparable_pair` removed and rejected by the schema (C1 closure) |
| C10 | Active P feature vector | §3, §11.2 amended by the C1 closure: `X_P = [alpha, E*, V, T]`, R removed (0 / 1,291,189 training positions computable) | `configs/default.toml` `locked.p_features`, `src/buildarticle/data/c1/contract.py`, ADR-0023, `data/manifests/c1_contract_v1.json` | Verified: `tests/test_config.py`, `tests/test_c1_contract.py`, `scripts/c1_verify_closure.py` |
| C11 | P feature engineering and training dataset (C2) | §2 step 5–6, §11.2 (alpha with m=5 and train prior, E* with h=7, V with n<2 → 0, T imputation fitted on train), contract `c1-p-contract-v1`; residual decisions ADR-0024 (cold start included, LOSO prior for train rows, median T / mean V fills) | `src/buildarticle/data/c2/*`, `scripts/c2_*.py`, `data/manifests/c2_residual_decisions_v1.json`, `data/manifests/c2_dataset_manifest_v1.json`, `docs/c2_feature_engineering_ptbr.md` | Verified: `tests/test_c2_engine.py`, `tests/test_c2_pipeline.py`, `scripts/c2_independent_qa.py` (SQL re-derivation), two reproducible runs |
| C10 | Transformer KT provisional values | §12.3 and §12.8.2 (L=64, d_model=64, 2 layers, 4 heads, ff=128, dropout 0.1, AdamW, BCE); AI-assisted proposal (§12.8 callout, §12.8.4 last bullet) | `configs/default.toml` | Verified: `configs/default.toml` + `tests/test_config.py`; QA compared every value with spec (QA check 4) |
| C11 | LLM provisional values | §13.2 (Qwen3-4B, GGUF Q4_K_M as proposal, llama.cpp, context 8192 with 4096 fallback, thinking off, temperature 0, JSON output, frozen weights); §13.3 (variants 32, 64, 64+summary); checkpoint unpinned | `configs/default.toml` | Verified: `configs/default.toml` + `tests/test_config.py`; QA compared every value with spec (QA check 4) |
| C12 | Tag audit gates | §11.2 (pilot 100 exercises per track = 300, at least 20% = 60 reviewed, micro-F1 >= 0.90, exact match >= 0.80; proposed gates, not measured) | `configs/default.toml` | Verified: `configs/default.toml` + `tests/test_config.py`; QA compared every value with spec (QA check 4) |
| C13 | Model identifiers and versions | §14.4 (model_id, model_version in logs); roadmap M0 (versions) | `configs/default.toml` | Verified: `configs/default.toml` + `tests/test_config.py`; QA compared every value with spec (QA check 4) |
| C14 | Paths | Roadmap M0 (`reports`, data manifest); §2 (data sources) | `configs/default.toml`, `data/manifest.md` | Verified: `configs/default.toml` + `tests/test_config.py`; QA compared every value with spec (QA check 4) |
| C15 | Optional ablations (K-Means, HistGradientBoosting) | §5; §3 "HistGradientBoosting e baseline"; roadmap M3 ("not blocking") | not configured in M0 | Verified: deliberately not configured in M0 (optional ablations) |

## 4. Later-milestone dependencies that M0 only prepares

M0 must not implement any of the following. The right-hand column states what M0 leaves ready.

| Milestone | Roadmap focus | Spec sections consumed (roadmap "Fonte completa") | What M0 prepares | What M0 must NOT implement |
| --- | --- | --- | --- | --- |
| M1 Data engineering | SLAM and STAPLE inspection, Y_exercise, tags, offline_training_subject, 70/20/10 split | 2, 11.2, 14.3 | Question and event schemas, split and seed config, data manifest template, provenance fields | Any download or parsing of SLAM or STAPLE; classifier or Jev workflow; split code |
| M2 Prequential harness | Snapshots, adapters, naive baseline, metrics, H protocols | 6, 7, 10, 11.1-11.4 | PredictionSnapshot contract, chronology validator, horizon and metric config | Metric code, bootstrap, snapshot builder, adapter interfaces, baseline |
| M3 Classical ML | z features, logistic regression, one SGD step per lesson, Q | 3, 4, 4.1, 4.2, 5, 11.3 | Classical provisional config, ModelRun with family `classical`, `target_content` rule | Feature code, logistic regression, SGD, Q, K-Means, HistGradientBoosting |
| M4 Transformer-only KT | Causal encoder, per-subject prediction | 12.2, 12.3, 12.8 | Transformer provisional config, event fields (subject, outcome, duration, gap) | Any network or training code; P/Transformer fusion (§12.4-12.7 historical) |
| M5 LLM Qwen3-4B | Local inference, token budget, JSON output | 7, 13 | LLM provisional config (placeholders), ModelRun metadata for checkpoint and quantisation | Qwen download or runtime, prompt serialisation, JSON validation |
| M6 Comparative benchmark | Three pipelines on identical snapshots, CI, cost | 1, 2, 5-7, 11, 12.8, 13 | Same-snapshot contract (one snapshot per model run, never overwritten), config for metrics | Benchmark runner, tables, plots |
| M7 Platform and curriculum | Event store, virtual clock, branches, replay, UI, three modes | 4.1, 4.2, 8, 14 | Lesson, Branch (`fork_point`, `parent_branch_id`), `slot_type`, `source_actor`, demo config | Event store, replay engine, fork manager, curriculum planner, UI, simulator |
| M8 Article and reproducibility | Medium and GitHub write-up, limitations, AI attribution | 1, 6-9, 10, 11.4, 12.6, 13, 14 | Traceability, assumptions with provenance, spec-conflict record | Article text, figures |

## 5. Roadmap section to milestone preservation

The roadmap's preservation matrix states that no spec section was removed and maps each section
to the milestones that consume it. M0 follows the same mapping and adds nothing to it. The
rows that touch M0 are:

| Spec section | Milestones (roadmap matrix) | M0 handling |
| --- | --- | --- |
| 1 | M0, M6, M8 | Question, hypotheses and limits preserved in README framing; no claims of results |
| 8 | M0, M7, M8 | Separate UI from study; 5+3 demo slots only in demo config |
| 9 | M0, M8 | Sources listed in traceability header and README; no new bibliography |
| 10 | M0-M8 | Open items carried into `docs/spec-conflicts.md` section "Open items" |
| 11 | M1, M2, M3, M6 | Values copied into config as provisional only |
| 12, 12.1-12.7 | M0, M4, M8 | Preserved as history in `docs/spec-conflicts.md`; no code |
| 14 (14.4, 14.6 for M0) | M7, M8 | Contract fields and separation of event history and model state |

Sections 2-7, 12.8, 13 and the rest of 14 are consumed by M1-M8 and are only referenced from
M0 through the later-milestone table above.

## 5b. M1 deliverables (data engineering, taxonomy and supervision)

Evidence date: 2026-11-21. Status is **PARTIAL** for M1 as a whole: Gate B not met, `es_en` train
file missing. "Done" means the artifact exists and its automated checks pass; it never means the
annotations are validated.

| ID | M1 requirement (roadmap) | Spec basis | Repo artifact | Status |
| --- | --- | --- | --- | --- |
| M1-1 | Inspect and record the real structure of SLAM and STAPLE (students, attempts, timestamps, sessions, languages, missing data, licence) | §2 | `src/buildarticle/data/inventory.py`, `data/manifests/source-inventory.*`, `canonical-sources.json`, `data/reports/source-audit.md`, `docs/data-sources.md`, ADR-0008/0009, `tests/data/test_inventory*.py` | Done. 112 files inventoried; `es_en` train missing (MISSING_REQUIRED) |
| M1-2 | Consolidate events per exercise, order per student/time, `Y_exercise = max(token labels)`, bias audit by length 1-3 / 4-7 / 8+ | §2, §11.2 | `src/buildarticle/data/slam/*`, `data/reports/slam-processing.md`, `slam-label-bias.md`, `docs/slam-processing.md`, ADR-0010/0011, `tests/data/slam/*`, `tests/schemas/test_relative_clock.py` | Done. Timestamps are relative days with a synthetic anchor (A-07, A-13); SC-14 open for M2 |
| M1-3 | Content labelling with multi-tag, `offline_training_subject` independent of outcome, confidence and provenance, QA sample | §2, §11.2, §14.3 | `src/buildarticle/data/taxonomy/*`, `data/taxonomy/*`, `data/reports/taxonomy-*.md`, `docs/taxonomy.md`, ADR-0012/0013, `tests/data/taxonomy/*` | Partial. Taxonomy v1 and rule-based annotator exist; Gate B NOT MET, annotations provisional; reviewers are AI agents. Jev is an unavailable stub, no labels fabricated |
| M1-4 | Student split 70/20/10, seed 20261119, chronology preserved, no student in two sets | §6, §11.2 | `src/buildarticle/data/splits*.py`, `data/manifests/split-v1.*`, `data/reports/split-coverage.md`, `docs/splits.md`, ADR-0014, `tests/data/test_splits*.py` | Done. `splits-validate --events`: 17 checks, 0 errors, 6,448 students |
| M1-5 | SLAM and STAPLE separate; no student join; shift and unknown-ID risk recorded | §2 | `data/reports/taxonomy-staple-compat.md`, `data/processed/staple/en_pt` (ignored), `staple-prepare` | Done |
| M1-6 | Synthetic fixtures and tests (duplication, timestamps, tags, missing values, labels, future data, sample consistency) | §10 item 4, §14.7 | `tests/data/**` | Done |
| M1-DoD | Source and split manifests, versioned processed data without redistribution of raw data, taxonomy QA, integrity validation with coverage report | roadmap M1 | `data/manifest.md`, `data/manifests/*`, `data/reports/*`, `slam-validate --events` (382 checks, 0 failures), `docs/qa-report-m1.md` | Partial, see M1-3 |

## 6. Roadmap maintenance

The roadmap says each execution updates its milestone row with status, commit or artifact,
test evidence, blockers and new decisions, without overwriting the spec. For M0 the evidence is:
local git tag `m0-foundation` (no remote, nothing pushed), `docs/qa-report.md` (independent QA,
verdict PASS WITH FINDINGS, no blocker or major finding open) and the command results listed in
`README.md` / `docs/development.md`. Only the M0 row of the Notion roadmap is updated; M1-M8
remain `PLANEJADO`, and the spec page is not modified.
