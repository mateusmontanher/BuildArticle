"""Tests of the C0.6.4 / G0 SLAM census on a tiny synthetic SLAM fixture (no real data)."""

from __future__ import annotations

import csv
import io
import json
from pathlib import Path

import pytest

from buildarticle.data.c064 import analysis as an
from buildarticle.data.c064 import bank
from buildarticle.data.c064 import slam_census as sc
from buildarticle.data.slam.ids import student_id
from buildarticle.data.splits import student_ref_of

TRAIN = """\
# prompt:Hola
# user:AAAAAAAA  countries:CO  days:0.100  client:web  session:lesson  format:reverse_translate  time:5
S00000010101  Hello  INTJ  x  ROOT  0  0

# user:AAAAAAAA  countries:CO  days:0.200  client:web  session:lesson  format:listen  time:5
S00000020101  Good  ADJ  x  amod  2  0
S00000020102  night  NOUN  x  ROOT  0  1

# prompt:Buenas noches
# user:AAAAAAAA  countries:CO  days:0.300  client:web  session:lesson  format:reverse_tap  time:5
S00000030101  Good  ADJ  x  amod  2  0
S00000030102  night  NOUN  x  ROOT  0  0
S00000030103  to  ADP  x  case  2  0

# prompt:Hola
# user:AAAAAAAA  countries:CO  days:0.400  client:web  session:lesson  format:reverse_translate  time:5
S00000040101  Hi  INTJ  x  ROOT  0  0

# prompt:Hola
# user:AAAAAAAA  countries:CO  days:0.100  client:web  session:lesson  format:reverse_translate  time:5
S00000010101  Hello  INTJ  x  ROOT  0  0

# prompt:Adios
# user:AAAAAAAA  countries:CO  days:0.050  client:web  session:lesson  format:reverse_translate  time:5
S00000050101  Bye  INTJ  x  ROOT  0  0

# user:AAAAAAAA  countries:CO  days:0.600  client:web  session:lesson  format:reverse_translate  time:5
S00000060101  Why  ADV  x  ROOT  0  0
"""
DEV = """\
# prompt:Hola
# user:BBBBBBBB  countries:MX  days:1.000  client:ios  session:practice  format:reverse_translate  time:3
D00000010101  Hello  INTJ  x  ROOT  0
"""
DEV_KEY = "D00000010101 1\n"


def _split_map() -> dict[tuple[str, str], tuple[str, str, bool]]:
    out: dict[tuple[str, str], tuple[str, str, bool]] = {}
    for user, split, group in (("AAAAAAAA", "train", "g1"), ("BBBBBBBB", "test", "g2")):
        ref = student_ref_of(student_id("en_es", user))
        out[(ref, "en_es")] = (split, group, True)
    return out


@pytest.fixture()
def census(tmp_path: Path) -> sc.Census:
    (tmp_path / "en_es.slam.20190204.train").write_text(TRAIN, encoding="utf-8")
    (tmp_path / "en_es.slam.20190204.dev").write_text(DEV, encoding="utf-8")
    (tmp_path / "en_es.slam.20190204.dev.key").write_text(DEV_KEY, encoding="utf-8")
    return sc.run_census(tmp_path, _split_map())


VERIFIED = {("en_es", "reverse_translate"): True, ("en_es", "reverse_tap"): True,
            ("en_es", "listen"): True}


def _evs(c: sc.Census, verified: dict[tuple[str, str], bool] | None = None) -> list[an.Ev]:
    return an.evaluate(c, sc.derive(c), VERIFIED if verified is None else verified)


def test_direct_versus_reverse_direction() -> None:
    assert sc.direction_of("en_es", "reverse_translate") == ("es", "en")  # prompt es -> response en
    assert sc.direction_of("es_en", "reverse_tap") == ("en", "es")
    assert sc.direction_of("fr_en", "reverse_translate") == ("en", "fr")
    assert sc.direction_of("en_es", "listen") == ("audio_en", "en")
    assert sc.direction_id("en", "es") != sc.direction_id("es", "en")


def test_unknown_direction_is_not_eligible(census: sc.Census) -> None:
    evs = _evs(census, {})  # no stratum verified
    assert not any(v.eligible for v in evs)
    assert all("unknown_direction" in v.reasons for v in evs)


def test_stratum_verification_threshold() -> None:
    row = {"track": "en_es", "format": "reverse_translate", "expected_prompt_language": "es",
           "expected_response_language": "en", "events_with_prompt_text": 100,
           "prompt_en": 1, "prompt_es": 99, "prompt_fr": 0,
           "response_en": 99, "response_es": 1, "response_fr": 0}
    assert an.stratum_verification([row])[("en_es", "reverse_translate")] is True
    row2 = {**row, "prompt_es": 50, "prompt_en": 50}
    assert an.stratum_verification([row2])[("en_es", "reverse_translate")] is False


def test_missing_original_prompt_blocks_eligibility(census: sc.Census) -> None:
    evs = _evs(census)
    missing = [v for v in evs if v.e.native_id == "S000000601"][0]
    assert missing.provenance == "missing" and not missing.eligible
    assert "missing_prompt" in missing.reasons


def test_provenance_states_never_claim_generated(census: sc.Census) -> None:
    states = {v.provenance for v in _evs(census)}
    assert states <= {"observed_original", "missing"}
    assert set(an.PROVENANCE_STATES) >= states


def test_duplicate_raw_records_counted_once(census: sc.Census) -> None:
    evs = [v for v in _evs(census) if v.e.track == "en_es"]
    dup = [v for v in evs if v.e.native_id == "S000000101"]
    assert len(dup) == 2 and sum(v.e.duplicate_event for v in dup) == 1
    acc = an.Acc()
    for v in evs:
        acc.add(v, 1)
    assert acc.raw == len(evs) and acc.unique == len(evs) - 1


def test_a_clean_reverse_event_is_eligible(census: sc.Census) -> None:
    first = [v for v in _evs(census) if v.e.native_id == "S000000101"][0]
    assert first.eligible and first.provenance == "observed_original"
    assert first.e.outcome_policy == "wellformed_checked" and first.canonical_status == "classifiable"


def test_multiple_tokens_belong_to_one_exercise(census: sc.Census) -> None:
    block = [v for v in _evs(census) if v.e.native_id == "S000000301"]
    assert len(block) == 1 and block[0].e.n_tokens == 3


def test_multiple_exercises_share_one_prompt(census: sc.Census) -> None:
    evs = [v for v in _evs(census) if v.e.prompt_idx >= 0 and census.prompts[v.e.prompt_idx] == "Hola"]
    keys = {v.pkey for v in evs}
    items = {v.e.item_idx for v in evs}
    assert len(keys) == 1 and len(items) >= 2  # 'Hello' and 'Hi' share the prompt key


def test_overlapping_exclusion_reasons_and_listening(census: sc.Census) -> None:
    listen = [v for v in _evs(census) if v.e.fmt == "listen"][0]
    assert {"missing_prompt", "unsupported_modality"} <= set(listen.reasons)
    assert not listen.eligible and listen.stage == 2  # fails the authentic-prompt gate


def test_invalid_chronology(census: sc.Census) -> None:
    decreasing = [v for v in _evs(census) if v.e.native_id == "S000000501"][0]
    assert not decreasing.e.chronology_ok and not decreasing.eligible
    assert "missing_chronology" in decreasing.reasons


def test_student_split_separation(census: sc.Census) -> None:
    evs = _evs(census)
    splits = {(v.e.user, v.split) for v in evs}
    assert {s for _, s in splits} == {"train", "test"}
    assert len({u for u, _ in splits}) == len(splits)  # each student in exactly one split
    dev = [v for v in evs if v.e.official_partition == "dev"][0]
    assert dev.split == "test" and dev.e.outcome_policy == "structural_only"
    assert dev.e.outcome_ok  # present label, value not inspected


def test_outcome_values_are_never_stored(census: sc.Census) -> None:
    ev = census.events["en_es"][0]
    assert not any(k in type(ev).__slots__ for k in ("label", "labels", "y", "y_exercise"))


def test_exact_versus_partial_direction_compatibility() -> None:
    summary = {
        "en_pt": {"source_language": "en", "target_language": "pt", "canonical_exercises": "10",
                  "exercises_with_designated_reference": "10", "accepted_translation_count": "99"},
        "en_hu": {"source_language": "en", "target_language": "hu", "canonical_exercises": "5",
                  "exercises_with_designated_reference": "5", "accepted_translation_count": "9"},
        "en_ja": {"source_language": "en", "target_language": "ja", "canonical_exercises": "5",
                  "exercises_with_designated_reference": "5", "accepted_translation_count": "9"},
        "en_ko": {"source_language": "en", "target_language": "ko", "canonical_exercises": "5",
                  "exercises_with_designated_reference": "5", "accepted_translation_count": "9"},
        "en_vi": {"source_language": "en", "target_language": "vi", "canonical_exercises": "5",
                  "exercises_with_designated_reference": "5", "accepted_translation_count": "9"},
    }
    dirs = [
        {"direction_id": "en>es", "track": "es_en", "actual_prompt_language": "en",
         "actual_response_language": "es"},
        {"direction_id": "en>pt", "track": "x", "actual_prompt_language": "en",
         "actual_response_language": "pt"},
    ]
    rows = bank.compatibility_rows(summary, dirs, {})
    partial = [r for r in rows if r["slam_direction"] == "en>es" and r["staple_pair"] == "en_pt"][0]
    assert partial["same_prompt_language"] == "true" and partial["exact_direction_match"] == "false"
    assert partial["compatible_exercise_count"] == 0
    exact = [r for r in rows if r["slam_direction"] == "en>pt" and r["staple_pair"] == "en_pt"][0]
    assert exact["exact_direction_match"] == "true" and exact["compatible_exercise_count"] == 10


def test_deterministic_regeneration(census: sc.Census) -> None:
    def render() -> str:
        c = census
        evs = _evs(c)
        tables = an.census_tables(evs)
        tables.update(an.funnel_tables(evs))
        buf = io.StringIO()
        for name in sorted(tables):
            w = csv.writer(buf, lineterminator="\n")
            for row in tables[name]:
                w.writerow([row[k] for k in sorted(row)])
        return buf.getvalue() + json.dumps(an.describe([1, 2, 3, 10]), sort_keys=True)

    assert render() == render()


def test_percentile_linear_interpolation() -> None:
    d = an.describe([1, 2, 3, 4, 5])
    assert d["median"] == 3 and d["p25"] == 2 and d["p75"] == 4 and d["max"] == 5
    assert an.describe([])["median"] is None
