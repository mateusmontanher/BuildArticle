"""Streaming, memory-bounded profile of the SLAM 2018 and STAPLE 2020 source files (Gate A).

This module only *describes* the files that the canonical-source map selects; it never
modifies, dedupes or converts them. Everything is counted in single streamed passes; the only
state kept in memory is hash sets/dicts of 64-bit Python hashes (per user, per exercise id,
per token sequence) and ``array('d')`` columns for quantiles. Identifiers are only ever
compared by hash and counted: no user id is written to any output.

Terminology (as in the official SLAM scripts ``baseline.py`` / ``eval.py``): an *exercise* is one
header-led block of the data file; a SLAM *instance* is one token line (the scripts call its
12-character id ``instance_id``); ``exercise_id = id[:10]``, ``session_id = id[:8]``,
``exercise_index = id[8:10]``, ``token_index = id[10:12]``.
"""

from __future__ import annotations

import hashlib
from array import array
from bisect import bisect_right
from collections import Counter
from collections.abc import Callable, Iterator, Sequence
from dataclasses import dataclass, field
from pathlib import Path

from pydantic import BaseModel, ConfigDict

import buildarticle
from buildarticle.config.schema import ProjectConfig
from buildarticle.data.inventory import SCHEMA_VERSION, CanonicalEntry, CanonicalSources

PROFILE_TOOL = "buildarticle.data.sources"
EXPECTED_HEADER_FIELDS = ("user", "countries", "days", "client", "session", "format", "time")
SLAM_PARTITION_ORDER = ("train", "dev", "test")
_PARTITION_INDEX = {"train": 0, "dev": 1, "test": 2}
_ALT_BANDS = (1, 2, 6, 21, 101)  # alternatives-per-prompt band lower bounds


class _Model(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


# ---------------------------------------------------------------------------- models


class Dist(_Model):
    n: int
    min: float | None
    p05: float | None
    p25: float | None
    p50: float | None
    p75: float | None
    p95: float | None
    max: float | None
    mean: float | None


class LengthBand(_Model):
    band: str
    exercises: int
    error_exercises: int


class KeyAlignment(_Model):
    key_path: str
    key_sha256: str | None
    key_lines: int
    matched_ids: int
    id_mismatches: int
    tokens_without_key_line: int
    extra_key_lines: int
    label_0: int
    label_1: int


class IdStructure(_Model):
    id_length_counts: dict[str, int]
    distinct_session_ids: int
    distinct_exercise_ids: int
    exercise_ids_repeated_in_file: int
    token_prefix_mismatch: int
    token_position_not_numeric: int
    token_position_not_consecutive_from_01: int
    session_run_user_changes: int
    session_ids_reappearing_noncontiguously: int
    exercise_index_not_increasing_within_session: int
    exercise_index_gaps_within_session: int
    exercises_per_session_id: Dist
    session_span_days: Dist


class Ordering(_Model):
    user_runs: int
    users_returning_after_other_users: int
    users_with_days_decrease: int
    days_decreases: int
    max_days_decrease: float
    exercises_with_same_days_as_previous_of_same_user: int
    same_days_ties_across_different_session_ids: int
    users_with_any_same_days_tie: int


class SequenceStats(_Model):
    distinct_token_sequences: int
    sequences_single_user: int
    sequences_multi_user: int
    exercises_in_multi_user_sequences: int
    distinct_prompt_texts: int


class RepeatStats(_Model):
    distinct_user_sequence_pairs: int
    repeats_different_days: int
    repeats_same_days: int
    cross_partition_hits_different_days: int
    cross_partition_hits_same_days: int
    identical_record_signature_repeats: int
    identical_record_signature_and_label_repeats: int


class SlamFileProfile(_Model):
    path: str
    sha256: str | None
    track: str
    partition: str
    exercises: int
    tokens: int
    users: int
    exercises_per_user: Dist
    tokens_per_exercise: Dist
    header_fields: dict[str, int]
    headers_missing_expected_field: int
    prompt_lines: int
    prompt_presence_by_format: dict[str, dict[str, int]]
    format_counts: dict[str, int]
    client_counts: dict[str, int]
    session_type_counts: dict[str, int]
    countries_top: dict[str, int]
    distinct_country_values: int
    multi_country_exercises: int
    days: Dist
    days_max_decimals: int
    days_negative: int
    user_first_days: Dist
    user_last_days: Dist
    time: Dist
    time_null: int
    time_null_by_format: dict[str, int]
    time_non_integer: int
    time_negative: int
    time_zero: int
    tokens_label_0: int
    tokens_label_1: int
    token_error_rate: float | None
    exercises_y1: int
    exercise_error_rate: float | None
    length_bands: list[LengthBand]
    key_alignment: KeyAlignment | None
    id_structure: IdStructure
    ordering: Ordering
    sequences: SequenceStats
    repeats: RepeatStats


class PartitionPair(_Model):
    pair: str
    users_a: int
    users_b: int
    users_shared: int
    users_only_a: int
    users_only_b: int
    exercise_ids_shared: int
    token_sequences_shared: int
    users_with_all_a_days_before_all_b_days: int
    users_with_boundary_day_tie: int
    users_with_strictly_overlapping_days: int


class TrackRelations(_Model):
    track: str
    partitions_present: list[str]
    users_by_partition: dict[str, int]
    users_in_any_partition: int
    users_in_dev_or_test_but_not_train: int
    eval_exercises: int
    eval_exercises_by_users_without_train: int
    pairs: list[PartitionPair]
    days_range_by_partition: dict[str, list[float]]
    user_first_days_by_partition: dict[str, Dist]


class TrackPairOverlap(_Model):
    pair: str
    users_shared: int
    exercise_ids_shared: int
    token_sequences_shared: int


class SlamProfile(_Model):
    files: list[SlamFileProfile]
    tracks: list[TrackRelations]
    cross_track: list[TrackPairOverlap]
    missing_required: list[str]


class StapleFileProfile(_Model):
    path: str
    sha256: str | None
    track: str
    partition: str
    role: str
    release_dir: str
    prompts: int
    distinct_prompt_ids: int
    prompt_ids_repeated_in_file: int
    alternatives: int
    alternatives_per_prompt: Dist
    alternatives_per_prompt_bands: dict[str, int]
    prompts_with_single_alternative: int
    weight_min: float | None
    weight_max: float | None
    weight_zero_or_negative: int
    weight_sum_per_prompt: Dist
    prompts_with_duplicate_alternative_text: int
    prompts_with_weights_sorted_descending: int
    prompt_chars: Dist
    prompt_id_equals_md5_of_text: int


class StaplePairOverlap(_Model):
    track: str
    pair: str
    prompt_ids_a: int
    prompt_ids_b: int
    prompt_ids_shared: int
    prompt_texts_shared: int


class StapleCrossTrack(_Model):
    partition: str
    pair: str
    prompt_ids_shared: int
    prompt_ids_a: int
    prompt_ids_b: int


class BlindVsGold(_Model):
    path: str
    track: str
    partition: str
    prompts: int
    ids_in_gold: int
    texts_equal_to_gold: int
    same_order_as_gold: bool
    gold_prompts: int


class PredVsGold(_Model):
    path: str
    track: str
    partition: str
    release_dir: str
    predictions: int
    ids_in_gold: int
    same_order_as_gold: bool
    prediction_is_gold_alternative_exact: int | None
    prediction_is_gold_alternative_casefold: int | None
    gold_prompts: int


class StapleProfile(_Model):
    files: list[StapleFileProfile]
    partition_overlap: list[StaplePairOverlap]
    cross_track: list[StapleCrossTrack]
    blind_vs_gold: list[BlindVsGold]
    pred_vs_gold: list[PredVsGold]


class SourceProfile(_Model):
    schema_version: int
    tool: str
    package_version: str
    config_hash: str
    source_tree_sha256: str
    length_band_lower_bounds: list[int]
    slam: SlamProfile
    staple: StapleProfile


# ---------------------------------------------------------------------------- helpers


def dist_of(values: Sequence[float]) -> Dist:
    n = len(values)
    if n == 0:
        return Dist(
            n=0, min=None, p05=None, p25=None, p50=None, p75=None, p95=None, max=None, mean=None
        )
    ordered = sorted(values)

    def q(p: float) -> float:
        return float(ordered[min(n - 1, max(0, round(p * (n - 1))))])

    return Dist(
        n=n,
        min=float(ordered[0]),
        p05=q(0.05),
        p25=q(0.25),
        p50=q(0.5),
        p75=q(0.75),
        p95=q(0.95),
        max=float(ordered[-1]),
        mean=round(sum(ordered) / n, 6),
    )


def _lines(path: Path) -> Iterator[str]:
    """Decoded lines without EOL (undecodable bytes become U+FFFD; Gate A counts them)."""
    with path.open("rb") as handle:
        for raw in handle:
            yield raw.decode("utf-8", errors="replace").rstrip("\r\n")


def _band_labels(bounds: Sequence[int]) -> list[str]:
    labels = []
    for index, lower in enumerate(bounds):
        if index + 1 < len(bounds):
            labels.append(f"{lower}-{bounds[index + 1] - 1}")
        else:
            labels.append(f"{lower}+")
    return labels


def _sha_of(entries: dict[str, CanonicalEntry], path: str) -> str | None:
    entry = entries.get(path)
    return entry.sha256 if entry else None


# ---------------------------------------------------------------------------- SLAM


@dataclass
class _SlamState:
    """Cross-file state of one SLAM file (hash sets and per-user day ranges only)."""

    track: str
    partition: str
    user_days: dict[int, list[float]] = field(default_factory=dict)  # user -> [min, max, n]
    exercise_ids: set[int] = field(default_factory=set)
    sequences: set[int] = field(default_factory=set)


def _profile_slam_file(
    path: Path,
    rel: str,
    sha: str | None,
    key_path: Path | None,
    key_rel: str | None,
    key_sha: str | None,
    track: str,
    partition: str,
    bounds: Sequence[int],
    pairs: dict[int, int],
) -> tuple[SlamFileProfile, _SlamState]:
    state = _SlamState(track=track, partition=partition)
    part_idx = _PARTITION_INDEX[partition]
    train_labels = partition == "train"

    header_fields: Counter[str] = Counter()
    missing_expected = 0
    prompt_lines = 0
    prompt_by_format: dict[str, Counter[str]] = {}
    formats: Counter[str] = Counter()
    clients: Counter[str] = Counter()
    sessions: Counter[str] = Counter()
    countries: Counter[str] = Counter()
    multi_country = 0
    days_all = array("d")
    time_all = array("d")
    time_null = 0
    time_null_by_format: Counter[str] = Counter()
    time_non_int = 0
    time_negative = 0
    time_zero = 0
    days_neg = 0
    max_decimals = 0
    tokens_per_ex = array("d")
    ex_per_user: Counter[int] = Counter()
    prompt_hashes: set[int] = set()

    tokens = 0
    label_counts = [0, 0]
    ex_y1 = 0
    band_counts = [[0, 0] for _ in bounds]

    # id structure
    id_len: Counter[int] = Counter()
    session_ids: set[int] = set()
    exercise_repeats = 0
    prefix_mismatch = 0
    pos_not_numeric = 0
    pos_not_consecutive = 0
    run_user_changes = 0
    sid_reappear = 0
    idx_not_increasing = 0
    idx_gaps = 0
    ex_per_session = array("d")
    session_spans = array("d")
    last_sid: str | None = None
    last_idx = 0
    run_user = 0
    run_first_days = 0.0
    run_last_days = 0.0
    run_count = 0

    # ordering
    last_user_seen: int | None = None
    user_runs = 0
    returning = 0
    last_days: dict[int, float] = {}
    decreases = 0
    decrease_users: set[int] = set()
    max_decrease = 0.0
    ties = 0
    ties_cross_session = 0
    tie_users: set[int] = set()
    last_sid_of_user: dict[int, str] = {}

    # sequences / repeats
    seq_first_user: dict[int, int] = {}
    seq_n_ex: Counter[int] = Counter()
    repeats_diff = repeats_same = cross_diff = cross_same = 0
    distinct_pairs = 0
    signatures: set[int] = set()
    signatures_labels: set[int] = set()
    sig_repeats = sig_label_repeats = 0
    ex_label_chars: list[str] = []

    # key alignment
    key_iter: Iterator[str] | None = None
    key_lines = matched = id_mismatch = tokens_no_key = 0
    key_label = [0, 0]
    if key_path is not None:
        key_iter = (ln for ln in _lines(key_path) if ln.strip())

    # current exercise
    header: dict[str, str] | None = None
    prompt: str | None = None
    words: list[str] = []
    ex_labels = 0
    ex_first_id = ""
    ex_tokens = 0

    exercises = 0

    def finalize() -> None:
        nonlocal header, prompt, words, ex_labels, ex_first_id, ex_tokens, exercises
        nonlocal ex_y1, missing_expected, prompt_lines, multi_country, time_null, time_non_int
        nonlocal days_neg, max_decimals, last_user_seen, user_runs, returning, decreases
        nonlocal max_decrease, ties, repeats_diff, repeats_same, cross_diff, cross_same
        nonlocal distinct_pairs, exercise_repeats, last_sid, last_idx, run_user, run_first_days
        nonlocal run_last_days, run_count, run_user_changes, sid_reappear, idx_not_increasing
        nonlocal idx_gaps, time_negative, time_zero, ties_cross_session
        nonlocal sig_repeats, sig_label_repeats
        if header is None:
            words, ex_labels, ex_tokens, prompt = [], 0, 0, None
            ex_label_chars.clear()
            return
        exercises += 1
        h = header
        if any(f not in h for f in EXPECTED_HEADER_FIELDS):
            missing_expected += 1
        for name in h:
            header_fields[name] += 1
        user = hash(h.get("user", ""))
        sid = ex_first_id[:8]
        fmt = h.get("format", "")
        formats[fmt] += 1
        clients[h.get("client", "")] += 1
        sessions[h.get("session", "")] += 1
        country = h.get("countries", "")
        countries[country] += 1
        if "|" in country:
            multi_country += 1
        has_prompt = prompt is not None
        counter = prompt_by_format.setdefault(fmt, Counter())
        counter["exercises"] += 1
        if has_prompt:
            counter["with_prompt"] += 1
            prompt_lines += 1
            prompt_hashes.add(hash(prompt))
        # days
        days_text = h.get("days", "")
        try:
            days = float(days_text)
        except ValueError:
            days = float("nan")
        if days == days:  # not NaN
            days_all.append(days)
            if days < 0:
                days_neg += 1
            if "." in days_text:
                max_decimals = max(max_decimals, len(days_text.split(".", 1)[1]))
            stats = state.user_days.get(user)
            if stats is None:
                state.user_days[user] = [days, days, 1.0]
            else:
                stats[0] = min(stats[0], days)
                stats[1] = max(stats[1], days)
                stats[2] += 1.0
            previous = last_days.get(user)
            if previous is not None:
                if days < previous:
                    decreases += 1
                    decrease_users.add(user)
                    max_decrease = max(max_decrease, previous - days)
                elif days == previous:
                    ties += 1
                    tie_users.add(user)
                    if last_sid_of_user.get(user) != sid:
                        ties_cross_session += 1
            last_days[user] = days
            last_sid_of_user[user] = sid
        # time
        time_text = h.get("time", "")
        if time_text == "null":
            time_null += 1
            time_null_by_format[fmt] += 1
        else:
            try:
                seconds = int(time_text)
            except ValueError:
                time_non_int += 1
            else:
                time_all.append(float(seconds))
                if seconds < 0:
                    time_negative += 1
                elif seconds == 0:
                    time_zero += 1
        # user run order
        if user != last_user_seen:
            user_runs += 1
            if user in ex_per_user:
                returning += 1
            last_user_seen = user
        ex_per_user[user] += 1
        # tokens / labels
        n = len(words)
        tokens_per_ex.append(float(n))
        band = max(0, bisect_right(bounds, n) - 1) if n >= bounds[0] else None
        if band is not None:
            band_counts[band][0] += 1
            if ex_labels > 0:
                band_counts[band][1] += 1
        if ex_labels > 0:
            ex_y1 += 1
        # exercise / session ids
        ex_hash = hash(ex_first_id)
        if ex_hash in state.exercise_ids:
            exercise_repeats += 1
        state.exercise_ids.add(ex_hash)
        try:
            idx = int(ex_first_id[8:10])
        except ValueError:
            idx = -1
        if sid != last_sid:
            if last_sid is not None:
                ex_per_session.append(float(run_count))
                session_spans.append(run_last_days - run_first_days)
            if hash(sid) in session_ids:
                sid_reappear += 1
            session_ids.add(hash(sid))
            last_sid, last_idx, run_user, run_count = sid, idx, user, 0
            run_first_days = days if days == days else 0.0
        else:
            if user != run_user:
                run_user_changes += 1
            if idx <= last_idx:
                idx_not_increasing += 1
            elif idx != last_idx + 1:
                idx_gaps += 1
            last_idx = idx
        run_count += 1
        run_last_days = days if days == days else run_last_days
        # sequence and repeats
        seq = hash(tuple(words))
        state.sequences.add(seq)
        seq_n_ex[seq] += 1
        first_user = seq_first_user.get(seq)
        if first_user is None:
            seq_first_user[seq] = user
        elif first_user != user:
            seq_first_user[seq] = 0
        if days == days:
            key = (user * 1000003) ^ seq
            dm = round(days * 1000)
            stored = pairs.get(key)
            if stored is None:
                distinct_pairs += 1
            else:
                same_part = (stored & 7) == part_idx
                same_days = (stored >> 3) == dm
                if same_part and same_days:
                    repeats_same += 1
                elif same_part:
                    repeats_diff += 1
                elif same_days:
                    cross_same += 1
                else:
                    cross_diff += 1
            pairs[key] = (dm << 3) | part_idx
        # identical record signature: same user, day stamp, format, client, session type,
        # time and word sequence (labels excluded, then included)
        signature = hash(
            (user, days_text, fmt, h.get("client", ""), h.get("session", ""), time_text, seq)
        )
        if signature in signatures:
            sig_repeats += 1
        signatures.add(signature)
        with_labels = hash((signature, tuple(ex_label_chars)))
        if with_labels in signatures_labels:
            sig_label_repeats += 1
        signatures_labels.add(with_labels)
        ex_label_chars.clear()
        header, prompt, words, ex_labels, ex_tokens, ex_first_id = None, None, [], 0, 0, ""

    for line in _lines(path):
        if not line.strip():
            finalize()
            continue
        if line.startswith("#"):
            if line.startswith("# user:"):
                if header is not None:  # previous exercise was not closed by a blank line
                    finalize()
                fields: dict[str, str] = {}
                for part in line.split()[1:]:
                    k, _, v = part.partition(":")
                    fields[k] = v
                header = fields
            elif line.startswith("# prompt:"):
                if header is not None:
                    finalize()
                prompt = line[len("# prompt:") :]
            continue
        parts = line.split()
        tokens += 1
        tok_id = parts[0]
        id_len[len(tok_id)] += 1
        if ex_tokens == 0:
            ex_first_id = tok_id[:10]
        elif tok_id[:10] != ex_first_id:
            prefix_mismatch += 1
        ex_tokens += 1
        try:
            if int(tok_id[10:12]) != ex_tokens:
                pos_not_consecutive += 1
        except ValueError:
            pos_not_numeric += 1
        words.append(parts[1] if len(parts) > 1 else "")
        label_text: str | None = None
        if train_labels and len(parts) >= 7:
            label_text = parts[6]
        if key_iter is not None:
            key_line = next(key_iter, None)
            if key_line is None:
                tokens_no_key += 1
            else:
                key_lines += 1
                kparts = key_line.split()
                if kparts and kparts[0] == tok_id:
                    matched += 1
                else:
                    id_mismatch += 1
                label_text = kparts[1] if len(kparts) > 1 else None
                if label_text in ("0", "1"):
                    key_label[int(label_text)] += 1
        if label_text == "1":
            label_counts[1] += 1
            ex_labels += 1
            ex_label_chars.append("1")
        elif label_text == "0":
            label_counts[0] += 1
            ex_label_chars.append("0")
    finalize()
    if last_sid is not None:
        ex_per_session.append(float(run_count))
        session_spans.append(run_last_days - run_first_days)
    extra_key = 0
    if key_iter is not None:
        for _unmatched in key_iter:
            key_lines += 1
            extra_key += 1

    user_first = array("d", (v[0] for v in state.user_days.values()))
    user_last = array("d", (v[1] for v in state.user_days.values()))
    total_labels = label_counts[0] + label_counts[1]
    seq_multi = sum(1 for u in seq_first_user.values() if u == 0)
    ex_in_multi = sum(seq_n_ex[s] for s, u in seq_first_user.items() if u == 0)
    key_model: KeyAlignment | None = None
    if key_rel is not None:
        key_model = KeyAlignment(
            key_path=key_rel,
            key_sha256=key_sha,
            key_lines=key_lines,
            matched_ids=matched,
            id_mismatches=id_mismatch,
            tokens_without_key_line=tokens_no_key,
            extra_key_lines=extra_key,
            label_0=key_label[0],
            label_1=key_label[1],
        )
    profile = SlamFileProfile(
        path=rel,
        sha256=sha,
        track=track,
        partition=partition,
        exercises=exercises,
        tokens=tokens,
        users=len(state.user_days),
        exercises_per_user=dist_of([float(v) for v in ex_per_user.values()]),
        tokens_per_exercise=dist_of(tokens_per_ex),
        header_fields=dict(sorted(header_fields.items())),
        headers_missing_expected_field=missing_expected,
        prompt_lines=prompt_lines,
        prompt_presence_by_format={
            k: dict(sorted(v.items())) for k, v in sorted(prompt_by_format.items())
        },
        format_counts=dict(sorted(formats.items())),
        client_counts=dict(sorted(clients.items())),
        session_type_counts=dict(sorted(sessions.items())),
        countries_top=dict(countries.most_common(10)),
        distinct_country_values=len(countries),
        multi_country_exercises=multi_country,
        days=dist_of(days_all),
        days_max_decimals=max_decimals,
        days_negative=days_neg,
        user_first_days=dist_of(user_first),
        user_last_days=dist_of(user_last),
        time=dist_of(time_all),
        time_null=time_null,
        time_null_by_format=dict(sorted(time_null_by_format.items())),
        time_non_integer=time_non_int,
        time_negative=time_negative,
        time_zero=time_zero,
        tokens_label_0=label_counts[0],
        tokens_label_1=label_counts[1],
        token_error_rate=round(label_counts[1] / total_labels, 6) if total_labels else None,
        exercises_y1=ex_y1,
        exercise_error_rate=round(ex_y1 / exercises, 6) if exercises else None,
        length_bands=[
            LengthBand(band=label, exercises=c[0], error_exercises=c[1])
            for label, c in zip(_band_labels(bounds), band_counts, strict=True)
        ],
        key_alignment=key_model,
        id_structure=IdStructure(
            id_length_counts={str(k): v for k, v in sorted(id_len.items())},
            distinct_session_ids=len(session_ids),
            distinct_exercise_ids=len(state.exercise_ids),
            exercise_ids_repeated_in_file=exercise_repeats,
            token_prefix_mismatch=prefix_mismatch,
            token_position_not_numeric=pos_not_numeric,
            token_position_not_consecutive_from_01=pos_not_consecutive,
            session_run_user_changes=run_user_changes,
            session_ids_reappearing_noncontiguously=sid_reappear,
            exercise_index_not_increasing_within_session=idx_not_increasing,
            exercise_index_gaps_within_session=idx_gaps,
            exercises_per_session_id=dist_of(ex_per_session),
            session_span_days=dist_of(session_spans),
        ),
        ordering=Ordering(
            user_runs=user_runs,
            users_returning_after_other_users=returning,
            users_with_days_decrease=len(decrease_users),
            days_decreases=decreases,
            max_days_decrease=round(max_decrease, 6),
            exercises_with_same_days_as_previous_of_same_user=ties,
            same_days_ties_across_different_session_ids=ties_cross_session,
            users_with_any_same_days_tie=len(tie_users),
        ),
        sequences=SequenceStats(
            distinct_token_sequences=len(seq_first_user),
            sequences_single_user=len(seq_first_user) - seq_multi,
            sequences_multi_user=seq_multi,
            exercises_in_multi_user_sequences=ex_in_multi,
            distinct_prompt_texts=len(prompt_hashes),
        ),
        repeats=RepeatStats(
            distinct_user_sequence_pairs=distinct_pairs,
            repeats_different_days=repeats_diff,
            repeats_same_days=repeats_same,
            cross_partition_hits_different_days=cross_diff,
            cross_partition_hits_same_days=cross_same,
            identical_record_signature_repeats=sig_repeats,
            identical_record_signature_and_label_repeats=sig_label_repeats,
        ),
    )
    return profile, state


def _pair_overlap(a: _SlamState, b: _SlamState) -> PartitionPair:
    ua, ub = a.user_days, b.user_days
    shared = ua.keys() & ub.keys()
    before = tie = overlapping = 0
    for user in shared:
        if ua[user][1] < ub[user][0]:
            before += 1
        elif ua[user][1] == ub[user][0]:
            tie += 1
        else:
            overlapping += 1
    return PartitionPair(
        pair=f"{a.partition}&{b.partition}",
        users_a=len(ua),
        users_b=len(ub),
        users_shared=len(shared),
        users_only_a=len(ua) - len(shared),
        users_only_b=len(ub) - len(shared),
        exercise_ids_shared=len(a.exercise_ids & b.exercise_ids),
        token_sequences_shared=len(a.sequences & b.sequences),
        users_with_all_a_days_before_all_b_days=before,
        users_with_boundary_day_tie=tie,
        users_with_strictly_overlapping_days=overlapping,
    )


def _track_relations(
    track: str, states: list[_SlamState], files: list[SlamFileProfile]
) -> TrackRelations:
    by_part = {s.partition: s for s in states}
    train = by_part.get("train")
    train_users = set(train.user_days) if train else set()
    eval_users: set[int] = set()
    for part in ("dev", "test"):
        if part in by_part:
            eval_users |= set(by_part[part].user_days)
    eval_exercises = 0
    eval_without_train = 0
    for part in ("dev", "test"):
        state = by_part.get(part)
        if state is None:
            continue
        for user, stats in state.user_days.items():
            eval_exercises += int(stats[2])
            if user not in train_users:
                eval_without_train += int(stats[2])
    pairs = []
    ordered = [by_part[p] for p in SLAM_PARTITION_ORDER if p in by_part]
    for i, a in enumerate(ordered):
        for b in ordered[i + 1 :]:
            pairs.append(_pair_overlap(a, b))
    all_users: set[int] = set()
    for s in states:
        all_users |= set(s.user_days)
    profile_by_part = {f.partition: f for f in files if f.track == track}
    return TrackRelations(
        track=track,
        partitions_present=[p for p in SLAM_PARTITION_ORDER if p in by_part],
        users_by_partition={p: len(by_part[p].user_days) for p in by_part},
        users_in_any_partition=len(all_users),
        users_in_dev_or_test_but_not_train=len(eval_users - train_users),
        eval_exercises=eval_exercises,
        eval_exercises_by_users_without_train=eval_without_train,
        pairs=pairs,
        days_range_by_partition={
            p: [
                profile_by_part[p].days.min if profile_by_part[p].days.min is not None else 0.0,
                profile_by_part[p].days.max if profile_by_part[p].days.max is not None else 0.0,
            ]
            for p in profile_by_part
        },
        user_first_days_by_partition={
            p: profile_by_part[p].user_first_days for p in profile_by_part
        },
    )


def profile_slam(
    root: Path,
    canonical: CanonicalSources,
    bounds: Sequence[int],
    on_step: Callable[[str], None] | None,
) -> SlamProfile:
    """Profile every canonical SLAM instance file (with its key file for dev/test)."""
    entries = {e.path: e for e in canonical.entries if e.path is not None}
    ingest = [
        e
        for e in canonical.entries
        if e.path is not None and e.status == "INGEST" and e.dataset == "slam"
    ]
    keys = {(e.track, e.partition): e for e in ingest if e.role == "slam_labels_key"}
    instances = sorted(
        (e for e in ingest if e.role == "slam_instances"),
        key=lambda e: (e.track or "", _PARTITION_INDEX.get(e.partition or "", 9)),
    )
    files: list[SlamFileProfile] = []
    states_by_track: dict[str, list[_SlamState]] = {}
    pairs: dict[int, int] = {}
    current_track: str | None = None
    for entry in instances:
        assert entry.path is not None and entry.track is not None and entry.partition is not None
        if entry.track != current_track:
            pairs = {}  # per-track memory bound: (user, sequence) pairs of the previous track go
            current_track = entry.track
        key_entry = keys.get((entry.track, entry.partition))
        if on_step:
            on_step(f"profile slam {entry.path}")
        profile, state = _profile_slam_file(
            root / entry.path,
            entry.path,
            _sha_of(entries, entry.path),
            root / key_entry.path if key_entry and key_entry.path else None,
            key_entry.path if key_entry else None,
            key_entry.sha256 if key_entry else None,
            entry.track,
            entry.partition,
            bounds,
            pairs,
        )
        files.append(profile)
        states_by_track.setdefault(entry.track, []).append(state)
    tracks = [
        _track_relations(track, states, files) for track, states in sorted(states_by_track.items())
    ]
    cross: list[TrackPairOverlap] = []
    merged: dict[str, tuple[set[int], set[int], set[int]]] = {}
    for track, states in states_by_track.items():
        users: set[int] = set()
        ids: set[int] = set()
        seqs: set[int] = set()
        for s in states:
            users |= set(s.user_days)
            ids |= s.exercise_ids
            seqs |= s.sequences
        merged[track] = (users, ids, seqs)
    names = sorted(merged)
    for i, a in enumerate(names):
        for b in names[i + 1 :]:
            cross.append(
                TrackPairOverlap(
                    pair=f"{a}&{b}",
                    users_shared=len(merged[a][0] & merged[b][0]),
                    exercise_ids_shared=len(merged[a][1] & merged[b][1]),
                    token_sequences_shared=len(merged[a][2] & merged[b][2]),
                )
            )
    missing = sorted(
        f"{e.track}/{e.partition}/{e.role}"
        for e in canonical.entries
        if e.status == "MISSING_REQUIRED" and e.dataset == "slam"
    )
    return SlamProfile(files=files, tracks=tracks, cross_track=cross, missing_required=missing)


# ---------------------------------------------------------------------------- STAPLE


@dataclass
class _GoldState:
    track: str
    partition: str
    ids: list[str] = field(default_factory=list)
    text_hash: dict[str, int] = field(default_factory=dict)
    alt_hashes: dict[str, set[str]] = field(default_factory=dict)  # only kept when requested


def _profile_staple_gold(
    path: Path, rel: str, sha: str | None, entry: CanonicalEntry, keep_alts: bool
) -> tuple[StapleFileProfile, _GoldState]:
    assert entry.track is not None and entry.partition is not None
    state = _GoldState(track=entry.track, partition=entry.partition)
    ids_seen: set[str] = set()
    repeated = 0
    n_alt = array("d")
    wsum = array("d")
    prompt_chars = array("d")
    wmin = float("inf")
    wmax = float("-inf")
    w_nonpos = 0
    dup_alt_prompts = 0
    sorted_desc_prompts = 0
    md5_match = 0
    total_alt = 0
    single = 0
    bands: Counter[str] = Counter()
    cur_id: str | None = None
    cur_alts: list[str] = []
    cur_weights: list[float] = []

    def close() -> None:
        nonlocal dup_alt_prompts, sorted_desc_prompts, total_alt, single
        if cur_id is None:
            return
        n = len(cur_weights)
        n_alt.append(float(n))
        wsum.append(sum(cur_weights))
        total_alt += n
        if n == 1:
            single += 1
        if n == 0:
            bands["0"] += 1
        else:
            band_index = bisect_right(_ALT_BANDS, n) - 1
            lower = _ALT_BANDS[band_index]
            upper = _ALT_BANDS[band_index + 1] - 1 if band_index + 1 < len(_ALT_BANDS) else None
            bands[f"{lower}-{upper}" if upper is not None else f"{lower}+"] += 1
        if len(set(cur_alts)) != len(cur_alts):
            dup_alt_prompts += 1
        if all(a >= b for a, b in zip(cur_weights, cur_weights[1:], strict=False)):
            sorted_desc_prompts += 1
        if keep_alts:
            state.alt_hashes[cur_id] = set(cur_alts)

    expect_header = True
    for line in _lines(path):
        if not line.strip():
            close()
            cur_id, cur_alts, cur_weights = None, [], []
            expect_header = True
            continue
        if expect_header:
            expect_header = False
            head, _, text = line.partition("|")
            cur_id, cur_alts, cur_weights = head, [], []
            if head in ids_seen:
                repeated += 1
            ids_seen.add(head)
            state.ids.append(head)
            state.text_hash[head] = hash(text)
            prompt_chars.append(float(len(text)))
            if (
                head.startswith("prompt_")
                and head[7:] == hashlib.md5(text.encode("utf-8")).hexdigest()
            ):
                md5_match += 1
            continue
        alt, _, weight_text = line.rpartition("|")
        try:
            weight = float(weight_text)
        except ValueError:
            continue
        cur_alts.append(alt)
        cur_weights.append(weight)
        wmin = min(wmin, weight)
        wmax = max(wmax, weight)
        if weight <= 0:
            w_nonpos += 1
    close()
    profile = StapleFileProfile(
        path=rel,
        sha256=sha,
        track=entry.track,
        partition=entry.partition,
        role=entry.role,
        release_dir=rel.split("/", 1)[0],
        prompts=len(state.ids),
        distinct_prompt_ids=len(ids_seen),
        prompt_ids_repeated_in_file=repeated,
        alternatives=total_alt,
        alternatives_per_prompt=dist_of(n_alt),
        alternatives_per_prompt_bands=dict(sorted(bands.items())),
        prompts_with_single_alternative=single,
        weight_min=None if wmin == float("inf") else wmin,
        weight_max=None if wmax == float("-inf") else wmax,
        weight_zero_or_negative=w_nonpos,
        weight_sum_per_prompt=dist_of(wsum),
        prompts_with_duplicate_alternative_text=dup_alt_prompts,
        prompts_with_weights_sorted_descending=sorted_desc_prompts,
        prompt_chars=dist_of(prompt_chars),
        prompt_id_equals_md5_of_text=md5_match,
    )
    return profile, state


def _read_prompt_pairs(path: Path) -> list[tuple[str, str]]:
    out: list[tuple[str, str]] = []
    for line in _lines(path):
        if line.strip():
            head, _, text = line.partition("|")
            out.append((head, text))
    return out


def _read_pred_pairs(path: Path) -> list[tuple[str, str, str]]:
    out: list[tuple[str, str, str]] = []
    block: list[str] = []
    for line in _lines(path):
        if line.strip():
            block.append(line)
            continue
        if block:
            head, _, text = block[0].partition("|")
            out.append((head, text, block[1] if len(block) > 1 else ""))
        block = []
    if block:
        head, _, text = block[0].partition("|")
        out.append((head, text, block[1] if len(block) > 1 else ""))
    return out


def profile_staple(
    root: Path, canonical: CanonicalSources, on_step: Callable[[str], None] | None
) -> StapleProfile:
    """Profile canonical STAPLE gold files and relate blind prompts / baseline predictions."""
    entries = {e.path: e for e in canonical.entries if e.path is not None}
    required_tracks = set(canonical.required.staple_tracks)
    usable = [
        e
        for e in canonical.entries
        if e.path is not None and e.dataset == "staple" and e.status in ("INGEST", "NOT_NEEDED")
    ]
    gold_entries = sorted(
        (e for e in usable if e.role == "staple_gold"),
        key=lambda e: (e.track or "", _PARTITION_INDEX.get(e.partition or "", 9)),
    )
    files: list[StapleFileProfile] = []
    gold: dict[tuple[str, str], _GoldState] = {}
    for entry in gold_entries:
        assert entry.path is not None and entry.track is not None and entry.partition is not None
        if on_step:
            on_step(f"profile staple {entry.path}")
        profile, state = _profile_staple_gold(
            root / entry.path,
            entry.path,
            _sha_of(entries, entry.path),
            entry,
            keep_alts=entry.track in required_tracks,
        )
        files.append(profile)
        gold[(entry.track, entry.partition)] = state

    overlap: list[StaplePairOverlap] = []
    tracks = sorted({t for t, _ in gold})
    for track in tracks:
        parts = [p for p in SLAM_PARTITION_ORDER if (track, p) in gold]
        for i, pa in enumerate(parts):
            for pb in parts[i + 1 :]:
                a, b = gold[(track, pa)], gold[(track, pb)]
                shared = set(a.ids) & set(b.ids)
                texts_a = set(a.text_hash.values())
                texts_b = set(b.text_hash.values())
                overlap.append(
                    StaplePairOverlap(
                        track=track,
                        pair=f"{pa}&{pb}",
                        prompt_ids_a=len(set(a.ids)),
                        prompt_ids_b=len(set(b.ids)),
                        prompt_ids_shared=len(shared),
                        prompt_texts_shared=len(texts_a & texts_b),
                    )
                )
    cross: list[StapleCrossTrack] = []
    for partition in SLAM_PARTITION_ORDER:
        present = [t for t in tracks if (t, partition) in gold]
        for i, ta in enumerate(present):
            for tb in present[i + 1 :]:
                a_ids = set(gold[(ta, partition)].ids)
                b_ids = set(gold[(tb, partition)].ids)
                cross.append(
                    StapleCrossTrack(
                        partition=partition,
                        pair=f"{ta}&{tb}",
                        prompt_ids_shared=len(a_ids & b_ids),
                        prompt_ids_a=len(a_ids),
                        prompt_ids_b=len(b_ids),
                    )
                )

    blind: list[BlindVsGold] = []
    for entry in sorted(
        (e for e in usable if e.role == "staple_prompts"), key=lambda e: e.path or ""
    ):
        assert entry.path is not None and entry.track is not None and entry.partition is not None
        ref = gold.get((entry.track, entry.partition))
        prompt_pairs = _read_prompt_pairs(root / entry.path)
        prompt_ids = [p for p, _ in prompt_pairs]
        in_gold = texts_eq = 0
        if ref is not None:
            in_gold = sum(1 for i in prompt_ids if i in ref.text_hash)
            texts_eq = sum(1 for i, t in prompt_pairs if ref.text_hash.get(i) == hash(t))
        blind.append(
            BlindVsGold(
                path=entry.path,
                track=entry.track,
                partition=entry.partition,
                prompts=len(prompt_ids),
                ids_in_gold=in_gold,
                texts_equal_to_gold=texts_eq,
                same_order_as_gold=ref is not None and prompt_ids == ref.ids,
                gold_prompts=len(ref.ids) if ref else 0,
            )
        )

    preds: list[PredVsGold] = []
    for entry in sorted(
        (e for e in canonical.entries if e.path is not None and e.role == "baseline_pred"),
        key=lambda e: e.path or "",
    ):
        assert entry.path is not None and entry.track is not None and entry.partition is not None
        ref = gold.get((entry.track, entry.partition))
        triples = _read_pred_pairs(root / entry.path)
        pred_ids = [t[0] for t in triples]
        exact: int | None = None
        fold: int | None = None
        if ref is not None and ref.alt_hashes:
            exact = sum(1 for i, _, p in triples if p in ref.alt_hashes.get(i, set()))
            fold = sum(
                1
                for i, _, p in triples
                if p.casefold() in {a.casefold() for a in ref.alt_hashes.get(i, set())}
            )
        preds.append(
            PredVsGold(
                path=entry.path,
                track=entry.track,
                partition=entry.partition,
                release_dir=entry.path.split("/", 1)[0],
                predictions=len(triples),
                ids_in_gold=sum(1 for i in pred_ids if ref is not None and i in ref.text_hash),
                same_order_as_gold=ref is not None and pred_ids == ref.ids,
                prediction_is_gold_alternative_exact=exact,
                prediction_is_gold_alternative_casefold=fold,
                gold_prompts=len(ref.ids) if ref else 0,
            )
        )
    return StapleProfile(
        files=files,
        partition_overlap=overlap,
        cross_track=cross,
        blind_vs_gold=blind,
        pred_vs_gold=preds,
    )


# ---------------------------------------------------------------------------- entry point


def build_profile(
    root: Path,
    canonical: CanonicalSources,
    *,
    config: ProjectConfig,
    on_step: Callable[[str], None] | None = None,
) -> SourceProfile:
    """Profile the canonical SLAM and STAPLE files (streamed; read-only)."""
    bounds = list(config.needs_empirical_validation.exercise_target.token_length_band_lower_bounds)
    return SourceProfile(
        schema_version=SCHEMA_VERSION,
        tool=PROFILE_TOOL,
        package_version=buildarticle.__version__,
        config_hash=config.config_hash(),
        source_tree_sha256=canonical.source_tree_sha256,
        length_band_lower_bounds=bounds,
        slam=profile_slam(root, canonical, bounds, on_step),
        staple=profile_staple(root, canonical, on_step),
    )
