# Longitudinal two-profile pilot — workstream brief (coordinator-owned)

Status: L1 implementation brief, contracts `lp-contracts-v1`
(`src/buildarticle/longitudinal/contracts.py`). Base commit `f3c397639d290a52d99205ebe626b34bd0f076ce`.
Canonical protocol: Notion "Longitudinal Model Comparison — Controlled Two-Profile Pilot"
(summarised below; the coordinator holds the full text).

## Non-negotiable rules for every workstream agent

1. Edit ONLY the files you own (table below). Never edit `contracts.py`, another stream's files,
   `pyproject.toml`, `uv.lock`, or anything under `runs/p-*`, `data/manifests/` (read-only).
   Need a contract change? Stop and report it under "Interface changes requested".
2. No git commits, no branch/worktree creation, no pushes (the coordinator commits per stream).
3. No paid or external-processing calls (Jev, OpenRouter, Anthropic). Read-only public metadata
   GETs that send no project data are allowed only where your brief says so. Use mock transports.
4. Shell: PowerShell only (the Bash tool is broken). Python: `.venv\Scripts\python.exe`.
   Never round-trip UTF-8 files through PowerShell Get-Content/Set-Content; use Write/Edit tools.
   Disk is tight (~2 GB free): no large files, no copies of the SQLite stores, no new venvs.
5. Quality gate for your own files: `.venv\Scripts\python.exe -m pytest tests/longitudinal/<yours> -q`,
   `.venv\Scripts\python.exe -m mypy <your files>` (strict, from pyproject), `ruff check` + `ruff format`.
   Do not run the whole repository test suite (other streams are editing concurrently).
6. Do not change scientific methodology silently. Anything that is a researcher decision goes in
   your report as `DECISION NEEDED` with a recommendation — never presented as approved.
7. Restricted data (STAPLE accepted answers, SLAM-derived values) stays under `runs/` (git-ignored).
   Tracked fixtures must be synthetic.

## Scientific invariants (from the protocol)

- Three competitors P (frozen logistic regression), Jev, Qwen (~9B). No ensembles, voting,
  meta-models, Q policy, adaptive selection, P retraining or online P in the primary comparison.
- One shared public history per trajectory; identical immutable snapshot for all three per day.
  Snapshot for day d holds only events of days < d.
- Exogenous subject sampling, independent of predictions/outcomes/metrics. Proposed: 4 distinct
  subjects × 2 exercises = 8 exercises per lesson; 1 lesson per simulated day; 50 days.
- Functional output: `ordered_subject_ids` (highest risk first, tie-break ascending id).
  Probabilities kept internally only when semantics are probabilistic; ordinal never converted.
- Target: error on an eligible exercise of subject s in the next lesson, predicted before the
  lesson. Two exercises of the same subject share the same pre-lesson prediction.
- Outcome: exercise-level correctness from the frozen accepted-answer correction contract.
  Not assessable ≠ correct (y = None).
- Simulator (frontier model, Haiku) is blind to predictors; private state never reaches them.
- Durations are SIMULATED.

## Execution design (coordinator proposal)

Decoupled two-phase execution (explicitly allowed by the protocol, section 4.6):

1. **Generation**: the simulator produces each trajectory day by day (state → lesson → correction →
   append to the public history). Trajectory is sealed (SHA-256) before any predictor runs.
2. **Prequential replay**: for every day d, a `HistoryAccess` object exposes only the prefix
   (days < d) as a `HistorySnapshot`; P/Jev/Qwen run concurrently on the same snapshot; the
   prediction records are persisted (commit barrier) before the day's outcomes are associated.

The engine must also support an interleaved live mode (predict → persist → simulate → correct →
append) on deterministic fixtures, so QA can prove both modes give identical artifacts.

Haiku as simulator is driven by Claude Code subagents (subscription route), so the generation
phase uses a file-based `ExternalFileSimulator`: the harness writes `dNN_request.json`; a subagent
writes `dNN_response.json`; the harness validates, corrects, updates and advances.

Timestamps: lesson of day d starts at `(d-1)*86400 + 32400` s; attempts within a lesson are
sequential, `t_seconds` advances by the rounded simulated duration (+ a fixed 5 s gap).

## Run directory convention (git-ignored, restricted)

```
runs/longitudinal-pilot-v1/
  schedule/            schedule_v1.json (+ fingerprint)
  bank/                eligible bank snapshot + inventory (restricted)
  simulator/<tid>/     dNN_request.json, dNN_response.json, state_dNN.json
  trajectories/<tid>/  events.jsonl, seal.json
  predictions/<MODEL>/<tid>.jsonl   one PredictionRecord per line (append-only)
  raw/<MODEL>/          raw provider responses (sha-addressed)
  ledger/usage.jsonl    UsageRecord lines; ledger/budget.json
  evaluation/          associations.jsonl, metrics.json
  manifests/           freeze + seals
```

JSON: `contracts.canonical_json`; every artifact listed with SHA-256 in a manifest.

## Ownership

| Stream | Files owned | Tests |
|---|---|---|
| W1 STAPLE + retrieval + sampling + correction | `longitudinal/staple.py`, `longitudinal/sampler.py`, `longitudinal/correction.py`, `scripts/lp_staple_inventory.py`, `configs/longitudinal/sampling_v1.json` | `tests/longitudinal/test_w1_*.py` |
| W2 simulator + profiles | `longitudinal/simulator/*.py`, `configs/longitudinal/profiles_v1.json`, `configs/longitudinal/simulator_prompt_v1.md`, `.claude/agents/lp-student-simulator.md` | `tests/longitudinal/test_w2_*.py` |
| W3 P adapter | `longitudinal/adapters/p_adapter.py`, `scripts/lp_p_verify.py` | `tests/longitudinal/test_w3_*.py` |
| W4 Jev adapter | `longitudinal/adapters/jev_adapter.py` | `tests/longitudinal/test_w4_*.py` |
| W5 Qwen adapter | `longitudinal/adapters/qwen_adapter.py` | `tests/longitudinal/test_w5_*.py` |
| W6+W8 engine, history store, ledger | `longitudinal/history.py`, `longitudinal/engine.py`, `longitudinal/ledger.py`, `longitudinal/mock_providers.py`, `scripts/lp_run.py` | `tests/longitudinal/test_w6_*.py`, `test_w8_*.py` |
| W7 evaluation | `longitudinal/evaluation.py`, `longitudinal/figures.py`, `scripts/lp_evaluate.py` | `tests/longitudinal/test_w7_*.py` |
| W9 independent QA | `scripts/lp_independent_qa.py`, `tests/longitudinal/test_w9_*.py` | (after integration) |
| Coordinator | `longitudinal/contracts.py`, `docs/longitudinal/*`, manifests, bundle | — |

## Report format (every agent)

Workstream id · files owned · dependencies · implemented functionality · tests (command + result)
· artifacts · commit hash (N/A — coordinator commits) · blocking issues · interface changes
requested · DECISION NEEDED items with recommendation.
