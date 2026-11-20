# Repository structure and module boundaries

```
configs/default.toml        the single source of every experiment constant
src/buildarticle/
  config/                   schema, validators and loader for configs/default.toml   (M0, implemented)
  schemas/                  event and data contracts                                  (M0, implemented)
  data/                     dataset ingestion and preparation                         (M1, placeholder)
  evaluation/               prequential protocol, metrics, H and H(P) logic           (M2, placeholder)
  models/classical/         P (logistic regression) and Q selection                   (M3, placeholder)
  models/transformer/       causal-Transformer knowledge tracing                      (M4, placeholder)
  models/llm/               local Qwen3-4B runner and prompt serialisation            (M5, placeholder)
  curriculum/               curriculum manifest and lesson assembly                   (M7, placeholder)
  platform/                 demo platform and virtual-time simulator                  (M7, placeholder)
tests/                      tests mirror the package; synthetic fixtures only
docs/                       guides, traceability, ADRs, environment record
data/                       policy and manifest only; raw/processed/external are git-ignored
reports/                    generated reports (only .gitkeep tracked)
scripts/                    standalone helper scripts (environment snapshot)
```

"Placeholder" means the package contains only a docstring: M0 deliberately has no logic in
it. Later milestones fill each package; do not add logic ahead of its milestone
(see [development.md](development.md)).

## Boundaries

- `config` has no dependency on any other `buildarticle` package. Everything else may read it.
- `schemas` define what is stored and exchanged. They depend only on pydantic (and on
  nothing else in the package). They do not import `config`: Lesson, Question and events
  carry sizes and horizons as data, not as constants.
- Each model package (`classical`, `transformer`, `llm`) is independent. They share the
  factual event history from `schemas` and the external selection policy, never model state.
  Model-specific state (P personal weights, embedding caches, prompt caches) is not part
  of the history and is not interchangeable between models.
- `evaluation` consumes predictions snapshots and observed events; it never reaches into a
  model's internal state. Its horizon H is configured separately from the lesson size M.
- `data` produces `schemas` objects from external files; no other package reads raw data.
- `curriculum` and `platform` build on `schemas`, `config` and the model interfaces; nothing
  in `models` or `evaluation` imports them.

## Which milestone fills what

| Package | Fills in | Notes |
| --- | --- | --- |
| `config`, `schemas` | M0 | with tests |
| `data` | M1 | SLAM/STAPLE retrieval, licence verification, manifest entries, tag audit |
| `evaluation` | M2 | protocol, metrics, H and H(P) logic; the H(P) rounding tie rule is decided here |
| `models/classical` | M3 | P, Q, baselines |
| `models/transformer` | M4 | Transformer-only KT V1 |
| `models/llm` | M5 | Qwen3-4B; checkpoint, runtime and context fit measured first |
| `curriculum`, `platform` | M7 | Platform & Curriculum: manifest, virtual time, simulator |

The numbering follows the roadmap page (Implementation Milestones V1) and the package
docstrings. Where the roadmap differs, the roadmap wins.
