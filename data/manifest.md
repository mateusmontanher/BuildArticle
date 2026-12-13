# Data manifest

Status: **M1 - sources inspected, SLAM processed, taxonomy v1 provisional, split v1 frozen.**
Gate B (tag audit) was **NOT MET**, so every annotation is provisional. The `es_en` train file is
missing from the source folder, so `es_en` is a history-incomplete track. Per-file checksums
live in `data/manifests/source-inventory.json` / `.csv` (not duplicated here).

## Rules

- Raw data is **never committed** to this repository. `/datasets/` (the researcher's download
  folder; read-only, never modified), `data/raw/`, `data/interim/`, `data/processed/` and
  `data/external/` are git-ignored. Tracked evidence is small: manifests, reports, the taxonomy,
  review files and the split assignment table (salted hashes only; no raw user ids).
- Every dataset has one entry below, with the checksums of what was found.
- Licence and redistribution status are **not assumed**. "Unknown" means nobody could verify it
  from the files; it is not a permission.
- Derived tables record their source entry, the code version and the config hash
  (`ProjectConfig.config_hash()`, currently `4af1afe3b4c36d371f5dd880ce875c7fe5dacda54509c400a988f9a0004fc668`).
- Deduplication is a traceable processing decision (`data/manifests/canonical-sources.json`),
  never a change to the source folder.

## Sources

| Source | Role in the project (spec) | URL |
| --- | --- | --- |
| Duolingo SLAM 2018 | Student trajectories (tracks en_es, es_en, fr_en); spec section 2 | https://sharedtask.duolingo.com/2018.html |
| Duolingo STAPLE 2020 | Prompt bank and accepted translations (en_pt); no individual histories; spec section 2 | https://sharedtask.duolingo.com/ |

## Entries (verified from the files in `datasets/`)

| Field | SLAM 2018 | STAPLE 2020 |
| --- | --- | --- |
| Retrieved on | supplied by the researcher before M1 (date not recorded in the files); inventory run is `data/manifests/source-inventory.run.json` (git-ignored) | same |
| Version / files | release `20190204`; `{en_es,es_en,fr_en}.slam.20190204.{train,dev,test}` plus `.dev.key` / `.test.key`; **`es_en` train is absent** | `staple-2020/{en_hu,en_ja,en_ko,en_pt,en_vi}` (canonical), plus `-train`, `-dev-blind`, `-test-blind` folders; only `en_pt` is used |
| SHA-256 of each file | `data/manifests/source-inventory.json` | same |
| Whole source tree digest | `e5eb42cca4189733c9120c5dd0f46d929e2eab19a024bf5ef288be33ea091225` (112 files, 24 directories, 1,251,787,185 bytes) | same tree |
| Local path | `datasets/` (read-only) | `datasets/` (read-only) |
| Licence | CC BY-NC 4.0 (`LICENSE.md` in the folder): attribution required, NonCommercial only | CC BY-NC 4.0 per public mirrors of the Dataverse record `doi:10.7910/DVN/38OJR6` (no licence text in the downloaded folder; confirm on Dataverse) |
| Redistribution | derived excerpts only with attribution (`data/taxonomy/NOTICE.md`); no raw files in git | not verified; nothing from STAPLE is tracked |
| Duplicates | 20 groups of exact duplicate files (20 redundant copies, 160,993,514 bytes), 0 content duplicates, 28 macOS `._*` junk files; all excluded by the canonical map, none deleted | same inventory |
| Known limitations | official train/dev/test are temporal slices of the SAME users; `days` is relative, not a calendar date; `time` unit undocumented; no concept tags; `es_en` has no train file (history incomplete) | no individual histories; no student identifiers; translation weights are not error probabilities |
| Processing | `docs/slam-processing.md`; code `src/buildarticle/data/slam/` | `data/reports/taxonomy-staple-compat.md`; command `staple-prepare` |

SLAM and STAPLE are **kept separate**. No student-level or exercise-level join exists between
them, and none is invented.

## Derived artefacts

Tracked (small):

| Artefact | Content |
| --- | --- |
| `data/manifests/source-inventory.{json,csv}`, `canonical-sources.json`, `source-profile.json` | Gate A inventory, canonical ingestion map, source profile |
| `data/reports/source-audit.md` | Gate A audit |
| `data/reports/slam-processing.md`, `slam-label-bias.md`, `slam-assembly-coverage.md` | SLAM processing, `Y_exercise` bias by length band, assembly coverage |
| `data/taxonomy/taxonomy-v1.json`, `pilot-sample-v1.json`, `review/*` | taxonomy v1 (33 subjects), Gate B pilot sample, blind packets, AI-assisted reviews |
| `data/reports/taxonomy-*.md` | taxonomy design, annotation coverage, Gate B verdict and error analysis, STAPLE compatibility |
| `data/manifests/split-v1.{json,csv}`, `data/reports/split-coverage.md` | frozen student-disjoint 70/20/10 split (seed 20261119) |

Git-ignored (regenerable; reproduce with the commands in `docs/slam-processing.md`):

| Artefact | Notes |
| --- | --- |
| `data/interim/slam/{exercises,items,students.jsonl.gz,manifest.json}` | parsed SLAM tables |
| `data/processed/taxonomy/annotations.jsonl.gz` | 42,589 item rows; sha256 `e568df8f60318f8844658d64b45d5080d36aa4c8a83d6b56e4035c4eeddde9c5`; taxonomy `v1.0.0`; annotator `rule-based-ud` 1.0.0 |
| `data/processed/slam/events/*.jsonl.gz`, `unannotated/*`, `assembly-manifest.json` | 1,619,729 offline events, `annotation_status = provisional_gate_b_not_met` |
| `data/processed/staple/en_pt/questions.jsonl.gz` | untagged en_pt bank |

## Status of the research gates

- **Gate A (inventory):** done. One required source is missing (`es_en` train); it was not
  re-downloaded (the official download needs a form with personal data; see SC-16).
- **Gate B (tag audit):** **NOT MET** (micro-F1 0.870 against reviewer A, gate 0.90; exact match
  0.427, gate 0.80). Reviews were done by AI agents: AI-assisted, **not** human ground truth.
  Blindness could not be machine-verified. 13 of 33 subjects are non-estimable. Annotations stay
  provisional until a fresh audit (v1.1) with a fresh sample and fresh reviewers.
- **Gate C (split):** `split-v1` validated (17 checks, 0 errors; 1,619,729 events, 6,448
  students, none in more than one split). Frozen; a new input needs a new version and an ADR.
- **Open for M2:** the strict-cutoff versus `days`-ties conflict (SC-14).
