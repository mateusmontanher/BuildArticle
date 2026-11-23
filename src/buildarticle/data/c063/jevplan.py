"""C0.6.3 Jev Noul-flat presence feasibility plan. PROPOSAL ONLY: this module never calls Jev.

It builds the exact request bytes that *would* be sent (one Noul per applicable subject, presence
wording, new frozen taxonomy), measures them, and prices them with the project's pessimistic token
reserve. ``authorized`` is always false; a paid run needs a new written approval of this fingerprint.
"""

import json
import math
from typing import Any

from buildarticle.data import jev_adapter as jev
from buildarticle.data.c052 import protocol as c052p
from buildarticle.data.c063 import sampling as sm
from buildarticle.data.identity.canonicalization import canonical_json, sha256

PLAN_VERSION = "c063-jev-noul-flat-presence-plan-v1"
PROTOCOL = "c0.6.3-jev-noul-flat-presence-v1"
PER_DIRECTION = 9
EXPECTED_TOKENS_PER_BYTE = 0.25  # observed on V3 requests (C0.5.2 notes)
HARD_BUDGET_MULTIPLIER = 1.5
RETRY_ALLOWANCE = 0.10  # at most 10% of requests may be retried in the proposal


def presence_question(subject: dict[str, Any]) -> dict[str, Any]:
    return {
        "type": "noul",
        "instructions": (
            "Does `target_reference` realise the linguistic content «"
            f"{subject['name']}» as defined here? ({subject['subject_id']}: "
            f"{subject['presence_definition']}) Use `prompt` only to interpret the pair; a "
            "construction that exists only in `prompt` is not present."
        ),
        "criteria": {
            "true": " ".join(
                [subject["positive_evidence_rule"], "Examples:", *subject["positive_examples"]]
            ),
            "false": " ".join(
                [
                    subject["negative_evidence_rule"],
                    "Counter-examples:",
                    *subject["negative_examples"],
                ]
            ),
        },
    }


def request_for(worker_input: dict[str, Any], tax: dict[str, Any]) -> bytes:
    language = worker_input["target_language"]
    questions: dict[str, Any] = {}
    for d in tax["domains"]:
        for s in d["subdomains"]:
            if language in s["applicable_languages"]:
                questions[f"presence__{s['subject_id']}"] = presence_question(s)
    state = {
        "task": {
            "source_language": worker_input["source_language"],
            "target_language": language,
        },
        "prompt": worker_input["prompt"],
        "target_reference": {
            "form": "one_designated_reference",
            "text": worker_input["target_reference"]["text"],
        },
    }
    return c052p.body(state, questions)


def select_items(sample: dict[str, Any]) -> list[dict[str, Any]]:
    """9 per direction, ascending SHA order: independent of any model output.

    Same order key as the blind human-review sheet, so these 36 items are a subset of its 40.
    """
    chosen: list[dict[str, Any]] = []
    for direction in sm.DIRECTIONS:
        label = sm.dir_label(direction)
        pool = sorted(
            (s for s in sample["new"] if s["direction"] == label),
            key=lambda s: sm.order_key("blind", s["content_key"]),
        )
        chosen.extend(pool[:PER_DIRECTION])
    return chosen


def build_plan(sample: dict[str, Any], tax: dict[str, Any]) -> dict[str, Any]:
    items = select_items(sample)
    reqs = []
    for s in items:
        body = request_for(s["worker_input"], tax)
        n_questions = len(json.loads(body)["questions"])
        reqs.append(
            {
                "item_id": s["item_id"],
                "direction": s["direction"],
                "n_questions": n_questions,
                "request_bytes": len(body),
                "request_sha256": sha256(body.decode("utf-8")),
                "expected_input_tokens": math.ceil(len(body) * EXPECTED_TOKENS_PER_BYTE),
                "pessimistic_input_tokens": c052p.request_tokens_upper(body),
            }
        )
    n = len(reqs)
    exp_tokens = sum(r["expected_input_tokens"] for r in reqs)
    pess_tokens = sum(r["pessimistic_input_tokens"] for r in reqs)
    price = jev.PRICE_NANO_USD_PER_INPUT_TOKEN  # nano-USD per input token
    max_requests = n + math.ceil(n * RETRY_ALLOWANCE)
    pess_per_req = max(r["pessimistic_input_tokens"] for r in reqs)
    max_pess_tokens = pess_tokens + math.ceil(n * RETRY_ALLOWANCE) * pess_per_req
    plan: dict[str, Any] = {
        "plan_version": PLAN_VERSION,
        "authorized": False,
        "model_id": jev.MODEL,
        "protocol_version": PROTOCOL,
        "taxonomy_version": tax["taxonomy_version"],
        "taxonomy_note": "new frozen presence taxonomy only; old V3 results are NOT reused",
        "question_design": "one independent Noul per applicable subject, one request per item",
        "selected_items": [r["item_id"] for r in reqs],
        "n_items": n,
        "expected_requests": n,
        "maximum_requests": max_requests,
        "requests": reqs,
        "estimated_tokens": exp_tokens,
        "pessimistic_tokens": pess_tokens,
        "expected_usd": exp_tokens * price / 1e9,
        "pessimistic_usd": pess_tokens * price / 1e9,
        "maximum_pessimistic_usd_with_retries": max_pess_tokens * price / 1e9,
        "price_nano_usd_per_input_token": price,
        "hard_budget_proposal_usd": round(
            math.ceil(max_pess_tokens * price / 1e9 * HARD_BUDGET_MULTIPLIER * 100) / 100, 2
        ),
        "decision_thresholds_unchanged_from_c052": {
            "positive": c052p.POSITIVE,
            "negative": c052p.NEGATIVE,
        },
    }
    plan["plan_fingerprint"] = sha256(canonical_json(plan))
    return plan
