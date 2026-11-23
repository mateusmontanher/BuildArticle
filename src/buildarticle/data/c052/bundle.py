# ruff: noqa: E501
"""Single self-contained review bundle for C0.5.2, plus its independent validator."""

import csv
import hashlib
import io
import json
import re
import sqlite3
import zipfile
from pathlib import Path
from typing import Any

from buildarticle.data import jev_adapter as jev
from buildarticle.data.c052 import executor as ex
from buildarticle.data.c052 import protocol as p
from buildarticle.data.c052.export import PENDING, has_ledger
from buildarticle.data.c052.taxonomy import Taxonomy
from buildarticle.data.identity.canonicalization import canonical_json, sha256

ROOT = "m1_1_c052_REVIEW_BUNDLE"
REQUIRED = (
    "README_FIRST.md",
    "master_item_comparison.csv",
    "slam_events.csv",
    "staple_items.csv",
    "blind_human_review.csv",
    "taxonomy_hierarchy.json",
    "taxonomy_crosswalk.json",
    "discovery_candidates.csv",
    "jev_request_response_sanitized.jsonl",
    "metrics.json",
    "experiment_manifest.json",
    "report.md",
)
BLIND_COLUMNS = (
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
DECISION_RULES = (
    "Choice proposes: top domain plus every domain with probability >= 0.15 (max 3). Noul verifies: "
    ">= 0.70 affirms, <= 0.30 rejects, between = uncertain. Only affirmed candidate domains go to "
    "stage 2, which repeats the rule for subdomains. classified = at least one validated subdomain; "
    "out_of_taxonomy = every domain (or every subdomain of the affirmed domain) rejected while "
    "any_competency >= 0.70; any uncertainty, Choice/Noul disagreement or no competency signal = "
    "ambiguous_requires_review. insufficient_source_evidence is decided by C0 identity before any "
    "request. Scores are not calibrated probabilities of pedagogical correctness."
)


def csv_bytes(rows: list[dict[str, Any]], fields: tuple[str, ...] | None = None) -> bytes:
    names = fields or tuple(dict.fromkeys(k for r in rows for k in r))
    buffer = io.StringIO(newline="")
    writer = csv.DictWriter(buffer, fieldnames=names, extrasaction="ignore", lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    return buffer.getvalue().encode("utf-8")


def json_bytes(value: Any) -> bytes:
    return (json.dumps(value, indent=2, ensure_ascii=False, sort_keys=True) + "\n").encode("utf-8")


def slam_event_rows(built: dict[str, Any], cohort: dict[str, Any]) -> list[dict[str, Any]]:
    by_hash = {r["canonical_item_hash"]: r for r in built["master"] if r["dataset"] == "SLAM"}
    rows = []
    for e in sorted(
        cohort["events"], key=lambda e: (e["student_alias"], e["day_relative"], e["sequence_index"])
    ):
        m = by_hash.get(e["canonical_item_hash"])
        rows.append(
            {
                "student_alias": e["student_alias"],
                "track": e["track"],
                "day_relative": e["day_relative"],
                "sequence_index": e["sequence_index"],
                "session_index": e["session_index"],
                "event_id_alias": e["event_id_alias"],
                "source_exercise_id_alias": e["source_exercise_id_alias"],
                "item_alias": m["item_alias"] if m else None,
                "canonical_item_hash": e["canonical_item_hash"],
                "exercise_type": e["exercise_type"],
                "mapping_status": e["mapping_status"],
                "evidence_excerpt": m["prompt"] if m else None,
                "plan_selected": bool(m and m["plan_selected"]),
                "v1_status": m["v1_status"] if m else "insufficient_source_evidence",
                "v1_tags": m["v1_tags"] if m else "[]",
                "v1_operational_subject": m["v1_operational_subject"] if m else None,
                "v2_status": m["v2_status"] if m else "insufficient_source_evidence",
                "v2_tags": m["v2_tags"] if m else "[]",
                "v2_operational_subject": m["v2_operational_subject"] if m else None,
                "v3_status": m["v3_status"] if m else "insufficient_source_evidence",
                "v3_domains": m["v3_domains"] if m else "[]",
                "v3_subdomains": m["v3_subdomains"] if m else "[]",
                "all_tags": m["v3_subdomains"] if m else "[]",
                "offline_training_subject_p1_leaf": m["v3_operational_p1_leaf"] if m else None,
                "offline_training_subject_p2_domain": m["v3_operational_p2_domain"] if m else None,
                "offline_training_subject_p3_domain_dominance": (
                    m["v3_operational_p3_domain_dominance"] if m else None
                ),
                "y_exercise_descriptive_only": e["y_exercise"],
                "response_time": e["response_time"],
                "taxonomy_version": "pedagogical-hierarchical-c0.5.2-v1",
                "annotation_protocol_version": p.PROTOCOL_V3,
            }
        )
    return rows


def staple_rows(built: dict[str, Any], staple: list[dict[str, Any]]) -> list[dict[str, Any]]:
    master = {r["canonical_item_hash"]: r for r in built["master"] if r["dataset"] == "STAPLE"}
    rows = []
    for x in sorted(staple, key=lambda s: master[s["canonical_item_hash"]]["item_alias"]):
        m = master[x["canonical_item_hash"]]
        rows.append(
            {
                "item_alias": m["item_alias"],
                "exercise_id": f"staple:en_pt:{x['source_native_id']}",
                "canonical_item_hash": x["canonical_item_hash"],
                "prompt": m["prompt"],
                "accepted_translation_count": x["accepted_translation_count"],
                "reference_examples_sent_to_jev": m["reference_shown_to_jev"],
                "sampling_group": x["sampling_group"],
                "surface_cues_for_sampling_only": json.dumps(x["surface_cues"]),
                "partition": x["partition"],
                "source_file": x["source_file"],
                "source_line": x["source_line"],
                "evidence_used": x["evidence_used"],
                "blind_gold_provenance": x["blind_gold_provenance"],
                "plan_selected": m["plan_selected"],
                "v3_status": m["v3_status"],
                "v3_domains": m["v3_domains"],
                "v3_subdomains": m["v3_subdomains"],
                "v3_scores": m["v3_scores"],
                "v3_reason": m["v3_reason"],
                "v3_out_of_taxonomy_level": m["v3_out_of_taxonomy_level"],
                "retrievable_by_subdomain": bool(json.loads(m["v3_subdomains"])),
                "human_review_status": m["human_review_status"],
                "blind_review_id": m["blind_review_id"],
            }
        )
    return rows


def discovery_rows(metrics: dict[str, Any]) -> list[dict[str, Any]]:
    result = metrics["C_discovery"]
    items = {i["item_alias"]: i for i in metrics["_discovery_items"]}
    owner: dict[str, dict[str, Any]] = {}
    for c in result["clusters"]:
        for a in c["members"]:
            owner[a] = c
    rows = []
    for alias, i in sorted(items.items()):
        c = owner.get(alias)
        rows.append(
            {
                "item_alias": alias,
                "dataset": i["dataset"],
                "track": i["track"],
                "language_direction": f"{i['source_language']}>{i['target_language']}",
                "prompt": i["prompt"],
                "parent_domain_hint": i["parent_domain"],
                "cluster_assignment": c["candidate_id"] if c else "noise_or_unclustered",
                "review_status": c["review_status"] if c else "not_clustered",
                "proposed_parent_domain": c["proposed_parent_domain"] if c else None,
                "candidate_definition": c["candidate_definition"] if c else None,
                "cluster_stability": c["stability"] if c else None,
                "topical_cluster_risk": c["topical_cluster_risk"] if c else None,
                "source_datasets": json.dumps(c["source_datasets"]) if c else None,
            }
        )
    return rows


def request_records(
    db: sqlite3.Connection,
    tax: Taxonomy,
    old_tax: jev.Taxonomy,
    built: dict[str, Any],
    payloads: dict[str, str],
    executed: bool,
    plan: dict[str, Any],
) -> list[dict[str, Any]]:
    """Real sanitized request/response pairs when executed; labelled dry-run payloads otherwise."""
    from buildarticle.data import c051_protocol as v2

    alias = {
        r["canonical_item_hash"]: (r["item_alias"], r["dataset"].lower()) for r in built["master"]
    }
    records: list[dict[str, Any]] = []
    if not (executed and has_ledger(db)):
        samples = [b for b in plan["blocks"] if b["tier"] == "staple"][:3]
        samples += [b for b in plan["blocks"] if b["tier"] == "anchor"][:3]
        for b in samples:
            key = b["item_hash"]
            dataset = alias[key][1]
            state = p.evidence_state(payloads[key], dataset)
            bodies = {
                "v3/domain (exact)": p.domain_request(state, tax, key),
                "v3/subdomain (ILLUSTRATIVE: assumes the first domain were affirmed)": p.subdomain_request(
                    state, tax, key, [tax.domains_for(p.target_language(state))[0].domain_id]
                ),
            }
            if b["flat"]:
                bodies["flat ablation (exact)"] = p.flat_request(state, tax, key)
                bodies["v1 (cached baseline request, for reference)"] = jev.request_body(
                    payloads[key], old_tax
                )
                bodies["v2 (cached baseline request, for reference)"] = v2.request_body(
                    payloads[key], old_tax
                )
            for label, body in bodies.items():
                records.append(
                    {
                        "record_type": "dry_run_payload_sample",
                        "note": "No paid request was executed: this is the exact payload that would be sent. No response exists.",
                        "item_alias": alias[key][0],
                        "dataset": dataset.upper(),
                        "protocol_stage": label,
                        "taxonomy_version": tax.taxonomy_version,
                        "model": p.MODEL,
                        "request_sha256": sha256(body.decode("utf-8")),
                        "request": json.loads(body),
                        "response": None,
                        "local_decision_rules": DECISION_RULES,
                    }
                )
        return records
    seen: dict[tuple[str, str, str], int] = {}
    rows = db.execute(
        "SELECT * FROM c052_requests WHERE status='success' ORDER BY request_key"
    ).fetchall()
    for row in rows:
        key = row["item_hash"]
        name, dataset = alias[key]
        full_key = (dataset, row["protocol"], row["stage"])
        seen[full_key] = seen.get(full_key, 0) + 1
        record = {
            "record_type": "live_request_response",
            "item_alias": name,
            "dataset": dataset.upper(),
            "protocol_version": row["protocol"],
            "stage": row["stage"],
            "taxonomy_version": tax.taxonomy_version,
            "model": p.MODEL,
            "request_sha256": row["request_sha256"],
            "response_sha256": row["response_sha256"],
            "provider_request_id": row["provider_request_id"],
            "usage": {"input_tokens": row["input_tokens"], "output_tokens": row["output_tokens"]},
            "billed_usd": row["billed_nano_usd"] / 1e9,
            "response": json.loads(row["response_json"]),
        }
        if seen[full_key] <= 4:
            record["request"] = json.loads(_rebuild(db, row, tax, old_tax, payloads, dataset))
        else:
            record["request_omitted_note"] = (
                "same template as the full examples; reproducible from the sha256"
            )
        records.append(record)
    for key, (name, _) in sorted(alias.items(), key=lambda kv: kv[1]):
        for protocol in ("v3", "flat"):
            res = ex.result_row(db, key, protocol)
            if res:
                records.append(
                    {
                        "record_type": "local_decision_applied",
                        "item_alias": name,
                        "protocol": protocol,
                        "decision": res["decision"],
                        "local_decision_rules": DECISION_RULES,
                    }
                )
    return records


def _rebuild(
    db: sqlite3.Connection,
    row: sqlite3.Row,
    tax: Taxonomy,
    old_tax: jev.Taxonomy,
    payloads: dict[str, str],
    dataset: str,
) -> bytes:
    from buildarticle.data import c051_protocol as v2

    key, payload = row["item_hash"], payloads[row["item_hash"]]
    if row["protocol"] in (jev.PROTOCOL, v2.V2.protocol):
        wire = (jev.request_body if row["protocol"] == jev.PROTOCOL else v2.request_body)(
            payload, old_tax
        )
    else:
        state = p.evidence_state(payload, dataset)  # type: ignore[arg-type]
        if row["stage"] == "flat":
            wire = p.flat_request(state, tax, key)
        elif row["stage"] == "domain":
            wire = p.domain_request(state, tax, key)
        else:
            first_row = db.execute(
                "SELECT response_json FROM c052_requests WHERE item_hash=? AND protocol=? "
                "AND stage='domain' AND status='success'",
                (key, row["protocol"]),
            ).fetchone()
            first = p.parse_response(
                first_row["response_json"].encode("utf-8"), p.domain_request(state, tax, key)
            ).answers
            _, affirmed = p.stage1(tax, p.target_language(state), first)
            wire = p.subdomain_request(state, tax, key, affirmed)
    if sha256(wire.decode("utf-8")) != row["request_sha256"]:
        raise ValueError("rebuilt request differs from the stored request")
    return wire


# ------------------------------------------------------------------------------------------ zip


def assemble(files: dict[str, bytes], target: Path) -> str:
    target.parent.mkdir(parents=True, exist_ok=True)
    temp = target.with_suffix(".tmp")
    with zipfile.ZipFile(temp, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        for name in sorted(files):
            info = zipfile.ZipInfo(f"{ROOT}/{name}", date_time=(2026, 11, 22, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o644 << 16
            z.writestr(info, files[name])
    temp.replace(target)
    return hashlib.sha256(target.read_bytes()).hexdigest()


def read_csv_text(data: bytes) -> list[dict[str, str]]:
    return list(csv.DictReader(io.StringIO(data.decode("utf-8"), newline="")))


def validate(zip_path: Path, secrets: list[str], taxonomy: Taxonomy) -> dict[str, Any]:
    """Open the ZIP and check completeness, parseability, reconciliation, secrets and blindness."""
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
            problems.append(f"missing files: {missing}")
            return {"ok": False, "problems": problems, "checks": checks}
        data = {n: z.read(f"{ROOT}/{n}") for n in REQUIRED}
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
    metrics = parsed["metrics.json"]
    manifest = parsed["experiment_manifest.json"]
    # duplicates and hashes
    aliases = [r["item_alias"] for r in master]
    keys = [(r["dataset"], r["canonical_item_hash"]) for r in master]
    if len(aliases) != len(set(aliases)) or len(keys) != len(set(keys)):
        problems.append("duplicate item alias or canonical hash in the master file")
    if any(not re.fullmatch(r"[0-9a-f]{64}", r["canonical_item_hash"]) for r in master):
        problems.append("malformed canonical hash")
    master_staple = [r for r in master if r["dataset"] == "STAPLE"]
    master_slam = [r for r in master if r["dataset"] == "SLAM"]
    if len(master_staple) != len(staple):
        problems.append("STAPLE rows differ between master and staple_items")
    if {r["item_alias"] for r in master_staple} != {r["item_alias"] for r in staple}:
        problems.append("STAPLE aliases differ between master and staple_items")
    slam_aliases = {r["item_alias"] for r in master_slam}
    if not {e["item_alias"] for e in events if e["item_alias"]} <= slam_aliases:
        problems.append("slam_events references an item missing from the master file")
    if len(events) != manifest["cohort"]["events"]:
        problems.append("event count differs from the manifest")
    if metrics["A_semantic"]["v3"]["SLAM"]["items_total"] != len(master_slam):
        problems.append("metrics SLAM item count differs from the master file")
    if metrics["A_semantic"]["v3"]["STAPLE"]["items_total"] != len(staple):
        problems.append("metrics STAPLE item count differs from staple_items")
    student_ids = {e["student_alias"] for e in events}
    if (
        not all(re.fullmatch(r"c052-(en_es|fr_en)-\d\d", s) for s in student_ids)
        or len(student_ids) != manifest["cohort"]["students"]
    ):
        problems.append("student aliases are not the expected pseudonyms")
    # blind file
    if tuple(blind[0].keys() if blind else BLIND_COLUMNS) != BLIND_COLUMNS:
        problems.append("blind file has unexpected columns")
    else:
        for row in blind:
            if any(
                row[c] for c in BLIND_COLUMNS if c.startswith("human_") or c == "reviewer_comments"
            ):
                problems.append("blind file has non-empty human fields")
                break
    ids = taxonomy.subject_ids | taxonomy.domain_ids
    blind_text = data["blind_human_review.csv"].decode("utf-8")
    if re.search(r"\b[a-z_]+\.[a-z_]+\b", blind_text) and any(
        s in blind_text for s in taxonomy.subject_ids
    ):
        problems.append("blind file contains taxonomy subject IDs")
    if re.search(r"v1_|v2_|v3_|noul|score", blind_text, re.I) and any(
        t in blind_text.lower().split("\n", 1)[0] for t in ("v1_", "v2_", "v3_", "noul", "score")
    ):
        problems.append("blind header hints at protocol output")
    blind_ids = {r["blind_review_id"] for r in blind}
    master_blind = {r["blind_review_id"] for r in master if r["blind_review_id"]}
    if blind_ids != master_blind or len(blind_ids) != len(blind):
        problems.append("blind IDs do not reconcile with the master file")
    # secrets
    everything = b"\n".join(data.values()).decode("utf-8")
    for secret in secrets:
        if secret and secret in everything:
            problems.append("a secret value appears in the bundle")
    if re.search(r"JEV_API_KEY\s*=|Bearer\s+[A-Za-z0-9._-]{16,}|sk-[A-Za-z0-9]{20,}", everything):
        problems.append("credential-like text found")
    # taxonomy and crosswalk
    if parsed["taxonomy_hierarchy.json"]["taxonomy_version"] != taxonomy.taxonomy_version:
        problems.append("taxonomy version mismatch")
    # all tags in the master file exist in the taxonomy
    for r in master:
        for column in ("v3_subdomains", "flat_ablation_subdomains"):
            for tag in json.loads(r[column] or "[]"):
                if tag not in taxonomy.subject_ids:
                    problems.append(f"unknown subdomain {tag}")
        for tag in json.loads(r["v3_domains"] or "[]"):
            if tag not in taxonomy.domain_ids:
                problems.append(f"unknown domain {tag}")
    # real metrics presence
    if "A_semantic" not in metrics or "execution_status" not in metrics:
        problems.append("metrics incomplete")
    status = metrics["execution_status"]
    if status == "executed" and not any(
        r.get("record_type") == "live_request_response"
        for r in parsed["jev_request_response_sanitized.jsonl"]
    ):
        problems.append("executed run without live request/response records")
    if status == PENDING and not any(
        r.get("record_type") == "dry_run_payload_sample"
        for r in parsed["jev_request_response_sanitized.jsonl"]
    ):
        problems.append("dry-run bundle without a labelled payload sample")
    # manifest hashes
    for name, digest in manifest["files_sha256"].items():
        if hashlib.sha256(data[name]).hexdigest() != digest:
            problems.append(f"hash mismatch for {name}")
    checks.update(
        {
            "files": len(REQUIRED),
            "master_rows": len(master),
            "slam_items": len(master_slam),
            "staple_items": len(staple),
            "slam_events": len(events),
            "blind_rows": len(blind),
            "jsonl_records": len(parsed["jev_request_response_sanitized.jsonl"]),
            "execution_status": status,
            "known_ids": len(ids),
        }
    )
    return {"ok": not problems, "problems": problems, "checks": checks}


def manifest_hashes(files: dict[str, bytes]) -> dict[str, str]:
    return {
        n: hashlib.sha256(b).hexdigest()
        for n, b in sorted(files.items())
        if n != "experiment_manifest.json"
    }


__all__ = ["REQUIRED", "ROOT", "assemble", "validate", "canonical_json"]
