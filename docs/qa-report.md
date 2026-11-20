# QA report: milestone M0

Independent review by Agent Q. Everything below was re-run or re-read by the reviewer; no
other agent's claim was taken on trust. All experiments ran on copies under the session
scratchpad. The only file written in the repository is this report.

Review date: 2026-11-20. Machine: Windows 10 (10.0.19045), uv 0.12.18, CPython 3.12.10 (uv
default), 3.11.16 and 3.13.14 also tried.

## 1. Verdict

**PASS WITH FINDINGS.** No blocker.

- Roadmap M0 Definition of Done: reproducible environment (met), one event contract with schema
  and tests (met), no GPU/UI dependence (met), no later-milestone implementation (met).
- "Explicit link between code, config and docs" is only partly met as delivered
  (finding MAJ-2: traceability is still a plan, not evidence).
- The config status taxonomy contradicts the spec's own provisional wording for several values
  (finding MAJ-1).
- 2 major, 12 minor, 7 nit findings. 88 mutation experiments: 69 caught, 19 survived
  (5 equivalent, 14 genuine test gaps, all in config validators except two schema cases).

## 2. Check table

| # | Check | Command (in a fresh copy without `.venv`/`.git`) | Result |
| --- | --- | --- | --- |
| 1a | Lock consistent | `uv lock --check` | exit 0, "Resolved 18 packages" |
| 1b | Frozen sync | `uv sync --frozen` | fresh `.venv`, 18 packages, pydantic 2.14.4, pytest 9.2.0, ruff 0.17.6, mypy 2.4.1 |
| 1c | Tests | `uv run pytest -q` | **311 passed** in 0.75 s (253 in `tests/schemas`, 58 in `tests/test_config.py`) |
| 1d | Lint | `uv run ruff check .` | All checks passed |
| 1e | Format | `uv run ruff format --check .` | 57 files already formatted |
| 1f | Types | `uv run mypy` | Success: no issues found in 37 source files |
| 1g | Python 3.11 | `UV_PYTHON=3.11 uv sync --frozen`, then pytest, ruff, mypy | 3.11.16: 311 passed, ruff clean, mypy clean |
| 1h | Non-uv route (README) | `python -m venv .venv`; `pip install --upgrade pip` (26.3); `pip install -e . --group dev`; `python -m pytest/ruff/mypy` | works on CPython 3.13.14: 311 passed, ruff clean, mypy clean; resolved the same versions as the lock today |
| 1i | Warnings as errors | `python -W error -m pytest -q` | 311 passed |
| 1j | Cwd independence | pytest from `tests/schemas` and from outside the repo | 253 passed / 311 passed |
| 1k | Hash determinism | `load_config().config_hash()` with `PYTHONHASHSEED` 0, 1, 12345, Python 3.11, 3.12, 3.13 | identical: `089644c35d318c85fab39628ee93abc07e774ea364329e8b5c8d98e1acb5c618` |
| 1l | Environment snapshot | `uv run python scripts/record_environment.py --check` in the real repo | exit 0. In the copy (no `.git`) it fails, and the only differing line is the Git branch row (see MIN-10) |
| 1m | Coverage (extra) | `uv run --with coverage coverage run --branch ...` | schemas 100% line and branch; config 96% (uncovered `schema.py` lines 41, 74, 76, 158, 257, 274, 416); total 98% |
| 2a | Scope grep of `src/` | search for torch/numpy/pandas/sklearn/requests/sqlite/http/asyncio imports, sigmoid, logistic, sgd, qwen, llama, gguf, download, log_loss, brier, bootstrap, subprocess, `open(` | no implementation hits. Only matches: config field names (`primary_metric: Literal["log_loss_micro"]`, `bootstrap_replicates`, `llm_qwen3_4b`), two docstrings, and `config_path.open("rb")` in the loader |
| 2b | Placeholder packages | read every `__init__.py` of data, evaluation, curriculum, platform, models, models/* | each is one docstring line, no code |
| 2c | Dependencies | `pyproject.toml`, `uv.lock` | one runtime dependency (`pydantic>=2.7,<3`); dev group pytest, ruff, mypy; 17 registry packages from `pypi.org/simple` plus the editable project; no index override |
| 2d | No data, secrets or binaries | file inventory; `git ls-files --others --exclude-standard` filtered for csv, parquet, json, bin, pt, gguf, zip, pkl, db, png, jpg, `.env` | none. `data/` holds `.gitkeep`, `README.md`, `manifest.md`; `reports/` only `.gitkeep` |
| 2e | Ignore rules | `git check-ignore -v` on `.venv`, `data/raw/x.csv`, `data/processed/y.parquet`, `data/external/z`, `reports/out.json`, `model.gguf`, `ckpt.pt`, `.env`, `.env.local`, `runs/1`, `secrets/k` | all ignored. Not ignored (as intended): `.env.example`, `data/README.md`, `data/manifest.md`, `reports/.gitkeep` |
| 2f | `git status --short --ignored` | real repo, before and after the review | everything is untracked (no commit yet); ignored entries are only caches, `.venv` and `__pycache__`; no stray files |
| 4 | Config against brief and spec | read `configs/default.toml` and `config/schema.py` against spec §4.1, §6, §8, §11.1-11.3, §12.3, §12.8.2, §13.2-13.3, §14.2 | every numeric value matches the brief and the spec text (no invented number; C has no default, as in the spec). Placement problems: MAJ-1, MIN-6 |
| 4b | Numbers duplicated in Python source | grep `20261119`, `2000`, `1e-6`, `0.7`, `0.95`, `8192`, `4096`, `64` in `src/` | none (only the unrelated SHA pattern `{64}`). `"main"` is defined once (`ids.py:56`) |
| 7 | Adversarial probes | `adversarial.py`, 82 probes (scratchpad) | 79 behaved as expected; 3 flagged findings (MIN-8, MIN-9) |
| 3 | Mutation experiments | `mutate2.py` on a separate copy | 88 mutations, 69 caught, 19 survived (section 4) |

## 3. Invariant, validator and test map

"Mutants" are the mutation ids from section 4 that remove the validator; N is the number of
tests that failed. "Would the test fail if the validator were wrong": yes unless stated.

| # | Invariant | Validator | Tests | Mutants and result |
| --- | --- | --- | --- | --- |
| 1 | `all_tags` non-empty, unique, ordered | `common.py:50-53,65-67` (`UniqueSubjects`) | `test_event.py:90-98`, `test_question_lesson.py:21-28` | M22: 5 fail |
| 2 | one `target_content`, in `all_tags` | `event.py:105-119`, `lesson.py:46-50` | `test_event.py:34-46`, `test_question_lesson.py:101-111` | M01: 2, M42: 1, M47: 1 |
| 3 | `offline_training_subject` separate, offline kind explicit | `event.py:105-142`, `AttributionKind` | `test_event.py:22-85` | M11, M12, M28, M29, M86: 1 each |
| 4 | y in {0,1}, pre-response has no invented fields | `common.py:44-47,57`, `event.py:144-148` | `test_ids_and_scalars.py:40-48`, `test_event.py:109-128` | M03: 1, M10: 2, M38: 1 |
| 5 | snapshot pre-response, no outcome, one model run, temporal rules | `snapshot.py:57-83,86-116` | `test_snapshot.py` | M04: 17, M05: 1, M20, M21, M44, M57: 1 each, M07, M26: 1 each, M27: 2. M25 survives but is equivalent (see 4) |
| 6 | keyed by (student, branch); Branch lineage | `event.py:168-174`, `history.py`, `branch.py:44-52` | `test_history.py`, `test_model_run_branch.py:83-127` | M13: 2, M16, M17, M18, M60: 1 each, M45: 2, M37: 1, M58: 1 |
| 7 | ModelRun holds no history; no shared state type | `model_run.py:49-70`, `extra="forbid"` | `test_model_run_branch.py:55-63` | M19: 1. The test guards field names only; `config_snapshot` is free-form JSON (MIN-9). M87 survives |
| 8 | H is not M | separate config groups; `Lesson` has no horizon | `test_config.py:235-260`, `test_question_lesson.py:149-154` | M09: 1, M49: 1 |
| 9 | Lesson: unique exercise ids, size is data, ordered times | `lesson.py:66-75` | `test_question_lesson.py:76-154` | M06, M30, M48: 1 each |
| 10 | Question contract | `question.py:86-108` | `test_question_lesson.py:14-70` | M62-M66, M31: caught. M61 survives (masked by the distractors rule) |
| 11 | aware timestamps, ID charset, frozen | `common.py:38-41,56`, `ids.py:19-26`, `ContractModel` | `test_ids_and_scalars.py`, `test_roundtrip.py:72-80` | M02: 12, M23: 9, M41: 11. ID kinds are distinct only for mypy (checked); no negative typing test |
| 12 | chronology and tie-break | `history.py:25-83` | `test_history.py:33-145` | M14: 2, M15: 1, M46: 6, M43: 2 |
| 13 | log metadata fields | `event.py:93-103` | `test_event.py:143-179` | all 20 spec §14.4 names present (`response_y` is `response`, `response_time` is `duration_seconds`; the mapping is not stated in `docs/schemas.md`, see MIN-2) |

## 4. Mutation table

Scratch copy, one mutation at a time, full suite (`pytest -q`, baseline 311 passed) after each,
file restored after each. "Failing" is the number of failing tests.

### 4a. Mutations requested in the review brief (all caught)

| Id | Mutation | Failing | Caught |
| --- | --- | --- | --- |
| M01 | drop `target_content in all_tags` check (event) | 2 | yes |
| M02 | allow naive datetimes (`AwareTimestamp` accepts `NaiveDatetime`) | 12 | yes |
| M03 | allow `duration_seconds` on an incomplete event | 1 | yes |
| M04 | `PredictionSnapshot` with `extra="ignore"` | 17 | yes |
| M05 | allow `history_cutoff == issued_at` | 1 | yes |
| M06 | drop unique `exercise_id` in `Lesson` | 1 | yes |
| M07 | drop student/branch check in `assert_no_future_information` | 1 | yes |
| M08 | config splits need not sum to 1 | 1 | yes |
| M09 | `Lesson` gains a `horizon` field (mix H into lesson) | 1 | yes |
| M10 | allow `True` as label (`isinstance` instead of exact `int`) | 2 | yes |

### 4b. Additional mutations

Caught (59): M11-M24, M26-M31, M33-M39, M41-M60, M62-M66, M68, M76, M77, M83, M84, M86, M88
(1 to 17 failing tests each; the full list with counts is in the scratchpad file
`mutation_out.txt` and `mutation_out2.txt`).

Survivors (19):

| Id | Mutation | Failing | Classification | Why it survives |
| --- | --- | --- | --- | --- |
| M25 | `event.timestamp >= issued_at` becomes `>` in `assert_no_future_information` | 0 | equivalent | the next check (`> history_cutoff`, cutoff strictly before `issued_at`) already rejects the same events |
| M32 | drop the explicit `minimum > maximum` check in `HOfPConfig` | 0 | equivalent | `base >= minimum` and `base + amplitude <= maximum` already imply it |
| M40 | `Sha256Hex` accepts uppercase | 0 | equivalent | the hash-equality validator rejects uppercase anyway |
| M75 | drop the `ModelIdentity` id pattern | 0 | equivalent | ids must equal fixed keys |
| M80 | `SplitConfig.train` upper bound `lt=2` | 0 | equivalent | the sum-to-1 rule with positive parts already rejects it |
| M61 | `word_bank_reorder` need not have `tokens` | 0 | genuine gap | the only test also sets `distractors`, so the other rule fires first |
| M87 | `compute_config_hash` allows NaN | 0 | genuine gap | the test uses a wrong hash, so it is rejected by mismatch, not by non-canonical JSON |
| M67 | `_require_increasing` allows equal values | 0 | genuine gap | no test with repeated bounds |
| M69 | token bands need not start at 1 | 0 | genuine gap | untested |
| M70 | `weights_frozen` may be false | 0 | genuine gap | untested |
| M71 | model families need not be distinct | 0 | genuine gap | untested |
| M72 | duplicate language tracks allowed | 0 | genuine gap | untested |
| M73 | empty language tracks allowed | 0 | genuine gap | untested |
| M74 | LLM history variant A may exceed B | 0 | genuine gap | untested |
| M78 | seed may be negative | 0 | genuine gap | untested |
| M79 | H(P) `base < minimum` allowed | 0 | genuine gap | only `minimum > maximum` and `amplitude` are tested |
| M81 | blank LLM string fields allowed | 0 | genuine gap | untested |
| M82 | blank `spec_ref` allowed | 0 | genuine gap | untested |
| M85 | `v_min_observations` may be 0 | 0 | genuine gap | untested |

Totals: 88 run, 69 caught, 19 survived (5 equivalent, 14 genuine). All schema-contract mutations
the brief asked for were caught; the genuine gaps are config secondary rules plus M61 and M87.

### 4c. Adversarial inputs (82 probes, `adversarial.py`)

Rejected as required: both attributions; snapshot extra keys `y`, `response_y`, `future_events`,
`outcome`, `history`, `label` (constructor and `model_validate`); naive datetime (object and ISO
string); labels 2, -1, `"1"`, `True`, `1.0`; duplicate tags; ids with leading/trailing space,
newline (regex `$` trap), tab, zero-width space, non-ASCII, `/`, `..`, full-width and Arabic-Indic
digits, 129 chars; branch with parent and no fork point; self-parent; lesson with duplicate
`exercise_id`; NaN, inf, -inf, 1.0000001, -1e-9 scores; two students in one chronology;
incomplete event with duration; cutoff equal to `issued_at`; custom tzinfo with `utcoffset()` of
None; snapshot without `model_run_id`; ModelRun with a wrong hash or a `history` field;
numeric epoch timestamp; boolean `session_index`.

Accepted as required: pre-response event with `response=None`; multi-tag event; root branch;
offline SLAM-style event (low confidence true and false); non-UTC offset; snapshot with no
history; 5 review + 3 introduction lesson.

Accepted although stricter reading is possible (see findings): offline event with `slot_type` or
`day_index`; runtime event without `lesson_id`; tags that differ only by case (`A`, `a`);
pre-response and completed records of one attempt in one stream are rejected as duplicates.

## 5. Findings, ranked

No blockers.

### Major

**MAJ-1. The `locked` group holds values the spec itself calls provisional.**
`configs/default.toml:36-41` (`exercise_target`, token bands), `43-50` (`m_intro`, `sessions`,
`lessons_per_session`), `59-68` (clip eps, bootstrap, CI, bands, min students), `70-77`
(cold-start conventions). The header defines `locked` as "scientific decisions fixed by the
spec". The spec says otherwise: §11 callout ("configuração provisória ... hipóteses e defaults ...
ajustar em treino/validação e congelar antes do teste final"), §11.2 ("alvo inicial", bias to be
tested), §11.3 bands ("propostas iniciais ... não limites de operação"), §8 ("calibrar no
desenvolvimento: cold start e defaults"), §14.2 and §14.7 (demo shape: "defaults a validar",
10 sessions is "exemplo de percurso"). The repository's own docs contradict the placement:
`docs/spec-conflicts.md` SC-06 says the Y rule and bands go "as a provisional default (needs
empirical validation)", and `docs/assumptions.md` A-22 says the demo shape is "defaults to
validate". ADR-0005 softens the label ("locked = closed by the spec, never validated"), but a
reader of the TOML or of a hash-keyed run record will read `locked` as fixed.
Fix: move the demo shape and the §11 numbers that the spec calls provisional into
`tunable_hyperparameters` or `needs_empirical_validation` (or add a fifth documented status such
as `decided_provisional`), keep in `locked` only the closed decisions (seed, split, label
polarity, subject granularity, H=1/H0=5 as protocol decisions, one SGD step per lesson, M_review=5),
and correct SC-06 or the config so the two agree. Changing group names changes the config hash,
so do it before any run records one.

**MAJ-2. Traceability is a plan, not a link.**
`docs/traceability.md`: all 42 rows (D1-D6, DoD1-4, I1-I13, C1-C15) say "pending verification",
and the artifact column lists globs (`src/buildarticle/schemas/*`, `tests/schemas/*`), not the
validator, test or config key. The roadmap Definition of Done asks for an "explicit link between
code, config and docs". Spot check of 24 rows against `spec.md`: every section number and
paraphrase checked is correct (D1, D2, D3, D4, D6, I1, I2, I3, I4, I5, I6, I7, I8, I11, I12, I13,
C3, C5, C6, C7, C8, C10, C12, C15), so this is a completeness problem, not an accuracy problem.
Fix: replace the glob column with concrete references and set the status with evidence. Section 3
above gives a ready mapping for I1-I13 (validator line, test, mutants); config rows C2-C14 can
point to the TOML table plus the `test_config.py` test names.

### Minor

**MIN-1. ADR-0007 status disagrees across files.** `docs/adr/README.md:19` and `docs/schemas.md:146`
say "Proposed"; `docs/adr/ADR-0007-...md:3` says "Accepted (M0)". Its body still hedges ("acceptable
if the implemented schema already uses it ... update this ADR rather than the code"). Fix: set one
status and delete the hedge now that `Lesson.is_diagnostic` exists.

**MIN-2. Stale or contradicted statements in the assumptions and conflicts files.**
`docs/assumptions.md:33` A-08 is OPEN ("if M0 does not model it") but `clock_kind` exists
(`event.py:90`); `:34` A-09 says "Store UTC" but the code keeps the given offset
(`common.py:5-8`, `docs/schemas.md` Timestamps row); `:28`, `:37` and A-14 say "confirm against
the code"; A-04 promises a name mapping in `docs/schemas.md` (spec `response_y`, `response_time`,
roadmap "outcome" against `response`, `duration_seconds`) that does not exist;
`docs/spec-conflicts.md:142` points to "the report to the lead", which will not exist after the
commit. Fix: resolve each statement against the code and add the field-name mapping to
`docs/schemas.md`.

**MIN-3. `docs/structure.md` milestone labels disagree with the rest.** Lines 9-14 and 49-51 say
classical and evaluation are M2, transformer and llm "later", curriculum and platform "platform
milestone"; the package docstrings say M3 (classical), M7 (curriculum, platform), and
`docs/traceability.md` section 4 says M3, M4, M5, M7. Fix: use the roadmap numbers.

**MIN-4. Fourteen config validators have no failing test** (M61, M67, M69-M74, M78, M79, M81, M82,
M85, M87 in section 4). Fix: one parametrised rejection case each in `tests/test_config.py`
(for M61 use a `word_bank_reorder` question with no tokens and no distractors; for M87 use a
NaN config with its real hash).

**MIN-5. A config test couples H and M numerically.** `tests/test_config.py:244` asserts
`evaluation_horizon.control == lesson_structure.m_review`. The spec insists H is not M, and the
test fails if a user legitimately changes `m_review`. Fix: delete that assertion (the key-set
disjointness check above it already guards the separation).

**MIN-6. SC-12 says "Jev" must not be hard-coded, but the schema does.**
`config/schema.py:424-426` types `fallback_classifier` as `Literal["Jev"]` and
`primary_pipeline` as `Literal["local_orchestration"]`, so trying another classifier needs a schema
change. Fix: `str` with the non-blank rule, keep the values in the TOML only.

**MIN-7. A pending record and its completion cannot sit in one stream.**
`history.py:73-77` rejects the pair (pre-response `p1`, completed `d1`, same lesson and exercise)
with `DuplicateEventError` (reproduced). `event.py:24` and `docs/schemas.md` say completion is a
new record and that consumers must filter on `is_observed`, but the two statements are not
reconciled and no test covers the pair. Fix: document that streams must be filtered before
validation, or make the idempotency check ignore incomplete records, and add a test either way.

**MIN-8. Contract looser than the stated rules in two places.**
(a) `lesson_id` is optional on runtime events (`event.py:75`) although §14.4 lists it as mandatory;
with `lesson_id=None` the idempotency check is skipped (`history.py:73`).
(b) Offline events may carry `slot_type`, `day_index`, `session_index`, `curriculum_version`
(`event.py:128-139` only blocks selection metadata), against A-06 ("no curriculum or lesson
structure unless it exists in the data").
Fix: require `lesson_id` when `source_actor` is human or synthetic; either forbid those fields on
offline events or soften A-06.

**MIN-9. `ModelRun` immutability has holes.** `model_run.py:56` is a `dict` inside a frozen model:
`run.config_snapshot["half_life_days"] = 999` succeeds and the stored hash no longer matches
(reproduced; revalidation then fails). `config_snapshot` and `notes` are free-form, so student
history could be hidden there; the test only checks field names. Documented as "treat as
read-only". Fix: store the canonical JSON string (or a read-only mapping) next to the hash.

**MIN-10. `record_environment.py --check` cannot be a stable check.** The snapshot embeds the git
commit and branch, CPU, RAM, GPU, uv and Python versions (`scripts/record_environment.py:62-65`
and the table builder). It is "none (no commits yet)" now, so the committed snapshot will be stale
the moment it is committed (HEAD changes), and on any other machine. `docs/development.md` and
`docs/environment.md` present `--check` as a currency check. Fix: drop the commit row (the lock
hash already pins the dependencies) and describe `--check` as same-machine only.

**MIN-11. `load_config()` default path only works from a source checkout.**
`config/loader.py:13-14`. The built wheel has 26 files and no `default.toml` (verified with
`uv build --wheel`), so a non-editable install fails unless a path is passed. The limitation is in
the loader docstring and `docs/development.md`, so it is documented, not hidden. Fix before M2 if
the harness will be installed elsewhere (package data or an `--config` argument).

**MIN-12. Static-only distinction of ID kinds has no regression test.** mypy rejects
`BranchId` where `StudentId` is expected (verified: two `arg-type` errors on a scratch file), and
`docs/schemas.md` says so, but no test guards it. Fix: a typed test file using
`# type: ignore[arg-type]` (strict mode reports an unused ignore if the distinction is lost).

### Nit

- N1. Redundant validators (equivalent mutants M25, M32, M40, M75, M80): `snapshot.py:103`,
  `config/schema.py:140`, `model_run.py:31`, `config/schema.py:256`, `config/schema.py:62`.
- N2. Duplicated code: canonical JSON parameters in `config/schema.py:465-471` and
  `schemas/model_run.py:36-38` (kept in sync by `test_config_hash_matches_model_run_hash_convention`,
  which does catch drift); model ids hard-coded in `ModelsConfig.identities()` (`schema.py:277-283`);
  `ModelFamily` against `Literal["classical","transformer","llm"]` (`schema.py:251`).
- N3. No `py.typed` marker: mypy on an external file reports `import-untyped`.
- N4. A package named `platform` invites stdlib shadowing if anyone runs a script from inside
  `src/buildarticle/`.
- N5. LLM history variant C is stored as `64` with a comment; "plus a deterministic summary" is not
  structural (`default.toml:178`).
- N6. `docs/development.md` says no 3.11 CI exists; the suite passes on 3.11.16, 3.12.10, 3.13.14
  (no CI, but evidence exists). README says mypy covers "src and tests"; the config also covers
  `scripts`.
- N7. ADR-0005 contains process language ("settled by the lead ... supersedes the illustrative
  table of the first draft") that will mean nothing later.

## 6. Domain correctness traps (section 7 of the brief)

| Trap | Result |
| --- | --- |
| (a) offline against runtime event | distinct kinds via exclusive fields plus `AttributionKind`; actor, provenance, low-confidence flag and selection metadata tied to the kind; 5 mutants caught |
| (b) snapshot holds no outcome and cannot pass for an event | no outcome-like field; 17 tests fail if `extra` is relaxed; no shared required fields with `StudentEvent` (no `target_content`, `response`) |
| (c) ModelRun holds no history | holds, with the free-form `config_snapshot` caveat (MIN-9) |
| (d) no shared "student state" type | none exists (`State` appears only in docstrings) |
| (e) snapshot tied to one model run | `model_run_id` is required; no model-id duplication in the snapshot |
| (f) lesson size not hard-coded | no 5 or 8 in `schemas/` (grep); `Lesson.size` derives from data; sizes 1, 3, 5, 8, 11 tested |
| (g) config hash against `ModelRun.config_hash` | sensible: both are SHA-256 of canonical JSON, one test asserts equality. Fragilities: two copies of the canonicalisation code (N2); the hash covers the whole config, so any unrelated model setting changes every run's hash (acceptable now, revisit if per-model hashes are wanted); the hash depends on pydantic's JSON rendering of the epoch (`2026-01-01T00:00:00Z`), so a pydantic upgrade that changes it would change every hash (stable today across 3.11, 3.12, 3.13 and PYTHONHASHSEED values) |

## 7. Docs spot checks

- `docs/spec-conflicts.md`, 10 conflicts verified in detail against `spec.md` (all real and
  accurately quoted) and 2 more checked for consistency: SC-01 (§12.1 does cite "12.3-12.5"; §12.8.2 reuses the §12.3 defaults), SC-02, SC-03,
  SC-04 (§6 `{1,3,10}`, §11.1 `{1,3,5,10}`, §11.3 `{3,5,10}`), SC-05, SC-06, SC-08, SC-09 (§6 "até t"
  against §10 item 4 "estritamente anterior"), SC-10, SC-12 (`Jev` appears at spec lines 54, 233,
  234, 297, 328), the §11.1 H(P) examples (6, 8, 10 check out; the "never lands on .5 for rational
  P" argument is valid). SC-07 and SC-11 are consistent with §14.4, §2, §8, §11.2. Not verifiable
  here: the roadmap-side claims in SC-04 and section 3 of that file (roadmap M2 horizons, M8 "30 days").
- `docs/schemas.md` matches the code for field names, validators and error classes (all models and
  functions in `schemas.__all__` are described); exceptions listed under MIN-1 and MIN-2.
- ADR-0002, 0003, 0004, 0007: consistent with the code except the status noise in MIN-1. ADR-0002
  and ADR-0003 say tests need failing cases for every rule; verified present.
- `docs/environment-snapshot.md`: plausible and reproducible (re-generated byte-identical except the
  git branch row in a copy without `.git`).
- `CHANGELOG.md`: accurate and does not over-claim ("Not included in M0" matches the code).
- README commands: every command was run as written and works. README, docs and config make no claim
  of validated values or results; wording such as "proposed, not measured" is consistent. English
  only (Portuguese appears only inside quoted spec terms).

## 8. Overengineering scan

Schemas and config are small and boring: no abstract classes, no plugin points, no persistence.
Mild extras beyond the brief: `group_by_history`, `sort_events`, `event_sort_key` exports, the
`InferenceMetadata` model and `assert_no_future_information` (a validator on snapshots, not a
snapshot builder, so inside the M0 boundary). No dead code found by coverage (the 7 uncovered
config lines are the untested validators of MIN-4). Public API is 48 names; acceptable.

## 9. Could not verify

- The Notion roadmap and spec pages themselves (only the exported `spec.md` and the brief's
  roadmap excerpt were available): roadmap-side claims in the docs (M2 horizon set, M8 "first 30
  days", the preservation matrix, traceability section 5 rows for §9 and §10) are unchecked.
- Linux and macOS, pip older than 25.1 (the `--group` fallback command was not run), CPython 3.14
  (installed but not used).
- That `uv sync` works offline: the sync downloaded nothing new for the lock, but the network was
  available.
- The Bash tool was broken, so everything used PowerShell; `.gitattributes` line-ending behaviour
  was not exercised (no commit yet).
- Correctness of SLAM facts assumed in A-07 (relative time in days); belongs to M1.

## 10. M1 readiness

Ready to start M1 (data engineering), with these preconditions:

1. Resolve MAJ-1 before any run records a config hash (renaming groups changes the hash).
2. Close MIN-8 (decide whether `lesson_id` is mandatory on runtime events and what offline events
   may carry) before M1 starts mapping SLAM records to `StudentEvent`; MIN-7 matters as soon as
   M1 or M2 write pending and completed records.
3. M1 needs from the contracts: a taxonomy order for the `offline_training_subject` tie-break
   (A-17), a synthetic anchor instant for relative SLAM times (A-07; the schema already requires
   aware timestamps), and an ID mapping for native SLAM and STAPLE ids that fits the charset
   (`[A-Za-z0-9][A-Za-z0-9._:\-]*`, 1-128 characters). If native ids do not fit, map them in M1
   instead of loosening the rule.
4. M2 will need a decision on where model inputs (`z_i`) are persisted (A-11), the H(P) rounding
   tie rule, and a `ModelRun` field for code version (git commit); `EnvironmentInfo` has no such
   field today.
5. Add `py.typed` and a packaged config (MIN-11, N3) if the harness will run from an installed
   package rather than the checkout.
6. Keep the tooling gate: `uv sync --frozen`, `uv run pytest`, `uv run ruff check .`,
   `uv run ruff format --check .`, `uv run mypy` (311 tests, 37 typed files, all clean today).

## 11. Re-verification after fixes

Second pass by Agent Q on a fresh copy of the repository (no `.venv`, no `.git`), after the
agents addressed sections 5 to 7. Everything below was re-run; nothing was taken from the fix
agents' reports. Sections 1 to 10 above are the original review and are left unchanged.

**Final verdict: PASS WITH FINDINGS (unchanged, so the section 1 verdict line was not edited).**
No blocker and no major finding remains. 0 majors, 5 minors (residual), 8 nits. Of the original
2 major, 12 minor and 7 nit findings: 2 of 2 major fixed, 10 of 12 minor fixed and 2 partly
closed (MIN-8, MIN-11), of the 7 nits 1 partly closed (N1) and 6 not fixed (N2-N7).

### 11.1 Gates (fresh copy, then pip route)

| Check | Command | Result |
| --- | --- | --- |
| Lock | `uv lock --check` | exit 0 |
| Frozen sync | `uv sync --frozen` | exit 0 |
| Tests | `uv run pytest -q` | **387 passed** (280 in `tests/schemas`, 107 in `tests/test_config.py`); was 311 |
| Lint | `uv run ruff check .` | All checks passed |
| Format | `uv run ruff format --check .` | 59 files already formatted (includes Markdown, so this report counts) |
| Types | `uv run mypy` | Success: no issues found in 38 source files |
| pip route | `python -m venv`; `pip install -e . --group dev`; pytest, ruff, mypy | 387 passed, ruff clean, mypy clean (CPython 3.13.14) |
| Python 3.11 | `UV_PYTHON=3.11 uv sync --frozen`, pytest, mypy | 3.11.16: 387 passed, mypy clean |
| Config hash | `load_config().config_hash()` on 3.11, 3.12, 3.13 (pip venv) | identical: `1d2d318e4b7078a1aac9f62e924c23c53e3892384ce10540b43578f9ae683685` (new value: the regrouping changed the hash, as predicted) |
| Snapshot check | `record_environment.py --check` in the real repo and in the `.git`-less copy | exit 0 in both (was failing in the copy) |
| Coverage | `coverage run --branch` | 99% total; schemas 100% line and branch; `config/schema.py` 99% (uncovered lines 149 and 247, both dead or redundant checks) |
| Real repo | `git status`, `uv.lock` hash via `--check` | untouched by this review; everything untracked as before |

### 11.2 Status of every earlier finding

| Id | Status | Evidence |
| --- | --- | --- |
| MAJ-1 | **fixed** | `configs/default.toml:29-52`: `locked` has only seed, split, labels (coding and granularity), `lesson_structure.m_review`, `online_update`. Demo shape is `engineering_defaults.demo_lesson_structure` (`:60-64`); horizons, metrics, cold start are `engineering_defaults` (`:67-90`); `Y_exercise` rule and bands are `needs_empirical_validation.exercise_target` (`:170-173`). Schema mirrors it (`config/schema.py:192-199, 276-285, 437-467`). Docs agree: ADR-0005 table, `docs/spec-conflicts.md:106-107` (SC-06), `docs/assumptions.md` A-19/A-20/A-22, `docs/development.md:40-65`, README:69-70, CHANGELOG:15-19. Guard test `tests/test_config.py:123-133`. I re-compared every value with the spec after the move: unchanged and correct |
| MAJ-2 | **fixed** (residual R-1) | `docs/traceability.md`: all 42 rows now say "Verified: ..." with files and tests; the I-rows name modules and test files. Detail in 11.5 |
| MIN-1 | fixed | ADR-0007 header, `docs/adr/README.md:19` and `docs/schemas.md:166` all say "Accepted (M0)" |
| MIN-2 | fixed | `docs/assumptions.md` A-03, A-08 (clock_kind), A-09 (no UTC conversion), A-12, A-14 rewritten and marked Resolved; A-04 mapping now exists in `docs/schemas.md:70-76`; the "report to the lead" sentence in SC-09 is gone |
| MIN-3 | fixed | `docs/structure.md:8-14, 46-52` now M1, M2, M3, M4, M5, M7, matching docstrings and traceability |
| MIN-4 | fixed | former survivors M61, M67, M69-M74, M78, M79, M81, M82, M85, M87 are now all killed (11.3) |
| MIN-5 | fixed | the `control == m_review` assertion is gone; `tests/test_config.py:173` only checks `control == 5` and the groups are tested for disjoint field names (`:283-285`) |
| MIN-6 | fixed | `config/schema.py:416-434`: `primary_pipeline` and `fallback_classifier` are non-blank `str`; mutations N11 and N12 are killed |
| MIN-7 | fixed | `schemas/history.py:62-88`: one pending then one observed record per key is accepted, anything else rejected; tests `test_history.py:107-155`; docs in `event.py:25-26` and the validator docstring; mutations N01-N05 killed |
| MIN-8 | (a) fixed, (b) partly | (a) `event.py:148-149` requires `lesson_id` on runtime events (N06 killed). (b) offline events now reject `slot_type` and `day_index` (`event.py:133-145`; N07, N08 killed) but still may carry `session_index`, `curriculum_version`, `clock_kind`; `docs/assumptions.md` A-06 states this explicitly, so it is now a documented choice. Residual R-4 |
| MIN-9 | fixed for `config_snapshot` | `model_run.py:38-61, 86`: deep-frozen (`MappingProxyType`, tuples), serialises back to plain dict; my reproduction now raises `TypeError: 'mappingproxy' object does not support item assignment`; mutations N09, N10 killed. `EnvironmentInfo.libraries` stays a plain dict (documented in the module docstring, not covered by the hash). `model_copy(update=...)` bypass is a pydantic property, not addressed |
| MIN-10 | fixed | `scripts/record_environment.py:199-205, 271-274`: `--check` ignores the two git rows; passes in a copy with no `.git`. CPU, RAM, GPU, uv and Python rows are still machine-specific (documented as "run it on the environment you document") |
| MIN-11 | partly | `config/loader.py:29-36` now raises a clear `FileNotFoundError` explaining the source-checkout limitation; the wheel still has no `configs/default.toml` (no `pyproject.toml` change). Residual R-2 |
| MIN-12 | fixed | `tests/schemas/test_id_kinds_static.py` uses `# type: ignore[arg-type]`; under strict mypy it fails if the distinction is lost (mypy passes now) |
| N1 | partly | M25 is now killed (`test_snapshot.py:170-173` matches the message of the `issued_at` rule); M32, M40, M75, M80 remain equivalent mutants (redundant validators). Residual R-5 |
| N2 | not fixed | canonicalisation still duplicated (`config/schema.py:493-` and `schemas/model_run.py:64-69`); still guarded by the equality test; model ids still hard-coded in `ModelsConfig.identities()` |
| N3 | not fixed | no `py.typed` |
| N4 | not fixed | package still named `platform` |
| N5 | not fixed | variant C is still `64` plus a comment (`default.toml:190`) |
| N6 | not fixed | `docs/development.md:117-118` still says no 3.11 evidence (3.11.16 passes: 387 tests); `README.md:60` still says "src and tests" while mypy also covers `scripts` |
| N7 | not fixed, now worse | `docs/adr/ADR-0005-...md:28` says "Agent R and the lead own the final placement"; process language in a permanent ADR |

### 11.3 Mutation re-run

Same driver on a fresh copy, with the new rules added. 105 mutation entries: 98 caught, 4
survived, 3 skipped. Baseline 387 passed; the tree was restored byte-identical after each run.

- **Former survivors (19):** 14 genuine gaps now killed (M61, M67, M69, M70, M71, M72, M73, M74,
  M78, M79, M81, M82, M85, M87; 1 to 12 failing tests each) plus M25 (equivalent before, now
  killed through a message-specific test). The remaining 4 survive and are equivalent mutants,
  as before: **M32** (H(P) `min > max` check, implied by the `base` checks), **M40** (uppercase
  hex, rejected by hash equality), **M75** (model id pattern, ids must equal fixed keys), **M80**
  (split upper bound, implied by the sum rule). These are the dead or redundant validators of
  residual R-5.
- **The 10 key mutations M01-M10:** all caught (2, 12, 1, 17, 1, 1, 1, 1, 1, 2 failing tests).
- **New rules (all caught):** pair rule N01 completion changes subject (1), N02 observed+observed
  allowed (2), N03 observed then pending allowed (1), N04 third record allowed (1), N05 pending
  twice (1); N06 runtime `lesson_id` not required (1); N07 offline may carry `slot_type` (1), N08
  `day_index` (1); N09 `config_snapshot` not frozen (1), N10 lists stay mutable (1); N11, N12
  blank classifier names allowed (3, 3); N13 demo slot property ignores `m_intro` (1); N14
  `exercise_target.status` free string (1); N15 `evaluation_horizon` back in `locked` (20, via
  TOML mismatch), N16 `m_intro` back in `locked` (20); N17 extra restriction on offline
  `curriculum_version` (1, a test documents that it is allowed).
- **Skipped (pattern no longer exists):** M37 and M86 (old duplicate-key and offline-metadata
  code, replaced by N01-N08), M52 (rule removed with `m_intro`). Their successors are covered
  above.
- **Locked key set:** `test_locked_group_contains_only_closed_decisions`
  (`tests/test_config.py:123-133`) asserts the exact key sets; N15 and N16 fail on it and on the
  TOML load.
- **Adversarial probes:** all 82 earlier probes now behave as the rules require (0 unexpected,
  was 3), including pending+completed accepted, runtime event without `lesson_id` rejected,
  offline with `slot_type` or `day_index` rejected.

### 11.4 Docs against the new config placement

Grep of README, CHANGELOG, `docs/*.md`, `docs/adr/*`, `data/*.md`, config, source and tests for
`locked.evaluation_*`, `locked.cold_start`, `locked.labels.token`, `slots_per_lesson`,
`Store UTC`, and every mention of `locked`/`engineering_defaults`/`needs_empirical_validation`:
no stale path or contradiction remains. The only hits for the old names are in sections 5 to 7
of this report, which describe the earlier state. `slots_per_lesson` is gone (replaced by
`ProjectConfig.demo_slots_per_lesson`, `config/schema.py:482-491`), and `lessons_total` now lives
on `DemoLessonStructureConfig`.

### 11.5 Traceability "Verified" spot check (16 rows)

| Row | Claim | Result |
| --- | --- | --- |
| D1 | `--check` exit 0, snapshot content | true (real repo and copy) |
| D2 | 10 packages, one-line placeholders | true (10 `__init__.py` of 1 line each in the 8 placeholder packages) |
| D3 | 280 schema tests | true (280) |
| D4 | 107 config tests, hash stable on 3.11-3.13 | true (107; identical hash on 3.11, 3.12, 3.13) |
| D5a | 387 tests pass | true |
| D5b | ruff and strict mypy clean, 38 files | true |
| D5c | README commands run, uv and pip | true |
| D5d | manifest is a template, licences "verify in M1" | true (read) |
| D5e | ADR-0001..0007 and CHANGELOG exist | true |
| D6 | fusion, S and N only as history | true (grep of `src/`: no fusion, S, N code) |
| I3 | offline restrictions in `event.py` | true (lines 133-147) |
| I7 | no history field, frozen config snapshot | true (`model_run.py`) |
| I11 | `test_id_kinds_static.py` exists | true, and tests what is claimed |
| I13 | spec-name mapping table in `docs/schemas.md` | true (lines 70-76) |
| DoD2 | "20+ mutations caught" | true (88 then, 98 now); wording "Agent D re-checks" is internal |
| C2-C14 | "`default.toml` + `test_config.py`; QA compared every value with spec" | true for the current TOML (I re-compared after the regrouping), but the 13 rows carry the identical sentence, so they do not say which test covers which value |

No false claim found. Residual R-1 below covers the generic C-row wording.

### 11.6 Scope audit

Unchanged and clean: `src/` has only `config/` and `schemas/` code; `data`, `evaluation`,
`curriculum`, `platform`, `models/*` are 1-line docstrings (8 files, 1 line each); no imports of
torch, numpy, pandas, sklearn, requests, sqlite, http, asyncio, llama or transformers; the only
dependency is pydantic (dev: pytest, ruff, mypy); no dataset, secret or binary file (inventory
and `git ls-files --others` filter); `.gitignore` rules unchanged and still effective. New code
(pair rule, deep freeze, offline checks) is validation only, not an event store.

### 11.7 Remaining defects, ranked

No blocker, no major.

Minor:
- **R-1** `docs/traceability.md` C2-C14 rows share one boilerplate evidence sentence and the
  artifact column is still headed "Planned repo artifact". Fix: name the test or TOML key per row.
- **R-2** `load_config()` default path only works from a source checkout; the wheel contains no
  config (`config/loader.py:13-14, 29-36`). Documented and now fails with a clear message; needs
  package data or a CLI/path argument before the harness runs outside the checkout.
- **R-3** `ADR-0005:28` contains "Agent R and the lead own the final placement ..." (N7, now
  explicit agent names in a permanent record). Fix: delete the sentence.
- **R-4** Offline events may still carry `session_index`, `curriculum_version`, `clock_kind`
  (`event.py:133-145`); documented in A-06, so this is a decision to confirm in M1, not a defect.
- **R-5** Four redundant validators stay (equivalent mutants M32, M40, M75, M80; uncovered
  `config/schema.py:149, 247`). Harmless; delete or leave.

Nit: N2 (duplicated canonicalisation, hard-coded model ids), N3 (no `py.typed`), N4 (package named
`platform`), N5 (variant C not structural), N6 (stale 3.11 note and "src and tests" in README),
`ModelRun.environment.libraries` is still a mutable dict (documented), `model_copy(update=...)`
bypasses validators (pydantic default), and `engineering_defaults` now also hosts protocol
parameters such as the evaluation horizons and metric settings (name is broader than its content,
ADR-0005 explains why).

### 11.8 Not verified in this pass

Same limits as section 9: Notion roadmap and spec pages, Linux and macOS, pip older than 25.1.
M1 readiness (section 10): preconditions 1 and 2 are now met; 3 to 5 are unchanged.