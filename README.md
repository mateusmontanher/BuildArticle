# Do We Really Need LLMs for Personalized Learning?

Code and reproduction protocol for a longitudinal comparison of a light classical model, simple
frequency baselines and two LLM-based predictors on the task of **ranking which grammar subjects a
language learner is most likely to get wrong in the next lesson**.

The final experiment (FSE, run `fse-100d-r2-v1`) followed 8 simulated learner trajectories over
100 days (594 lessons, 4,752 graded exercises) and, before every lesson, asked seven models for a
per-subject error-risk score. Every prediction was committed and hashed before its outcome was
read.

> **Status.** The experiment is complete and its results reproduce byte for byte from the audit
> bundle (tier 1 below). This is research code accompanying an article in preparation; it has not
> been peer reviewed. The full development history, including every abandoned approach, is on the
> [`fse-v1`](../../tree/fse-v1) branch.

## Main result

Tie-aware pairwise ranking concordance at day 100 (higher is better; 0.5 is chance), macro-averaged
over the four profile × calendar cells, on the 594 anchors common to all models.

| Model | What it is | Macro | Micro | Log loss | Brier |
|---|---|---:|---:|---:|---:|
| **P (FULL)** | Logistic regression on 4 per-subject features `[α, E*, V, T]`, trained on Duolingo SLAM, frozen | **0.5614** | **0.5696** | 0.5032 | 0.1555 |
| B2 | Per-subject error frequency, shrunk to prevalence | 0.5568 | 0.5613 | 0.4821 | 0.1537 |
| B3 | Frequency shrunk to P's frozen prior (α only) | 0.5534 | 0.5574 | 0.5113 | 0.1571 |
| DeepSeek V4.1 Flash | LLM asked for error probabilities (OpenRouter) | 0.5404 | 0.5431 | 0.4996 | 0.1551 |
| Jev 1.14 | TypeSafe "System One" model, ordinal score | 0.5165 | 0.5275 | n/a | n/a |
| B1 / B0 | Prevalence / null constant | 0.5000 | 0.5000 | 0.4789 / n/a | 0.1524 / n/a |

How to read this honestly:

- P beats both LLM predictors in every cell average, with the same sign in both replicates
  (P − DeepSeek +0.021, P − Jev +0.045).
- **P does not robustly beat the frequency baseline B2** (+0.0046, replicates of opposite sign), and
  it is worse calibrated than B1/B2.
- Only two replicates per cell: all intervals are replicate ranges, not confidence intervals. No
  significance is claimed.
- Learners are simulated (parametric profiles, answers rendered by Claude Haiku), all models see the
  same 10-day history window, and only one language pair (English → Portuguese) is used.

Full results, per-cell tables, costs, latency and limitations:
[`docs/fse/final/FINAL_SCIENTIFIC_REPORT.md`](docs/fse/final/FINAL_SCIENTIFIC_REPORT.md).

## Reproducing the results

There are three tiers. Each one starts from a frozen artifact produced by the previous one, so you
can stop at whichever level of trust you need.

| Tier | Starts from | Recomputes | Needs | Time |
|---|---|---|---|---|
| 1 | FSE audit bundle | All FSE tables, figures and `results.json`; bundle integrity | Python ≥ 3.11 + numpy | ~1 min |
| 2 | Duolingo SLAM + STAPLE raw files and the cached LLM annotations | Taxonomy, token attribution, features, P training and validation, STAPLE question bank | Full environment, several hours | hours |
| 3 | Nothing cached | Re-issues the paid model calls | Your own TypeSafe and OpenRouter keys | not byte-identical |

### Tier 1: recompute the final experiment (offline)

1. Download `FINAL_SCIENTIFIC_EXPERIMENT_AUDIT_BUNDLE.zip` and its `.sha256` sidecar.
   *Archive DOI: to be added when the bundle is published on Zenodo.*
2. Run:

   ```bash
   python -m pip install numpy
   python scripts/reproduce_fse3.py FINAL_SCIENTIFIC_EXPERIMENT_AUDIT_BUNDLE.zip
   ```

The script verifies every member hash and the credential scan, runs the bundle's own
`fse_analysis.py` on the committed predictions, and compares the outputs with the ones shipped in
the bundle. Expected last line:

```
REPRODUCED: 47 files byte-identical; results.json identical except input paths, git head and Python version
```

This was checked on Windows (original run) and on Linux. The bundle also supports deeper checks:
re-evaluating every prediction commit, re-grading every simulated answer, replaying all paid calls
from the content-addressed cache and recomputing the cost ledgers. See
[`docs/fse/final/REPRODUCTION_GUIDE.md`](docs/fse/final/REPRODUCTION_GUIDE.md) and
[`docs/fse/final/DATA_DICTIONARY.md`](docs/fse/final/DATA_DICTIONARY.md).

### Tier 2: rebuild from the raw datasets

Install the full environment ([uv](https://docs.astral.sh/uv/) recommended, it uses the tracked
`uv.lock`):

```bash
uv sync
uv run pytest      # see "Tests" below for the tests that need local artifacts
```

Download the two datasets (see [Data and licences](#data-and-licences)) into `datasets/`
(git-ignored, never modified). The pipeline then runs in this order; each stage writes a manifest
with hashes that the next stage checks.

| # | Stage | Entry points | Main output |
|---|---|---|---|
| 1 | Source inventory, SLAM parsing, student-disjoint 70/20/10 split | `python -m buildarticle.data inventory`, `slam-*`, `splits-*` | Event histories, `split-v1` |
| 2 | C0.6.4 G0–G5.2R: direction audit, `en_es` selection, shared subject taxonomy v2.1, source-only annotation, eligibility | `python -m buildarticle.data` subcommands in `src/buildarticle/data/c064/` | `data/taxonomy/c064-shared-es-en-v2.1/` |
| 3 | G6: token-level error attribution (G6.1–G6.8) | `scripts/g6_*` | Attributed event-subject outcomes |
| 4 | G7: subject eligibility and concentration (22 subjects) | `scripts/g7_*` | Eligibility masks |
| 5 | C1 / C2 / V0: feature contract, features, validation snapshots | `scripts/c1_*`, `c2_*`, `v0_*` | Model-ready matrices |
| 6 | P training, validation, online adaptation, reserved test | `scripts/p_train.py`, `p_science.py`, `p_experimental*.py`, `p_reserved_*.py` | `runs/p-m2m3-final-v1/model.json` |
| 7 | STAPLE question bank and longitudinal pilots LP1, LP-R, LP2 | `scripts/lp_staple_inventory.py`, `lp_*`, `lpr_*`, `lp2_*` | Frozen bank, pilot evidence |
| 8 | FSE-0..4: freeze, simulation, replay, analysis, audits | `scripts/fse_*` | The audit bundle used in tier 1 |

Stage closure reports, with their exact commands and acceptance checks, are in `docs/`
(`c1_final_closure_ptbr.md`, `c2_closure_ptbr.md`, `v0_closure_ptbr.md`,
`p_training_validation_v1_ptbr.md`, `p_experimental_pt1_ptbr.md`, `p_reserved_test_ptbr.md`,
`g6_g68_closure_ptbr.md`, `g7_final_closure_ptbr.md`, `docs/longitudinal/`, `docs/fse/`). Most
closure reports are written in Portuguese.

**Known gap.** Stages 2 and 3 used Claude Haiku as an annotator. Re-running them produces new LLM
outputs, so an exact rebuild needs the annotation caches from the original run, which are not
public yet. Tier 2 has not yet been re-run end to end from a clean clone; this section will be
updated when it has.

### Tier 3: re-issue the paid calls

Copy `.env.example` to `.env` and fill in `JEV_API_KEY` and `OPENROUTER_API_KEY`. The replay
driver refuses any call without a budget authorization record and a ledger reservation
(`configs/fse/`). Provider models change over time, so new calls will not reproduce the original
replies; the committed predictions in the bundle remain the reference. In the original run
DeepSeek reported US$ 0.25 in total; Jev does not report costs (estimated at about US$ 0.32 from
token counts), and the ledgers reserved US$ 1.84 of a US$ 4 ceiling.

### Tests

`uv run pytest` runs about 2,900 tests. Seven of them read artifacts that are not in git:
`runs/p-m2m3-final-v1/synthetic_example.json`, the LP1 trajectories under
`runs/longitudinal-pilot-v1/trajectories/` and the G5.2R partition under `data/processed/`. To run
the FSE tests, copy `code/runs/` from the bundle into `runs/`.

## Repository layout

```
src/buildarticle/
  data/          stages 1-5 (SLAM parsing, splits, C0.6.4 taxonomy and attribution, C1, C2, V0)
  longitudinal/  simulator, STAPLE correction, history windows, model adapters (LP pilots and FSE)
  fse/           FSE engine, generation, replay, ledger, analysis and statistics
  config/        configs/default.toml loader
scripts/         one entry point per stage (see the tier 2 table)
configs/         frozen protocol, model and budget configurations
data/            small tracked evidence: taxonomy, manifests, sanitized reports (raw data is never committed)
docs/            closure reports, ADRs, FSE decision log and final documents
tests/           unit and integration tests
.claude/agents/  the two Claude Code subagents used as instruments (student simulator, G6 classifier)
```

`docs/adr/` keeps the decision records of approaches that were tried and abandoned (for example
the C0.5–C0.6.3 labeling attempts and taxonomy v1). Their code was removed from this branch and
remains on `fse-v1`.

## Data and licences

| Dataset | Use here | Licence | Source |
|---|---|---|---|
| Duolingo SLAM 2018 (release 20190204) | Real learner histories to train and validate P (`en_es` track) | CC BY-NC 4.0 (`LICENSE.md` shipped with the data) | [sharedtask.duolingo.com/2018](https://sharedtask.duolingo.com/2018.html), Harvard Dataverse `doi:10.7910/DVN/8SWHNO` |
| Duolingo STAPLE 2020 (`en_pt`) | Exercise bank and accepted translations for the simulated lessons | CC BY-NC 4.0 (as listed on public mirrors; confirm on the Dataverse record) | [sharedtask.duolingo.com](https://sharedtask.duolingo.com), Harvard Dataverse `doi:10.7910/DVN/38OJR6` |

Both datasets are non-commercial. The raw files are never committed. The tracked taxonomy and the
audit bundle contain derived material and carry the attribution notice in
[`data/taxonomy/NOTICE.md`](data/taxonomy/NOTICE.md) and the bundle's `LICENSE_NOTICE.md`.

Please cite the datasets:

- Settles, B., Brust, C., Gustafson, E., Hagiwara, M., & Madnani, N. (2018). Second Language
  Acquisition Modeling. *BEA Workshop, NAACL*.
- Mayhew, S., Bicknell, K., Brust, C., McDowell, B., Monroe, W., & Settles, B. (2020). Simultaneous
  Translation And Paraphrase for Language Education. *WNGT Workshop, ACL*.

**Model outputs.** The published bundle contains DeepSeek replies and the Claude-simulated learner
answers as experimental observations. It contains Jev scores but not the raw Jev reply bodies,
because the provider's terms on redistributing Jev outputs have not been confirmed. Removing those
bodies does not change any reproduced number.

**Code licence.** No open-source licence has been chosen yet; until one is added, all rights are
reserved by the author.

## Citation

Montanher, M. (2026). *Do We Really Need LLMs for Personalized Learning?* Article in preparation
(working title). Code: this repository.
