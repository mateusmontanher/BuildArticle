"""C0.6.4 / G0 STAPLE audit: counting rules on small in-memory fixtures (no real data)."""

from __future__ import annotations

import csv
import hashlib
import json
from pathlib import Path

from buildarticle.data.c064.staple_audit import (
    classify_text,
    distribution,
    percentile,
    run_audit,
    scan_gold,
)


def _id(text: str) -> str:
    return hashlib.md5(text.encode(), usedforsecurity=False).hexdigest()


def _gold(blocks: list[tuple[str, list[tuple[str, float]]]]) -> str:
    parts = []
    for prompt, alts in blocks:
        lines = [f"prompt_{_id(prompt)}|{prompt}"] + [f"{t}|{w}" for t, w in alts]
        parts.append("\n".join(lines))
    return "\n\n".join(parts) + "\n"


def _blind(prompts: list[str]) -> str:
    return "".join(f"prompt_{_id(p)}|{p}\n" for p in prompts)


def _pred(prompts: list[str]) -> str:
    return "".join(f"prompt_{_id(p)}|{p}\numa previsao\n\n" for p in prompts)


def _write(root: Path, rel: str, text: str) -> None:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8", newline="\n")


def _rows(path: Path) -> list[dict[str, str]]:
    with path.open(encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def _audit(tmp_path: Path) -> Path:
    out = tmp_path / "out"
    run_audit(tmp_path / "datasets", out, ["test"])
    return out


def _summary(out: Path, partition: str) -> dict[str, str]:
    rows = _rows(out / "staple_direction_summary.csv")
    return next(r for r in rows if r["pair"] == "en_pt" and r["partition"] == partition)


def test_many_accepted_translations_are_one_canonical_exercise(tmp_path: Path) -> None:
    ds = tmp_path / "datasets"
    alts = [("eu como", 0.5), ("como eu", 0.3), ("eu estou comendo", 0.2)]
    _write(ds, "staple-2020/en_pt/train.en_pt.2020-01-13.gold.txt", _gold([("i eat.", alts)]))
    out = _audit(tmp_path)
    row = _summary(out, "train")
    assert row["canonical_exercises"] == "1"
    assert row["accepted_translation_count"] == "3"
    assert row["exercises_with_designated_reference"] == "1"
    assert row["missing_reference_count"] == "0"
    avail = next(
        r for r in _rows(out / "reference_availability.csv") if r["partition"] == "train"
    )
    assert avail["accepted_per_prompt_min"] == "3"
    assert avail["accepted_per_prompt_max"] == "3"
    assert avail["weight_sum_not_1_count"] == "0"


def test_duplicate_gold_files_across_release_dirs_counted_once(tmp_path: Path) -> None:
    ds = tmp_path / "datasets"
    text = _gold([("i eat.", [("eu como", 0.6), ("como eu", 0.4)])])
    rel = "en_pt/train.en_pt.2020-01-13.gold.txt"
    _write(ds, f"staple-2020/{rel}", text)
    _write(ds, f"staple-2020-train/{rel}", text)
    _write(ds, "staple-2020/en_pt/dev.en_pt.2020-02-20.gold.txt", _gold([("hi.", [("oi", 1.0)])]))
    out = _audit(tmp_path)
    row = _summary(out, "train")
    assert row["canonical_exercises"] == "1"
    assert row["accepted_translation_count"] == "2"
    assert row["available_exercise_prompts"] == "1"
    inventory = _rows(out / "staple_inventory.csv")
    train_gold = [r for r in inventory if r["declared_split"] == "train" and r["role"] == "gold"]
    assert len(train_gold) == 2
    dups = [r for r in train_gold if r["is_duplicate_of"]]
    assert len(dups) == 1
    assert dups[0]["relative_path"].startswith("datasets/staple-2020-train/")
    assert dups[0]["is_duplicate_of"].startswith("datasets/staple-2020/")
    assert dups[0]["raw_or_derived"] == "duplicate_copy"
    manifest = json.loads((out / "a4_run_manifest.json").read_text(encoding="utf-8"))
    assert manifest["output_row_counts"]["staple_inventory.csv"] == 3


def test_blind_prompts_without_reference_are_unreferenced(tmp_path: Path) -> None:
    ds = tmp_path / "datasets"
    _write(ds, "staple-2020-dev-blind/en_pt/dev.en_pt.2020-02-20.prompts.txt", _blind(["a.", "b."]))
    out = _audit(tmp_path)
    row = _summary(out, "dev")
    assert row["canonical_exercises"] == "2"
    assert row["exercises_with_designated_reference"] == "0"
    assert row["accepted_translation_count"] == "0"
    assert row["missing_reference_count"] == "2"
    assert row["missing_reference_naive_blind_files_unreferenced"] == "2"
    assert row["blind_ids_without_gold_block"] == "2"
    assert row["blind_gold_same_order"] == ""
    avail = next(r for r in _rows(out / "reference_availability.csv") if r["partition"] == "dev")
    assert avail["gold_prompts"] == ""  # not available, never 0
    assert avail["accepted_per_prompt_median"] == ""


def test_blind_prompt_matched_to_gold_block_has_reference(tmp_path: Path) -> None:
    ds = tmp_path / "datasets"
    prompts = ["a.", "b."]
    _write(ds, "staple-2020-dev-blind/en_pt/dev.en_pt.2020-02-20.prompts.txt", _blind(prompts))
    _write(
        ds,
        "staple-2020/en_pt/dev.en_pt.2020-02-20.gold.txt",
        _gold([("a.", [("x", 1.0)]), ("b.", [("y", 1.0)])]),
    )
    row = _summary(_audit(tmp_path), "dev")
    assert row["canonical_exercises"] == "2"
    assert row["exercises_with_designated_reference"] == "2"
    assert row["missing_reference_count"] == "0"
    assert row["missing_reference_naive_blind_files_unreferenced"] == "2"
    assert row["blind_ids_matched_in_gold"] == "2"
    assert row["blind_gold_same_order"] == "true"
    assert row["available_exercise_prompts"] == "4"


def test_tie_in_top_weight_is_counted_and_first_line_is_designated() -> None:
    lines = [
        f"prompt_{_id('p')}|p",
        "um|0.4",
        "dois|0.4",
        "tres|0.2",
        "",
    ]
    stats = scan_gold(iter(lines))
    assert stats.tie_top_weight == 1
    assert stats.first_not_max == 0
    assert stats.ref_ids == {_id("p")}
    unsorted = scan_gold(iter([f"prompt_{_id('q')}|q", "a|0.2", "b|0.8", ""]))
    assert unsorted.first_not_max == 1
    assert unsorted.tie_top_weight == 0


def test_missing_reference_block_and_bad_weight_sum(tmp_path: Path) -> None:
    ds = tmp_path / "datasets"
    text = (
        f"prompt_{_id('empty one.')}|empty one.\n\n"
        f"prompt_{_id('ok.')}|ok.\nsim|0.5\nnao|0.4\n\n"
        f"prompt_{_id('weird.')}|weird.\nbroken line without weight\n"
    )
    _write(ds, "staple-2020/en_pt/test.en_pt.2020-02-20.gold.txt", text)
    out = _audit(tmp_path)
    row = _summary(out, "test")
    assert row["canonical_exercises"] == "3"
    assert row["exercises_with_designated_reference"] == "1"
    assert row["missing_reference_count"] == "2"
    assert row["gold_blocks_zero_alternatives"] == "2"
    avail = next(r for r in _rows(out / "reference_availability.csv") if r["partition"] == "test")
    assert avail["prompts_with_ge1_accepted"] == "1"
    assert avail["prompts_with_0_accepted"] == "2"
    assert avail["weight_sum_not_1_count"] == "1"
    assert avail["malformed_alternative_lines"] == "1"


def test_cross_partition_and_cross_pair_overlap(tmp_path: Path) -> None:
    ds = tmp_path / "datasets"
    shared = _gold([("same.", [("a", 1.0)])])
    _write(ds, "staple-2020/en_pt/train.en_pt.2020-01-13.gold.txt", shared)
    _write(ds, "staple-2020/en_pt/dev.en_pt.2020-02-20.gold.txt", shared)
    hu_gold = _gold([("same.", [("b", 1.0)])])
    _write(ds, "staple-2020/en_hu/train.en_hu.2020-01-13.gold.txt", hu_gold)
    out = _audit(tmp_path)
    rows = _rows(out / "reference_availability.csv")
    pt_train = next(r for r in rows if r["pair"] == "en_pt" and r["partition"] == "train")
    assert pt_train["shared_ids_with_dev"] == "1"
    assert pt_train["shared_ids_with_pair_en_hu"] == "1"
    assert pt_train["shared_ids_with_test"] == ""  # no test partition: not available
    pt_all = next(r for r in rows if r["pair"] == "en_pt" and r["partition"] == "ALL")
    assert pt_all["ids_repeated_across_partitions"] == "1"
    assert _summary(out, "ALL")["canonical_exercises"] == "1"
    assert _summary(out, "ALL")["cross_partition_duplicate_ids"] == "1"


def test_language_helpers() -> None:
    assert classify_text("彼女はただの子供です。") == "ja"
    assert classify_text("우리는 그것에 대해 생각하고 있다.") == "ko"
    assert classify_text("você não está aqui") == "pt"
    assert classify_text("the boss is here") == "en"
    assert classify_text("tôi là một người") == "vi"
    assert classify_text("1234") == "undetermined"
    assert percentile([1, 2, 3, 4], 0.5) == 2.5
    assert distribution([]) == [""] * 7
    assert distribution([2, 4])[0:3] == ["2", "2.5000", "3"]
