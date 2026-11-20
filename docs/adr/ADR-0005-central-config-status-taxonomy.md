# ADR-0005: Central config with a status taxonomy

Status: Accepted (M0)

## Context

The roadmap requires one central, reproducible config that separates defaults from validated
hyperparameters. The spec says its §11 values are provisional hypotheses and engineering
defaults, not values found by experiments on SLAM, and that tuning happens only on training and
validation data, frozen before the final test. Mixing closed design decisions with unvalidated
numbers in one flat file would hide that difference. QA (MAJ-1) found an earlier placement that
put values the spec calls provisional under `locked`; this ADR records the corrected placement.

## Decision

One versioned file, `configs/default.toml`, loaded and validated by `buildarticle.config`
(frozen models, unknown fields rejected, a schema version field, a deterministic `config_hash()`).
Values are grouped by status, and the status is visible in the structure and in the docs.

| Status | Meaning | Contents (spec basis) |
| --- | --- | --- |
| `locked` | Closed design decision. Changing it is a design change that needs a new decision record. It does not mean the value was validated | seed 20261119 (§11.2); student split 70/20/10 with disjoint students, stratified by language track (§6, §11.2); label coding 1 error, 0 correct, subject granularity (§2, §4); `m_review` = 5 (§4, §8); `online_update`: one SGD step per lesson, intercept not regularised (§4.2, §11.3) |
| `engineering_defaults` | Initial or practical settings the spec calls defaults, or that have no scientific content | evaluation horizons (primary 1, control 5, secondary set; §6, §11.1); metrics and uncertainty settings (§11.3); cold-start conventions (§11.2); demo lesson structure (`m_intro`, sessions, lessons per session, lessons per virtual day; §14.2); directories; virtual-clock epoch; model identifiers |
| `tunable_hyperparameters` | Provisional values with a validation grid in the spec, or a hypothesis to tune | m, h, C, eta, lambda, beta and their grids (§4.1, §11.2, §11.3); Transformer sizes (§12.3, §12.8.2; AI-assisted) |
| `needs_empirical_validation` | Hypothesis or unmeasured proposal | the `Y_exercise = max(token labels)` rule and its token-length bands (§2, §11.2: bias still to be tested); H(P) parameters and the H_budget rule (§11.1); all LLM settings (§13); tag-audit gates (§11.2) |

Even `locked` values stay subject to the §11 callout where the spec says so; "locked" never
means "validated". The placement actually implemented is in `configs/default.toml` and
`docs/development.md`; this table is the intent. Each constant is defined once. The config also
carries identifiers and unversioned placeholders for model families. Classifier names (including
the fallback "Jev") are free strings in the TOML, not literals in code.

## Consequences

- A reader can see which numbers are decisions and which are guesses.
- Changing a `needs_empirical_validation` value later is routine; moving anything out of that
  group requires evidence, which M0 does not have.
- Group names are part of the config hash, so a later move changes the hash. Move values before
  any run records a hash.
- The config hash lets a future run record exactly which settings it used (ModelRun config
  snapshot).
- Fields that depend on measurement (LLM checkpoint, hardware) stay placeholders (A-26, A-27).

## Spec refs

§11 callout and §11.1-11.3, §4.1 (beta), §4.2, §6, §8, §13.2, §14.2, §14.7, roadmap M0 (config).
