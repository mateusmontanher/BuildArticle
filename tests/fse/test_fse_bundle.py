"""Offline tests of the explicitly incomplete FSE evidence bundle."""

from __future__ import annotations

import hashlib
import importlib.util
import json
import zipfile
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "fse_bundle.py"
spec = importlib.util.spec_from_file_location("fse_bundle", SCRIPT)
assert spec and spec.loader
bundle = importlib.util.module_from_spec(spec)
spec.loader.exec_module(bundle)


def put(root: Path, name: str, content: str) -> None:
    path = root / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")


def test_build_is_deterministic_inventoried_and_excludes_restricted_files(tmp_path: Path) -> None:
    root = tmp_path / "repo"
    put(root, "docs/fse/STATUS.md", "Status: blocked\n")
    put(root, "src/buildarticle/fse/module.py", "x = 1\n")
    put(root, "configs/fse/budget_authorization.json", "PRIVATE AUTHORIZATION")
    put(root, "runs/fse-v1/trajectories/private_response.json", "PRIVATE RESPONSE")
    first = tmp_path / "a" / "evidence.zip"
    second = tmp_path / "b" / "evidence.zip"
    bundle.build(root, first)
    bundle.build(root, second)
    assert first.read_bytes() == second.read_bytes()
    bundle.verify(first)
    with zipfile.ZipFile(first) as archive:
        names = set(archive.namelist())
        assert "docs/fse/STATUS.md" in names
        assert "src/buildarticle/fse/module.py" in names
        assert not any("authorization" in n or "private_response" in n for n in names)
        index = json.loads(archive.read("ARTIFACT_INDEX.json"))
        assert index["technical_status"] == "PARTIAL_BLOCKED"
        assert index["independently_audited"] is False
        assert "docs/fse/ORIGINAL_REQUEST.md" in index["missing_allowlisted_paths"]
        assert "not self-contained" in archive.read("REPRODUCTION_GUIDE.md").decode()


def test_refuses_overwrite_or_known_secret_and_never_writes_secret(tmp_path: Path) -> None:
    root = tmp_path / "repo"
    put(root, "docs/fse/STATUS.md", "safe")
    out = tmp_path / "evidence.zip"
    bundle.build(root, out)
    original = out.read_bytes()
    with pytest.raises(FileExistsError):
        bundle.build(root, out)
    assert out.read_bytes() == original
    put(root, "docs/fse/STATUS.md", "sk-proj-" + "X" * 40)
    second = tmp_path / "secret.zip"
    with pytest.raises(ValueError, match="possible secret"):
        bundle.build(root, second)
    assert not second.exists()


def test_tampered_zip_and_member_inventory_fail_verification(tmp_path: Path) -> None:
    root = tmp_path / "repo"
    put(root, "docs/fse/STATUS.md", "safe")
    out = tmp_path / "evidence.zip"
    bundle.build(root, out)
    with zipfile.ZipFile(out, "a") as archive:
        archive.writestr("extra.txt", b"extra")
    with pytest.raises(ValueError, match="sidecar hash"):
        bundle.verify(out)
    (tmp_path / "evidence.zip.sha256").write_text(
        f"{hashlib.sha256(out.read_bytes()).hexdigest()}  {out.name}\n", encoding="ascii"
    )
    with pytest.raises(ValueError, match="checksum inventory"):
        bundle.verify(out)
