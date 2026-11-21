"""Bias audit arithmetic, the mechanical-artifact diagnostic, and report rendering."""

from __future__ import annotations

import json
import math
import random
import re
from pathlib import Path
from typing import Any

import pytest

from buildarticle.data.slam import fileio
from buildarticle.data.slam.bias import (
    band_table,
    expected_multi_given_any,
    expected_y,
    reference_partition,
    render_bias_report,
    token_rate,
)
from buildarticle.data.slam.pipeline import ParseOptions, run_parse
from buildarticle.data.slam.report import (
    load_stats,
    render_processing_report,
    summarise_students,
)
from buildarticle.data.slam.stats import (
    PartitionStats,
    band_index,
    band_labels,
    describe,
    wilson_interval,
)
from tests.data.slam.synthetic import basic_source

BOUNDS = (1, 4, 8)


def test_wilson_interval_known_values() -> None:
    lo, hi = wilson_interval(5, 10)
    assert lo == pytest.approx(0.2366, abs=1e-3) and hi == pytest.approx(0.7634, abs=1e-3)
    lo0, hi0 = wilson_interval(0, 10)
    assert lo0 == 0.0 and hi0 == pytest.approx(0.2775, abs=1e-3)
    lo1, hi1 = wilson_interval(10, 10)
    assert hi1 == pytest.approx(1.0) and lo1 == pytest.approx(0.7225, abs=1e-3)
    assert all(math.isnan(x) for x in wilson_interval(0, 0))
    lo2, hi2 = wilson_interval(2780, 10000)
    assert lo2 < 0.278 < hi2 and hi2 - lo2 < 0.02


def test_bands_come_from_config_bounds() -> None:
    assert band_labels(BOUNDS) == ["1-3", "4-7", "8+"]
    assert [band_index(n, BOUNDS) for n in (0, 1, 3, 4, 7, 8, 14)] == [None, 0, 0, 1, 1, 2, 2]


def test_expected_y_under_constant_independent_token_rate() -> None:
    assert expected_y(1, 0.2) == pytest.approx(0.2)
    assert expected_y(3, 0.1) == pytest.approx(1 - 0.9**3)
    assert expected_y(5, 0.0) == 0.0
    assert expected_multi_given_any(1, 0.3) == pytest.approx(0.0, abs=1e-12)
    # P(k>=2 | k>=1) for n=2, p=0.5: P(2)=0.25, P(>=1)=0.75
    assert expected_multi_given_any(2, 0.5) == pytest.approx(1 / 3)
    assert expected_multi_given_any(3, 0.0) is None


def synth(n_exercises: int, p: float, *, clustered: bool = False, seed: int = 7) -> dict[str, Any]:
    """A partition's stats from simulated exercises of 1..8 tokens."""
    rng = random.Random(seed)
    stats = PartitionStats("train")
    for i in range(n_exercises):
        n = rng.randint(1, 8)
        if clustered:  # all tokens err together with probability p: errors are not independent
            labels = ("1" if rng.random() < p else "0") * n
        else:
            labels = "".join("1" if rng.random() < p else "0" for _ in range(n))
        stats.add(
            user_index=i % 50,
            fmt="listen",
            n_tokens=n,
            labels=labels,
            y=1 if "1" in labels else 0,
            flags=[],
            days=1.0,
            time=5,
            client="web",
            session_type="lesson",
            has_prompt=False,
        )
    return stats.to_json()


def test_independent_errors_reproduce_the_mechanical_expectation() -> None:
    ps = synth(120_000, 0.12)
    p = token_rate(ps)
    assert p is not None and p == pytest.approx(0.12, abs=0.004)
    for row in band_table(ps, BOUNDS, p):
        observed, expected, diff = row[4], row[5], row[6]
        assert abs(diff) < 0.012, (row[0], observed, expected)  # a pure artifact of max-aggregation


def test_clustered_errors_fall_below_the_independent_expectation() -> None:
    ps = synth(60_000, 0.12, clustered=True)
    p = token_rate(ps)
    assert p is not None
    rows = band_table(ps, BOUNDS, p)
    assert rows[1][6] < -0.03  # the 4-7 band: observed Y far below 1-(1-p)^n
    # in an independent world a 2+ error share would be ~0.2; clustered it is 1.0
    k_hist = ps["k_hist"]["4"]
    assert k_hist.get("1", 0) == 0 and k_hist.get("4", 0) > 0


def stats_for(track: str, partitions: tuple[str, ...], complete: bool) -> dict[str, Any]:
    parts = {p: synth(4000, 0.1 + 0.02 * i, seed=i) for i, p in enumerate(partitions)}
    labels = band_labels(BOUNDS)
    item_level = {
        p: {
            label: {
                "items_with_min_support": 3,
                "mean_item_rate": 0.3,
                "median_item_rate": 0.28,
                "labelled_exercises_in_these_items": 100,
                "labelled_exercises_all_items": 200,
                "y1_all_items": 50,
            }
            for label in labels
        }
        for p in partitions
    }
    return {
        "track": track,
        "history_complete": complete,
        "partitions": parts,
        "item_level": item_level,
        "item_level_min_exercises": 10,
    }


def test_bias_report_marks_incomplete_tracks_fits_on_train_only_and_is_deterministic() -> None:
    all_stats = {
        "en_es": stats_for("en_es", ("train", "dev", "test"), True),
        "es_en": stats_for("es_en", ("dev", "test"), False),
    }
    text = render_bias_report(all_stats, BOUNDS)
    assert text == render_bias_report(all_stats, BOUNDS)
    assert "Incomplete track(s): es_en" in text
    assert "no train file: fitted on dev" in text
    assert "fitted on `train` tokens" in text
    assert re.search(r"(?m)^### es_en: p = .* fitted on `dev`", text)
    assert not re.search(r"\d{4}-\d{2}-\d{2}T", text)  # no timestamp
    assert "not changed" in text and "max(token_error_labels)" in text
    section = text.split("## 5. Sensitivity")[1].split("## 6.")[0]
    assert "TRAIN partition only" in section
    assert "### en_es / train" in section and "### es_en / dev (dev: no train file)" in section
    assert "/ test" not in section  # alternatives never touch the official test partition
    assert "/ dev" not in section.replace("es_en / dev", "")  # nor dev of a complete track


def test_reference_partition_is_train_or_the_earliest_present() -> None:
    assert reference_partition({"partitions": {"train": {}, "dev": {}}}) == "train"
    assert reference_partition({"partitions": {"test": {}, "dev": {}}}) == "dev"


def test_describe_summary_and_empty_input() -> None:
    assert describe([]) == {"n": 0}
    d = describe([1.0, 2.0, 3.0, 4.0, 5.0], extra=True)
    assert (d["min"], d["p50"], d["max"], d["mean"]) == (1.0, 3.0, 5.0, 3.0)
    assert "p995" in d and "p999" in d


def test_processing_report_on_a_synthetic_run(tmp_path: Path) -> None:
    src = basic_source(tmp_path / "w")
    out = tmp_path / "o"
    assert run_parse(ParseOptions(src.source, out, src.manifests, ("en_es", "es_en"))) == 0
    manifest = json.loads((out / "manifest.json").read_bytes())
    stats = load_stats(out, ("en_es", "es_en"))
    summary = summarise_students(out / "students.jsonl.gz")
    assert summary["users_in_several_tracks"] == 1
    assert summary["track_pairs"] == {"en_es&es_en": 1}
    text = render_processing_report(stats, manifest, summary)
    assert text == render_processing_report(stats, manifest, summary)
    assert "INCOMPLETE track(s): es_en" in text
    assert "**absent**" in text  # the missing es_en train file is shown, not hidden
    assert "| en_es | train | 5 | 11 | 2 | 2 | inline |" in text
    assert not re.search(r"\d{4}-\d{2}-\d{2}T|runtime|peak", text)
    for raw in ("uA+/1", "uC"):  # raw user ids never appear in a tracked report
        assert raw not in text
    assert "ADR-0010" in text and "ADR-0011" in text


def test_reports_regenerate_from_stats_only(tmp_path: Path) -> None:
    src = basic_source(tmp_path / "w")
    out = tmp_path / "o"
    run_parse(ParseOptions(src.source, out, src.manifests, ("en_es", "es_en")))
    (src.source / "en_es.slam.20190204.train").unlink()  # the source is not needed again
    stats = load_stats(out, ("en_es", "es_en"))
    first = render_bias_report(stats, BOUNDS)
    assert first == render_bias_report(load_stats(out, ("en_es", "es_en")), BOUNDS)
    assert fileio.file_sha256(out / "stats" / "en_es.json")
