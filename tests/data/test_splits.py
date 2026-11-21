"""Core split tests: determinism, disjointness, proportions, privacy, outcome independence."""

from __future__ import annotations

import dataclasses
import hashlib
import inspect
import json
import random
from collections import Counter
from fractions import Fraction

import pytest

from buildarticle.data.splits import (
    SPLIT_NAMES,
    IndexRow,
    SplitInputError,
    SplitParameters,
    StudentKey,
    assign_splits,
    group_key_of,
    keys_from_index,
    largest_remainder,
    strata_summary,
    student_ref_of,
)
from tests.data.test_splits_helpers import TRACKS, build, default_config, make_index, user_key

COUNTS = {"en_es": 259, "es_en": 264, "fr_en": 121}


def ref_of(student_id: str) -> str:
    """Independent re-derivation of the student reference (no shared helper)."""
    return hashlib.sha256(f"buildarticle.split.student.v1|{student_id}".encode()).hexdigest()[:32]


def params(seed: int | None = None) -> SplitParameters:
    return SplitParameters.from_config(default_config(), seed=seed)


def assignment_by_position(rows: list[IndexRow]) -> list[str]:
    """Split of every index row, in the order of ``rows``."""
    by_ref = assignment(rows)
    return [by_ref[student_ref_of(r.student_id)] for r in rows]


def assignment(rows: list[IndexRow], seed: int | None = None) -> dict[str, str]:
    return {r.student_ref: r.split for r in assign_splits(keys_from_index(rows), params(seed))}


# ------------------------------------------------------------------ parameters / config


def test_parameters_come_from_the_config() -> None:
    config = default_config()
    p = params()
    assert p.seed == config.locked.reproducibility.seed == 20261119
    assert p.tracks == tuple(config.locked.split.language_tracks) == TRACKS
    assert [p.fraction(n) for n in SPLIT_NAMES] == [
        Fraction(7, 10),
        Fraction(1, 5),
        Fraction(1, 10),
    ]


def test_fractions_must_sum_to_exactly_one() -> None:
    with pytest.raises(ValueError, match="sum to exactly 1"):
        SplitParameters(
            seed=1,
            fractions={"train": "0.7", "validation": "0.2", "test": "0.1000001"},
            tracks=("a",),
        )


# ----------------------------------------------------------------- largest remainder


@pytest.mark.parametrize("total", range(0, 60))
def test_largest_remainder_is_exact_and_close(total: int) -> None:
    fractions = {n: params().fraction(n) for n in SPLIT_NAMES}
    quotas = largest_remainder(total, fractions)
    assert sum(quotas.values()) == total
    for name in SPLIT_NAMES:
        ideal = total * fractions[name]
        assert abs(quotas[name] - ideal) < 1
        assert quotas[name] in (int(ideal), int(ideal) + 1)


def test_rounding_exactness_on_real_sized_strata() -> None:
    fractions = {n: params().fraction(n) for n in SPLIT_NAMES}
    for total in (2593, 2640, 1213, 4239, 6446):
        quotas = largest_remainder(total, fractions)
        assert sum(quotas.values()) == total


def test_tie_between_remainders_goes_to_train_first() -> None:
    fractions = {"train": Fraction(1, 2), "validation": Fraction(1, 4), "test": Fraction(1, 4)}
    assert largest_remainder(1, fractions) == {"train": 1, "validation": 0, "test": 0}
    even = {"train": Fraction(1, 3), "validation": Fraction(1, 3), "test": Fraction(1, 3)}
    assert largest_remainder(2, even) == {"train": 1, "validation": 1, "test": 0}


# -------------------------------------------------------------------- the assignment


def test_every_student_exactly_once_and_splits_disjoint() -> None:
    rows = make_index(COUNTS, shared={("es_en", "fr_en"): 2})
    result = assign_splits(keys_from_index(rows), params())
    assert len(result) == len(rows)
    assert len({r.student_ref for r in result}) == len(rows)
    groups: dict[str, set[str]] = {}
    for r in result:
        groups.setdefault(r.group_key, set()).add(r.split)
    assert all(len(s) == 1 for s in groups.values())
    sets = {n: {r.student_ref for r in result if r.split == n} for n in SPLIT_NAMES}
    assert not sets["train"] & sets["validation"]
    assert not sets["train"] & sets["test"]
    assert not sets["validation"] & sets["test"]


def test_proportions_per_track_without_spanning_groups_are_exact_quotas() -> None:
    rows = make_index(COUNTS)
    summary = strata_summary(assign_splits(keys_from_index(rows), params()), params())
    for track, n in COUNTS.items():
        stratum = summary[track]
        assert stratum.students == n
        assert stratum.follower_students == 0
        assert stratum.students_by_split == stratum.expected_quotas
        assert sum(stratum.students_by_split.values()) == n
    assert summary["en_es"].students_by_split == {"train": 181, "validation": 52, "test": 26}


def test_group_spanning_tracks_lands_in_one_split_and_is_allocated_in_primary() -> None:
    rows = make_index(COUNTS, shared={("es_en", "fr_en"): 7})
    result = assign_splits(keys_from_index(rows), params())
    by_group: dict[str, list[tuple[str, str]]] = {}
    for r in result:
        by_group.setdefault(r.group_key, []).append((r.track, r.split))
    spanning = [v for v in by_group.values() if len(v) > 1]
    assert len(spanning) == 7
    for items in spanning:
        assert {t for t, _ in items} == {"es_en", "fr_en"}
        assert len({s for _, s in items}) == 1
    summary = strata_summary(result, params())
    # primary stratum of the shared groups is es_en (first track in configuration order)
    assert summary["es_en"].primary_groups == COUNTS["es_en"] + 7
    assert summary["fr_en"].primary_groups == COUNTS["fr_en"]
    assert summary["fr_en"].follower_students == 7
    assert summary["fr_en"].proportion_tolerance == 8
    assert summary["es_en"].students_by_split == summary["es_en"].expected_quotas
    fr = summary["fr_en"]
    for name in SPLIT_NAMES:
        ideal = fr.students * float(params().fraction(name))
        assert abs(fr.students_by_split[name] - ideal) <= fr.proportion_tolerance


def test_primary_stratum_follows_configuration_order_not_input_order() -> None:
    rows = make_index({}, shared={("fr_en", "en_es"): 3})  # listed as (fr_en, en_es)
    summary = strata_summary(assign_splits(keys_from_index(rows), params()), params())
    assert summary["en_es"].primary_groups == 3
    assert summary["fr_en"].primary_groups == 0


def test_tiny_and_empty_strata() -> None:
    rows = make_index({"en_es": 1, "es_en": 2, "fr_en": 0})
    result = assign_splits(keys_from_index(rows), params())
    assert len(result) == 3
    summary = strata_summary(result, params())
    assert summary["fr_en"].students == 0
    assert sum(summary["en_es"].students_by_split.values()) == 1
    assert summary["en_es"].students_by_split["train"] == 1  # 0.7 is the largest remainder
    assert sum(summary["es_en"].students_by_split.values()) == 2


def test_empty_input_gives_empty_split() -> None:
    assert assign_splits([], params()) == ()


# ------------------------------------------------------- determinism and sensitivity


def test_deterministic_across_runs_and_bytes() -> None:
    rows = make_index(COUNTS, shared={("es_en", "fr_en"): 2})
    first, second = build(rows), build(rows)
    assert first.csv_bytes == second.csv_bytes
    assert first.manifest_bytes == second.manifest_bytes


def test_pinned_golden_digest_guards_against_silent_algorithm_changes() -> None:
    # If this fails the algorithm, the salts or the key derivation changed: that is a NEW split
    # version (ADR-0014), never a silent edit.
    rows = make_index({"en_es": 30, "es_en": 30, "fr_en": 30})
    built = build(rows)
    assert built.manifest.assignment_table_sha256 == (
        "87eb6368786a1ff738eb09c61ebe0d7576e3112e8daa6d9e16ac7cd19adfd92c"
    )


def test_matches_an_independent_integer_reference_implementation() -> None:
    """Re-derive the split with plain integer arithmetic and hashlib, no shared helpers."""
    rows = make_index({"en_es": 37, "es_en": 41, "fr_en": 13})
    expected: dict[str, str] = {}
    for track in TRACKS:
        members = [r for r in rows if r.track == track]
        groups = sorted(
            {group_key_of(r.user_key) for r in members},
            key=lambda g: (
                hashlib.sha256(f"20261119|buildarticle.split.v1|{g}".encode()).hexdigest(),
                g,
            ),
        )
        m = len(groups)
        base = [7 * m // 10, 2 * m // 10, 1 * m // 10]
        rest = [7 * m % 10, 2 * m % 10, 1 * m % 10]
        for i in sorted(range(3), key=lambda k: (-rest[k], k))[: m - sum(base)]:
            base[i] += 1
        labels = ["train"] * base[0] + ["validation"] * base[1] + ["test"] * base[2]
        by_group = dict(zip(groups, labels, strict=True))
        for r in members:
            expected[ref_of(r.student_id)] = by_group[group_key_of(r.user_key)]
    assert assignment(rows) == expected


def test_input_order_does_not_matter() -> None:
    rows = make_index(COUNTS, shared={("es_en", "fr_en"): 2})
    reference = build(rows)
    for seed in range(5):
        shuffled = list(rows)
        random.Random(seed).shuffle(shuffled)
        again = build(shuffled)
        assert again.csv_bytes == reference.csv_bytes
        assert again.manifest.assignment_table_sha256 == reference.manifest.assignment_table_sha256


def test_different_seed_changes_the_assignment() -> None:
    rows = make_index(COUNTS)
    a = assignment(rows)
    b = assignment(rows, seed=params().seed + 1)
    assert a != b
    moved = sum(1 for k in a if a[k] != b[k])
    assert moved > len(rows) * 0.2  # a different draw, not a perturbation
    for name in SPLIT_NAMES:
        assert Counter(a.values())[name] == Counter(b.values())[name]


def test_adding_one_student_moves_few_existing_groups() -> None:
    rows = make_index(COUNTS)
    before = assignment(rows)
    extra = make_index({"en_es": COUNTS["en_es"] + 1})
    after = assignment(rows + [r for r in extra if student_ref_of(r.student_id) not in before])
    moved = sum(1 for k, v in before.items() if after[k] != v)
    assert moved <= 4  # measured property on this fixture, not a theorem (docs/splits.md)


def test_split_does_not_depend_on_student_id_text_only_on_group_key() -> None:
    rows = make_index({"en_es": 40})
    renamed = [r.model_copy(update={"student_id": "x" + r.student_id}) for r in rows]
    keyed = {
        (k.track, k.group_key): s
        for k, s in zip(keys_from_index(rows), assignment_by_position(rows), strict=True)
    }
    renamed_keyed = {
        (k.track, k.group_key): s
        for k, s in zip(keys_from_index(renamed), assignment_by_position(renamed), strict=True)
    }
    assert keyed == renamed_keyed
    assert set(assignment(rows)) != set(assignment(renamed))  # the refs differ, the splits do not


# --------------------------------------------------------- no outcome dependence


def test_assignment_signature_accepts_only_ids_and_strata() -> None:
    assert list(inspect.signature(assign_splits).parameters) == ["keys", "params"]
    assert [f.name for f in dataclasses.fields(StudentKey)] == ["student_ref", "track", "group_key"]
    assert set(SplitParameters.model_fields) == {"seed", "fractions", "tracks"}


def test_permuting_outcome_like_fields_changes_nothing() -> None:
    rows = make_index(COUNTS, shared={("es_en", "fr_en"): 2})
    rng = random.Random(7)
    scrambled: list[IndexRow] = []
    for row in rows:
        scrambled.append(
            row.model_copy(
                update={
                    "n_exercises": {"train": rng.randint(1, 5000), "dev": rng.randint(0, 99)},
                    "first_days": rng.random() * 30,
                    "last_days": rng.random() * 30,
                    "history_complete": rng.random() < 0.5,
                    "partitions_present": ("test",) if rng.random() < 0.5 else ("train", "dev"),
                }
            )
        )
    assert assignment(rows) == assignment(scrambled)
    assert [k for k in keys_from_index(rows)] == [k for k in keys_from_index(scrambled)]


# ---------------------------------------------------------------- input validation


def test_rejects_duplicates_unknown_tracks_and_repeated_user_in_track() -> None:
    base = make_index({"en_es": 3})
    with pytest.raises(SplitInputError, match="duplicate student_ref"):
        assign_splits(keys_from_index(base + base[:1]), params())
    bad_track = [base[0].model_copy(update={"track": "xx_yy"})]
    with pytest.raises(SplitInputError, match="unknown track"):
        assign_splits(keys_from_index(bad_track), params())
    twin = base[0].model_copy(update={"student_id": "other-id"})
    with pytest.raises(SplitInputError, match="share"):
        assign_splits(keys_from_index([*base, twin]), params())


def test_group_key_is_a_rehash_and_requires_a_sha256_user_key() -> None:
    key = user_key("someone")
    group = group_key_of(key)
    assert len(group) == 32 and group != key[:32]
    assert group_key_of(key) == group
    with pytest.raises(SplitInputError):
        group_key_of("not-a-digest")


# -------------------------------------------------------------------------- privacy


def test_manifest_and_csv_contain_no_user_key_or_raw_id() -> None:
    rows = make_index(COUNTS, shared={("es_en", "fr_en"): 2})
    built = build(rows)
    text = built.manifest_bytes.decode() + built.csv_bytes.decode()
    for row in rows:
        assert row.user_key not in text
        assert row.user_key[:32] not in text
        assert row.student_id not in text  # the id is a reversible re-encoding of the raw id
        assert ref_of(row.student_id) in text
    assert "synthetic-raw-user" not in text
    manifest = json.loads(built.manifest_bytes)
    assert "user_key" not in manifest and "user_key" not in manifest["counts"]
    assert built.csv_bytes.decode().splitlines()[0] == (
        "student_ref,track,group_key,split,history_complete,n_exercises"
    )


def test_shared_user_has_the_same_group_key_in_both_tracks() -> None:
    rows = make_index({}, shared={("es_en", "fr_en"): 1})
    keys = keys_from_index(rows)
    assert len(keys) == 2
    assert keys[0].group_key == keys[1].group_key
    assert keys[0].track != keys[1].track
