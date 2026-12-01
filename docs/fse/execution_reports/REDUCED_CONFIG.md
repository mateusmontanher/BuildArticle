# FSE-0 reduced design workstream

Status: REVIEW; prospective configuration materialized, not frozen or approved for FSE-1. No simulated trajectory or model request was generated.

Source: revised FSE Notion page (R2) and researcher instructions. A and D only, daily and irregular, replicas 1 and 2, horizon 100 elapsed calendar days. Legacy 200-lesson functions remain deterministic sampling primitives; `ACTIVE_*` constants define the current design. The production T1 initialization bridge refuses E and replica 3, filters the calendar by day ≤100 and truncates the paired agenda to the corresponding count. FSE-1 still requires a separately anchored freeze and orchestration gate.

- `configs/fse/design_100day_v1.json` records schedules, all exercise IDs and tags, initial trait/outcome seeds and content hashes; status PROPOSED_NOT_FROZEN. File SHA-256: `5e81859ba32965f6ca54264116f9ce4fb1b0c5e275dde7fd3428ce5cb3dfb446`; canonical design SHA-256: `8728f5e198c66df0aef9bcf3c71608b042ba2dccc5b568a46b6da71b11d15743`.
- Daily replicas each 100 lessons. Irregular R1 45 lessons; irregular R2 52 lessons. Across A/D: 8 trajectories, 594 lessons, 4,752 outcomes, 594 logical principal predictions per competitor when each lesson is evaluated.
- Per trajectory within-replica repetition: 0 within the used daily or irregular prefix; 8 unique exercise IDs in each lesson. Paired profiles and calendars use the same per-replica exogenous agenda prefix; days differ.
- Bank identity is pinned in the config. Source `configs/longitudinal/profiles_v2.json` not modified.
- `.venv\Scripts\python.exe scripts\fse_reduced_design.py` materializes the proposal, refusing to overwrite a different one. `.venv\Scripts\python.exe -m pytest tests/fse/test_reduced_100.py tests/fse/test_t2_generation.py -q --tb=short` → 9 passed, 1 skipped; Ruff passes on owned modules/tests.
- Remaining: independent review, manifest binding including config file and source hashes, enforcement of the design against preexisting specs in the round driver, production replay and provider gates, final status and handoff. This report does not assert FSE-0 readiness.
