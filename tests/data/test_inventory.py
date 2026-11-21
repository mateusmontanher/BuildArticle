"""Gate A inventory: classification, duplicates, canonical choice, junk, integrity."""

from __future__ import annotations

import io
import os
import random
from pathlib import Path

import pytest

from buildarticle.data import inventory as inv
from tests.data.synthetic_sources import (
    appledouble_bytes,
    key_for,
    slam_exercise,
    staple_gold,
    write_tree,
)

CONFIG_HASH = "0" * 64


def _inventory(root: Path) -> inv.SourceInventory:
    return inv.build_inventory(root, config_hash=CONFIG_HASH)


def _by_path(model: inv.SourceInventory) -> dict[str, inv.FileRecord]:
    return {f.path: f for f in model.files}


GOLD_TEXTS = {"prompt_aa": "hello there", "prompt_bb": "good night"}
GOLD = staple_gold(
    {
        "prompt_aa": [("ola", 0.75), ("oi", 0.25)],
        "prompt_bb": [("boa noite", 1.0)],
    },
    GOLD_TEXTS,
).encode()


# ------------------------------------------------------------------ classification


@pytest.mark.parametrize(
    ("path", "family", "role", "track", "partition"),
    [
        ("en_es.slam.20190204.train", "slam", "slam_instances", "en_es", "train"),
        ("es_en.slam.20190204.dev.key", "slam", "slam_labels_key", "es_en", "dev"),
        ("fr_en.slam.20190204.test", "slam", "slam_instances", "fr_en", "test"),
        (
            "staple-2020/en_pt/dev.en_pt.2020-02-20.gold.txt",
            "staple",
            "staple_gold",
            "en_pt",
            "dev",
        ),
        (
            "staple-2020-dev-blind/en_pt/dev.en_pt.2020-02-20.prompts.txt",
            "staple",
            "staple_prompts",
            "en_pt",
            "dev",
        ),
        (
            "staple-2020/en_hu/train.en_hu.aws_baseline.pred.txt",
            "staple",
            "baseline_pred",
            "en_hu",
            "train",
        ),
        ("README.md", "doc", "doc", None, None),
        ("LICENSE.md", "doc", "doc", None, None),
        ("CITING.md", "doc", "doc", None, None),
        ("CHANGELOG.md", "doc", "doc", None, None),
        ("baseline.py", "script", "script", None, None),
        ("eval.py", "script", "script", None, None),
        ("._en_es.slam.20190204.train", "junk", "junk_appledouble", None, None),
        (
            "staple-2020/en_hu/._dev.en_hu.2020-02-20.gold.txt",
            "junk",
            "junk_appledouble",
            None,
            None,
        ),
        (".DS_Store", "junk", "junk_system", None, None),
        ("notes.xyz", "unknown", "unknown", None, None),
    ],
)
def test_classify_name(
    path: str, family: str, role: str, track: str | None, partition: str | None
) -> None:
    c = inv.classify_name(path)
    assert (c.family, c.role, c.track, c.partition) == (family, role, track, partition)


def test_release_dir_is_top_level_directory() -> None:
    assert inv.classify_name("staple-2020-train/en_pt/x.txt").release_dir == "staple-2020-train"
    assert inv.classify_name("README.md").release_dir == "."


# ------------------------------------------------------------------ text scan


def test_scan_counts_slam_exercises_and_tokens() -> None:
    text = (
        slam_exercise("sess0001", 1, "u1", "0.5", ["a", "b"], labels=["0", "1"], prompt="p1")
        + slam_exercise("sess0001", 2, "u1", "0.6", ["c"], labels=["0"])
    ).encode()
    outcome = inv.scan_text_stream(io.BytesIO(text), "slam_instances")
    scan = outcome.scan
    assert scan.records["exercises"] == 2
    assert scan.records["tokens"] == 3
    assert scan.records["prompt_lines"] == 1
    assert scan.records["label_1"] == 1
    assert scan.records["label_0"] == 2
    assert scan.blocks == 2
    assert scan.utf8_valid
    assert scan.structure_ok is True
    assert scan.records["header_field:user"] == 2


def test_scan_flags_invalid_utf8_and_marks_structure_bad() -> None:
    good = slam_exercise("sess0001", 1, "u1", "0.5", ["a"], labels=["0"]).encode()
    bad = good.replace(b" a ", b" \xff\xfe ")
    outcome = inv.scan_text_stream(io.BytesIO(bad), "slam_instances")
    assert not outcome.scan.utf8_valid
    assert outcome.scan.invalid_utf8_lines == 1
    assert outcome.scan.structure_ok is False
    assert any("UTF-8" in n for n in outcome.scan.structure_notes)


def test_scan_detects_mixed_columns() -> None:
    text = (
        slam_exercise("sess0001", 1, "u1", "0.5", ["a"], labels=["0"])
        + slam_exercise("sess0001", 2, "u1", "0.6", ["b"])
    ).encode()
    outcome = inv.scan_text_stream(io.BytesIO(text), "slam_instances")
    assert outcome.scan.structure_ok is False


def test_scan_staple_gold_counts() -> None:
    outcome = inv.scan_text_stream(io.BytesIO(GOLD), "staple_gold")
    assert outcome.scan.records["prompts"] == 2
    assert outcome.scan.records["alternatives"] == 3
    assert outcome.scan.structure_ok is True


def test_overlong_line_is_bounded(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(inv, "MAX_LINE_BYTES", 16)
    outcome = inv.scan_text_stream(io.BytesIO(b"x" * 100 + b"\nshort\n"), "doc")
    assert outcome.scan.overlong_lines == 1
    assert outcome.scan.lines == 2


def test_sample_is_sanitised_and_bounded() -> None:
    long_line = "# user:SECRETID  countries:US  " + "x" * 500
    head = (long_line + "\nbell\x07 char\n").encode()
    lines, hexhead = inv.sample_from_head(head)
    assert hexhead is None
    assert "SECRETID" not in lines[0]
    assert "<redacted>" in lines[0]
    assert all(len(line) <= inv.SAMPLE_LINE_CHARS for line in lines)
    assert "\x07" not in lines[1]


def test_binary_sample_is_hex_only() -> None:
    lines, hexhead = inv.sample_from_head(b"\x00\x05\x16\x07abc")
    assert lines == []
    assert hexhead is not None and hexhead.startswith("00051607")


# ------------------------------------------------------------------ duplicates


def test_exact_duplicates_pick_most_complete_release_dir(tmp_path: Path) -> None:
    root = write_tree(
        tmp_path / "src",
        {
            "full/en_pt/train.en_pt.2020-01-13.gold.txt": GOLD,
            "full/en_pt/dev.en_pt.2020-02-20.gold.txt": GOLD + b"# extra\n",
            "full/en_pt/test.en_pt.2020-02-20.gold.txt": GOLD + b"# more\n",
            "part/en_pt/train.en_pt.2020-01-13.gold.txt": GOLD,
        },
    )
    model = _inventory(root)
    (group,) = model.duplicate_groups
    assert group.duplicate_class == "EXACT_FILE_DUPLICATE"
    assert group.canonical == "full/en_pt/train.en_pt.2020-01-13.gold.txt"
    assert group.excluded == ["part/en_pt/train.en_pt.2020-01-13.gold.txt"]
    assert group.completeness_by_member["full/en_pt/train.en_pt.2020-01-13.gold.txt"] == 3
    assert group.completeness_by_member["part/en_pt/train.en_pt.2020-01-13.gold.txt"] == 1


def test_canonical_does_not_depend_on_name_order(tmp_path: Path) -> None:
    # the lexicographically FIRST directory is the incomplete one; it must still lose
    root = write_tree(
        tmp_path / "src",
        {
            "a-partial/en_pt/train.en_pt.2020-01-13.gold.txt": GOLD,
            "z-full/en_pt/train.en_pt.2020-01-13.gold.txt": GOLD,
            "z-full/en_pt/dev.en_pt.2020-02-20.gold.txt": GOLD + b"#1\n",
        },
    )
    (group,) = _inventory(root).duplicate_groups
    assert group.canonical.startswith("z-full/")


def test_same_content_different_filename_is_exact_duplicate(tmp_path: Path) -> None:
    root = write_tree(tmp_path / "src", {"one.txt": b"same bytes\n", "two.dat": b"same bytes\n"})
    model = _inventory(root)
    (group,) = model.duplicate_groups
    assert sorted(group.members) == ["one.txt", "two.dat"]
    assert model.same_name_different_content == []


def test_same_filename_different_content_is_not_a_duplicate(tmp_path: Path) -> None:
    root = write_tree(tmp_path / "src", {"a/data.txt": b"alpha\n", "b/data.txt": b"beta\n"})
    model = _inventory(root)
    assert model.duplicate_groups == []
    (collision,) = model.same_name_different_content
    assert collision.name == "data.txt"
    assert collision.distinct_sha256 == 2


def test_crlf_bom_trailing_space_is_content_duplicate_not_exact(tmp_path: Path) -> None:
    lf = b"first line\nsecond line\n"
    crlf = b"\xef\xbb\xbffirst line  \r\nsecond line\t\r\n\r\n"
    root = write_tree(tmp_path / "src", {"lf.txt": lf, "z_longer_name_crlf.txt": crlf})
    model = _inventory(root)
    (group,) = model.duplicate_groups
    assert group.duplicate_class == "EXACT_CONTENT_DUPLICATE"
    assert group.canonical == "lf.txt"  # canonical text form wins over a shorter path
    assert group.excluded == ["z_longer_name_crlf.txt"]
    records = _by_path(model)
    assert records["lf.txt"].sha256 != records["z_longer_name_crlf.txt"].sha256
    assert records["z_longer_name_crlf.txt"].scan is not None
    assert records["z_longer_name_crlf.txt"].scan.has_bom


def test_crlf_variant_loses_even_if_path_sorts_first(tmp_path: Path) -> None:
    lf = b"x\ny\n"
    crlf = b"x\r\ny\r\n"
    root = write_tree(tmp_path / "src", {"a_crlf.txt": crlf, "b_lf.txt": lf})
    (group,) = _inventory(root).duplicate_groups
    assert group.canonical == "b_lf.txt"


def test_empty_files_are_listed_but_never_grouped(tmp_path: Path) -> None:
    root = write_tree(tmp_path / "src", {"e1.txt": b"", "d/e2.txt": b"", "real.txt": b"x\n"})
    model = _inventory(root)
    assert model.empty_files == ["d/e2.txt", "e1.txt"]
    assert model.duplicate_groups == []
    assert model.totals.empty_files == 2


def test_canonical_selection_is_stable_under_shuffling(tmp_path: Path) -> None:
    root = write_tree(
        tmp_path / "src",
        {
            "r1/en_pt/train.en_pt.2020-01-13.gold.txt": GOLD,
            "r2/en_pt/train.en_pt.2020-01-13.gold.txt": GOLD,
            "r2/en_pt/dev.en_pt.2020-02-20.gold.txt": GOLD + b"#d\n",
            "r3/en_pt/train.en_pt.2020-01-13.gold.txt": GOLD,
            "lf.txt": b"a\n",
            "crlf.txt": b"a\r\n",
        },
    )
    files = _inventory(root).files
    reference = [g.model_dump() for g in inv.build_duplicate_groups(files)]
    rng = random.Random(7)
    for _ in range(10):
        shuffled = list(files)
        rng.shuffle(shuffled)
        assert [g.model_dump() for g in inv.build_duplicate_groups(shuffled)] == reference


# ------------------------------------------------------------------ junk


def test_appledouble_magic_empty_and_unverified(tmp_path: Path) -> None:
    root = write_tree(
        tmp_path / "src",
        {
            "data.txt": b"payload\n",
            "._data.txt": appledouble_bytes("com.apple.quarantine"),
            "._empty": b"",
            "._not_apple": b"plain text, no magic bytes\n",
        },
    )
    model = _inventory(root)
    canonical = inv.build_canonical_sources(model, slam_tracks=[], staple_tracks=[])
    records = _by_path(model)
    apple = records["._data.txt"].appledouble
    assert apple is not None
    assert apple.verdict == "magic_ok"
    assert apple.entry_ids == [2, 9]
    assert "com.apple.quarantine" in apple.xattr_names
    empty = records["._empty"].appledouble
    assert empty is not None and empty.verdict == "empty"
    odd = records["._not_apple"].appledouble
    assert odd is not None and odd.verdict == "magic_mismatch"
    status = {e.path: e.status for e in canonical.entries}
    assert status["._data.txt"] == "EXCLUDE_JUNK"
    assert status["._empty"] == "EXCLUDE_JUNK"
    assert status["._not_apple"] == "NOT_NEEDED"  # unverified: do not call it junk
    assert model.totals.appledouble_files == 3
    assert model.duplicate_groups == []  # junk never forms duplicate groups


def test_identical_appledouble_files_are_not_duplicate_groups(tmp_path: Path) -> None:
    blob = appledouble_bytes()
    root = write_tree(tmp_path / "src", {"._a": blob, "._b": blob, "x.txt": b"x\n"})
    assert _inventory(root).duplicate_groups == []


# ------------------------------------------------------------------ required sources


def test_missing_required_source_is_reported_with_companion_evidence(tmp_path: Path) -> None:
    train = slam_exercise("sess0001", 1, "u1", "0.1", ["a"], labels=["0"])
    files: dict[str, bytes] = {"._es_en.slam.20190204.train": appledouble_bytes()}
    for track in ("en_es", "es_en"):
        dev_session, test_session = f"d{track}01", f"t{track}01"
        dev = slam_exercise(dev_session, 1, "u1", "5.0", [track])
        test = slam_exercise(test_session, 1, "u1", "9.0", [track])
        files[f"{track}.slam.20190204.dev"] = dev.encode()
        files[f"{track}.slam.20190204.dev.key"] = key_for(dev_session, 1, ["0"]).encode()
        files[f"{track}.slam.20190204.test"] = test.encode()
        files[f"{track}.slam.20190204.test.key"] = key_for(test_session, 1, ["0"]).encode()
    files["en_es.slam.20190204.train"] = train.encode()
    root = write_tree(tmp_path / "src", files)
    model = _inventory(root)
    canonical = inv.build_canonical_sources(model, slam_tracks=["en_es", "es_en"], staple_tracks=[])
    missing = [e for e in canonical.entries if e.status == "MISSING_REQUIRED"]
    assert [(e.track, e.partition, e.role) for e in missing] == [
        ("es_en", "train", "slam_instances")
    ]
    assert missing[0].path is None
    assert any("._es_en.slam.20190204.train" in ev for ev in missing[0].evidence)
    assert canonical.summary["MISSING_REQUIRED"] == 1


def test_unrequired_staple_tracks_are_not_needed(tmp_path: Path) -> None:
    root = write_tree(
        tmp_path / "src",
        {
            "staple-2020/en_pt/train.en_pt.2020-01-13.gold.txt": GOLD,
            "staple-2020/en_hu/train.en_hu.2020-01-13.gold.txt": GOLD + b"#h\n",
        },
    )
    canonical = inv.build_canonical_sources(
        _inventory(root), slam_tracks=[], staple_tracks=["en_pt"]
    )
    status = {e.track: e.status for e in canonical.entries if e.role == "staple_gold" and e.path}
    assert status == {"en_hu": "NOT_NEEDED", "en_pt": "INGEST"}
    missing = {(e.track, e.partition) for e in canonical.entries if e.status == "MISSING_REQUIRED"}
    assert missing == {("en_pt", "dev"), ("en_pt", "test")}


# ------------------------------------------------------------------ immutability / determinism


def _snapshot(root: Path) -> dict[str, tuple[int, int]]:
    out: dict[str, tuple[int, int]] = {}
    for dirpath, _dirs, names in os.walk(root):
        for name in names:
            path = Path(dirpath) / name
            stat = path.stat()
            out[path.relative_to(root).as_posix()] = (stat.st_size, stat.st_mtime_ns)
    return out


def test_inventory_never_modifies_the_source_folder(tmp_path: Path) -> None:
    root = write_tree(
        tmp_path / "src",
        {
            "a.txt": b"a\n",
            "d/b.txt": b"b\n",
            "._a.txt": appledouble_bytes(),
            "en_es.slam.20190204.train": slam_exercise(
                "sess0001", 1, "u1", "0.1", ["w"], labels=["0"]
            ).encode(),
        },
    )
    before_tree = inv.compute_tree_digest(root)
    before_stat = _snapshot(root)
    model = _inventory(root)
    inv.build_canonical_sources(model, slam_tracks=["en_es"], staple_tracks=[])
    assert inv.compute_tree_digest(root) == before_tree == model.source_tree_sha256
    assert _snapshot(root) == before_stat
    assert sorted(p.name for p in root.iterdir()) == sorted(
        ["a.txt", "d", "._a.txt", "en_es.slam.20190204.train"]
    )


def test_writer_refuses_to_write_inside_source(tmp_path: Path) -> None:
    root = write_tree(tmp_path / "src", {"a.txt": b"a\n"})
    with pytest.raises(PermissionError):
        inv.write_bytes_outside(root / "manifest.json", b"{}", forbidden_root=root)
    with pytest.raises(PermissionError):
        inv.write_bytes_outside(root / "sub" / "m.json", b"{}", forbidden_root=root)
    assert not (root / "manifest.json").exists()
    inv.write_bytes_outside(tmp_path / "out" / "m.json", b"{}", forbidden_root=root)
    assert (tmp_path / "out" / "m.json").read_bytes() == b"{}"


def test_inventory_json_and_csv_are_deterministic(tmp_path: Path) -> None:
    root = write_tree(
        tmp_path / "src",
        {"b.txt": b"b\n", "a.txt": b"a\n", "d/c.txt": b"c\n", "d2/c.txt": b"c\n"},
    )
    first = _inventory(root)
    second = _inventory(root)
    canon1 = inv.build_canonical_sources(first, slam_tracks=[], staple_tracks=[])
    canon2 = inv.build_canonical_sources(second, slam_tracks=[], staple_tracks=[])
    assert inv.dumps_json(first) == inv.dumps_json(second)
    assert inv.inventory_csv(first, canon1) == inv.inventory_csv(second, canon2)
    assert inv.dumps_json(canon1) == inv.dumps_json(canon2)
    assert b"\r" not in inv.dumps_json(first)
    assert [f.path for f in first.files] == sorted(f.path for f in first.files)


def test_walk_includes_hidden_files_and_is_sorted(tmp_path: Path) -> None:
    root = write_tree(tmp_path / "src", {".hidden": b"h\n", "b/.x": b"x\n", "a.txt": b"a\n"})
    files, dirs = inv.walk_source(root)
    assert files == [".hidden", "a.txt", "b/.x"]
    assert dirs == ["b"]


def test_symlink_is_listed_not_followed(tmp_path: Path) -> None:
    root = write_tree(tmp_path / "src", {"real.txt": b"real\n"})
    link = root / "link.txt"
    try:
        link.symlink_to(root / "real.txt")
    except (OSError, NotImplementedError):
        pytest.skip("symlinks not available on this platform")
    model = _inventory(root)
    record = _by_path(model)["link.txt"]
    assert record.kind == "symlink"
    assert record.sha256 is None
    assert model.totals.symlinks == 1
    assert model.duplicate_groups == []


def test_module_has_no_destructive_calls() -> None:
    source = Path(inv.__file__).read_text(encoding="utf-8")
    sources_py = (Path(inv.__file__).parent / "sources.py").read_text(encoding="utf-8")
    for text in (source, sources_py):
        for token in ("unlink(", "rmtree", "os.remove", ".chmod(", ".rename(", "shutil.move"):
            assert token not in text
    assert sources_py.count(".write_") == 0
