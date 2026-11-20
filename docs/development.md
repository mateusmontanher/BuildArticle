# Development guide

Audience: anyone changing code, config or docs in this repository. M0 is the foundation
milestone; read "What M0 must not implement" before adding code.

## Workflow

1. `uv sync` (creates `.venv` from the tracked `uv.lock`).
2. Make a small change. Config values go in `configs/default.toml`, structure and rules in
   `src/buildarticle/config/schema.py`, contracts in `src/buildarticle/schemas/`.
3. Add or update tests next to the change. Every invariant needs a failing case.
4. Run the four checks below until clean.
5. Update the docs that mention the change (see "Docs to touch") and `CHANGELOG.md`.
6. A decision that changes behaviour or scope gets an ADR in `docs/adr/`.

## Commands

All commands run from the repository root.

| Purpose | Command |
| --- | --- |
| Install / refresh environment | `uv sync` |
| Tests | `uv run pytest` |
| Lint | `uv run ruff check .` |
| Format check / apply | `uv run ruff format --check .` / `uv run ruff format .` |
| Strict type check | `uv run mypy` |
| Refresh the environment snapshot | `uv run python scripts/record_environment.py` |
| Check the snapshot is current | `uv run python scripts/record_environment.py --check` (ignores the git branch/commit rows) |

Without uv: activate a venv created with `python -m venv` and run
`python -m pytest`, `python -m ruff ...`, `python -m mypy` (see the README for installation).
A lockfile change (`uv lock`, `uv add`) must be committed together with `pyproject.toml`.

## Configuration: how to add or change a value

`configs/default.toml` is the only place where an experiment constant is written. The Python
schema defines structure and consistency rules, never numbers.

1. Decide the **status group** (this is the important part):
   - `locked`: ONLY a decision the spec closes (seed, split by student, label coding and subject
     granularity, M_review, one SGD step per lesson with unregularised intercept). Changing
     one is a design change; write an ADR. "Locked" does not mean validated. If the spec
     calls a value a default, an initial setting, a proposal or provisional, it does not belong here.
   - `engineering_defaults`: values the spec calls defaults/initial settings (evaluation
     horizon H, metric settings and bands, cold-start conventions, the demo lesson shape) and
     practical choices (directories, virtual-time epoch, model identifiers and version placeholders).
   - `tunable_hyperparameters`: provisional default plus a validation grid
     (`value`, `grid`, `spec_ref`). The default must be in the grid; for a parameter without
     a spec default, omit `value`.
   - `needs_empirical_validation`: proposals not measured yet (the Y_exercise = max token
     label target and its length bands, LLM runtime, quantisation, context size, audit gates,
     H(P), H_budget). Each carries `status = "proposed_not_measured"`.
     Do not present them as results or as validated constraints.
2. Add the key to the TOML with a comment citing the spec section.
3. Add the field to the matching model in `schema.py` with a validator for any rule it
   must obey. Models are frozen and reject unknown keys, so a TOML key with no field fails loading.
4. Add tests in `tests/test_config.py`: the value is present, plus one invalid variant that is rejected.
5. Update `docs/traceability.md` if the value implements a spec requirement.

Keep the evaluation horizon (`engineering_defaults.evaluation_horizon`,
`needs_empirical_validation.h_of_p`) and the lesson size (`locked.lesson_structure.m_review`;
demo-only slots in `engineering_defaults.demo_lesson_structure`) in separate tables with
disjoint field names. The spec is explicit: H is not M (H0 = 5 and M_review = 5 coincide
numerically but are different settings). Never reuse one constant for both. The demo lesson
size is `ProjectConfig.demo_slots_per_lesson` (locked `m_review` plus demo `m_intro`); it applies
to the demo platform only.

`ProjectConfig.config_hash()` is a SHA-256 of the canonical JSON of the validated content.
It is independent of TOML comments and formatting, and changes when any value changes. Runs
should store it (it is what `ModelRun` config snapshots refer to).

`load_config()` without arguments reads `configs/default.toml` relative to the source
checkout. This works only from a checkout or an editable install (`uv sync`,
`pip install -e .`); `configs/` is not packaged in the wheel. Elsewhere it raises
`FileNotFoundError` with a message saying so; pass an explicit path to `load_config(path)`.

## Adding a schema (contract)

Contracts live in `src/buildarticle/schemas/` and are owned by the domain-contracts work
(see `docs/schemas.md`). Rules: frozen pydantic models, `extra="forbid"`, timezone-aware
datetimes, stable IDs validated by a documented pattern, observed events kept separate from
predictions, model state never part of the factual history. Add valid and invalid tests
with small synthetic fixtures only.

## Conventions

- Code, identifiers and docstrings in English; docs in English (Portuguese spec terms may be quoted).
- Small, typed, boring code. `mypy --strict` and the pydantic plugin must stay clean.
- Line length 100, ruff rules E, F, I, UP, B, SIM.
- No duplicated constants: read from the config.
- No network access, no randomness without a seed from the config.
- Never commit datasets, model files, checkpoints or secrets (`.gitignore` covers them).
- Spec conflicts go to `docs/spec-conflicts.md`; do not rewrite the spec. The newest explicit
  decision wins (see the precedence rule in `docs/assumptions.md` and the ADRs).
- Keep historical alternatives (spec 12.4-12.7) as history; they are not selected.

## What M0 must not implement

- SLAM/STAPLE download or processing.
- Logistic regression, Q selection, SGD personalisation, K-Means.
- The Transformer, Qwen or any LLM runtime.
- Evaluation pipeline, metrics, `H(P)` computation.
- UI, simulator, event store, replay engine, curriculum logic.
- Network services, databases, queues, cloud.

The placeholder packages (`data`, `evaluation`, `curriculum`, `platform`, `models/*`) stay
docstring-only until their milestone (see [structure.md](structure.md)).

## Open items recorded for later milestones

- **H(P) rounding (M2).** The spec writes `round(...)`; Python's built-in `round()` uses
  banker's rounding (half to even). Whether ties (for example `5*(2P-1)^2` exactly at .5)
  must round half up is undecided. The config only records `rounding = "round_as_in_spec"`;
  M2 must decide and test it explicitly.
- **LLM checkpoint, runtime version and context fit** are placeholders until measured.
- **`Jev`** (fallback labelling classifier) is undefined in the spec (`docs/spec-conflicts.md`, SC-12).
- **Python version.** `.python-version` pins 3.12 for uv; the package supports 3.11+. CI for
  3.11 does not exist yet.

## Docs to touch

| Change | Update |
| --- | --- |
| Config value | `configs/default.toml`, `tests/test_config.py`, `docs/traceability.md`, `CHANGELOG.md` |
| Schema | `docs/schemas.md`, `docs/traceability.md`, ADR if semantics change |
| Dependency | `pyproject.toml`, `uv.lock`, `docs/environment-snapshot.md` (rerun the script), `CHANGELOG.md` |
| Module boundary | `docs/structure.md` |

## Windows notes

- Shells: PowerShell and Git Bash both work. Use forward or backward slashes consistently
  inside one command; activate pip venvs with `.venv\Scripts\activate`.
- Line endings are normalised to LF by `.gitattributes`; if an editor writes CRLF, git
  converts on commit. PowerShell 5.1 `Set-Content -Encoding utf8` adds a BOM; prefer your
  editor or `ruff format` for files that tools parse.
- Long paths: keep the checkout path short; some Windows setups limit paths to 260 chars.
- `uv run` is the supported entry point; it does not need the venv activated.
- The detected GPU is recorded in the snapshot only for information; M0 uses no GPU.
