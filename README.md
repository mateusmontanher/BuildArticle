# BuildArticle

Research codebase for the article *Do We Really Need LLMs for Personalized Learning? A
Longitudinal Evaluation of Classical ML, Transformers, and LLMs.* It compares three
independent architectures that predict, per subject, a student's probability of error on
future questions, and evaluates them with the same longitudinal (prequential) protocol.

**Status: M0 foundation only - no models, no data.** M0 delivers the reproducible
environment, the central configuration, the event/data contracts (schemas) with tests,
and the documentation that links code, config and specification. No dataset is
downloaded, no model is trained, no evaluation is implemented, and there is no GPU or UI
code yet.

## The three architectures (planned, not implemented in M0)

**Classical ML (`classical_p_q`).** A global logistic regression over five per-subject features
`[alpha, E*, T, V, R]` gives the error risk P; one SGD step per lesson personalises it.
Questions are chosen by `Q(c,k) = P_c / (1 + beta*k)`.

**Transformer knowledge tracing (`transformer_kt`).** A small causal Transformer reads the
student's recent event history (no text, no LLM) and outputs a per-subject error probability.
It reuses the same external selection policy but never calls P.

**LLM (`llm_qwen3_4b`).** A local, quantised Qwen3-4B receives a compact serialised history
and returns JSON scores in [0, 1] per subject. Weights are frozen; runtime, quantisation
and context size are proposals that still need empirical validation.

Each architecture keeps its own model state. The factual event history is shared and
never mixed with model state.

## Install

Requires Python 3.11+ (`.python-version` pins 3.12 for `uv`).

With [uv](https://docs.astral.sh/uv/) (recommended; uses the tracked `uv.lock`):

```powershell
uv sync
```

Alternative without uv (needs pip 25.1+ for dependency groups):

```powershell
python -m venv .venv
.venv\Scripts\activate          # Linux/macOS: source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -e . --group dev
```

If your pip does not support `--group`, use `python -m pip install -e .` followed by
`python -m pip install pytest ruff mypy`. The pip route does not use `uv.lock`, so versions
may differ from the locked ones.

## Test, lint, type-check

```powershell
uv run pytest                  # tests
uv run ruff check .            # lint
uv run ruff format --check .   # formatting (use `uv run ruff format .` to apply)
uv run mypy                    # strict type check (src and tests)
```

Without uv, run the same commands as `python -m pytest`, `python -m ruff ...`,
`python -m mypy` inside the activated environment.

## Configuration

All constants live in [`configs/default.toml`](configs/default.toml) and are loaded with
`buildarticle.config.load_config()`. They are grouped by status: `locked` (only decisions the
spec closes), `engineering_defaults`, `tunable_hyperparameters`, `needs_empirical_validation`.
`ProjectConfig.config_hash()` identifies a configuration reproducibly. The default path works
from a source checkout or editable install only (`configs/` is not packaged); otherwise pass a
path: `load_config("configs/default.toml")`.

```python
from buildarticle.config import load_config

cfg = load_config()
cfg.locked.reproducibility.seed  # 20261119
cfg.config_hash()  # stable sha256 of the validated content
```

## Documentation

- [docs/development.md](docs/development.md) - workflow, commands, conventions, what M0 must not implement
- [docs/structure.md](docs/structure.md) - module boundaries and the milestone that fills each
- [docs/environment.md](docs/environment.md) and [docs/environment-snapshot.md](docs/environment-snapshot.md) - environment record
- [docs/schemas.md](docs/schemas.md) - event and data contracts
- [docs/traceability.md](docs/traceability.md) - specification to code, config and tests
- [docs/assumptions.md](docs/assumptions.md) and [docs/spec-conflicts.md](docs/spec-conflicts.md)
- [docs/adr/](docs/adr/README.md) - architecture decision records
- [data/README.md](data/README.md) and [data/manifest.md](data/manifest.md) - data policy (no data in M0)
- [CHANGELOG.md](CHANGELOG.md)
