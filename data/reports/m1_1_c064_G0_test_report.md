# Test report (C0.6.4 / G0)

Real results of the commands run on this tree (Windows, Python 3.12.10, `.venv`).

| Check | Command | Result |
|---|---|---|
| Ruff (whole repository) | `python -m ruff check .` | All checks passed! |
| mypy --strict (whole repository, 252 source files) | `python -m mypy` | Success: no issues found in 252 source files |
| pytest (whole repository) | `python -m pytest -q` | 1160 passed (39 of them are the C0.6.4 tests) |
| pytest (C0.6.4 tests only) | `python -m pytest -q tests/test_c064_census.py tests/test_c064_staple_audit.py tests/test_c064_independent.py` | 39 passed (16 supervisor + 8 agent A4 + 15 agent A5) |
| Lockfile | `uv lock --check --offline` | exit code 0 (Resolved 60 packages; lock unchanged) |
| Deterministic regeneration | `build_tables + finalize_tables run twice in place` | all SLAM / longitudinal / provenance CSV tables byte-identical (SHA-256) to the previous run |
| Offline reproduction from bundled tables | `python code/reproduce_offline.py` | run on the extracted ZIP by bundle.py (see bundle_verification.json) |

Tests added by this gate: `tests/test_c064_census.py` (supervisor: direct vs reverse direction, unknown direction, missing prompt, provenance states, duplicate raw records, multi-token exercise, shared prompt, overlapping reasons, listening, invalid chronology, student split separation, outcome-value slots, exact vs partial compatibility, deterministic regeneration), `tests/test_c064_staple_audit.py` (agent A4: multiple accepted translations per question, duplicate release copies, blind prompts, weight ties, missing reference) and `tests/test_c064_independent.py` (agent A5).

Offline bundle reproduction and archive verification: see `bundle_verification.json` (verification performed by bundle.py after the archive is written).
