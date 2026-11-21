"""CLI subcommands of the SLAM pipeline (discovered by the dispatcher, ``data/cli.py``).

``slam-parse``, ``slam-validate``, ``slam-assemble``, ``slam-report``. Paths default to
``engineering_defaults.directories`` of the central config; relative paths are resolved against
the repository root.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Callable
from pathlib import Path

from buildarticle.config import load_config
from buildarticle.config.loader import REPO_ROOT
from buildarticle.data.cli import Registry, Subcommand
from buildarticle.data.slam import fileio
from buildarticle.data.slam.assemble import AssembleOptions, AssemblyError, run_assemble
from buildarticle.data.slam.bias import render_bias_report
from buildarticle.data.slam.pipeline import SAMPLE_DIR_PREFIX, ParseOptions, run_parse
from buildarticle.data.slam.report import (
    load_stats,
    render_assembly_report,
    render_processing_report,
    summarise_students,
)
from buildarticle.data.slam.validate import ValidateOptions, run_validate
from buildarticle.data.slam.validate_events import processed_digest

ANNOTATIONS_REL = "taxonomy/annotations.jsonl.gz"
TAXONOMY_REL = "data/taxonomy/taxonomy-v1.json"
GATE_B_REPORT_REL = "data/reports/taxonomy-gate-b.md"


def _path(value: str) -> Path:
    path = Path(value)
    return path if path.is_absolute() else REPO_ROOT / path


def _dirs() -> dict[str, str]:
    d = load_config().engineering_defaults.directories
    return {
        "source": d.source_datasets,
        "interim": d.interim,
        "processed": d.processed,
        "manifests": d.manifests,
        "reports": d.data_reports,
    }


def _tracks(value: str | None) -> tuple[str, ...]:
    config_tracks = load_config().engineering_defaults.sources.slam_tracks
    if not value:
        return tuple(config_tracks)
    chosen = tuple(t.strip() for t in value.split(",") if t.strip())
    unknown = [t for t in chosen if t not in config_tracks]
    if unknown:
        raise SystemExit(f"error: unknown track(s) {unknown}; configured: {list(config_tracks)}")
    return chosen


def _common(parser: argparse.ArgumentParser) -> None:
    d = _dirs()
    parser.add_argument("--source", default=d["source"], help="source folder (read-only)")
    parser.add_argument("--manifests", default=d["manifests"], help="manifest folder")
    parser.add_argument("--tracks", default=None, help="comma separated tracks (default: all)")
    parser.add_argument("--quiet", action="store_true", help="no progress output")


def _progress(args: argparse.Namespace) -> Callable[[str], None]:
    def step(message: str) -> None:
        if not args.quiet:
            print(f"  {message}", file=sys.stderr)

    return step


def _out_dir(args: argparse.Namespace) -> Path:
    if args.out:
        return _path(args.out)
    base = _path(_dirs()["interim"])
    if getattr(args, "limit_users", None):
        return base / f"{SAMPLE_DIR_PREFIX}{args.limit_users}"
    return base / "slam"


# ---------------------------------------------------------------------------- slam-parse


def _configure_parse(parser: argparse.ArgumentParser) -> None:
    _common(parser)
    parser.add_argument("--out", default=None, help="output folder (default data/interim/slam)")
    parser.add_argument(
        "--limit-users",
        type=int,
        default=None,
        help="quick run: the first N users of each track's first partition, in every partition "
        "(output goes to data/interim/slam-sample-N unless --out is given)",
    )
    parser.add_argument(
        "--no-verify-source",
        action="store_true",
        help="skip the source tree digest before and after the run",
    )


def _run_parse(args: argparse.Namespace) -> int:
    if args.limit_users is not None and args.limit_users < 1:
        raise SystemExit("error: --limit-users must be at least 1")
    options = ParseOptions(
        source=_path(args.source),
        out=_out_dir(args),
        manifests=_path(args.manifests),
        tracks=_tracks(args.tracks),
        limit_users=args.limit_users,
        verify_source=not args.no_verify_source,
        argv=tuple(sys.argv[1:]),
    )
    return run_parse(options, _progress(args))


# ---------------------------------------------------------------------------- slam-validate


def _configure_validate(parser: argparse.ArgumentParser) -> None:
    _common(parser)
    parser.add_argument(
        "--out", default=None, help="parse output folder (default data/interim/slam)"
    )
    parser.add_argument(
        "--verify-source", action="store_true", help="also recompute the source tree digest"
    )
    parser.add_argument(
        "--events",
        action="store_true",
        help="also validate the assembled events (data/processed/slam) against the facts",
    )
    parser.add_argument("--processed", default=None, help="assembly folder (data/processed/slam)")
    parser.add_argument("--annotations", default=None, help="annotation rows (taxonomy folder)")
    parser.add_argument(
        "--taxonomy", default=None, help="frozen taxonomy (default data/taxonomy/taxonomy-v1.json)"
    )
    parser.add_argument(
        "--skip-gate-a",
        action="store_true",
        help="do not require data/manifests/source-profile.json (synthetic or partial setups)",
    )


def _run_validate(args: argparse.Namespace) -> int:
    d = _dirs()
    options = ValidateOptions(
        interim=_out_dir(args),
        manifests=_path(args.manifests),
        source=_path(args.source),
        tracks=_tracks(args.tracks),
        verify_source=args.verify_source,
        require_profile=not args.skip_gate_a,
        events=args.events,
        processed=_path(args.processed) if args.processed else _path(d["processed"]) / "slam",
        annotations=_path(args.annotations)
        if args.annotations
        else _path(d["processed"]) / ANNOTATIONS_REL,
        taxonomy=_path(args.taxonomy) if args.taxonomy else _path(TAXONOMY_REL),
    )
    checks, digest = run_validate(options, _progress(args))
    for check in checks.items:
        mark = "PASS" if check.ok else "FAIL"
        suffix = "" if check.ok else f"  ({check.detail})"
        print(f"{mark}  {check.name}{suffix}")
    failed = checks.failed
    print(f"\n{len(checks.items) - len(failed)} passed, {len(failed)} failed")
    print(f"determinism digest (artefacts of {','.join(options.tracks)}): {digest}")
    if options.events and options.processed is not None:
        print(
            "events digest: "
            + processed_digest(
                options.processed,
                tuple(
                    t
                    for t in options.tracks
                    if (options.processed / "events" / f"{t}.jsonl.gz").is_file()
                ),
            )
        )
    return 1 if failed else 0


# ---------------------------------------------------------------------------- slam-assemble


def _configure_assemble(parser: argparse.ArgumentParser) -> None:
    d = _dirs()
    parser.add_argument("--tracks", default=None, help="comma separated tracks (default: all)")
    parser.add_argument("--interim", default=None, help="parse output folder (data/interim/slam)")
    parser.add_argument(
        "--out", default=None, help=f"output folder (default {d['processed']}/slam)"
    )
    parser.add_argument(
        "--annotations",
        default=None,
        help=f"annotation rows (default {d['processed']}/{ANNOTATIONS_REL})",
    )
    parser.add_argument("--taxonomy-version", default=None, help="keep only this version")
    parser.add_argument("--annotator-id", default=None, help="keep only this annotator")
    parser.add_argument(
        "--gate-b-report",
        default=GATE_B_REPORT_REL,
        help="taxonomy Gate B report whose verdict sets annotation_status",
    )
    parser.add_argument("--quiet", action="store_true", help="no progress output")


def _run_assemble(args: argparse.Namespace) -> int:
    d = _dirs()
    options = AssembleOptions(
        interim=_path(args.interim) if args.interim else _path(d["interim"]) / "slam",
        out=_path(args.out) if args.out else _path(d["processed"]) / "slam",
        annotations=_path(args.annotations)
        if args.annotations
        else _path(d["processed"]) / ANNOTATIONS_REL,
        tracks=_tracks(args.tracks),
        taxonomy_version=args.taxonomy_version,
        annotator_id=args.annotator_id,
        gate_b_report=_path(args.gate_b_report),
    )
    try:
        return run_assemble(options, _progress(args))
    except AssemblyError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2


# ---------------------------------------------------------------------------- slam-report


def _configure_report(parser: argparse.ArgumentParser) -> None:
    d = _dirs()
    parser.add_argument("--tracks", default=None, help="comma separated tracks (default: all)")
    parser.add_argument("--interim", default=None, help="parse output folder (data/interim/slam)")
    parser.add_argument("--report", default=d["reports"], help="report folder")
    parser.add_argument(
        "--assembly", default=None, help=f"assembly folder (default {d['processed']}/slam)"
    )
    parser.add_argument(
        "--allow-limited",
        action="store_true",
        help="write reports from a --limit-users run (they would misdescribe the data)",
    )
    parser.add_argument("--quiet", action="store_true", help="no progress output")


def _run_report(args: argparse.Namespace) -> int:
    d = _dirs()
    interim = _path(args.interim) if args.interim else _path(d["interim"]) / "slam"
    manifest_path = interim / "manifest.json"
    if not manifest_path.is_file():
        print(f"error: {manifest_path} not found; run slam-parse first", file=sys.stderr)
        return 2
    manifest = json.loads(manifest_path.read_bytes())
    if manifest.get("limit_users") is not None and not args.allow_limited:
        print("error: the parse output is a --limit-users sample; refusing", file=sys.stderr)
        return 2
    tracks = tuple(t for t in _tracks(args.tracks) if t in manifest["tracks"])
    stats = load_stats(interim, tracks)
    config = load_config()
    bounds = tuple(config.needs_empirical_validation.exercise_target.token_length_band_lower_bounds)
    summary = summarise_students(interim / "students.jsonl.gz")
    reports = _path(args.report)
    step = _progress(args)
    assembly = (_path(args.assembly) if args.assembly else _path(d["processed"]) / "slam") / (
        "assembly-manifest.json"
    )
    assembled = json.loads(assembly.read_bytes()) if assembly.is_file() else None
    processing = render_processing_report(stats, manifest, summary, assembled)
    fileio.atomic_write_bytes(reports / "slam-processing.md", processing.encode("utf-8"))
    bias = render_bias_report(stats, bounds)
    fileio.atomic_write_bytes(reports / "slam-label-bias.md", bias.encode("utf-8"))
    step(f"wrote {reports / 'slam-processing.md'} and {reports / 'slam-label-bias.md'}")
    if assembled is not None:
        text = render_assembly_report(assembled)
        fileio.atomic_write_bytes(reports / "slam-assembly-coverage.md", text.encode("utf-8"))
        step(f"wrote {reports / 'slam-assembly-coverage.md'}")
    return 0


# ---------------------------------------------------------------------------- registration


def register_commands(registry: Registry) -> None:
    registry.add(
        Subcommand(
            name="slam-parse",
            help="Parse the canonical SLAM files into exercise, item and student tables.",
            configure=_configure_parse,
            run=_run_parse,
        )
    )
    registry.add(
        Subcommand(
            name="slam-validate",
            help="Integrity checks of the SLAM parse output against Gate A and itself.",
            configure=_configure_validate,
            run=_run_validate,
        )
    )
    registry.add(
        Subcommand(
            name="slam-assemble",
            help="Join exercises with taxonomy annotations into validated offline StudentEvents.",
            configure=_configure_assemble,
            run=_run_assemble,
        )
    )
    registry.add(
        Subcommand(
            name="slam-report",
            help="Regenerate data/reports/slam-processing.md and slam-label-bias.md.",
            configure=_configure_report,
            run=_run_report,
        )
    )
