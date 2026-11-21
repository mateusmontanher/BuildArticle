"""CLI subcommands of the taxonomy package (registered through ``register_commands``).

``taxonomy-design``, ``taxonomy-build-items``, ``taxonomy-annotate``, ``taxonomy-pilot``,
``taxonomy-gateb`` and ``staple-prepare``. All paths default to the project configuration
(``engineering_defaults.directories``) and are resolved against the current directory (run from
the repository root). Exit codes: 0 success, 3 blocked input missing, 4 contract violation.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from pathlib import Path

from buildarticle.config import ProjectConfig, load_config
from buildarticle.data.cli import Registry, Subcommand
from buildarticle.data.taxonomy import design as D
from buildarticle.data.taxonomy import gateb as G
from buildarticle.data.taxonomy import pilot as P
from buildarticle.data.taxonomy import staple as S
from buildarticle.data.taxonomy.annotation_report import render_annotation_report
from buildarticle.data.taxonomy.annotator import RuleBasedAnnotator, to_row
from buildarticle.data.taxonomy.gateb_analysis import render_analysis
from buildarticle.data.taxonomy.models import (
    TRACK_LANGUAGE,
    AnnotationRow,
    ItemContent,
    Taxonomy,
)
from buildarticle.data.taxonomy.staple_compat import Lexicon
from buildarticle.data.taxonomy.staple_report import (
    render_report,
    slam_sentence_set,
    surface_coverage,
)
from buildarticle.data.taxonomy.tables import (
    iter_item_rows,
    read_annotations,
    read_jsonl_gz,
    validate_annotation_table,
    write_annotations,
    write_jsonl_gz,
    write_text_lf,
)

EXIT_BLOCKED = 3
EXIT_CONTRACT = 4
REVIEW_FILE = re.compile(r"^review-([A-Za-z0-9]+)\.jsonl$")


def _cfg(args: argparse.Namespace) -> ProjectConfig:
    return load_config(args.config) if getattr(args, "config", None) else load_config()


def _p(value: str | None, default: str) -> Path:
    return Path(value if value else default)


def _taxonomy_default(cfg: ProjectConfig) -> str:
    return f"{cfg.engineering_defaults.directories.data}/taxonomy/taxonomy-v1.json"


def load_taxonomy(path: Path) -> Taxonomy:
    return Taxonomy.model_validate_json(path.read_text(encoding="utf-8"))


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _tracks(cfg: ProjectConfig) -> tuple[str, ...]:
    return tuple(t for t in cfg.engineering_defaults.sources.slam_tracks if t in TRACK_LANGUAGE)


def _items_t(cfg: ProjectConfig) -> str:
    return f"{cfg.engineering_defaults.directories.interim}/taxonomy/items"


def _load_items(directory: Path, tracks: tuple[str, ...]) -> dict[str, list[ItemContent]] | None:
    out: dict[str, list[ItemContent]] = {}
    for t in tracks:
        path = directory / f"{t}.jsonl.gz"
        if not path.is_file():
            print(f"blocked: item table not found: {path}", file=sys.stderr)
            return None
        out[t] = [r.to_content() for r in iter_item_rows(path)]
    return out


def _common(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--config", help="path of the project config (default: configs/default.toml)"
    )


# ---------------------------------------------------------------------------- taxonomy-design


def _design_args(p: argparse.ArgumentParser) -> None:
    _common(p)
    p.add_argument("--items-dir", help="SLAM item tables (default: interim/slam/items)")
    p.add_argument("--taxonomy", help="taxonomy file to compare with / write")
    p.add_argument("--report", help="design report path")
    p.add_argument(
        "--write-taxonomy",
        action="store_true",
        help="write the taxonomy file (freezes ids and ranks); otherwise only compare",
    )


def _design_run(args: argparse.Namespace) -> int:
    cfg = _cfg(args)
    d = cfg.engineering_defaults.directories
    items_dir = _p(args.items_dir, f"{d.interim}/slam/items")
    tracks = _tracks(cfg)
    loaded = _load_items(items_dir, tracks)
    if loaded is None:
        return EXIT_BLOCKED
    stats = D.compute_design_stats({t: iter(v) for t, v in loaded.items()})
    selection = D.select_subjects(stats)
    if not selection.included:
        print(
            "contract: no candidate reaches the support protocol; no taxonomy built",
            file=sys.stderr,
        )
        return EXIT_CONTRACT
    taxonomy = D.build_taxonomy(selection)
    target = _p(args.taxonomy, _taxonomy_default(cfg))
    report = _p(args.report, f"{d.data_reports}/taxonomy-design.md")
    write_text_lf(
        report, D.design_report(stats, selection, f"{items_dir.as_posix()} (P item table)")
    )
    new_text = D.taxonomy_json(taxonomy)
    if args.write_taxonomy:
        write_text_lf(target, new_text)
        print(f"wrote {target} ({len(taxonomy.subjects)} subjects) and {report}")
        return 0
    if target.is_file():
        old = load_taxonomy(target)
        old_ids = [(s.id, s.rank) for s in old.subjects]
        new_ids = [(s.id, s.rank) for s in taxonomy.subjects]
        same = old_ids == new_ids
        print(
            f"design run: {len(new_ids)} subjects; matches the frozen {target.name} "
            f"(ids and ranks): {same}"
        )
        if not same:
            print(
                "  differences (id, rank): "
                f"frozen-only {sorted(set(old_ids) - set(new_ids))}, "
                f"new-only {sorted(set(new_ids) - set(old_ids))}"
            )
        return 0
    print(f"design run: {len(taxonomy.subjects)} subjects; no frozen taxonomy to compare with")
    return 0


# ---------------------------------------------------------------------------- build-items


def _build_items_args(p: argparse.ArgumentParser) -> None:
    _common(p)
    p.add_argument("--source", help="Agent P item tables (default: interim/slam/items)")
    p.add_argument("--out", help="content-only item tables (default: interim/taxonomy/items)")


def _build_items_run(args: argparse.Namespace) -> int:
    cfg = _cfg(args)
    d = cfg.engineering_defaults.directories
    src = _p(args.source, f"{d.interim}/slam/items")
    out = _p(args.out, _items_t(cfg))
    for t in _tracks(cfg):
        path = src / f"{t}.jsonl.gz"
        if not path.is_file():
            print(f"blocked on Agent P: {path} not found", file=sys.stderr)
            return EXIT_BLOCKED
        rows = []
        for row in iter_item_rows(path):
            c = row.to_content()
            rows.append(
                {
                    "item_key": c.item_key,
                    "track": c.track,
                    "format": c.format,
                    "prompt_text": c.prompt_text,
                    "tokens": [
                        {
                            "word": x.word,
                            "pos": x.pos,
                            "morph": x.morph,
                            "dep_label": x.dep_label,
                            "dep_head": x.dep_head,
                        }
                        for x in c.tokens
                    ],
                }
            )
        rows.sort(key=lambda r: str(r["item_key"]))
        n = write_jsonl_gz(out / f"{t}.jsonl.gz", rows)
        print(f"{t}: {n:,} items (content only: no counts, partitions or outcomes)")
    return 0


# ---------------------------------------------------------------------------- annotate


def _annotate_args(p: argparse.ArgumentParser) -> None:
    _common(p)
    p.add_argument("--items-dir", help="content-only item tables (default: interim/taxonomy/items)")
    p.add_argument("--activity-dir", help="SLAM item tables for attempt-weighted REPORT figures")
    p.add_argument("--taxonomy")
    p.add_argument("--out", help="annotations.jsonl.gz path")
    p.add_argument("--report")


def _annotate_run(args: argparse.Namespace) -> int:
    cfg = _cfg(args)
    d = cfg.engineering_defaults.directories
    taxonomy_path = _p(args.taxonomy, _taxonomy_default(cfg))
    if not taxonomy_path.is_file():
        print(f"blocked: taxonomy file not found: {taxonomy_path}", file=sys.stderr)
        return EXIT_BLOCKED
    taxonomy = load_taxonomy(taxonomy_path)
    annotator = RuleBasedAnnotator(taxonomy)
    loaded = _load_items(_p(args.items_dir, _items_t(cfg)), _tracks(cfg))
    if loaded is None:
        return EXIT_BLOCKED
    rows: list[AnnotationRow] = []
    items: dict[str, ItemContent] = {}
    for track_items in loaded.values():
        for item in track_items:
            items[item.item_key] = item
            rows.append(to_row(annotator.annotate(item), taxonomy))
    rows.sort(key=lambda r: r.item_key)
    out = _p(args.out, f"{d.processed}/taxonomy/annotations.jsonl.gz")
    n = write_annotations(out, rows)
    problems = validate_annotation_table(read_annotations(out), taxonomy, set(items))
    activity: dict[str, int] | None = None
    activity_dir = _p(args.activity_dir, f"{d.interim}/slam/items")
    if activity_dir.is_dir():
        activity = {}
        for t in _tracks(cfg):
            path = activity_dir / f"{t}.jsonl.gz"
            if path.is_file():
                for raw in read_jsonl_gz(path):
                    if "n_exercises" in raw:
                        activity[str(raw["item_key"])] = int(raw["n_exercises"])
    bounds = cfg.needs_empirical_validation.exercise_target.token_length_band_lower_bounds
    report = _p(args.report, f"{d.data_reports}/taxonomy-annotation.md")
    write_text_lf(
        report,
        render_annotation_report(
            taxonomy,
            rows,
            items,
            activity,
            bounds,
            problems,
            annotator.annotator_id,
            annotator.annotator_version,
        ),
    )
    manifest = {
        "annotator_id": annotator.annotator_id,
        "annotator_version": annotator.annotator_version,
        "taxonomy_version": taxonomy.taxonomy_version,
        "taxonomy_sha256": _sha256(taxonomy_path),
        "rows": n,
        "annotations_sha256": _sha256(out),
        "config_hash": cfg.config_hash(),
        "status": "PROVISIONAL (Gate B NOT MET; AI-assisted review; fresh re-audit needed)",
    }
    write_text_lf(
        out.with_name("annotations.manifest.json"),
        json.dumps(manifest, indent=2, sort_keys=True) + "\n",
    )
    print(f"annotated {n:,} items -> {out}; contract problems: {len(problems)}; report {report}")
    return EXIT_CONTRACT if problems else 0


# ---------------------------------------------------------------------------- pilot


def _pilot_args(p: argparse.ArgumentParser) -> None:
    _common(p)
    p.add_argument("--items-dir")
    p.add_argument("--annotations")
    p.add_argument("--taxonomy")
    p.add_argument("--sample-out", help="pilot sample ids (tracked)")
    p.add_argument("--review-dir", help="packets and instructions (tracked)")


def _pilot_run(args: argparse.Namespace) -> int:
    cfg = _cfg(args)
    d = cfg.engineering_defaults.directories
    taxonomy_path = _p(args.taxonomy, _taxonomy_default(cfg))
    ann_path = _p(args.annotations, f"{d.processed}/taxonomy/annotations.jsonl.gz")
    if not taxonomy_path.is_file() or not ann_path.is_file():
        print("blocked: taxonomy file or annotation table missing", file=sys.stderr)
        return EXIT_BLOCKED
    taxonomy = load_taxonomy(taxonomy_path)
    loaded = _load_items(_p(args.items_dir, _items_t(cfg)), _tracks(cfg))
    if loaded is None:
        return EXIT_BLOCKED
    annotations = {r.item_key: r for r in read_annotations(ann_path)}
    all_items = [i for v in loaded.values() for i in v]
    audit = cfg.needs_empirical_validation.tag_audit
    bounds = cfg.needs_empirical_validation.exercise_target.token_length_band_lower_bounds
    sample = P.build_pilot_sample(
        all_items,
        annotations,
        taxonomy=taxonomy,
        seed=cfg.locked.reproducibility.seed,
        per_track=audit.pilot_exercises_per_track,
        band_bounds=bounds,
    )
    sample_out = _p(args.sample_out, f"{d.data}/taxonomy/pilot-sample-v1.json")
    review_dir = _p(args.review_dir, f"{d.data}/taxonomy/review")
    write_text_lf(sample_out, P.sample_json(sample))
    by_key = {i.item_key: i for i in all_items}
    for reviewer in ("A", "B"):
        packet = P.build_packet(reviewer, sample, by_key, taxonomy)
        P.assert_packet_blind(packet)
        write_text_lf(review_dir / f"packet-{reviewer}.json", P.packet_json(packet))
        print(f"packet {reviewer}: {len(packet['items'])} items")
    write_text_lf(review_dir / "reviewer-instructions.md", P.reviewer_instructions(taxonomy))
    print(f"sample {len(sample.items)} items -> {sample_out}")
    return 0


# ---------------------------------------------------------------------------- gate B


def _gateb_args(p: argparse.ArgumentParser) -> None:
    _common(p)
    p.add_argument(
        "--reviews",
        nargs="*",
        default=[],
        help="reviewer files named review-A.jsonl, review-B.jsonl",
    )
    p.add_argument("--sample")
    p.add_argument("--annotations")
    p.add_argument("--taxonomy")
    p.add_argument("--report")
    p.add_argument("--resamples", type=int, default=2000)


def _gateb_run(args: argparse.Namespace) -> int:
    cfg = _cfg(args)
    d = cfg.engineering_defaults.directories
    taxonomy_path = _p(args.taxonomy, _taxonomy_default(cfg))
    sample_path = _p(args.sample, f"{d.data}/taxonomy/pilot-sample-v1.json")
    ann_path = _p(args.annotations, f"{d.processed}/taxonomy/annotations.jsonl.gz")
    report = _p(args.report, f"{d.data_reports}/taxonomy-gate-b.md")
    audit = cfg.needs_empirical_validation.tag_audit
    gates = G.Gates(
        micro_f1_min=audit.micro_f1_min,
        exact_match_min=audit.exact_match_min,
        pilot_per_track=audit.pilot_exercises_per_track,
        review_fraction=audit.independent_review_fraction,
    )
    missing = [p for p in (taxonomy_path, sample_path, ann_path) if not p.is_file()]
    if missing:
        result = G.GateBResult(
            verdict="incomplete",
            reasons=[f"input missing: {m.as_posix()}" for m in missing],
            gates=gates,
        )
        write_text_lf(
            report,
            G.render_report(result, load_taxonomy(taxonomy_path), None)
            if taxonomy_path.is_file()
            else "# Taxonomy Gate B\n\nVerdict: INCOMPLETE (taxonomy or sample missing).\n",
        )
        print("Gate B verdict: incomplete (inputs missing)")
        return 0
    taxonomy = load_taxonomy(taxonomy_path)
    sample = P.load_sample(sample_path)
    tracks_of = {p.item_key: p.track for p in sample.items}
    wanted = {r.item_key for r in read_annotations(ann_path)} & set(tracks_of)
    annotations = {r.item_key: r for r in read_annotations(ann_path) if r.item_key in wanted}
    reviews: dict[str, dict[str, P.ReviewRow]] = {}
    problems: dict[str, list[str]] = {}
    for raw in args.reviews:
        path = Path(raw)
        match = REVIEW_FILE.match(path.name)
        if match is None:
            print(f"ignored (name must be review-<ID>.jsonl): {path}", file=sys.stderr)
            continue
        if not path.is_file():
            continue
        rid = match.group(1)
        rows, probs = P.parse_review_file(path, taxonomy, tracks_of)
        reviews[rid] = rows
        problems[rid] = probs
    result = G.evaluate_gate_b(
        taxonomy,
        sample,
        annotations,
        reviews,
        problems,
        gates,
        seed=cfg.locked.reproducibility.seed,
        resamples=args.resamples,
    )
    write_text_lf(report, G.render_report(result, taxonomy, sample))
    print(f"Gate B verdict: {result.verdict}; report {report}")
    return 0


# ---------------------------------------------------------------------------- gate B analysis


def _analysis_args(p: argparse.ArgumentParser) -> None:
    _common(p)
    p.add_argument("--reviews", nargs="*", default=[], help="review-A.jsonl review-B.jsonl")
    p.add_argument("--sample")
    p.add_argument("--annotations")
    p.add_argument("--taxonomy")
    p.add_argument("--items-dir")
    p.add_argument("--report")


def _analysis_run(args: argparse.Namespace) -> int:
    cfg = _cfg(args)
    d = cfg.engineering_defaults.directories
    taxonomy_path = _p(args.taxonomy, _taxonomy_default(cfg))
    sample_path = _p(args.sample, f"{d.data}/taxonomy/pilot-sample-v1.json")
    ann_path = _p(args.annotations, f"{d.processed}/taxonomy/annotations.jsonl.gz")
    if not (taxonomy_path.is_file() and sample_path.is_file() and ann_path.is_file()):
        print("blocked: taxonomy, sample or annotation table missing", file=sys.stderr)
        return EXIT_BLOCKED
    taxonomy = load_taxonomy(taxonomy_path)
    sample = P.load_sample(sample_path)
    tracks_of = {p.item_key: p.track for p in sample.items}
    reviews: dict[str, dict[str, P.ReviewRow]] = {}
    for raw in args.reviews:
        path = Path(raw)
        match = REVIEW_FILE.match(path.name)
        if match is None or not path.is_file():
            continue
        rows, probs = P.parse_review_file(path, taxonomy, tracks_of)
        if probs:
            print(f"contract: invalid review file {path}: {probs[0]}", file=sys.stderr)
            return EXIT_CONTRACT
        reviews[match.group(1)] = rows
    if "A" not in reviews or "B" not in reviews:
        print("blocked: review-A.jsonl and review-B.jsonl are required", file=sys.stderr)
        return EXIT_BLOCKED
    annotations = {r.item_key: r for r in read_annotations(ann_path) if r.item_key in tracks_of}
    loaded = _load_items(_p(args.items_dir, _items_t(cfg)), _tracks(cfg))
    if loaded is None:
        return EXIT_BLOCKED
    items = {i.item_key: i for v in loaded.values() for i in v if i.item_key in tracks_of}
    bounds = cfg.needs_empirical_validation.exercise_target.token_length_band_lower_bounds
    report = _p(args.report, f"{d.data_reports}/taxonomy-gate-b-analysis.md")
    write_text_lf(report, render_analysis(sample, annotations, items, reviews, bounds))
    print(f"error analysis -> {report}")
    return 0


# ---------------------------------------------------------------------------- staple


def _staple_args(p: argparse.ArgumentParser) -> None:
    _common(p)
    p.add_argument("--source", help="source datasets directory (read-only)")
    p.add_argument("--canonical", help="canonical-sources.json of the inventory")
    p.add_argument("--out", help="question bank path")
    p.add_argument("--report")
    p.add_argument("--taxonomy")
    p.add_argument("--items-dir", help="content-only SLAM item tables (lexicon source)")


def _staple_run(args: argparse.Namespace) -> int:
    cfg = _cfg(args)
    d = cfg.engineering_defaults.directories
    source = _p(args.source, d.source_datasets)
    canonical_path = _p(args.canonical, f"{d.manifests}/canonical-sources.json")
    taxonomy_path = _p(args.taxonomy, _taxonomy_default(cfg))
    if not canonical_path.is_file() or not taxonomy_path.is_file():
        print("blocked: canonical-sources.json or taxonomy file missing", file=sys.stderr)
        return EXIT_BLOCKED
    taxonomy = load_taxonomy(taxonomy_path)
    canonical = json.loads(canonical_path.read_text(encoding="utf-8"))
    entries = {
        (e["track"], e["partition"]): e
        for e in canonical["entries"]
        if e["dataset"] == "staple" and e["role"] == "staple_gold" and e["status"] == "INGEST"
    }
    corpus = S.StapleCorpus()
    check: list[str] = []
    for part in S.PARTITIONS:
        entry = entries.get((S.PAIR, part))
        if entry is None:
            print(
                f"blocked: no INGEST entry for {S.PAIR}/{part} in the canonical map",
                file=sys.stderr,
            )
            return EXIT_BLOCKED
        path = source / entry["path"]
        audit, blocks = S.audit_partition(part, path, entry["path"])
        if audit.sha256 != entry["sha256"]:
            print(f"contract: sha256 of {path} differs from the canonical map", file=sys.stderr)
            return EXIT_CONTRACT
        corpus.audits[part] = audit
        corpus.blocks[part] = blocks
        check.append(f"`{entry['path']}`: sha256 `{audit.sha256[:16]}...` equals the canonical map")
    # other pairs, headers only
    other: dict[str, dict[str, tuple[set[str], set[str]]]] = {}
    for e in canonical["entries"]:
        is_other_gold = (
            e["dataset"] == "staple"
            and e["role"] == "staple_gold"
            and e["track"] != S.PAIR
            and e["status"] in ("INGEST", "NOT_NEEDED")
            and "staple-2020/" in e["path"]
        )
        if is_other_gold:
            other.setdefault(e["track"], {})[e["partition"]] = S.read_headers(source / e["path"])
    cross = S.cross_pair_overlap(corpus, other)
    rows = S.sorted_bank_rows(corpus)
    dups = S.duplicate_exercise_ids(rows)
    out = _p(args.out, f"{d.processed}/staple/en_pt/questions.jsonl.gz")
    n = write_jsonl_gz(out, rows)
    loaded = _load_items(_p(args.items_dir, _items_t(cfg)), ("en_es",))
    if loaded is None:
        return EXIT_BLOCKED
    lexicon = Lexicon.build(loaded["en_es"])
    sentences = slam_sentence_set(loaded["en_es"])
    coverage = surface_coverage(corpus, lexicon, taxonomy, sentences)
    token_counts = sorted(len(i.tokens) for i in loaded["en_es"])
    mid = token_counts[len(token_counts) // 2]
    p95 = token_counts[int(0.95 * (len(token_counts) - 1))]
    slam_stats = {
        "tokens": f"median {mid}, p95 {p95}, max {token_counts[-1]}, "
        f"mean {sum(token_counts) / len(token_counts):.2f}"
    }
    report = _p(args.report, f"{d.data_reports}/taxonomy-staple-compat.md")
    write_text_lf(
        report,
        render_report(corpus, coverage, taxonomy, lexicon, slam_stats, cross, check, n, dups),
    )
    print(f"bank: {n:,} rows -> {out}; duplicate exercise ids: {dups}; report {report}")
    return 0


# ---------------------------------------------------------------------------- registration


def register_commands(registry: Registry) -> None:
    registry.add(
        Subcommand(
            "taxonomy-gateb-analysis",
            "Descriptive error analysis of the Gate B pilot (no verdict, no tuning).",
            _analysis_args,
            _analysis_run,
        )
    )
    registry.add(
        Subcommand(
            "taxonomy-design",
            "Derive taxonomy v1 from item content and write the design report.",
            _design_args,
            _design_run,
        )
    )
    registry.add(
        Subcommand(
            "taxonomy-build-items",
            "Copy Agent P item tables to content-only tables for annotation.",
            _build_items_args,
            _build_items_run,
        )
    )
    registry.add(
        Subcommand(
            "taxonomy-annotate",
            "Annotate all items (rule-based, provisional) and write coverage report.",
            _annotate_args,
            _annotate_run,
        )
    )
    registry.add(
        Subcommand(
            "taxonomy-pilot",
            "Build the Gate B pilot sample and blind review packets.",
            _pilot_args,
            _pilot_run,
        )
    )
    registry.add(
        Subcommand(
            "taxonomy-gateb",
            "Evaluate reviewer files against the classifier (Gate B verdict).",
            _gateb_args,
            _gateb_run,
        )
    )
    registry.add(
        Subcommand(
            "staple-prepare",
            "Parse STAPLE en_pt gold, audit it, write the untagged bank and compat report.",
            _staple_args,
            _staple_run,
        )
    )
