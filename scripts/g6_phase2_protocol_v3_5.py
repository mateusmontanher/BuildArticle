"""Freeze the G6.3 Codex continuation and its blinded calibration roster locally."""

from __future__ import annotations

import json
import sqlite3
from collections import Counter
from pathlib import Path
from typing import Any

from g6_phase2_g63_adjudication import ADJ, DB, ROOT, R, _outputs, h
from g6_phase2_protocol_v3_4 import canonical_fp

from buildarticle.data.c064.g6.contract import assert_minimized

MANIFESTS = ROOT / "data/manifests"
PARENT = "b0fa1f926f5bd22a4b8c5121bf769ab271a13aedbd800f8246fc3817e8598209"
SEED = "g6.3-v3.5-opus-sol-calibration"


def select_calibration(
    rows: list[tuple[str, str]], haiku: dict[str, Any], jev: dict[str, Any]
) -> list[dict[str, str]]:
    pools: dict[str, list[str]] = {
        name: []
        for name in (
            "agreement_nonempty",
            "disagreement",
            "jointly_empty",
            "ambiguity",
            "cross_language",
            "difficult_grammar",
        )
    }
    for unit_id, payload_fp in rows:
        payload = json.loads((R / "payloads" / f"{payload_fp}.json").read_text(encoding="utf-8"))
        assert_minimized(payload)
        first, second = (arm[payload_fp]["subjects"] for arm in (haiku, jev))
        a, b = (
            {s["subject_id"] for s in arm if s["state"] == "ERROR_SUPPORTED"}
            for arm in (first, second)
        )
        group = "disagreement" if a != b else "agreement_nonempty" if a else "jointly_empty"
        pools[group].append(unit_id)
        if any(s["state"] == "AMBIGUOUS" for s in first + second):
            pools["ambiguity"].append(unit_id)
        if any(s["assessability"] in {"PARTIAL", "NOT_PRESERVED"} for s in first + second):
            pools["cross_language"].append(unit_id)
        if len(payload["incorrect_positions"]) >= 2 and len(payload["candidate_subjects"]) >= 2:
            pools["difficult_grammar"].append(unit_id)
    selected: dict[str, str] = {}
    for group, count in (
        ("cross_language", 3),
        ("ambiguity", 3),
        ("difficult_grammar", 3),
        ("agreement_nonempty", 3),
        ("disagreement", 4),
        ("jointly_empty", 4),
    ):
        available = sorted(set(pools[group]) - selected.keys(), key=lambda uid: h(SEED, group, uid))
        if len(available) < count:
            raise ValueError(f"Insufficient calibration cases in {group}: {len(available)}")
        selected.update(dict.fromkeys(available[:count], group))
    return [
        {"unit": uid, "selection_group": selected[uid]}
        for uid in sorted(selected, key=lambda uid: h(SEED, "dispatch", uid))
    ]


def freeze(path: Path, data: Any) -> None:
    content = json.dumps(data, indent=2, ensure_ascii=False) + "\n"
    if path.exists():
        if path.read_text(encoding="utf-8") != content:
            raise SystemExit(f"Frozen artifact differs: {path.name}")
        return
    with path.open("x", encoding="utf-8", newline="\n") as file:
        file.write(content)


def main() -> None:
    parent = json.loads(
        (MANIFESTS / "c064_g6_phase2_protocol_v3_4_execution.json").read_text(encoding="utf-8")
    )
    if parent["fingerprint"] != PARENT or canonical_fp(parent["protocol"]) != PARENT:
        raise SystemExit("V3.4 protocol fingerprint mismatch")
    _, haiku, jev = _outputs()
    with sqlite3.connect(DB.resolve().as_uri() + "?mode=ro", uri=True) as db:
        rows = db.execute(
            "SELECT unit_id, payload_fp FROM units WHERE segment='S-AUD-P' AND status='done' "
            "AND model_ids='claude-opus-5-5'"
        ).fetchall()
        remaining = db.execute(
            "SELECT unit_id, segment, status, effort FROM units "
            "WHERE status IN ('pending','needs_medium') ORDER BY segment,ord"
        ).fetchall()
    calibration = select_calibration(rows, haiku, jev)
    roster = {"seed": SEED, "calibration": calibration, "remaining": remaining}
    counts = Counter(segment for _, segment, _, _ in remaining)
    protocol = {
        "protocol_id": "g6.3-pilot-protocol-v3.5-execution",
        "supersedes_adjudication_implementation": {"fingerprint": PARENT},
        "scope": "Amendment only. Inherit V3.4 except for the changes stated here.",
        "researcher_approval": "2026-11-27, conditional on verified account and data processing.",
        "previous_adjudicator": {
            "model": "claude-opus-5-5",
            "channel": "Native Claude Code Agent via researcher subscription",
            "effort": "LOW by default; MEDIUM on documented escalation",
        },
        "replacement": {
            "model": "gpt-6.2-sol",
            "channel": "Official local Codex with ChatGPT Plus sign-in",
            "effort": "LOW by default; MEDIUM only under the inherited escalation criteria",
            "preflight": "Account, model availability and allowance verified. Restricted dispatch "
            "requires documented training opt-out, sharing controls, acceptance of standard "
            "retention and a synthetic isolation check.",
        },
        "data_processing": "Only contract.assert_minimized stage-1 payload and inherited anonymous "
        "stage-2 structured fields. No expansion, credentials, learner/event identities, "
        "histories, "
        "timestamps, rankings, reserved data, full ledgers or repository access. Validate "
        "isolation "
        "and tool denial before restricted dispatch. Standard subscription retention applies.",
        "calibration": {
            "units": len(calibration),
            "selection": "Seeded hash ranking without replacement, by recorded selection group. "
            "Difficulty proxy is at least two marked positions and two candidate subjects. "
            "Agreement uses ERROR_SUPPORTED sets. "
            "Only completed Opus probability units qualify. No Opus judgment used to select cases.",
            "blinding": "Freeze stage 1 before releasing A/B. Keep Opus labels, group, roster "
            "metadata "
            "and historical conclusions out of both stages. Compare only after GPT outputs are "
            "frozen.",
            "comparison": "Report supported error sets, assessability, evidence positions and "
            "quality, "
            "abstention, unsupported attribution, and ambiguity as exploratory agreement. Require "
            "intact phase ordering, valid schema and evidence references, and qualitative review "
            "for "
            "material systematic differences before audit dispatch. Preserve all method-specific "
            "results.",
        },
        "remaining_by_segment": dict(sorted(counts.items())),
        "initial_medium_units": sum(effort == "medium" for _, _, _, effort in remaining),
        "restricted_roster_sha256": canonical_fp(roster),
        "checkpointing": "Separate GPT ledger keyed by protocol, unit, stage, effort and attempt. "
        "Keep historical Opus results and partial outputs; GPT starts its own stage 1. Record "
        "provider, "
        "model, provenance, usage and validation. At most one technical retry; quarantine "
        "failures.",
        "quota": "Observe both account windows before and after calibration and each batch. "
        "Preserve "
        "the inherited 25% reserve, stop on quota exhaustion, and use only included ChatGPT usage. "
        "No fallback, paid API, purchased credits, or manual reset.",
        "reporting": "Separate Opus, GPT and combined sensitivity analysis. Gate B requires "
        "complete "
        "scientific evaluation; G6.6, training, Population B and git push are excluded.",
    }
    fingerprint = canonical_fp(protocol)
    freeze(ADJ / "v3_5_roster.json", roster)
    freeze(
        MANIFESTS / "c064_g6_phase2_protocol_v3_5_execution.json",
        {
            "fingerprint": fingerprint,
            "protocol": protocol,
        },
    )
    print(
        json.dumps(
            {"fingerprint": fingerprint, "calibration": len(calibration), "remaining": counts}
        )
    )


if __name__ == "__main__":
    main()
