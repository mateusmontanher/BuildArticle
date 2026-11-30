"""Offline controlled recall curves; no predictors or external inference are used."""

from collections.abc import Sequence

from buildarticle.longitudinal.simulator.profiles import ProfileSet
from buildarticle.longitudinal.simulator.state import (
    Attempt,
    initial_subject_state,
    recall,
    update_subject,
)


def controlled_curves(
    profiles: ProfileSet,
    *,
    seeds: Sequence[int],
    gaps: Sequence[int] = (1, 2, 3, 4, 7, 8, 14),
    practice_depths: Sequence[int] = (0, 1, 3, 6),
    spacing: int = 2,
) -> list[dict[str, object]]:
    """One synthetic subject per seed, successes at fixed spacing, then probe recall.

    Risk is 1-recall, not the full item-level probability or an observed outcome.
    First-exposure curves are flat under the current floor initialization.
    """
    if not seeds or spacing < 1 or any(g < 1 for g in gaps) or any(d < 0 for d in practice_depths):
        raise ValueError("invalid diagnostic coordinates")
    rows: list[dict[str, object]] = []
    for profile_id in sorted(profiles.profiles):
        profile = profiles.profile(profile_id)
        for seed in seeds:
            for depth in practice_depths:
                state = initial_subject_state(
                    profile, seed, f"diagnostic-{seed}", "synthetic-subject"
                )
                initial = state.mastery
                for n in range(depth):
                    state = update_subject(
                        state,
                        profile,
                        1 + n * spacing,
                        [Attempt(1.0, "CORRECT")],
                        feedback_on_error=True,
                    )
                for gap in gaps:
                    rows.append(
                        {
                            "profile": profile_id,
                            "seed": seed,
                            "practice_depth": depth,
                            "gap_days": gap,
                            "initial_mastery": initial,
                            "current_mastery": state.mastery,
                            "floor": state.floor,
                            "half_life_days": state.half_life_days,
                            "recall": recall(state, state.last_day + gap),
                            "risk_proxy": 1.0 - recall(state, state.last_day + gap),
                        }
                    )
    return rows
