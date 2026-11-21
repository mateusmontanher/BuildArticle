# Data sources: inventory, observed schemas and the data CLI (M1, Gate A)

Status: Gate A (dataset discovery and inventory) executed on 2026-11-20 against the researcher's
download in `datasets/`. Everything below was read from the real files or produced by the tool
described here. Where something could not be verified from the local files it says so.

The source folder is **immutable input**: no tool in this repository writes, renames, deletes or
changes permissions inside it (ADR-0009). The tracked evidence lives in `data/manifests/` and
`data/reports/`; the audit narrative with all counts is `data/reports/source-audit.md`.

## 1. How to rerun

```
uv run python -m buildarticle.data inventory --source datasets --out data/manifests --report data/reports
```

All three paths default to the values of `engineering_defaults.directories` in
`configs/default.toml`, so `uv run python -m buildarticle.data inventory` is enough. Useful options:
`--no-profile` (skip the SLAM/STAPLE streaming profile), `--no-sidecar`, `--generated-at ISO`,
`--staple-tracks en_pt,...`, `--config path`, `--quiet`.

Measured on this machine (Windows 10, CPython 3.12.10): about 100 s for 112 files / 1.166 GiB
including two full read passes for hashing and structure and one profile pass; peak working set
about 406 MB (the largest file, 432 MB, is never loaded: every pass is streamed). The run ends by
recomputing the tree digest of the source folder and exits with code 3 if it changed.

| Output | Tracked | Content |
| --- | --- | --- |
| `data/manifests/source-inventory.json` / `.csv` | yes | one record (row) per file: relative POSIX path, name, extension, size, SHA-256, normalised-content digest, compression, text/UTF-8 flags, family/track/partition/role, sanitised head sample, streamed line/record counts, archive and AppleDouble details; plus duplicate groups, name collisions, totals, source tree digest |
| `data/manifests/canonical-sources.json` | yes | the proposed ingestion map (one entry per file plus one per missing required cell) with status `INGEST`, `EXCLUDE_DUPLICATE`, `EXCLUDE_JUNK`, `MISSING_REQUIRED` or `NOT_NEEDED` and a reason |
| `data/manifests/source-profile.json` | yes | per-file SLAM and STAPLE profile (counts, distributions, ordering checks, key alignment, partition/track/prompt relations) |
| `data/manifests/source-inventory.run.json` | no (git-ignored; varies per run) | run sidecar: `generated_at`, Python version, platform, git commit and dirty flag, runtime, peak memory, argument list, SHA-256 of every output, tree digest before and after |
| `data/reports/source-audit.md` | yes | generated audit report |

Determinism: the JSON/CSV/Markdown bodies contain no timestamp, sort every list and key, use LF
line endings and ASCII escapes, so a rerun on an unchanged source is **byte-identical** (checked
twice on the real folder: `source-inventory.json`, `.csv` and `canonical-sources.json` had identical
SHA-256 in both runs). Everything that varies between runs (time, commit, runtime, memory) is in
the sidecar `source-inventory.run.json`; use `--generated-at` to pin its timestamp. Each manifest
carries `tool`, `package_version`, `config_hash` and `source_tree_sha256`. The `config_hash` in
the tracked inventory manifests is the one at the time of the Gate A run (`6c627968...`); the
config gained the `sources` group afterwards (current hash `4af1afe3...`), so a rerun today would
differ only in that field. The inventory was not rerun, to keep the Gate A evidence unchanged.

Consuming the map from code: load `canonical-sources.json` with the pydantic model
`buildarticle.data.inventory.CanonicalSources`, take the entries with `status == "INGEST"`, resolve
`path` under the configured `source_datasets` directory and **verify `sha256` before parsing**.
`MISSING_REQUIRED` entries must stop the pipeline for that cell, not be skipped silently.

## 2. What is in the folder (counts from the tool)

- 112 files, 24 directories, 1,251,787,185 bytes (1.166 GiB); no archives, no symlinks, no empty
  files, every file readable, all text files valid UTF-8.
- 14 SLAM files (8 instance files, 6 `.key` files), 60 STAPLE files, 8 documentation files
  (`README.md`, `LICENSE.md`, `CITING.md`, `CHANGELOG.md` and four STAPLE `README.txt`), 2 scripts
  (`baseline.py`, `eval.py`) and 28 AppleDouble `._*` files.
- The 28 `._*` files are **not** 0 bytes: 176 to 384 bytes, 5,880 bytes in total. All 28 start with
  the AppleDouble magic `00 05 16 07` and carry macOS extended-attribute names only
  (`com.apple.quarantine`, `com.apple.lastuseddate#PS`, `com.apple.TextEncoding`,
  `com.apple.metadata:_kMDItemUserTags`, `com.apple.metadata:kMDLabel_...`). They are junk
  (`EXCLUDE_JUNK`).
- 20 groups of exact duplicate files (identical SHA-256), all STAPLE: the 10 train gold + train
  prediction files of `staple-2020-train/` duplicate `staple-2020/`, and the 10 prediction files of
  `staple-2020-dev-blind/` and `staple-2020-test-blind/` duplicate `staple-2020/`. 160,993,514
  bytes would be ingested twice. No content duplicate (different bytes, same normalised content)
  exists. `README.txt` exists four times with four different contents (not duplicates).
- SLAM: instance files of `en_es` (train, dev, test), `es_en` (**dev and test only**) and `fr_en`
  (train, dev, test) plus the six `.key` files. `es_en.slam.20190204.train` is absent.

## 3. SLAM 2018 schema as observed

Naming: `{track}.slam.{YYYYMMDD}.{train|dev|test}` and `....{dev|test}.key`, date `20190204` for
every file. Track names read `{language learned}_{language of the prompt}`: in `en_es` the tokens
are English and the prompt is Spanish, with learners from Spanish-speaking countries (CO, MX, ES,
AR, ...); in `es_en` the tokens are Spanish and the prompts English; `fr_en` tokens are French
(the `CHANGELOG.md` example for `es_en` shows prompt "I cook fish." with Spanish tokens).
Terminology in the official `baseline.py`: an *instance* is one **token line**, an *exercise* is
one block; this repository calls the block an exercise.

### 3.1 File structure

Blocks are separated by one blank line. One block is:

```
# prompt:<text>                                  (only for format reverse_translate / reverse_tap)
# user:<id>  countries:<CC[|CC]>  days:<d.ddd>  client:<c>  session:<s>  format:<f>  time:<int|null>
<token_id> <word> <pos> <morph> <dep_label> <dep_head> [<label>]     one line per token
```

- Header fields (all 8 files, all exercises: 0 missing): `user` (8 characters of the base64
  alphabet), `countries` (ISO-like codes; several values joined by `|` in 2.3% to 6.7% of the
  exercises depending on the file, for example `CA|US`), `days`, `client` (`web`, `ios`, `android`), `session` (`lesson`, `practice`,
  `test`), `format` (`reverse_translate`, `reverse_tap`, `listen`), `time`.
- `# prompt:` is present in **100%** of `reverse_translate` and `reverse_tap` exercises and **0%**
  of `listen` exercises (changelog 4.0 added prompts), in every file.
- `session` is the **session type** (3 values), not a session identifier. A session identifier
  exists only inside the token id (below).
- `time`: integer or the literal `null`. `null` is 2.6% of exercises in `en_es` train (21,563 of
  824,012) and 7.0% in `fr_en` train (22,778 of 326,792); 0.65% to 1.8% in dev/test. `baseline.py`
  parses it as an integer without a decimal point. **Negative values exist** (20 in total over all
  files; minimum -3,203 in `en_es` train) and so do zeros (533 in total); large values too
  (maximum 330,554). The unit is not documented in the folder; it is consistent with seconds
  (median 8 to 11), which is the official description (not verifiable locally).
- `days`: non-negative decimal with exactly up to 3 decimals; range 0 to 29.85 over all files (so
  "about 30 days" in roadmap M8 is confirmed). It is **relative time**: for the first exercise of a
  user in train the median is 0.015 (`en_es`) and 0.005 (`fr_en`); no absolute date exists
  anywhere (A-07 confirmed). `days` is **constant inside a session id** (maximum span within a
  session id is 0.0 days in all 8 files), so all exercises of a session share one timestamp.
- Token line: whitespace separated, **7 columns in train and 6 in dev/test** (no label), never
  fewer: `token_id word pos morph dep_label dep_head [label]`. Words contain no spaces. `morph` is
  never empty (`key=value|...|fPOS=...`). `dep_head` is an integer (0 is the root). In train the
  last column is the label, `0` or `1`; `1` means the student made an error on that token
  (label 1 is 12.6% of train tokens in `en_es`, 16.2% in `fr_en`).
- Labels of dev and test are in the `.key` files: one line `token_id label` per token, same order as
  the instance file, no blank lines. The ids match **in order**, 1,618,108 of 1,618,108 tokens,
  0 mismatches, 0 missing, 0 extra, over the six keys.

### 3.2 Token id structure (also in the official `baseline.py`)

`token_id` has exactly 12 characters: `session_id = id[:8]`, `exercise_index = id[8:10]` (01 to 10),
`token_index = id[10:12]` (consecutive from 01). `exercise_id = id[:10]` is unique per exercise
(0 repeated ids inside any file, 0 shared between any two files). All tokens of an exercise share
the 10-character prefix (0 violations), positions are consecutive (0 violations). Several exercises
share a session id (mean 3.3 to 4.0, maximum 10). A session id never reappears non-contiguously
and never changes user (0 cases). Exercise indices inside a session are increasing; 12 gaps in
total over all files. The ids use the characters `A-Za-z0-9+/`: about 23% of user ids and 22% of
session ids contain `+` or `/` (or start with `+`) and therefore **do not satisfy** the project
`StudentId`/`ExerciseId` pattern (`docs/assumptions.md` A-02); the mapping must be a deterministic
re-encoding, not a relaxation of the pattern.

### 3.3 Records, users, content (from `source-profile.json`)

| track | partition | exercises | tokens | users | Y=1 exercises | Y=1 rate | time null |
| --- | --- | --- | --- | --- | --- | --- | --- |
| en_es | train | 824,012 | 2,622,957 | 2,593 | 228,833 | 0.278 | 21,563 |
| en_es | dev | 115,770 | 387,374 | 2,592 | 37,253 | 0.322 | 979 |
| en_es | test | 114,586 | 386,604 | 2,593 | 38,259 | 0.334 | 857 |
| es_en | train | **absent** | | | | | |
| es_en | dev | 96,003 | 288,864 | 2,640 | 31,812 | 0.331 | 1,076 |
| es_en | test | 93,145 | 282,181 | 2,641 | 31,683 | 0.340 | 604 |
| fr_en | train | 326,792 | 926,646 | 1,213 | 98,403 | 0.301 | 22,778 |
| fr_en | dev | 43,610 | 137,564 | 1,206 | 15,442 | 0.354 | 780 |
| fr_en | test | 41,753 | 135,521 | 1,206 | 15,153 | 0.363 | 523 |

- Exercises have 1 to 14 tokens (mean 2.8 to 3.4). `Y_exercise = max(token labels)` rate by the
  config bands (1-3, 4-7, 8+ tokens), `en_es` train: 21.3%, 37.4%, 66.8% (n = 496,986 / 324,754 /
  2,272); `fr_en` train: 23.8%, 44.1%, 75.6%; `es_en` dev: 27.0%, 45.2%, 74.7%. The length effect
  that spec 11.2 asks to test is strong in the raw rates (this is a count, not an analysis).
- The same sentences are practised by many users: `en_es` train has 7,841 distinct token sequences
  and 4,832 distinct prompt texts for 824,012 exercises; 99.8% of exercises belong to a sentence
  practised by more than one user. Per-user exercise counts (train): median 271 (`en_es`), 222
  (`fr_en`), maximum 2,253.
- Format counts, `en_es` train: `reverse_translate` 327,550, `reverse_tap` 267,550, `listen` 228,912.
- Order inside each file: every user is one contiguous block (users returning after other users:
  0 in all files); within a user `days` never decreases (0 decreases in all 8 files); ties are
  massive because `days` is per session: 583,025 exercises (70.8%) of `en_es` train repeat the
  previous `days` of the same user, and ties between **different** session ids also occur
  (`same_days_ties_across_different_session_ids` in the profile). Session ids are random-looking
  strings and carry **no chronological order**: the stable tie-break must be the position in the
  file (the file order is the only chronology that is consistent), then `exercise_index`.
- Repeated interactions: `en_es` train has 62,271 repeats of (same user, same sentence) at a
  different `days` (LEGITIMATE) and 93,084 at the same `days` (mostly another `format` of the same
  sentence in the same session); only 58 exercises have an **identical record signature**
  (user, `days`, format, client, session type, `time`, words), 50 of them with identical labels
  (AMBIGUOUS, kept, not removed). Counts for every file are in the audit report section 5.4.

### 3.4 Official partitions are per-user chronological slices (verified)

For a track, train, dev and test contain (almost) the **same users**: `en_es` 2,593 / 2,592 / 2,593
users, all of dev and test also in train; `fr_en` 1,213 / 1,206 / 1,206. For each shared user the
train days end before the dev days start (2,526 of 2,592 `en_es` users strictly before, 66 equal at
the boundary day, 0 overlapping; `fr_en` 1,192 / 14 / 0), and dev precedes test (2,532 strictly
before, 60 boundary ties, 0 overlapping). Exercises per user are about 78% / 11% / 11% in `en_es`
(824,012 / 115,770 / 114,586) and 79% / 10.6% / 10.4% in `fr_en`. No exercise id is shared between
partitions. So the official split is **not** a split of students: a student-level 70/20/10 split
must rebuild each user's trajectory from the three files and keep the official partition as
metadata (`official_partition` per exercise), as spec 11.2 says. Users shared between tracks:
`en_es`/`es_en` 0, `en_es`/`fr_en` 0, `es_en`/`fr_en` **2** user ids (hash comparison only; no id is
printed): the split must keep one id in one set.

### 3.5 Consequence of the missing `es_en` train

`es_en` has dev and test only: 189,148 exercises of 2,642 users, **all** by users with no train
file. For `en_es` and `fr_en` the first observed `days` of a user (in train) has median 0.015 and
0.005; for `es_en` the first observed day of a user (in dev) has median 9.4 (p05 1.2, p95 21.2):
the first observation of an `es_en` user is mid-course, not the start of the course, because the
missing train file holds the early part of every trajectory (about 78% of the exercises if
`es_en` follows `en_es` and `fr_en`; this proportion is an extrapolation, not measured). Using `es_en` dev+test as if they were full histories would
misstate n (history length), alpha, E* and the cold-start bands of spec 11.3. Precise recommendation
in `data/reports/source-audit.md` section 8 and in the hand-off.

## 4. STAPLE 2020 schema as observed

Release directories: `staple-2020/` (non-blind release of all splits: for each of `en_hu`, `en_ja`,
`en_ko`, `en_pt`, `en_vi`: train, dev, test gold and `*.aws_baseline.pred.txt`),
`staple-2020-train/` (the same train gold and train predictions, byte-identical), and
`staple-2020-dev-blind/`, `staple-2020-test-blind/` (blind `*.prompts.txt` and the same
`aws_baseline.pred.txt`, byte-identical to `staple-2020/`). Names: `{partition}.{pair}.{date}.gold.txt`
(date `2020-01-13` for train, `2020-02-20` for dev/test), `...prompts.txt`,
`{partition}.{pair}.aws_baseline.pred.txt`.

- Gold file: blocks separated by a blank line. First line `prompt_<32 hex>|<English prompt text>`;
  then one line `<accepted translation>|<weight>` per accepted translation, sorted by weight
  descending (21,500 of 21,500 prompts), weights sum to 1 within float error (a probability mass
  over accepted translations, not an error probability). The `<32 hex>` equals the MD5 of the prompt
  text in 4,000 of 4,000 `en_pt` train, 500 of 500 dev and 500 of 500 test prompts (exactly one prompt
  differs in each of `en_hu` train, `en_hu` test, `en_ko` train and `en_vi` train); a native id
  should still be treated as opaque.
- Counts, `en_pt` (the required pair): train 4,000 prompts / 526,466 alternatives; dev 500 / 60,294;
  test 500 / 67,865. Alternatives per prompt (train): min 10, median 68, p95 480, max 748; prompt
  length median 30 characters. No prompt has a single alternative; no duplicate alternative text
  inside a prompt; no non-positive weight. The other pairs have 2,500 to 4,000 train prompts and
  up to 1,700 alternatives per prompt (`en_ja`).
- Prompt overlap: train, dev and test are **disjoint** in prompt id and prompt text inside every
  pair (0 shared). Across pairs the same English prompt id appears in several pairs (`en_pt` train
  shares 161 ids with `en_hu`, 132 with `en_ja`, 102 with `en_ko`, 178 with `en_vi`).
- Alternatives in the inspected samples are lower case with punctuation kept; matching must be
  case-normalised.
- Blind prompt files: one `prompt_<id>|<text>` line per prompt; the 10 files contain exactly the gold
  prompts of the same pair and partition (5,000 of 5,000 ids and texts, same order).
- `aws_baseline.pred.txt`: blocks `prompt_<id>|<text>`, one machine-translation line, blank line;
  same ids, same order as the gold file (30 of 30 files). For `en_pt` the prediction equals an
  accepted gold alternative exactly in 684 of 4,000 train, 69 of 500 dev and 90 of 500 test prompts
  and case-insensitively in 3,467, 430 and 436. These are system outputs, not data to ingest.
- STAPLE has no student, session, timestamp or outcome fields: no factual join with SLAM exists
  (spec 2); the tool performs none.

## 5. Duplicate and canonical policy (summary; ADR-0008)

Classes: `EXACT_FILE_DUPLICATE` (same SHA-256, not empty, not junk), `EXACT_CONTENT_DUPLICATE`
(different bytes, same `normalised-content-v1` digest), `POTENTIAL_RECORD_OVERLAP`,
`LEGITIMATE_REPEATED_INTERACTION` and `AMBIGUOUS` (record-level, quantified in the profile, never
deduplicated). Canonical file per group: loose file over archive member; canonical text form (no BOM,
no CRLF); the release directory that covers the most distinct (family, track, partition, role) cells
(for STAPLE: `staple-2020/` with 30 cells against 10); shallower path; shorter path; lexicographic.
The choice is a function of the content of the inventory only (shuffle-stable, tested).

## 6. The data CLI and its extension point

`python -m buildarticle.data <subcommand>` is a dispatcher (`src/buildarticle/data/cli.py`, stdlib
`argparse`) over a registry of `Subcommand(name, help, configure, run)` objects. `inventory` is the
first subcommand. A module adds its own subcommands by defining

```python
from buildarticle.data.cli import Registry, Subcommand


def register_commands(registry: Registry) -> None:
    registry.add(Subcommand(name="slam-build", help="...", configure=add_args, run=run))
```

where `configure(parser)` declares the arguments and `run(args) -> int` returns the exit code. The
module is found without editing `cli.py` if its file is named `commands.py` or `*_commands.py`
anywhere under `src/buildarticle/data/` (for example `data/slam/commands.py`), or if its dotted name
is listed in the environment variable `BUILDARTICLE_DATA_COMMAND_MODULES` (comma separated). A
discovered module that fails to import prints a warning on stderr and is skipped; duplicate
subcommand names raise `DuplicateSubcommandError`. Tests of the extension point:
`tests/data/test_cli_dispatcher.py` (fixture module `tests/data/ext_command_fixture.py`).

## 7. Licence and provenance (not legal advice)

`LICENSE.md` is Creative Commons Attribution-NonCommercial 4.0 International (CC BY-NC 4.0), titled
for the SLAM 2018 data, "Copyright (c) 2016 Duolingo, Inc." Section 2(a)(1) grants the right to
reproduce and share the material "for NonCommercial purposes only" and to produce and share adapted
material "for NonCommercial purposes only"; attribution (credit, licence link, indication of
changes) is required; commercial use is not granted. `CITING.md` requires citing Settles et al.
(2018), DOI `10.7910/DVN/8SWHNO`. STAPLE: the `README.txt` files ask for a citation of Mayhew et
al. (2020); **no STAPLE licence text is in the folder** and the licence is unknown from local
files. Raw data never enters git; tracked manifests hold hashes, counts and redacted samples
(user ids replaced by `<redacted>`, lines cut at 200 characters). The researcher must confirm the
licence position before any derived data is published.

## 8. Limitations of Gate A

- It does not clean or interpret the data: negative `time` values, `null` times, ties and repeated
  records are reported, not corrected (Agent P decides).
- Hash sets use 64-bit Python hashes inside one process; the probability of an accidental collision
  at these sizes is negligible but not zero (counts are exact in every other respect).
- The tool never decompresses to disk; nested archives are listed, not opened; there are no archives
  in the real folder, so archive handling is covered by synthetic tests only.
