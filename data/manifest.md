# Data manifest

Status: **M0 - no data is stored, downloaded or processed.** This file is a template that
M1 fills in when the sources are actually retrieved. Do not mark a field as verified until
it has been checked against the source.

## Rules

- Raw data is **never committed** to this repository (`data/raw/`, `data/processed/` and
  `data/external/` are git-ignored).
- Every dataset gets one entry below before it is used, with a checksum of what was retrieved.
- Licence and redistribution status are **not assumed**. "To be verified in M1" means that
  nobody has checked yet; it is not a permission.
- Derived tables record their source entry, the code version (git commit) and the config
  hash (`ProjectConfig.config_hash()`).

## Sources

| Source | Role in the project (spec) | URL |
| --- | --- | --- |
| Duolingo SLAM 2018 | Student trajectories to train and evaluate P and the comparison models (tracks en_es, es_en, fr_en); spec section 2 | https://sharedtask.duolingo.com/2018.html |
| Duolingo STAPLE 2020 | Prompt bank and accepted translations (notably en_pt) for the demo platform; no comparable individual histories; spec section 2 | https://sharedtask.duolingo.com/ |

## Entry template (one per retrieved dataset)

| Field | SLAM 2018 | STAPLE 2020 |
| --- | --- | --- |
| Retrieved on | not retrieved (M1) | not retrieved (M1) |
| Exact version / file names | to be recorded in M1 | to be recorded in M1 |
| SHA-256 of each file | to be recorded in M1 | to be recorded in M1 |
| Local path | `data/raw/...` (ignored) | `data/raw/...` (ignored) |
| Licence | to be verified in M1 (do not assume) | to be verified in M1 (do not assume) |
| Redistribution allowed | to be verified in M1 (do not assume) | to be verified in M1 (do not assume) |
| Known limitations | official split is temporal, not our 70/20/10 by student; no concept tags | no individual histories; translation weights are not error probabilities |
| Processing code and config hash | not applicable in M0 | not applicable in M0 |
