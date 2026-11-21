"""Id re-encoding (injective, project-valid) and the item key."""

from __future__ import annotations

import hashlib
import itertools
import re

import pytest

from buildarticle.data.slam.ids import (
    attempt_id,
    decode_native,
    encode_native,
    item_id,
    item_key_of,
    namespaced,
    student_id,
    user_key,
)
from buildarticle.schemas.ids import ID_MAX_LENGTH, ID_PATTERN

_ID = re.compile(ID_PATTERN)


@pytest.mark.parametrize("raw", ["Qx7zKp2+", "+Tn4WmR8", "a/b+c", "plain", "A.B-C_D", "é/ü", ""])
def test_encoding_round_trips(raw: str) -> None:
    assert decode_native(encode_native(raw)) == raw


def test_encoding_is_injective_on_an_adversarial_alphabet() -> None:
    alphabet = "a+/-_.2e"
    seen: dict[str, str] = {}
    for length in range(0, 5):
        for chars in itertools.product(alphabet, repeat=length):
            raw = "".join(chars)
            encoded = encode_native(raw)
            assert seen.setdefault(encoded, raw) == raw, (raw, seen[encoded])


def test_plus_and_slash_do_not_collide_with_native_dash_and_underscore() -> None:
    assert len({encode_native(x) for x in ("a+", "a-", "a/", "a_")}) == 4


@pytest.mark.parametrize("raw", ["Qx7zKp2+", "+Tn4WmR8", "a/b+c", "A9", "/x"])
def test_namespaced_ids_satisfy_the_project_pattern_even_when_native_ones_do_not(
    raw: str,
) -> None:
    for pid in (student_id("en_es", raw), attempt_id("fr_en", raw), namespaced("es_en", "x", raw)):
        assert _ID.match(pid), pid
        assert len(pid) <= ID_MAX_LENGTH
    assert not _ID.match("+Tn4WmR8")  # the native id would have been rejected


def test_ids_are_namespaced_by_track_and_kind() -> None:
    assert student_id("en_es", "abc") == "slam.en_es.u.abc"
    assert student_id("fr_en", "abc") != student_id("en_es", "abc")
    assert attempt_id("en_es", "abc") == "slam.en_es.a.abc"
    assert attempt_id("en_es", "abc", 2) == "slam.en_es.a.abc.dup2"
    assert attempt_id("en_es", "abc", 2) != attempt_id("en_es", "abc", 1)
    assert item_id("en_es", "f" * 64) == f"slam.en_es.i.{'f' * 64}"
    assert student_id("en_es", "abc") != attempt_id("en_es", "abc")


def test_track_cannot_break_the_id() -> None:
    with pytest.raises(ValueError, match="track"):
        student_id("en/es", "abc")


def test_user_key_is_sha256_of_the_raw_id_alone() -> None:
    assert user_key("Qx7zKp2+") == hashlib.sha256(b"Qx7zKp2+").hexdigest()
    assert user_key("a") != user_key("b")


TOKENS = (("I", "PRON", "Case=Nom", "nsubj", "2"), ("am", "VERB", "Mood=Ind", "ROOT", "0"))


def test_item_key_is_deterministic_and_content_addressed() -> None:
    key = item_key_of("en_es", "reverse_tap", TOKENS)
    assert key == item_key_of("en_es", "reverse_tap", list(TOKENS))
    assert re.fullmatch(r"[0-9a-f]{64}", key)


@pytest.mark.parametrize(
    "variant",
    [
        ("fr_en", "reverse_tap", TOKENS),
        ("en_es", "listen", TOKENS),
        ("en_es", "reverse_tap", TOKENS[::-1]),
        ("en_es", "reverse_tap", (("I", "PRON", "Case=Nom", "nsubj", "2"),)),
        (
            "en_es",
            "reverse_tap",
            (("I", "PRON", "Case=Acc", "nsubj", "2"), TOKENS[1]),
        ),  # morph
        (
            "en_es",
            "reverse_tap",
            (("I", "PRON", "Case=Nom", "nsubj", "1"), TOKENS[1]),
        ),  # dependency head
        (
            "en_es",
            "reverse_tap",
            (("I", "NOUN", "Case=Nom", "nsubj", "2"), TOKENS[1]),
        ),  # pos
        (
            "en_es",
            "reverse_tap",
            (("I", "PRON", "Case=Nom", "obj", "2"), TOKENS[1]),
        ),  # dependency label
    ],
)
def test_item_key_changes_with_track_format_and_every_token_attribute(
    variant: tuple[str, str, tuple[tuple[str, str, str, str, str], ...]],
) -> None:
    track, fmt, tokens = variant
    assert item_key_of(track, fmt, tokens) != item_key_of("en_es", "reverse_tap", TOKENS)


def test_item_key_has_no_prompt_or_outcome_input() -> None:
    # the signature takes only track, format and tokens: nothing else can influence the key
    import inspect

    assert list(inspect.signature(item_key_of).parameters) == ["track", "fmt", "tokens"]


def test_item_key_treats_dep_head_numerically() -> None:
    a = item_key_of("en_es", "listen", (("a", "N", "m", "d", "03"),))
    b = item_key_of("en_es", "listen", (("a", "N", "m", "d", "3"),))
    assert a == b
