"""Descriptive coverage report of a FROZEN split (``data/reports/split-coverage.md``).

Everything here is descriptive. Nothing in this module feeds back into the assignment: the
report is rendered from the already written manifest and CSV, and outcome statistics enter only
through :func:`buildarticle.data.splits.label_rates`, which runs after the split is frozen.
The text has no timestamp so a rerun on unchanged inputs is byte-identical.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Mapping, Sequence

from buildarticle.config.schema import ProjectConfig
from buildarticle.data.splits import (
    SPLIT_NAMES,
    ContaminationResult,
    IndexRow,
    SplitAssignment,
    SplitManifest,
    ks_two_sample,
    quantile,
    standardized_difference,
    student_ref_of,
)

# Flag threshold for the descriptive KS comparison. A report convention, not a decision rule.
_KS_FLAG_P = 0.01


def _n(value: int) -> str:
    return f"{value:,}"


def _f(value: float, digits: int = 3) -> str:
    return f"{value:.{digits}f}"


def _table(headers: Sequence[str], rows: Sequence[Sequence[str]]) -> str:
    lines = ["| " + " | ".join(headers) + " |", "| " + " | ".join("---" for _ in headers) + " |"]
    lines.extend("| " + " | ".join(row) + " |" for row in rows)
    return "\n".join(lines)


def _spread(values: Sequence[float]) -> str:
    if not values:
        return "n/a"
    return (
        f"{_f(min(values), 0)} / {_f(quantile(values, 0.5), 1)} / "
        f"{_f(quantile(values, 0.95), 1)} / {_f(max(values), 0)}"
    )


def _cells(
    assignment: SplitAssignment, index: Mapping[str, IndexRow], tracks: Sequence[str]
) -> dict[tuple[str, str], list[IndexRow]]:
    cells: dict[tuple[str, str], list[IndexRow]] = {(s, t): [] for s in SPLIT_NAMES for t in tracks}
    for row in assignment.rows:
        item = index.get(row.student_ref)
        if item is not None:
            cells[(row.split, row.track)].append(item)
    return cells


def _allocation_section(manifest: SplitManifest) -> str:
    rows: list[list[str]] = []
    for track in manifest.tracks:
        stratum = manifest.per_track[track]
        for name in SPLIT_NAMES:
            got = stratum.students_by_split[name]
            share = got / stratum.students if stratum.students else 0.0
            rows.append(
                [
                    track,
                    name,
                    _n(got),
                    f"{_f(share)} (target {_f(manifest.fractions[name], 2)})",
                    _n(stratum.expected_quotas[name]),
                    _n(stratum.assigned_primary_groups[name]),
                ]
            )
    totals = [
        [
            name,
            _n(manifest.counts.students_by_split[name]),
            _n(manifest.counts.groups_by_split[name]),
        ]
        for name in SPLIT_NAMES
    ]
    tolerance = ", ".join(
        f"{t}: +/-{manifest.per_track[t].proportion_tolerance}" for t in manifest.tracks
    )
    return (
        "## 1. Allocation\n\n"
        f"{_n(manifest.counts.students)} student rows in {_n(manifest.counts.groups)} groups "
        f"({manifest.counts.spanning_groups} group(s) span more than one track).\n\n"
        + _table(["split", "student rows", "groups"], totals)
        + "\n\nPer track (student rows). `quota` is the exact largest-remainder quota of the "
        "groups whose primary stratum is the track; `primary groups` is what was assigned.\n\n"
        + _table(
            ["track", "split", "students", "share", "quota", "primary groups"],
            rows,
        )
        + f"\n\nProportion tolerance per track (1 for rounding + follower rows of groups "
        f"allocated in another stratum): {tolerance}."
    )


def _spanning_section(manifest: SplitManifest) -> str:
    return (
        "## 2. Groups spanning tracks\n\n"
        f"{manifest.counts.spanning_groups} raw user id(s) appear in more than one track "
        "(Gate A: `es_en` and `fr_en`). It is unknown whether they are the same person; the "
        "conservative policy keeps each such group in ONE split, allocated in its primary "
        "stratum (the first track in configuration order). Their rows in the other track "
        "follow the group, which is why the per-track tolerance above is larger than 1.\n"
    )


def _coverage_section(
    cells: Mapping[tuple[str, str], Sequence[IndexRow]],
    assignment: SplitAssignment,
    tracks: Sequence[str],
) -> str:
    groups: dict[tuple[str, str], set[str]] = {key: set() for key in cells}
    for row in assignment.rows:
        groups[(row.split, row.track)].add(row.group_key)
    table: list[list[str]] = []
    partition_lines: list[str] = []
    for track in tracks:
        for name in SPLIT_NAMES:
            items = cells[(name, track)]
            lengths = [float(i.total_exercises) for i in items]
            firsts = [i.first_days for i in items if i.first_days is not None]
            lasts = [i.last_days for i in items if i.last_days is not None]
            complete = sum(1 for i in items if i.history_complete)
            days = f"{_f(min(firsts))} to {_f(max(lasts))}" if firsts and lasts else "n/a"
            table.append(
                [
                    track,
                    name,
                    _n(len(items)),
                    _n(len(groups[(name, track)])),
                    _n(sum(i.total_exercises for i in items)),
                    _spread(lengths),
                    days,
                    f"{complete}/{len(items)}",
                ]
            )
            combos = Counter(",".join(sorted(i.partitions_present)) or "(none)" for i in items)
            text = "; ".join(f"`{k}`: {_n(v)}" for k, v in sorted(combos.items()))
            partition_lines.append(f"- {track} / {name}: {text or 'no students'}")
    return (
        "## 3. Coverage per split and track\n\n"
        "History length = total exercises of the student over the official partitions present "
        "in the index. `days` is RELATIVE time since the student started (first observed day "
        "to last observed day), not a calendar date.\n\n"
        + _table(
            [
                "track",
                "split",
                "students",
                "groups",
                "exercises",
                "history min / median / p95 / max",
                "days range",
                "history_complete",
            ],
            table,
        )
        + "\n\nOfficial SLAM partitions present per student (`partitions_present` of the "
        "index):\n\n" + "\n".join(partition_lines) + "\n"
    )


def _comparison_section(
    cells: Mapping[tuple[str, str], Sequence[IndexRow]], tracks: Sequence[str]
) -> str:
    variables: list[tuple[str, str]] = [
        ("total_exercises", "history length"),
        ("first_days", "first day"),
        ("last_days", "last day"),
    ]
    pairs = [("train", "validation"), ("train", "test"), ("validation", "test")]
    rows: list[list[str]] = []
    flagged = 0
    total = 0
    for track in tracks:
        for attr, label in variables:
            for a, b in pairs:
                va = _values(cells[(a, track)], attr)
                vb = _values(cells[(b, track)], attr)
                if not va or not vb:
                    continue
                d, p = ks_two_sample(va, vb)
                smd = standardized_difference(va, vb)
                total += 1
                flag = ""
                if p < _KS_FLAG_P:
                    flag = f"p < {_KS_FLAG_P}"
                    flagged += 1
                rows.append(
                    [
                        track,
                        label,
                        f"{a} vs {b}",
                        f"{len(va)}/{len(vb)}",
                        _f(smd),
                        _f(d),
                        _f(p, 4),
                        flag,
                    ]
                )
    expected = total * _KS_FLAG_P
    return (
        "## 4. Distribution comparison across splits (descriptive, not used to tune)\n\n"
        "Standardized mean difference (SMD, pooled standard deviation) and the two-sample "
        "Kolmogorov-Smirnov statistic D (stdlib implementation; asymptotic p-value, approximate "
        "with ties). These numbers only describe how comparable the splits are; they never "
        "feed back into the assignment (re-drawing until they look good would be a leak of "
        "the evaluation into the design).\n\n"
        + _table(
            ["track", "variable", "pair", "n", "SMD", "KS D", "approx p", "flag"],
            rows,
        )
        + f"\n\n{flagged} of {total} comparisons have approx p < {_KS_FLAG_P}; about "
        f"{expected:.1f} are expected by chance alone under a random assignment, and the "
        "comparisons are not independent. For `es_en` the history variables describe truncated "
        "histories (the track's train file is missing), within-track differences between "
        "splits are still meaningful as a comparison but not as a description of full "
        "courses.\n"
    )


def _values(items: Sequence[IndexRow], attr: str) -> list[float]:
    out: list[float] = []
    for item in items:
        value = item.total_exercises if attr == "total_exercises" else getattr(item, attr)
        if value is not None:
            out.append(float(value))
    return out


def _band_section(
    cells: Mapping[tuple[str, str], Sequence[IndexRow]],
    config: ProjectConfig,
    tracks: Sequence[str],
) -> str:
    metrics = config.engineering_defaults.evaluation_metrics
    bounds = metrics.total_history_band_lower_bounds
    minimum = metrics.min_students_per_band
    rows: list[list[str]] = []
    thin: list[str] = []
    for track in tracks:
        for name in SPLIT_NAMES:
            items = cells[(name, track)]
            counts = [sum(1 for i in items if i.total_exercises >= lb) for lb in bounds]
            for lb, count in zip(bounds, counts, strict=True):
                if count < minimum:
                    thin.append(f"{track}/{name} reaches >= {lb}: {count}")
            rows.append([track, name, _n(len(items)), *(_n(c) for c in counts)])
    headers = ["track", "split", "students", *(f"total history >= {lb}" for lb in bounds)]
    note = (
        "Every (split, track) cell has at least "
        f"{minimum} students in every total-history band reached."
        if not thin
        else "Cells below the minimum: " + "; ".join(thin) + "."
    )
    return (
        "## 5. Students per band (`min_students_per_band` = "
        f"{minimum})\n\n"
        "Number of students whose total history reaches each lower bound of "
        "`total_history_band_lower_bounds` (a student counts in every band it reaches). The "
        "per-content bands `n_{u,c,t}` cannot be counted before the taxonomy labels exist; "
        "that count belongs to the milestone that builds the histories. For a history-"
        "incomplete track these counts are inflated or deflated by the missing early part "
        "of every trajectory.\n\n" + _table(headers, rows) + f"\n\n{note}\n"
    )


def _label_section(
    rates: Mapping[tuple[str, str], tuple[int, int, int]] | None, tracks: Sequence[str]
) -> str:
    head = "## 6. Outcome rate per split (reported AFTER the split was frozen)\n\n"
    if rates is None:
        return head + (
            "Not computed: no per-exercise facts were supplied (`--facts`). When supplied, the "
            "rate `Y = 1` is computed by `buildarticle.data.splits.label_rates` after the "
            "assignment is written and is only reported here; it is never an input of the "
            "split.\n"
        )
    rows: list[list[str]] = []
    for track in tracks:
        for name in SPLIT_NAMES:
            events, positives, unlabelled = rates.get((name, track), (0, 0, 0))
            labelled = events - unlabelled
            rate = _f(positives / labelled) if labelled else "n/a"
            rows.append([track, name, _n(events), _n(unlabelled), _n(positives), rate])
    return (
        head
        + _table(["track", "split", "exercises", "no label", "Y = 1", "Y rate (of labelled)"], rows)
        + "\n"
    )


def _contamination_section(result: ContaminationResult | None) -> str:
    head = "## 7. Event-level contamination check\n\n"
    if result is None:
        return head + (
            "Not run: no processed event file was supplied (`--events`). Run "
            "`splits-validate --events PATH` once the processed exercise facts exist.\n"
        )
    cells = [[s, p or "(none)", _n(c)] for (s, p), c in result.events_by_split_partition.items()]
    verdict = "PASS" if result.ok else "FAIL"
    lines = [
        f"Result: **{verdict}**. {_n(result.events)} events, {_n(result.students_seen)} students "
        f"seen, {result.unknown_student_events} events of unknown students, "
        f"{result.split_mismatch_events} events with a wrong split, "
        f"{result.students_in_multiple_splits} students and "
        f"{result.groups_in_multiple_splits} persons in several splits.",
        "",
        _table(["split", "official partition", "events"], cells),
    ]
    if result.violations:
        lines += ["", "First violations:", *[f"- {v}" for v in result.violations]]
    return head + "\n".join(lines) + "\n"


def render_split_report(
    *,
    manifest: SplitManifest,
    assignment: SplitAssignment,
    index: Sequence[IndexRow],
    config: ProjectConfig,
    rates: Mapping[tuple[str, str], tuple[int, int, int]] | None = None,
    contamination: ContaminationResult | None = None,
) -> str:
    """Render the coverage report. Deterministic: a pure function of its inputs."""
    by_id = {student_ref_of(row.student_id): row for row in index}
    tracks = manifest.tracks
    cells = _cells(assignment, by_id, tracks)
    incomplete = ", ".join(f"`{t}`" for t in manifest.history_incomplete_tracks) or "none"
    algorithm = f"{manifest.algorithm.id} v{manifest.algorithm.version}"
    fractions = ", ".join(f"{name} {manifest.fractions[name]}" for name in SPLIT_NAMES)
    header = f"""# Split coverage report (milestone M1)

Generated by `uv run python -m buildarticle.data splits-report` from the frozen split
`{manifest.csv_file}` / `split-{manifest.split_version}.json`. No timestamp: a rerun on unchanged
inputs is byte-identical. This report is DESCRIPTIVE ONLY and is never used to tune the split.

- Split version: `{manifest.split_version}`; algorithm `{algorithm}`
- Seed: `{manifest.seed}`; fractions {fractions}; unit `{manifest.unit}`; stratified by
  `{manifest.stratify_by}`
- Source tree digest: `{manifest.source.source_tree_sha256}`
- Config hash (at build time): `{manifest.config_hash}`
- Split parameters digest: `{manifest.parameters_sha256}`
- Input keys digest: `{manifest.inputs.input_keys_sha256}`
- Assignment table digest: `{manifest.assignment_table_sha256}`
- CSV digest: `{manifest.csv_sha256}`
- History-incomplete tracks: {incomplete}

## 0. Read this first

- **The split is frozen once generated.** Any change (new inputs such as the missing `es_en`
  train file, a different seed or fractions) requires a new split version and an ADR. Never
  re-draw after looking at results.
- **This split is NOT the official SLAM split.** The official train/dev/test files are TEMPORAL
  slices of the SAME users. Here every student (all of his or her official partitions) belongs to
  exactly one of our splits, so the official `test` partition is NOT a held-out test for the
  students of our `train` split. The official partition is kept only as per-event metadata.
- **History-incomplete tracks:** {incomplete}. {manifest.history_note}
- **One person, one split:** raw user ids shared by several tracks are kept in one split (see
  section 2). The grouping key written to tracked files is a salted re-hash; no raw user id and
  no `user_key` is stored.
"""
    sections = [
        header,
        _allocation_section(manifest),
        _spanning_section(manifest),
        _coverage_section(cells, assignment, tracks),
        _comparison_section(cells, tracks),
        _band_section(cells, config, tracks),
        _label_section(rates, tracks),
        _contamination_section(contamination),
    ]
    return "\n".join(s.rstrip("\n") + "\n" for s in sections)
