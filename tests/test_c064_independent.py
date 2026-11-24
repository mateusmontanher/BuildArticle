"""Tests of the A5 independent-recomputation helpers (synthetic data only, no raw datasets)."""

from __future__ import annotations

import hashlib
import unicodedata
from collections import Counter
from pathlib import Path

import pytest

from buildarticle.data.c064 import independent_recompute as ir
from buildarticle.data.slam.ids import student_id
from buildarticle.data.splits import student_ref_of


def test_percentile_matches_numpy_linear_interpolation() -> None:
    values = [1.0, 2.0, 3.0, 4.0]
    assert ir.percentile(values, 0.25) == pytest.approx(1.75)
    assert ir.percentile(values, 0.5) == pytest.approx(2.5)
    assert ir.percentile(values, 0.9) == pytest.approx(3.7)
    assert ir.percentile([7.0], 0.9) == 7.0
    with pytest.raises(ValueError):
        ir.percentile([], 0.5)


def test_describe_fields() -> None:
    stats = ir.describe([3.0, 1.0, 2.0])
    assert stats["n"] == 3.0
    assert stats["min"] == 1.0
    assert stats["max"] == 3.0
    assert stats["median"] == 2.0
    assert stats["mean"] == pytest.approx(2.0)


def test_normalise_prompt_folds_whitespace_and_unicode() -> None:
    decomposed = unicodedata.normalize("NFD", "café")
    assert ir.normalise_prompt(f"  {decomposed}\t\t au  lait \r\n") == "café au lait"
    assert ir.normalise_prompt("a  b") == "a b"


def test_prompt_key_definition() -> None:
    expected = hashlib.sha256(b"Hello there\x1fen").hexdigest()
    assert ir.prompt_key("Hello there", "en") == expected
    assert ir.prompt_key("Hello there", "es") != expected


def test_direction_of_track_names() -> None:
    assert ir.direction_of("en_es") == ("es", "en")
    assert ir.direction_of("es_en") == ("en", "es")
    assert ir.direction_of("fr_en") == ("en", "fr")
    assert ir.direction_id("fr_en", "reverse_tap") == "en>fr"
    assert ir.direction_id("fr_en", "listen") == "audio_fr>fr"


def test_parse_header_and_days() -> None:
    header = (
        "# user:+H9Q  countries:CA|US  days:12.395  client:ios  session:lesson  "
        "format:listen  time:null"
    )
    fields = ir.parse_header(header)
    assert fields["user"] == "+H9Q"
    assert fields["time"] == "null"
    assert set(fields) == ir.HEADER_KEYS
    assert ir.parse_days("12.395") == pytest.approx(12.395)
    assert ir.parse_days("nan") is None
    assert ir.parse_days("abc") is None


def test_language_detector_basic_cases() -> None:
    det = ir.LangDetector(("en", "es", "fr"))
    assert det.label_text("The knife is black.") == "en"
    assert det.label_text("El cuchillo es negro y la mesa") == "es"
    assert det.label_text("Je suis dans la maison avec vous") == "fr"
    assert det.label_text("Knife") == "undetermined"
    assert det.label_words(["Cuáles", "animales"]) == "es"


def test_script_label() -> None:
    assert ir.script_label("한국어를 해요") == "ko"
    assert ir.script_label("これはペンです") == "ja"
    assert ir.script_label("hello") == "latin"
    assert ir.script_label("") == "undetermined"


def test_values_equal_rules() -> None:
    assert ir.values_equal("2593", 2593)
    assert ir.values_equal("2593.0", 2593)
    assert not ir.values_equal("2593", 2594)
    assert ir.values_equal("0.1", 0.1 + 1e-12)
    assert ir.values_equal("true", True)
    assert not ir.values_equal("a", "b")
    assert ir.values_equal("99.846", 99.8461, tol=6e-4)


def test_parse_gold_lines_blocks() -> None:
    lines = iter(
        [
            "prompt_abc|do you have animals?\n",
            "tens animais?|0.5\n",
            "tem animais?|0.25\n",
            "\n",
            "prompt_def|hello\n",
            "olá|1.0\n",
        ]
    )
    blocks = list(ir.parse_gold_lines(lines))
    assert [b[0] for b in blocks] == ["prompt_abc", "prompt_def"]
    assert blocks[0][1] == "do you have animals?"
    assert blocks[0][2] == ["tens animais?", "tem animais?"]
    assert blocks[1][2] == ["olá"]


def _write(path: Path, text: str) -> None:
    path.write_text(text, encoding="utf-8", newline="\n")


def _synthetic_dataset(root: Path) -> dict[tuple[str, str], ir.SplitRow]:
    head = "# user:{u}  countries:CO  days:{d}  client:web  session:lesson  format:{f}  time:5\n"
    train = (
        "# prompt:Hola amigo\n"
        + head.format(u="userA", d="1.000", f="reverse_tap")
        + "aaaaaaaa0101 Hello INTJ _ ROOT 0 1\n\n"
        + head.format(u="userA", d="0.500", f="listen")
        + "aaaaaaaa0201 Bye INTJ _ ROOT 0 0\n\n"
        + "# prompt:Hola amigo\n"
        + head.format(u="userA", d="2.000", f="reverse_translate")
        + "aaaaaaaa0301 Hello INTJ _ ROOT 0 x\n\n"
        + "# prompt:Hola amigo\n"
        + head.format(u="userA", d="3.000", f="reverse_tap")
        + "aaaaaaaa0101 Hello INTJ _ ROOT 0 1\n\n"
        + "# prompt:Adios\n"
        + head.format(u="userC", d="1.000", f="reverse_tap")
        + "cccccccc0101 Bye INTJ _ ROOT 0 0\n"
    )
    dev = (
        "# prompt:Adios\n"
        + head.format(u="userB", d="2.000", f="reverse_translate")
        + "bbbbbbbb0101 Bye INTJ _ ROOT 0\n\n"
        + "# prompt:Adios\n"
        + head.format(u="userB", d="2.500", f="reverse_tap")
        + "bbbbbbbb0201 Bye INTJ _ ROOT 0\n"
    )
    key = "bbbbbbbb0101 1\nbbbbbbbb0202 0\n"
    _write(root / "en_es.slam.20190204.train", train)
    _write(root / "en_es.slam.20190204.dev", dev)
    _write(root / "en_es.slam.20190204.dev.key", key)
    rows: dict[tuple[str, str], ir.SplitRow] = {}
    for user, split in (("userA", "train"), ("userB", "validation")):
        ref = student_ref_of(student_id("en_es", user))
        rows[("en_es", ref)] = ir.SplitRow(ref, "en_es", "g" + user, split, "true", 0)
    return rows


def test_scan_track_on_synthetic_files(tmp_path: Path) -> None:
    rows = _synthetic_dataset(tmp_path)
    scan = ir.scan_track("en_es", rows, datasets=tmp_path, progress=False)
    assert scan.blocks_by_part == Counter({"train": 5, "dev": 2})
    assert scan.tokens_by_part == Counter({"train": 5, "dev": 2})
    assert scan.dup_events == 1  # the repeated native id aaaaaaaa01 of userA
    assert scan.key_consumed == Counter({"dev": 2})
    assert scan.key_misaligned == Counter({"dev": 1})  # key id ...0202 vs token ...0201
    assert scan.key_unused["dev"] == 0
    funnel = scan.funnel["es>en"]
    # reverse events: A#1 ok, A#3 label 'x' (train student -> invalid), A#4 duplicate,
    # C#1 student not in split, B#1 ok, B#2 key id mismatch (invalid)
    assert funnel.stages[0] == 6
    assert funnel.stages[1] == 5  # one duplicate removed
    assert funnel.reasons["duplicate_event"] == 1
    assert funnel.reasons["invalid_outcome"] == 2
    assert funnel.reasons["missing_student_identity"] == 1
    # eligible: A#1 and B#1 only; C is unmapped, A#3 and B#2 have invalid outcomes
    assert funnel.stages[7] == 2
    listen = scan.funnel["audio_en>en"]
    assert listen.stages[0] == 1
    assert listen.stages[7] == 0
    assert listen.reasons["missing_prompt"] == 1
    assert listen.reasons["unsupported_modality"] == 1
    assert listen.reasons["missing_chronology"] == 1  # days 0.5 after 1.0
    assert scan.chrono_decreases_all >= 1
    assert scan.outcome_policy["wellformed_checked"] == 4
    assert scan.outcome_policy["structural_only"] == 3


def test_export_scan_holds_no_label_field(tmp_path: Path) -> None:
    rows = _synthetic_dataset(tmp_path)
    scan = ir.scan_track("en_es", rows, datasets=tmp_path, progress=False)
    exported = ir.export_scan(scan)
    flat = repr(exported).lower()
    assert "label" not in flat
    assert "y_exercise" not in flat


def test_iter_blocks_handles_missing_final_blank_line(tmp_path: Path) -> None:
    path = tmp_path / "f"
    _write(
        path,
        "# user:u  countries:X  days:1  client:c  session:s  format:listen  time:1\n"
        "id0000000101 a b c d 0\n",
    )
    anomalies: Counter[str] = Counter()
    blocks = list(ir.iter_blocks(path, anomalies))
    assert len(blocks) == 1
    assert blocks[0].prompt is None
    assert anomalies["block_not_closed_by_blank_line"] == 1


def test_gold_scan_counts(tmp_path: Path) -> None:
    text = "prompt_" + "a" * 32 + "|Hi\nola|0.6\noi|0.4\n\nprompt_" + "b" * 32 + "|Bye\n"
    path = tmp_path / "gold.txt"
    _write(path, text)
    stats, labels = ir.scan_gold(path, lambda t: "x")
    assert stats.prompts == 2
    assert stats.translation_lines == 2
    assert stats.with_translation == 1
    assert len(stats.ids) == 2
    assert labels["x"] == 2


def test_comparator_flags_a_disagreement(tmp_path: Path) -> None:
    """Negative control: a wrong 'reported' value must be reported as disagreement."""
    cmp = ir.Comparator()
    cmp.define("T.ok", "all agree", "unit test")
    cmp.define("T.mixed", "one wrong cell", "unit test")
    cmp.define("T.bad", "all wrong", "unit test")
    cmp.add("T.ok", "a", "10", 10)
    cmp.add("T.mixed", "a", "10", 10)
    cmp.add("T.mixed", "b", "11", 12)
    cmp.add("T.bad", "a", "x", "y")
    counters = ir.write_outputs(cmp, tmp_path)
    assert counters["groups"] == 3
    assert counters["groups_agree"] == 1
    assert counters["groups_partial"] == 1
    assert counters["groups_disagree"] == 1
    assert counters["cells_disagree"] == 2
    with (tmp_path / "a5_independent_recomputation.csv").open(encoding="utf-8") as handle:
        header = handle.readline().strip()
    assert header == (
        "metric_id,description,primary_reported_value,independently_recomputed_value,"
        "agreement,method,discrepancy_explanation"
    )
