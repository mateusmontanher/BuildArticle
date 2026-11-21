# ADR-0008: Canonical source selection and duplicate policy

Status: Accepted (M1)

## Context

The researcher's download (`datasets/`, 112 files, 1.166 GiB) mixes two datasets and several
releases. The inventory (`docs/data-sources.md`, `data/reports/source-audit.md`) found 20 groups of
byte-identical files (all STAPLE: `staple-2020-train/` duplicates the train gold and train
prediction files of `staple-2020/`; `staple-2020-dev-blind/` and `staple-2020-test-blind/`
duplicate its prediction files), 28 macOS AppleDouble `._*` files, no content duplicate (different
bytes, same normalised content) and no archive. The roadmap says deduplication is a traceable
data-processing decision, never filesystem cleanup; repeated student attempts are legitimate
observations; official partitions are never silently merged or discarded; no join between SLAM and
STAPLE exists.

## Decision

1. **Taxonomy** (researcher): `EXACT_FILE_DUPLICATE` (same SHA-256; empty files and junk are not
   grouped), `EXACT_CONTENT_DUPLICATE` (different bytes, same `normalised-content-v1` digest: UTF-8
   BOM removed, `\r` dropped, trailing spaces and tabs removed per line, trailing blank lines
   dropped, final `\n`), `POTENTIAL_RECORD_OVERLAP` (records or ids found in several files,
   quantified by hash, never merged), `LEGITIMATE_REPEATED_INTERACTION` (same user and same exercise
   sentence at a different `days`, quantified only), `AMBIGUOUS` (same user, same sentence, same
   `days`, and in particular identical record signatures; kept and quantified).
2. **Canonical file per file-level group**, a pure function of the inventory (no input-order or
   filesystem-order dependence; shuffle-stability is tested). Preference order, first difference
   wins: (P1) a loose file over an archive member; (P2) the canonical text form (no BOM, no CRLF);
   (P3) the release directory that is **complete**, meaning the one covering the most distinct
   `(family, track, partition, role)` cells among data files (`staple-2020/` covers 30 cells,
   `staple-2020-train/` 10, each blind directory 10); (P4) the shallower path; (P5) the shorter
   path; (P6) the lexicographically smaller path. Evidence behind P3: the full release is the only
   directory that contains train, dev and test gold for all five language pairs, so choosing it
   keeps one directory as the provenance anchor for all STAPLE files instead of mixing three.
3. **Exclusion is metadata only.** Non-canonical members get status `EXCLUDE_DUPLICATE` with
   `excluded_as_duplicate_of` and the group id in `canonical-sources.json`; chains (an exact-group
   representative that loses a content group) are resolved to the final canonical. Nothing is
   moved, renamed or deleted (ADR-0009).
4. **Record-level classes never remove records.** `POTENTIAL_RECORD_OVERLAP`,
   `LEGITIMATE_REPEATED_INTERACTION` and `AMBIGUOUS` are counted in `source-profile.json`. Repeats
   of the same sentence by the same user are observations (the realistic learning signal), and
   exercises with an identical record signature are kept and reported until the researcher decides.
5. **Junk and scope.** `._*` files are `EXCLUDE_JUNK` only if empty or if they start with the
   AppleDouble magic `00 05 16 07`; an unverified `._*` file stays `NOT_NEEDED` and is listed for
   review. Required cells come from the config (`locked.split.language_tracks` x train/dev/test, plus
   `.key` for dev/test) and from the STAPLE tracks requested for the question bank (default
   `en_pt`, spec section 2). A required cell with no file is a `MISSING_REQUIRED` entry with the
   expected file name and any AppleDouble companion as evidence. Other STAPLE pairs, blind prompt
   files, baseline predictions, scripts and documents are `NOT_NEEDED` with a recorded reason (they
   stay hashed for provenance).

## Consequences

- Downstream code reads `canonical-sources.json`, never globs the folder, and verifies SHA-256.
- 160,993,514 duplicated bytes are not ingested twice; the same decision is reproducible by rerun.
- Same sentences practised by many users are content overlap, not leakage: leakage control stays at
  the student level (spec 11.2).
- **Still open** (not decided here): whether to obtain `es_en.slam.20190204.train` (lead); what to do
  with exercises that have an identical record signature (13 to 1,832 per file; kept for now); whether the 2 user ids shared by `es_en` and `fr_en` mean one person (unknowable);
  whether other STAPLE pairs are ever needed; the STAPLE licence. `normalised-content-v1` and the
  completeness rule are engineering choices and can be superseded by a new ADR.

## Spec refs

Spec 2 (no join between SLAM and STAPLE; question bank from STAPLE en_pt; audit before use),
11.2 (official split is temporal; sort by time, session, exercise and stable id; no silent
duplication of examples), roadmap M1 (manifests, duplication tests, repeated attempts are not
duplicates).
