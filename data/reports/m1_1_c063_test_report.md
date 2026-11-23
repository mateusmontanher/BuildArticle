# C0.6.3 QA report

Run on 2026-11-23 (Windows, Python 3.12.10, `.venv`), after all Haiku outputs were ingested and before the bundle build.

| Check | Command | Result |
|---|---|---|
| Unit/integration tests | `python -m pytest -q` | **1121 passed** (27 new in `tests/test_c063_presence.py`; no earlier test changed) |
| Lint | `python -m ruff check src tests scripts` | All checks passed (E501 relaxed for `src/buildarticle/data/c063/*.py` and the C0.6.3 test via `per-file-ignores`; frozen definitions and Portuguese prose are long lines) |
| Types | `python -m mypy` (strict) | Success: no issues found in 231 source files |
| Lockfile | `uv lock --check` | Resolved 60 packages, no change required |

## What the new tests pin
- 38 subject IDs, 11 domains, order and applicable languages identical to `pedagogical-hierarchical-c0.5.2-v1`; old definition preserved verbatim in the ledger; old taxonomy file hash (LF-normalised) pinned; frozen presence taxonomy regenerates from `definitions.py`.
- No learner-hurdle/teacher wording in the presence taxonomy view or worker instructions; the short instruction sentence is present verbatim; the frozen v2 instruction file is byte-identical to `configs/c06/worker-instructions-v2.md`.
- Presence validator: verbatim target-reference evidence only (source-only text rejected, `both`/`source_prompt` roles rejected), optional `context_text` must be a prompt substring, status coherence (`none`, `ambiguous_requires_review`, `insufficient_source_evidence`), the old `out_of_taxonomy` status is rejected, version strings must match, **no maximum tag count** (38 tags accepted), arm A still validated by the frozen v2 validator with max 5.
- Queue: custom validator through the C0.6 queue, replay ingests nothing and writes nothing twice, a claimed shard cannot be claimed again, failed items become `failed_retryable` then `failed_permanent`, `human_gold` provenance refused.
- Sampling: deterministic, 20 per direction, history exclusion, all three length tertiles, anchor rule 2 stable + 2 unstable + 1 not-classified per direction.
- Metrics: Jaccard (both-empty = 1), exact agreement, exclusive counts, exact McNemar, deterministic bootstrap, restricted-subject projection; `compute_all` byte-deterministic on a synthetic bundle.
- Offline reproduction blocks sockets; no network library is imported by the shipped code; the Jev plan module imports no network library, builds the same request bytes twice and has `authorized = false`.
- Blind review sheet has blank human fields and no prediction columns; operational aliases hide raw IDs.
- With processed data present: every run directory matches its frozen LF hash and every shard has byte-identical input across arms and passes.

## Data-integrity checks done during execution
- 400 new item-level classifications: 12 planned worker runs + 2 retries (3 items invalid on attempt 1: unknown subject ID, evidence not in the target); final queue state `failed_* = 0`.
- Arm A (stage 1) was reused from the cached C0.6.1 queue and re-validated with the frozen v2 validator: 40 rows, 0 invalid.
- One audit repair: see `repair_log.md` (a replayed ingest overwrote a batch usage row; restored; replay now blocked).
- Text-mode artefact: Windows writes CRLF into files created with `write_text`; `plan_addendum_hashes.json` records raw and LF-normalised hashes of every frozen file.
