# G6 token audit checkpoint

Aggregate audit of the restricted project-training projection, schema `c064-g6-token-aggregate-audit-v1`. No individual records are included. Counts are preliminary and require independent verification.

* Events: 535,638; tokens: 1,699,654.
* Fully correct events: 396,740; events with errors: 138,898; incorrect tokens: 185,891.
* Events with exactly one incorrect token: 105,141; with two: 25,172; with three: 5,829; with four or more: 2,756.
* Under the provisional interpretation that heads are one-based positions and zero indicates root: 522,734 valid trees, 11,310 events with out-of-range heads, and 1,699 events with a self-head and cycle (1,594 exclusively; 105 also have an out-of-range head; corrected 2026-11-26, see `docs/g6_phase1_dependency_validation.md`). Categories need not be assumed independent. Confirm the provider convention before interpreting these anomalies as parser defects.
* Binary-invalid, duplicate token identifier, and missing-field counters were zero in this audit. The source projection has already rejected malformed token structures and binary labels, so these zeros are conditional on materialization rather than evidence about all raw provider records.

The code is `src/buildarticle/data/c064/g6/audit.py`; the audit only consumes the restricted training store through the stage-specific read-only guard. No prompt, reference, student identity, or individual error mask is printed or written to this report.
