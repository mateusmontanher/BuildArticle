# SLAM processing: parser, longitudinal tables, assembly and label-bias audit (M1, Agent P)

Everything here was produced by `uv run python -m buildarticle.data slam-*` on the real files in
`datasets/` and read back from the outputs; numbers come from `data/reports/slam-processing.md` and
`data/reports/slam-label-bias.md` (generated, byte-reproducible). Decisions: ADR-0010 (time) and
ADR-0011 (ordering, identity, ids). Source inventory and the canonical map are Gate A
(`docs/data-sources.md`, `data/reports/source-audit.md`); this document starts where they end.

## 1. Commands, outputs, cost

```
uv run python -m buildarticle.data slam-parse      # datasets/ -> data/interim/slam/
uv run python -m buildarticle.data slam-validate   # integrity checks against Gate A and itself
uv run python -m buildarticle.data slam-report     # data/reports/slam-processing.md, slam-label-bias.md
uv run python -m buildarticle.data slam-assemble   # exercises + annotations -> data/processed/slam/
```

Options: `--tracks en_es,fr_en`, `--limit-users N` (quick sample into `data/interim/slam-sample-N`,
never overwrites the full output and `slam-report` refuses it), `--no-verify-source`,
`--source/--manifests/--out` (defaults from `engineering_defaults.directories`). Every output is
written to a temp file and replaced atomically; a rerun overwrites with **byte-identical** files
(checked on the real data: two full runs gave identical SHA-256 for all exercise, item and student
files; `students.jsonl.gz` `911023ce...` in both). The tool refuses to write inside `datasets/`
and recomputes the source tree digest before and after (`e5eb42cc...`, identical to Gate A;
unchanged in every run).

| Artefact (git-ignored) | Content |
| --- | --- |
| `data/interim/slam/exercises/{track}.jsonl.gz` | one `SlamExerciseRecord` per exercise block, sorted by student then `sequence_index` |
| `data/interim/slam/items/{track}.jsonl.gz` | item table (contract with Agent T), sorted by `item_key` |
| `data/interim/slam/students.jsonl.gz` | student index (contract with Agent V), sorted by (track, student_id) |
| `data/interim/slam/stats/{track}.json` | streamed counters behind both reports |
| `data/interim/slam/manifest.json`, `run.json` | digests, partition files and key merge counts / run facts (time, memory) |
| `data/processed/slam/events/{track}.jsonl.gz` | validated offline `StudentEvent` records (assembly) |
| `data/processed/slam/unannotated/{track}.jsonl.gz` | exercises that did not become events, with the reason |
| `data/processed/slam/assembly-manifest.json` | coverage per track and partition |

Measured on this machine (Windows 10, CPython 3.12.10): `slam-parse` of all three tracks (1.65 million
exercises, 1.1 GB read once, plus the two source-tree digests) takes about **151 to 154 s** with a
**peak working set of 815 to 870 MB** (the exercise records are never held in memory; the largest
track keeps one tuple per distinct student record signature and one native exercise id).
`slam-validate` (re-reads every output) takes about 25 s. Exercise file sizes: `en_es` 85 MB, `es_en`
15 MB, `fr_en` 32 MB (gzip); items 1.0 to 1.5 MB per track.

## 2. The parser (`slam/parser.py`)

A new strict parser instead of `data/sources.py`. `sources.py` is a lenient *profiler* (undecodable
bytes become U+FFFD, a new header silently closes the previous block, labels are only counted);
the pipeline needs the opposite contract. It is left untouched, and the two agree on every Gate A
count (`slam-validate` compares them, section 7).

* Strict: UTF-8 must decode; a header without all seven fields, a repeated or malformed field, a
  token line with other than 6 or 7 columns, a token id that is not 12 characters or belongs to
  another exercise, a block not closed by a blank line, a prompt without header, a token outside
  a block, an unknown `#` line, a non-numeric `days` raise `SlamFormatError` with `file:line`.
* Merged, never guessed: train labels are the 7th column; dev and test labels are read from the
  `.key` file **by token id** with in-order accounting. A token with no key id gets `?` (never
  `0`), `Y_exercise` of that exercise is `None`, and the flags `label_missing`,
  `label_order_mismatch`, `label_duplicate_key`, `label_invalid` and `inline_label_ignored` mark
  it. Real data: 1,618,108 key ids matched in order, 0 mismatches, 0 missing, 0 extra.
* Streaming: the instance file is an iterator over lines; only a `.key` file is held (at most
  0.39 million short lines). The SHA-256 of the bytes actually parsed is compared with the
  canonical map at the end of each partition and the run stops before writing outputs if it
  differs.

## 3. Exercise record (`SlamExerciseRecord`, frozen pydantic)

`attempt_id` (becomes `event_id`), `native_exercise_id`, `student_id`, `track`, `partition`,
`track_history_complete`, `source_file`, `source_sha256`, `line_offset` (1-based line of the first
line of the block), `sequence_index`, `session_index`, `session_type`, `client`, `format`,
`countries` (list), raw `days`, raw `time`, `time_text` (only for an invalid `time`),
`duration_seconds`, `n_tokens`, `token_error_labels` (one character per token: `0`, `1`, `?`),
`n_token_errors`, `y_exercise = max(token_error_labels)` (`None` if any label is missing),
`item_key`, `item_prompt` and the sorted `flags`.

The word, pos, morph, dependency label and head of the tokens are **not repeated** in the
1.65 million exercise rows: `item_key` is the hash of exactly that content and the item table holds
it once (the same sentence is practised by many users: 99.8 percent of `en_es` train exercises
belong to a sentence practised by more than one user). The token-level labels are kept in full.

## 4. Contracts with the other agents

**Item table** (`items/{track}.jsonl.gz`, one row per distinct `item_key`, sorted, deterministic):
`item_key`, `track`, `format`, `prompt_text` (most frequent `# prompt:` text, ties smallest; `null`
for listen exercises), `tokens` `[{word, pos, morph, dep_label, dep_head}]`, `n_tokens`,
`n_exercises`, `first_partition`, `last_partition`, `n_users`, plus one field added to the contract:
`n_prompt_variants`. There is **no outcome field of any kind**, so annotation cannot see `Y`.
Totals: `en_es` 16,904 items (9,024 distinct word sequences), `es_en` 13,694 (7,800), `fr_en`
11,991 (6,115). The same words in two formats are two items; only 15 / 48 / 27 items per track
differ from a (word sequence, format) pair because of different pos / morph / dependency
annotations.

**Student index** (`students.jsonl.gz`): `student_id`, `track`, `user_key` (SHA-256 of the raw user
id; never a raw id), `partitions_present`, `history_complete`, `n_exercises` per partition,
`n_exercises_total`, `first_days`, `last_days`, plus `n_same_days_ties` and `n_days_decreases`.
Counts: `en_es` 2,593 students (2,592 in all three partitions, 1 with train and test only),
`es_en` 2,642 (dev and test 2,639, dev only 1, test only 2; **none is `history_complete`**),
`fr_en` 1,213 (1,201 in all three). **Two** pseudonyms are present in both `es_en` and `fr_en`
(equal `user_key`, different `student_id`); the split must keep each in one set.

**Annotations in** (`data/processed/taxonomy/annotations.jsonl.gz`, Agent T): one row per item,
`{item_key, track, taxonomy_version, annotator_id, status: tagged | low_confidence |
unclassifiable, tags: [{subject, confidence}], offline_training_subject | null, low_confidence}`.
Extra keys are ignored. If several rows exist for one item, `--taxonomy-version` and
`--annotator-id` must select exactly one (otherwise an error, nothing is guessed).

**Events out**: `StudentEvent` (offline kind): `student_id`, `event_id = attempt_id`,
`exercise_id = item_id`, `all_tags` in the annotation's own order (Agent T sorts by confidence, then taxonomy rank; the
assembler does not re-sort, because an alphabetical tie-break would contradict the rank rule),
`offline_training_subject` from the annotation (it must be one of the tags; the assembler never derives it), no
`target_content`, `offline_low_confidence` = `low_confidence` or status `low_confidence`,
`timestamp = anchor + days`, `clock_kind = relative_synthetic_anchor`, `relative_days`,
`sequence_index`, `session_index`, `response = y_exercise`, `duration_seconds`,
`source_actor = dataset`, provenance `{dataset: slam-2018, record_ref: "<file>:<line>|attempt:<id>|item:<key>|taxonomy:<version>|annotator:<id>|annotation_status:<status>"}`,
`taxonomy_version`. No runtime-only field is set (A-06). Events are sorted by student then
`sequence_index` and every student passes `validate_event_chronology`; a student that fails is
quarantined (reason `chronology_violation`), never repaired.

**What does not become an event** (written to `unannotated/` with its reason, counted, never
tagged): `no_annotation`, `unclassifiable`, `invalid_annotation` (no tags, repeated tag, subject
not among the tags), `invalid_event` (rejected by the M0 contract, message kept), `label_missing`
(no observed `Y`: an offline record requires a response), `chronology_violation`. Each is a **gap
in the longitudinal record**; `sequence_index` keeps the source position so gaps stay visible, and
the coverage report gives per track and partition the share dropped, the students with a gap and
**the mean share of an event's prior history that is missing** (the quantity that matters for
history features). Section 9 gives the real numbers.

**Provisional status, machine-readable.** `slam-assemble` reads the verdict of the taxonomy Gate B
report (`data/reports/taxonomy-gate-b.md`, `**Verdict: NOT MET**`) and writes
`annotation_status` into `assembly-manifest.json` (`provisional_gate_b_not_met`,
`gate_b_met` or `provisional_gate_b_unknown`), together with the annotation table SHA-256, the
annotator's own manifest (taxonomy version and SHA-256, annotator id and version, its status), the
Gate B report path, SHA-256 and verdict. Every event repeats `taxonomy:<version>`,
`annotator:<id>` and `annotation_status:<status>` in `provenance.record_ref` (free text of the
M0 contract: no schema change) and carries `taxonomy_version`. Rerun the assembly after Gate B
changes: the status is read at assembly time.

## 5. Chronology and time (summary; ADR-0010, ADR-0011)

* Final order of a student: train, dev, test, then file order; `sequence_index` is that position.
  `days` is checked to be non-decreasing over the concatenation: **0 violations** in every file
  and at every partition boundary on the real data, **0** users returning after other users
  (every user is one contiguous block per file). Ties are massive: 751,935 of the 1,054,368
  `en_es` exercises (71.3 percent) repeat the previous `days` of the student (583,025 in train,
  70.8 percent), and every student has some; only a few thousand ties cross two different session
  ids. Source order resolves them.
* `days` is relative, so `timestamp` is the synthetic anchor (Unix epoch, from
  `engineering_defaults.sources`) plus `days`; the raw value and `clock_kind` say so everywhere.
* `time` is kept raw and assumed to be seconds (unverifiable locally). null: 21,563 / 979 / 857
  (`en_es` train / dev / test) and 22,778 / 780 / 523 (`fr_en`); negative: 20 in total (17 in
  `en_es` train, 2 in `en_es` dev, 1 in `es_en` dev); zero: 533 in total; above 600 s (flag only):
  1,510 in `en_es` train, 2,936 in total. `duration_seconds` is `None` for null and negative
  values, never zero.

## 6. Missing and invalid data

| Situation | Handling | Real counts (see report section 6) |
| --- | --- | --- |
| `time` null / negative / zero / large / non-integer | raw kept, `duration_seconds` per ADR-0010, flags | 21,563 null in `en_es` train; 20 negative; 533 zero; 0 non-integer |
| several countries | `countries` list, flag `multi_country` | 18,855 `en_es` train, 6,237 `es_en` dev |
| missing, invalid or out-of-order label | `?`, `Y` = `None`, flags, counted; the event stream drops the exercise | 0 in all files |
| odd token (non-integer head, non-consecutive position, non-printable word) | flag `odd_token` | 0 |
| identical record signature | kept, flagged | `en_es` train 58, dev 13, test 15; `es_en` 55 / 50; `fr_en` 1,832 / 44 / 30 |
| repeated native exercise id | `.dup<n>` suffix, flag | 0 |
| non-contiguous user block | reassembled by byte ranges, counted | 0 |
| user id / session id outside the project pattern | injective re-encoding (ADR-0011) | 607 of 2,593 `en_es` users, 68,942 of 309,075 session runs; 0 collisions |

The identical-signature definition is the Gate A one (word sequence, not pos / morph / dependency).
An earlier variant that included the annotations gave lower counts (for example `es_en` dev 13
instead of 55), which means the same words appear with different annotations in otherwise identical
records; both are kept either way.

## 7. Verification performed (`slam-validate`: 248 checks on the parse output, all pass on the real data)

Counts equal Gate A for every track and partition: exercises 824,012 / 115,770 / 114,586 (`en_es`),
96,003 / 93,145 (`es_en`), 326,792 / 43,610 / 41,753 (`fr_en`); tokens, users, `Y=1` exercises,
token label counts, null, negative and zero `time`, multi-country, users returning, `days`
decreases, key ids matched in order (and 0 mismatches, 0 missing, 0 extra), identical signatures
(recomputed from the output rows). Internal checks re-read the written files: students sorted and
contiguous, `sequence_index` 0..n-1, `days` non-decreasing, partitions in order, no repeated
attempt id, `Y` equals `max(labels)` and `n_tokens` equals the label length on every row, every
`item_key` present in the item table, item counts and user counts recomputed, student rows
recomputed, flag counters recomputed, artefact digests equal the manifest.

Tests (`tests/data/slam/`, synthetic fixtures only): ids (injectivity on an adversarial alphabet,
project-pattern validity, item-key sensitivity), the parser (header variants, null, negative, zero
and large `time`, multi-country, key alignment, label mismatch, every strictness error, laziness
on an endless input), the pipeline (users across partitions, `es_en` without train, ties in `days`,
same sentence by several users, identical signatures kept, id collisions, byte-identical rerun,
source folder untouched, limit-users, per-track runs), validation (tamper detection), assembly
(M0 validation, no fabricated tags, unclassifiable stream, coverage numbers, chronology quarantine,
no future information: changing the last outcome of every student changes only the events whose
own outcome changed, determinism) and the bias audit (Wilson intervals, mechanical-artifact
simulation, report determinism, no timestamps, no raw user ids).

## 8. Label bias of `Y_exercise = max(token_error_labels)` (spec 11.2)

Full tables: `data/reports/slam-label-bias.md`. The target is **not changed**. Findings on the real
data (train partition; `es_en` dev), by length band 1-3 / 4-7 / 8+ tokens:

| track / partition | observed `Y=1` | expected under constant independent `p` | token error rate in the band |
| --- | --- | --- | --- |
| `en_es` train (p = 12.61 percent) | 21.3 / 37.4 / 66.8 | 27.0 / 44.4 / 69.9 | 11.1 / 13.6 / 27.5 |
| `fr_en` train (p = 16.23 percent) | 23.8 / 44.1 / 75.6 | 31.0 / 53.6 / 78.5 | 14.7 / 17.5 / 32.2 |
| `es_en` dev (p = 15.71 percent, fitted on dev: no train) | 27.0 / 45.2 / 74.7 | 32.3 / 52.4 / 76.5 | 14.6 / 16.7 / 29.9 |

Reading (a diagnostic, not a model of the learner):

* The length gradient in the raw `Y` rates (about +45 to +52 percentage points from 1-3 to 8+
  tokens, over all eight track-partition cells) is **of the size that max-aggregation alone
  produces** if every token erred independently at the track's average rate (+42 to +48 points).
  So most of the gradient is mechanical.
* Two things differ from the pure mechanical story. (1) Token errors **cluster** inside an
  exercise: among erroneous exercises the share with two or more wrong tokens is clearly higher
  than the independent value (`en_es` train, 3 tokens: 24.5 versus 13.1 percent; 4 tokens: 30.0
  versus 19.2), which is why the observed `Y` rate is *below* the independent expectation in the
  short and middle bands (-5.7 / -7.0 points in `en_es` train). (2) The per-token error rate itself
  is higher in long exercises (27 to 32 percent in the 8+ band of the three reference
  partitions against 11 to 15 percent in the 1-3 band), so the longest band exceeds a constant-rate model per token; that band is only 0.3
  percent of `en_es` train exercises (2,272), and its dev and test rates (73.9 and 75.3 percent)
  are above the expectation (+4.2 and +5.9 points). The comparison against one constant `p` is
  therefore rough in both directions.
* Format is a strong confounder: the same length band has `Y` 9.6 percent for `reverse_tap`, 28.6
  for `listen` and 33.2 for `reverse_translate` in `en_es` train, and formats differ in length mix.
  The gradient persists **inside each format** (for example `reverse_tap` 9.6 / 16.4 / 66.7;
  `reverse_translate` 33.2 / 39.8 / 63.1), smaller for `reverse_translate`.
* Item level (each item counted once, items with at least 10 labelled exercises): `en_es` train
  28.4 / 42.8 / 74.5 percent, so frequently practised short sentences do not drive the pattern.
* Alternatives (TRAIN only, labelled sensitivity, none adopted): the fraction of wrong tokens
  rises 11.1 / 13.4 / 26.8 percent across the bands in `en_es` train, the "two or more errors"
  target rises 4.3 / 13.2 / 48.3 percent, and "first token wrong" is nearly flat in the first two
  bands (7.8 / 8.6 percent). That is: a target that is not an at-least-one-token event still has
  a length gradient, so the gradient is not only the `max` operator.
* **Temporal drift** (relevant to `pi_train` in M2): `Y=1` rates rise from train to dev to test in
  every track (`en_es` 27.8 / 32.2 / 33.4 percent, `fr_en` 30.1 / 35.4 / 36.3), because the official
  partitions are later parts of each learner's course. A prior fitted on train underestimates
  later error rates.

Limits: Wilson intervals assume independent exercises, but learners and sentences repeat, so they
are optimistic; the audit does not separate length from sentence difficulty, learner level and
lesson stage; no claim is made that the bias is or is not "relevant" in spec 11.2's sense. That
judgement, and any change of the target definition (validation only), stays with the researcher.

## 9. Real assembly with the provisional annotations

`uv run python -m buildarticle.data slam-assemble` (all tracks, 42,589 annotation rows,
`rule-based-ud` 1.0.0, taxonomy `v1.0.0`, annotations SHA-256 `e568df8f...dde9c5`) took 87 to 88 s
with a **peak working set of 157 MB**. `annotation_status = provisional_gate_b_not_met` (Gate B
**NOT MET**: micro-F1 0.870, exact match 0.427 against AI reviewer A; the reference is AI-assisted,
not human). Full tables: `data/reports/slam-processing.md` section 8.

| track | exercises | events | routed to `unannotated` | share | students with a gap | students with an empty history | mean share of prior history missing |
| --- | --- | --- | --- | --- | --- | --- | --- |
| en_es | 1,054,368 | 1,036,979 | 17,389 | 1.65% | 2,421 of 2,593 (93.4%) | 0 | 1.39% |
| es_en (incomplete) | 189,148 | 185,976 | 3,172 | 1.68% | 1,306 of 2,642 (49.4%) | 0 | 1.53% |
| fr_en | 412,155 | 396,774 | 15,381 | 3.73% | 1,211 of 1,213 (99.8%) | 0 | 6.03% |

* The only routing reason is `unclassifiable` (299 items: 65 / 117 / 117). Annotated plus
  unannotated equals the exercises of every track and the Gate A counts; 0 students were quarantined
  for chronology; no student has an empty history (largest per-student dropped fraction: 8.6, 19.4
  and 13.0 percent).
* **The gaps are not random.** They are concentrated in one-token exercises (24.6 percent of the
  one-token exercises of `en_es` are unclassifiable, 21.7 percent in `es_en`, 29.9 percent in
  `fr_en`, against under 2 percent for two tokens and under 1 percent for three or more). The share
  of `Y=1` among routed exercises also differs from that among events (en_es 25.2 vs 28.9 percent,
  es_en 27.0 vs 33.7, fr_en 13.5 vs 32.0), so dropping them is not outcome-neutral. This is
  descriptive and computed after the fact; the annotation never saw an outcome.
* `fr_en` train loses 4.29 percent of its exercises against 1.45 percent in `en_es` train, so
  `fr_en` histories have visible holes (6.03 percent of an event's prior history is missing on
  average).
* Tags per event: 1 to 12; 1-tag events are 22 percent of `en_es`, 13 percent of `es_en`, 12
  percent of `fr_en` events; low-confidence events 1,985 / 235 / 1,379.

**Integrity on the real events** (`slam-validate --events`: 382 checks, 383 with `--verify-source`, 0 failed):
every event re-validated as a `StudentEvent`; every exercise appears in exactly one of the two
outputs, in source order; `validate_event_chronology` per student passes; event and attempt ids
unique; `response` equals `max(token labels)` recomputed from the facts for every event;
`sequence_index` strictly increasing per student and equal to the facts; `timestamp = anchor +
relative days` with an independent formula; no runtime-only field; provenance carries the
provisional marker; `offline_training_subject` is a member of `all_tags` and equals the
highest-confidence tag with the smaller taxonomy rank winning ties, on **all** events; the
annotation table has only content, provenance and confidence keys (no outcome, user, time or
partition field) and exactly one row per item; `es_en` has `history_complete = false`.

**Determinism**: two assemblies gave identical SHA-256 for every events and unannotated file and for
the manifest. Events digest (`slam-validate --events`, over events, unannotated and manifest): `582bd575...8207`.

## 10. Open questions and decisions for the lead

1. `StudentEvent.exercise_id` is the **item** id and `event_id` the attempt id (ADR-0011), so
   Agent T's annotations and M2's content joins use one id; confirm.
2. Strict cutoff against ties (ADR-0010): 70 percent of SLAM exercises share a timestamp with the
   previous exercise, so SC-09 / A-12 as written would hide a session's earlier exercises from its
   later ones. Decide whether the cutoff order becomes `(timestamp, sequence_index)`.
3. `es_en` is incomplete (no train). Flagged everywhere; whether to use it, and for what, is the
   lead's decision.
4. `TIME_LARGE_SECONDS = 600` and `ITEM_LEVEL_MIN_EXERCISES = 10` are pipeline constants; move them
   to the central config if desired.
5. A-07 (resolved), A-13 (new key) and the ADR index need editing by their owner; proposed text is
   in the hand-off.

## 11. Limitations

`time` unit and meaning are unverifiable locally. Hash-equal user ids across tracks are not proof of
one person. The events carry PROVISIONAL tags (Gate B not met): any result trained on them inherits that status, and
the routing of unclassifiable items is biased towards one-token exercises.
The bias audit uses the official partitions, not the project's 70/20/10 student split (Agent V), so
its dev and test columns are not the project's validation and test sets.
