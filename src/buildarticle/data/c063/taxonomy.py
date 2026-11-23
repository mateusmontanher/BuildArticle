"""Build, freeze and render the presence-based taxonomy ``linguistic-presence-c063-v1`` (C0.6.3).

The original ``pedagogical-hierarchical-c0.5.2-v1`` JSON is read-only input: it is never rewritten.
"""

import csv
import hashlib
import json
from pathlib import Path
from typing import Any

from buildarticle.data.c052.taxonomy import Taxonomy
from buildarticle.data.c06 import protocol as c06p
from buildarticle.data.c063 import definitions as defs

PRESENCE_VERSION = "linguistic-presence-c063-v1"
OLD_VERSION = "pedagogical-hierarchical-c0.5.2-v1"
ROOT = Path(__file__).resolve().parents[4]
OLD_PATH = ROOT / "data/taxonomy" / f"{OLD_VERSION}.json"
PRESENCE_PATH = ROOT / "data/taxonomy" / f"{PRESENCE_VERSION}.json"
DELTA_PATH = ROOT / "data/taxonomy" / "linguistic-presence-c063-v1.delta38.csv"

SCOPE_NOTE = (
    "Observable linguistic contents of sentence-level exercises. The target-language reference is the "
    "evidence: a subject applies only when the target reference realises it. The source prompt is context "
    "for interpretation and never proves a target construction. Out of scope by design: topical "
    "vocabulary of concrete nouns/adjectives, orthography and diacritics, pronunciation and listening. "
    "If no subject applies, the exercise has no taxonomy content (`none`). The hierarchy organises the "
    "labels; it never removes a candidate subject."
)
STATUS_NOTE = (
    "Provisional design hypothesis, NOT validated by a linguistics expert. The 38 subject IDs, 11 domains "
    "and applicable languages are inherited unchanged from pedagogical-hierarchical-c0.5.2-v1; only the "
    "meaning of each label changed (observable realization instead of learning target)."
)


def file_sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def normalized_sha256(path: Path) -> str:
    """Platform-neutral fingerprint: SHA-256 of the file with CRLF folded to LF (the repo stores LF)."""
    return hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def build() -> dict[str, Any]:
    old = Taxonomy.read(OLD_PATH)
    if old.taxonomy_version != OLD_VERSION:
        raise ValueError("unexpected old taxonomy version")
    if set(defs.PRESENCE) != old.subject_ids:
        raise ValueError(
            f"presence definitions must cover exactly the 38 subject IDs; "
            f"missing={sorted(old.subject_ids - set(defs.PRESENCE))} "
            f"extra={sorted(set(defs.PRESENCE) - old.subject_ids)}"
        )
    domains: list[dict[str, Any]] = []
    for d in old.domains:
        dp = defs.DOMAIN_PRESENCE[d.domain_id]
        subs: list[dict[str, Any]] = []
        for s in d.subdomains:
            p = defs.PRESENCE[s.subject_id]
            subs.append(
                {
                    "subject_id": s.subject_id,
                    "domain_id": d.domain_id,
                    "name": s.name,
                    "old_definition": s.definition,
                    "presence_definition": p["presence_definition"],
                    "applicable_languages": list(s.applicable_languages),
                    "linguistic_scope": s.linguistic_scope,
                    "positive_evidence_rule": p["positive_evidence_rule"],
                    "negative_evidence_rule": p["negative_evidence_rule"],
                    "source_prompt_role": p["source_prompt_role"],
                    "target_reference_role": p["target_reference_role"],
                    "positive_examples": [*s.positive_examples, *p["add_positive_examples"]],
                    "negative_examples": [*s.negative_examples, *p["add_negative_examples"]],
                    "old_inclusion_rules": list(s.inclusion_rules),
                    "old_exclusion_rules": list(s.exclusion_rules),
                    "change_rationale": p["change_rationale"],
                    "representability_status": p["representability_status"],
                    "decision_note": p["decision_note"],
                }
            )
        domains.append(
            {
                "domain_id": d.domain_id,
                "name": dp["name"],
                "old_definition": d.definition,
                "presence_definition": dp["definition"],
                "applicable_languages": list(d.applicable_languages),
                "subdomains": subs,
            }
        )
    return {
        "taxonomy_version": PRESENCE_VERSION,
        "derived_from": OLD_VERSION,
        "derived_from_sha256": file_sha256(OLD_PATH),
        "validation_status": "provisional_not_expert_validated",
        "status_note": STATUS_NOTE,
        "scope_note": SCOPE_NOTE,
        "languages": list(old.languages),
        "domains": domains,
    }


def write(path: Path = PRESENCE_PATH) -> str:
    """Write the taxonomy deterministically; refuse to overwrite a different frozen file."""
    text = json.dumps(build(), indent=2, ensure_ascii=False) + "\n"
    if path.exists() and path.read_text(encoding="utf-8") != text:
        raise FileExistsError(f"{path} is frozen and differs from the regenerated taxonomy")
    path.write_text(text, encoding="utf-8")
    return file_sha256(path)


def load(path: Path = PRESENCE_PATH) -> dict[str, Any]:
    data: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
    if data["taxonomy_version"] != PRESENCE_VERSION:
        raise ValueError("unexpected presence taxonomy version")
    return data


def subject_ids(tax: dict[str, Any]) -> frozenset[str]:
    return frozenset(s["subject_id"] for d in tax["domains"] for s in d["subdomains"])


def render_presence(tax: dict[str, Any]) -> str:
    """Worker-facing view of the presence taxonomy (same layout family as the old view)."""
    n_sub = sum(len(d["subdomains"]) for d in tax["domains"])
    out = [
        f"# Frozen taxonomy `{tax['taxonomy_version']}` ({len(tax['domains'])} domains, {n_sub} subdomains)",
        "",
        f"Scope note: {tax['scope_note']}",
        "",
        "Labels you may assign are the **subdomain IDs** only (`domain.subdomain`).",
        "",
    ]
    for d in tax["domains"]:
        out += [f"## Domain `{d['domain_id']}` — {d['name']}", d["presence_definition"], ""]
        for s in d["subdomains"]:
            out += [
                f"### `{s['subject_id']}` — {s['name']}",
                f"- Present when: {s['presence_definition']}",
                f"- Language scope: {s['linguistic_scope']}",
                f"- Assign when: {s['positive_evidence_rule']}",
                f"- Do NOT assign when: {s['negative_evidence_rule']}",
                f"- Positive examples: {' | '.join(s['positive_examples'])}",
                f"- Negative examples: {' | '.join(s['negative_examples'])}",
                "",
            ]
    return "\n".join(out)


def render_old() -> str:
    return c06p.render_taxonomy(Taxonomy.read(OLD_PATH))


def write_delta(tax: dict[str, Any], path: Path = DELTA_PATH) -> None:
    cols = [
        "subject_id",
        "domain_id",
        "old_definition",
        "presence_definition",
        "applicable_languages",
        "positive_evidence_rule",
        "negative_evidence_rule",
        "source_prompt_role",
        "target_reference_role",
        "positive_examples",
        "negative_examples",
        "old_inclusion_rules",
        "old_exclusion_rules",
        "change_rationale",
        "representability_status",
        "decision_note",
    ]
    with path.open("w", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(cols)
        for d in tax["domains"]:
            for s in d["subdomains"]:
                w.writerow([" | ".join(s[c]) if isinstance(s[c], list) else s[c] for c in cols])


def status_counts(tax: dict[str, Any]) -> dict[str, int]:
    counts: dict[str, int] = {}
    for d in tax["domains"]:
        for s in d["subdomains"]:
            counts[s["representability_status"]] = counts.get(s["representability_status"], 0) + 1
    return counts
