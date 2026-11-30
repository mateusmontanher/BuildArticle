"""LP-R1 6.8: DESCRIPTOR vs INTENDED_OUTCOME evidence (read-only on LP1, no inference).

    python scripts/lpr_simulator_mode_evidence.py \
        --out runs/longitudinal-pilot-v2/simulator_mode/lp1_descriptor_evidence.json

LP1 ran in DESCRIPTOR mode: the private state computed p_correct and a code-drawn intended
outcome, but Haiku saw only one of four qualitative bands. From the LP1 private traces
(state_dNN.json, last_lesson_trace) this script measures how the realized outcome depends on
the band versus the continuous probability (discretization), how deterministic the band rule
is, and the agreement between intended and observed outcomes.
"""

from __future__ import annotations

import argparse
import json
from collections import defaultdict
from pathlib import Path
from typing import Any

LP1_SIM = Path("runs/longitudinal-pilot-v1/simulator")
BANDS = ("solid", "partial", "fragile", "mostly-forgotten")


def load_traces() -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for traj in sorted(p for p in LP1_SIM.iterdir() if p.is_dir()):
        for f in sorted(traj.glob("state_d*.json")):
            doc = json.loads(f.read_text("utf-8"))
            rows.extend(doc.get("last_lesson_trace", []))
    return rows


def summarize(rows: list[dict[str, Any]]) -> dict[str, Any]:
    assessable = [r for r in rows if r["y"] is not None]
    by_band: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for r in assessable:
        by_band[r["descriptor"]].append(r)
    bands = {}
    for b in BANDS:
        rs = by_band.get(b, [])
        bands[b] = {
            "n": len(rs),
            "observed_error_rate": sum(r["y"] for r in rs) / len(rs) if rs else None,
            "mean_model_error_probability": (
                sum(1 - r["p_correct"] for r in rs) / len(rs) if rs else None
            ),
            "intended_error_rate": (
                sum(not r["intended_correct"] for r in rs) / len(rs) if rs else None
            ),
        }
    deciles: dict[int, list[dict[str, Any]]] = defaultdict(list)
    for r in assessable:
        deciles[min(9, int((1 - r["p_correct"]) * 10))].append(r)
    calib = {
        f"{k / 10:.1f}-{(k + 1) / 10:.1f}": {
            "n": len(v),
            "mean_model_error_probability": sum(1 - r["p_correct"] for r in v) / len(v),
            "observed_error_rate": sum(r["y"] for r in v) / len(v),
        }
        for k, v in sorted(deciles.items())
    }
    rule = sum((r["y"] == 0) == (r["descriptor"] in ("solid", "partial")) for r in assessable)
    agree = sum((r["y"] == 1) == (not r["intended_correct"]) for r in assessable)
    return {
        "slots": len(rows),
        "assessable": len(assessable),
        "observed_error_rate": sum(r["y"] for r in assessable) / len(assessable),
        "mean_model_error_probability": sum(1 - r["p_correct"] for r in assessable)
        / len(assessable),
        "intended_error_rate": sum(not r["intended_correct"] for r in assessable) / len(assessable),
        "by_descriptor": bands,
        "calibration_vs_model_probability": calib,
        "band_rule_agreement": rule / len(assessable),
        "band_rule": "solid/partial -> correct, fragile/mostly-forgotten -> error",
        "intended_observed_agreement": agree / len(assessable),
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", type=Path, required=True)
    args = ap.parse_args()
    rows = load_traces()
    doc: dict[str, Any] = {
        "format": "lpr-simulator-mode-evidence-v1",
        "source": str(LP1_SIM),
        "lp1_steering_mode": "DESCRIPTOR",
        "pooled": summarize(rows),
        "by_profile": {
            p: summarize([r for r in rows if r["profile_id"] == p])
            for p in sorted({r["profile_id"] for r in rows})
        },
    }
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(doc, indent=1, sort_keys=True), encoding="utf-8")
    pooled = doc["pooled"]
    print(
        json.dumps(
            {
                k: pooled[k]
                for k in (
                    "assessable",
                    "observed_error_rate",
                    "mean_model_error_probability",
                    "band_rule_agreement",
                    "intended_observed_agreement",
                )
            }
            | {b: pooled["by_descriptor"][b] for b in BANDS},
            indent=1,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
