"""Restricted-data scanning behavior with synthetic records only."""

import json

from buildarticle.data.c064.g6.bundle_scan import ROW_VALUES, SECRET, scan_values


def test_scan_reports_matching_values_without_returning_them() -> None:
    raw = json.dumps({"prompt": "a synthetic foreign prompt", "tokens": [
        {"token_id": "synthetictoken01", "surface": "synthetic"},
        {"token_id": "synthetictoken02", "surface": "reference"},
    ]})
    blobs = {"report.md": b"student-synthetic a synthetic foreign prompt synthetic reference"}
    count, issues = scan_values(blobs, [("event-synthetic", "student-synthetic", raw)])
    assert count == 1
    assert issues["student_refs"] == issues["source_prompts"] == issues["reference_strings"] == 1
    assert "student-synthetic" not in str(issues)


def test_structural_restricted_fields_and_credential_patterns() -> None:
    assert ROW_VALUES.search(b'{"error_mask": [1, 0]}')
    assert not ROW_VALUES.search(b'{"event_count": 20}')
    assert SECRET.search(b"sk-" + b"A" * 25)


def test_fixed_width_and_other_width_searches_are_exact() -> None:
    values = ("a" * 8, "b" * 12, "c" * 23, "d" * 32, "unicode-ê")
    raw = json.dumps({"header": {"user": values[0]}, "prompt": "", "tokens": [
        {"token_id": values[1], "surface": "word"}
    ]})
    count, issues = scan_values({"x": "|".join(values).encode()}, [(values[2], values[3], raw)])
    assert count == 1
    assert all(issues[k] == 1 for k in ("native_users", "token_ids", "event_ids", "student_refs"))
