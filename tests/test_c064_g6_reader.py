"""Synthetic authorization tests; no production data is involved."""

from pathlib import Path

import pytest

from buildarticle.data.c064 import outcome_guard
from buildarticle.data.c064.g1.stream import RawBlock
from buildarticle.data.c064.g6.reader import ByteBlock, ProjectionError, project_blocks
from buildarticle.data.slam.ids import attempt_id, student_id
from buildarticle.data.splits import student_ref_of


def block(native: str, user: str, outcome: str) -> RawBlock:
    return RawBlock(1, "synthetic", {"user": user}, [f"{native}01 word N _ dep 0 {outcome}"])


def ref(user: str) -> str:
    return student_ref_of(student_id("en_es", user))


def test_mixed_partition_filters_before_decoding() -> None:
    calls: list[str] = []

    def decoder(value: str) -> int:
        calls.append(value)
        assert value != "SENTINEL"
        return int(value)

    a = attempt_id("en_es", "AAAAAAAAAA")
    records = [block("BBBBBBBBBB", "validation", "SENTINEL"),
               block("AAAAAAAAAA", "train", "1"),
               block("CCCCCCCCCC", "test", "SENTINEL")]
    result = list(project_blocks(records, {a: ref("train")}, decoder=decoder))
    assert len(result) == 1 and result[0].tokens[0].outcome == 1
    assert calls == ["1"]


def test_mismatch_duplicate_and_alignment_fail_before_decode() -> None:
    a = attempt_id("en_es", "AAAAAAAAAA")
    calls: list[str] = []

    def decoder(value: str) -> int:
        calls.append(value)
        return 0

    with pytest.raises(ProjectionError, match="authorization mismatch"):
        list(project_blocks([block("AAAAAAAAAA", "other", "SENTINEL")],
                            {a: ref("train")}, decoder=decoder))
    with pytest.raises(ProjectionError, match="duplicate"):
        list(project_blocks([block("BBBBBBBBBB", "x", "SENTINEL")] * 2, {}, decoder=decoder))
    malformed = block("AAAAAAAAAA", "train", "SENTINEL")
    malformed.token_lines[0] = malformed.token_lines[0].replace("AAAAAAAAAA01", "AAAAAAAAAA02")
    with pytest.raises(ProjectionError, match="token order"):
        list(project_blocks([malformed], {a: ref("train")}, decoder=decoder))
    assert calls == []


def test_key_sentinel_and_mismatch() -> None:
    a = attempt_id("en_es", "AAAAAAAAAA")
    train = RawBlock(1, None, {"user": "train"}, ["AAAAAAAAAA01 word N _ dep 0"])
    held = RawBlock(2, None, {"user": "test"}, ["BBBBBBBBBB01 word N _ dep 0"])
    calls: list[str] = []

    def decoder(value: str) -> int:
        calls.append(value)
        return int(value)

    result = list(project_blocks([held, train], {a: ref("train")},
                                 key_lines=["BBBBBBBBBB01 SENTINEL", "AAAAAAAAAA01 0"],
                                 decoder=decoder))
    assert len(result) == 1 and calls == ["0"]
    calls.clear()
    with pytest.raises(ProjectionError, match="alignment"):
        list(project_blocks([train], {a: ref("train")},
                            key_lines=["CCCCCCCCCC01 SENTINEL"], decoder=decoder))
    assert not calls


def test_unauthorized_non_utf8_outcomes_are_never_decoded() -> None:
    held = ByteBlock(None, {"user": "held"}, [b"BBBBBBBBBB01 word N _ dep 0 \xff"])
    assert list(project_blocks([held], {})) == []
    held_without_label = ByteBlock(None, {"user": "held"}, [b"BBBBBBBBBB01 word N _ dep 0"])
    assert list(project_blocks([held_without_label], {}, key_lines=[b"BBBBBBBBBB01 \xff"])) == []


def test_wrong_provider_partition_does_not_decode() -> None:
    event = attempt_id("en_es", "AAAAAAAAAA")
    with pytest.raises(ProjectionError, match="provider partition"):
        list(project_blocks([block("AAAAAAAAAA", "train", "SENTINEL")],
                            {event: ref("train")}, allowed_events=set()))


def test_guard_grant_is_exact_read_only_and_temporary(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(outcome_guard, "ROOT", tmp_path)
    root = tmp_path / "datasets"
    root.mkdir()
    source = root / "en_es.slam.20190204.train"
    source.write_bytes(b"synthetic")
    other = root / "fr_en.slam.20190204.train"
    other.write_bytes(b"synthetic")
    with outcome_guard.outcome_audit():
        with pytest.raises(outcome_guard.OutcomeAccessViolation):
            source.read_bytes()
        with outcome_guard._g6_source_open(source) as handle:
            assert handle.read() == b"synthetic"
            with pytest.raises(outcome_guard.OutcomeAccessViolation):
                other.read_bytes()
        with pytest.raises(outcome_guard.OutcomeAccessViolation):
            source.read_bytes()
        with pytest.raises(outcome_guard.OutcomeAccessViolation), outcome_guard._g6_source_open(other):
            pass
