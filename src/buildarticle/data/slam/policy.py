"""Named policy constants of the SLAM pipeline (ADR-0010, ADR-0011).

Source scope (release, tracks, synthetic time anchor) is NOT here: it comes from
``load_config().engineering_defaults.sources``. Only values that are properties of this
processing pipeline are defined, each once.
"""

from __future__ import annotations

from typing import Final, Literal

Partition = Literal["train", "dev", "test"]

DATASET_NAME: Final = "slam-2018"
"""``EventProvenance.dataset`` of every SLAM-derived event."""
PARSER_VERSION: Final = "slam-parse-1"
ITEM_KEY_VERSION: Final = "slam-item-v1"
ID_NAMESPACE: Final = "slam"
CLOCK_KIND: Final = "relative_synthetic_anchor"
"""``StudentEvent.clock_kind`` value for SLAM events (ADR-0010)."""
TIME_UNIT_ASSUMPTION: Final = "seconds"
"""Unit of the header field ``time``. Official description, NOT verifiable from local files."""
TIME_LARGE_SECONDS: Final = 600
"""Flag-only threshold for an implausibly long single exercise (ADR-0010).

Chosen from the observed distribution of 1,606,511 non-null times: p50 10 s, p99 91 s,
p99.5 149 s, p99.9 1,897 s; 2,936 values exceed 600 s (0.18 percent). Never used to drop or
clip a value. A candidate for the central config (reported to the lead)."""
CHUNK_BYTES: Final = 1 << 20

# Order of the official partitions, which are chronological slices of the same learners.
PARTITION_ORDER: Final[tuple[Partition, ...]] = ("train", "dev", "test")

# Per-exercise flags (stored sorted in ``SlamExerciseRecord.flags``; counted in the stats).
FLAG_TIME_NULL: Final = "time_null"
FLAG_TIME_NEGATIVE: Final = "time_negative"
FLAG_TIME_ZERO: Final = "time_zero"
FLAG_TIME_LARGE: Final = "time_large"
FLAG_TIME_INVALID: Final = "time_invalid"
FLAG_MULTI_COUNTRY: Final = "multi_country"
FLAG_LABEL_MISSING: Final = "label_missing"
FLAG_LABEL_INVALID: Final = "label_invalid"
FLAG_LABEL_ORDER_MISMATCH: Final = "label_order_mismatch"
FLAG_LABEL_DUPLICATE_KEY: Final = "label_duplicate_key"
FLAG_INLINE_LABEL_IGNORED: Final = "inline_label_ignored"
FLAG_ODD_TOKEN: Final = "odd_token"
FLAG_IDENTICAL_SIGNATURE: Final = "identical_signature_repeat"
FLAG_DUPLICATE_EXERCISE_ID: Final = "duplicate_exercise_id"
FLAG_DAYS_DECREASE: Final = "days_decrease"
FLAG_EXTRA_HEADER_FIELD: Final = "extra_header_field"
FLAG_COUNTRIES_EMPTY: Final = "countries_empty"

ALL_FLAGS: Final = (
    FLAG_TIME_NULL,
    FLAG_TIME_NEGATIVE,
    FLAG_TIME_ZERO,
    FLAG_TIME_LARGE,
    FLAG_TIME_INVALID,
    FLAG_MULTI_COUNTRY,
    FLAG_LABEL_MISSING,
    FLAG_LABEL_INVALID,
    FLAG_LABEL_ORDER_MISMATCH,
    FLAG_LABEL_DUPLICATE_KEY,
    FLAG_INLINE_LABEL_IGNORED,
    FLAG_ODD_TOKEN,
    FLAG_IDENTICAL_SIGNATURE,
    FLAG_DUPLICATE_EXERCISE_ID,
    FLAG_DAYS_DECREASE,
    FLAG_EXTRA_HEADER_FIELD,
    FLAG_COUNTRIES_EMPTY,
)

# Characters of the label string ``token_error_labels``.
LABEL_CORRECT: Final = "0"
LABEL_ERROR: Final = "1"
LABEL_UNKNOWN: Final = "?"
"""A token whose label is missing or invalid. Never replaced by ``0``."""

# Reasons an exercise is not emitted as a StudentEvent (assembly).
REASON_NO_ANNOTATION: Final = "no_annotation"
REASON_UNCLASSIFIABLE: Final = "unclassifiable"
REASON_INVALID_ANNOTATION: Final = "invalid_annotation"
REASON_LABEL_MISSING: Final = "label_missing"
REASON_INVALID_EVENT: Final = "invalid_event"
REASON_CHRONOLOGY: Final = "chronology_violation"
