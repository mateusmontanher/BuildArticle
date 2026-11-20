# ADR-0001: Python tooling and dependency management

Status: Accepted (M0)

## Context

The roadmap asks M0 for a reproducible test environment, basic tests, lint and type checks,
and a lockfile, without GPU or UI. The spec does not prescribe a language or toolchain. The
chosen toolchain must work on a plain developer machine (the project is local, no services:
§14.1) and keep dependencies small, since M0 only defines contracts.

## Decision

- Python 3.12, pinned in `.python-version`.
- `uv` for environments and the lockfile (`uv.lock`); commands: `uv sync`, `uv run pytest`,
  `uv run ruff check .`, `uv run ruff format --check .`, `uv run mypy`.
- Project metadata in `pyproject.toml` with the `hatchling` build backend and a `src/` layout
  (package `buildarticle`).
- `ruff` for lint and formatting, `mypy` in strict mode (with the pydantic plugin), `pytest`
  for tests, all in the dev dependency group.
- `pydantic` v2 for contracts and config. Rationale: typed validation, frozen immutable models,
  `extra="forbid"` to reject unknown fields (needed so that a PredictionSnapshot cannot carry
  outcomes), a JSON schema export, and one small, widely used runtime dependency.
- No heavy ML dependency (no torch, no numpy-dependent code) in M0.

## Consequences

- One command set reproduces the environment from the lockfile.
- Contracts are validated at construction; invalid data fails early with a clear error.
- Runtime dependencies are limited to pydantic (plus whatever pydantic requires). ML libraries
  enter in M3-M5 through new ADRs.
- The config loader can use the standard library TOML reader (Python 3.11+).
- The toolchain choice is an engineering preference. It is not a research decision and is not
  traceable to a spec section.

## Spec refs

None for the choice itself. Roadmap M0 (environment, tests, lint and type checks, lockfile).
§14.1 (local, no production infrastructure).
