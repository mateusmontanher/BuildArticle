# G1 test report

Executed on commit 1f118c0 (final implementation commit; tracked sources clean).

## Full repository suite

```
........................................................................ [ 97%]
.............................                                            [100%]
1181 passed in 47.69s
```

## tests/test_c064_g1.py (verbose)

```
tests/test_c064_g1.py::test_prompt_key_golden_payload PASSED             [  4%]
tests/test_c064_g1.py::test_normalization_is_conservative PASSED         [  9%]
tests/test_c064_g1.py::test_canonical_hash_preserved_and_prompt_dedup PASSED [ 14%]
tests/test_c064_g1.py::test_direction_modality_and_session_filters PASSED [ 19%]
tests/test_c064_g1.py::test_single_event_student_and_first_event_preserved PASSED [ 23%]
tests/test_c064_g1.py::test_split_integrity_and_provider_partition_metadata PASSED [ 28%]
tests/test_c064_g1.py::test_split_overlap_is_a_blocker PASSED            [ 33%]
tests/test_c064_g1.py::test_training_only_outcomes_and_max_rule PASSED   [ 38%]
tests/test_c064_g1.py::test_heldout_outcome_changes_do_not_alter_anything PASSED [ 42%]
tests/test_c064_g1.py::test_decode_label_refuses_heldout PASSED          [ 47%]
tests/test_c064_g1.py::test_invalid_train_outcome_excluded_but_heldout_never_checked PASSED [ 52%]
tests/test_c064_g1.py::test_temporal_order_ties_and_violations PASSED    [ 57%]
tests/test_c064_g1.py::test_chronology_violation_excluded PASSED         [ 61%]
tests/test_c064_g1.py::test_staple_accepted_translations_preserved PASSED [ 66%]
tests/test_c064_g1.py::test_staple_parser_rejects_malformed PASSED       [ 71%]
tests/test_c064_g1.py::test_referential_integrity_checks_pass PASSED     [ 76%]
tests/test_c064_g1.py::test_deterministic_fingerprint_and_idempotent_regeneration PASSED [ 80%]
tests/test_c064_g1.py::test_fingerprint_excludes_volatile_values PASSED  [ 85%]
tests/test_c064_g1.py::test_manifest_has_required_keys PASSED            [ 90%]
tests/test_c064_g1.py::test_protected_files_unchanged PASSED             [ 95%]
tests/test_c064_g1.py::test_csv_artifact_is_valid_csv PASSED             [100%]
============================= 21 passed in 2.20s ==============================
```

## Quality checks

- ruff check src tests scripts: All checks passed!
- mypy (strict): Success: no issues found in 265 source files
- uv lock --check: exit code 0 (0 = lockfile up to date)
- artifact-level invariants (python -m buildarticle.data.c064.g1.verify): see audit/integrity_report.md
- deterministic regeneration (second run into a separate directory): {"semantic_fingerprint_equal": true, "inputs_equal": true, "artifact_semantic_equal": true, "artifact_gzip_bytes_equal": true, "tracked_copy_equals_processed": true, "value": "5942a942bd78fc4e3c40ec4e2f26089ad8d44af7fe197bf97c6b5723cd15ead3"}
