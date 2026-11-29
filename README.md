# BuildArticle

Research codebase for the article *Do We Really Need LLMs for Personalized Learning? A
Longitudinal Evaluation of Classical ML, Transformers, and LLMs.* It compares three
independent architectures that predict, per subject, a student's probability of error on
future questions, and evaluates them with the same longitudinal (prequential) protocol.

**Status: M1 data engineering is PARTIAL - no models yet.** M0 delivered the reproducible
environment, the central configuration and the event/data contracts. M1 added the source
inventory (Gate A), the SLAM 2018 parser and chronological student histories, taxonomy v1 with a
rule-based annotator, the tag audit (Gate B), a frozen student-disjoint 70/20/10 split, and a
separate STAPLE en_pt question bank. Two limits matter:

- **Gate B was NOT MET** (micro-F1 0.870 against a target of 0.90). The reviews were done by AI
  agents, not humans, so every tag is **provisional**.
- **The `es_en` train file is missing** from the downloaded SLAM folder, so `es_en` histories are
  incomplete.

No model is trained, no evaluation is implemented, and there is no GPU or UI code yet. The raw
datasets are never committed. See [data/manifest.md](data/manifest.md) and
[docs/data-sources.md](docs/data-sources.md).

## Data tooling (M1)

```powershell
uv run python -m buildarticle.data --help      # inventory, slam-*, taxonomy-*, splits-*, staple-prepare
```

Source files are read from `datasets/` (read-only, git-ignored); outputs go to `data/interim/`
and `data/processed/` (git-ignored), with small evidence under `data/manifests/` and
`data/reports/`. Pipeline notes: [docs/slam-processing.md](docs/slam-processing.md),
[docs/taxonomy.md](docs/taxonomy.md), [docs/splits.md](docs/splits.md).

## The three architectures (planned, not implemented yet)

**Classical ML (`classical_p_q`).** A global logistic regression over four per-subject features
`[alpha, E*, V, T]` gives the error risk P; one SGD step per lesson personalises it. The vector is
frozen by the C1 closure (ADR-0023, `buildarticle.data.c1.contract`). The historical fifth
feature R (lesson variation of alpha) is removed from the active architecture: no training
position can compute it without certified lesson boundaries. The C2 closure materialized the
training dataset of P (restricted, local; `buildarticle.data.c2`, `docs/c2_closure_ptbr.md`).
Training itself has not started and needs separate authorization.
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
- [data/README.md](data/README.md) and [data/manifest.md](data/manifest.md) - data policy and the M1 source manifest
- [docs/data-sources.md](docs/data-sources.md), [docs/slam-processing.md](docs/slam-processing.md),
  [docs/taxonomy.md](docs/taxonomy.md), [docs/splits.md](docs/splits.md) - M1 data documentation
- [docs/qa-report-m1.md](docs/qa-report-m1.md) - independent M1 QA
- [CHANGELOG.md](CHANGELOG.md)
