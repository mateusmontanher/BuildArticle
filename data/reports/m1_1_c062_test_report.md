# C0.6.2 test and quality report

Environment: Windows 10, Python 3.12 (`.venv`), `uv` 0.12.18. All commands run from the repository root.

| check | command | result |
| --- | --- | --- |
| full test suite | `python -m pytest -q` | **1094 passed** (21 new: 6 executor, 15 strategies/states) |
| lint | `ruff check src tests scripts` | All checks passed |
| format | `ruff format --check src tests scripts` | 213 files already formatted |
| types | `mypy` (strict, `files = src, tests, scripts`) | Success: no issues found in 213 source files |
| lockfile | `uv lock --check` | exit code 0 (60 packages resolved, lock unchanged) |
| offline replay | `python -I code/reproduce_offline.py` (stdlib only) | 200 items, 0 strategy files mismatching, 0 headline metrics mismatching, 0 network calls |

New tests (`tests/test_c062_executor.py`, `tests/test_c062_strategies.py`) use a fake transport and synthetic stored predictions; they make no network call.

* Executor: ceiling above the authorization is rejected; a reservation that would exceed the ceiling stops **before** sending; idempotent replay never re-sends or re-bills (also when the result row is deleted); a provider failure stops the run, records `failed` and blocks any retry; request limit; the ledger scope binds one plan.
* Aggregators and states: both models abstain; one abstains; Jev did not assess a subject (not a negative vote); all disagree; Haiku passes agree but Jev rejects; Jev agrees with one pass only; overlapping valid tags and compatibility flags that never change tags; conditionally conflicting pairs flagged not removed; no common tags keeps pass-exclusive tags in the audit trail; partial failed inference and missing Jev result; Jev-first fallback variants; routed vs unrouted S6 regimes; determinism and non-mutation under perturbations; three-state Jev recovery (explicit negative at subdomain and domain level, uncertain band, Choice/Noul disagreement, missing result, language applicability).

Not covered by tests (stated limits): the live provider (a paid call was made once, under the authorization, and is audited through the ledger); the in-sample compatibility relations; the pedagogical correctness of any label.
