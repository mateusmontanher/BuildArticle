"""``slam-parse`` end to end on synthetic trees: tables, ordering, flags, determinism."""

from __future__ import annotations

import hashlib
import json
import os
import re
from pathlib import Path
from typing import Any

import pytest

from buildarticle.data.inventory import CanonicalSources
from buildarticle.data.slam import fileio
from buildarticle.data.slam.ids import student_id
from buildarticle.data.slam.pipeline import (
    ParseOptions,
    PipelineError,
    plan_tracks,
    run_parse,
)
from buildarticle.data.slam.validate import ValidateOptions, determinism_digest, run_validate
from buildarticle.schemas.ids import ID_PATTERN
from tests.data.slam.synthetic import Ex, SyntheticSource, basic_source

TRACKS = ("en_es", "es_en")


def parse(
    src: SyntheticSource,
    out: Path,
    tracks: tuple[str, ...] = TRACKS,
    **kwargs: Any,
) -> int:
    options = ParseOptions(
        source=src.source, out=out, manifests=src.manifests, tracks=tracks, **kwargs
    )
    return run_parse(options)


def rows(path: Path) -> list[dict[str, Any]]:
    return list(fileio.read_jsonl_gz(path))


def snapshot(root: Path) -> dict[str, tuple[int, int, str]]:
    out = {}
    for path in sorted(root.rglob("*")):
        if path.is_file():
            stat = path.stat()
            out[path.relative_to(root).as_posix()] = (
                stat.st_size,
                stat.st_mtime_ns,
                hashlib.sha256(path.read_bytes()).hexdigest(),
            )
    return out


@pytest.fixture
def parsed(tmp_path: Path) -> tuple[SyntheticSource, Path]:
    src = basic_source(tmp_path / "w")
    out = tmp_path / "out"
    assert parse(src, out) == 0
    return src, out


# ---------------------------------------------------------------- tables


def test_exercise_rows_one_per_block_with_provenance(parsed: tuple[SyntheticSource, Path]) -> None:
    src, out = parsed
    ex = rows(out / "exercises" / "en_es.jsonl.gz")
    assert len(ex) == 9
    first = ex[0]
    assert first["student_id"].startswith("slam.en_es.u.")
    assert first["source_file"] == "en_es.slam.20190204.train"
    assert re.fullmatch(r"[0-9a-f]{64}", first["source_sha256"])
    assert first["line_offset"] >= 1
    assert first["token_error_labels"] and first["n_tokens"] == len(first["token_error_labels"])
    entry = next(
        e
        for e in CanonicalSources.model_validate_json(
            (src.manifests / "canonical-sources.json").read_bytes()
        ).entries
        if e.path == first["source_file"]
    )
    assert first["source_sha256"] == entry.sha256


def test_y_is_max_of_token_labels_and_labels_are_preserved(
    parsed: tuple[SyntheticSource, Path],
) -> None:
    _, out = parsed
    for row in rows(out / "exercises" / "en_es.jsonl.gz"):
        labels = row["token_error_labels"]
        assert row["y_exercise"] == (1 if "1" in labels else 0)
        assert row["n_token_errors"] == labels.count("1")


def test_dev_and_test_labels_come_from_the_key_files(parsed: tuple[SyntheticSource, Path]) -> None:
    _, out = parsed
    dev = [r for r in rows(out / "exercises" / "en_es.jsonl.gz") if r["partition"] == "dev"]
    assert sorted(r["token_error_labels"] for r in dev) == ["01", "11"]


def test_students_are_ordered_train_dev_test_then_file_order(
    parsed: tuple[SyntheticSource, Path],
) -> None:
    _, out = parsed
    ex = rows(out / "exercises" / "en_es.jsonl.gz")
    assert [r["student_id"] for r in ex] == sorted(r["student_id"] for r in ex)  # by student
    a = [r for r in ex if r["student_id"] == student_id("en_es", "uA+/1")]
    assert [r["sequence_index"] for r in a] == list(range(len(a)))
    assert [r["partition"] for r in a] == ["train"] * 3 + ["dev", "test"]
    assert [r["days"] for r in a] == [0.001, 0.001, 2.5, 5.0, 9.0]


def test_ties_in_days_are_resolved_by_source_order_not_by_ids(
    parsed: tuple[SyntheticSource, Path],
) -> None:
    _, out = parsed
    a = [
        r
        for r in rows(out / "exercises" / "en_es.jsonl.gz")
        if r["student_id"] == student_id("en_es", "uA+/1")
    ]
    tied = a[:2]
    assert tied[0]["days"] == tied[1]["days"]
    # file order: the first block has the generated session id, the second SESSION1/02; the
    # ids sort the other way round ("SESSION1" < "S0000..." is False here), yet order is kept
    assert [t["sequence_index"] for t in tied] == [0, 1]
    assert tied[0]["format"] == "reverse_translate" and tied[1]["format"] == "reverse_tap"
    assert tied[0]["session_index"] == 1 and tied[1]["session_index"] == 2
    student = next(
        s
        for s in rows(out / "students.jsonl.gz")
        if s["student_id"] == student_id("en_es", "uA+/1")
    )
    assert student["n_same_days_ties"] == 1 and student["n_days_decreases"] == 0


def test_students_table(parsed: tuple[SyntheticSource, Path]) -> None:
    _, out = parsed
    students = rows(out / "students.jsonl.gz")
    assert [(s["track"], s["student_id"]) for s in students] == sorted(
        (s["track"], s["student_id"]) for s in students
    )
    by = {(s["track"], s["student_id"]): s for s in students}
    a = by[("en_es", student_id("en_es", "uA+/1"))]
    assert a["partitions_present"] == ["train", "dev", "test"]
    assert a["history_complete"] is True
    assert a["n_exercises"] == {"train": 3, "dev": 1, "test": 1}
    assert (a["first_days"], a["last_days"]) == (0.001, 9.0)
    assert re.fullmatch(r"[0-9a-f]{64}", a["user_key"])


def test_es_en_without_train_is_flagged_incomplete_everywhere(
    parsed: tuple[SyntheticSource, Path],
) -> None:
    _, out = parsed
    students = [s for s in rows(out / "students.jsonl.gz") if s["track"] == "es_en"]
    assert students and all(s["history_complete"] is False for s in students)
    assert all("train" not in s["partitions_present"] for s in students)
    assert all(
        r["track_history_complete"] is False for r in rows(out / "exercises" / "es_en.jsonl.gz")
    )
    assert all(
        r["track_history_complete"] is True for r in rows(out / "exercises" / "en_es.jsonl.gz")
    )
    manifest = json.loads((out / "manifest.json").read_bytes())
    assert manifest["tracks"]["es_en"]["history_complete"] is False
    assert manifest["tracks"]["es_en"]["partitions_missing"] == ["train"]
    assert manifest["tracks"]["en_es"]["history_complete"] is True
    stats = json.loads((out / "stats" / "es_en.json").read_bytes())
    assert stats["partitions_present"] == ["dev", "test"] and stats["history_complete"] is False


def test_user_shared_between_tracks_has_equal_user_key_and_distinct_student_ids(
    parsed: tuple[SyntheticSource, Path],
) -> None:
    _, out = parsed
    students = rows(out / "students.jsonl.gz")
    shared = [s for s in students if s["student_id"].endswith(".u.uA-_1")]
    assert {s["track"] for s in shared} == {"en_es", "es_en"}
    assert len({s["user_key"] for s in shared}) == 1
    assert len({s["student_id"] for s in shared}) == 2


def test_item_table_one_row_per_distinct_item_with_contract_fields(
    parsed: tuple[SyntheticSource, Path],
) -> None:
    _, out = parsed
    items = rows(out / "items" / "en_es.jsonl.gz")
    assert [i["item_key"] for i in items] == sorted(i["item_key"] for i in items)
    assert set(items[0]) == {
        "item_key",
        "track",
        "format",
        "prompt_text",
        "n_prompt_variants",
        "tokens",
        "n_tokens",
        "n_exercises",
        "first_partition",
        "last_partition",
        "n_users",
    }
    shared = next(i for i in items if [t["word"] for t in i["tokens"]] == ["I", "am"])
    assert shared["format"] == "reverse_translate"
    assert shared["n_users"] == 2 and shared["n_exercises"] == 5  # uA x4 + uB x1
    assert shared["first_partition"] == "train" and shared["last_partition"] == "test"
    assert shared["prompt_text"] == "PROMPT" and shared["n_tokens"] == 2
    assert set(shared["tokens"][0]) == {"word", "pos", "morph", "dep_label", "dep_head"}
    listen = next(i for i in items if i["format"] == "listen")
    assert listen["prompt_text"] is None and listen["n_prompt_variants"] == 0
    # same words in another format are a different item
    assert len({i["item_key"] for i in items}) == len(items)


def test_item_table_has_no_outcome_information(parsed: tuple[SyntheticSource, Path]) -> None:
    _, out = parsed
    for item in rows(out / "items" / "en_es.jsonl.gz"):
        assert not {k for k in item if "label" in k or k.startswith("y") or "error" in k}


def test_same_sentence_by_several_users_maps_to_one_item(tmp_path: Path) -> None:
    src = SyntheticSource(tmp_path / "w")
    src.add_track(
        "en_es",
        {"train": [Ex(f"u{i}", "1", ("same", "words"), "00") for i in range(5)]},
    )
    src.write_canonical()
    parse(src, tmp_path / "o", ("en_es",))
    items = rows(tmp_path / "o" / "items" / "en_es.jsonl.gz")
    assert len(items) == 1 and items[0]["n_users"] == 5 and items[0]["n_exercises"] == 5
    assert len({r["item_key"] for r in rows(tmp_path / "o" / "exercises" / "en_es.jsonl.gz")}) == 1


def test_prompt_variants_are_kept_and_the_most_frequent_wins(tmp_path: Path) -> None:
    src = SyntheticSource(tmp_path / "w")
    prompts = ["B text", "A text", "B text", "A text", "C text"]
    src.add_track(
        "en_es",
        {"train": [Ex(f"u{i}", "1", ("x",), "0", prompt=p) for i, p in enumerate(prompts)]},
    )
    src.write_canonical()
    parse(src, tmp_path / "o", ("en_es",))
    (item,) = rows(tmp_path / "o" / "items" / "en_es.jsonl.gz")
    assert item["n_prompt_variants"] == 3
    assert item["prompt_text"] == "A text"  # tie of 2: lexicographically smallest
    texts = {r["item_prompt"] for r in rows(tmp_path / "o" / "exercises" / "en_es.jsonl.gz")}
    assert texts == set(prompts)  # every exercise keeps its own prompt


# ---------------------------------------------------------------- flags and policy


def test_time_flags_and_duration_policy_on_rows(parsed: tuple[SyntheticSource, Path]) -> None:
    _, out = parsed
    ex = rows(out / "exercises" / "en_es.jsonl.gz")
    null = next(r for r in ex if r["time"] is None)
    assert null["duration_seconds"] is None and "time_null" in null["flags"]
    neg = next(r for r in ex if r["time"] == -5)
    assert neg["duration_seconds"] is None and "time_negative" in neg["flags"]  # raw kept
    zero = next(r for r in ex if r["time"] == 0)
    assert zero["duration_seconds"] == 0.0 and "time_zero" in zero["flags"]
    large = next(r for r in ex if r["time"] == 700)
    assert large["duration_seconds"] == 700.0 and "time_large" in large["flags"]  # kept
    multi = next(r for r in ex if len(r["countries"]) > 1)
    assert multi["countries"] == ["CA", "US"] and "multi_country" in multi["flags"]
    stats = json.loads((out / "stats" / "en_es.json").read_bytes())
    train_flags = stats["partitions"]["train"]["flags"]
    assert train_flags["time_null"] == 1 and train_flags["time_negative"] == 1
    assert train_flags["time_zero"] == 1


def test_missing_key_label_makes_y_unknown_and_is_counted_never_zero(tmp_path: Path) -> None:
    src = SyntheticSource(tmp_path / "w")
    src.add_track(
        "en_es",
        {
            "train": [Ex("u", "1", ("a", "b"), "00")],
            "dev": [Ex("u", "2", ("a", "b"), "01"), Ex("u", "3", ("c", "d"), "11")],
        },
    )
    src.write_canonical()
    key = src.source / "en_es.slam.20190204.dev.key"
    kept = key.read_text(encoding="utf-8").splitlines()
    key.write_text("\n".join(kept[:1] + kept[2:]) + "\n", encoding="utf-8")  # drop token 2 of ex 1
    parse(src, tmp_path / "o", ("en_es",))
    dev = [
        r for r in rows(tmp_path / "o" / "exercises" / "en_es.jsonl.gz") if r["partition"] == "dev"
    ]
    first, second = dev
    assert first["token_error_labels"] == "0?" and first["y_exercise"] is None
    assert first["n_token_errors"] is None and "label_missing" in first["flags"]
    assert second["y_exercise"] == 1
    stats = json.loads((tmp_path / "o" / "stats" / "en_es.json").read_bytes())
    dev_stats = stats["partitions"]["dev"]
    assert dev_stats["y"]["missing"] == 1 and dev_stats["token_labels"]["?"] == 1
    assert dev_stats["key"]["tokens_without_key"] == 1


def test_identical_signature_records_are_kept_and_flagged(tmp_path: Path) -> None:
    src = SyntheticSource(tmp_path / "w")
    src.add_track(
        "en_es",
        {
            "train": [
                Ex("u", "1.000", ("a", "b"), "01"),
                Ex("u", "1.000", ("a", "b"), "01"),  # identical signature: kept and flagged
                Ex("u", "2.000", ("a", "b"), "01"),  # same sentence, later day: legitimate
                Ex("u", "1.000", ("a", "b"), "01", fmt="reverse_tap"),  # other format: different
            ]
        },
    )
    src.write_canonical()
    parse(src, tmp_path / "o", ("en_es",))
    ex = rows(tmp_path / "o" / "exercises" / "en_es.jsonl.gz")
    assert len(ex) == 4  # nothing deleted
    flagged = [r for r in ex if "identical_signature_repeat" in r["flags"]]
    assert len(flagged) == 1 and flagged[0]["sequence_index"] == 1
    stats = json.loads((tmp_path / "o" / "stats" / "en_es.json").read_bytes())
    assert stats["partitions"]["train"]["identical_signature_same_labels"] == 1


def test_duplicate_native_exercise_ids_get_distinct_project_ids(tmp_path: Path) -> None:
    src = SyntheticSource(tmp_path / "w")
    src.add_track(
        "en_es",
        {
            "train": [
                Ex("u", "1", ("a",), "0", sid="SAMEAAAA"),
                Ex("v", "2", ("b",), "1", sid="SAMEAAAA"),
            ]
        },
    )
    src.write_canonical()
    parse(src, tmp_path / "o", ("en_es",))
    ex = rows(tmp_path / "o" / "exercises" / "en_es.jsonl.gz")
    assert len({r["attempt_id"] for r in ex}) == 2
    assert sorted(r["attempt_id"] for r in ex)[1].endswith(".dup2")
    assert sum("duplicate_exercise_id" in r["flags"] for r in ex) == 1
    stats = json.loads((tmp_path / "o" / "stats" / "en_es.json").read_bytes())
    assert stats["ids"]["duplicate_native_exercise_ids"] == 1


def test_id_reencoding_never_collides_and_yields_valid_project_ids(tmp_path: Path) -> None:
    raw_users = ["a+", "a-", "a/", "a_", "+a", "/a", "a.b", "A"]
    src = SyntheticSource(tmp_path / "w")
    src.add_track(
        "en_es",
        {"train": [Ex(u, "1", ("w",), "0", sid=f"S{i:07d}") for i, u in enumerate(raw_users)]},
    )
    src.write_canonical()
    parse(src, tmp_path / "o", ("en_es",))
    ex = rows(tmp_path / "o" / "exercises" / "en_es.jsonl.gz")
    ids = [r["student_id"] for r in ex]
    assert len(set(ids)) == len(raw_users)
    assert all(re.match(ID_PATTERN, i) for i in ids)
    assert all(re.match(ID_PATTERN, r["attempt_id"]) for r in ex)
    stats = json.loads((tmp_path / "o" / "stats" / "en_es.json").read_bytes())
    assert stats["ids"]["student_id_collisions"] == 0
    assert stats["ids"]["users_failing_project_id_regex"] == 4  # a+, a/, +a, /a


def test_non_contiguous_user_blocks_keep_file_order_and_are_counted(tmp_path: Path) -> None:
    src = SyntheticSource(tmp_path / "w")
    src.add_track(
        "en_es",
        {
            "train": [
                Ex("uA", "1", ("a",), "0"),
                Ex("uB", "1", ("b",), "0"),
                Ex("uA", "2", ("c",), "1"),
                Ex("uA", "3", ("d",), "0"),
            ]
        },
    )
    src.write_canonical()
    parse(src, tmp_path / "o", ("en_es",))
    a = [
        r
        for r in rows(tmp_path / "o" / "exercises" / "en_es.jsonl.gz")
        if r["student_id"] == student_id("en_es", "uA")
    ]
    assert [r["days"] for r in a] == [1.0, 2.0, 3.0]
    assert [r["sequence_index"] for r in a] == [0, 1, 2]
    stats = json.loads((tmp_path / "o" / "stats" / "en_es.json").read_bytes())
    assert stats["partitions"]["train"]["user_returns"] == 1


def test_chronology_violation_is_reported_not_fixed(tmp_path: Path) -> None:
    src = SyntheticSource(tmp_path / "w")
    src.add_track(
        "en_es",
        {
            "train": [Ex("u", "5.000", ("a",), "0")],
            "dev": [Ex("u", "3.000", ("b",), "0")],  # earlier than the train day: a violation
        },
    )
    src.write_canonical()
    out = tmp_path / "o"
    parse(src, out, ("en_es",))
    ex = rows(out / "exercises" / "en_es.jsonl.gz")
    assert [r["days"] for r in ex] == [5.0, 3.0]  # order untouched
    assert "days_decrease" in ex[1]["flags"]
    student = rows(out / "students.jsonl.gz")[0]
    assert student["n_days_decreases"] == 1
    checks, _ = run_validate(
        ValidateOptions(out, src.manifests, src.source, ("en_es",), require_profile=False)
    )
    assert any(c.name == "en_es: days_decrease violations" and not c.ok for c in checks.items)


# ---------------------------------------------------------------- reproducibility and safety


def test_rerun_is_byte_identical(tmp_path: Path) -> None:
    src = basic_source(tmp_path / "w")
    first, second = tmp_path / "o1", tmp_path / "o2"
    parse(src, first)
    parse(src, second)
    names = [p.relative_to(first) for p in sorted(first.rglob("*")) if p.is_file()]
    deterministic = [n for n in names if n.name != "run.json"]
    assert deterministic
    for name in deterministic:
        assert (first / name).read_bytes() == (second / name).read_bytes(), name
    # idempotent in place too
    before = {n: (first / n).read_bytes() for n in deterministic}
    parse(src, first)
    assert {n: (first / n).read_bytes() for n in deterministic} == before
    manifest = json.loads((first / "manifest.json").read_bytes())
    assert determinism_digest(first, manifest, TRACKS) == determinism_digest(
        second, manifest, TRACKS
    )


def test_source_folder_is_untouched_and_gets_no_new_files(tmp_path: Path) -> None:
    src = basic_source(tmp_path / "w")
    before = snapshot(src.source)
    assert parse(src, tmp_path / "o") == 0
    assert snapshot(src.source) == before  # sizes, mtimes and sha256 identical, nothing added
    run = json.loads((tmp_path / "o" / "run.json").read_bytes())
    assert run["source_tree_unchanged"] is True


def test_refuses_to_write_inside_the_source_folder(tmp_path: Path) -> None:
    src = basic_source(tmp_path / "w")
    with pytest.raises(PermissionError, match="immutable"):
        parse(src, src.source / "derived")
    assert not (src.source / "derived").exists()


def test_a_digest_mismatch_with_the_canonical_map_stops_the_run_before_any_output(
    tmp_path: Path,
) -> None:
    src = SyntheticSource(tmp_path / "w")
    src.add_track(
        "en_es",
        {"train": [Ex("u", "1", ("a",), "0")]},
        sha_override={"en_es.slam.20190204.train": "0" * 64},
    )
    src.write_canonical()
    with pytest.raises(PipelineError, match="differs from the canonical map"):
        parse(src, tmp_path / "o", ("en_es",))
    assert not (tmp_path / "o" / "exercises").exists()


def test_a_partition_without_a_key_file_is_an_error(tmp_path: Path) -> None:
    src = basic_source(tmp_path / "w")
    canonical = json.loads((src.manifests / "canonical-sources.json").read_bytes())
    canonical["entries"] = [
        e
        for e in canonical["entries"]
        if not (
            e["role"] == "slam_labels_key" and e["track"] == "en_es" and e["partition"] == "dev"
        )
    ]
    (src.manifests / "canonical-sources.json").write_text(json.dumps(canonical), encoding="utf-8")
    with pytest.raises(PipelineError, match="no label key"):
        parse(src, tmp_path / "o", ("en_es",))


def test_plan_derives_history_completeness_from_the_canonical_map(tmp_path: Path) -> None:
    src = basic_source(tmp_path / "w")
    canonical = CanonicalSources.model_validate_json(
        (src.manifests / "canonical-sources.json").read_bytes()
    )
    plans = {p.track: p for p in plan_tracks(canonical, TRACKS)}
    assert plans["en_es"].history_complete is True
    assert plans["es_en"].history_complete is False and plans["es_en"].missing == ("train",)
    assert [p.partition for p in plans["en_es"].partitions] == ["train", "dev", "test"]
    with pytest.raises(PipelineError, match="no INGEST"):
        plan_tracks(canonical, ("fr_en",))


def test_limit_users_takes_the_first_users_of_the_first_partition(tmp_path: Path) -> None:
    src = basic_source(tmp_path / "w")
    out = tmp_path / "sample"
    parse(src, out, limit_users=1, verify_source=False)
    en_es = rows(out / "exercises" / "en_es.jsonl.gz")
    assert {r["student_id"] for r in en_es} == {student_id("en_es", "uA+/1")}
    assert len(en_es) == 5  # all partitions of that user, none of uB
    es_en = rows(out / "exercises" / "es_en.jsonl.gz")
    assert {r["student_id"] for r in es_en} == {student_id("es_en", "uA+/1")}  # first dev user
    manifest = json.loads((out / "manifest.json").read_bytes())
    assert manifest["limit_users"] == 1
    key = manifest["tracks"]["en_es"]["partitions"]["dev"]["key"]
    assert key["out_of_order"] == 0 and key["unused_key_ids"] == 0  # cursor kept in step


def test_tracks_can_be_parsed_separately_with_the_same_final_bytes(tmp_path: Path) -> None:
    src = basic_source(tmp_path / "w")
    together, apart = tmp_path / "t", tmp_path / "a"
    parse(src, together)
    parse(src, apart, ("es_en",))
    parse(src, apart, ("en_es",))
    for name in ("students.jsonl.gz", "exercises/en_es.jsonl.gz", "exercises/es_en.jsonl.gz"):
        assert (together / name).read_bytes() == (apart / name).read_bytes(), name
    assert (
        json.loads((together / "manifest.json").read_bytes())["tracks"]
        == json.loads((apart / "manifest.json").read_bytes())["tracks"]
    )


def test_spill_files_are_removed_and_manifest_digests_match(
    parsed: tuple[SyntheticSource, Path],
) -> None:
    _, out = parsed
    assert not (out / ".spill").exists()
    manifest = json.loads((out / "manifest.json").read_bytes())
    for entry in manifest["tracks"].values():
        for artefact in entry["outputs"].values():
            assert fileio.file_sha256(out / artefact["path"]) == artefact["sha256"]
    assert os.path.getsize(out / "students.jsonl.gz") == manifest["students"]["bytes"]


def test_stats_per_length_and_label_histogram(parsed: tuple[SyntheticSource, Path]) -> None:
    _, out = parsed
    stats = json.loads((out / "stats" / "en_es.json").read_bytes())
    train = stats["partitions"]["train"]
    assert train["exercises"] == 5 and train["tokens"] == 11 and train["users"] == 2
    assert train["by_n"]["2"][0] == 4 and train["by_n"]["3"][0] == 1  # exercises by length
    assert train["y"] == {"0": 3, "1": 2}
    assert train["token_labels"] == {"0": 9, "1": 2, "?": 0}
    assert train["k_hist"]["2"] == {"0": 2, "1": 2}
    assert stats["partitions_present"] == ["train", "dev", "test"]


def test_validation_passes_on_a_clean_synthetic_run_and_detects_tampering(
    parsed: tuple[SyntheticSource, Path],
) -> None:
    src, out = parsed
    options = ValidateOptions(out, src.manifests, src.source, TRACKS, require_profile=False)
    checks, digest = run_validate(options)
    assert not checks.failed, [c.name for c in checks.failed]
    assert len(digest) == 64
    path = out / "exercises" / "en_es.jsonl.gz"
    path.write_bytes(path.read_bytes() + b"")  # unchanged bytes: still fine
    assert not run_validate(options)[0].failed
    rows_ = rows(path)
    rows_[0]["y_exercise"] = 1 - rows_[0]["y_exercise"]
    fileio.write_jsonl_gz(path, (json.dumps(r).encode() for r in rows_))
    broken = run_validate(options)[0]
    names = {c.name for c in broken.failed}
    assert "manifest: en_es exercises sha256" in names
    assert "en_es: y_not_max_of_labels violations" in names
