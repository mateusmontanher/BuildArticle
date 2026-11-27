"""Prepare classifier-only G6.4 projections and planning-only G6.5 workload."""

import json
from collections import Counter
from fractions import Fraction
from typing import Any

from g6_phase2_design_proposal import build, measured_payload
from g6_phase2_g63_adjudication import ROOT, _outputs

from buildarticle.data.c064.g6.policies import Observation, Policy, State, project

AFFECTED_CANDIDATES = (
    "verb_forms.copula_selection",
    "noun_phrase.gender_number_agreement",
    "pronouns.formal_informal_address",
    "prepositions.preposition_article_contraction",
)


def main() -> None:
    manifest, haiku, jev = _outputs()
    report_dir = ROOT / "data/reports"
    projections: dict[str, dict[str, dict[Policy, Counter[str]]]] = {}
    coverage: dict[str, dict[str, dict[str, Counter[str]]]] = {}
    paired = [
        entry
        for entry in manifest["entries"]
        if entry["split"] == "audit" and entry["payload_fp"] in haiku and entry["payload_fp"] in jev
    ]
    for provider, responses in (("haiku", haiku), ("jev", jev)):
        projections[provider] = {}
        coverage[provider] = {}
        for entry in paired:
            segment = (
                "probability"
                if any(row["selection"] == "probability" for row in entry["selections"])
                else "directed_only"
            )
            policies = projections[provider].setdefault(segment, {p: Counter() for p in Policy})
            subjects = coverage[provider].setdefault(
                segment, {sid: Counter() for sid in AFFECTED_CANDIDATES}
            )
            for raw in responses[entry["payload_fp"]]["subjects"]:
                sid = raw["subject_id"]
                subjects.setdefault(sid, Counter())[raw["assessability"]] += 1
                observation = Observation(
                    sid,
                    State(raw["state"]),
                    raw["assessability"] in ("ASSESSABLE", "PARTIAL"),
                )
                for policy, counts in policies.items():
                    label = project(observation, policy, event_has_errors=entry["kind"] == "error")
                    counts[{None: "abstain", 0: "correct", 1: "error"}[label]] += 1

    def load(name: str) -> dict[str, Any]:
        data: dict[str, Any] = json.loads(
            (report_dir / f"c064_g6_{name}.json").read_text(encoding="utf-8")
        )

        return data

    design = build(
        load("pilot_population_aggregate"),
        load("phase2_correct_strata"),
        Fraction(1, 2),
        measured_payload(load("phase2_payload_sizes")),
        "MEASURED_LOCAL_PAYLOAD_BYTES",
    )
    print(
        json.dumps(
            {
                "status": "PREPARATION_ONLY_NO_ADJUDICATED_METRICS",
                "sample_fingerprint": manifest["sample_fingerprint"],
                "paired_audit_patterns": len(paired),
                "policy_projection_counts": projections,
                "classifier_assessability_counts": coverage,
                "workload_assumptions": design["assumed_inputs"],
                "production_projection_planning_only": design["production_projection"],
            },
            ensure_ascii=False,
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
