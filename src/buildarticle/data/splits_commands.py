"""Subcommands ``splits-build``, ``splits-validate`` and ``splits-report`` of the data CLI.

Discovered automatically by :mod:`buildarticle.data.cli` (file name ``*_commands.py``).
"""

from __future__ import annotations

import argparse
import sys
from collections.abc import Iterator
from pathlib import Path
from typing import Any

from buildarticle.config import load_config
from buildarticle.config.loader import REPO_ROOT
from buildarticle.data.cli import Registry, Subcommand
from buildarticle.data.splits import (
    DEFAULT_SPLIT_VERSION,
    ContaminationResult,
    InventoryRef,
    SplitAssignment,
    SplitInputError,
    SplitManifest,
    SplitParameters,
    build_split,
    check_events,
    csv_file_name,
    iter_jsonl,
    label_rates,
    manifest_file_name,
    parse_assignment_csv,
    read_inventory_ref,
    read_student_index,
    validate_split,
    write_atomic,
)
from buildarticle.data.splits_report import render_split_report

EXIT_STALE = 4  # an existing, different split of the same version would be overwritten
EXIT_INVALID = 1


def _under_repo(path: Path) -> Path:
    return path if path.is_absolute() else REPO_ROOT / path


def _stream(paths: list[str]) -> Iterator[dict[str, Any]]:
    """Chain several ``.jsonl[.gz]`` files (for example one per track)."""
    for name in paths:
        yield from iter_jsonl(_under_repo(Path(name)))


def _label(path: Path) -> str:
    resolved = path.resolve()
    try:
        return resolved.relative_to(REPO_ROOT).as_posix()
    except ValueError:
        return resolved.name


def _add_common(parser: argparse.ArgumentParser) -> None:
    cfg = load_config().engineering_defaults.directories
    parser.add_argument(
        "--index",
        default=f"{cfg.interim}/slam/students.jsonl.gz",
        help="student index of the SLAM parser (default: data/interim/slam/students.jsonl.gz)",
    )
    parser.add_argument(
        "--inventory",
        default=f"{cfg.manifests}/source-inventory.json",
        help="source inventory manifest that provides source_tree_sha256",
    )
    parser.add_argument("--out", default=cfg.manifests, help="directory of split-<version>.*")
    parser.add_argument("--split-version", default=DEFAULT_SPLIT_VERSION, help="split version tag")
    parser.add_argument("--config", default=None, help="config TOML (default configs/default.toml)")
    parser.add_argument("--quiet", action="store_true", help="no progress output")


def _configure_build(parser: argparse.ArgumentParser) -> None:
    _add_common(parser)
    parser.add_argument(
        "--seed",
        type=int,
        default=None,
        help="evidence runs only (default: locked.reproducibility.seed); splits-validate "
        "rejects a manifest whose seed differs from the configuration",
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="replace an existing DIFFERENT split of the same version (a frozen split is "
        "normally never re-drawn: bump --split-version and write an ADR instead)",
    )


def _say(args: argparse.Namespace, message: str) -> None:
    if not args.quiet:
        print(message, file=sys.stderr)


def run_build(args: argparse.Namespace) -> int:
    config = load_config(args.config)
    index_path = _under_repo(Path(args.index))
    inventory_path = _under_repo(Path(args.inventory))
    out_dir = _under_repo(Path(args.out))
    if not index_path.is_file():
        print(f"error: student index not found: {index_path}", file=sys.stderr)
        return 1
    try:
        rows = read_student_index(index_path)
        inventory = read_inventory_ref(inventory_path, label=_label(inventory_path))
        built = build_split(
            rows,
            config=config,
            inventory=inventory,
            index_label=_label(index_path),
            split_version=args.split_version,
            seed=args.seed,
        )
    except SplitInputError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return EXIT_INVALID
    forbidden = _under_repo(Path(config.engineering_defaults.directories.source_datasets))
    manifest_path = out_dir / manifest_file_name(args.split_version)
    csv_path = out_dir / csv_file_name(args.split_version)
    for path, data in ((manifest_path, built.manifest_bytes), (csv_path, built.csv_bytes)):
        if path.exists() and path.read_bytes() != data and not args.force:
            print(
                f"error: {path.name} already exists with different content. A split is frozen "
                "once generated; create a new --split-version (and an ADR) instead of "
                "re-drawing, or pass --force for a deliberate replacement.",
                file=sys.stderr,
            )
            return EXIT_STALE
    outcomes = [
        write_atomic(csv_path, built.csv_bytes, forbidden_root=forbidden),
        write_atomic(manifest_path, built.manifest_bytes, forbidden_root=forbidden),
    ]
    _say(
        args,
        f"splits-build: {built.manifest.counts.students} students, "
        f"{built.manifest.counts.groups} groups; "
        f"{dict(built.manifest.counts.students_by_split)}; "
        f"csv {outcomes[0]}, manifest {outcomes[1]}; "
        f"table sha256 {built.manifest.assignment_table_sha256}",
    )
    return 0


def _configure_validate(parser: argparse.ArgumentParser) -> None:
    _add_common(parser)
    parser.add_argument(
        "--events", nargs="+", default=None, help="processed events (.jsonl[.gz]) to check"
    )
    parser.add_argument("--student-field", default="student_id")
    parser.add_argument("--split-field", default="split")
    parser.add_argument("--partition-field", default="official_partition")


def _load_frozen(
    args: argparse.Namespace,
) -> tuple[SplitManifest, bytes, Path]:
    out_dir = _under_repo(Path(args.out))
    manifest_path = out_dir / manifest_file_name(args.split_version)
    csv_path = out_dir / csv_file_name(args.split_version)
    manifest = SplitManifest.model_validate_json(manifest_path.read_text(encoding="utf-8"))
    return manifest, csv_path.read_bytes(), csv_path


def run_validate(args: argparse.Namespace) -> int:
    config = load_config(args.config)
    try:
        manifest, csv_bytes, csv_path = _load_frozen(args)
    except (OSError, ValueError) as exc:
        print(f"error: cannot load the split: {exc}", file=sys.stderr)
        return EXIT_INVALID
    params = SplitParameters.from_config(config)
    index_path = _under_repo(Path(args.index))
    inventory_path = _under_repo(Path(args.inventory))
    inventory: InventoryRef | None = None
    try:
        index = read_student_index(index_path) if index_path.is_file() else None
        if inventory_path.is_file():
            inventory = read_inventory_ref(inventory_path, label=_label(inventory_path))
    except SplitInputError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return EXIT_INVALID
    report = validate_split(
        manifest=manifest,
        csv_bytes=csv_bytes,
        params=params,
        config_hash=config.config_hash(),
        index=index,
        inventory=inventory,
    )
    contamination: ContaminationResult | None = None
    if args.events:
        assignment = SplitAssignment(r.as_split() for r in parse_assignment_csv(csv_bytes))
        contamination = check_events(
            _stream(args.events),
            assignment,
            student_field=args.student_field,
            split_field=args.split_field,
            partition_field=args.partition_field,
        )
        if not contamination.ok:
            report.error("CONTAMINATION", "; ".join(contamination.violations[:5]))
    for finding in report.findings:
        print(f"{finding.severity.upper()} {finding.code}: {finding.message}")
    print(
        f"splits-validate: {len(report.checks_run)} checks, {len(report.errors)} error(s), "
        f"{len(report.warnings)} warning(s) -> {'OK' if report.ok else 'FAILED'} "
        f"({csv_path.name})"
    )
    if contamination is not None:
        print(
            f"events: {contamination.events} checked, {contamination.students_seen} students, "
            f"{contamination.unknown_student_events} unknown, "
            f"{contamination.split_mismatch_events} wrong split, "
            f"{contamination.students_in_multiple_splits} students and "
            f"{contamination.groups_in_multiple_splits} persons in several splits"
        )
    return 0 if report.ok else EXIT_INVALID


def _configure_report(parser: argparse.ArgumentParser) -> None:
    _add_common(parser)
    cfg = load_config().engineering_defaults.directories
    parser.add_argument("--report", default=cfg.data_reports, help="directory of the report")
    parser.add_argument(
        "--events", nargs="+", default=None, help="processed events to check (optional)"
    )
    parser.add_argument("--student-field", default="student_id")
    parser.add_argument("--split-field", default="split")
    parser.add_argument("--partition-field", default="official_partition")
    parser.add_argument(
        "--facts", nargs="+", default=None, help="per-exercise facts with a label (optional)"
    )
    parser.add_argument("--label-field", default="y", help="label field of --facts (1 = error)")


def run_report(args: argparse.Namespace) -> int:
    config = load_config(args.config)
    try:
        manifest, csv_bytes, _ = _load_frozen(args)
        index = read_student_index(_under_repo(Path(args.index)))
    except (OSError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return EXIT_INVALID
    assignment = SplitAssignment(r.as_split() for r in parse_assignment_csv(csv_bytes))
    rates = None
    if args.facts:
        rates = label_rates(
            _stream(args.facts),
            assignment,
            student_field=args.student_field,
            label_field=args.label_field,
        )
    contamination = None
    if args.events:
        contamination = check_events(
            _stream(args.events),
            assignment,
            student_field=args.student_field,
            split_field=args.split_field,
            partition_field=args.partition_field,
        )
    text = render_split_report(
        manifest=manifest,
        assignment=assignment,
        index=index,
        config=config,
        rates=rates,
        contamination=contamination,
    )
    forbidden = _under_repo(Path(config.engineering_defaults.directories.source_datasets))
    target = _under_repo(Path(args.report)) / "split-coverage.md"
    outcome = write_atomic(target, text.encode("utf-8"), forbidden_root=forbidden)
    _say(args, f"splits-report: {target.name} {outcome}")
    return 0


def register_commands(registry: Registry) -> None:
    """Dispatcher hook (see :mod:`buildarticle.data.cli`)."""
    registry.add(
        Subcommand(
            name="splits-build",
            help="Build the deterministic student-disjoint 70/20/10 split and its manifests.",
            configure=_configure_build,
            run=run_build,
        )
    )
    registry.add(
        Subcommand(
            name="splits-validate",
            help="Validate a frozen split (disjointness, proportions, provenance, events).",
            configure=_configure_validate,
            run=run_validate,
        )
    )
    registry.add(
        Subcommand(
            name="splits-report",
            help="Write the descriptive split coverage report (data/reports/split-coverage.md).",
            configure=_configure_report,
            run=run_report,
        )
    )
