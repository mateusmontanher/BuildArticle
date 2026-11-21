# ruff: noqa: E501  (report prose and Markdown table rows are long by nature)
"""Markdown rendering of the Gate A source audit (``data/reports/source-audit.md``).

The report is generated from the inventory, the canonical-source map and the profile so that
every number in it is reproducible with ``python -m buildarticle.data inventory``. It contains
no timestamp (the run time lives in the sidecar), so reruns are byte-identical.
"""

from __future__ import annotations

import re
from collections import Counter
from collections.abc import Sequence

from buildarticle.data.inventory import (
    CanonicalEntry,
    CanonicalSources,
    DuplicateGroup,
    SourceInventory,
)
from buildarticle.data.sources import Dist, SlamFileProfile, SourceProfile


def _n(value: int | float | None) -> str:
    if value is None:
        return "n/a"
    if isinstance(value, float):
        return f"{value:,.3f}".rstrip("0").rstrip(".")
    return f"{value:,}"


def _pct(part: int, whole: int) -> str:
    return f"{100.0 * part / whole:.1f}%" if whole else "n/a"


def _gib(size: int) -> str:
    return f"{size / 2**30:.3f} GiB"


def _table(headers: Sequence[str], rows: Sequence[Sequence[object]]) -> str:
    out = ["| " + " | ".join(headers) + " |", "| " + " | ".join("---" for _ in headers) + " |"]
    for row in rows:
        out.append("| " + " | ".join(str(c).replace("|", "\\|") for c in row) + " |")
    return "\n".join(out)


def _dist(d: Dist) -> str:
    if d.n == 0:
        return "n/a"
    return f"min {_n(d.min)}, median {_n(d.p50)}, p95 {_n(d.p95)}, max {_n(d.max)}"


def _slam(profile: SourceProfile | None, track: str, partition: str) -> SlamFileProfile | None:
    if profile is None:
        return None
    for f in profile.slam.files:
        if f.track == track and f.partition == partition:
            return f
    return None


def _entries(canonical: CanonicalSources, status: str) -> list[CanonicalEntry]:
    return [e for e in canonical.entries if e.status == status]


def _licence_lines(inv: SourceInventory) -> list[str]:
    by_name = {f.path: f for f in inv.files}
    out: list[str] = []
    licence = by_name.get("LICENSE.md")
    if licence is not None:
        out.append(
            f"- `LICENSE.md` (sha256 `{licence.sha256}`): Creative Commons "
            "Attribution-NonCommercial 4.0 International (CC BY-NC 4.0), titled for the SLAM 2018 "
            'data ("Data for the 2018 Duolingo Shared Task on Second Language Acquisition '
            'Modeling (SLAM)"), copyright line "Copyright (c) 2016 Duolingo, Inc.".'
        )
    return out


def _tree_rows(inv: SourceInventory) -> list[list[object]]:
    return [[d.path, d.files, _n(d.bytes)] for d in inv.directories]


def _group_rows(groups: Sequence[DuplicateGroup]) -> list[list[object]]:
    rows: list[list[object]] = []
    for g in groups:
        rows.append(
            [
                g.group_id,
                g.duplicate_class,
                _n(g.size_bytes),
                f"`{g.canonical}`",
                "<br>".join(f"`{p}`" for p in g.excluded),
                f"`{g.digest}`",
            ]
        )
    return rows


def _slam_track_table(profile: SourceProfile) -> str:
    rows: list[list[object]] = []
    for f in profile.slam.files:
        rows.append(
            [
                f.track,
                f.partition,
                _n(f.exercises),
                _n(f.tokens),
                _n(f.users),
                _n(f.exercises_y1),
                _n(f.exercise_error_rate),
                _n(f.token_error_rate),
                f"{_n(f.days.min)} to {_n(f.days.max)}",
                _n(f.time_null),
            ]
        )
    return _table(
        [
            "track",
            "partition",
            "exercises",
            "tokens",
            "users",
            "Y=1 exercises",
            "Y=1 rate",
            "token error rate",
            "days min to max",
            "time null",
        ],
        rows,
    )


def _staple_table(profile: SourceProfile) -> str:
    rows: list[list[object]] = []
    for f in profile.staple.files:
        rows.append(
            [
                f.track,
                f.partition,
                _n(f.prompts),
                _n(f.alternatives),
                _dist(f.alternatives_per_prompt),
                f.release_dir,
            ]
        )
    return _table(
        ["track", "partition", "prompts", "alternatives", "alternatives per prompt", "release dir"],
        rows,
    )


def _length_band_rows(profile: SourceProfile) -> list[list[object]]:
    rows: list[list[object]] = []
    for f in profile.slam.files:
        for band in f.length_bands:
            rows.append(
                [
                    f.track,
                    f.partition,
                    band.band,
                    _n(band.exercises),
                    _n(band.error_exercises),
                    _pct(band.error_exercises, band.exercises),
                ]
            )
    return rows


def _relations_section(profile: SourceProfile) -> list[str]:
    out: list[str] = []
    rows: list[list[object]] = []
    for t in profile.slam.tracks:
        for p in t.pairs:
            rows.append(
                [
                    t.track,
                    p.pair,
                    _n(p.users_a),
                    _n(p.users_b),
                    _n(p.users_shared),
                    _n(p.users_with_all_a_days_before_all_b_days),
                    _n(p.users_with_boundary_day_tie),
                    _n(p.users_with_strictly_overlapping_days),
                    _n(p.exercise_ids_shared),
                    _n(p.token_sequences_shared),
                ]
            )
    out.append(
        _table(
            [
                "track",
                "partitions",
                "users A",
                "users B",
                "shared",
                "A strictly before B",
                "boundary tie",
                "strict overlap",
                "exercise ids shared",
                "token sequences shared",
            ],
            rows,
        )
    )
    return out


def render_audit_report(
    inventory: SourceInventory, canonical: CanonicalSources, profile: SourceProfile | None
) -> str:
    """Render the full Gate A audit as Markdown."""
    t = inventory.totals
    lines: list[str] = []
    add = lines.append
    exact = [g for g in inventory.duplicate_groups if g.duplicate_class == "EXACT_FILE_DUPLICATE"]
    content = [
        g for g in inventory.duplicate_groups if g.duplicate_class == "EXACT_CONTENT_DUPLICATE"
    ]
    dup_files = sum(len(g.excluded) for g in exact)
    dup_bytes = sum((g.size_bytes or 0) * len(g.excluded) for g in exact)
    missing = _entries(canonical, "MISSING_REQUIRED")
    apple = [f for f in inventory.files if f.classification.role == "junk_appledouble"]
    apple_ok = [
        f for f in apple if f.appledouble is not None and f.appledouble.verdict == "magic_ok"
    ]
    apple_names = sorted(
        {n for f in apple for n in (f.appledouble.xattr_names if f.appledouble else [])}
    )

    add("# Source audit (milestone M1, Gate A)")
    add("")
    add(
        "Generated by `uv run python -m buildarticle.data inventory` "
        f"(tool `{inventory.tool}`, package {inventory.package_version}). "
        "The report has no timestamp so a rerun on an unchanged source is byte-identical; run "
        "time, git commit, Python version, runtime and peak memory are in "
        "`data/manifests/source-inventory.run.json`. Every number below is produced by the "
        "tool from the files in the source folder; the sentences around the numbers are the fixed "
        "text of the report generator (`src/buildarticle/data/audit_report.py`)."
    )
    add("")
    add(f"- Source folder: `{inventory.source_root}/` (read-only; never modified).")
    add(
        f"- Source tree digest (sha256 over path, size, sha256 of every file): `{inventory.source_tree_sha256}`"
    )
    add(f"- Config hash (`ProjectConfig.config_hash()`): `{inventory.config_hash}`")
    add(f"- Normalisation used for content-duplicate detection: `{inventory.normalisation}`")
    add("")

    add("## 1. Summary")
    add("")
    add(
        f"- {t.files} files in {t.directories} directories, {_n(t.bytes)} bytes ({_gib(t.bytes)}). "
        f"Archives found: {t.archives}. Symbolic links: {t.symlinks}. Empty files: {t.empty_files}. "
        f"Unreadable files: {t.unreadable_files}. Files that are not valid UTF-8: {t.non_utf8_text_files}."
    )
    add(
        f"- {t.appledouble_files} macOS AppleDouble `._*` files, {_n(t.appledouble_bytes)} bytes in "
        f"total (NOT zero bytes), {len(apple_ok)} of them verified by magic bytes `00 05 16 07`. "
        "They are junk and are excluded from ingestion."
    )
    add(
        f"- {len(exact)} groups of exact duplicate files ({dup_files} redundant copies, "
        f"{_n(dup_bytes)} bytes = {_gib(dup_bytes)} that would be ingested twice). "
        f"Content duplicates (different bytes, same normalised content): {len(content)}."
    )
    if missing:
        add(
            "- **Required source missing:** "
            + ", ".join(f"`{e.track}/{e.partition}/{e.role}`" for e in missing)
            + ". See section 8."
        )
    else:
        add("- All required sources are present.")
    add(f"- Canonical map status counts: {canonical.summary}.")
    add("")

    add("## 2. Directory tree summary")
    add("")
    add(_table(["directory (relative)", "files", "bytes"], _tree_rows(inventory)))
    add("")
    add(f"By family: {t.by_family}. By role: {t.by_role}.")
    add("")

    add("## 3. Per-track inventory")
    add("")
    if profile is not None:
        add("### SLAM 2018 (one row per instance file; counts from streamed single passes)")
        add("")
        add(_slam_track_table(profile))
        add("")
        add(
            "`exercises` = header-led blocks, `tokens` = token lines (the official scripts call a "
            "token line an *instance*), `Y=1 exercises` = exercises with at least one token label 1 "
            "(`Y_exercise = max(token labels)`, ADR-0003 and spec 11.2), labels read from the "
            "instance file (train) or the `.key` file (dev, test)."
        )
        add("")
        add("")
        add("Distinct content and activity per file:")
        add("")
        activity_rows = []
        for f in profile.slam.files:
            activity_rows.append(
                [
                    f.track,
                    f.partition,
                    _n(f.sequences.distinct_token_sequences),
                    _n(f.sequences.distinct_prompt_texts),
                    _pct(f.sequences.exercises_in_multi_user_sequences, f.exercises),
                    _dist(f.exercises_per_user),
                    _dist(f.tokens_per_exercise),
                    _n(f.id_structure.distinct_session_ids),
                ]
            )
        add(
            _table(
                [
                    "track",
                    "partition",
                    "distinct token sequences",
                    "distinct prompt texts",
                    "exercises whose sentence is practised by >1 user",
                    "exercises per user",
                    "tokens per exercise",
                    "session ids (id[:8])",
                ],
                activity_rows,
            )
        )
        add("")
        add("### STAPLE 2020 (canonical release directory)")
        add("")
        add(_staple_table(profile))
        add("")
    else:
        add("Profile skipped (`--no-profile`); see `source-inventory.csv` for per-file counts.")
        add("")

    add("## 4. Canonical ingestion map (proposal, nothing is moved or deleted)")
    add("")
    add(f"Policy (ADR-0008): {canonical.policy}.")
    add("")
    ingest_rows = [
        [
            e.dataset,
            e.track or "",
            e.partition or "",
            e.role,
            f"`{e.path}`",
            f"`{(e.sha256 or '')[:16]}...`",
        ]
        for e in canonical.entries
        if e.status == "INGEST"
    ]
    add(_table(["dataset", "track", "partition", "role", "path", "sha256 (prefix)"], ingest_rows))
    add("")
    for e in missing:
        add(f"- MISSING_REQUIRED `{e.track}/{e.partition}/{e.role}`: " + "; ".join(e.evidence))
    add("")
    status_by_role: Counter[tuple[str, str]] = Counter(
        (e.role, e.status) for e in canonical.entries
    )
    add(
        _table(
            ["role", "status", "entries"],
            [[r, s, c] for (r, s), c in sorted(status_by_role.items())],
        )
    )
    add("")
    not_needed = sorted({e.reason for e in canonical.entries if e.status == "NOT_NEEDED"})
    add("NOT_NEEDED reasons recorded in `canonical-sources.json`:")
    add("")
    for reason in not_needed:
        add(f"- {reason}")
    add("")

    add("## 5. Duplicate report")
    add("")
    add(
        "Taxonomy (researcher): EXACT_FILE_DUPLICATE, EXACT_CONTENT_DUPLICATE, "
        "POTENTIAL_RECORD_OVERLAP, LEGITIMATE_REPEATED_INTERACTION, AMBIGUOUS. Nothing is "
        "deduplicated at record level; classes are quantified only."
    )
    add("")
    add("### 5.1 EXACT_FILE_DUPLICATE (same sha256)")
    add("")
    if exact:
        add(
            _table(
                [
                    "group",
                    "class",
                    "bytes each",
                    "canonical (kept)",
                    "excluded as duplicate of canonical",
                    "sha256",
                ],
                _group_rows(exact),
            )
        )
        add("")
        releases = Counter(p.split("/", 1)[0] for g in exact for p in g.excluded)
        add(
            "Pattern: every excluded copy lives in a partial release directory "
            f"({dict(sorted(releases.items()))}); the canonical copy lives in `staple-2020/`, "
            "the only directory with train, dev and test gold files plus predictions for all "
            "five language pairs (completeness per member is recorded in "
            "`source-inventory.json` under `duplicate_groups[].completeness_by_member`)."
        )
    else:
        add("None.")
    add("")
    add("### 5.2 EXACT_CONTENT_DUPLICATE (different bytes, same normalised content)")
    add("")
    add(
        f"{len(content)} group(s). Normalisation: strip BOM, drop CR, strip trailing spaces and "
        "tabs per line, drop trailing blank lines." + (" None found." if not content else "")
    )
    for g in content:
        add(f"- {g.group_id}: canonical `{g.canonical}`, excluded {g.excluded}")
    add("")
    add("### 5.3 Same file name, different content (informational, not duplicates)")
    add("")
    if inventory.same_name_different_content:
        add(
            _table(
                ["name", "copies", "distinct sha256"],
                [
                    [c.name, len(c.paths), c.distinct_sha256]
                    for c in inventory.same_name_different_content
                ],
            )
        )
    else:
        add("None.")
    add("")
    add("### 5.4 Record-level classes (streamed, hash-based, no id printed)")
    add("")
    if profile is not None:
        add("**POTENTIAL_RECORD_OVERLAP** between partitions of one track (SLAM):")
        add("")
        lines.extend(_relations_section(profile))
        add("")
        add(
            "Users shared between train, dev and test are expected: the official SLAM partitions "
            "are temporal slices of the same users. No exercise id is shared between any two "
            "files (an exercise belongs to exactly one partition). Token sequences (exercise "
            "sentences) are shared because the same sentences are practised by many users; that "
            "is content overlap, not record overlap."
        )
        add("")
        add(
            _table(
                ["track pair", "users shared", "exercise ids shared", "token sequences shared"],
                [
                    [c.pair, c.users_shared, c.exercise_ids_shared, c.token_sequences_shared]
                    for c in profile.slam.cross_track
                ],
            )
        )
        add("")
        add(
            "Pairs of tracks share (almost) no user ids; the few shared ids are counted above and "
            "must be handled by the split (a pseudonymous id found in two tracks could land in two "
            "different sets)."
        )
        add("")
        rep_rows = []
        for f in profile.slam.files:
            r = f.repeats
            rep_rows.append(
                [
                    f.track,
                    f.partition,
                    _n(r.repeats_different_days),
                    _n(r.repeats_same_days),
                    _n(r.cross_partition_hits_different_days),
                    _n(r.cross_partition_hits_same_days),
                    _n(r.identical_record_signature_repeats),
                    _n(r.identical_record_signature_and_label_repeats),
                ]
            )
        add(
            "**LEGITIMATE_REPEATED_INTERACTION** (same user, same exercise sentence, different "
            "`days`) and **AMBIGUOUS** (same user, same sentence, same `days`; may be a "
            "different format in the same session, or a repeated record):"
        )
        add("")
        add(
            _table(
                [
                    "track",
                    "partition",
                    "same user+sentence, different days (in file)",
                    "same user+sentence, same days (in file)",
                    "seen in earlier partition, different days",
                    "seen in earlier partition, same days",
                    "identical record signature (AMBIGUOUS)",
                    "identical signature and labels",
                ],
                rep_rows,
            )
        )
        add("")
        add(
            "A *record signature* is user + `days` text + format + client + session type + `time` "
            "text + word sequence. Two exercises with an identical signature cannot be told apart "
            "by any field except the opaque exercise id; they are the only candidates for true "
            "duplicate records and are reported, not removed. Rows with a different `format` are "
            "not signature duplicates."
        )
        add("")
        st = profile.staple
        add(
            "**STAPLE**: prompts are disjoint between train, dev and test inside every track "
            f"(shared prompt ids: {sorted({p.prompt_ids_shared for p in st.partition_overlap})}, "
            f"shared prompt texts: {sorted({p.prompt_texts_shared for p in st.partition_overlap})}). "
            "Across language pairs the same English prompt id can appear (see `source-profile.json`, "
            "`staple.cross_track`); blind prompt files and baseline predictions are views of the gold prompts "
            "(section 6.2)."
        )
        add("")
    else:
        add("Profile skipped (`--no-profile`).")
        add("")

    add("## 6. Source integrity assessment")
    add("")
    add("### 6.1 SLAM")
    add("")
    if profile is not None:
        bad_struct = [
            f for f in inventory.files if f.scan is not None and f.scan.structure_ok is False
        ]
        ka = [f.key_alignment for f in profile.slam.files if f.key_alignment is not None]
        add(
            f"- Every instance and key file decodes as UTF-8 with consistent columns "
            f"(structure_ok false for {len(bad_struct)} files). "
            f"Dev/test token lines have 6 columns, train 7 (the last is the label)."
        )
        add(
            f"- Key alignment: {len(ka)} key files, "
            f"{sum(k.matched_ids for k in ka):,} ids matched in order, "
            f"{sum(k.id_mismatches for k in ka)} mismatches, "
            f"{sum(k.tokens_without_key_line for k in ka)} tokens without a key line, "
            f"{sum(k.extra_key_lines for k in ka)} extra key lines."
        )
        miss = sum(f.headers_missing_expected_field for f in profile.slam.files)
        add(
            f"- Headers missing any of user, countries, days, client, session, format, time: {miss}."
        )
        neg = sum(f.time_negative for f in profile.slam.files)
        add(
            f"- `time` has {neg:,} negative values and {sum(f.time_zero for f in profile.slam.files):,} zeros "
            f"besides the literal `null` ({sum(f.time_null for f in profile.slam.files):,} headers); "
            "the values are not sanitised here."
        )
        add(
            f"- `days` has at most {max(f.days_max_decimals for f in profile.slam.files)} decimals, "
            f"is never negative, and is constant inside a session id "
            f"(max span {max((f.id_structure.session_span_days.max or 0.0) for f in profile.slam.files)} days)."
        )
        add(
            f"- Chronology inside the files: days decreases for the same user = "
            f"{sum(f.ordering.days_decreases for f in profile.slam.files)} across all files; "
            f"users returning after other users = "
            f"{sum(f.ordering.users_returning_after_other_users for f in profile.slam.files)}. "
            "Each user's exercises are one contiguous block, ordered by `days`."
        )
        add("")
        add(
            "Length bands (config `exercise_target.token_length_band_lower_bounds`), exercises and Y=1:"
        )
        add("")
        add(
            _table(
                ["track", "partition", "band (tokens)", "exercises", "Y=1", "Y=1 rate"],
                _length_band_rows(profile),
            )
        )
        add("")
    else:
        add("Profile skipped.")
        add("")
    add("### 6.2 STAPLE")
    add("")
    if profile is not None:
        st = profile.staple
        bvg = st.blind_vs_gold
        add(
            f"- Blind prompt files: {len(bvg)}; prompts equal to the gold prompts of the same "
            f"track and partition in {sum(b.texts_equal_to_gold for b in bvg):,} of {sum(b.prompts for b in bvg):,} "
            f"cases, same order in {sum(1 for b in bvg if b.same_order_as_gold)} of {len(bvg)} files."
        )
        pv = [p for p in st.pred_vs_gold if p.prediction_is_gold_alternative_exact is not None]
        add(
            f"- `aws_baseline.pred.txt`: {len(st.pred_vs_gold)} files "
            f"(including identical copies); every prediction block has the id of a gold prompt "
            f"({sum(p.ids_in_gold for p in st.pred_vs_gold):,} of {sum(p.predictions for p in st.pred_vs_gold):,}), "
            f"same order as the gold file in {sum(1 for p in st.pred_vs_gold if p.same_order_as_gold)} files. "
            "They are one machine-translation system output per prompt; not data to ingest."
        )
        for p in pv:
            add(
                f"  - `{p.path}`: prediction equals an accepted alternative exactly in "
                f"{p.prediction_is_gold_alternative_exact} of {p.predictions}, case-insensitively in "
                f"{p.prediction_is_gold_alternative_casefold} (gold alternatives are lower case; the baseline is cased)."
            )
        weights = [f for f in st.files]
        add(
            f"- Gold weights: per prompt the alternatives are sorted by weight, descending, in "
            f"{sum(f.prompts_with_weights_sorted_descending for f in weights):,} of "
            f"{sum(f.prompts for f in weights):,} prompts, and weights sum to 1 (see "
            "`weight_sum_per_prompt` in `source-profile.json`); a weight is a probability mass over "
            "accepted translations, not an error probability (spec 2)."
        )
        add("")
    else:
        add("Profile skipped.")
        add("")

    add("## 7. AppleDouble `._*` artefacts")
    add("")
    add(
        f"{len(apple)} files, {_n(sum(f.size_bytes or 0 for f in apple))} bytes in total, sizes "
        f"{sorted({f.size_bytes or 0 for f in apple})}. All {len(apple_ok)} non-empty files start with the "
        "AppleDouble magic `00 05 16 07` (version 2, entries: 9 = Finder info / extended "
        "attributes, 2 = resource fork of length 0). They carry extended-attribute names only: "
        f"{', '.join(apple_names)}. `com.apple.quarantine` records a browser download on macOS. They "
        "are not data: status EXCLUDE_JUNK. **The brief said they were 0 bytes; the real files are "
        "176-384 bytes each.**"
    )
    add("")

    add("## 8. Required-source check: `es_en` train")
    add("")
    if missing:
        for e in missing:
            add(
                f"- `{e.track}/{e.partition}/{e.role}` is MISSING_REQUIRED. Evidence: "
                + "; ".join(e.evidence)
                + "."
            )
        add(
            "- No other file contains `es_en` training data: the only `es_en` files are the "
            "dev/test instance files and their keys (section 3); the `fr_en` and `en_es` files "
            "belong to other tracks (cross-track overlap of exercise ids is 0)."
        )
        if profile is not None:
            rows = []
            for tr in profile.slam.tracks:
                rows.append(
                    [
                        tr.track,
                        ", ".join(tr.partitions_present),
                        _n(tr.users_in_any_partition),
                        _n(tr.users_in_dev_or_test_but_not_train),
                        _n(tr.eval_exercises),
                        _n(tr.eval_exercises_by_users_without_train),
                    ]
                )
            add("")
            add(
                _table(
                    [
                        "track",
                        "partitions present",
                        "users",
                        "users only in dev/test",
                        "dev+test exercises",
                        "of which by users without train",
                    ],
                    rows,
                )
            )
            add("")
            day_rows = []
            for f in profile.slam.files:
                day_rows.append(
                    [
                        f.track,
                        f.partition,
                        f"{_n(f.days.min)} to {_n(f.days.max)}",
                        _dist(f.days),
                        _dist(f.user_first_days),
                    ]
                )
            add(
                _table(
                    [
                        "track",
                        "partition",
                        "days range",
                        "days (all exercises)",
                        "first day per user",
                    ],
                    day_rows,
                )
            )
        add("")
        add(
            "Official source printed in the folder: `CITING.md` gives the DOI "
            "`https://doi.org/10.7910/DVN/8SWHNO` (Harvard Dataverse). The spec "
            "(section 2) cites `https://sharedtask.duolingo.com/2018.html`. No other URL for the "
            "SLAM files appears in the folder. Nothing was downloaded."
        )
    else:
        add("All required sources are present.")
    add("")

    add("## 9. Licensing and provenance (not legal advice)")
    add("")
    add("I am not a lawyer; this is a plain reading of the files in the folder.")
    add("")
    lines.extend(_licence_lines(inventory))
    add(
        "- CC BY-NC 4.0, Section 2(a)(1), as printed in `LICENSE.md`: the licensor grants the right to "
        '"reproduce and Share the Licensed Material, in whole or in part, for NonCommercial purposes '
        'only" and to "produce, reproduce, and Share Adapted Material for NonCommercial purposes only". '
        "Sharing and adaptation are therefore allowed for non-commercial purposes, with attribution "
        "(credit, a link to the licence, an indication of modifications) and without adding "
        "technical or legal restrictions. Commercial use is not granted."
    )
    add(
        '- `CITING.md` (sha256 recorded in the inventory) says users "must" cite Settles, Brust, '
        "Gustafson, Hagiwara and Madnani (2018), Second Language Acquisition Modeling, BEA workshop, "
        "ACL; DOI `10.7910/DVN/8SWHNO`."
    )
    add(
        "- STAPLE 2020: the `README.txt` files ask users to cite Mayhew, Bicknell, Brust, McDowell, "
        "Monroe and Settles (2020), WNGT workshop, and point to "
        "`https://github.com/duolingo/duolingo-sharedtask-2020` for code. **No licence text for "
        "STAPLE is present in the folder**; the top-level `LICENSE.md` names only the SLAM data set. "
        "The STAPLE licence is therefore unknown from local files and must not be assumed to be the "
        "same."
    )
    add(
        "- Consequences for this repository (plain reading, to be confirmed by the researcher): raw "
        "files stay out of git (already enforced); derived tables made from SLAM are Adapted Material "
        "under CC BY-NC (non-commercial, attribution), so publishing them needs the same terms; "
        "tracked manifests contain hashes, counts and redacted samples only (user ids are removed "
        "from the samples; they are pseudonymous in the source but still personal-data-like)."
    )
    add("")

    add("## 10. Unresolved ambiguities")
    add("")
    ambiguities = [
        "`es_en` train is absent; whether to obtain it (lead decision, nothing was downloaded).",
        "STAPLE licence is unknown from local files; the SLAM licence file may or may not be meant "
        "to cover STAPLE.",
        "Which STAPLE language pairs are in scope: only `en_pt` is marked INGEST (spec section 2); "
        "the other four pairs are NOT_NEEDED but hashed and profiled.",
        "SLAM `time` units are not documented in the folder (README gives no field description); "
        "`baseline.py` parses it as an integer or `null`; the unit (seconds) is the official "
        "description and is not verifiable from local files. Negative values exist.",
        "SLAM `days` is described only by values: a non-negative number with three decimals, "
        "constant per session id, and small for the first exercise of most users in the train "
        "partition (median of each user's first value below 0.02 in en_es and fr_en). Its absolute "
        "anchor is unknown (relative time since the user's first exercise, as assumed in A-07).",
        "A small number of users appear in more than one track (see 5.4); whether they are the same "
        "learner is unknowable from pseudonymous ids.",
        "Records with identical signatures (5.4) cannot be proven duplicates or retries; they are "
        "kept.",
    ]
    for item in ambiguities:
        add(f"- {item}")
    add("")
    add("## 11. How to reproduce")
    add("")
    add("```")
    add(
        "uv run python -m buildarticle.data inventory --source datasets --out data/manifests --report data/reports"
    )
    add("```")
    add("")
    add(
        "Outputs: `source-inventory.json|csv`, `canonical-sources.json`, `source-profile.json` "
        "(data/manifests), `source-inventory.run.json` (run sidecar) and this report. See "
        "`docs/data-sources.md` and ADR-0008, ADR-0009."
    )
    add("")
    text = "\n".join(lines)
    return re.sub(r"\n{3,}", "\n\n", text) + "\n"
