"""Streaming profile of synthetic SLAM/STAPLE files (repeats, chronology, alignment)."""

from __future__ import annotations

from pathlib import Path

from buildarticle.data import inventory as inv
from buildarticle.data import sources
from tests.data.synthetic_sources import (
    key_for,
    slam_exercise,
    staple_gold,
    write_tree,
)

BOUNDS = [1, 4, 8]


def _profile(root: Path, tracks: list[str]) -> sources.SlamProfile:
    model = inv.build_inventory(root, config_hash="0" * 64)
    canonical = inv.build_canonical_sources(model, slam_tracks=tracks, staple_tracks=[])
    return sources.profile_slam(root, canonical, BOUNDS, None)


def test_legitimate_repeat_is_counted_not_flagged_as_duplicate(tmp_path: Path) -> None:
    # same user, same sentence, different days: a legitimate repeated interaction
    train = "".join(
        [
            slam_exercise("sess0001", 1, "u1", "1.000", ["hello", "world"], labels=["0", "1"]),
            slam_exercise("sess0002", 1, "u1", "2.000", ["hello", "world"], labels=["0", "0"]),
        ]
    )
    root = write_tree(tmp_path / "src", {"en_es.slam.20190204.train": train.encode()})
    model = inv.build_inventory(root, config_hash="0" * 64)
    assert model.duplicate_groups == []
    profile = _profile(root, ["en_es"])
    (train_profile,) = profile.files
    assert train_profile.repeats.repeats_different_days == 1
    assert train_profile.repeats.repeats_same_days == 0
    assert train_profile.repeats.identical_record_signature_repeats == 0
    assert train_profile.exercises == 2
    assert train_profile.users == 1
    assert train_profile.sequences.distinct_token_sequences == 1
    assert train_profile.exercises_y1 == 1  # Y_exercise = max(labels): only the first has a 1


def test_same_day_other_format_is_not_a_signature_duplicate_but_identical_record_is(
    tmp_path: Path,
) -> None:
    words = ["a", "b"]
    train = "".join(
        [
            slam_exercise("sess0001", 1, "u1", "3.000", words, labels=["0", "0"], fmt="listen"),
            slam_exercise(
                "sess0001", 2, "u1", "3.000", words, labels=["0", "0"], fmt="reverse_tap"
            ),
            slam_exercise(
                "sess0001", 3, "u1", "3.000", words, labels=["0", "0"], fmt="reverse_tap"
            ),
        ]
    )
    root = write_tree(tmp_path / "src", {"en_es.slam.20190204.train": train.encode()})
    (profile,) = _profile(root, ["en_es"]).files
    assert profile.repeats.repeats_same_days == 2
    assert profile.repeats.identical_record_signature_repeats == 1  # only the last pair
    assert profile.repeats.identical_record_signature_and_label_repeats == 1


def test_temporal_partitions_and_key_alignment(tmp_path: Path) -> None:
    train = slam_exercise("tr000001", 1, "u1", "0.100", ["a"], labels=["0"]) + slam_exercise(
        "tr000002", 1, "u2", "0.200", ["b", "c"], labels=["1", "0"]
    )
    dev = slam_exercise("dv000001", 1, "u1", "5.000", ["a"])
    test = slam_exercise("te000001", 1, "u1", "9.000", ["a"]) + slam_exercise(
        "te000002", 1, "u3", "9.500", ["z"]
    )
    root = write_tree(
        tmp_path / "src",
        {
            "en_es.slam.20190204.train": train.encode(),
            "en_es.slam.20190204.dev": dev.encode(),
            "en_es.slam.20190204.dev.key": key_for("dv000001", 1, ["1"]).encode(),
            "en_es.slam.20190204.test": test.encode(),
            "en_es.slam.20190204.test.key": (
                key_for("te000001", 1, ["0"]) + key_for("te000002", 1, ["0"])
            ).encode(),
        },
    )
    profile = _profile(root, ["en_es"])
    by_partition = {f.partition: f for f in profile.files}
    key = by_partition["dev"].key_alignment
    assert key is not None
    assert (key.matched_ids, key.id_mismatches, key.tokens_without_key_line) == (1, 0, 0)
    assert by_partition["dev"].tokens_label_1 == 1  # labels come from the key file
    (relations,) = profile.tracks
    pairs = {p.pair: p for p in relations.pairs}
    assert pairs["train&dev"].users_shared == 1
    assert pairs["train&dev"].users_with_all_a_days_before_all_b_days == 1
    assert pairs["train&test"].users_only_b == 1  # u3 appears only in test
    assert relations.users_in_dev_or_test_but_not_train == 1
    assert relations.eval_exercises_by_users_without_train == 1
    assert pairs["train&dev"].exercise_ids_shared == 0
    # the same sentence by the same user in a later partition is a legitimate cross-partition hit
    assert by_partition["dev"].repeats.cross_partition_hits_different_days == 1


def test_key_misalignment_is_counted(tmp_path: Path) -> None:
    dev = slam_exercise("dv000001", 1, "u1", "5.000", ["a", "b"])
    wrong_key = key_for("dv000009", 1, ["0", "1"]).encode()  # ids do not match the data file
    root = write_tree(
        tmp_path / "src",
        {
            "en_es.slam.20190204.dev": dev.encode(),
            "en_es.slam.20190204.dev.key": wrong_key,
        },
    )
    (profile,) = _profile(root, ["en_es"]).files
    key = profile.key_alignment
    assert key is not None
    assert key.id_mismatches == 2


def test_chronology_violation_and_ties_are_counted(tmp_path: Path) -> None:
    train = "".join(
        [
            slam_exercise("sess0001", 1, "u1", "5.000", ["a"], labels=["0"]),
            slam_exercise("sess0001", 2, "u1", "5.000", ["b"], labels=["0"]),
            slam_exercise("sess0002", 1, "u1", "4.000", ["c"], labels=["0"]),  # goes back in time
        ]
    )
    root = write_tree(tmp_path / "src", {"en_es.slam.20190204.train": train.encode()})
    (profile,) = _profile(root, ["en_es"]).files
    assert profile.ordering.days_decreases == 1
    assert profile.ordering.users_with_days_decrease == 1
    assert profile.ordering.exercises_with_same_days_as_previous_of_same_user == 1
    assert profile.ordering.same_days_ties_across_different_session_ids == 0
    assert profile.id_structure.session_span_days.max == 0.0


def test_time_null_negative_and_length_bands(tmp_path: Path) -> None:
    train = "".join(
        [
            slam_exercise("sess0001", 1, "u1", "1.000", ["a"], labels=["1"], time="null"),
            slam_exercise("sess0002", 1, "u1", "2.000", list("abcd"), labels=["0"] * 4, time="-3"),
            slam_exercise("sess0003", 1, "u1", "3.000", list("abcdefgh"), labels=["1"] * 8),
        ]
    )
    root = write_tree(tmp_path / "src", {"en_es.slam.20190204.train": train.encode()})
    (profile,) = _profile(root, ["en_es"]).files
    assert profile.time_null == 1
    assert profile.time_negative == 1
    bands = {b.band: (b.exercises, b.error_exercises) for b in profile.length_bands}
    assert bands == {"1-3": (1, 1), "4-7": (1, 0), "8+": (1, 1)}


def test_staple_profile_prompts_alternatives_and_blind_relation(tmp_path: Path) -> None:
    import hashlib

    texts = {
        f"prompt_{hashlib.md5(t.encode()).hexdigest()}": t for t in ("hello there", "good night")
    }
    ids = list(texts)
    gold = staple_gold(
        {ids[0]: [("ola", 0.75), ("oi", 0.25)], ids[1]: [("boa noite", 1.0)]}, texts
    ).encode()
    prompts = "".join(f"{i}|{texts[i]}\n" for i in ids).encode()
    root = write_tree(
        tmp_path / "src",
        {
            "rel/en_pt/dev.en_pt.2020-02-20.gold.txt": gold,
            "blind/en_pt/dev.en_pt.2020-02-20.prompts.txt": prompts,
        },
    )
    model = inv.build_inventory(root, config_hash="0" * 64)
    canonical = inv.build_canonical_sources(model, slam_tracks=[], staple_tracks=["en_pt"])
    profile = sources.profile_staple(root, canonical, None)
    (gold_profile,) = profile.files
    assert gold_profile.prompts == 2
    assert gold_profile.alternatives == 3
    assert gold_profile.prompt_id_equals_md5_of_text == 2
    assert gold_profile.prompts_with_weights_sorted_descending == 2
    (blind,) = profile.blind_vs_gold
    assert (blind.prompts, blind.ids_in_gold, blind.texts_equal_to_gold) == (2, 2, 2)
    assert blind.same_order_as_gold
