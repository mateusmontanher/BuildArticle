# Changelog

All notable changes to this project are documented here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/); versions are not released yet.

## [Unreleased]

### Added (M0 - foundation)

- Project skeleton: `src/buildarticle` package (src layout) with docstring-only module
  placeholders for `data`, `evaluation`, `curriculum`, `platform` and `models/{classical,transformer,llm}`.
- Reproducible environment: `pyproject.toml`, `.python-version`, tracked `uv.lock`; pytest, ruff and strict mypy.
- Central configuration: `configs/default.toml` plus the frozen, validated
  `buildarticle.config` package (`load_config`, `ProjectConfig.config_hash`), grouped by status
  (`locked`, `engineering_defaults`, `tunable_hyperparameters`, `needs_empirical_validation`);
  `tests/test_config.py`. `locked` holds only decisions the spec closes (seed, split, label
  coding, `m_review`, one SGD step per lesson); defaults such as the evaluation horizon, metric
  settings, cold-start conventions and the demo lesson shape are `engineering_defaults`; the
  `Y_exercise` target and its length bands are `needs_empirical_validation`. `load_config()`
  reports an explicit error when the default file is not found outside a source checkout.
- Event/data contracts in `buildarticle.schemas` with tests (see `docs/schemas.md`).
- Documentation: README, `docs/development.md`, `docs/structure.md`, `docs/environment.md`,
  `docs/traceability.md`, `docs/assumptions.md`, `docs/spec-conflicts.md` and ADRs under `docs/adr/`.
- `scripts/record_environment.py` and the generated `docs/environment-snapshot.md`.
- Data policy: `data/README.md`, `data/manifest.md` (template; no data stored), `.gitignore`, `.gitattributes`.

### Not included in M0 (by design)

No SLAM/STAPLE download or processing, no model training (logistic regression, Q, SGD,
Transformer, Qwen), no evaluation metrics or pipeline, no UI, simulator, event store or
curriculum logic.
