"""A command module used to prove the dispatcher extension point (test-only)."""

from __future__ import annotations

import argparse

from buildarticle.data.cli import Registry, Subcommand


def _configure(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--value", default="x")


def _run(args: argparse.Namespace) -> int:
    print(f"ext ran with {args.value}")
    return 7


def register_commands(registry: Registry) -> None:
    registry.add(Subcommand(name="ext-demo", help="demo extension", configure=_configure, run=_run))
