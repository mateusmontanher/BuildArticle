# M1 independent QA report (Agent Q)

Date of review: 2026-11-21. Reviewer: Agent Q, which built none of M1. Scope: Milestone 1 (data
engineering, taxonomy, supervision) in the working tree on top of M0 commit `26cee4a`, nothing
committed. Method: every claim below was re-run or re-derived with throwaway scripts kept outside
the repository (own parser for SLAM, own hashing for `datasets/`, own re-implementation of the
split and of the Gate B metrics). Nothing was written inside `datasets/`, and the only file this
review wrote in the repository is this report.

## 1. Verdict

**PASS WITH FINDINGS** for the claim "M1 is PARTIAL: infrastructure complete, Gate B not met,
`es_en` train missing."

- The claim is accurate. The infrastructure is complete and every number I re-derived matched.
  Gate B is NOT MET and is described as such, as AI-assisted and provisional, in every document I
  read. `es_en` train is absent from `datasets/` and is flagged everywhere.
- There is no BLOCKER and no data-integrity defect. The only red quality gate is
  `ruff format --check` (MAJOR-1, trivial to fix).
- The findings are documentation drift, a test file holding two real pseudonymous user ids, and
  scientific caveats that are already disclosed but cannot be removed (AI reviewers, blindness
  unverifiable).

Findings by severity: BLOCKER 0, MAJOR 1, MINOR 7, NOTE 8.

## 2. Findings

### BLOCKER

None.

### MAJOR

**MAJOR-1. `uv run ruff format --check .` fails (gate is red).**
Command: `uv run ruff format --check .` returned exit code 1 with the output
`1 file would be reformatted, 154 files already formatted` (155 once this report exists; it is
clean). The file is `docs/splits.md`: ruff
formats the fenced Python block at lines 93-100. The diff it wants is: remove the aligned comment
spacing on line 98 and wrap the `filter_events(...)` call on line 99 over three lines (line length
100). The same block points to a path that does not exist (see MINOR-1), so fix both together.
Everything else is clean: `ruff check`, `mypy` and `uv lock --check`.

### MINOR

**MINOR-1. Stale statements in the split documentation.**
- `docs/splits.md:99` loads `data/processed/slam/events.jsonl.gz`. That file does not exist. The
  events are `data/processed/slam/events/{en_es,es_en,fr_en}.jsonl.gz`.
- `docs/splits.md:221-222` says "Still pending: the check on the final `StudentEvent` files
  (assembly waits for the taxonomy ...)". The assembly exists. I ran the check:
  `uv run python -m buildarticle.data splits-validate --events data/processed/slam/events/*.jsonl.gz`
  (the three files passed explicitly) gave `17 checks, 0 error(s), 0 warning(s) -> OK` and
  `events: 1619729 checked, 6448 students, 0 unknown, 0 wrong split, 0 students and 0 persons in several splits`.
  `data/manifest.md` and `docs/traceability.md` already say this was done, so the documents
  contradict each other.
- `docs/adr/ADR-0014-...md:69-71` ("Still open", "waits for the taxonomy-dependent assembly") has
  the same staleness.

**MINOR-2. Stale `.gitignore` instruction.**
`docs/taxonomy.md:388-390` says `.gitignore` ignores `data/taxonomy/` and that the lead must add
`!data/taxonomy/`. `.gitignore` now has `!data/taxonomy/` (checked with `git check-ignore`:
`data/taxonomy/*` is not ignored). Remove the sentence.

**MINOR-3. The run sidecar is described as tracked but is git-ignored.**
`docs/data-sources.md:32` lists `data/manifests/source-inventory.run.json` as "Tracked: yes".
`.gitignore:34` (`data/manifests/*.run.json`) ignores it, and `data/manifest.md:33` says it is
git-ignored. So the sidecar (git commit, `source_tree_unchanged`, hashes of outputs) will not be
in the repository. I did check that all five output hashes in the local sidecar equal the current
files.

**MINOR-4. Two real SLAM user ids in a tracked test file.**
`tests/data/slam/test_ids.py:26` and `:45` use `"XEinXf5+"` and `"+H9QWAV4"`. My scan found both
among the raw user ids of the real data. The hard rules say synthetic fixtures only (no real data
in git), and `docs/splits.md` section 4 says no raw user id appears in any tracked file. The
validator only scans manifests, so this slipped through. Replace them with invented ids that have
the same alphabet, for example one with a leading `+` and one with a trailing `+`. The scan of
all other tracked-candidate files (171 files, exercise ids, session ids and user ids) found no
other raw id.

**MINOR-5. The inventory manifests carry an old config hash, so the "byte-identical rerun" claim no longer holds as written.**
`source-inventory.json`, `canonical-sources.json` and `source-profile.json` all record
`"config_hash": "6c627968..."`. The current `load_config().config_hash()` is `4af1afe3...`, which
matches `split-v1.json` and `data/manifest.md`. `docs/data-sources.md:35-38` says a rerun on an
unchanged source is byte-identical. With the edited config, a rerun would change the
`config_hash` line in those three files. I did not rerun it, because that would overwrite tracked
evidence. Either add a one-line note ("byte-identical for the same config hash") or regenerate the
inventory before committing. `docs/splits.md:200-201` already states the discrepancy for the
split.

**MINOR-6. Several numeric constants live in code, not in the central config.**
The M0 convention is "config is the single source of numbers". `TIME_LARGE_SECONDS = 600`
(`slam/policy.py:23`) and `ITEM_LEVEL_MIN_EXERCISES = 10` (`slam/pipeline.py:69`) are disclosed in
`docs/slam-processing.md` section 10 as open. Not disclosed as pipeline constants outside the
config: the taxonomy thresholds (support 0.70, at least 20 items per track, 100 pooled, Jaccard
0.90), the pilot quotas 15/20/25/40, `MIN_SUPPORT = 10` and 2,000 bootstrap resamples
(`taxonomy/metrics.py:18,21`). They are recorded in `taxonomy-v1.json` and the reports, so they
are traceable, but they are not in `configs/default.toml`. The gate values (0.90 and 0.80) do
come from the config.

**MINOR-7. Small numeric slip in the taxonomy document.**
`docs/taxonomy.md:226` gives 14.3% for the `agreement.gender_noun_phrase` share of the offline
subject in `es_en`. The report `data/reports/taxonomy-annotation.md:124` says 14.25%, and
1,951 / 13,694 is 14.247%, so the correct one-decimal figure is 14.2% (double rounding).

### NOTE

**NOTE-1. Wording of "58 exercises" (identical signature).**
`docs/data-sources.md:158-162` says "only 58 exercises have an identical record signature" for
`en_es` train. My recount gives 57 signature groups containing 115 exercises, that is 58 repeats
beyond the first occurrence. The count is right if it means "repeats". It is kept, not removed,
as the policy says. Consider saying "58 repeated records (115 exercises in 57 groups)".

**NOTE-2. `es_en` events do not mark themselves as history-incomplete.**
`history_complete = false` is in the student index, the split CSV, the manifests and the reports.
The `StudentEvent` has no such field, and `provenance.record_ref` does not carry it. A consumer
reading only events can tell the track only from the id prefix `slam.es_en.`. Not a defect (the
M0 contract is frozen), but M2 must join the split CSV or the assembly manifest.

**NOTE-3. Taxonomy design used item content from all students and partitions.**
The subject selection (support protocol) and the frozen rank (ascending pooled support) were
computed over all distinct sentences of the three tracks, including sentences practised only by
students later assigned to validation or test. No outcome, user, time or partition was read
(`ItemContent` has no such field; verified by code inspection and by the annotation table having
exactly the contract keys). Risk is very low (99.8% of exercises belong to a sentence practised
by more than one user). It could still be stated in `docs/taxonomy.md` section 5.2, because the
spec asks for independence from the outcome AND the future.

**NOTE-4. The immutable-source write guard exists in three of four writers.**
`inventory.py:1723`, `slam/fileio.py:94` and `splits.py:764` refuse to write inside the source
folder. The taxonomy writers (`taxonomy/tables.py`, `taxonomy/commands.py`) have no such guard, so
a user who passes `--out datasets/...` would write there. All defaults point to `data/`, and the
source tree digest is unchanged, so this is defence in depth only.

**NOTE-5. STAPLE compatibility uses a SLAM-derived English word list.**
`taxonomy-staple-compat.md` builds a lexicon of 2,093 English forms from SLAM `en_es` tokens
(content only: word to dominant UD bundle) to tag STAPLE prompts. This is disclosed in the
report. It is not a student or exercise join, and the bank itself is untagged (checked: 5,000
rows, `all_tags` empty, no `slam.` id in the bank). Still, a future reader should not call
STAPLE fully independent of SLAM content.

**NOTE-6. External claims not verifiable locally.**
The statement that the official SLAM download needs a form (SC-16) and that `time` is in seconds
(ADR-0010) rest on outside knowledge. Both are labelled unverifiable or external in the text; I
could not confirm them either (the dataset `README.md` has no `time` or `days` definition).
Timing and peak-memory figures in the documents (151-154 s, 815-870 MB, 87 s, 157 MB, 100 s,
406 MB) were not re-measured; `slam-validate --events` took 127.6 s here.

**NOTE-7. Line-ending warnings.**
`git diff` warns that CRLF in `docs/adr/README.md`, `docs/assumptions.md`,
`docs/spec-conflicts.md` and `docs/traceability.md` will be replaced by LF. Harmless with the
current autocrlf behaviour, but the commit will normalise them.

**NOTE-8. Lead-owned files (pending at the start of my review, re-checked at the end).**
Between my first and last look, `README.md`, `CHANGELOG.md`, `data/manifest.md` and
`docs/traceability.md` were updated. I re-read them. They agree with the evidence: PARTIAL, Gate B
NOT MET, AI-assisted not human, es_en train missing, SLAM and STAPLE separate, STAPLE licence
unknown, no M2-M8 content. `data/manifest.md` names the split step "Gate C", which does not appear
in the roadmap text I was given; harmless but unexplained. The `CHANGELOG` points to this report.

## 3. Checks performed

| # | Check | Method / command | Result |
| --- | --- | --- | --- |
| 1a | Lockfile | `uv lock --check` | exit 0 (`Resolved 18 packages`) |
| 1b | Tests | `uv run pytest -q` | **872 passed** in 22.7 s. Split: 393 outside `tests/data` and `test_relative_clock.py` (includes M0 regression, unchanged M0 test files; only `tests/test_config.py` was extended, +31 lines, no deletions), 458 in `tests/data`, 21 in `tests/schemas/test_relative_clock.py` |
| 1c | Lint | `uv run ruff check .` | All checks passed |
| 1d | Format | `uv run ruff format --check .` | **FAIL**: 1 file would be reformatted (`docs/splits.md`), 154 clean. See MAJOR-1 |
| 1e | Types | `uv run mypy` | Success: no issues found in 111 source files |
| 2a | Source tree digest | own script, same definition as `compute_tree_digest` (path, size, sha256 rows plus directory rows) | `e5eb42cca4189733c9120c5dd0f46d929e2eab19a024bf5ef288be33ea091225` = inventory value (begins e5eb42cc, ends 1225) |
| 2b | Per-file sha256 and size | own script over all files | 112 of 112 files equal the inventory, 24 directories, 1,251,787,185 bytes, 0 mismatches, 0 missing |
| 2c | Modification time | newest mtime in `datasets/` | 2020-05-22 (nothing modified in this project's time frame); sidecar says tree unchanged after the run |
| 2d | Sidecar output hashes | `Get-FileHash` of the five outputs vs `source-inventory.run.json` | all 5 equal |
| 3a | Canonical map | read `canonical-sources.json` | 17 INGEST (14 SLAM files + 3 STAPLE en_pt gold), 20 EXCLUDE_DUPLICATE, 28 EXCLUDE_JUNK, 47 NOT_NEEDED, 1 MISSING_REQUIRED (`es_en` train) |
| 3b | Duplicate pairs | recomputed sha256 and compared bytes for all 20 pairs | 20 of 20 byte-identical to their canonical copy in `staple-2020/` (train gold and train preds of `-train`, preds of the two blind folders); 0 other duplicate groups; 4 `README.txt` differ; excluded bytes sum to 160,993,514 |
| 3c | Repeated interactions kept | raw exercises vs processed | 1,655,671 raw exercises = 1,655,671 table rows, no exercise dropped as a duplicate. Events plus unannotated equal the raw count in every track; identical-signature repeats are kept and flagged |
| 4a | SLAM re-derivation (own parser, whole files, superset of the 200-sample request) | all 8 instance files plus 6 keys | 1,655,671 of 1,655,671 exercises: partition, `Y = max(labels)`, labels string, token count, days, time, `duration_seconds`, format, session type, client, countries, student mapping (injective), source file and line offset all match. 0 mismatches. The script also drew a random sample (806 exercises) but the comparison covered all of them, so the sample adds nothing |
| 4b | Counts vs Gate A | per track and partition | en_es 824,012 / 115,770 / 114,586; es_en 96,003 / 93,145; fr_en 326,792 / 43,610 / 41,753; users 2,593 / 2,642 / 1,213; equal to docs |
| 4c | Bias audit | recomputed Y rate by band | en_es train 21.31 / 37.39 / 66.81; fr_en train 23.77 / 44.14 / 75.58; es_en dev 27.00 / 45.19 / 74.73; expected under independence 27.0 / 44.4 / 69.9, 31.0 / 53.6 / 78.5, 32.3 / 52.4 / 76.5; pooled token error rate by band 11.1 / 13.6 / 27.5; mean fraction 11.1 / 13.4 / 26.8; two-or-more-errors 4.3 / 13.2 / 48.3; first token 7.8 / 8.6; clustering at 3 tokens 24.5 vs 13.1. All equal `slam-label-bias.md` and `docs/slam-processing.md` |
| 4d | `time` handling | raw scan | null 49,160; negative 20 (min -3,203); zero 533; above 600 s 2,936; non-null 1,606,511; `days` max 29.85. Equal docs. Table `duration_seconds` is `None` for null and negative, raw seconds otherwise (0 stays 0.0). No value replaced by zero |
| 4e | Ties and order | raw scan plus event check | en_es train: 583,025 of 824,012 (70.75%) equal-days repeats; all partitions 751,935 per docs (my within-file count of 751,809 differs by exactly the 126 partition-boundary ties the docs count); per student `days` never decreases |
| 5a | Event integrity (own code) | 1,619,729 events | `response == Y` for all; event ids unique; events and `unannotated` disjoint and union equal the raw exercises; per student `sequence_index` strictly increasing and timestamp non-decreasing; `timestamp = 1970-01-01 + days` within 1 ms; `relative_days` equals raw `days`; `target_content` absent; `offline_training_subject` in `all_tags` |
| 5b | Project validator | `uv run python -m buildarticle.data slam-validate --events --quiet` | 382 passed, 0 failed; events digest `582bd575...8207` equals the docs |
| 5c | Split reproduction | own code from raw user ids: sha256 user key, group key, order by seed hash, Hamilton quotas | 0 of 6,448 rows disagree with `split-v1.csv`; 6,446 groups; 2 spanning persons; quotas en_es 1815/519/259, es_en 1850/528/264, fr_en 848/242/121 primary |
| 5d | Split validity | `splits-validate --events` | 17 checks OK, events 1,619,729, 6,448 students, 0 in several splits. Official partitions follow the student (official test events appear in all three splits: 24,595 / 49,984 / 174,905) |
| 5e | Outcome rates per split | recomputed from exercise table and CSV | en_es 0.289 / 0.287 / 0.286; es_en 0.333 / 0.344 / 0.336; fr_en 0.316 / 0.309 / 0.300; equal docs |
| 5f | Raw ids in tracked files | regex scan for 8-char user ids, 8-char session ids, 10-char exercise ids over 171 files; grep for local user path | manifests, reports, taxonomy, docs: none. Only `tests/data/slam/test_ids.py` (MINOR-4). No local path leaks |
| 5g | `offline_training_subject` | recomputed from annotation table | 0 of 42,589 rows differ from "highest confidence, ties by frozen rank"; none for `unclassifiable`; table keys equal the contract (no outcome, user, time, partition field); taxonomy code never reads labels |
| 6a | Pilot design | `pilot-sample-v1.json` | 300 items, 100 per track, pools 15/20/25/40 per track, reviewer B subset 120 (40%); A covers 300 (spec asks at least 20% = 60) |
| 6b | Packets blind | key and text scan of `packet-A.json` | keys only `item_key, track, language, format, prompt_text, tokens`; no confidence, pool, weight, annotator or outcome; packet order is not grouped by pool or track. Hits for "pool" and "support" are English words in sentences |
| 6c | Gate B metrics (own code) | `review-A/B.jsonl` against `annotations.jsonl.gz` | vs A micro-F1 **0.8698**, exact **0.4267**; vs B 0.8628 / 0.425; consensus (105 items) 0.8653 / 0.4476; weighted vs A 0.9163 / 0.5793; A vs B 0.979 / 0.875; per track 0.910/0.570, 0.847/0.350, 0.851/0.360; 13 of 33 subjects non-estimable; classifier unclassifiable 43, A tagged 34 and declared 9; per-subject rows spot-checked (adj.use, discourse.interjection, det.article, adv.modifier, verb.present_simple). All equal `taxonomy-gate-b.md`. Bootstrap CIs not recomputed |
| 6d | Verdict | gates 0.90 / 0.80 | NOT MET is correct. Raw micro-F1 CI [0.849, 0.889] excludes 0.90. Exact match fails even on the population-weighted estimate (0.579). Excluding the over-sampled flagged pool, "status tagged" still scores 0.891 / 0.467. The weighted micro-F1 CI [0.888, 0.940] straddles 0.90, and the report says so |
| 6e | Honesty of wording | grep for human/validated/ground truth across README, CHANGELOG, docs, data | every hit denies human review or validation; ADR-0013, `taxonomy.md`, reports, manifests (`annotation_status = provisional_gate_b_not_met`), packets and reviewer instructions agree. `data/taxonomy/taxonomy-v1.json` says no validation is claimed |
| 6f | Jev | grep code and docs | `JevFallbackAdapter` is a stub (`availability()` False, `annotate` raises); config holds only the string "Jev"; no label attributed to Jev; SC-12 records it as undefined |
| 7a | STAPLE counts | own parse of the three en_pt gold files | 4,000 / 500 / 500 prompts; 526,466 / 60,294 / 67,865 alternatives; md5 id equals text in all; weights sum to 1 in all; bank has 5,000 rows, untagged; no `slam.` id |
| 7b | SLAM / STAPLE separation | grep of `staple*.py` and bank | no student, exercise instance, label or time read; bank has no SLAM key. Licences: SLAM CC BY-NC 4.0 stated; STAPLE "unknown from local files" stated in docs, manifest and report |
| 8a | Ignore rules | `git check-ignore -v` | `datasets/` ignored (`.gitignore:35`), `data/processed/` and `data/interim/` ignored (`:26`), `*.run.json` ignored (`:34`); `data/manifest.md`, `data/manifests/`, `data/reports/`, `data/taxonomy/`, docs, src, tests, configs are not ignored |
| 8b | Size of what would be committed | `git ls-files --others --exclude-standard` | 108 untracked non-ignored files, 2,796,743 bytes in total; largest `split-v1.csv` 567,377 B, `packet-A.json` 303,364 B, `source-inventory.json` 208,409 B; nothing above 1 MB, no `.gz`, no dataset file, no tracked file above 1 MB |
| 8c | Third-party content in git | read `data/taxonomy/NOTICE.md` | packets and pilot sample hold about 300 SLAM sentences with attribution notice (CC BY-NC 4.0); `docs/taxonomy.md` decision 5 leaves it to the lead |
| 9 | Scope | grep src and tests for torch, transformers, Qwen use, sklearn, prequential, simulator, UI, network libraries; `git diff pyproject.toml uv.lock` | none; only M0 placeholder docstrings; no dependency change; no network code |
| 10 | Documentation vs evidence | 40+ numeric claims | all matched except MINOR-7 and the wording in NOTE-1. Examples: 112 files / 24 directories / 1,251,787,185 B; 28 AppleDouble files of 176-384 B totalling 5,880 B; 160,993,514 B duplicate; 42,589 annotation rows (16,904 / 13,694 / 11,991 items); 299 unclassifiable items (65 / 117 / 117); events 1,036,979 + 185,976 + 396,774 = 1,619,729; routed share 1.65 / 1.68 / 3.73%; one-token share 13,559 of 55,107 = 24.6%; routed Y rates 25.2 vs 28.9, 27.0 vs 33.7, 13.5 vs 32.0; student partition patterns (2,592 + 1 in en_es, 1,201 of 1,213 in fr_en, 2,639 / 1 / 2 in es_en); first-day medians 0.015 / 9.407 / 0.005 (p05 1.212, p95 21.216 for es_en); 7,841 distinct sentences in en_es train; multi-tag 92.1 / 93.3 / 96.0%, mean tags 4.00 / 3.55 / 3.94; low-confidence 0.04 / 0.03 / 0.09%; split counts 4,515 / 1,289 / 644 |

## 4. Residual risks

1. **The Gate B reference is not independent evidence of correctness.** Reviewers are AI agents,
   transcripts are unavailable, and blindness cannot be machine-audited. The reviewer criteria
   were written by the same agent that wrote the rules (the instruction table is the rule
   catalogue's "human criterion"), so shared definitions can inflate agreement and shared parser
   noise is not detectable. What I can say: reviewer A disagrees sharply with the classifier where
   the classifier is uncertain (flagged pool micro-F1 0.07), and exact agreement overall is only
   0.427, so copying classifier output is unlikely. This is descriptive and proves nothing about
   isolation.
2. **NOT MET is a lower bound on trouble, not a measure of annotation quality.** Thirteen of 33
   subjects cannot be estimated with 300 items. A v1.1 needs a new sample, frozen rules and
   retained transcripts, as ADR-0013 says.
3. **Dropping unclassifiable items is not outcome-neutral.** The routed exercises have a
   different `Y` rate (fr_en 13.5% versus 32.0% in events) and are concentrated in one-token
   items. `fr_en` histories have visible holes (6.03% of prior history missing on average).
   Disclosed; M2 must handle it.
4. **`es_en` is incomplete (no train).** All 2,642 students start mid-course (median first day
   9.4). Any alpha, E* or history-length statistic on `es_en` is biased. v1 of the split is bound
   to this input; v2 is needed if the file arrives (documented).
5. **SC-14 is open.** About 71% of SLAM exercises tie on timestamp with the previous one. The
   strict "history earlier than issue time" rule from M0 would hide same-session history. Source
   order (`sequence_index`) is a valid causal order, but the cutoff rule is a decision for M2
   before any snapshot is built.
6. **Synthetic time.** Timestamps are 1970 plus relative days. Cross-student ordering by
   `timestamp` is meaningless (documented). Official partitions are temporal slices of the same
   students, so the project's split is not comparable to published SLAM results (documented).
7. **Label drift.** `Y` rates rise from the official train slice to dev and test slices
   (en_es 27.8 / 32.2 / 33.4%). A prior fitted on early data will underestimate later error
   (SC-17).
8. **Length bias is mostly mechanical.** The observed gradient with `Y = max(token labels)` is of
   the size produced by the max operator alone. The audit does not separate length from
   sentence difficulty or learner level (it says so). The target was not changed, as required.
9. **Licensing.** SLAM is CC BY-NC 4.0 and the STAPLE licence is unknown. The tracked packets and
   pilot sample contain about 300 SLAM sentences; the lead should confirm that is acceptable for
   the intended publication.
10. **Not re-verified here:** the bootstrap CIs, the timing and memory figures, and the external
    claims about the official download form and the unit of `time`.

## Lead resolution of findings (2026-11-21, after this review)

- MAJOR-1, MINOR-1: fixed (docs/splits.md code block formatted and pointed at
  data/processed/slam/events/<track>.jsonl.gz; the "pending" event check is recorded as done in
  docs/splits.md and ADR-0014). uff format --check . is clean (156 files).
- MINOR-2: fixed (docs/taxonomy.md no longer asks for !data/taxonomy/). MINOR-3: fixed
  (docs/data-sources.md marks the run sidecar as git-ignored). MINOR-7: fixed (14.2%).
- MINOR-4: fixed (the two real user ids in 	ests/data/slam/test_ids.py were replaced by synthetic
  strings with the same character classes; the test still covers the + / leading + cases).
- MINOR-5: documented in docs/data-sources.md (the Gate A manifests keep the config hash of the
  Gate A run; the inventory was not rerun to keep that evidence unchanged).
- MINOR-6: accepted and disclosed; moving those constants into the config is a candidate for the
  start of M2 and does not affect any M1 number.