"""Researcher decisions for the residual C2 questions (single approval matrix).

The model-ready projection is built only from an APPROVED decision manifest
(``data/manifests/c2_residual_decisions_v1.json``). Without it the materializer writes the
factual layer only, so no unapproved assumption can reach X.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path
from typing import Any

DECISIONS_PATH = "data/manifests/c2_residual_decisions_v1.json"
SCHEMA = "c2-residual-decisions-v1"


class PriorVariant(StrEnum):
    GLOBAL = "GLOBAL_TRAIN_PRIOR"
    LOSO = "LEAVE_ONE_STUDENT_OUT"


class Fallback(StrEnum):
    TRAIN_MEAN = "TRAIN_MEAN_OF_AVAILABLE"
    TRAIN_MEDIAN = "TRAIN_MEDIAN_OF_AVAILABLE"


EXPOSURE_PREDICATE = "G67_OBSERVATION_IN_P30_PLACED"
"""Confirmed exposure = a frozen G6.7 observation row (validated A1 source-only link of a
non-quarantined attempt) whose subject is in P30 and whose attempt has a temporal position."""


@dataclass(frozen=True, slots=True)
class Decisions:
    include_first_observation: bool
    prior: PriorVariant
    t_fallback: Fallback
    v_fallback: Fallback
    exposure_predicate: str
    approved_on: str
    source: str

    def document(self) -> dict[str, Any]:
        return {
            "first_supervised_observation": (
                "INCLUDE_COLD_START" if self.include_first_observation else "EXCLUDE"
            ),
            "alpha_prior_training_rows": self.prior.value,
            "t_unavailable_projection": self.t_fallback.value,
            "v_unavailable_projection": self.v_fallback.value,
            "exposure_predicate": self.exposure_predicate,
            "approved_on": self.approved_on,
            "source": self.source,
        }


def load_decisions(path: Path) -> Decisions | None:
    """Approved decisions, ``None`` when no manifest exists; raises on anything else."""
    if not path.is_file():
        return None
    doc = json.loads(path.read_text(encoding="utf-8"))
    if doc.get("schema") != SCHEMA or doc.get("status") != "APPROVED":
        raise ValueError("C2 residual decisions are not an APPROVED c2-residual-decisions-v1")
    d = doc["decisions"]
    first = d["first_supervised_observation"]
    if first not in ("INCLUDE_COLD_START", "EXCLUDE"):
        raise ValueError("invalid first-observation decision")
    if d["exposure_predicate"] != EXPOSURE_PREDICATE:
        raise ValueError("unsupported exposure predicate")
    return Decisions(
        include_first_observation=first == "INCLUDE_COLD_START",
        prior=PriorVariant(d["alpha_prior_training_rows"]),
        t_fallback=Fallback(d["t_unavailable_projection"]),
        v_fallback=Fallback(d["v_unavailable_projection"]),
        exposure_predicate=d["exposure_predicate"],
        approved_on=doc["approved_on"],
        source=doc["source"],
    )
