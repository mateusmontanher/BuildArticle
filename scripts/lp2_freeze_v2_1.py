"""LP2 V2.1 Jev-only remediation freeze (POST-HOC, created after observing LP2 V2).

    python scripts/lp2_freeze_v2_1.py

The V2 Jev input contract was defective: the calendar-v2 history sent to Jev carried no field
legend, so the outcome encoding (1 = error) was never stated; the V2 Jev scores are strongly
anti-correlated with each subject's own historical error frequency. V2.1 changes ONLY the Jev
state (adds the legend and states the encoding in each question) and re-runs Jev on the same
sealed LP2 trajectories in a separate run directory. Every other frozen element is copied
unchanged. The V2 result is preserved and reported as INVALID_INPUT_CONTRACT; V2.1 is a
labelled post-hoc supplementary analysis, never presented as pre-declared.
"""

from __future__ import annotations

import copy
import dataclasses
import hashlib
import json
import shutil
import subprocess
from datetime import UTC, datetime
from pathlib import Path

from buildarticle.longitudinal.adapters.jev_adapter import JevConfig
from buildarticle.longitudinal.contracts import fingerprint

ROOT = Path(__file__).resolve().parents[1]
V2 = ROOT / "data/manifests/lp2_freeze_v2.json"
OUT = ROOT / "data/manifests/lp2_freeze_v2_1_jev.json"
SRC_RUN = ROOT / "runs/longitudinal-pilot-v2/lp2"
NEW_RUN = "runs/longitudinal-pilot-v2/lp2_jev_v2_1"


def main() -> int:
    if OUT.exists():
        raise SystemExit("V2.1 freeze already exists")
    base = json.loads(V2.read_text("utf-8"))
    doc = copy.deepcopy(base)
    cfg = JevConfig(calendar_serialization_v2=True, calendar_legend_v2_1=True)
    head = subprocess.run(
        ["git", "rev-parse", "HEAD"], capture_output=True, text=True, cwd=ROOT, check=True
    ).stdout.strip()
    doc.update(
        {
            "format": "lp2-freeze-v2.1-jev-remediation",
            "status": "FROZEN",
            "created_at": datetime.now(UTC).isoformat(),
            "git_commit": head,
            "parent_freeze_sha256": hashlib.sha256(V2.read_bytes()).hexdigest(),
            "parent_freeze_fingerprint": base["freeze_fingerprint"],
            "post_hoc": True,
            "labels": (
                "POST-HOC: created after observing the LP2 V2 Jev result. Only the Jev input "
                "contract changes; all other frozen elements are copied unchanged. Not pre-declared."
            ),
            "defect_record": {
                "component": "JEV",
                "observed_in_v2": (
                    "Jev micro concordance 0.419 (< 0.5 null); mean Kendall tau between Jev scores and "
                    "the prequential subject error frequency (days 10-50) -0.556 (P +0.90, LLM +0.66)."
                ),
                "root_cause": (
                    "contracts.serialize_history_calendar_v2 has no legend; the LLM received the "
                    "outcome encoding in its system prompt but the Jev Noul questions did not, so "
                    "Jev read 'outcome' without its 1 = error meaning. The 3-lesson smoke Jev "
                    "concordance (0.36) was an early signal that was not acted upon."
                ),
                "affected": [
                    "LP2 V2 Jev full-history predictions",
                    "LP2 V2 Jev ablation predictions",
                ],
                "unaffected": ["P", "LLM", "baselines", "simulator/trajectories", "C4-V2"],
                "fix": "JevConfig.calendar_legend_v2_1 = True (field legend + explicit encoding)",
            },
        }
    )
    doc["jev"] = dict(doc["jev"])
    doc["jev"]["config_fingerprint"] = cfg.fingerprint()
    doc["jev"]["config"] = {k: v for k, v in dataclasses.asdict(cfg).items() if k != "raw_dir"}
    doc["lp2"] = dict(doc["lp2"])
    doc["lp2"]["run_dir"] = NEW_RUN
    doc["lp2"]["competitors"] = ["JEV"]
    doc["lp2"]["expected_counts"] = {
        "full_history_model_day_predictions": 100,
        "ablation_predictions": 36,
    }
    doc["lp2"]["common_args"] = [*base["lp2"]["common_args"], "--option", "jev_calendar_legend=1"]
    doc["lp2"]["reused_sealed_trajectories_from"] = "runs/longitudinal-pilot-v2/lp2"
    doc["smoke_report"] = base["smoke_report"]
    doc["freeze_fingerprint"] = fingerprint(
        {k: v for k, v in doc.items() if k not in ("created_at", "freeze_fingerprint")}
    )
    new = ROOT / NEW_RUN
    if new.exists():
        raise SystemExit(f"{new} already exists")
    for sub in ("trajectories", "schedule", "simulator"):
        shutil.copytree(SRC_RUN / sub, new / sub)
    OUT.write_bytes((json.dumps(doc, indent=1, sort_keys=True) + "\n").encode("utf-8"))
    digest = hashlib.sha256(OUT.read_bytes()).hexdigest()
    (OUT.parent / (OUT.name + ".sha256")).write_text(f"{digest}  {OUT.name}\n", "utf-8")
    print(json.dumps({"path": str(OUT), "sha256": digest, "fp": doc["freeze_fingerprint"]}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
