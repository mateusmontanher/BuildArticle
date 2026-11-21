# ADR-0010: SLAM time representation and the `time` / `days` policy

Status: Accepted (M1), additive schema change pre-approved by the lead

## Context

`StudentEvent.timestamp` must be timezone-aware (A-09), and A-07 recorded the open question of
what SLAM gives. Verified on the real files (Gate A, `docs/data-sources.md` section 3.1):

* `days` is **relative** time: days since the learner's start (0 to 29.85, at most 3 decimals,
  non-negative, constant inside a session id; for the first exercise of a learner in train the
  median is 0.015 in `en_es` and 0.005 in `fr_en`). No absolute date exists anywhere in the
  files.
* `time` is an integer or the literal `null` (2.6 percent of `en_es` train, 7.0 percent of
  `fr_en` train, 0.65 to 1.8 percent in dev and test). Its unit is not documented in the folder;
  the official description says seconds (not verifiable locally; the median is 8 to 11). 20 values
  are negative (minimum -3,203) and 533 are zero; the tail is heavy.

A generated date must never be presented as an observed one (brief, hard rules).

## Decision

1. **New clock kind.** `StudentEvent.clock_kind` accepts a third literal,
   `relative_synthetic_anchor`, and a new optional field `relative_days: float | None` (finite,
   `>= 0`) is present **if and only if** that clock kind is used (validator). Existing kinds
   (`virtual`, `real`, `None`) are unchanged; the 280 schema tests and the config tests pass
   unchanged.
2. **Timestamp.** For SLAM events `timestamp = engineering_defaults.sources.slam_synthetic_time_anchor
   + relative_days`, computed exactly in integer microseconds (`days` has at most 3 decimals, one
   thousandth of a day is 86.4 s). The anchor is read from the config (`load_config()`), never
   hard-coded; it is the Unix epoch `1970-01-01T00:00:00+00:00` *on purpose*, because no SLAM
   exercise can have happened then. The raw `relative_days` is always kept next to it; the
   synthetic nature is explicit in `clock_kind`, in the exercise records (`days`) and in the
   reports.
3. **`time` is kept raw.** The exercise record keeps the integer `time` (or `None` for `null`);
   the assumption that its unit is seconds is recorded (`policy.TIME_UNIT_ASSUMPTION`, the run
   manifest and the processing report), because it cannot be verified from the local files. If
   the unit were different, only `duration_seconds` would change; nothing else depends on it.
4. **`duration_seconds` policy** (`StudentEvent.duration_seconds`, `>= 0`):

   | `time` in the file | `time` kept | `duration_seconds` | flag |
   | --- | --- | --- | --- |
   | `null` | `None` | `None` | `time_null` |
   | negative | raw value | `None` | `time_negative` |
   | `0` | `0` | `0.0` | `time_zero` |
   | above 600 | raw value | raw value as float | `time_large` |
   | not an integer | `None` (`time_text` keeps the text) | `None` | `time_invalid` |
   | other positive | raw value | raw value as float | none |

   No invalid or missing value is ever replaced by zero or by an imputed value; imputation of
   `T` is a training-set decision of M2 (spec 11.2), not of the data layer. A negative value
   cannot be a duration, but it is evidence about the file and is therefore preserved.
5. **Large-time threshold.** The only number introduced is `TIME_LARGE_SECONDS = 600`, flag only.
   Observed distribution of the 1,606,511 non-null times (all eight files): p50 10 s, p90 29 s,
   p95 40 s, p99 91 s, p99.5 149 s, p99.9 1,897 s, maximum 330,554 s; the counts above 300 / 600 /
   3,600 s are 4,386 / 2,936 / 1,140. Ten minutes for one sentence is about 6.6 times the p99 and
   sits in the heavy tail that starts after the p99.5; it marks an interruption, not a response
   time. Nothing is dropped or clipped by the flag (the report prints the counts at 300, 600 and
   3,600 s so the choice can be revisited without re-reading the source).
6. **Ties.** `days` is per session, so many exercises share a timestamp. Ties are resolved by the
   source order (`sequence_index`, ADR-0011), never by a random id.

## Consequences

* `docs/schemas.md` documents the new literal, the field and the canonical order change; A-07
  moves from Open to Resolved (proposed text in the hand-off). `tests/schemas/test_relative_clock.py`
  covers the validator, ordering and the JSON round trip.
* **Strict cutoff and ties (for M2/M3, open).** About 70.8 percent of `en_es` train exercises
  share `days` with the previous exercise of the same student. SC-09 / A-12 require
  `history_cutoff` strictly earlier than `issued_at`; with these timestamps the exercises of the
  same session have equal timestamps, so under that literal rule an exercise could not use the
  earlier exercises of its own session as history. Source order is a valid causal order
  (`sequence_index`), so the options are: (a) keep the strict rule and accept session-level
  granularity, or (b) amend the cutoff rule to use `(timestamp, sequence_index)`. This ADR does
  not decide it (no pseudo-time offsets are invented to force strictness); it is flagged for the
  lead.
* `TIME_LARGE_SECONDS` is a pipeline constant; it is a candidate for
  `engineering_defaults.sources` if the lead wants every number in the config.
* The anchor being the Unix epoch means any consumer that formats these timestamps as dates
  would show 1970; that is intentional and documented. Cross-student comparisons of
  `timestamp` are meaningless (each student's clock starts at its own zero).

Spec refs: sections 2, 6, 11.2, 12.2 (timestamp, response time, elapsed time), 14.2 (virtual or
real clock), 14.4. Assumptions: A-07, A-08, A-09, A-13. Spec conflicts: SC-09.
