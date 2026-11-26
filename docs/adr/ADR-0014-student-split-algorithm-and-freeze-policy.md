# ADR-0014: Student-level split algorithm, group policy, privacy and freeze policy

Status: Accepted (M1)

## Context

Spec 6 and 11.2 fix a 70/20/10 split BY STUDENT with seed `20261119`, the composition per language
track (`en_es`, `es_en`, `fr_en`) preserved and every student in exactly one set, and say that the
official SLAM challenge split is temporal and not equivalent to ours. Facts from Gate A
(`docs/data-sources.md`, `data/reports/source-audit.md`): the official train/dev/test files are
chronological slices of the SAME users; two raw user ids occur in both `es_en` and `fr_en`;
`es_en` has no train file (histories start mid-course). The project `student_id` is a REVERSIBLE
re-encoding of the raw pseudonymous user id (ADR-0011).

## Decision

1. **Unit and key.** The unit is the student (one row per `(user, track)`), grouped by
   `group_key = sha256("buildarticle.split.group.v1|" + user_key)[:32]` where `user_key` is the
   SHA-256 of the raw user id alone. All rows of one group go to ONE split (conservative: it is
   unknown whether an id shared by two tracks is one person). All official partitions of a student
   follow the student; the official partition stays event metadata.
2. **Algorithm `hash-largest-remainder` v1.** Stratum = track (configuration order); a group's
   primary stratum is its first track in that order. Within a stratum, groups are ordered by
   `sha256("{seed}|buildarticle.split.v1|{group_key}")`; quotas by the largest-remainder method on
   exact rationals (ties: train, validation, test); first `q_train` to train, then validation, then
   test. Seed, fractions and tracks come from `load_config()` only.
3. **Inputs of the assignment are IDs and strata only.** The function `assign_splits(keys, params)`
   accepts `(student_ref, track, group_key)` and `(seed, fractions, tracks)`. No label, outcome,
   history length, day or performance statistic can reach it (type-level and tested).
4. **Stability is a policy, not a theorem.** The result depends on the complete set of groups of
   each stratum. A split is therefore bound to its inputs (`source_tree_sha256`,
   `input_keys_sha256`, `parameters_sha256`, `config_hash` recorded in `split-v1.json`) and is
   FROZEN after generation. Any change of inputs (notably the arrival of `es_en` train), seed or
   fractions requires a new split version (`v2`) and a new ADR. `splits-build` refuses to replace a
   different existing version unless `--force`; the validator fails on a changed source tree,
   keys digest or split parameters and only warns on a changed whole-configuration hash.
5. **Privacy.** Tracked files contain no raw user id, no `user_key` and no `student_id`; the CSV
   uses `student_ref = sha256("buildarticle.split.student.v1|" + student_id)[:32]` and `group_key`.
   `split_of(student_id)` hashes the id, so no private lookup table exists or is needed.
6. **`es_en`** students are assigned like all others but flagged `history_complete = false` in the
   CSV, the manifest and the report; estimates of alpha, `E*` and n-bands on them are biased.
7. **Reporting.** The coverage report is descriptive, produced after the split is frozen; outcome
   rates enter only through a separate function that runs afterwards and never feeds back.

## Alternatives considered

- Random shuffle with `random.Random(seed)`: depends on the interpreter's generator and on the
  input order; a pure hash order is portable and independent of input order.
- Quota by plain rounding (`round(0.7 * M)`): the three counts need not sum to `M`; Hamilton does.
- Splitting `user_key` groups per track (one person in two splits): would put the same pseudonym
  in train and test; rejected as leakage-prone.
- Excluding the two shared ids: removes real students on a guess; allocating them once is neutral.
- Tracking `student_id` in the CSV: publishes a reversible raw-id encoding; rejected.
- Using the official SLAM partitions as the split: temporal slices of the same users, not
  student-disjoint; rejected (spec 11.2).

## Consequences

- Reproducible byte for byte; shuffled input and re-runs give the same CSV; a different seed gives a
  different assignment.
- Per-track composition is exact at group level; student rows of `fr_en` can differ from the exact
  quota by the number of shared ids that follow an `es_en` group (at most 2 on the Gate A data).
- The split cannot be improved or repaired in place; a better future dataset means `v2`.
- Strata with fewer than about 10 groups can leave a split empty (documented; not the case here).

## Still open

- Whether the two shared ids are the same person is unknowable from the files.
- Real-run result: `split-v1` generated on the real index (4,515 / 1,289 / 644 students, both shared
  persons in train); counts and digests are in `docs/splits.md` section 8. The check on the final
  `StudentEvent` files was run after assembly (17 checks, 0 errors, 1,619,729 events, 6,448
  students, none in several splits; `docs/splits.md` section 8).

## Spec refs

Spec 6, 11.2; roadmap M1 deliverable 4 and DoD; `docs/assumptions.md` A-20; ADR-0008, ADR-0009,
ADR-0011.

## Amendments

- 2026-11-26 (C0.6.4 G5.2-R, researcher Gate 1): clarified for C0.6.4 by
  [ADR-0022](ADR-0022-c064-student-disjoint-longitudinal-benchmark.md). `split-v1` is unchanged and
  is the primary and only experimental partition of C0.6.4 (Policy B); decision 1 is confirmed: the
  provider `dev`/`test` events of project-train students are training events and the provider
  partition (`original_split`) is provenance metadata, never used for assignment, with no mandatory
  stratified reporting or sensitivity run. ADR-0022 also amends the interpretation of G1 contract
  section 9.3 and records protocol `c064-partition-protocol-v1`
  (`data/manifests/c064_g52r_partition_protocol_v1.json`).
