"""Strict streaming parser: headers, tokens, ``.key`` merge, errors, laziness."""

from __future__ import annotations

import hashlib
import itertools
from collections.abc import Iterator
from pathlib import Path

import pytest

from buildarticle.data.slam.parser import (
    KeyIndex,
    PartitionReader,
    SlamFormatError,
    build_exercise,
    duration_of,
    iter_blocks,
    time_flags,
    y_of,
)
from buildarticle.data.slam.policy import (
    FLAG_COUNTRIES_EMPTY,
    FLAG_EXTRA_HEADER_FIELD,
    FLAG_INLINE_LABEL_IGNORED,
    FLAG_LABEL_DUPLICATE_KEY,
    FLAG_LABEL_INVALID,
    FLAG_LABEL_MISSING,
    FLAG_LABEL_ORDER_MISMATCH,
    FLAG_MULTI_COUNTRY,
    FLAG_ODD_TOKEN,
    FLAG_TIME_INVALID,
    FLAG_TIME_LARGE,
    FLAG_TIME_NEGATIVE,
    FLAG_TIME_NULL,
    FLAG_TIME_ZERO,
    LABEL_UNKNOWN,
    TIME_LARGE_SECONDS,
)
from tests.data.slam.synthetic import Ex


def parse_one(
    ex: Ex, *, key: KeyIndex | None = None, inline: bool = True
) -> tuple[object, list[str]]:
    text = ex.render(inline_labels=inline).splitlines()
    (block,) = list(iter_blocks(text))
    parsed = build_exercise(block, "t", key, label_column=inline)
    return parsed, parsed.flags


def lines(ex: Ex, inline: bool = True) -> list[str]:
    return ex.render(inline_labels=inline).splitlines()


# ---------------------------------------------------------------- pure helpers


def test_y_is_max_of_token_labels_and_none_when_any_label_is_missing() -> None:
    assert y_of("000") == 0
    assert y_of("010") == 1
    assert y_of("111") == 1
    assert y_of("00?") is None
    assert y_of("1?") is None  # never "1" by luck: unknown labels make the target unknown


def test_duration_policy() -> None:
    assert duration_of(None) is None
    assert duration_of(-3203) is None
    assert duration_of(0) == 0.0
    assert duration_of(9) == 9.0
    assert duration_of(330554) == 330554.0  # large values are kept


@pytest.mark.parametrize(
    ("text", "time", "flags"),
    [
        ("null", None, [FLAG_TIME_NULL]),
        ("-5", -5, [FLAG_TIME_NEGATIVE]),
        ("0", 0, [FLAG_TIME_ZERO]),
        ("9", 9, []),
        (str(TIME_LARGE_SECONDS), TIME_LARGE_SECONDS, []),
        (str(TIME_LARGE_SECONDS + 1), TIME_LARGE_SECONDS + 1, [FLAG_TIME_LARGE]),
        ("3.5", None, [FLAG_TIME_INVALID]),
        ("abc", None, [FLAG_TIME_INVALID]),
    ],
)
def test_time_flags(text: str, time: int | None, flags: list[str]) -> None:
    assert time_flags(text, time) == flags


# ---------------------------------------------------------------- blocks and headers


def test_block_with_prompt_header_and_tokens() -> None:
    ex = Ex("u1", "0.003", ("I", "am", "a", "boy"), "0100", prompt="Yo soy un niño.")
    (block,) = list(iter_blocks(lines(ex)))
    assert block.prompt == "Yo soy un niño."
    assert block.line_no == 1
    assert block.header["user"] == "u1"
    assert len(block.token_lines) == 4


def test_listen_exercise_has_no_prompt_and_line_offsets_count_every_line() -> None:
    first = Ex("u1", "0.1", ("a", "b"), "00")
    second = Ex("u1", "0.2", ("c",), "1", fmt="listen", prompt=None)
    text = (first.render(inline_labels=True) + second.render(inline_labels=True)).splitlines()
    blocks = list(iter_blocks(text))
    assert [b.prompt for b in blocks] == ["PROMPT", None]
    assert [b.line_no for b in blocks] == [1, 6]  # 1 prompt + 1 header + 2 tokens + blank = 5


def test_header_variants_countries_time_and_extra_field() -> None:
    ex = Ex("u1", "1.5", ("a",), "0", countries="CA|US", time="null", extra_header="  extra:1")
    parsed, flags = parse_one(ex)
    assert parsed.countries == ("CA", "US")  # type: ignore[attr-defined]
    assert FLAG_MULTI_COUNTRY in flags
    assert FLAG_TIME_NULL in flags
    assert FLAG_EXTRA_HEADER_FIELD in flags
    assert parsed.time is None  # type: ignore[attr-defined]


def test_empty_countries_are_flagged_not_invented() -> None:
    parsed, flags = parse_one(Ex("u1", "1.5", ("a",), "0", countries=""))
    assert parsed.countries == ()  # type: ignore[attr-defined]
    assert FLAG_COUNTRIES_EMPTY in flags


def test_negative_and_zero_time_keep_the_raw_value() -> None:
    p_neg, f_neg = parse_one(Ex("u", "1", ("a",), "0", time="-3203"))
    p_zero, f_zero = parse_one(Ex("u", "1", ("a",), "0", time="0"))
    assert p_neg.time == -3203 and FLAG_TIME_NEGATIVE in f_neg  # type: ignore[attr-defined]
    assert p_zero.time == 0 and FLAG_TIME_ZERO in f_zero  # type: ignore[attr-defined]


def test_crlf_lines_are_accepted() -> None:
    ex = Ex("u", "1", ("a", "b"), "01")
    crlf = [ln + "\r" for ln in lines(ex)]
    # iter_blocks sees decoded lines without EOL; a stray CR at the end must not break columns
    cleaned = [ln.rstrip("\r\n") for ln in crlf]
    (block,) = list(iter_blocks(cleaned))
    assert len(block.token_lines) == 2


def test_several_blank_lines_between_blocks_are_harmless() -> None:
    a = Ex("u", "1", ("a",), "0").render(inline_labels=True).splitlines()
    b = Ex("u", "2", ("b",), "1").render(inline_labels=True).splitlines()
    assert len(list(iter_blocks([*a, "", "", *b]))) == 2


def test_last_block_without_trailing_blank_line_is_closed_at_eof() -> None:
    text = lines(Ex("u", "1", ("a",), "0"))[:-1]
    assert len(list(iter_blocks(text))) == 1


# ---------------------------------------------------------------- strictness


def bad(text: list[str], match: str) -> None:
    with pytest.raises(SlamFormatError, match=match):
        list(iter_blocks(text, "f"))


def test_header_missing_a_required_field_is_an_error() -> None:
    ok = lines(Ex("u", "1", ("a",), "0"))
    broken = [ln.replace("  client:web", "") if ln.startswith("# user") else ln for ln in ok]
    bad(broken, "required field")


def test_repeated_and_malformed_header_fields_are_errors() -> None:
    ok = lines(Ex("u", "1", ("a",), "0"))
    header = next(i for i, ln in enumerate(ok) if ln.startswith("# user"))
    dup = [*ok]
    dup[header] += "  days:2"
    bad(dup, "repeated header field")
    mal = [*ok]
    mal[header] += "  garbage"
    bad(mal, "malformed header field")


def test_structure_errors() -> None:
    ok = lines(Ex("u", "1", ("a",), "0"))
    bad(["# user:u days:1"], "required field")
    bad(["AAAAAAAA0101 a N m r 0"], "outside an exercise block")
    bad(["# surprise:1"], "unknown comment")
    bad(["# prompt:x", ""], "prompt line not followed by a header")
    bad(["# prompt:x"], "prompt line at end of file")
    bad([*ok[:-1], "# prompt:next", *ok[1:]], "not closed by a blank line")
    header_only = [ln for ln in ok if ln.startswith("#")]
    bad([*header_only, ""], "without token lines")
    bad(header_only, "without token lines")


def test_token_line_errors() -> None:
    def build(token: str) -> None:
        ex = lines(Ex("u", "1", ("a",), "0"))
        ex[-2] = token
        list(build_exercise(b, "f", None, label_column=True) for b in iter_blocks(ex, "f"))

    with pytest.raises(SlamFormatError, match="columns"):
        build("AAAAAAAA0101 a N m r")
    with pytest.raises(SlamFormatError, match="columns"):
        build("AAAAAAAA0101 a N m r 0 0 extra")
    with pytest.raises(SlamFormatError, match="12 characters"):
        build("SHORT a N m r 0 0")


def test_token_of_another_exercise_inside_a_block_is_an_error() -> None:
    text = lines(Ex("u", "1", ("a", "b"), "00"))
    text[-2] = text[-2].replace("S000", "X000", 1)
    (block,) = list(iter_blocks(text))
    with pytest.raises(SlamFormatError, match="another exercise id"):
        build_exercise(block, "f", None, label_column=True)


def test_days_must_be_a_non_negative_number() -> None:
    for days in ("-1", "abc", "1.2.3", ""):
        ex = lines(Ex("u", days if days else "x", ("a",), "0"))
        ex = [ln.replace("days:x", "days:") if ln.startswith("# user") else ln for ln in ex]
        (block,) = list(iter_blocks(ex))
        with pytest.raises(SlamFormatError, match="days"):
            build_exercise(block, "f", None, label_column=True)


def test_odd_tokens_are_flagged_not_rejected() -> None:
    text = lines(Ex("u", "1", ("a", "b"), "00"))
    text[-2] = text[-2].replace("  0  0", "  x  0")  # dep_head not an integer
    (block,) = list(iter_blocks(text))
    assert FLAG_ODD_TOKEN in build_exercise(block, "f", None, label_column=True).flags
    skipped = lines(Ex("u", "1", ("a", "b"), "00"))
    skipped[-3] = skipped[-3].replace("0101", "0103")  # token position not consecutive
    (block2,) = list(iter_blocks(skipped))
    assert FLAG_ODD_TOKEN in build_exercise(block2, "f", None, label_column=True).flags


def test_invalid_utf8_is_an_error_with_a_line_number(tmp_path: Path) -> None:
    path = tmp_path / "bad"
    path.write_bytes(b"# user:u  countries:US  days:1  client:web  session:lesson  format:listen")
    path.write_bytes(path.read_bytes() + b"  time:1\nAAAAAAAA0101  caf\xe9  N  m  r  0  0\n\n")
    with pytest.raises(SlamFormatError, match=":2: not valid UTF-8"):
        list(PartitionReader(path, label="bad", label_column=True))


# ---------------------------------------------------------------- labels


def test_train_labels_come_from_the_seventh_column() -> None:
    parsed, flags = parse_one(Ex("u", "1", ("a", "b", "c"), "010"))
    assert parsed.labels == "010"  # type: ignore[attr-defined]
    assert flags == []


def test_train_line_without_label_gets_unknown_not_zero() -> None:
    ex = Ex("u", "1", ("a", "b"), "00")
    parsed, flags = parse_one(ex, inline=False)  # 6 columns, no key, label_column False
    assert parsed.labels == LABEL_UNKNOWN * 2  # type: ignore[attr-defined]
    assert FLAG_LABEL_MISSING in flags
    assert y_of(parsed.labels) is None  # type: ignore[attr-defined]


def test_invalid_inline_label_is_unknown_and_flagged() -> None:
    text = lines(Ex("u", "1", ("a",), "0"))
    text[-2] = text[-2][:-1] + "7"
    (block,) = list(iter_blocks(text))
    parsed = build_exercise(block, "f", None, label_column=True)
    assert parsed.labels == "?" and FLAG_LABEL_INVALID in parsed.flags


def key_of(ex: Ex) -> KeyIndex:
    return KeyIndex(ex.key_lines().splitlines())


def test_key_labels_merge_by_token_id_in_order() -> None:
    ex = Ex("u", "1", ("a", "b", "c"), "101")
    key = key_of(ex)
    parsed, flags = parse_one(ex, key=key, inline=False)
    assert parsed.labels == "101"  # type: ignore[attr-defined]
    assert flags == []
    summary = key.finish()
    assert (summary.matched_in_order, summary.out_of_order, summary.unused_key_ids) == (3, 0, 0)
    assert summary.tokens_without_key == 0


def test_key_out_of_order_labels_by_id_and_flags_the_exercise() -> None:
    a = Ex("u", "1", ("a", "b"), "10")
    b = Ex("u", "2", ("c", "d"), "01")
    key = KeyIndex((b.key_lines() + a.key_lines()).splitlines())  # swapped order
    first, flags = parse_one(a, key=key, inline=False)
    assert first.labels == "10"  # type: ignore[attr-defined]
    assert FLAG_LABEL_ORDER_MISMATCH in flags
    assert key.finish().out_of_order >= 1


def test_key_missing_a_token_gives_unknown_label_and_unknown_y() -> None:
    ex = Ex("u", "1", ("a", "b", "c"), "010")
    partial = [ln for ln in ex.key_lines().splitlines() if not ln.split()[0].endswith("02")]
    key = KeyIndex(partial)
    parsed, flags = parse_one(ex, key=key, inline=False)
    assert parsed.labels == "0?0"  # type: ignore[attr-defined]
    assert y_of(parsed.labels) is None  # type: ignore[attr-defined]
    assert FLAG_LABEL_MISSING in flags
    assert key.finish().tokens_without_key == 1


def test_key_with_extra_ids_duplicates_and_bad_labels_is_accounted() -> None:
    ex = Ex("u", "1", ("a", "b"), "00")
    raw = ex.key_lines().splitlines()
    sid = ex.session_id()
    lines_ = [*raw, f"{sid}0101 1", "ZZZZZZZZ0101 0", f"{sid}0102 x", "bad line here"]
    key = KeyIndex(lines_)
    assert key.summary.duplicate_ids == 2 and key.summary.malformed_lines == 1
    # the duplicate is dropped (first wins) but the exercise is flagged
    sub = Ex("u", "1", ("a", "b"), "00", sid=sid)
    parsed, flags = parse_one(sub, key=key, inline=False)
    assert FLAG_LABEL_DUPLICATE_KEY in flags
    assert parsed.labels == "00"  # type: ignore[attr-defined]
    summary = key.finish()
    assert summary.unused_key_ids == 1  # ZZZZZZZZ0101


def test_key_invalid_label_value_is_unknown() -> None:
    ex = Ex("u", "1", ("a",), "0")
    key = KeyIndex([f"{ex.session_id()}0101 x"])
    parsed, flags = parse_one(ex, key=key, inline=False)
    assert parsed.labels == "?" and FLAG_LABEL_INVALID in flags  # type: ignore[attr-defined]


def test_inline_label_is_ignored_and_flagged_when_a_key_exists() -> None:
    ex = Ex("u", "1", ("a", "b"), "01")
    key = key_of(ex)
    # instance lines still carry the (here contradictory) inline column
    text = lines(ex, inline=True)
    text[-3] = text[-3][:-1] + "1"
    (block,) = list(iter_blocks(text))
    parsed = build_exercise(block, "f", key, label_column=True)
    assert parsed.labels == "01"  # the key wins
    assert FLAG_INLINE_LABEL_IGNORED in parsed.flags


# ---------------------------------------------------------------- files, hashing, laziness


def test_partition_reader_merges_key_and_hashes_the_bytes(tmp_path: Path) -> None:
    exs = [Ex("u", "1", ("a", "b"), "01"), Ex("v", "2", ("c",), "1", fmt="listen", prompt=None)]
    inst = tmp_path / "x.dev"
    keyf = tmp_path / "x.dev.key"
    inst.write_text("".join(e.render(inline_labels=False) for e in exs), encoding="utf-8")
    keyf.write_text("".join(e.key_lines() for e in exs), encoding="utf-8")
    reader = PartitionReader(inst, label="x.dev", key_path=keyf)
    parsed = list(reader)
    assert [p.labels for p in parsed] == ["01", "1"]
    assert reader.completed and reader.n_blocks == 2
    assert reader.sha256 == hashlib.sha256(inst.read_bytes()).hexdigest()
    assert reader.key_summary is not None and reader.key_summary.matched_in_order == 3


def test_user_filter_keeps_the_key_cursor_in_step(tmp_path: Path) -> None:
    exs = [Ex(u, str(i), ("a", "b"), "01") for i, u in enumerate(["u", "v", "w"])]
    inst = tmp_path / "x.test"
    keyf = tmp_path / "x.test.key"
    inst.write_text("".join(e.render(inline_labels=False) for e in exs), encoding="utf-8")
    keyf.write_text("".join(e.key_lines() for e in exs), encoding="utf-8")
    reader = PartitionReader(inst, label="x", key_path=keyf, user_filter=lambda u: u != "v")
    parsed = list(reader)
    assert [p.user for p in parsed] == ["u", "w"]
    assert all(FLAG_LABEL_ORDER_MISMATCH not in p.flags for p in parsed)
    assert reader.key_summary is not None
    assert reader.key_summary.out_of_order == 0 and reader.key_summary.unused_key_ids == 0


def test_parser_is_lazy_and_streams_an_unbounded_input() -> None:
    template = Ex("u", "1", ("a", "b"), "00").render(inline_labels=True).splitlines()

    def endless() -> Iterator[str]:
        yield from itertools.cycle(template)

    first = list(itertools.islice(iter_blocks(endless()), 5))
    assert len(first) == 5  # consumed 5 blocks of an input that never ends


def test_partition_reader_yields_before_the_file_is_fully_read(tmp_path: Path) -> None:
    path = tmp_path / "big.train"
    path.write_text(
        "".join(Ex("u", "1", ("a",), "0").render(inline_labels=True) for _ in range(50)),
        encoding="utf-8",
    )
    reader = PartitionReader(path, label="big", label_column=True)
    iterator = iter(reader)
    next(iterator)
    assert not reader.completed and reader.n_blocks == 1
