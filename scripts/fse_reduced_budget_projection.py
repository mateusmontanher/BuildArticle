"""FSE reduced-design context and cost calculation; offline, no provider calls.

Reads the preserved exact-body sweep with real agendas, co-tags, and synthetic outcomes.
This is a model of token usage, not a provider tokenization or live availability test.
"""

from __future__ import annotations

import hashlib
import json
import math
from collections import defaultdict
from pathlib import Path

from buildarticle.fse import calendars

ROOT = Path(__file__).resolve().parents[1]
CONTEXT = ROOT / "runs/fse-v1/context"
SOURCES = ("exact_request_bytes_v2.json", "exact_request_bytes_short_v1.json")
OUTPUT = CONTEXT / "reduced_100_day_projection_v1.json"


def main() -> None:
    rows = []
    sources = {}
    for name in SOURCES:
        data = (CONTEXT / name).read_bytes()
        sources[name] = hashlib.sha256(data).hexdigest()
        rows.extend(json.loads(data)["rows"])
    by_policy = defaultdict(list)
    for row in rows:
        if row["replica"] not in (1, 2) or row["elapsed_day"] > 100:
            continue
        policy = row["policy"]
        label = policy if isinstance(policy, str) else f"{policy['kind']}:{policy['value']}"
        by_policy[label].append(row)
    expected = {}
    for calendar in ("daily", "irregular"):
        for replica in (1, 2):
            days = calendars.calendar_for(calendar, replica)
            expected[(calendar, replica)] = [day for day in days if day <= 100]
    result = {}
    for label, items in sorted(by_policy.items()):
        for (cal, rep), days in expected.items():
            group = sorted(
                (r for r in items if r["calendar"] == cal and r["replica"] == rep),
                key=lambda x: x["lesson"],
            )
            if [r["elapsed_day"] for r in group] != days:
                raise ValueError(f"{label} source does not match current calendar {cal}/{rep}")
        multiplier = (
            2  # identical agenda/calendars for A and D; synthetic histories are shared proxies
        )
        calls = len(items) * multiplier
        jev_bytes = sum(r["jev"]["body_bytes"] for r in items) * multiplier
        ds_bytes = sum(r["deepseek"]["prompt_bytes"] for r in items) * multiplier
        j_question = max(r["jev"]["largest_window_bytes"] for r in items)
        j_body = max(r["jev"]["body_bytes"] for r in items)
        ds_prompt = max(r["deepseek"]["prompt_bytes"] for r in items)
        jev_input = jev_bytes * 0.8 * 0.042 / 1_000_000
        ds_input = ds_bytes * 0.4 * 0.098 / 1_000_000
        ds_completion = calls * 4096 * 0.294 / 1_000_000
        result[label] = {
            "logical_requests_per_paid_route": calls,
            "estimated_jev_input_usd": round(jev_input, 6),
            "estimated_deepseek_input_usd": round(ds_input, 6),
            "deepseek_max_configured_output_usd": round(ds_completion, 6),
            "input_plus_max_output_usd": round(jev_input + ds_input + ds_completion, 6),
            "scenario_with_20_percent_contingency_usd": round(
                (jev_input + ds_input + ds_completion) * 1.2, 6
            ),
            "max_jev_request_bytes": j_body,
            "max_jev_question_bytes": j_question,
            "max_deepseek_prompt_bytes": ds_prompt,
            "estimated_jev_request_tokens": math.ceil(j_body * 0.8),
            "estimated_jev_question_tokens": math.ceil(j_question * 0.8),
            "jev_request_80pct_margin_tokens": 51200,
            "jev_question_80pct_margin_tokens": 25600,
            "fits_estimated_80pct_margins": j_body * 0.8 <= 51200 and j_question * 0.8 <= 25600,
        }
    counts = {f"{cal}-r{rep}": len(days) for (cal, rep), days in expected.items()}
    assert counts == {"daily-r1": 100, "daily-r2": 100, "irregular-r1": 45, "irregular-r2": 52}
    doc = {
        "status": "PROSPECTIVE_ESTIMATE_NOT_BILLING_OR_EFFECTIVE_LIMIT_VERIFICATION",
        "horizon_elapsed_day_inclusive": 100,
        "profiles": ["A", "D"],
        "replicas": [1, 2],
        "counts_by_calendar_replica": counts,
        "trajectory_count": 8,
        "lessons_total": sum(counts.values()) * 2,
        "outcomes_total": sum(counts.values()) * 2 * 8,
        "source_sha256": sources,
        "estimates": result,
        "recommendation": (
            "days:10, common across all competitors, conditional on independent review, "
            "freeze and route verification"
        ),
        "assumptions": {
            "jev_tokens_per_body_byte": 0.8,
            "deepseek_tokens_per_prompt_byte": 0.4,
            "jev_input_usd_per_million": 0.042,
            "deepseek_input_usd_per_million": 0.098,
            "deepseek_output_usd_per_million": 0.294,
            "deepseek_output_tokens_reserved_per_call": 4096,
            "prices": (
                "official public pages checked 2026-11-30; pinned deepinfra/fp8; prices may change"
            ),
            "contingency": "20% scenario only, not a proposed authorization or hard spend cap",
            "exclusions": [
                "ablation calls",
                "provider rate variations",
                "smoke calls",
                "taxes",
                "Claude Code usage",
                "unknown costs",
            ],
            "token_estimates": (
                "synthetic outcomes with actual agenda co-tags and calendars; "
                "ratios not verified tokenizers"
            ),
            "data_retention": "researcher confirms disabled; not independently verified",
        },
    }
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT.write_text(json.dumps(doc, indent=2, ensure_ascii=False) + "\n", encoding="utf8")
    print(json.dumps(doc, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
