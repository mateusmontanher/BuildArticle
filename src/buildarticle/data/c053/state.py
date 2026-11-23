"""V4 request construction: the frozen V3 protocol plus ONE new state field.

The independent variable of Gate C0.5.3 is the machine-inferred ``linguistic_analysis`` field.
Question wording, option order, taxonomy snapshot, thresholds and decision rules are the very same
functions used by V3 (``buildarticle.data.c052.protocol``); nothing is re-implemented here, so a
V4 request differs from its V3 twin only inside ``state``. ``assert_controlled`` proves it.

System One accepts only ``model``, ``state`` and ``questions``; no ``context`` field exists.
"""

import json
import re
from typing import Any

from buildarticle.data.c052 import protocol as p
from buildarticle.data.c052.taxonomy import TAXONOMY_VERSION, Taxonomy
from buildarticle.data.c053 import linguistics as lg
from buildarticle.data.label_cache import Versions

PROTOCOL_V4 = "c0.5.3-jev-hier-spacy-state-v4"
NEW_FIELD = "linguistic_analysis"
FORBIDDEN_KEYS = re.compile(
    r"(student|learner_id|user_id|outcome|y_error|y_exercise|correct|incorrect|response_time|"
    r"timestamp|session|history|label|score|api_key|token_count)",
    re.IGNORECASE,
)


def versions(fingerprint: str) -> Versions:
    """Cache identity: taxonomy + protocol + the analysis stack (a new model is a new key)."""
    return Versions(TAXONOMY_VERSION, f"{PROTOCOL_V4}@{fingerprint[:16]}")


def build_state(
    payload: str,
    dataset: str,
    analyses: dict[str, dict[str, Any]],
    fingerprint: str,
) -> dict[str, Any]:
    state = p.evidence_state(payload, dataset)  # type: ignore[arg-type]
    state[NEW_FIELD] = lg.jev_analysis(analyses, fingerprint)
    return state


def v3_view(state: dict[str, Any]) -> dict[str, Any]:
    return {k: v for k, v in state.items() if k != NEW_FIELD}


def domain_request(state: dict[str, Any], tax: Taxonomy, item_hash: str) -> bytes:
    return p.domain_request(state, tax, item_hash)


def subdomain_request(
    state: dict[str, Any], tax: Taxonomy, item_hash: str, domains: list[str]
) -> bytes:
    return p.subdomain_request(state, tax, item_hash, domains)


def assert_controlled(v3_wire: bytes, v4_wire: bytes) -> None:
    """V4 differs from V3 only by the new state field (model, questions and order identical)."""
    a, b = json.loads(v3_wire), json.loads(v4_wire)
    if a["model"] != b["model"]:
        raise ValueError("model differs between V3 and V4")
    if list(a["questions"]) != list(b["questions"]) or a["questions"] != b["questions"]:
        raise ValueError("questions (wording, options or order) differ between V3 and V4")
    if NEW_FIELD not in b["state"] or NEW_FIELD in a["state"]:
        raise ValueError("the linguistic analysis must be present in V4 and absent in V3")
    if v3_view(b["state"]) != a["state"]:
        raise ValueError("the original evidence differs between V3 and V4")
    if list(b["state"])[-1] != NEW_FIELD:
        raise ValueError("the new field must be appended after the original evidence")
    if set(a) != {"model", "state", "questions"} or set(b) != {"model", "state", "questions"}:
        raise ValueError("unsupported top-level field")


def leaks(state: dict[str, Any]) -> list[str]:
    """Names of keys that could carry outcomes, identities or history (must be empty)."""
    found: list[str] = []

    def walk(value: Any, path: str) -> None:
        if isinstance(value, dict):
            for key, inner in value.items():
                if FORBIDDEN_KEYS.search(str(key)):
                    found.append(f"{path}/{key}")
                walk(inner, f"{path}/{key}")
        elif isinstance(value, list):
            for index, inner in enumerate(value):
                walk(inner, f"{path}[{index}]")

    walk(state, "state")
    return found
