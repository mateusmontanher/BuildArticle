# Student-level split: algorithm, manifests, validation (M1)

Status: implemented, tested on synthetic indices, and run on the REAL student index
(`data/interim/slam/students.jsonl.gz`, 6,448 rows): `split-v1` is generated and FROZEN (section 8). Decision record: `docs/adr/ADR-0014-student-split-algorithm-and-freeze-policy.md`.

Spec: section 6 and 11.2 (split 70/20/10 by student, seed `20261119`, composition per language
track preserved, every student in exactly one set, the official SLAM split is temporal and not
equivalent: register the incompatibility). Roadmap M1 deliverable 4.

## 1. What is split

- **Unit = student**, one row per `(user, track)` of the student index (`SlamStudent`). All of a
  student's official partitions (SLAM train/dev/test) and all of his or her exercises travel
  together; chronology inside a student is untouched.
- **Grouping key = person.** `user_key` is the SHA-256 of the raw user id alone, so a raw id that
  occurs in several tracks has the same `user_key`. Gate A found two ids in both `es_en` and
  `fr_en` (hash comparison only). Whether they are one person is unknown; the conservative
  policy puts all rows of one `user_key` into ONE split. The per-track student rows are kept.
- **Strata = language track** (`en_es`, `es_en`, `fr_en`), from `locked.split.language_tracks`.

Seed, fractions and tracks come from `configs/default.toml` through `load_config()`
(`locked.reproducibility.seed = 20261119`, `locked.split` 0.70 / 0.20 / 0.10). No constant is
duplicated in code. Fractions are used as exact rationals (`Fraction("0.7")` = 7/10).

## 2. The algorithm (`hash-largest-remainder` v1)

Input of the assignment, and nothing else: `(student_ref, track, group_key)` per student plus
`(seed, fractions, tracks)`.

1. `group_key = sha256("buildarticle.split.group.v1|" + user_key)[:32]`.
   `student_ref = sha256("buildarticle.split.student.v1|" + student_id)[:32]` (privacy, section 4).
2. **Primary stratum** of a group: its first track in configuration order among the tracks in
   which it has a student row (the two shared ids go to `es_en`; their `fr_en` rows follow).
3. In each stratum, order the groups by `sha256(f"{seed}|buildarticle.split.v1|{group_key}")`
   (hex, ascending; ties by `group_key`, which cannot occur for distinct keys).
4. **Quotas** with the largest-remainder (Hamilton) method on the stratum's group count `M`:
   `floor(M * f)` per split, leftover units to the largest fractional remainders, equal
   remainders to train, then validation, then test. Exact rational arithmetic, so the three
   counts always add up to `M` and each is the floor or the ceiling of `M * f`.
5. The first `q_train` groups of the order go to train, the next `q_validation` to validation, the
   rest to test.

Properties (each one is a test in `tests/data/test_splits*.py`):

| property | how it is guaranteed / tested |
| --- | --- |
| each student in exactly one split, splits pairwise disjoint at `student` and `group` level | by construction; asserted by `splits-validate` from the CSV alone |
| no dependence on labels, outcomes, history length, days, performance | `StudentKey` has exactly three fields and `assign_splits(keys, params)` takes nothing else; a test pins both and permutes every outcome-like index field without changing the result |
| independent of input order | shuffle test (5 shuffles, identical CSV bytes) |
| bit-for-bit reproducible across runs and Python versions | `hashlib` + integer/rational arithmetic only; no `hash()`, no `random`; a pinned golden digest and an independent integer re-implementation in the tests |
| sensitive to the seed | different seed gives a different assignment (more than 20% of students move) with identical quotas |
| exact per-track composition | primary groups hit the exact largest-remainder quota; student rows of a track differ by at most `1 + follower rows` (the rows of groups allocated in another stratum) from `N * f` |
| tiny and empty strata | M = 0 gives nothing; M = 1 gives train (0.7 is the largest remainder); M = 2 gives two train groups; the validator warns only for strata with at least 9 groups and an empty split |

**Stability, stated exactly.** The assignment is a function of the COMPLETE set of groups of each
stratum: the order of one group depends only on its own key, but the quotas depend on the stratum
size, so adding students can move groups that sit near a boundary. Measured on a synthetic index
at the real sizes (6,448 rows): adding ONE student moved 0 existing students in 223 of 300 trials,
1 in 53 and 2 in 24 (never more); this is measured, not a theorem. The consequence is policy, not
mathematics: **a split is tied to its inputs and frozen**. If the inputs change (for example the
missing `es_en` train file arrives), the correct response is a NEW split version (`v2`) with its
own manifest and an ADR, never a silent re-draw of `v1`.

## 3. Manifests (tracked, small)

| file | content |
| --- | --- |
| `data/manifests/split-v1.json` | algorithm id, version and salts; seed, fractions, tracks; unit and stratification; group policy; `parameters_sha256` (seed, fractions, tracks, algorithm); `config_hash` (whole configuration at build time); `source` (`source_tree_sha256` and path of `source-inventory.json`); `inputs` (index path, row count, `input_keys_sha256`); counts per split and per track (quotas, assigned groups, follower rows, tolerance); history-completeness per track and the list of history-incomplete tracks; `assignment_table_sha256`; CSV name, columns and `csv_sha256`; privacy, official-split and freeze notes |
| `data/manifests/split-v1.csv` | `student_ref, track, group_key, split, history_complete, n_exercises`, sorted by `(track, student_ref)`, LF line endings |
| `data/reports/split-coverage.md` | descriptive coverage report (section 6) |

No timestamp is written: rebuilding from the same inputs gives byte-identical files and the writer
does not even touch an identical file (atomic `tmp` + `os.replace`, idempotent).

**Binding to inputs.** `source_tree_sha256` (from `data/manifests/source-inventory.json`) and
`input_keys_sha256` tie the split to the exact source files and to the exact student keys.
`splits-validate` fails (`SOURCE_TREE`, `INPUT_DIGEST`) when either changed; it fails with
`PARAMS` when the configured seed, fractions or tracks changed; a changed whole-configuration
hash alone (`CONFIG_HASH`) is only a warning because unrelated tunable hyperparameters would
otherwise invalidate a frozen split. `splits-build` refuses to overwrite an existing, different
`split-<version>.*` (exit code 4) unless `--force` is given.

## 4. Privacy stance

The project `student_id` is `slam.<track>.u.<encode_native(raw id)>` and `encode_native` is
reversible (`data/slam/ids.py`, ADR-0011): a tracked `student_id` would publish the raw
pseudonymous user id. Therefore **no raw user id, no `user_key` and no `student_id` is written to
any tracked file.** The CSV identifies a student by `student_ref` (salted SHA-256 of the
`student_id`, 128 bits) and a person by `group_key` (salted re-hash of `user_key`, 128 bits).
Both are only linkable by someone who already holds the source data. `split_of(student_id)` hashes
the id, so events are joined to the split with no private table:

```python
from pathlib import Path
from buildarticle.data.splits import SplitAssignment, filter_events, iter_jsonl

assignment = SplitAssignment.from_csv(Path("data/manifests/split-v1.csv"))
assignment.split_of("slam.en_es.u.AbCd1234")  # "train" | "validation" | "test"
events_path = Path("data/processed/slam/events/en_es.jsonl.gz")
train_events = filter_events(iter_jsonl(events_path), assignment, "train")
```

`filter_events` streams, and raises `UnknownStudentError` for a student that is not in the frozen
split (never silently dropped, never silently used). The validator checks that no `user_key` and no
`student_id` of the index occurs in the tracked files.

## 5. Validator (`splits-validate`)

Checks (17 in the current implementation; findings are `error` or `warning`; exit code 1 on any
error):

- file integrity: `csv_sha256`, `assignment_table_sha256`, CSV format;
- parameters and provenance: `PARAMS`, `ALGORITHM`, `CONFIG_HASH` (warning), `SOURCE_TREE`;
- structure: each student exactly once (`DUP_STUDENT`), valid split and track values, pairwise
  intersections empty at student level (`OVERLAP_STUDENT`) AND group level (`OVERLAP_GROUP`), no
  empty split;
- **recomputation** (`RECOMPUTE`): the assignment is re-derived from the CSV alone (the hash input
  is `group_key`, which the CSV holds) and compared row by row; then counts, per-track summary
  and proportions (`COUNTS`, `PROPORTION`: each split of a track within `1 + follower rows` of
  `N * f`);
- history flags: the CSV and `history_incomplete_tracks` agree (`HISTORY_FLAG`);
- against the student index (when present): no missing or extra student (`INDEX_MISSING`,
  `INDEX_EXTRA`), track, group key, `history_complete` and `n_exercises` agree (`INDEX_META`),
  the keys digest is unchanged (`INPUT_DIGEST`), no `group_key` collision, privacy (`PRIVACY`);
- event level (`--events PATH`, `.jsonl[.gz]` with `student_id`, optional `split` and
  `official_partition`): every event belongs to a student of the split, carries that student's
  split when it declares one, and no student has events in two splits (`CONTAMINATION`). The table
  of events per `(split, official partition)` is reported: all official partitions of a student
  follow the student, so official `test` events legitimately appear in our `train` split.

Seeded violations covered by tests: a student in two splits, a person split across two student
rows, a missing and an extra student, a wrong fraction (all of a track in train), a tampered CSV,
a stale seed, a changed source tree, an index that disagrees, a leaked `user_key` or `student_id`,
a malformed CSV, wrong or unknown events.

## 6. Coverage report (`splits-report`)

`data/reports/split-coverage.md` is DESCRIPTIVE ONLY and never used to tune the split. It lists, per
split and track: students, groups, exercises, history length (min / median / p95 / max), days range
(relative days), partitions present, `history_complete`; a descriptive comparison of the splits
(standardised mean difference and a stdlib two-sample Kolmogorov-Smirnov statistic with asymptotic
p-value on history length, first day and last day, flagged at p < 0.01 with the expected number of
chance flags stated); students per total-history band against `min_students_per_band` (30); the
outcome rate per split ONLY when `--facts` is given (`label_rates` runs after the split is frozen
and its result is only printed); the event-level contamination result when `--events` is given.
It states at the top that the split is frozen, that it is NOT the official SLAM split, and which
tracks have incomplete histories.

## 7. Known limits and the history-incomplete track

- **`es_en`** has no train file: its students are assigned (so M2 can see them), but every one of
  them is `history_complete = false` and their histories start mid-course. Any alpha, `E*` or
  n-band statistic estimated on `es_en` alone is biased, and `es_en` totals must never be pooled
  with the other tracks as if they were full histories. The split of `es_en` stays valid for a
  later complete download only as a NEW version (the students' histories would change).
- The two shared ids are put in one split in the `es_en` stratum; their `fr_en` row follows. That
  moves the `fr_en` proportion by at most 2 students from the exact quota (the tolerance recorded
  in the manifest is 3).
- Student rows are one per `(user, track)`; two rows of the same `(group, track)` are rejected as
  an index error.
- The official SLAM train/dev/test files are temporal slices of the same users: the official test
  partition is NOT a held-out test for students of our train split. Any comparison with published
  SLAM results needs the official protocol, not this split.
- Small strata (under about 10 groups) can leave a split empty; the real strata have more than a
  thousand groups.
- C0.6.4 (2026-11-26): [ADR-0022](adr/ADR-0022-c064-student-disjoint-longitudinal-benchmark.md)
  keeps `split-v1` unchanged as the only partition of the C0.6.4 benchmark (Policy B); the provider
  partition stays provenance metadata (protocol `c064-partition-protocol-v1`).

## 8. Commands and the real run (frozen `v1`)

```
uv run python -m buildarticle.data splits-build      # reads data/interim/slam/students.jsonl.gz
uv run python -m buildarticle.data splits-validate   # add --events FILE [FILE ...] for the contamination check
uv run python -m buildarticle.data splits-report     # add --facts / --events for outcome rate and contamination
```

Defaults come from `engineering_defaults.directories` (`--index`, `--inventory`, `--out`,
`--report`, `--split-version v1`, `--config`). `--seed` exists for evidence runs only; the
validator rejects a manifest whose seed differs from the configuration. `--events` and `--facts`
take several `.jsonl[.gz]` files and the field names as flags (`--student-field`,
`--split-field`, `--partition-field`, `--label-field`).

Real run on the parser's student index (columns read from `slam/records.py::SlamStudent` and
checked on the real file: `student_id, track, user_key, partitions_present, history_complete,
n_exercises (per partition), n_exercises_total, first_days, last_days, ...`; the extra columns are
ignored). 6,448 student rows, 6,446 groups, 2 persons in two tracks.

| track | train | validation | test | total | `history_complete` |
| --- | --- | --- | --- | --- | --- |
| en_es | 1,815 | 519 | 259 | 2,593 | true for all |
| es_en | 1,850 | 528 | 264 | 2,642 | **false for all 2,642** (train file missing) |
| fr_en | 850 | 242 | 121 | 1,213 | true for all |
| all | 4,515 | 1,289 | 644 | 6,448 | |

Primary groups hit the exact largest-remainder quotas in every track (for `fr_en`: 848 / 242 / 121
for 1,211 groups). The two persons present in `es_en` and `fr_en` are allocated in the `es_en`
stratum and both landed in **train**; their `fr_en` rows follow, which is why `fr_en` shows 850
train students against the quota 848.

Digests of the frozen files (`data/manifests/`): `split-v1.csv` `6f86705c...91db` (567 KB),
`split-v1.json` `429e318e...0388`, assignment table `c22f75dc...ecd5`, input keys `373a715f...cfa`,
parameters `a23b66a4...f15b`, source tree `e5eb42cc...1225` (same as Gate A and the parser run),
config hash at build `4af1afe3...c668` (the inventory was built with `6c627968...`; the whole-config
hash differs because the lead edited the config afterwards; only a warning, ADR-0014).

Real-data checks run after the freeze (`splits-validate`: 17 checks, 0 errors, 0 warnings):

- event level on P's exercise facts (`data/interim/slam/exercises/{en_es,es_en,fr_en}.jsonl.gz`,
  `--student-field student_id --partition-field partition`): 1,655,671 exercises, 6,448 students,
  0 of unknown students, 0 students and 0 persons with exercises in more than one split. (The
  exercise facts carry no `split` field, so the check is: every exercise's student resolves to
  exactly one split, and every person to one split. This is a consistency check of the join, not
  independent evidence beyond the validator's own disjointness checks.) Exercises per split and
  OFFICIAL partition are tabulated in the report: official `test` partition exercises are in
  every one of our splits (24,595 in test, 49,984 in validation, 174,905 in train), as expected.
- outcome rate `Y = 1` per split and track, computed by `label_rates` AFTER the freeze (field
  `y_exercise`, 0 exercises without label): en_es 0.289 / 0.287 / 0.286, es_en 0.333 / 0.344 /
  0.336, fr_en 0.316 / 0.309 / 0.300 (train / validation / test). Descriptive only.
- history length (total exercises per student, median [p95]): en_es 349 [844.3] / 346 [795.2] / 347
  [843.5], es_en 56 [172.5] / 55 [170.3] / 57 [158.1], fr_en 272 [766.9] / 280 [758.2] / 259 [720.0]. The full
  table, KS and SMD comparisons (0 of 27 with approx p < 0.01) and students per band are in
  `data/reports/split-coverage.md`. Minimum students in any band is 120.

Event-level check (done after assembly, 2026-11-21): `splits-validate --quiet --events
data/processed/slam/events/{en_es,es_en,fr_en}.jsonl.gz` gave 17 checks, 0 errors, 0 warnings;
1,619,729 events, 6,448 students, 0 unknown, 0 wrong split, 0 students and 0 persons in several
splits. Rerun it if the events are regenerated.

## 9. Reproducibility evidence

**Real index** (6,448 rows; evidence runs wrote to a temporary directory, never to
`data/manifests/`):

| run | `split-v1.csv` sha256 |
| --- | --- |
| frozen `v1` | `6f86705cbd1c97854d1f5a402d9a0bbb83640f0186d4f41343f4bc87757491db` |
| second build (frozen output left untouched: "csv unchanged, manifest unchanged") | identical |
| independent run into a temp directory | identical |
| index rows shuffled (seed 4242) | identical |
| seed 20261120 | `3d72965f4c8e66429b2b6bf8ab3fc4b63fc3535828bd03101cc30554fcd8f677` (2,965 of 6,448 students change split) |

The manifest `split-v1.json` is byte-identical in the repeated runs (`429e318e...0388`); the shuffled
run's manifest differs only in `inputs.index_path` (a different file name).

**Synthetic index with the real track sizes** (6,448 rows, not real students, made by a throwaway
script): run A and a second run `ec02e056e31709d08919132d08641cd3c7c16a0f0d6d2b02f3cb0526164c3f47`
(identical), shuffled input identical, seed 20261120 `40222198...2d1d`. The stability figure of
section 2 (0, 1 or 2 moved students in 300 trials) was also measured on this synthetic index.

If the missing `es_en` train file ever arrives, a NEW version `v2` and an ADR are required;
`v1` is never re-drawn.