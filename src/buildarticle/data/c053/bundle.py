# ruff: noqa: E501
"""Self-contained C0.5.3 review bundle and its independent validator.

The validator reads only the ZIP (no repository, database or network) so a reviewer can repeat
every consistency check. It never accepts a bundle that contains V4 predictions without a
recorded paid execution, a non-blind review file, or credential-like text.
"""

import hashlib
import json
import re
import sqlite3
import zipfile
from pathlib import Path
from typing import Any

from buildarticle.data.c052 import protocol as p
from buildarticle.data.c052.bundle import csv_bytes, json_bytes, manifest_hashes, read_csv_text
from buildarticle.data.c052.taxonomy import Taxonomy
from buildarticle.data.c053 import state as st
from buildarticle.data.identity.canonicalization import canonical_json, sha256

ROOT = "m1_1_c053_REVIEW_BUNDLE"
REQUIRED = (
    "README_FIRST.md",
    "experiment_manifest.json",
    "taxonomy_hierarchy.json",
    "spacy_model_manifest.json",
    "spacy_analysis_items.jsonl",
    "state_payload_examples.jsonl",
    "master_item_comparison.csv",
    "slam_events.csv",
    "staple_items.csv",
    "blind_human_review.csv",
    "discovery_candidates.csv",
    "metrics.json",
    "jev_request_response_sanitized.jsonl",
    "budget_report.md",
    "report.md",
)
MASTER_REQUIRED = (
    "item_alias",
    "canonical_item_hash",
    "dataset",
    "track",
    "source_language",
    "target_language",
    "exercise_type",
    "v3_status",
    "v3_domains",
    "v3_subdomains",
    "v3_all_tags",
    "spacy_analysis_status",
    "spacy_source_signals",
    "spacy_target_signals",
    "spacy_pipeline_versions",
    "v4_status",
    "v4_domains",
    "v4_subdomains",
    "v4_all_tags",
    "classification_changed",
    "domain_agreement",
    "subdomain_agreement",
    "abstention_transition",
    "review_status",
)
V4_ABSENT = {"pending_paid_execution", "not_run", "incomplete_not_executed"}
V4_STATUSES = {"classified", "ambiguous_requires_review", "out_of_taxonomy"}
ANALYSIS_FIELDS = (
    "language",
    "text_role",
    "raw_text",
    "normalized_text",
    "tokens",
    "analysis_status",
    "pipeline",
    "analysis_sha256",
)


def assemble(files: dict[str, bytes], target: Path) -> str:
    target.parent.mkdir(parents=True, exist_ok=True)
    temp = target.with_suffix(".tmp")
    with zipfile.ZipFile(temp, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        for name in sorted(files):
            info = zipfile.ZipInfo(f"{ROOT}/{name}", date_time=(2026, 11, 23, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o644 << 16
            z.writestr(info, files[name])
    temp.replace(target)
    return hashlib.sha256(target.read_bytes()).hexdigest()


def jsonl_bytes(records: list[dict[str, Any]]) -> bytes:
    if not records:
        return b""
    return (
        "\n".join(json.dumps(r, ensure_ascii=False, sort_keys=True) for r in records) + "\n"
    ).encode("utf-8")


def analysis_records(
    analyses: dict[str, dict[str, dict[str, Any]]], aliases: dict[str, str]
) -> list[dict[str, Any]]:
    rows = []
    for key in sorted(analyses, key=lambda k: aliases[k]):
        for role in ("source_prompt", "target_reference"):
            rows.append({"item_alias": aliases[key], **analyses[key][role]})
    return rows


def payload_examples(
    sample: dict[str, Any],
    states: dict[str, dict[str, Any]],
    items: dict[str, Any],
    aliases: dict[str, str],
    tax: Taxonomy,
    full_requests: int = 2,
) -> list[dict[str, Any]]:
    chosen: dict[str, str] = {}
    for r in sorted(sample["items"], key=lambda r: sha256(f"c053-example|{r['item_hash']}")):
        chosen.setdefault(f"{r['track']}|{r['v3_status']}", r["item_hash"])
    out = []
    for n, key in enumerate(sorted(chosen.values(), key=lambda k: aliases[k])):
        v4 = states[key]
        v3 = st.v3_view(v4)
        w3, w4 = p.domain_request(v3, tax, key), st.domain_request(v4, tax, key)
        st.assert_controlled(w3, w4)
        record: dict[str, Any] = {
            "record_type": "dry_run_v4_state_example",
            "note": "Exact state that would be sent; NO request was sent and no response exists.",
            "item_alias": aliases[key],
            "dataset": items[key].dataset.upper(),
            "track": items[key].track,
            "fields_added_in_v4_state": [st.NEW_FIELD],
            "v3_state": v3,
            "v4_state": v4,
            "questions_identical_to_v3": True,
            "domain_request_bytes": {"v3": len(w3), "v4": len(w4)},
            "domain_request_sha256": {
                "v3": sha256(w3.decode("utf-8")),
                "v4": sha256(w4.decode("utf-8")),
            },
            "model": p.MODEL,
            "protocol": st.PROTOCOL_V4,
        }
        if n < full_requests:
            record["v4_domain_request_full"] = json.loads(w4)
        out.append(record)
    return out


def live_records(
    db: sqlite3.Connection,
    states: dict[str, dict[str, Any]],
    aliases: dict[str, str],
    tax: Taxonomy,
) -> list[dict[str, Any]]:
    """Sanitized real request/response pairs (only after an authorized run)."""
    rows = db.execute(
        "SELECT * FROM c053_requests WHERE status='success' ORDER BY request_key"
    ).fetchall()
    records = []
    for row in rows:
        key = row["item_hash"]
        state = states[key]
        if row["stage"] == "domain":
            wire = st.domain_request(state, tax, key)
        else:
            first = db.execute(
                "SELECT response_json FROM c053_requests WHERE item_hash=? AND stage='domain' AND status='success'",
                (key,),
            ).fetchone()
            parsed = p.parse_response(
                first["response_json"].encode("utf-8"), st.domain_request(state, tax, key)
            )
            _, affirmed = p.stage1(tax, p.target_language(state), parsed.answers)
            wire = st.subdomain_request(state, tax, key, affirmed)
        if sha256(wire.decode("utf-8")) != row["request_sha256"]:
            raise ValueError("rebuilt request differs from the stored request")
        records.append(
            {
                "record_type": "live_request_response",
                "item_alias": aliases[key],
                "protocol_version": row["protocol"],
                "stage": row["stage"],
                "model": p.MODEL,
                "request_sha256": row["request_sha256"],
                "response_sha256": row["response_sha256"],
                "provider_request_id": row["provider_request_id"],
                "usage": {
                    "input_tokens": row["input_tokens"],
                    "output_tokens": row["output_tokens"],
                },
                "billed_usd": row["billed_nano_usd"] / 1e9,
                "request_state_only": json.loads(wire)["state"],
                "response": json.loads(row["response_json"]),
            }
        )
    return records


# --------------------------------------------------------------------------------- validator


def validate(
    zip_path: Path, secrets: list[str], taxonomy: Taxonomy | None = None
) -> dict[str, Any]:
    problems: list[str] = []
    checks: dict[str, Any] = {}
    with zipfile.ZipFile(zip_path) as z:
        if z.testzip() is not None:
            problems.append("corrupt member")
        names = {n.split("/", 1)[1] for n in z.namelist() if "/" in n}
        if any(not n.startswith(ROOT + "/") for n in z.namelist()):
            problems.append("member outside the bundle root")
        missing = [f for f in REQUIRED if f not in names]
        if missing:
            return {"ok": False, "problems": [f"missing files: {missing}"], "checks": checks}
        data = {n: z.read(f"{ROOT}/{n}") for n in sorted(names)}  # required files + extras
    parsed: dict[str, Any] = {}
    for name, blob in data.items():
        try:
            text = blob.decode("utf-8")
            if name.endswith(".csv"):
                parsed[name] = read_csv_text(blob)
            elif name.endswith(".jsonl"):
                parsed[name] = [json.loads(line) for line in text.splitlines() if line.strip()]
            elif name.endswith(".json"):
                parsed[name] = json.loads(text)
        except (UnicodeDecodeError, ValueError) as error:
            problems.append(f"cannot parse {name}: {error}")
    if problems:
        return {"ok": False, "problems": problems, "checks": checks}
    master = parsed["master_item_comparison.csv"]
    events = parsed["slam_events.csv"]
    staple = parsed["staple_items.csv"]
    blind = parsed["blind_human_review.csv"]
    analysis = parsed["spacy_analysis_items.jsonl"]
    examples = parsed["state_payload_examples.jsonl"]
    live = parsed["jev_request_response_sanitized.jsonl"]
    metrics = parsed["metrics.json"]
    manifest = parsed["experiment_manifest.json"]
    spacy_manifest = parsed["spacy_model_manifest.json"]
    # --- master
    if any(c not in master[0] for c in MASTER_REQUIRED):
        problems.append("master file lacks required columns")
    aliases = [r["item_alias"] for r in master]
    hashes = [(r["dataset"], r["canonical_item_hash"]) for r in master]
    if len(aliases) != len(set(aliases)) or len(hashes) != len(set(hashes)):
        problems.append("duplicate alias or canonical hash in master")
    if any(not re.fullmatch(r"[0-9a-f]{64}", r["canonical_item_hash"]) for r in master):
        problems.append("malformed canonical hash")
    slam_master = [r for r in master if r["dataset"] == "SLAM"]
    staple_master = [r for r in master if r["dataset"] == "STAPLE"]
    if len(staple_master) != len(staple) or {r["item_alias"] for r in staple_master} != {
        r["item_alias"] for r in staple
    }:
        problems.append("STAPLE rows differ between master and staple_items")
    if not {e["item_alias"] for e in events if e["item_alias"]} <= {
        r["item_alias"] for r in slam_master
    }:
        problems.append("slam_events references an item missing from master")
    if len(events) != manifest["counts"]["slam_events"]:
        problems.append("event count differs from the manifest")
    if len(master) != manifest["counts"]["items"]:
        problems.append("item count differs from the manifest")
    # --- thresholds and protocol identity
    th = manifest["thresholds"]
    if (th["positive"], th["negative"], th["choice_candidate"], th["max_candidates"]) != (
        0.70,
        0.30,
        0.15,
        3,
    ):
        problems.append("thresholds differ from the frozen V3 rules")
    if manifest["annotation_protocol_v4"] != st.PROTOCOL_V4 or manifest["model"] != "jev-1.14.0":
        problems.append("protocol or model identity mismatch")
    if (
        taxonomy is not None
        and parsed["taxonomy_hierarchy.json"]["taxonomy_version"] != taxonomy.taxonomy_version
    ):
        problems.append("taxonomy version mismatch")
    # --- spaCy manifest and analysis items
    for lang, info in spacy_manifest["languages"].items():
        if (
            not info["available"]
            or not info["has_trained_dependency_parser"]
            or "parser" not in info["components_loaded"]
        ):
            problems.append(f"spaCy pipeline for {lang} is not a trained parser")
    by_key: dict[tuple[str, str], dict[str, Any]] = {}
    for a in analysis:
        if any(f not in a for f in ANALYSIS_FIELDS):
            problems.append("analysis record lacks required fields")
            break
        body = {k: v for k, v in a.items() if k not in {"analysis_sha256", "item_alias"}}
        if sha256(canonical_json(body)) != a["analysis_sha256"]:
            problems.append(f"analysis hash mismatch for {a['item_alias']}/{a['text_role']}")
        if any(a["normalized_text"][t["start"] : t["end"]] != t["text"] for t in a["tokens"]):
            problems.append(
                f"token offsets do not match text for {a['item_alias']}/{a['text_role']}"
            )
        by_key[(a["item_alias"], a["text_role"])] = a
    if len(by_key) != len(analysis) or len(analysis) != 2 * len(master):
        problems.append("analysis records are not exactly two roles per master item")
    for r in staple_master:
        target = by_key.get((r["item_alias"], "target_reference"))
        if target is None or target["text_construction"] != "designated_accepted_translation":
            problems.append(
                f"STAPLE target analysis is not the designated reference: {r['item_alias']}"
            )
    if any(str(r["other_accepted_translations_analysed"]) != "False" for r in staple):
        problems.append("a STAPLE accepted translation beyond the designated one was analysed")
    # --- V4 honesty
    status = metrics["execution_status"]
    absent = [r for r in master if r["v4_status"] in V4_ABSENT]
    if status == "PENDING":
        if len(absent) != len(master):
            problems.append("PENDING bundle contains V4 results")
        if live:
            problems.append("PENDING bundle contains live Jev records")
        if any(r["v4_all_tags"] or r["v4_scores"] for r in master):
            problems.append("PENDING bundle contains V4 tags or scores")
        if metrics["paired_v3_v4"]["status"] != "PENDING":
            problems.append("paired comparison is not marked PENDING")
        if "NOT_AUTHORIZED" not in data["budget_report.md"].decode("utf-8"):
            problems.append("budget report does not state the authorization status")
    else:
        if not any(r.get("record_type") == "live_request_response" for r in live):
            problems.append("executed bundle without live request/response records")
        known = (taxonomy.subject_ids | taxonomy.domain_ids) if taxonomy else set()
        for r in master:
            if r["v4_status"] not in V4_STATUSES | V4_ABSENT:
                problems.append(f"unknown V4 status {r['v4_status']}")
            for tag in json.loads(r["v4_all_tags"] or "[]") + json.loads(r["v4_domains"] or "[]"):
                if known and tag not in known:
                    problems.append(f"unknown V4 tag {tag}")
        completed = sum(r["v4_status"] in V4_STATUSES for r in master)
        if completed != metrics["paired_v3_v4"]["paired_items_with_v4"]:
            problems.append("completed V4 items differ from the metrics")
        keys = [
            (x["item_alias"], x["stage"])
            for x in live
            if x.get("record_type") == "live_request_response"
        ]
        if len(keys) != len(set(keys)):
            problems.append("an item/stage was billed twice in the sanitized records")
    # --- examples
    for e in examples:
        if (
            st.NEW_FIELD not in e["v4_state"]
            or st.NEW_FIELD in e["v3_state"]
            or not e["questions_identical_to_v3"]
        ):
            problems.append("state example breaks the V3/V4 control")
        if st.leaks(e["v4_state"]):
            problems.append("state example contains outcome/identity-like keys")
    # --- blind file
    blind_cols = tuple(blind[0].keys()) if blind else ()
    expected = (
        "blind_review_id",
        "source_language",
        "target_language",
        "learner_activity",
        "prompt",
        "target_reference",
        "accepted_translation_count",
        "human_domain_ids",
        "human_subdomain_ids",
        "human_out_of_taxonomy_yes_no",
        "human_uncertainty_or_abstention",
        "reviewer_comments",
    )
    if blind_cols != expected:
        problems.append("blind file has unexpected columns")
    else:
        if any(
            r[c]
            for r in blind
            for c in expected
            if c.startswith("human_") or c == "reviewer_comments"
        ):
            problems.append("blind file has non-empty human fields")
    blind_text = data["blind_human_review.csv"].decode("utf-8")
    if taxonomy is not None and any(
        s in blind_text for s in taxonomy.subject_ids | taxonomy.domain_ids
    ):
        problems.append("blind file contains taxonomy ids")
    if re.search(r"(?i)noul|\bscore|v3_|v4_|spacy|Tense=|VerbForm|linguistic_analysis", blind_text):
        problems.append("blind file contains model-output vocabulary")
    if {r["blind_review_id"] for r in blind} != {
        r["blind_review_id"] for r in master if r["blind_review_id"]
    }:
        problems.append("blind IDs do not reconcile with master")
    # --- secrets
    everything = b"\n".join(data.values()).decode("utf-8")
    for secret in secrets:
        if secret and secret in everything:
            problems.append("a secret value appears in the bundle")
    if re.search(r"JEV_API_KEY\s*=|Bearer\s+[A-Za-z0-9._-]{16,}|sk-[A-Za-z0-9]{20,}", everything):
        problems.append("credential-like text found")
    for name, digest in manifest["files_sha256"].items():
        if hashlib.sha256(data[name]).hexdigest() != digest:
            problems.append(f"hash mismatch for {name}")
    checks.update(
        {
            "files": len(REQUIRED),
            "master_rows": len(master),
            "slam_items": len(slam_master),
            "staple_items": len(staple_master),
            "slam_events": len(events),
            "analysis_records": len(analysis),
            "state_examples": len(examples),
            "blind_rows": len(blind),
            "live_records": len(live),
            "execution_status": status,
            "spacy_languages": sorted(spacy_manifest["languages"]),
        }
    )
    return {"ok": not problems, "problems": problems, "checks": checks}


__all__ = [
    "REQUIRED",
    "ROOT",
    "assemble",
    "csv_bytes",
    "json_bytes",
    "manifest_hashes",
    "read_csv_text",
    "validate",
]
