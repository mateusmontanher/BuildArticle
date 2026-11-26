"""Write the G6 Phase II design PROPOSAL from public aggregates only.

Reads ``data/reports/c064_g6_pilot_population_aggregate.json`` and a caller-supplied JSON of
fully-correct strata sizes (``{"strata": {"<format>|labels=<0|1|2+>": {"patterns": int,
"events": int}}}``) and writes ``data/reports/c064_g6_phase2_design_proposal.json``. Nothing
is sampled, frozen, sent or billed. Payload sizes and rates are ASSUMED_PRE_PILOT.
"""

from __future__ import annotations

import argparse
import json
import sys
from fractions import Fraction
from pathlib import Path
from typing import Any, NoReturn

from buildarticle.data.c064.g6 import economics as econ
from buildarticle.data.c064.g6 import sampling_design as sd

AGGREGATE = Path("data/reports/c064_g6_pilot_population_aggregate.json")
OUTPUT = Path("data/reports/c064_g6_phase2_design_proposal.json")
KIB = 1024
ASSUMED = "ASSUMED_PRE_PILOT"
PAYLOAD = econ.PayloadSizes(mean_bytes=12 * KIB, p90_bytes=20 * KIB, max_bytes=40 * KIB)
RETRY = Fraction(1, 10)
FAILURE = Fraction(1, 20)
CORRECT_SEMANTIC_FRACTION = Fraction(1)
SECOND_OPINION = Fraction(1, 5)
THROUGHPUT = {econ.JEV.name: 600, econ.HAIKU.name: 120}
REQUESTS_PER_QUOTA_WINDOW = 400
ROUTING = (
    ("R1_exact_pattern_cache", "PRINCIPAL"),
    ("R2_exact_cache_labelled_patterns_only", "SENSITIVITY"),
    ("R3_exact_cache_preliminary_candidates_only", "SENSITIVITY_ONLY_NOT_RECOMMENDED"),
)


def _fail(message: str) -> NoReturn:
    print(f"g6_phase2_design_proposal: {message}", file=sys.stderr)
    raise SystemExit(2)


def _read(path: Path, what: str) -> dict[str, Any]:
    if not path.is_file():
        _fail(f"{what} not found at {path}; supply it explicitly (aggregate sizes only)")
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        _fail(f"{what} must be a JSON object")
    return data


def _strata(raw: Any, what: str) -> dict[str, sd.StratumSize]:
    if not isinstance(raw, dict) or not raw:
        _fail(f"{what} must be a non-empty object of {{patterns, events}}")
    return {str(k): sd.StratumSize(int(v["patterns"]), int(v["events"])) for k, v in raw.items()}


def measured_payload(report: dict[str, Any]) -> econ.PayloadSizes:
    """Conservative sizes from the locally measured report: the Jev request body (largest form);
    mean, p90 and max each the larger of the error/correct values (the pilot is error-heavy)."""
    sizes = report["sizes"]
    kinds = ("error", "correct")
    return econ.PayloadSizes(
        mean_bytes=max(round(float(sizes[k]["jev_body"]["mean"])) for k in kinds),
        p90_bytes=max(int(sizes[k]["jev_body"]["0.9"]) for k in kinds),
        max_bytes=max(int(sizes[k]["jev_body"]["1.0"]) for k in kinds),
    )


def build(aggregate: dict[str, Any], correct_raw: dict[str, Any],
          audit_fraction: Fraction, payload: econ.PayloadSizes = PAYLOAD,
          payload_label: str = ASSUMED) -> dict[str, Any]:
    errors = _strata(aggregate["probability_strata"], "probability_strata")
    correct = _strata(correct_raw.get("strata"), "fully-correct strata")
    routing = aggregate["routing_scenarios"]
    assess = routing["correct_events_assessability"]
    if sum(s.patterns for s in correct.values()) != assess["exact_correct_patterns"] or sum(
        s.events for s in correct.values()
    ) != assess["usable_correct_events"]:
        _fail("fully-correct strata do not reconcile with the aggregate "
              f"({assess['exact_correct_patterns']} patterns, "
              f"{assess['usable_correct_events']} events)")
    directed = {str(k): int(v["patterns"]) for k, v in aggregate["directed_strata"].items()}
    params = sd.DesignParameters(audit_fraction=audit_fraction, retry_fraction=RETRY)
    design = sd.proposal(errors, correct, directed, params)
    volume = sd.expected_inference_volume(design, params)
    per_model = econ.RequestPlan(volume["inferences_per_model"], RETRY, FAILURE)
    adjudication = econ.RequestPlan(volume["independent_adjudication_planned"], RETRY, FAILURE)
    scenarios = [
        econ.RoutingScenario(name, routing[name]["calls"], routing[name]["events_covered"], role)
        for name, role in ROUTING
    ]
    return {
        "schema": "g6-phase2-design-proposal-v1",
        "status": "PROPOSAL_NOT_FROZEN_NO_SAMPLE_DRAWN_NO_SPEND_AUTHORIZED",
        "inputs": {
            "aggregate": AGGREGATE.as_posix(),
            "population_fingerprint": aggregate["population_fingerprint"],
            "fully_correct_strata": "caller-supplied aggregate sizes, reconciled to "
            f"{assess['exact_correct_patterns']} patterns / {assess['usable_correct_events']} "
            "events",
        },
        "assumed_inputs": {
            "label": ASSUMED,
            "payload_bytes_per_request": {"mean": payload.mean_bytes, "p90": payload.p90_bytes,
                                          "max": payload.max_bytes, "unit": "bytes (1 KiB=1024)",
                                          "source": payload_label},
            "tokens_per_byte_expected": str(econ.DEFAULT_TOKENS_PER_BYTE),
            "tokens_per_byte_conservative": str(econ.CONSERVATIVE_TOKENS_PER_BYTE),
            "retry_allowance_fraction": str(RETRY),
            "expected_failure_rate": str(FAILURE),
            "haiku_harness_overhead_tokens_per_request":
                econ.HAIKU.harness_overhead_tokens_per_request,
            "haiku_output_tokens_per_request": econ.HAIKU.output_tokens_per_request,
            "throughput_requests_per_hour": THROUGHPUT,
            "haiku_requests_per_quota_window": REQUESTS_PER_QUOTA_WINDOW,
            "correct_semantic_assessability_fraction": str(CORRECT_SEMANTIC_FRACTION),
            "second_opinion_fraction": str(SECOND_OPINION),
            "audit_fraction": str(audit_fraction),
        },
        "design": design,
        "expected_inference_volume": volume,
        "pilot_cost": {
            "label": payload_label,
            "models": "one Jev leg and one Haiku leg, each over inferences_per_model",
            "jev": econ.pilot_cost(per_model, payload, econ.JEV),
            "haiku": econ.pilot_cost(per_model, payload, econ.HAIKU),
            "adjudication": econ.pilot_cost(adjudication, payload, econ.ADJUDICATOR),
        },
        "production_projection": econ.production_projection(
            scenarios,
            correct_patterns=assess["exact_correct_patterns"],
            usable_correct_events=assess["usable_correct_events"],
            correct_semantic_fraction=CORRECT_SEMANTIC_FRACTION,
            second_opinion_fraction=SECOND_OPINION,
            payload=payload,
            retry_allowance_fraction=RETRY,
            failure_rate=FAILURE,
            throughput_requests_per_hour=THROUGHPUT,
            requests_per_quota_window=REQUESTS_PER_QUOTA_WINDOW,
        ),
    }


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("correct_strata", type=Path, help="JSON of fully-correct strata sizes")
    parser.add_argument("--aggregate", type=Path, default=AGGREGATE)
    parser.add_argument("--output", type=Path, default=OUTPUT)
    parser.add_argument("--audit-fraction", type=Fraction, default=Fraction(1, 2))
    parser.add_argument("--payload-sizes", type=Path, default=None,
                        help="locally measured payload size report (replaces assumed sizes)")
    args = parser.parse_args(argv)
    aggregate = _read(args.aggregate, "population aggregate")
    correct = _read(args.correct_strata, "fully-correct strata file")
    if args.payload_sizes is None:
        report = build(aggregate, correct, args.audit_fraction)
    else:
        sizes = measured_payload(_read(args.payload_sizes, "payload size report"))
        report = build(aggregate, correct, args.audit_fraction, sizes,
                       "MEASURED_LOCALLY (jev request body, all patterns)")
    args.output.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(f"wrote {args.output}")


if __name__ == "__main__":
    main()
