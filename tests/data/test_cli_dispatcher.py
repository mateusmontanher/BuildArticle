"""The data CLI: extensible dispatcher plus an end-to-end inventory run on a synthetic tree."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from buildarticle.data import cli
from buildarticle.data import inventory as inv
from tests.data.synthetic_sources import (
    key_for,
    slam_exercise,
    staple_gold,
    write_tree,
)

EXT = "tests.data.ext_command_fixture"


def _noop(_parser: object) -> None:
    return None


def _zero(_args: object) -> int:
    return 0


def test_builtin_inventory_command_is_registered() -> None:
    registry = cli.load_registry()
    assert "inventory" in registry
    assert "inventory" in registry.names()


def test_duplicate_registration_is_rejected() -> None:
    registry = cli.Registry()
    command = cli.Subcommand(name="x", help="h", configure=_noop, run=_zero)
    registry.add(command)
    with pytest.raises(cli.DuplicateSubcommandError):
        registry.add(command)


@pytest.mark.parametrize("bad", ["", " pad", "has space"])
def test_invalid_subcommand_names_are_rejected(bad: str) -> None:
    registry = cli.Registry()
    with pytest.raises(ValueError, match="invalid subcommand name"):
        registry.add(cli.Subcommand(name=bad, help="h", configure=_noop, run=_zero))


def test_extension_module_registers_its_own_subcommand(capsys: pytest.CaptureFixture[str]) -> None:
    code = cli.main(["ext-demo", "--value", "42"], extra_modules=[EXT])
    assert code == 7
    assert capsys.readouterr().out.strip() == "ext ran with 42"


def test_extension_via_environment_variable(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv(cli.ENV_MODULES, f"  {EXT} , ")
    assert cli.main(["ext-demo"]) == 7
    assert "ext ran with x" in capsys.readouterr().out


def test_broken_extension_is_skipped_with_a_warning(capsys: pytest.CaptureFixture[str]) -> None:
    registry = cli.load_registry(["buildarticle.data.does_not_exist_commands"])
    assert "inventory" in registry
    assert "cannot load command module" in capsys.readouterr().err


def test_module_without_register_function_warns(capsys: pytest.CaptureFixture[str]) -> None:
    registry = cli.load_registry(["buildarticle.data.cli"])  # has no register_commands
    assert "inventory" in registry
    assert "no register_commands" in capsys.readouterr().err


def test_no_subcommand_prints_help_and_returns_two(capsys: pytest.CaptureFixture[str]) -> None:
    assert cli.main([]) == 2
    assert "inventory" in capsys.readouterr().out


def test_discovery_finds_commands_modules_by_convention(tmp_path: Path) -> None:
    write_tree(
        tmp_path,
        {
            "slam/commands.py": b"",
            "taxonomy/__init__.py": b"",
            "taxonomy/taxonomy_commands.py": b"",
            "splits.py": b"",
            "slam/other.py": b"",
        },
    )
    assert cli.discover_command_modules(tmp_path) == [
        "buildarticle.data.slam.commands",
        "buildarticle.data.taxonomy.taxonomy_commands",
    ]


def _make_source(root: Path) -> None:
    text = {"prompt_aa": "hello there"}
    write_tree(
        root,
        {
            "README.md": b"# readme\n",
            "en_es.slam.20190204.train": slam_exercise(
                "sess0001", 1, "uid1", "0.1", ["a", "b"], labels=["0", "1"], prompt="Hola"
            ).encode(),
            "en_es.slam.20190204.dev": slam_exercise("sess0002", 1, "uid1", "7.2", ["a"]).encode(),
            "en_es.slam.20190204.dev.key": key_for("sess0002", 1, ["0"]).encode(),
            "staple-2020/en_pt/train.en_pt.2020-01-13.gold.txt": staple_gold(
                {"prompt_aa": [("ola", 1.0)]}, text
            ).encode(),
            "staple-2020-train/en_pt/train.en_pt.2020-01-13.gold.txt": staple_gold(
                {"prompt_aa": [("ola", 1.0)]}, text
            ).encode(),
        },
    )


def test_cli_inventory_end_to_end_is_byte_stable(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    source = tmp_path / "datasets"
    _make_source(source)
    before = inv.compute_tree_digest(source)
    out1, rep1 = tmp_path / "out1", tmp_path / "rep1"
    out2, rep2 = tmp_path / "out2", tmp_path / "rep2"
    for out, rep in ((out1, rep1), (out2, rep2)):
        code = cli.main(
            [
                "inventory",
                "--source",
                str(source),
                "--out",
                str(out),
                "--report",
                str(rep),
                "--quiet",
                "--generated-at",
                "2026-01-01T00:00:00+00:00",
            ]
        )
        assert code == 0
    assert inv.compute_tree_digest(source) == before
    for name in (
        "source-inventory.json",
        "source-inventory.csv",
        "canonical-sources.json",
        "source-profile.json",
    ):
        assert (out1 / name).read_bytes() == (out2 / name).read_bytes(), name
    assert (rep1 / "source-audit.md").read_bytes() == (rep2 / "source-audit.md").read_bytes()
    canonical = json.loads((out1 / "canonical-sources.json").read_text(encoding="utf-8"))
    statuses = {(e["track"], e["partition"], e["role"], e["status"]) for e in canonical["entries"]}
    assert ("en_pt", "train", "staple_gold", "INGEST") in statuses
    assert ("es_en", "train", "slam_instances", "MISSING_REQUIRED") in statuses
    excluded = [e for e in canonical["entries"] if e["status"] == "EXCLUDE_DUPLICATE"]
    assert [e["path"] for e in excluded] == [
        "staple-2020-train/en_pt/train.en_pt.2020-01-13.gold.txt"
    ]
    meta = json.loads((out1 / "source-inventory.run.json").read_text(encoding="utf-8"))
    assert meta["generated_at"] == "2026-01-01T00:00:00+00:00"
    assert meta["source_tree_unchanged"] is True
    assert meta["source_tree_sha256"] == before
    # the pseudonymous user id must not reach any tracked output
    for path in (*out1.iterdir(), *rep1.iterdir()):
        assert "uid1" not in path.read_text(encoding="utf-8"), path.name
    capsys.readouterr()


def test_cli_refuses_output_inside_source(tmp_path: Path) -> None:
    source = tmp_path / "datasets"
    _make_source(source)
    with pytest.raises(PermissionError):
        cli.main(
            [
                "inventory",
                "--source",
                str(source),
                "--out",
                str(source / "manifests"),
                "--report",
                str(tmp_path / "rep"),
                "--quiet",
                "--no-profile",
            ]
        )
    assert not (source / "manifests").exists()


def test_cli_missing_source_returns_error(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    code = cli.main(["inventory", "--source", str(tmp_path / "nope"), "--quiet"])
    assert code == 1
    assert "source folder not found" in capsys.readouterr().err
