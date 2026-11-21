"""Extensible command dispatcher: ``python -m buildarticle.data <subcommand> ...``.

The dispatcher is deliberately small: a registry of :class:`Subcommand` objects plus a
loader that finds the modules which contribute subcommands. Standard library only.

Extension point (documented in ``docs/data-sources.md``)
--------------------------------------------------------
A module contributes subcommands by defining::

    def register_commands(registry: Registry) -> None:
        registry.add(Subcommand(name="slam-build", help="...", configure=..., run=...))

and is picked up automatically if it is

1. one of the built-in modules (:data:`BUILTIN_MODULES`), or
2. a file named ``commands.py`` or ``*_commands.py`` anywhere under ``buildarticle/data/``
   (for example ``buildarticle/data/slam/commands.py``; no edit of this file needed), or
3. named in the environment variable ``BUILDARTICLE_DATA_COMMAND_MODULES`` (comma separated
   dotted module names; used by tests and by out-of-tree extensions).

A discovered module that fails to import prints a warning on stderr and is skipped, so a
half-written extension cannot break ``inventory``. A subcommand ``run`` callable receives the
parsed :class:`argparse.Namespace` and returns the process exit code. Names must be unique;
registering a duplicate raises :class:`DuplicateSubcommandError`.
"""

from __future__ import annotations

import argparse
import importlib
import os
import sys
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path

PROG = "python -m buildarticle.data"
ENV_MODULES = "BUILDARTICLE_DATA_COMMAND_MODULES"
BUILTIN_MODULES: tuple[str, ...] = ("buildarticle.data.inventory",)
_PACKAGE = "buildarticle.data"


class DuplicateSubcommandError(ValueError):
    """Raised when two modules try to register the same subcommand name."""


@dataclass(frozen=True)
class Subcommand:
    """One subcommand: how to declare its arguments and how to run it."""

    name: str
    help: str
    configure: Callable[[argparse.ArgumentParser], None]
    run: Callable[[argparse.Namespace], int]


class Registry:
    """Name to :class:`Subcommand` mapping with duplicate protection."""

    def __init__(self) -> None:
        self._commands: dict[str, Subcommand] = {}

    def add(self, command: Subcommand) -> None:
        if not command.name or command.name != command.name.strip() or " " in command.name:
            raise ValueError(f"invalid subcommand name {command.name!r}")
        if command.name in self._commands:
            raise DuplicateSubcommandError(f"subcommand {command.name!r} is already registered")
        self._commands[command.name] = command

    def names(self) -> list[str]:
        return sorted(self._commands)

    def get(self, name: str) -> Subcommand:
        return self._commands[name]

    def __contains__(self, name: object) -> bool:
        return name in self._commands

    def __len__(self) -> int:
        return len(self._commands)


def discover_command_modules(package_dir: Path | None = None) -> list[str]:
    """Dotted names of ``commands.py`` / ``*_commands.py`` modules under ``buildarticle/data``."""
    base = package_dir if package_dir is not None else Path(__file__).resolve().parent
    found: set[str] = set()
    for pattern in ("commands.py", "*_commands.py"):
        for path in base.rglob(pattern):
            if "__pycache__" in path.parts:
                continue
            relative = path.relative_to(base).with_suffix("")
            found.add(".".join((_PACKAGE, *relative.parts)))
    return sorted(found)


def _module_list(extra: Sequence[str] = ()) -> list[str]:
    modules: list[str] = list(BUILTIN_MODULES)
    modules.extend(discover_command_modules())
    env = os.environ.get(ENV_MODULES, "")
    modules.extend(part.strip() for part in env.split(",") if part.strip())
    modules.extend(extra)
    seen: set[str] = set()
    ordered: list[str] = []
    for module in modules:
        if module not in seen:
            seen.add(module)
            ordered.append(module)
    return ordered


def load_registry(extra_modules: Sequence[str] = ()) -> Registry:
    """Build a registry from the built-in, discovered and environment-named modules."""
    registry = Registry()
    for module_name in _module_list(extra_modules):
        try:
            module = importlib.import_module(module_name)
        except Exception as exc:  # a broken extension must not break the other subcommands
            if module_name in BUILTIN_MODULES:
                raise
            print(f"warning: cannot load command module {module_name}: {exc!r}", file=sys.stderr)
            continue
        register = getattr(module, "register_commands", None)
        if register is None:
            print(
                f"warning: command module {module_name} has no register_commands()",
                file=sys.stderr,
            )
            continue
        register(registry)
    return registry


def build_parser(registry: Registry) -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog=PROG, description="BuildArticle data tooling (milestone M1)."
    )
    subparsers = parser.add_subparsers(dest="subcommand", metavar="<subcommand>")
    for name in registry.names():
        command = registry.get(name)
        sub = subparsers.add_parser(name, help=command.help, description=command.help)
        command.configure(sub)
        sub.set_defaults(_run=command.run)
    return parser


def main(argv: Sequence[str] | None = None, *, extra_modules: Sequence[str] = ()) -> int:
    """Entry point. Returns the exit code (0 success, 2 usage error, >0 command failure)."""
    registry = load_registry(extra_modules)
    parser = build_parser(registry)
    args = parser.parse_args(list(argv) if argv is not None else None)
    run = getattr(args, "_run", None)
    if run is None:
        parser.print_help()
        return 2
    code = run(args)
    return int(code)
