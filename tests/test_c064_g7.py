"""G7 selection boundaries on synthetic support and source-only bank counts."""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from g6_g68_statistics import concentration  # noqa: E402
from g7_bank import ADJECTIVE, bank_rows  # noqa: E402
from g7_concentration import flag_reasons  # noqa: E402
from g7_independent_qa import qualifies  # noqa: E402
from g7_support import MEASURES, below_threshold  # noqa: E402


@pytest.mark.parametrize(
    "values,expected",
    [
        ([0] * 6, False),
        ([30, 0, 30, 0, 0, 30], False),
        ([30] * 6, True),
        ([30, 30, 30, 30, 29, 30], False),
    ],
)
def test_all_six_minimums(values: list[int], expected: bool) -> None:
    assert qualifies(values, 30) == expected
    assert (not below_threshold(dict(zip(MEASURES, values, strict=True)), 30)) == expected


def test_concentration_flags_are_strict() -> None:
    extreme = concentration([50, 0])
    boundary = {"effective_units_inverse_simpson": 20.0, "top_1_share": 0.25}
    assert flag_reasons({"errors_by_pattern": extreme, "errors_by_student": boundary}) == [
        "errors_by_pattern:neff_lt_20",
        "errors_by_pattern:top_1_gt_25pct",
    ]


@pytest.mark.parametrize(
    "sid,category,np5,keys,expected",
    [
        ("synthetic.bank_only", "BANK_ONLY", False, 25, (0, 1, 1, 0, 0)),
        (ADJECTIVE, "CANDIDATE_SLAM_ONLY", False, 618, (1, 0, 1, 0, 1)),
        ("synthetic.np5", "CANDIDATE_SLAM_ONLY", True, 0, (0, 0, 0, 0, 0)),
        ("synthetic.shared", "CANDIDATE_SHARED", False, 24, (1, 0, 0, 0, 1)),
        ("synthetic.shared", "CANDIDATE_SHARED", False, 25, (1, 0, 1, 1, 1)),
    ],
)
def test_independent_axes(
    sid: str, category: str, np5: bool, keys: int, expected: tuple[int, ...]
) -> None:
    candidacy = "INSUFFICIENT_SUPPORT" if category == "BANK_ONLY" else "CANDIDATE"
    rows, _ = bank_rows(
        {
            sid: {
                "staple_validated_prompt_keys": keys,
                "taxonomy": {"applicable_languages": ["es"] if np5 else ["es", "en"]},
                "crosswalk": {
                    "cross_language_recommendation_candidate": "yes",
                    "equivalence_status": "shared_equivalent",
                    "documented_limitations": "",
                },
                "reliability": {"STAPLE": "NO_MATERIAL_CONCERN"},
                "metrics": dict.fromkeys(MEASURES, 30),
                "np5": np5,
                "preliminary": {
                    "training": candidacy,
                    "evaluation": candidacy,
                    "category": category,
                },
            }
        },
        {str(i): ("synthetic", [sid]) for i in range(keys)},
        {str(i): str(i) for i in range(keys)},
        {sid} if category == "CANDIDATE_SHARED" else set(),
        25,
    )
    assert (
        tuple(
            rows[0][axis]
            for axis in (
                "TRAIN_PRIMARY",
                "TRAIN_EXPLORATORY",
                "BANK_AVAILABLE",
                "DEMO_ELIGIBLE",
                "EVALUATION_CANDIDATE",
            )
        )
        == expected
    )
