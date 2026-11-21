"""Archive handling: members are listed and hashed without extracting anything."""

from __future__ import annotations

import gzip
import io
import tarfile
import zipfile
from pathlib import Path

from buildarticle.data import inventory as inv
from tests.data.synthetic_sources import write_tree

LOOSE = b"loose file content\n"
OTHER = b"another member\n"


def _inventory(root: Path) -> inv.SourceInventory:
    return inv.build_inventory(root, config_hash="0" * 64)


def _make_zip(path: Path, members: dict[str, bytes]) -> None:
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as zf:
        for name, data in members.items():
            zf.writestr(name, data)


def _make_targz(path: Path, members: dict[str, bytes]) -> None:
    with tarfile.open(path, "w:gz") as tf:
        for name, data in members.items():
            info = tarfile.TarInfo(name)
            info.size = len(data)
            tf.addfile(info, io.BytesIO(data))


def test_zip_members_are_listed_and_duplicate_loose_files(tmp_path: Path) -> None:
    root = write_tree(tmp_path / "src", {"loose.txt": LOOSE})
    _make_zip(root / "bundle.zip", {"inner/copy.txt": LOOSE, "inner/other.txt": OTHER})
    before = sorted(p.name for p in root.rglob("*"))
    model = _inventory(root)
    assert sorted(p.name for p in root.rglob("*")) == before  # nothing extracted
    records = {f.path: f for f in model.files}
    assert "bundle.zip!/inner/copy.txt" in records
    member = records["bundle.zip!/inner/copy.txt"]
    assert member.kind == "archive_member"
    assert member.container == "bundle.zip"
    assert member.sha256 == records["loose.txt"].sha256
    archive = records["bundle.zip"].archive
    assert archive is not None
    assert archive.format == "zip"
    assert archive.member_files == 2
    assert archive.uncompressed_bytes == len(LOOSE) + len(OTHER)
    assert archive.compression.startswith("zip:")
    assert model.totals.archives == 1
    assert model.totals.archive_members == 2
    (group,) = model.duplicate_groups
    assert group.duplicate_class == "EXACT_FILE_DUPLICATE"
    assert group.canonical == "loose.txt"  # a loose file beats an archive member
    assert group.excluded == ["bundle.zip!/inner/copy.txt"]


def test_targz_members_duplicate_loose_files(tmp_path: Path) -> None:
    root = write_tree(tmp_path / "src", {"loose.txt": LOOSE})
    _make_targz(root / "bundle.tar.gz", {"d/copy.txt": LOOSE, "d/new.txt": b"new\n"})
    model = _inventory(root)
    records = {f.path: f for f in model.files}
    archive = records["bundle.tar.gz"].archive
    assert archive is not None
    assert archive.format == "tar.gz"
    assert archive.member_files == 2
    assert records["bundle.tar.gz!/d/copy.txt"].sha256 == records["loose.txt"].sha256
    (group,) = model.duplicate_groups
    assert group.canonical == "loose.txt"
    assert group.excluded == ["bundle.tar.gz!/d/copy.txt"]


def test_plain_gzip_single_member(tmp_path: Path) -> None:
    root = write_tree(tmp_path / "src", {"loose.txt": LOOSE})
    with gzip.open(root / "loose.txt.gz", "wb") as handle:
        handle.write(LOOSE)
    model = _inventory(root)
    records = {f.path: f for f in model.files}
    archive = records["loose.txt.gz"].archive
    assert archive is not None and archive.format == "gzip"
    assert records["loose.txt.gz!/loose.txt"].sha256 == records["loose.txt"].sha256


def test_archive_member_with_unsafe_name_is_flagged_not_extracted(tmp_path: Path) -> None:
    root = write_tree(tmp_path / "src", {})
    _make_zip(root / "evil.zip", {"../escape.txt": b"x\n", "ok.txt": b"y\n"})
    model = _inventory(root)
    archive = {f.path: f for f in model.files}["evil.zip"].archive
    assert archive is not None
    assert archive.unsafe_member_names == ["../escape.txt"]
    assert not (tmp_path / "escape.txt").exists()


def test_corrupt_zip_is_reported_not_raised(tmp_path: Path) -> None:
    root = write_tree(tmp_path / "src", {})
    _make_zip(root / "good.zip", {"a.txt": b"a" * 5000})
    data = (root / "good.zip").read_bytes()
    (root / "broken.zip").write_bytes(data[: len(data) // 2])
    (root / "fake.zip").write_bytes(b"this is not a zip file at all\n")
    model = _inventory(root)
    records = {f.path: f for f in model.files}
    broken = records["broken.zip"].archive
    assert broken is not None
    assert broken.errors
    assert broken.member_files == 0
    fake = records["fake.zip"].archive
    assert fake is not None
    assert fake.format == "unrecognised"
    assert fake.errors
    assert records["broken.zip"].sha256 is not None  # the container itself is still hashed


def test_corrupt_gzip_member_error_is_recorded(tmp_path: Path) -> None:
    root = write_tree(tmp_path / "src", {})
    with gzip.open(root / "x.gz", "wb") as handle:
        handle.write(b"hello world " * 1000)
    data = (root / "x.gz").read_bytes()
    (root / "x.gz").write_bytes(data[:-20])  # truncate the trailer and some payload
    model = _inventory(root)
    archive = {f.path: f for f in model.files}["x.gz"].archive
    assert archive is not None
    assert archive.errors


def test_nested_archive_is_listed_not_descended(tmp_path: Path) -> None:
    root = write_tree(tmp_path / "src", {})
    inner = tmp_path / "inner.zip"
    _make_zip(inner, {"deep.txt": b"deep\n"})
    _make_zip(root / "outer.zip", {"inner.zip": inner.read_bytes()})
    model = _inventory(root)
    outer = {f.path: f for f in model.files}["outer.zip"].archive
    assert outer is not None
    assert outer.nested_archives == ["inner.zip"]
    assert not any("deep.txt" in f.path for f in model.files)


def test_archive_extraction_is_never_attempted(tmp_path: Path) -> None:
    root = write_tree(tmp_path / "src", {})
    _make_zip(root / "a.zip", {"m.txt": b"m\n"})
    digest = inv.compute_tree_digest(root)
    _inventory(root)
    assert inv.compute_tree_digest(root) == digest
    assert [p.name for p in root.iterdir()] == ["a.zip"]
